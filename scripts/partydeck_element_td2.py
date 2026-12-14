"""Element TD 2: one controller and one XTEST connection per Wine sandbox."""
from contextlib import contextmanager
import ctypes as C
import errno
import fcntl
import math
import os
import re
import select
import signal
import struct
import subprocess
import sys
import time

from partydeck_i18n import tr


ADAPTER = 'element-td2'
LABEL = 'Element TD 2 · Pad2Key'
PAD = 'PARTYDECK_ELEMENT_PAD'
SPEEDS = (50, 75, 100, 125, 150, 175, 200)


def matches(rom):
    return bool(re.match(r'^element[\s._-]*(td|tower[\s._-]*defen[cs]e)[\s._-]*2(?![a-z0-9])',
                         rom.stem, re.I))


def defaults():
    return dict(cursor_speed=100, private_lan=True)


def validate(options):
    if options is None:
        return defaults()
    if (not isinstance(options, dict) or type(options.get('private_lan', True)) is not bool
            or type(options.get('cursor_speed', 100)) is not int
            or options.get('cursor_speed', 100) not in SPEEDS):
        raise ValueError(tr('Réglages d’Element TD 2 invalides.'))
    return {**defaults(), **options}


# The supplied actions_player1 mapping, repeated locally for each controller.
# Batocera names buttons by position: B is south, A is east.
BUTTONS = {304: 'BTN_LEFT', 305: 'BTN_RIGHT', 315: 'KEY_ESC',
           544: 'KEY_UP', 545: 'KEY_DOWN', 546: 'KEY_LEFT', 547: 'KEY_RIGHT'}
HAT = {16: ('KEY_LEFT', 'KEY_RIGHT'), 17: ('KEY_UP', 'KEY_DOWN')}
KEYSYMS = {'KEY_UP': 0xff52, 'KEY_DOWN': 0xff54, 'KEY_LEFT': 0xff51,
           'KEY_RIGHT': 0xff53, 'KEY_ESC': 0xff1b}
MOUSE = {'BTN_LEFT': 1, 'BTN_RIGHT': 3}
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


class Display:
    def __init__(self, name):
        if not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', name):
            raise ValueError('missing nested X display')
        x = self.x = C.CDLL('libX11.so.6')
        test = self.test = C.CDLL('libXtst.so.6')
        ptr = C.c_void_p
        x.XOpenDisplay.argtypes = [C.c_char_p]
        x.XOpenDisplay.restype = ptr
        x.XFlush.argtypes = x.XCloseDisplay.argtypes = [ptr]
        x.XKeysymToKeycode.argtypes = [ptr, C.c_ulong]
        x.XKeysymToKeycode.restype = C.c_ubyte
        test.XTestQueryExtension.argtypes = [ptr] + [C.POINTER(C.c_int)] * 4
        test.XTestFakeKeyEvent.argtypes = test.XTestFakeButtonEvent.argtypes = [
            ptr, C.c_uint, C.c_int, C.c_ulong]
        test.XTestFakeRelativeMotionEvent.argtypes = [ptr, C.c_int, C.c_int, C.c_ulong]
        self.display = x.XOpenDisplay(name.encode('ascii'))
        if not self.display:
            raise RuntimeError('XOpenDisplay ' + name)
        if not test.XTestQueryExtension(self.display, *(C.byref(C.c_int()) for _ in range(4))):
            x.XCloseDisplay(self.display)
            raise RuntimeError('XTEST ' + name)
        self.codes = {k: x.XKeysymToKeycode(self.display, v) for k, v in KEYSYMS.items()}
        if not all(self.codes.values()):
            x.XCloseDisplay(self.display)
            raise RuntimeError('X11 keymap ' + name)
        self.held = set()

    def send(self, down, dx=0, dy=0):
        if down == self.held and not (dx or dy):
            return
        for action in self.held ^ down:
            if action in MOUSE:
                self.test.XTestFakeButtonEvent(self.display, MOUSE[action], action in down, 0)
            else:
                self.test.XTestFakeKeyEvent(self.display, self.codes[action], action in down, 0)
        self.held = down
        if dx or dy:
            self.test.XTestFakeRelativeMotionEvent(self.display, dx, dy, 0)
        self.x.XFlush(self.display)

    def close(self):
        self.send(set())
        self.x.XCloseDisplay(self.display)


def run(node, percent):
    if (not re.fullmatch(r'/dev/input/event[0-9]+', node) or percent not in SPEEDS
            or not os.environ.get('PARTYDECK_PRIVATE_PLAYER')):
        raise ValueError('invalid private controller')
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with open(node, 'rb', buffering=0) as stream:
        pad = Pad(stream.fileno())
        pointer = Pointer()
        extent = max(int(os.environ['PARTYDECK_PLAYER_' + axis]) for axis in ('WIDTH', 'HEIGHT'))
        speed = .7 * extent * percent / 100
        display = Display(os.environ['DISPLAY'])
        try:
            down, velocity = pad.actions(), pad.velocity(speed)
            display.send(down)
            print('ready', flush=True)
            last = time.monotonic()
            while running:
                timeout = max(0., last + 1 / 120 - time.monotonic()) if any(velocity) else .25
                readable = select.select([stream], [], [], timeout)[0]
                now = time.monotonic()
                if not any(velocity) or now - last >= 1 / 120:
                    display.send(down, *pointer.step(velocity, now - last))
                    last = now
                if readable:
                    events = stream.read(EVENT.size * 64)
                    if not events:
                        break
                    for _, _, kind, code, value in EVENT.iter_unpack(events):
                        if pad.event(kind, code, value):
                            down, velocity = pad.actions(), pad.velocity(speed)
                            display.send(down)
        finally:
            display.close()


@contextmanager
def controls(player, settings):
    # enter_sandbox already validated DISPLAY against the outer desktop. Only
    # the assigned event node is mounted in this player's /dev/input.
    node = os.environ.pop(PAD, '')
    if not node:
        yield  # physical keyboard/mouse player
        return
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player):
        raise RuntimeError(tr('Pad2Key indisponible pour {p0}.', p0=player.name.upper()))
    proc = subprocess.Popen([sys.executable, __file__, node, str(settings['cursor_speed'])],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    try:
        if not select.select([proc.stdout], [], [], 5)[0] or proc.stdout.readline() != b'ready\n':
            raise RuntimeError(tr('Pad2Key indisponible pour {p0}.', p0=player.name.upper()))
        print(f"PartyDeck Pad2Key {player.name.upper()} {node} -> {os.environ['DISPLAY']}", flush=True)
        yield
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == '__main__':
    run(sys.argv[1], int(sys.argv[2]))
