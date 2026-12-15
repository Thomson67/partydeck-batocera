"""One opt-in Quick Join attempt in a private two-player Dying Light session."""
import ctypes as C
from functools import lru_cache
import os
import re
import subprocess
import time

# A short coloured rule on the health panel and on the two actual buttons.
# Its centre band identifies the control without OCR or translated labels.
# Only the guest needs menu rules. Unrecognised game resources stay untouched.
PAUSE_FILE = 'data/menu/scr/menuingame.xui'
MATCH_FILE = 'data/menu/scr/menumultiplayer.xui'
CONTROLS = {
    'play': ('HUD_DI', 'HudHealthIndicator', 'HudHealthIndicator', 'ffffff'),
    'pause': ('MenuIngame', 'G_MenuGroup/stack/B_Multiplayer', 'UiButtonMainDi', 'ffff00'),
    'quick': ('MenuMultiplayer', 'G_MenuGroup/G_Buttons/B_QuickJoin', 'UiButtonMainDi', '00ff00'),
}


def mark(data, stage):
    from partydeck_dying_hud import blocks_for

    scene, target, kind, color = CONTROLS[stage]
    paths = {target, 'health_wrap/' + target} if stage == 'play' else {target}
    found = [(end, p) for key, _, end, p in blocks_for(data, scene, paths) if key in paths]
    if (len(found) != 1 or found[0][1].findtext('ClassOverride') != kind
            or b'PartyDeckJoin' in data):
        raise ValueError(f'unknown {scene} control')
    pos, properties = found[0]
    if stage != 'play' and float(properties.findtext('Height', '0')) != 54:
        raise ValueError('unknown button height')
    y = -5 if stage == 'play' else 2
    pieces = []
    for i, rgb in enumerate(('00ffff', 'ff00ff', color, 'ff00ff', '00ffff')):
        pieces.append(f'<MyImage><Properties><Id>PartyDeckJoin{i}</Id><Width>6</Width>'
                      f'<Height>5</Height><Position>{3+i*6},{y},0</Position>'
                      f'<ImagePath>white</ImagePath><Color>0xff{rgb}</Color></Properties></MyImage>')
    return data[:pos] + ''.join(pieces).encode('ascii') + data[pos:]


def marked_scenes(scenes, changes, role):
    from partydeck_dying_hud import HUD_FILE

    targets = {HUD_FILE: 'play'}
    if role == 'guest':
        targets.update({PAUSE_FILE: 'pause', MATCH_FILE: 'quick'})
    if targets.keys() - scenes.keys():
        raise ValueError('missing join scenes')
    result = {}
    for key, stage in targets.items():
        path, data = changes.get(key, scenes[key])
        result[key] = (path, mark(data, stage))
    return result


# Little-endian BGRX. Allow slight colour changes and a blended pixel at edges.
def band(rgb):
    pixel = b''.join(rb'[\x98-\xff]' if c == '1' else rb'[\x00-\x63]' for c in rgb[::-1])
    return b'(?:' + pixel + rb'.){2,40}'


def pattern(middle):
    return re.compile(rb'(?:.{4}){0,2}'.join(map(band, ('011', '101', middle, '101', '011'))), re.S)


PATTERNS = {s: pattern(rgb) for s, rgb in (('play', '111'), ('pause', '110'), ('quick', '010'))}


