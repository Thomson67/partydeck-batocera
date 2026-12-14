"""Element TD 2: independent Gamescope input, private LAN, music and HUD."""
from contextlib import ExitStack, contextmanager
import errno
import fcntl
import hashlib
from ipaddress import IPv4Address
import math
import os
from pathlib import Path
import re
import select
import shutil
import struct
import subprocess
import sys
import threading
import time

from partydeck_i18n import tr


ADAPTER = 'element-td2'
LABEL = 'Element TD 2 · Pad2Key'
SPEEDS = (50, 75, 100, 125, 150, 175, 200)
RIGHT_SPEEDS = (0, 25, *SPEEDS)
HORIZONTAL_HUD_SCALES = (100, 110, 125, 150, 175)
KEYBOARD_LAYOUTS = ('auto', 'azerty', 'qwerty')
PEERS = 'PARTYDECK_ELEMENT_TD2_PEERS'
PAD_HUD = 'PARTYDECK_ELEMENT_TD2_PAD_HUD'
HORIZONTAL_HUD = 'PARTYDECK_ELEMENT_TD2_HORIZONTAL_HUD'
MUTE_MUSIC = 'PARTYDECK_ELEMENT_TD2_MUTE_MUSIC'
PREFS = r'Software\Element Studios\Element TD 2'
WINE_PREFS = PREFS.replace('\\', '\\\\').encode()
MUSIC = 'VolMusic_h3092830289'
SILENT = 'hex(4):00,00,00,00,00,00,00,00'
LAN_PLUGIN = Path('Element TD 2_Data/Plugins/x86_64')
SEND_INVITE = 'auto_send_invite.txt'
ACCEPT_INVITE = 'auto_accept_invite.txt'


def matches(rom):
    return bool(re.match(r'^element[\s._-]*(td|tower[\s._-]*defen[cs]e)[\s._-]*2(?![a-z0-9])',
                         rom.stem, re.I))


def defaults():
    return dict(cursor_speed=100, right_cursor_speed=100, keyboard_layout='auto',
                swap_aq=[False] * 4, controller_icons=True, horizontal_hud_scale=100,
                music_j1_only=True, private_lan=True)


def validate(options):
    if options is None:
        return defaults()
    if not isinstance(options, dict):
        raise ValueError(tr('Réglages d’Element TD 2 invalides.'))
    settings = {**defaults(), **options}
    if (type(settings['private_lan']) is not bool
            or type(settings['music_j1_only']) is not bool
            or type(settings['controller_icons']) is not bool
            or type(settings['horizontal_hud_scale']) is not int
            or settings['horizontal_hud_scale'] not in HORIZONTAL_HUD_SCALES
            or settings['keyboard_layout'] not in KEYBOARD_LAYOUTS
            or not isinstance(settings['swap_aq'], list) or len(settings['swap_aq']) != 4
            or any(type(value) is not bool for value in settings['swap_aq'])
            or type(settings['cursor_speed']) is not int or settings['cursor_speed'] not in SPEEDS
            or type(settings['right_cursor_speed']) is not int or settings['right_cursor_speed'] not in RIGHT_SPEEDS):
        raise ValueError(tr('Réglages d’Element TD 2 invalides.'))
    # Retire the display selector from existing test profiles on their next save.
    settings.pop('vertical_mode', None)
    return settings


# Xbox labels. Keep the original clicks on the south and east buttons.
A, B, X, Y, LB, RB, L3, R3 = 304, 305, 307, 308, 310, 311, 317, 318
SELECT, START, GUIDE = 314, 315, 316
BUTTONS = {A: 'BTN_LEFT', B: 'BTN_RIGHT', X: 'KEY_A', Y: 'KEY_C', RB: 'KEY_L',
           L3: 'KEY_X', R3: 'KEY_U', SELECT: 'KEY_SPACE', START: 'KEY_ESC',
           544: 'KEY_UP', 545: 'KEY_DOWN', 546: 'KEY_LEFT', 547: 'KEY_RIGHT'}
