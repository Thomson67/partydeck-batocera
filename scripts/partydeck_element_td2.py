"""Element TD 2: route each pad through the input backend of its own Gamescope."""
from contextlib import ExitStack, contextmanager
import errno
import fcntl
import math
import os
from pathlib import Path
import re
import select
import struct
import threading
import time

from partydeck_i18n import tr


ADAPTER = 'element-td2'
LABEL = 'Element TD 2 · Pad2Key'
SPEEDS = (50, 75, 100, 125, 150, 175, 200)
VERTICAL_MODES = {'full': 'Pleine hauteur (largeur mini 1280 px)',
                  'fit': '16:9 avec bandes noires',
                  'native': 'Résolution native'}


def matches(rom):
    return bool(re.match(r'^element[\s._-]*(td|tower[\s._-]*defen[cs]e)[\s._-]*2(?![a-z0-9])',
                         rom.stem, re.I))


def defaults():
    return dict(cursor_speed=100, vertical_mode='full', private_lan=True)


def validate(options):
    if options is None:
        return defaults()
    if (not isinstance(options, dict) or type(options.get('private_lan', True)) is not bool
            or type(options.get('cursor_speed', 100)) is not int
            or options.get('cursor_speed', 100) not in SPEEDS
            or not isinstance(options.get('vertical_mode', 'full'), str)
            or options.get('vertical_mode', 'full') not in VERTICAL_MODES):
        raise ValueError(tr('Réglages d’Element TD 2 invalides.'))
    return {**defaults(), **options}


def vertical_size(width, height, mode):
    """Keep the lobby at least 1280 pixels wide inside the player's tile."""
    if mode == 'native' or width * 9 >= height * 16:
        return width, height
    inner_width = max(width, 1280)
    # Some UI layouts scale with aspect ratio even on a larger virtual desktop.
    # Offer a landscape desktop fitted inside the tile for these layouts.
    if mode == 'fit':
        return inner_width, round(inner_width * 9 / 16)
    return inner_width, round(height * inner_width / width)


# The supplied actions_player1 mapping, repeated locally for each controller.
# Batocera names buttons by position: B is south, A is east.
BUTTONS = {304: 'BTN_LEFT', 305: 'BTN_RIGHT', 315: 'KEY_ESC',
           544: 'KEY_UP', 545: 'KEY_DOWN', 546: 'KEY_LEFT', 547: 'KEY_RIGHT'}
HAT = {16: ('KEY_LEFT', 'KEY_RIGHT'), 17: ('KEY_UP', 'KEY_DOWN')}
KEYS = {'KEY_UP': 103, 'KEY_DOWN': 108, 'KEY_LEFT': 105, 'KEY_RIGHT': 106, 'KEY_ESC': 1}
MOUSE = {'BTN_LEFT': 272, 'BTN_RIGHT': 273}
EVENT = struct.Struct('@llHHi')
ABSINFO = struct.Struct('=6i')


def stick(value, low, high):
    return max(-1., min(1., (2 * value - low - high) / (high - low)))


