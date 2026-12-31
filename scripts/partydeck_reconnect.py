"""Keep a stable evdev endpoint for each isolated Wine player."""

from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
import errno
import json
import os
import select
import signal
import socket
import struct
import threading
import time

from evdev import InputDevice, UInput, ecodes as E, ff
from evdev.eventio import EvdevError
from evdev.uinput import UInputError
from partydeck_uinput import event_node


def _tag(value):
    # Some dongles advertise the same placeholder for every device.
    value = value.strip().casefold()
    if value in ('none', 'unknown', 'default') or not value.strip('0:- '):
        return ''
    return value


@dataclass(frozen=True)
class Identity:
    model: tuple
    serial: str
    port: str


def identify(device, database=Path('/run/udev/data')):
    """Use a Bluetooth/USB hardware identity, or a particular wired port."""
    if device.category != 'ID_INPUT_JOYSTICK' or device.streamed:
        return None
    try:
        root = device.sysfs
        phys = (root / 'phys').read_text(errors='replace').strip()
        if phys.startswith('partydeck/'):
            return None
        model = tuple((root / 'id' / key).read_text().strip()
                      for key in ('bustype', 'vendor', 'product', 'version'))
        unique = _tag((root / 'uniq').read_text(errors='replace'))
        number = device.node.stat().st_rdev
        data = database / f'c{os.major(number)}:{os.minor(number)}'
        tags = dict(line[2:].split('=', 1) for line in data.read_text(errors='replace').splitlines()
                    if line.startswith('E:') and '=' in line)
        serial = unique or _tag(tags.get('ID_SERIAL_SHORT', ''))
        # A Bluetooth adapter's port is shared by all paired pads.
        port = '' if model[0] == '0005' else tags.get('ID_PATH', '')
        if not port and model[0] != '0005' and '/by-path/' in device.identity:
            port = device.identity
        if not port and model[0] == '0003' and phys.startswith('usb-'):
            port = phys
        return Identity(model, serial, port) if serial or port else None
    except OSError:
        return None


def locator(device, detected, scan):
    """Freeze the rule before starting any games. Never use an event number as ID."""
    initial = identify(device)
    if initial is None:
        return None

    def matching(devices, by_port):
        result = []
        for candidate in devices:
            info = identify(candidate)
            if info is None or (info.model, info.serial) != (initial.model, initial.serial):
                continue
            if not by_port or info.port == initial.port:
                result.append(candidate)
        return result

    # Identical devices sometimes share a non-empty serial. Pin those to
    # their ports for the entire session, even while only one is present.
    by_port = not initial.serial or len(matching(detected, False)) != 1
    if by_port and not initial.port:
        return None
    if matching(detected, by_port) != [device]:
        return None

    def find():
        candidates = matching(scan(), by_port)
        return candidates[0].node if len(candidates) == 1 else None
    return find


def neutral(axis, bounds):
    # Unsigned stick axes (e.g. 0..255) rest in the middle, unlike triggers.
    if axis in (E.ABS_X, E.ABS_Y, E.ABS_RX, E.ABS_RY):
        return (bounds.min + bounds.max + 1) // 2
    if axis in (E.ABS_Z, E.ABS_RZ, E.ABS_GAS, E.ABS_BRAKE):
        return bounds.min
    return max(bounds.min, min(0, bounds.max))


