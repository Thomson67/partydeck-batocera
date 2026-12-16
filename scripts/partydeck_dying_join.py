"""One opt-in Quick Join attempt in a private two-player Dying Light session."""
import ctypes as C
from functools import lru_cache
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET

# The centre band identifies a control without OCR or translated labels.
PAUSE_FILE = 'data/menu/scr/menuingame.xui'
MATCH_FILE = 'data/menu/scr/menumultiplayer.xui'
CONTROLS = {
    'play': ('HUD_DI', 'HudHealthIndicator', 'HudHealthIndicator', 'ffffff'),
    'pause': ('MenuIngame', 'G_MenuGroup/stack/B_Multiplayer', 'UiButtonMainDi', 'ffff00'),
    'quick': ('MenuMultiplayer', 'G_MenuGroup/G_Buttons/B_QuickJoin', 'UiButtonMainDi', '00ff00'),
}
VISUALS = {'pause': 'PartyDeckMatchV', 'quick': 'PartyDeckQuickV'}
MENU_COLORS = {'pause': 'ff0000', 'quick': '0000ff'}
DIALOG_COLOR = '00ffff'
DISABLED_COLOR = '000000'
DIALOGS = {'data/menu/scr/' + name.lower() + '.xui': name for name in (
    'MenuTimeFreezingTutorial', 'MenuIngameDialog', 'MenuMessageBrief',
    'MenuDLCStart', 'MenuDLCSummary', 'MenuExclusiveContent')}
DIALOGS['data/menu/scr/menuyesnodialog.xui'] = 'MenuYesNoDialogDw'
# Consecutive clear samples, not a timer started when the campaign loads.
PLAY_SAMPLES = 6


def marker(color, width, height, y, x=3):
    pieces = []
    for i, rgb in enumerate(('00ffff', 'ff00ff', color, 'ff00ff', '00ffff')):
        pieces.append(f'<MyImage><Properties><Id>PartyDeckJoin{i}</Id><Width>{width}</Width>'
                      f'<Height>{height}</Height><Position>{x+i*width},{y},0</Position>'
                      '<KeepWidthOnParentSizeChange>true</KeepWidthOnParentSizeChange>'
                      '<KeepHeightOnParentSizeChange>true</KeepHeightOnParentSizeChange>'
                      '<KeepPosXOnParentSizeChange>true</KeepPosXOnParentSizeChange>'
                      '<KeepPosYOnParentSizeChange>true</KeepPosYOnParentSizeChange>'
                      f'<ImagePath>white</ImagePath><Color>0xff{rgb}</Color></Properties></MyImage>')
    return ''.join(pieces).encode('ascii')


def mark_dialog(data, scene):
    """Veto input while a modal is drawn, even if health is visible behind it."""
    from partydeck_dying_hud import blocks_for

    blocks = blocks_for(data, scene, ())
    if b'PartyDeckJoin' in data:
        raise ValueError(f'duplicate {scene} marker')
    stop = data.rindex(b'</XuiScene>')
    if scene == 'MenuTimeFreezingTutorial':
        # G_Content fades as a unit and contains all variants of this dialog.
        if [key for key, *_ in blocks] != ['G_Content']:
            raise ValueError('unknown tutorial layout')
        stop = data.rindex(b'</XuiGroup>', 0, stop)
    if data[:stop].rstrip().endswith(b'</Timelines>'):
        stop = data.rindex(b'<Timelines>', 0, stop)
    return data[:stop] + marker(DIALOG_COLOR, 8, 8, 50, x=70) + data[stop:]


def button_state(original, color):
    """Follow the game's own disabled states, including focus on a grey button."""
    frames = original.findall('AdvGroup/Timelines/NamedFrames/NamedFrame')
    times = {f.findtext('Name'): int(f.findtext('Time', '-1')) for f in frames}
    states = ('Normal', 'EndFocusSel', 'NormalDisable', 'FocusDisable', 'EndFocusDisable')
    ticks = [times.get(name, -1) for name in states]
    if (ticks[0] != 0 or ticks != sorted(set(ticks)) or ticks[2] != ticks[1] + 1
            or ticks[-1] != max(times.values())):
        raise ValueError('unknown disabled button states')
    keys = ''.join(f'<KeyFrame><Time>{tick}</Time><Interpolation>0</Interpolation>'
                   f'<Prop>0xff{color if tick < ticks[2] else DISABLED_COLOR}</Prop></KeyFrame>'
                   for tick in ticks)
    return (f'<Timeline><Id>PartyDeckJoin2</Id><TimelineProp>Color</TimelineProp>'
            f'{keys}</Timeline>').encode('ascii')