class Pad:
    """Linux input events, without taking exclusive ownership from HK+Start."""
    def __init__(self, fd):
        self.fd = fd
        self.dropped = False
        self.refresh()

    def refresh(self):
        # EVIOCGKEY and EVIOCGABS also recover the state after SYN_DROPPED.
        bits = bytearray(96)
        fcntl.ioctl(self.fd, 0x80604518, bits, True)
        self.keys = {code for code in (*BUTTONS, 314, 316) if bits[code // 8] & (1 << (code % 8))}
        self.axes, self.bounds = {}, {}
        for axis in (0, 1, *HAT):
            info = bytearray(ABSINFO.size)
            try:
                fcntl.ioctl(self.fd, 0x80184540 + axis, info, True)
            except OSError as exc:
                if axis not in HAT or exc.errno != errno.EINVAL:
                    raise
                # Some controllers report the D-pad only as BTN_DPAD_*.
                self.axes[axis] = 0
                continue
            value, low, high, _, _, _ = ABSINFO.unpack(info)
            if axis in (0, 1):
                if low >= high:
                    raise ValueError('missing left stick')
                self.bounds[axis] = low, high
            self.axes[axis] = value

    def event(self, kind, code, value):
        if kind == 0:  # EV_SYN
            if code == 3:
                self.dropped = True
            elif code == 0:
                if self.dropped:
                    self.refresh()
                    self.dropped = False
                return True
        elif kind == 1:  # EV_KEY
            (self.keys.add if value else self.keys.discard)(code)
        elif kind == 3 and code in self.axes:  # EV_ABS
            self.axes[code] = value
        return False

    def actions(self):
        down = {BUTTONS[k] for k in self.keys if k in BUTTONS}
        if self.keys.intersection((314, 316)):  # Select or Guide + Start
            down.discard('KEY_ESC')
        for axis, pair in HAT.items():
            if self.axes[axis]:
                down.add(pair[int(self.axes[axis] > 0)])
        return down

    def velocity(self, speed):
        x, y = (stick(self.axes[i], *self.bounds[i]) for i in (0, 1))
        radius = math.hypot(x, y)
        if radius <= .18:
            return 0., 0.
        # Radial dead zone and a fine low-speed range for tower placement.
        scale = speed * ((min(radius, 1.) - .18) / .82) ** 2 / radius
        return x * scale, y * scale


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
            for axis in (0, 1):
                fcntl.ioctl(fd, UI_SET_RELBIT, axis)
            buttons = (*MOUSE.values(), 274)
        else:
            # udev identifies keyboards by the first block of key capabilities.
            # Only the arrow keys and Escape are actually sent.
            buttons = set(range(1, 32)).union(KEYS.values())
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
    def __init__(self, name, stream, keyboard, mouse, speed):
        self.name, self.stream, self.speed = name, stream, speed
        self.keyboard, self.mouse = keyboard, mouse
        self.nodes = (str(keyboard.node), str(mouse.node))
        self.held = set()
        self.stopped = threading.Event()
        self.worker = threading.Thread(target=self.run, name=f'Pad2Key-{name}', daemon=True)

    def send(self, down, dx=0, dy=0):
        if down == self.held and not (dx or dy):
            return
        changed = self.held ^ down
        keys = [(1, KEYS[k], int(k in down)) for k in changed if k in KEYS]
        buttons = [(1, MOUSE[k], int(k in down)) for k in changed if k in MOUSE]
        motion = [(2, axis, value) for axis, value in enumerate((dx, dy)) if value]
        self.keyboard.send(keys)
        self.mouse.send(motion + buttons)
        self.held = down

    def start(self):
        # Called after Gamescope has published its display, before Wine starts.
        if not self.keyboard.grabbed() or not self.mouse.grabbed():
            raise RuntimeError(tr('Pad2Key indisponible pour {p0}.', p0=self.name))
        self.pad = Pad(self.stream.fileno())
        self.worker.start()
        print(f'PartyDeck Pad2Key {self.name} {self.stream.name} -> Gamescope libinput '
              f'{self.keyboard.node} + {self.mouse.node}', flush=True)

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
        pointer = Pointer()
        down, velocity = pad.actions(), pad.velocity(self.speed)
        self.send(down)
        last = time.monotonic()
        while not self.stopped.is_set():
            timeout = max(0., last + 1 / 120 - time.monotonic()) if any(velocity) else .1
            readable = select.select([stream], [], [], timeout)[0]
            now = time.monotonic()
            if not any(velocity) or now - last >= 1 / 120:
                self.send(down, *pointer.step(velocity, now - last))
                last = now
            if readable:
                events = stream.read(EVENT.size * 64)
                if not events:
                    break
                for _, _, kind, code, value in EVENT.iter_unpack(events):
                    if pad.event(kind, code, value):
                        down, velocity = pad.actions(), pad.velocity(self.speed)
                        self.send(down)


@contextmanager
def controls(player, node, percent, width, height):
    name = player.name.upper()
    with ExitStack() as resources:
        try:
            stream = resources.enter_context(open(node, 'rb', buffering=0))
            keyboard = Device(resources, name, 'KEYBOARD')
            mouse = Device(resources, name, 'MOUSE')
        except OSError as exc:
            raise RuntimeError(tr('Pad2Key indisponible pour {p0}.', p0=name) + ' ' + str(exc)) from exc
        seat = Controls(name, stream, keyboard, mouse, .7 * max(width, height) * percent / 100)
        resources.callback(seat.stop)
        yield seat