LB_BUTTONS = {A: 'KEY_D', B: 'KEY_W', X: 'KEY_F', Y: 'KEY_N', RB: 'KEY_E', R3: 'KEY_P'}
HAT = {16: ('KEY_LEFT', 'KEY_RIGHT'), 17: ('KEY_UP', 'KEY_DOWN')}
LEFT_STICK = (0, 1)   # ABS_X, ABS_Y
RIGHT_STICK = (3, 4)  # ABS_RX, ABS_RY
TRIGGER_AXES = (2, 5)       # ABS_Z, ABS_RZ
TRIGGER_BUTTONS = (312, 313)  # BTN_TL2, BTN_TR2
REL_WHEEL = 8
DEAD_ZONE = .18
KEYS = {'KEY_UP': 103, 'KEY_DOWN': 108, 'KEY_LEFT': 105, 'KEY_RIGHT': 106, 'KEY_ESC': 1,
        'KEY_A': 30, 'KEY_C': 46, 'KEY_L': 38, 'KEY_D': 32, 'KEY_W': 17,
        'KEY_F': 33, 'KEY_N': 49, 'KEY_E': 18, 'KEY_U': 22, 'KEY_P': 25, 'KEY_X': 45, 'KEY_SPACE': 57}
# evdev reports physical positions. On AZERTY, A and W sit on KEY_Q and KEY_Z.
KEYCODES = {'qwerty': KEYS, 'azerty': {**KEYS, 'KEY_A': 16, 'KEY_W': 44}}
MOUSE = {'BTN_LEFT': 272, 'BTN_RIGHT': 273}
EVENT = struct.Struct('@llHHi')
ABSINFO = struct.Struct('=6i')


def controller_keycodes(layout, swap_aq):
    """Keep the other seats and LB+B on their original key positions."""
    codes = KEYCODES.get(layout, KEYS)
    if not swap_aq:
        return codes
    alternate = 'qwerty' if layout == 'azerty' else 'azerty'
    return {**codes, 'KEY_A': KEYCODES[alternate]['KEY_A']}


