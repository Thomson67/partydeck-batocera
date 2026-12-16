"""Translate the assigned hid-playstation gamepad to a single xpad-style device."""
from contextlib import contextmanager
import fcntl
import mmap
import os
import re
import select
import struct
import tempfile
import threading

from partydeck_dying_log import diagnostics_enabled
from partydeck_uinput import (ABSINFO, EVENT, SETUP, SYN, UI_DEV_CREATE, UI_DEV_SETUP,
                              UI_GET_SYSNAME_64, UI_SET_EVBIT, UI_SET_KEYBIT, event_node)

UI_SET_ABSBIT, UI_ABS_SETUP = 0x40045567, 0x401c5504
ABS_SETUP = struct.Struct('=H2x6i')
# hid-playstation uses WEST for square and NORTH for triangle, whereas
# xpad reports BTN_X (307) and BTN_Y (308). L2/R2 have separate analog axes.
BUTTONS = {304: 304, 305: 305, 308: 307, 307: 308, 310: 310, 311: 311,
           314: 314, 315: 315, 316: 316, 317: 317, 318: 318}
STICKS = (0, 1, 3, 4)
AXES = (*STICKS, 2, 5, 16, 17)


def create(fd):
    for kind in (1, 3):  # EV_KEY, EV_ABS
        fcntl.ioctl(fd, UI_SET_EVBIT, kind)
    for code in BUTTONS.values():
        fcntl.ioctl(fd, UI_SET_KEYBIT, code)
    for axis in AXES:
        fcntl.ioctl(fd, UI_SET_ABSBIT, axis)
        low, high = (-32768, 32767) if axis in STICKS else ((-1, 1) if axis >= 16 else (0, 255))
        info = ABS_SETUP.pack(axis, 0, low, high, 0, 128 if axis in STICKS else 0, 0)
        fcntl.ioctl(fd, UI_ABS_SETUP, info)
    setup = SETUP.pack(3, 0x045e, 0x028e, 0x0114, b'Microsoft X-Box 360 pad', 0)
    fcntl.ioctl(fd, UI_DEV_SETUP, setup)
    fcntl.ioctl(fd, UI_DEV_CREATE)
    name = bytearray(64)
    fcntl.ioctl(fd, UI_GET_SYSNAME_64, name, True)
    sysname = name.split(b'\0', 1)[0].decode('ascii')
    if not re.fullmatch(r'input[0-9]+', sysname):
        raise OSError('UI_GET_SYSNAME')
    return event_node(sysname, 'JOYSTICK')


def axis_value(axis, value):
    if axis in STICKS:
        return 0 if value in (127, 128) else value * 257 - 32768
    return value