def button_visuals(data):
    """Draw inside the button's actual skin, above its animated focus background."""
    ident = b'<Id>ButtonMainNewV</Id>'
    if data.count(ident) != 1 or any(v.encode('ascii') in data for v in VISUALS.values()) or b'<!DOCTYPE' in data:
        raise ValueError('unknown button skin')
    start = data.rindex(b'<XuiVisual>', 0, data.index(ident))
    stop = data.index(b'</XuiVisual>', start) + len(b'</XuiVisual>')
    source = data[start:stop]
    original = ET.fromstring(source)
    if (original.findtext('Properties/Id') != 'ButtonMainNewV'
            or float(original.findtext('Properties/Height', '0')) != 54
            or original.findtext('AdvGroup/Properties/Id') != 'grp'
            or original.find('AdvGroup/Timelines') is None or source.count(b'<AdvGroup>') != 1):
        raise ValueError('unknown button layout')
    pos = source.index(b'<Timelines>', source.index(b'<AdvGroup>'))
    end = source.index(b'</Timelines>', pos)
    clones = []
    for stage, name in VISUALS.items():
        # 0.8 menu scale x 0.75 viewport at 960x1080: about 27 x 5 px.
        # A missing animation must not make an unavailable button clickable.
        clone = (source[:pos] + marker(DISABLED_COLOR, 9, 8, 2) + source[pos:end]
                 + button_state(original, CONTROLS[stage][3]) + source[end:])
        clones.append(clone.replace(ident, f'<Id>{name}</Id>'.encode('ascii')))
    return data[:stop] + b''.join(clones) + data[stop:]


def mark(data, stage):
    from partydeck_dying_hud import blocks_for

    scene, target, kind, color = CONTROLS[stage]
    paths = {target, 'health_wrap/' + target} if stage == 'play' else {target, 'G_MenuGroup'}
    blocks = blocks_for(data, scene, paths)
    found = [(a, b, p) for key, a, b, p in blocks if key in (target, 'health_wrap/' + target)]
    if (len(found) != 1 or found[0][2].findtext('ClassOverride') != kind
            or b'PartyDeckJoin' in data):
        raise ValueError(f'unknown {scene} control')
    begin, end, properties = found[0]
    if stage == 'play':
        return data[:end] + marker(color, 6, 5, -5) + data[end:]
    groups = [b for key, _, b, _ in blocks if key == 'G_MenuGroup']
    if (len(groups) != 1 or groups[0] > begin or float(properties.findtext('Height', '0')) != 54
            or properties.findtext('Visual') != 'ButtonMainNewV'
            or data[begin:end].count(b'<Visual>ButtonMainNewV</Visual>') != 1):
        raise ValueError('unknown menu button')
    updated = data[begin:end].replace(b'<Visual>ButtonMainNewV</Visual>',
                                      f'<Visual>{VISUALS[stage]}</Visual>'.encode('ascii'))
    # Independent menu witness, never a click target. Keep it outside UIStackPanel.
    pos = groups[0]
    return data[:pos] + marker(MENU_COLORS[stage], 7, 7, -10) + data[pos:begin] + updated + data[end:]