def evmapy_devices(directory):
    """Ask the current Batocera instance which event paths it actually reads."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(.25)
        client.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
        client.bind('')  # Linux assigns a unique abstract reply address.
        client.connect(str(directory / 'evmapy.socket'))
        client.send(b'{"command":"list","wait":true}')
        data, control, _, _ = client.recvmsg(65536, socket.CMSG_SPACE(12))
        for level, kind, value in control:
            if level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS:
                pid, uid, _ = struct.unpack('3i', value)
                if pid > 1 and uid == os.geteuid():
                    return {item['path'] for item in json.loads(data)}
    raise OSError('evmapy owner unavailable')


def exit_keys(node, directory=Path('/run/evmapy')):
    """Remember only an existing, simple two-button exit binding for this pad."""
    config = directory / (node.name + '.json')
    try:
        if config.is_symlink() or not config.is_file():
            return None
        data = json.loads(config.read_text())
        buttons = {item['name']: item['code'] for item in data['buttons']}
        for action in data['actions']:
            trigger = action.get('trigger')
            if (action.get('type') == 'key' and action.get('target') in (['KEY_EXIT'], 'KEY_EXIT')
                    and not action.get('hold') and action.get('mode', 'all') == 'all'
                    and isinstance(trigger, list) and len(trigger) == 2 and 'start' in trigger):
                codes = {buttons[name] for name in trigger}
                if len(codes) == 2 and str(node) in evmapy_devices(directory):
                    return codes
    except (OSError, ValueError, TypeError, KeyError, AttributeError, struct.error):
        pass
    return None


def request_exit(current, relay, directory=Path('/run/evmapy')):
    # Batocera may have already restored the binding. Never rename evmapy's
    # files, reload its mappings or run arbitrary commands from its config.
    try:
        paths = evmapy_devices(directory)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, struct.error):
        return
    if str(current) not in paths and str(relay) not in paths:
        os.kill(os.getpid(), signal.SIGTERM)  # same supervisor as SessionHotkey


def layout(pad):
    caps = pad.capabilities()
    return (frozenset(caps[E.EV_KEY]),
            frozenset((axis, bounds.min, bounds.max) for axis, bounds in caps[E.EV_ABS]))


class Pad:

    def __init__(self, find, node, player):
        self.find = find
        self.stop = threading.Event()
        self.thread = None
        self.ui = None
        self.effects = {}
        self.physical_ids = {}
        self.current = node
        self.reconnected = False
        self.exit = exit_keys(node)
        self.fallback = None
        self.pad = InputDevice(str(node))
        try:
            if not os.path.samestat(os.fstat(self.pad.fd), node.stat()) or self.find() != node:
                raise OSError('controller changed during setup')
            self.info, self.name, self.layout = self.pad.info, self.pad.name, layout(self.pad)
            caps = self.pad.capabilities()
            self.keys = caps[E.EV_KEY]
            if E.BTN_SOUTH not in self.keys or (self.pad.phys or '').startswith('partydeck/'):
                raise ValueError('not a physical gamepad')
            self.axes = {axis: neutral(axis, bounds) for axis, bounds in caps[E.EV_ABS]}
            supported = {E.EV_KEY: self.keys, E.EV_ABS: caps[E.EV_ABS]}
            effects = getattr(self.pad, 'ff_effects_count', 0)
            if effects and E.FF_RUMBLE in caps.get(E.EV_FF, ()):
                supported[E.EV_FF] = [E.FF_RUMBLE]
            phys = 'partydeck/' + player
            self.ui = UInput(supported, name=self.name, vendor=self.info.vendor,
                             product=self.info.product, version=self.info.version,
                             bustype=self.info.bustype, phys=phys, max_effects=effects)
            if self.ui.device is None or self.ui.device.phys != phys:
                raise OSError('unexpected uinput endpoint')
            sysname = (Path('/sys/class/input') / Path(self.ui.device.path).name / 'device').resolve().name
            self.node = event_node(sysname, 'JOYSTICK')
            if str(self.node) != self.ui.device.path:
                raise OSError('unexpected uinput endpoint')
            self.sync()
            self.thread = threading.Thread(target=self.run, name='pad-'+player, daemon=True)
            self.thread.start()
        except BaseException:
            self.close()
            raise

    def sync(self):
        self.held = set(self.pad.active_keys()) if self.pad else set()
        self.exit_armed = None
        for key in self.keys:
            self.ui.write(E.EV_KEY, key, int(key in self.held))
        for axis, center in self.axes.items():
            value = self.pad.absinfo(axis).value if self.pad else center
            self.ui.write(E.EV_ABS, axis, value)
        self.ui.syn()

    def enable_exit(self, codes, requested):
        # Publish once from the supervisor. Only the relay thread mutates
        # the held keys and arms the shortcut, including after a reconnect.
        self.fallback = frozenset(codes), requested

    def forward(self, ev):
        if ev.type == E.EV_KEY and ev.value in (0, 1):
            fallback = self.fallback
            if fallback:
                codes, requested = fallback
                if self.exit_armed is None:
                    self.exit_armed = codes.isdisjoint(self.held)
            if ev.value == 0:
                self.held.discard(ev.code)
                if fallback and not self.exit_armed:
                    self.exit_armed = codes.isdisjoint(self.held)
            elif ev.code not in self.held:
                self.held.add(ev.code)
                if fallback:
                    if self.exit_armed and self.held == codes and not self.stop.is_set():
                        requested.set()
                elif (self.reconnected and self.exit and ev.code in self.exit
                      and self.exit <= self.held and not self.stop.is_set()):
                    request_exit(self.current, self.node)
        if ev.type in (E.EV_KEY, E.EV_ABS, E.EV_SYN):
            self.ui.write_event(ev)

    def upload(self, key, data):
        if self.pad:
            effect = ff.Effect.from_buffer_copy(data)
            effect.id = self.physical_ids.get(key, -1)
            self.physical_ids[key] = self.pad.upload_effect(effect)

    def feedback(self, ev):
        if ev.type == E.EV_UINPUT and ev.code == E.UI_FF_UPLOAD:
            req = self.ui.begin_upload(ev.value)
            try:
                key = req.effect.id
                if req.effect.type != E.FF_RUMBLE:
                    req.retval = -errno.EINVAL
                    return
                data = bytes(req.effect)
                self.upload(key, data)
                self.effects[key] = data
                req.retval = 0
            except (OSError, EvdevError):
                req.retval = -errno.EIO
            finally:
                self.ui.end_upload(req)
        elif ev.type == E.EV_UINPUT and ev.code == E.UI_FF_ERASE:
            req = self.ui.begin_erase(ev.value)
            try:
                self.effects.pop(req.effect_id, None)
                target = self.physical_ids.pop(req.effect_id, None)
                if self.pad and target is not None:
                    self.pad.erase_effect(target)
                req.retval = 0
            except (OSError, EvdevError):
                req.retval = -errno.EIO
            finally:
                self.ui.end_erase(req)
        elif ev.type == E.EV_FF and self.pad and ev.code in self.physical_ids:
            self.pad.write(E.EV_FF, self.physical_ids[ev.code], ev.value)

    def disconnect(self):
        if self.pad is not None:
            self.pad.close()
            self.pad = None
            self.physical_ids.clear()
            self.sync()

    def connect(self):
        node = self.find()
        if node is None:
            return
        pad = InputDevice(str(node))
        try:
            if (not os.path.samestat(os.fstat(pad.fd), node.stat())
                    or (pad.phys or '').startswith('partydeck/')
                    or (pad.info, pad.name, layout(pad)) != (self.info, self.name, self.layout)
                    or self.find() != node):
                return
            self.pad, self.current = pad, node
        finally:
            if self.pad is not pad:
                pad.close()
        self.sync()
        self.reconnected = True
        for key, data in self.effects.items():
            with suppress(OSError, EvdevError):
                self.upload(key, data)

    def run(self):
        retry = 0
        dropped = False
        while not self.stop.is_set():
            if self.pad is None and time.monotonic() >= retry:
                retry = time.monotonic() + .5
                dropped = False
                try:
                    self.connect()
                except (OSError, ValueError, KeyError):
                    self.disconnect()
            ready = select.select([self.ui, self.pad] if self.pad else [self.ui], [], [], .1)[0]
            if self.ui in ready:
                # A failed rumble request must not detach a working controller.
                with suppress(OSError):
                    for ev in self.ui.read():
                        with suppress(UInputError, EvdevError, OSError):
                            self.feedback(ev)
            if self.pad not in ready:
                continue
            try:
                for ev in self.pad.read():
                    if ev.type == E.EV_SYN and ev.code == E.SYN_DROPPED:
                        dropped = True
                    elif dropped:
                        if ev.type == E.EV_SYN and ev.code == E.SYN_REPORT:
                            self.sync()
                            dropped = False
                    else:
                        self.forward(ev)
            except BlockingIOError:
                continue
            except OSError:
                self.disconnect()

    def close(self):
        self.stop.set()
        if self.thread and self.thread.is_alive():
            self.thread.join()
        for dev in (self.pad, self.ui):
            if dev is not None:
                with suppress(OSError):
                    dev.close()


def attach(device, player, detected, scan, cleanup):
    find = locator(device, detected, scan)
    if find is None:
        return None
    try:
        pad = Pad(find, device.node, player)
    except (UInputError, EvdevError, OSError, ValueError, KeyError, AttributeError, TypeError):
        return None
    cleanup.callback(pad.close)
    return replace(device, node=pad.node, relay=pad,
                   sysfs=(Path('/sys/class/input') / pad.node.name / 'device').resolve())