def snapshot(fd):
    bits = bytearray(96)
    fcntl.ioctl(fd, 0x80604518, bits, True)  # EVIOCGKEY
    events = [(1, target, (bits[key // 8] >> (key % 8)) & 1) for key, target in BUTTONS.items()]
    for axis in AXES:
        data = bytearray(ABSINFO.size)
        fcntl.ioctl(fd, 0x80184540 + axis, data, True)  # EVIOCGABS
        value, low, high, *_ = ABSINFO.unpack(data)
        if (low, high) != ((-1, 1) if axis >= 16 else (0, 255)):
            raise ValueError(f'not a DualSense gamepad axis: {axis} ({low}, {high})')
        events.append((3, axis, axis_value(axis, value)))
    return events


# Buttons after the hid-playstation -> xpad conversion. Guide stays with
# the supervisor. The Windows application sees only standard gamepad keys.
XBUTTONS = {304: 0x1000, 305: 0x2000, 307: 0x4000, 308: 0x8000,
            310: 0x100, 311: 0x200, 314: 0x20, 315: 0x10, 317: 0x40, 318: 0x80}
GAMEPAD = struct.Struct('<HBBhhhh')
FRAME_SIZE = 36
FRAME_PATH = '/tmp/partydeck-dying-pad.bin'


class XInput:
    """One memory-backed, double-buffered XINPUT_GAMEPAD per sandbox."""
    def __init__(self, buffer, label):
        self.data = buffer
        self.label = label
        self.data[:4] = b'PDX1'
        self.sequence = self.seen = 0
        self.axes = dict.fromkeys(AXES, 0)
        self.buttons = 0
        self.diagnostics = diagnostics_enabled()
        self.pressed = False
        self.last = None

    def publish(self, events):
        for kind, code, value in events:
            if kind == 1:
                mask = XBUTTONS.get(code, 0)
                self.buttons = (self.buttons | mask) if value else (self.buttons & ~mask)
            elif kind == 3:
                self.axes[code] = value
        a = self.axes
        dpad = {-1: 1, 0: 0, 1: 2}[a[17]] | {-1: 4, 0: 0, 1: 8}[a[16]]
        if self.diagnostics and not self.pressed and (self.buttons or dpad):
            self.pressed = True
            print(f'PartyDeck Dying Light {self.label} XInput: button forwarded', flush=True)
        # Y is positive down under evdev and positive up under XInput.
        def up(axis):
            return -1 - axis if axis else 0
        pad = GAMEPAD.pack(self.buttons | dpad, a[2], a[5], a[0], up(a[1]), a[3], up(a[4]))
        if pad == self.last:
            return
        self.last = pad
        self.sequence = (self.sequence + 1) & 0xffffffff
        offset = 8 + (self.sequence & 1) * GAMEPAD.size
        self.data[offset:offset+GAMEPAD.size] = pad
        struct.pack_into('<I', self.data, 4, self.sequence)

    def report(self):
        if not self.diagnostics:
            return
        flags = self.data[32]
        for mask, label in ((1, 'bridge active'), (2, 'slot 0 polled'), (4, 'button read')):
            if (flags & mask) and not (self.seen & mask):
                print(f'PartyDeck Dying Light {self.label} XInput: {label}', flush=True)
        self.seen = flags


def send(output, events, bridge=None):
    if bridge is not None:
        bridge.publish(events)
    packet = b''.join(EVENT.pack(0, 0, *event) for event in events) + SYN
    if output.write(packet) != len(packet):
        raise OSError('short uinput write')


def forward(source, output, stop, label, bridge=None):
    poll = select.poll()
    poll.register(source, select.POLLIN)
    pending = []
    dropped = False
    try:
        while not stop.is_set():
            if bridge is not None:
                bridge.report()
            if not poll.poll(100):
                continue
            data = source.read(EVENT.size * 64)
            if not data:
                raise OSError('controller disconnected')
            for _, _, kind, code, value in EVENT.iter_unpack(data):
                if kind == 0 and code == 3:  # SYN_DROPPED
                    dropped = True
                    pending.clear()
                elif kind == 0 and code == 0:
                    if dropped:
                        pending = snapshot(source.fileno())
                        dropped = False
                    if pending:
                        send(output, pending, bridge)
                        pending.clear()
                elif not dropped and kind == 1 and code in BUTTONS and value in (0, 1):
                    pending.append((1, BUTTONS[code], value))
                elif not dropped and kind == 3 and code in AXES:
                    pending.append((3, code, axis_value(code, value)))
    except (OSError, ValueError, struct.error) as error:
        print(f'PartyDeck Dying Light {label} DualSense: {error}', flush=True)
        try:
            send(output, [(1, key, 0) for key in BUTTONS.values()] + [(3, axis, 0) for axis in AXES], bridge)
        except OSError:
            pass


@contextmanager
def virtual_pad(node, label):
    # No exclusive grab: the original controller still provides HK+Start.
    # Close uinput on every exit path, even if the compositor fails to start.
    with open(node, 'rb', buffering=0) as source, open(
            '/dev/uinput', 'wb', buffering=0, opener=lambda path, _: os.open(path, os.O_WRONLY)) as output:
        state = snapshot(source.fileno())
        target = create(output.fileno())
        with tempfile.NamedTemporaryFile(dir='/dev/shm', prefix='partydeck-dl-') as shared:
            shared.truncate(FRAME_SIZE)
            with mmap.mmap(shared.fileno(), FRAME_SIZE) as buffer:
                bridge = XInput(buffer, label)
                send(output, state, bridge)
                stop = threading.Event()
                worker = threading.Thread(target=forward, args=(source, output, stop, label, bridge), daemon=True)
                worker.start()
                try:
                    yield target, shared.name
                finally:
                    stop.set()
                    worker.join()
                    bridge.report()