def marked_scenes(scenes, changes, role):
    from partydeck_dying_hud import HUD_FILE, SKIN_FILE, TUTORIAL_FILE

    targets = {HUD_FILE: 'play'}
    if role == 'guest':
        targets.update({PAUSE_FILE: 'pause', MATCH_FILE: 'quick'})
    if (targets.keys() - scenes.keys() or TUTORIAL_FILE not in scenes
            or (role == 'guest' and SKIN_FILE not in scenes)):
        raise ValueError('missing join scenes')
    result = {}
    for key, scene in DIALOGS.items():
        if key in scenes:
            path, data = changes.get(key, scenes[key])
            result[key] = (path, mark_dialog(data, scene))
    if role == 'guest':
        path, data = changes.get(SKIN_FILE, scenes[SKIN_FILE])
        result[SKIN_FILE] = (path, button_visuals(data))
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


def color_pattern(color):
    return pattern(''.join('1' if v else '0' for v in bytes.fromhex(color)))


PATTERNS = {s: color_pattern(control[3]) for s, control in CONTROLS.items()}
PATTERNS.update({s + '_menu': color_pattern(rgb) for s, rgb in MENU_COLORS.items()})
DIALOG = color_pattern(DIALOG_COLOR)
DISABLED = color_pattern(DISABLED_COLOR)