def display_layout():
    """Read the letter positions on this player's Xwayland without changing it."""
    import ctypes as c
    x11 = c.CDLL('libX11.so.6')
    x11.XOpenDisplay.argtypes = [c.c_char_p]
    x11.XOpenDisplay.restype = c.c_void_p
    x11.XKeysymToKeycode.argtypes = [c.c_void_p, c.c_ulong]
    x11.XKeysymToKeycode.restype = c.c_ubyte
    x11.XCloseDisplay.argtypes = [c.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        return ''
    try:
        # Xwayland numbers evdev keys starting at offset 8.
        pair = tuple(x11.XKeysymToKeycode(display, symbol) - 8 for symbol in b'aw')
        return next((name for name, codes in KEYCODES.items()
                     if pair == (codes['KEY_A'], codes['KEY_W'])), '')
    finally:
        x11.XCloseDisplay(display)


def detect_layout(env):
    # Isolate Xlib's fatal I/O errors from the session supervisor.
    if env and env.get('DISPLAY'):
        try:
            result = subprocess.run([sys.executable, __file__, '--keyboard-layout'],
                                    env=env, capture_output=True, text=True, timeout=2, check=True)
            layout = result.stdout.strip()
            if layout in KEYCODES:
                return layout
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return None


def stick(value, low, high):
    return max(-1., min(1., (2 * value - low - high) / (high - low)))


class Pad:
    """Linux input events, without taking exclusive ownership from HK+Start."""
    def __init__(self, fd):
        self.fd = fd
        self.dropped = False
        self.bindings = {}
        self.refresh()

    def refresh(self):
        # EVIOCGKEY and EVIOCGABS also recover the state after SYN_DROPPED.
        bits = bytearray(96)
        fcntl.ioctl(self.fd, 0x80604518, bits, True)
        self.keys = {code for code in (*BUTTONS, LB, *TRIGGER_BUTTONS, GUIDE)
                     if bits[code // 8] & (1 << (code % 8))}
        self.select_pending = False
        self.axes, self.bounds = {}, {}
        self.triggers = {}
        for axis in (*LEFT_STICK, *RIGHT_STICK, *TRIGGER_AXES, *HAT):
            info = bytearray(ABSINFO.size)
            try:
                fcntl.ioctl(self.fd, 0x80184540 + axis, info, True)
            except OSError as exc:
                if axis in LEFT_STICK or exc.errno != errno.EINVAL:
                    raise
                # Some controllers report the D-pad only as BTN_DPAD_*.
                if axis in HAT:
                    self.axes[axis] = 0
                continue
            value, low, high, _, _, _ = ABSINFO.unpack(info)
            if axis not in HAT:
                if low >= high:
                    if axis not in LEFT_STICK:
                        continue
                    raise ValueError('missing left stick')
                self.bounds[axis] = low, high
                if axis in TRIGGER_AXES and value <= low + .20 * (high - low):
                    self.triggers[axis] = False
            self.axes[axis] = value
        self.has_right = all(axis in self.bounds for axis in RIGHT_STICK)

    def event(self, kind, code, value):
        if kind == 0:  # EV_SYN
            if code == 3:
                self.dropped = True
            elif code == 0:
                if self.dropped:
                    self.refresh()
                    self.dropped = False
                return True
        elif self.dropped:
            return False  # Ignore incomplete reports until refresh().
        elif kind == 1:  # EV_KEY
            # Select can also be Batocera's hotkey. Only a fresh, unchorded
            # press may open the tower table on release.
            if code == SELECT and value == 1:
                self.select_pending = not self.keys.intersection((START, GUIDE))
            elif code in (START, GUIDE) and value:
                self.select_pending = False
            if value:
                self.keys.add(code)
            else:
                self.keys.discard(code)
                self.bindings.pop(code, None)
        elif kind == 3 and code in self.axes:  # EV_ABS
            self.axes[code] = value
        return False

    def actions(self):
        # Choose the binding from the complete report, then keep it until
        # release. Letting go of LB first must never generate a stray click.
        layer = LB_BUTTONS if LB in self.keys else BUTTONS
        self.bindings = {k: self.bindings.get(k, layer.get(k, BUTTONS[k]))
                         for k in self.keys if k in BUTTONS}
        if START in self.keys and self.keys.intersection((SELECT, GUIDE)):
            self.bindings[START] = None  # Stay silent even if Start is released last.
        down = set(self.bindings.values()) - {None, BUTTONS[SELECT]}
        if self.select_pending and SELECT not in self.keys:
            self.select_pending = False
            down.add(BUTTONS[SELECT])
        for axis, pair in HAT.items():
            if self.axes[axis]:
                down.add(pair[int(self.axes[axis] > 0)])
        return down

    def zoom(self):
        # Some pads report both a button and an axis for the same trigger.
        # Require a released axis first and use separate press/release thresholds.
        for axis in TRIGGER_AXES:
            if axis in self.bounds:
                low, high = self.bounds[axis]
                pressure = (self.axes[axis] - low) / (high - low)
                if pressure <= .20:
                    self.triggers[axis] = False
                elif pressure >= .35 and axis in self.triggers:
                    self.triggers[axis] = True
        left, right = (button in self.keys or self.triggers.get(axis, False)
                       for axis, button in zip(TRIGGER_AXES, TRIGGER_BUTTONS))
        return int(right) - int(left)

    def velocity(self, speed, right_speed=0):
        x, y = (stick(self.axes[i], *self.bounds[i]) for i in LEFT_STICK)
        radius = math.hypot(x, y)
        if right_speed and self.has_right:
            rx, ry = (stick(self.axes[i], *self.bounds[i]) for i in RIGHT_STICK)
            right_radius = math.hypot(rx, ry)
            # Compare deflection before applying sensitivity. Never add two motions.
            if right_radius > radius:
                x, y, radius, speed = rx, ry, right_radius, right_speed
        if radius <= DEAD_ZONE:
            return 0., 0.
        # Radial dead zone and a fine low-speed range for tower placement.
        scale = speed * ((min(radius, 1.) - DEAD_ZONE) / (1. - DEAD_ZONE)) ** 2 / radius
        return x * scale, y * scale


class Wheel:
    """One notch on press, then a paced repeat even with stationary sticks."""
    def __init__(self):
        self.direction = 0
        self.repeat_at = math.inf

    def change(self, direction, now):
        if direction == self.direction:
            return 0
        self.direction = direction
        self.repeat_at = now + .35 if direction else math.inf
        return direction

    def repeat(self, now):
        if now < self.repeat_at:
            return 0
        self.repeat_at = now + .125
        return self.direction


class Pointer:
    def __init__(self):
        self.x, self.y = 0., 0.

    def step(self, velocity, dt):
        if velocity == (0., 0.):
            self.x, self.y = 0., 0.
        else:
            self.x += velocity[0] * min(.04, dt)
            self.y += velocity[1] * min(.04, dt)
        dx, dy = int(self.x), int(self.y)
        self.x -= dx
        self.y -= dy
        return dx, dy


# Linux uinput v5, as shipped on x86_64 Batocera. UI_GET_SYSNAME identifies
# exactly the device we created, even if a real mouse is plugged in meanwhile.
SETUP = struct.Struct('=HHHH80sI')
UI_DEV_SETUP, UI_DEV_CREATE, UI_GET_SYSNAME_64 = 0x405c5503, 0x5501, 0x8040552c
UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_RELBIT = 0x40045564, 0x40045565, 0x40045566
EVIOCGRAB = 0x40044590
SYN = EVENT.pack(0, 0, 0, 0, 0)


def event_node(sysname, category):
    source = Path('/sys/class/input') / sysname
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        for path in source.glob('event[0-9]*'):
            node = Path('/dev/input') / path.name
            try:
                number = node.stat().st_rdev
                data = Path('/run/udev/data') / f'c{os.major(number)}:{os.minor(number)}'
                if f'E:ID_INPUT_{category}=1' in data.read_text().splitlines():
                    return node
            except FileNotFoundError:
                pass  # devtmpfs and udev may not have published the node yet.
        time.sleep(.025)
    raise OSError(f'udev {sysname} ID_INPUT_{category}')


class Device:
    def __init__(self, resources, name, category):
        # Closing the last /dev/uinput fd destroys this device, including on
        # failed launch. No device is added to the other Wine sandboxes.
        # Open the existing kernel device only, never create a file under /dev.
        self.output = resources.enter_context(open('/dev/uinput', 'wb', buffering=0,
                                                   opener=lambda path, _: os.open(path, os.O_WRONLY)))
        fd = self.output.fileno()
        mouse = category == 'MOUSE'
        fcntl.ioctl(fd, UI_SET_EVBIT, 1)  # EV_KEY
        if mouse:
            fcntl.ioctl(fd, UI_SET_EVBIT, 2)  # EV_REL
            for axis in (0, 1, REL_WHEEL):
                fcntl.ioctl(fd, UI_SET_RELBIT, axis)
            buttons = (*MOUSE.values(), 274)
        else:
            # udev identifies keyboards by the first block of key capabilities.
            buttons = set(range(1, 32)).union(*(codes.values() for codes in KEYCODES.values()))
        for key in buttons:
            fcntl.ioctl(fd, UI_SET_KEYBIT, key)
        label = f'PartyDeck {name} {category}'.encode('ascii')
        fcntl.ioctl(fd, UI_DEV_SETUP, SETUP.pack(6, 1, 2 if mouse else 1, 1, label, 0))
        fcntl.ioctl(fd, UI_DEV_CREATE)
        buf = bytearray(64)
        fcntl.ioctl(fd, UI_GET_SYSNAME_64, buf, True)
        sysname = buf.split(b'\0', 1)[0].decode('ascii')
        if not re.fullmatch(r'input[0-9]+', sysname):
            raise OSError('UI_GET_SYSNAME')
        self.node = event_node(sysname, category)
        self.guard = resources.enter_context(open(self.node, 'rb', buffering=0))

    def grabbed(self):
        # Only probe our own virtual node. Never grab the physical gamepad.
        try:
            fcntl.ioctl(self.guard.fileno(), EVIOCGRAB, 1)
        except OSError as exc:
            if exc.errno == errno.EBUSY:
                return True
            raise
        fcntl.ioctl(self.guard.fileno(), EVIOCGRAB, 0)
        return False

    def send(self, events):
        if not events:
            return
        if not self.grabbed():
            raise OSError(f'{self.node} no longer grabbed')
        packet = b''.join(EVENT.pack(0, 0, *item) for item in events) + SYN
        if self.output.write(packet) != len(packet):
            raise OSError(f'{self.node} short write')


class Controls:
    def __init__(self, name, stream, keyboard, mouse, speed, right_speed=0, layout='auto', *, swap_aq=False):
        self.name, self.stream = name, stream
        self.speed, self.right_speed = speed, right_speed
        self.keyboard, self.mouse = keyboard, mouse
        self.layout = layout
        self.swap_aq = swap_aq
        self.codes = controller_keycodes(layout, swap_aq)
        self.nodes = (str(keyboard.node), str(mouse.node))
        self.held = set()
        self.stopped = threading.Event()
        self.worker = threading.Thread(target=self.run, name=f'Pad2Key-{name}', daemon=True)

    def send(self, down, dx=0, dy=0, wheel=0):
        if down == self.held and not (dx or dy or wheel):
            return
        changed = self.held ^ down
        keys = [(1, self.codes[k], int(k in down)) for k in changed if k in self.codes]
        buttons = [(1, MOUSE[k], int(k in down)) for k in changed if k in MOUSE]
        motion = [(2, axis, value) for axis, value in enumerate((dx, dy)) if value]
        if wheel:
            motion.append((2, REL_WHEEL, wheel))
        self.keyboard.send(keys)
        self.mouse.send(motion + buttons)
        self.held = down

    def start(self, display_env=None):
        # Called after Gamescope has published its display, before Wine starts.
        if not self.keyboard.grabbed() or not self.mouse.grabbed():
            raise RuntimeError(tr('Pad2Key indisponible pour {p0}.', p0=self.name))
        layout = detect_layout(display_env) if self.layout == 'auto' else self.layout
        self.codes = controller_keycodes(layout, self.swap_aq)
        self.pad = Pad(self.stream.fileno())
        self.worker.start()
        print(f'PartyDeck Pad2Key {self.name} {self.stream.name} -> Gamescope libinput '
              f'{self.keyboard.node} + {self.mouse.node} layout={self.layout}/{layout or "fallback-qwerty"} '
              f'A={self.codes["KEY_A"]} W={self.codes["KEY_W"]} swap_aq={int(self.swap_aq)}', flush=True)

    def stop(self):
        self.stopped.set()
        if self.worker.ident is not None:
            self.worker.join()

    def run(self):
        try:
            self.pump()
        except (OSError, ValueError) as exc:
            print(f'PartyDeck Pad2Key {self.name} stopped ({exc})', flush=True)
        finally:
            try:
                self.send(set())
            except OSError:
                pass  # The compositor has already released its devices.

    def pump(self):
        pad, stream = self.pad, self.stream
        pointer, wheel = Pointer(), Wheel()
        space_until = 0.
        down, velocity = pad.actions(), pad.velocity(self.speed, self.right_speed)
        last = time.monotonic()
        self.send(down, wheel=wheel.change(pad.zoom(), last))
        while not self.stopped.is_set():
            timeout = max(0., last + 1 / 120 - time.monotonic()) if any(velocity) else .1
            if wheel.direction:
                timeout = min(timeout, max(0., wheel.repeat_at - time.monotonic()))
            if space_until:
                timeout = min(timeout, max(0., space_until - time.monotonic()))
            readable = select.select([stream], [], [], timeout)[0]
            now = time.monotonic()
            if space_until and now >= space_until:
                space_until = 0.
                down = down - {BUTTONS[SELECT]}
                self.send(down)
            if not any(velocity) or now - last >= 1 / 120:
                self.send(down, *pointer.step(velocity, now - last))
                last = now
            if readable:
                events = stream.read(EVENT.size * 64)
                if not events:
                    break
                for _, _, kind, code, value in EVENT.iter_unpack(events):
                    if pad.event(kind, code, value):
                        down, velocity = pad.actions(), pad.velocity(self.speed, self.right_speed)
                        # Keep a Select tap visible to Unity across fast stick reports.
                        if BUTTONS[SELECT] in down:
                            space_until = now + .060
                        elif space_until:
                            down.add(BUTTONS[SELECT])
                        self.send(down, wheel=wheel.change(pad.zoom(), now))
            # Process releases before a repeat due on the same tick.
            if tick := wheel.repeat(now):
                self.send(down, wheel=tick)


@contextmanager
def controls(player, node, options, width, height):
    name = player.name.upper()
    with ExitStack() as resources:
        try:
            stream = resources.enter_context(open(node, 'rb', buffering=0))
            keyboard = Device(resources, name, 'KEYBOARD')
            mouse = Device(resources, name, 'MOUSE')
        except OSError as exc:
            raise RuntimeError(tr('Pad2Key indisponible pour {p0}.', p0=name) + ' ' + str(exc)) from exc
        unit = .7 * max(width, height) / 100
        seat = Controls(name, stream, keyboard, mouse,
                        unit * options['cursor_speed'], unit * options['right_cursor_speed'],
                        options.get('keyboard_layout', 'auto'),
                        swap_aq=options['swap_aq'][int(player.name[1:]) - 1])
        resources.callback(seat.stop)
        yield seat


def vertical_pair():
    return (os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical'
            and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2')


def horizontal_hud_scale():
    if (os.environ.get('PARTYDECK_SESSION_SPLIT') != 'horizontal'
            or os.environ.get('PARTYDECK_SCREEN_PLAYERS') != '2'):
        return 100
    value = os.environ.get(HORIZONTAL_HUD)
    return next((n for n in HORIZONTAL_HUD_SCALES if str(n) == value), 100)


def private_lan():
    return (os.environ.get('PARTYDECK_SESSION_PLAYERS') in ('2', '3', '4')
            and bool(os.environ.get('PARTYDECK_PRIVATE_LAN_IP')) and bool(os.environ.get(PEERS)))


def _preference(data, name):
    if not data.startswith(b'WINE REGISTRY Version 2\n'):
        raise ValueError('unknown Wine registry')
    section = re.search(rb'^\[' + re.escape(WINE_PREFS) + rb'\][^\n]*\n(.*?)(?=^\[|\Z)',
                        data, re.I | re.S | re.M)
    if section:
        line = re.compile(rb'^"' + re.escape(name.encode()) + rb'"=([^\r\n]*)\r?\n?', re.I | re.M)
        return line.search(data, section.start(1), section.end(1))


def _set_preference(player, prefix, wine, name, setting):
    """Use the selected Wine server so a live wineserver sees the preference."""
    from partydeck_display import import_wine_registry, patch_wine_setting
    from partydeck_borderlands2 import write_bytes

    registry = prefix/'user.reg'
    if registry.is_symlink() or not (prefix/'drive_c').is_dir():
        raise ValueError('invalid player prefix')
    if wine:
        sections = ['Windows Registry Editor Version 5.00',
                    f'[HKEY_CURRENT_USER\\{PREFS}]\r\n"{name}"={setting}']
        try:
            import_wine_registry(wine, prefix, player, sections, 64)
            return 'Wine'
        except (OSError, subprocess.SubprocessError) as error:
            print(f'PartyDeck Element TD 2: reg import failed ({error})', flush=True)
    # Cold prefix fallback. Never enumerate player profiles or other runners.
    before = registry.read_bytes()
    if not before.startswith(b'WINE REGISTRY Version 2\n'):
        raise ValueError('unknown Wine registry')
    if setting == '-':
        entry = _preference(before, name)
        after = before[:entry.start()] + before[entry.end():] if entry else before
    else:
        after = patch_wine_setting(before, WINE_PREFS, name.encode(), setting.encode())
    if after != before:
        write_bytes(registry, after)
    return 'user.reg'


def set_lan_region(player, prefix, wine):
    return _set_preference(player, prefix, wine, 'Region_h3293978493', 'dword:00000006')


def guest_music_request(player):
    """True to mute, False to restore, None outside a managed guest launch."""
    if (player.name in ('j2', 'j3', 'j4')
            and os.environ.get('PARTYDECK_SESSION_PLAYERS') in ('2', '3', '4')):
        return {'1': True, '0': False}.get(os.environ.get(MUTE_MUSIC))


def _volume(value):
    # Unity 2021 stores this slider as an eight-byte double with registry type 4.
    # A missing preference ('-' in a .reg import) means the game's own default.
    if value == b'-':
        return '-'
    if re.fullmatch(rb'hex\(4\):[0-9a-f]{2}(?:,[0-9a-f]{2}){7}', value, re.I):
        raw = bytes.fromhex(value[7:].decode().replace(',', ''))
        if 0 <= struct.unpack('<d', raw)[0] <= 1:
            return value.decode('ascii').lower()
    raise ValueError('unsupported Element TD 2 music volume')


def configure_guest_music(player, prefix, wine):
    from partydeck_borderlands2 import write_bytes

    mute = guest_music_request(player)
    backup = prefix/'.partydeck-element-td2-music'
    if mute is None:
        return
    registry = prefix/'user.reg'
    if (registry.is_symlink() or (registry.exists() and not registry.is_file())
            or backup.is_symlink() or not (prefix/'drive_c').is_dir()
            or (backup.exists() and (not backup.is_file() or backup.stat().st_size > 32))):
        raise ValueError('invalid player music settings')
    saved = _volume(backup.read_bytes()) if backup.is_file() else None
    if not mute and saved is None:
        return
    entry = _preference(registry.read_bytes(), MUSIC) if registry.exists() else None
    current = _volume(entry[1]) if entry else '-'
    if mute:
        if current == SILENT:
            print(f'PartyDeck Element TD 2 {player.name.upper()} music already muted', flush=True)
            return
        # Keep the original value alongside this player's active runner only.
        write_bytes(backup, current.encode('ascii'))
        target = SILENT
    elif current == SILENT:
        target = saved
    else:
        # A later manual change in the game takes precedence.
        backup.unlink()
        return
    method = _set_preference(player, prefix, wine, MUSIC, target)
    if not mute:
        backup.unlink()
    action = 'muted' if mute else 'restored'
    print(f'PartyDeck Element TD 2 {player.name.upper()} music {action} ({method})', flush=True)


def prepare_invites(base, rom):
    """Fetch once on the parent side, only for games with an existing LAN setup."""
    from partydeck_dependencies import GOLDBERG_X64, prepare_goldberg
    from partydeck_mod_inventory import listing

    try:
        if not GOLDBERG_X64.path(base).is_file():
            # Only inspect the archive listing on a cache miss. Never extract the game.
            directories = {}
            for name in listing(rom):
                if 'steam_settings/' in name and Path(name).parent.match(LAN_PLUGIN/'steam_settings'):
                    path = Path(name)
                    directories.setdefault(path.parent, set()).add(path.name)
            required = {'configs.user.ini', 'configs.main.ini', 'steam_appid.txt'}
            if not any(required <= names for names in directories.values()):
                return
        prepare_goldberg(base, 'Element TD 2')
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print(tr('Element TD 2 conserve son module LAN local ({p0}).', p0=error), flush=True)


def mount_invites(settings):
    """Use the verified invite-capable DLL only over an existing local LAN plugin."""
    from partydeck_dependencies import GOLDBERG_X64, ensure

    dll = settings.parent/GOLDBERG_X64.filename
    app = settings/'steam_appid.txt'
    if (not dll.is_file() or dll.is_symlink() or not app.is_file() or app.is_symlink()
            or app.read_bytes().strip() != b'1018830'):
        return 'unrecognized'
    original = dll.read_bytes()
    if ACCEPT_INVITE.encode() not in original:
        return 'unrecognized'
    if hashlib.sha256(original).hexdigest() == GOLDBERG_X64.sha256:
        return 'bundled'
    try:
        library = ensure(Path(__file__).resolve().parent, GOLDBERG_X64, fetch=False)
        subprocess.run(['mount', '--bind', str(library), str(dll)], check=True)
        return 'PartyDeck'
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print(f'PartyDeck Element TD 2: original LAN plugin ({error})', flush=True)
        return 'bundled' if SEND_INVITE.encode() in original else 'unavailable'


def lan_settings(player, settings, peers):
    """Only configure the local multiplayer backend when already present."""
    from partydeck_borderlands2 import decode, patch_ini
    from partydeck_l4d2 import ACCOUNT_MAX, STEAM64_BASE, player_id, valid_id, value

    user, main = settings/'configs.user.ini', settings/'configs.main.ini'
    if (settings.resolve() != settings or not user.is_file() or not main.is_file()
            or user.is_symlink() or main.is_symlink()):
        return {}
    text, codec = decode(user.read_bytes())
    seed = value(text, 'user::general', 'account_steamid') or ''
    seed = re.split('[#;]', seed, 1)[0].strip()
    if not valid_id(seed):
        digest = hashlib.sha256(os.fsencode(player.parent)).digest()
        seed = str(STEAM64_BASE + int.from_bytes(digest[:8], 'big') % ACCOUNT_MAX + 1)
    index = int(player.name[1:]) - 1
    if not 1 <= len(peers) <= 3 or not 0 <= index <= len(peers):
        raise ValueError('invalid LAN player count')
    ids = [player_id(seed, slot) for slot in range(len(peers) + 1)]
    general = {'account_steamid': ids[index], 'account_name': f'PartyDeck J{index + 1}'}
    # Empty files mean "anyone". Only invite the other seats, in either direction.
    invitations = ''.join(f'{ident}\n' for ident in ids if ident != ids[index]).encode('ascii')
    user_data = patch_ini(text, {'user::general': general}).encode(codec)
    text, codec = decode(main.read_bytes())
    main_data = patch_ini(text, {'main::connectivity': {'disable_networking': '0'}}).encode(codec)
    return {user.name: user_data, main.name: main_data,
            SEND_INVITE: invitations, ACCEPT_INVITE: invitations,
            'custom_broadcasts.txt': ''.join(f'{ip}\n' for ip in peers).encode('ascii')}


def prepare_lan(player, directory, prefix, wine):
    from partydeck_private_lan import verify_offline
    from partydeck_managed_mods import private_directory, activate

    own = IPv4Address(os.environ['PARTYDECK_PRIVATE_LAN_IP'])
    peers = sorted(set(map(IPv4Address, os.environ[PEERS].split(','))))
    if (len(peers) != int(os.environ['PARTYDECK_SESSION_PLAYERS']) - 1 or own in peers
            or any(not ip.is_private or ip.is_loopback for ip in [own, *peers])):
        raise ValueError('invalid private LAN')
    verify_offline()
    label = f'PartyDeck Element TD 2 {player.name.upper()}'
    try:
        method = set_lan_region(player, prefix, wine)
        print(f'{label} LAN region=6 ({method})', flush=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'{label}: choose the LAN region manually ({error})', flush=True)

    settings = directory/LAN_PLUGIN/'steam_settings'
    files = lan_settings(player, settings, peers)
    if not files:
        print(f'{label}: no local LAN settings found', flush=True)
        return
    view = private_directory(player, 'element-td2', settings, set(files))
    for name, data in files.items():
        (view/name).write_bytes(data)
    activate(view, settings)
    backend = mount_invites(settings)
    print(f'{label} LAN {own} -> {", ".join(map(str, peers))} invites={backend}', flush=True)


def prepare(player, directory, prefix, wine):
    from partydeck_umu import remember_game_mounts

    exe = directory/'Element TD 2.exe'
    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or not re.fullmatch('j[1-4]', player.name) or player.resolve() != player
            or not exe.is_file() or exe.resolve() != exe or not directory.is_relative_to(prefix)):
        raise ValueError('invalid private Element TD 2 directory')
    with remember_game_mounts(directory, player, exe.name):
        try:
            configure_guest_music(player, prefix, wine)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f'PartyDeck Element TD 2: music setting skipped ({error})', flush=True)
        if private_lan():
            try:
                prepare_lan(player, directory, prefix, wine)
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
                print(f'PartyDeck Element TD 2: LAN setup skipped ({error})', flush=True)
        icons = os.environ.get(PAD_HUD) == '1'
        horizontal = horizontal_hud_scale()
        if vertical_pair() or horizontal > 100 or icons:
            from partydeck_element_td2_ui import fit_interface
            try:
                fit_interface(player, directory, int(os.environ.get('PARTYDECK_PLAYER_WIDTH', 0)),
                              int(os.environ.get('PARTYDECK_PLAYER_HEIGHT', 0)),
                              vertical=vertical_pair(), icons=icons, horizontal_scale=horizontal)
            except ValueError as error:
                print(f'PartyDeck Element TD 2: original interface ({error})', flush=True)


def install_hook(base, player):
    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or not (vertical_pair() or horizontal_hud_scale() > 100
                    or private_lan() or guest_music_request(player) is not None or os.environ.get(PAD_HUD) == '1')):
        return
    from partydeck_anchor import instrument_native
    from partydeck_profiles import atomic_write

    binary = Path(shutil.which('batocera-wine') or '/usr/bin/batocera-wine').resolve()
    launcher = player/'batocera-wine-element-td2'
    hook = [sys.executable, str(base/'partydeck_element_td2.py'), str(player)]
    try:
        source = instrument_native(binary.read_text(), hook, prefix_argument=True, wine_argument=True)
        atomic_write(launcher, source, 0o755)
        subprocess.run(['bash', '-n', str(launcher)], check=True)
        subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Element TD 2: native launcher unchanged ({error})', flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--keyboard-layout']:
        print(display_layout())
        sys.exit(0)
    try:
        player, directory, prefix, wine = sys.argv[1:]
        prepare(Path(player), Path(directory).resolve(), Path(prefix).resolve(), wine)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Element TD 2: launch settings unavailable ({error})', flush=True)