def locate(frame, stride, stage):
    """Require a single unambiguous strip on at least two scanlines."""
    hits = []
    for match in PATTERNS[stage].finditer(frame):
        y, left = divmod(match.start(), stride)
        edge, right = divmod(match.end(), stride)
        if edge != y or left % 4 or (right-left) < 4*12:
            continue
        x, width = (right + left)//8, (right-left)//4
        if hits and (abs(x-hits[0][0]) > 3 or y-hits[-1][1] > 2):
            return None
        hits.append((x, y, width))
    if len(hits) >= 2:
        x, y, width = hits[len(hits)//2]
        return x, y + round(width * .72) if stage != 'play' else y
    return None


class Image(C.Structure):
    _fields_ = [('width', C.c_int), ('height', C.c_int), ('xoffset', C.c_int), ('format', C.c_int),
                ('data', C.c_void_p), ('order', C.c_int), ('unit', C.c_int), ('bits', C.c_int),
                ('pad', C.c_int), ('depth', C.c_int), ('stride', C.c_int), ('bpp', C.c_int)]


@lru_cache(maxsize=1)
def library():
    lib = C.CDLL('libX11.so.6')
    display, window, integer = C.c_void_p, C.c_ulong, C.c_int
    lib.XOpenDisplay.argtypes = [C.c_char_p]
    lib.XOpenDisplay.restype = display
    lib.XCloseDisplay.argtypes = [display]
    lib.XGetImage.argtypes = [display, window, integer, integer, C.c_uint, C.c_uint, window, integer]
    lib.XGetImage.restype = C.POINTER(Image)
    lib.XDestroyImage.argtypes = [C.POINTER(Image)]
    return lib


def read_marker(env, window, width, height, stage):
    # Kept in a separate process: Xlib can exit if Gamescope closes a display.
    lib = library()
    if 'XAUTHORITY' in env:
        os.environ['XAUTHORITY'] = env['XAUTHORITY']
    else:
        os.environ.pop('XAUTHORITY', None)
    display = lib.XOpenDisplay(env['DISPLAY'].encode('ascii'))
    if not display:
        return None
    try:
        # All three widgets are on the left of the 16:9 canvas.
        w, h = width//2, height*2//3
        image = lib.XGetImage(display, window, 0, 0, w, h, 0xffffffff, 2)
        if not image:
            return None
        try:
            frame = image.contents
            if (frame.bpp, frame.order, frame.stride) != (32, 0, 4*w):
                return None
            return locate(C.string_at(frame.data, h*frame.stride), frame.stride, stage)
        finally:
            lib.XDestroyImage(image)
    finally:
        lib.XCloseDisplay(display)


class Seat:
    def __init__(self, env):
        self.env = env

    def x(self, *args):
        return subprocess.check_output(['xdotool', *args], env=self.env, text=True,
                                       stderr=subprocess.DEVNULL, timeout=1).strip()

    def focused(self):
        window = self.x('getwindowfocus')
        if not window.isdecimal():
            return None
        title = self.x('getwindowname', window)
        if not re.match(r'^Dying Light($|[ :\-])', title, re.I):
            games = self.x('search', '--onlyvisible', '--class', r'^DyingLightGame(\.exe)?$')
            if window not in games.split():
                return None
        return window

    def observe(self, stage):
        try:
            window = self.focused()
            if not window:
                return None
            geometry = dict(line.split('=', 1) for line in
                            self.x('getwindowgeometry', '--shell', window).splitlines() if '=' in line)
            w, h = int(geometry['WIDTH']), int(geometry['HEIGHT'])
            if not (320 <= w <= 7680 and 240 <= h <= 4320):
                return None
            point = read_marker(self.env, int(window), w, h, stage)
            if point and geometry.get('X') == geometry.get('Y') == '0':
                return window, *point
        except (subprocess.SubprocessError, KeyError, ValueError):
            return None

    def activate(self, stage, target):
        window, x, y = target
        if self.focused() != window or self.observe(stage) != target:
            return False
        if stage == 'play':
            self.x('key', '--delay', '85', 'Escape')
        else:
            self.x('mousemove', '--window', window, str(x), str(y))
            time.sleep(.2)
            if self.observe(stage) != target or self.focused() != window:
                return False
            cursor = dict(line.split('=', 1) for line in
                          self.x('getmouselocation', '--shell').splitlines() if '=' in line)
            if (abs(int(cursor.get('X', -999)) - x) > 3 or abs(int(cursor.get('Y', -999)) - y) > 3):
                return False
            self.x('click', '1')
        return True


def attempt(host, guest, active, wait=time.sleep):
    # Never choose a save, dismiss a dialog, or loop through a failed join.
    for stage, limit, interval in [('play', 600, 1), ('pause', 24, .3), ('quick', 24, .3)]:
        previous = None
        for _ in range(limit):
            if not active():
                return False
            target = guest.observe(stage)
            if target and not host.observe('play'):
                target = None
            if target and target == previous:
                if not active() or not guest.activate(stage, target):
                    print(f'PartyDeck Dying Light auto-join: {stage} interrupted, use matchmaking', flush=True)
                    return False
                print(f'PartyDeck Dying Light auto-join: {stage}', flush=True)
                break
            previous = target
            wait(interval)
        else:
            print(f'PartyDeck Dying Light auto-join: {stage} not confirmed, use matchmaking', flush=True)
            return False
        wait(.5)
    return True


def run(host, states, get_env):
    # These are the two private Xwayland displays from the current session.
    parent = os.getppid()

    def active():
        return parent > 1 and os.getppid() == parent and all(s.with_suffix('.display').is_file() for s in states)

    if host not in (1, 2) or [s.parent.name for s in states] != ['j1', 'j2']:
        return
    for _ in range(120):
        if os.getppid() != parent:
            return
        if active():
            break
        time.sleep(1)
    else:
        return
    envs = [get_env(s) for s in states]
    if not all(envs) or len({e['DISPLAY'].split('.')[0] for e in envs}) != 2:
        return
    print(f'PartyDeck Dying Light auto-join: J{3-host} -> J{host}, waiting for gameplay', flush=True)
    attempt(Seat(envs[host-1]), Seat(envs[2-host]), active)