def locate(frame, stride, stage):
    """Require a single unambiguous strip on at least two scanlines."""
    hits = []
    for match in PATTERNS[stage].finditer(frame):
        y, left = divmod(match.start(), stride)
        edge, right = divmod(match.end(), stride)
        if edge != y or left % 4 or (right-left) < 4*12:
            continue
        x, width = (right + left)//8, (right-left)//4
        if hits and (abs(x-hits[0][0]) > 3 or not 1 <= y-hits[-1][1] <= 2):
            return None
        hits.append((x, y, width))
    if len(hits) >= 2:
        x, y, width = hits[len(hits)//2]
        # Centre of the 54-unit button, measured from the 45-unit strip at y=6.
        return x, y + round(width * (27-6)/45) if stage in VISUALS else y
    return None


def check_frame(frame, stride, stage):
    # Check vetoes and the target on the very same frame, including after hover.
    # Multiple or partially visible dialog strips also veto input.
    if DIALOG.search(frame):
        return 'dialog'
    if stage in VISUALS and DISABLED.search(frame):
        return 'disabled'
    point = locate(frame, stride, stage)
    if point and stage == 'play' and any(PATTERNS[s + '_menu'].search(frame) for s in VISUALS):
        return 'menu'
    return point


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
        # All markers are on the left of the 16:9 canvas.
        w, h = width//2, height*2//3
        image = lib.XGetImage(display, window, 0, 0, w, h, 0xffffffff, 2)
        if not image:
            return None
        try:
            frame = image.contents
            if (frame.bpp, frame.order, frame.stride) != (32, 0, 4*w):
                return None
            return check_frame(C.string_at(frame.data, h*frame.stride), frame.stride, stage)
        finally:
            lib.XDestroyImage(image)
    finally:
        lib.XCloseDisplay(display)


def same_target(previous, target):
    """A menu can still drift by a couple of pixels during the focus animation."""
    return bool(previous and target and previous[0] == target[0]
                and abs(previous[1] - target[1]) <= 3 and abs(previous[2] - target[2]) <= 3)


class Seat:
    def __init__(self, env):
        self.env = env
        self.origin = (0, 0)
        self.blocked = None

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
        self.blocked = None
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
            if isinstance(point, str):
                self.blocked = point
                return None
            if point and 0 <= point[0] < w and 0 <= point[1] < h:
                self.origin = int(geometry['X']), int(geometry['Y'])
                return window, *point
        except (subprocess.SubprocessError, KeyError, ValueError):
            return None

    def activate(self, stage, target):
        if stage not in CONTROLS or self.focused() != target[0]:
            return False
        current = self.observe(stage)
        if not same_target(target, current) or self.focused() != target[0]:
            return False
        window, x, y = current
        if stage == 'play':
            # Keep the key down across slow frames while both campaigns finish loading.
            self.x('keydown', 'Escape', 'sleep', '0.16', 'keyup', 'Escape')
        else:
            self.x('mousemove', '--window', window, str(x), str(y))
            time.sleep(.2)
            if not same_target(current, self.observe(stage)) or self.focused() != window:
                return False
            cursor = dict(line.split('=', 1) for line in
                          self.x('getmouselocation', '--shell').splitlines() if '=' in line)
            # mousemove --window is relative, getmouselocation returns root coordinates.
            left, top = self.origin
            if ('X' not in cursor or 'Y' not in cursor or abs(int(cursor['X']) - left - x) > 3
                    or abs(int(cursor['Y']) - top - y) > 3 or self.focused() != window):
                return False
            self.x('mousedown', '1', 'sleep', '0.10', 'mouseup', '1')
        return True


def log(message):
    print(f'PartyDeck Dying Light auto-join: {message}', flush=True)


def attempt(host, guest, active, wait=time.sleep):
    # Never choose a save, dismiss a dialog, or loop through a failed join.
    guest_window = None
    for stage, interval in [('play', 1), ('pause', .3), ('quick', .3)]:
        previous = None
        waiting = None
        stable = checks = 0
        sent = False
        menu_seen = button_seen = interrupted = False
        for index in range(600 if stage == 'play' else 60):
            if not active():
                return False
            target = guest.observe(stage)
            barrier = guest.blocked
            side = 'guest'
            # Once both campaigns are loaded, the host HUD can fade independently.
            if stage == 'play' and target and not host.observe('play'):
                barrier, side = host.blocked, 'host'
                target = None
            if barrier in ('dialog', 'disabled', 'menu'):
                if waiting != (side, barrier):
                    reason = {'dialog': 'waiting for player to dismiss dialog',
                              'disabled': 'waiting for enabled button',
                              'menu': 'waiting for player to return to gameplay'}[barrier]
                    log(f'{stage}: {side} {reason}')
                    waiting = side, barrier
                previous = None
                stable = checks = 0
                wait(1)
                continue
            if waiting and target:
                log(f'{stage}: {waiting[0]} clear, checking stability')
                waiting = None
            if guest_window and target and target[0] != guest_window:
                target = None
            if stage != 'play':
                button_seen |= bool(target)
                checks += 1
                if checks > 24:
                    break
                if not menu_seen and not target and index % 4 == 0:
                    witness = guest.observe(stage + '_menu')
                    menu_seen = bool(witness and witness[0] == guest_window)
            stable = stable + 1 if same_target(previous, target) else int(bool(target))
            if stable >= (PLAY_SAMPLES if stage == 'play' else 2):
                if not active():
                    return False
                try:
                    sent = guest.activate(stage, target)
                except (subprocess.SubprocessError, ValueError) as error:
                    log(f'{stage} input failed ({type(error).__name__}), use matchmaking')
                    return False
                if sent:
                    guest_window = target[0]
                    action = {'play': 'Escape sent', 'pause': 'Matchmaking clicked',
                              'quick': 'Quick Join clicked'}[stage]
                    log(f'{stage}: {action}')
                    break
                # A second dialog can appear between the last sample and Escape.
                if guest.blocked in ('dialog', 'disabled', 'menu'):
                    previous = None
                    stable = 0
                    wait(interval)
                    continue
                # No key or click was sent. Allow one more hover, never chase the cursor.
                if interrupted or stage == 'play':
                    check = 'focus or HUD changed' if stage == 'play' else 'hover or focus check failed'
                    log(f'{stage} interrupted ({check}), use matchmaking')
                    return False
                interrupted = True
                stable = 0
            previous = target
            wait(interval)
        if not sent:
            if waiting:
                reason = f'{waiting[0]} {waiting[1]} still blocking'
            elif interrupted:
                reason = 'button seen, hover or focus check failed'
            elif button_seen:
                reason = 'button unstable'
            elif menu_seen:
                reason = 'menu visible, button not detected'
            elif stage == 'pause' and guest.observe('play'):
                reason = 'guest HUD still visible after Escape'
            elif stage == 'quick' and guest.observe('pause'):
                reason = 'still on pause menu after Matchmaking'
            else:
                reason = 'both HUDs required' if stage == 'play' else 'menu not detected'
            log(f'{stage} not confirmed ({reason}), use matchmaking')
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
    log(f'J{3-host} -> J{host}, waiting for gameplay')
    attempt(Seat(envs[host-1]), Seat(envs[2-host]), active)
