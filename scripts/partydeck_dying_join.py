"""One opt-in Quick Join attempt in a private two-player Dying Light session."""
import ctypes as C
from functools import lru_cache
import os
from pathlib import Path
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
YESNO_FILE = 'data/menu/scr/menuyesnodialog.xui'
DIALOGS[YESNO_FILE] = 'MenuYesNoDialogDw'
YES_PATH = '3dgroup/DialogWindow/stack/buttons/ButtonYes'
# A stable HUD alone can still mean solo play, even after the prologue.
PLAY_SAMPLES = 2
STARTUP_GRACE = 2
LAN_GRACE = 12
RETRY_GRACE = 20
MAX_RETRIES = 2


def lan_ports(holder, player, proc=Path('/proc')):
    """Read only the two local game sockets in this seat's private LAN."""
    # /proc/net/udp lists IPv4 addresses in native byte order on Batocera x86-64.
    addresses = {'00000000', f'{10 + player:02X}F7A8C0'}
    wanted = {f'{port:04X}' for port in (20101, 20111)}
    try:
        with (proc / str(holder) / 'net/udp').open() as table:
            for line in table:
                parts = line.split()
                if len(parts) < 4 or parts[2:4] != ['00000000:0000', '07']:
                    continue
                address, _, port = parts[1].partition(':')
                if address in addresses:
                    wanted.discard(port)
    except OSError:
        return False
    return not wanted


class Gameplay:
    """Require both game windows and both socket pairs throughout the grace period."""
    def __init__(self):
        self.windows = None
        self.since = None
        self.last = None
        self.startup = {}

    def grace(self, ports, seats, ready):
        """A startup dialog and the socket transition need not coincide."""
        for connected, (name, seat, _) in zip(ports, seats):
            window = seat.window
            # Either the ports were still closed in this game window or we
            # saw a startup prompt. Require both ports and clear HUDs *now*
            # via seconds(), even if the prompt closed before the ports opened.
            if not window or seat.blocked in ('menu', 'matchmaking'):
                self.startup.pop(name, None)
            elif not connected or seat.blocked == 'dialog':
                self.startup[name] = window
            elif self.startup.get(name) != window:
                self.startup.pop(name, None)
        if all(ports) and all(seat.window and seat.window in (ready.get(name), self.startup.get(name))
                              for name, seat, _ in seats):
            return STARTUP_GRACE
        return LAN_GRACE

    def seconds(self, now, ports, host, guest):
        if not (host and guest and all(ports)):
            self.since = None
            return 0
        windows = host[0], guest[0]
        if self.since is None or self.windows != windows or now - self.last > 3:
            self.windows, self.since = windows, now
        self.last = now
        return int(now - self.since)


def marker(color, width, height, y, x=3, *, flank='ff00ff'):
    pieces = []
    for i, rgb in enumerate(('00ffff', flank, color, 'ff00ff', '00ffff')):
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

    yesno = scene == DIALOGS[YESNO_FILE]
    blocks = blocks_for(data, scene, {YES_PATH} if yesno else ())
    if b'PartyDeckJoin' in data:
        raise ValueError(f'duplicate {scene} marker')
    if yesno:
        # A plain error/OK uses the same scene. Require the actual Yes button
        # to be drawn as well as a witness identifying this particular layout.
        buttons = [(end, p) for path, _, end, p in blocks if path == YES_PATH]
        if len(buttons) == 1:
            pos, p = buttons[0]
            if (p.findtext('ClassOverride') == 'UIDialogButton' and p.findtext('Visual') == 'ButtonDialogV'
                    and p.findtext('UnfocusedInput') == 'true' and p.find('PressKey') is None
                    and float(p.findtext('Height', '0')) == 38):
                yes = marker('ff0000', 7, 7, -8, flank='ffffff')
                data = data[:pos] + yes + data[pos:]
                pos = data.rindex(b'</XuiScene>')
                if data[:pos].rstrip().endswith(b'</Timelines>'):
                    pos = data.rindex(b'<Timelines>', 0, pos)
                return data[:pos] + marker('0000ff', 8, 8, 50, x=70, flank='ffffff') + data[pos:]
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
    focus = [times.get(name, -1) for name in ('Focus', 'EndFocus', 'KillFocus', 'FocusSel')]
    start, end, loss, selected = focus
    if not (1 < start < end < loss == end + 1 and loss + 1 < selected < ticks[1]):
        raise ValueError('unknown button focus states')

    def track(index, values):
        keys = ''.join(f'<KeyFrame><Time>{tick}</Time><Interpolation>0</Interpolation>'
                       f'<Prop>0xff{rgb}</Prop></KeyFrame>' for tick, rgb in values)
        return (f'<Timeline><Id>PartyDeckJoin{index}</Id><TimelineProp>Color</TimelineProp>'
                f'{keys}</Timeline>').encode('ascii')

    # Keep availability and keyboard focus independent. Only a settled focus
    # gets a white flank. A disabled button always has a black centre.
    normal, focused = 'ff00ff', 'ffffff'
    return (track(2, [(tick, color if tick < ticks[2] else DISABLED_COLOR) for tick in ticks])
            + track(1, [(0, normal), (start-1, normal), (start, focused), (end, focused),
                        (loss, normal), (selected-1, normal), (selected, focused),
                        (ticks[1], focused), (ticks[2], normal), (ticks[-1], normal)]))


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

    # Both peers must load the same private UI data. Only the guest Seat is
    # ever allowed to send input. The host can also veto while in a menu.
    targets = {HUD_FILE: 'play', PAUSE_FILE: 'pause', MATCH_FILE: 'quick'}
    if (targets.keys() - scenes.keys() or TUTORIAL_FILE not in scenes
            or role not in ('host', 'guest') or SKIN_FILE not in scenes):
        raise ValueError('missing join scenes')
    result = {}
    for key, scene in DIALOGS.items():
        if key in scenes:
            path, data = changes.get(key, scenes[key])
            result[key] = (path, mark_dialog(data, scene))
    path, data = changes.get(SKIN_FILE, scenes[SKIN_FILE])
    result[SKIN_FILE] = (path, button_visuals(data))
    for key, stage in targets.items():
        path, data = changes.get(key, scenes[key])
        result[key] = (path, mark(data, stage))
    return result


# Quantise aligned BGRX pixels once for all vetoes and buttons. A fourth
# bit marks uncertain colours. Avoid scanning every byte as a possible blue
# channel, especially costly on bright scenes with a zero padding byte.
CHANNELS = tuple(bytes(0 if v <= 99 else mask if v >= 152 else 8 for v in range(256))
                 for mask in (1, 2, 4))


def indexed(frame):
    bits = 0
    for i, table in enumerate(CHANNELS):
        bits |= int.from_bytes(frame[i::4].translate(table), 'little')
    return bits.to_bytes(len(frame)//4, 'little')


def color_pattern(color, flank=5):
    middle = sum(bit for bit, channel in zip((4, 2, 1), bytes.fromhex(color)) if channel)
    bands = (bytes([code, code, code])+b'{0,38}' for code in (3, flank, middle, 5, 3))
    return re.compile(b'.{0,2}'.join(bands), re.S)


PATTERNS = {s: color_pattern(control[3]) for s, control in CONTROLS.items()}
PATTERNS.update({s + '_menu': color_pattern(rgb) for s, rgb in MENU_COLORS.items()})
PATTERNS.update({s + '_focus': color_pattern(CONTROLS[s][3], 7) for s in VISUALS})
PATTERNS.update(confirm=color_pattern('ff0000', 7), yesno=color_pattern('0000ff', 7))
DIALOG = color_pattern(DIALOG_COLOR)
DISABLED = color_pattern(DISABLED_COLOR)


def locate(frame, stride, stage):
    """Require a single unambiguous strip on at least two scanlines."""
    hits = []
    for match in PATTERNS[stage].finditer(frame):
        y, left = divmod(match.start(), stride)
        edge, right = divmod(match.end(), stride)
        if edge != y or right-left < 12:
            continue
        x, width = (right + left)//2, right-left
        if hits and (abs(x-hits[0][0]) > 3 or not 1 <= y-hits[-1][1] <= 2):
            return None
        hits.append((x, y, width))
    if len(hits) >= 2:
        x, y, width = hits[len(hits)//2]
        # Centre of the 54-unit button, measured from the 45-unit strip at y=6.
        return x, y + round(width * (27-6)/45) if stage in VISUALS else y
    return None


def notice_line(frame, stride, pos, rows):
    """Match the word spacing of 'Mode multijoueur activé - Réseau local.'

    The feed reuses the same widget for every notification. Measure columns
    of light ink over the dark backing, normalised by the vertical rule at
    the start of the row. Reference units are pixels at 960 x 1080.
    """
    # One row is 16.44 UI units high. Allow for fractional pixel rounding
    # of the rule, and for the HUD text scale set by the player.
    margin = max(1.4, .05 * rows)
    lo, hi = (round(184 * (rows + delta) / 12.33) for delta in (-margin, margin))
    length = min(round(hi * 196 / 184), (stride - pos % stride) // 4)
    if length < lo or lo < 1:
        return False
    ink = bytearray()
    for i in range(pos, pos + length*4, 4):
        column = frame[i+1:i+rows*stride:stride]
        peak = max(column)
        ink.append(peak > 130 and peak - min(column) > 85)
    for size in range(lo, hi + 1):
        def filled(a, b):
            part = ink[round(a*size/184):round(b*size/184)]
            return sum(part) / max(len(part), 1)

        if size*196 > length*184 or filled(185, 196) > .2 or filled(117, 122) < .3:
            continue
        # A separate dash between the third and fourth words is essential.
        if filled(115, 117) > .25 or filled(122, 125) > .25:
            continue
        if (all(filled(*gap) < .3 for gap in ((30, 33), (85, 87), (160, 163)))
                and all(filled(*word) > .5 for word in ((5, 29), (34, 84), (88, 114),
                                                        (126, 159), (164, 184)))):
            return True
    return False


def lan_notice(frame, stride, width, height):
    scale = min(width / 1280, height / 720)
    start = height // 3
    # HudMessages is at x=99 on the centred canvas. Its baseline changes
    # with the split, and new lines push earlier notifications upward.
    x = round(width/2 - (640 - 99)*scale)
    for col in range(x-1, x+3):
        rule = frame[start*stride+col*4+1::stride]
        for m in re.finditer(rb'[\x9c-\xff]{6,}', rule):
            rows = m.end() - m.start()
            if not 16.44*scale-2 <= rows <= 33*scale+2:
                continue
            pos = (start + m.start())*stride + col*4
            # Solid white rule against the semi-transparent black background.
            if min(frame[pos+2:pos+rows*stride:stride]) < 145 or min(frame[pos:pos+rows*stride:stride]) < 145:
                continue
            gutter = pos + 4*round(rows/4) + 1
            if max(frame[gutter:gutter+rows*stride:stride]) < 150 and notice_line(frame, stride, pos, rows):
                return True
    return False


def faded_play(frame, stride, width, height):
    """The health indicator fades. Only accept its five bands in the HUD corner."""
    scale = min(width / 1280, height / 720)
    x0 = round(width/2 - 640*scale)
    y0 = round(height/2 - 360*scale)
    # The original HUD uses the centred canvas. The split HUD uses the
    # viewport's upper left corner, including in wide horizontal windows.
    # Round each band independently (e.g. 4.5 pixels at 540p).
    offsets = [tuple(round(span*i/4)*4 for i in range(5))
               for span in range(round(22*scale), round(39*scale)+1)]
    for left, top in {(0, 0), (x0, y0)}:
        previous = set()
        for y in range(top + round(14*scale), top + round(116*scale)):
            row = frame[y*stride+left*4:y*stride+(left+round(220*scale))*4]
            hits = set()
            # Start on a magenta band to avoid checking every sky pixel.
            for pink in range(0, len(row), 4):
                if row[pink+2]-row[pink+1] < 35 or row[pink]-row[pink+1] < 14:
                    continue
                for dx in offsets:
                    i = pink - dx[1]
                    if i < 0 or i + dx[-1] >= len(row):
                        continue
                    if row[i+1]-row[i+2] < 25 or row[i]-row[i+2] < 10:
                        continue
                    b, g, r = zip(*(row[i+d:i+d+3] for d in dx))
                    if (g[4]-r[4] >= 25 and b[4]-r[4] >= 10
                            and r[3]-g[3] >= 35 and b[3]-g[3] >= 14
                            and min(b[2], g[2], r[2]) >= 130 and abs(r[2]-g[2]) < 28):
                        if (i, dx) in previous:
                            return left + (i+dx[2])//4, y
                        hits.add((i, dx))
            previous = hits
    return None


def resume_target(frame, stride, colors, viewport):
    """Only back out of our own grey pause page with Resume still selected."""
    point = locate(colors, stride//4, 'pause_menu')
    if (not point or not viewport or PATTERNS['pause'].search(colors)
            or PATTERNS['pause_focus'].search(colors) or PATTERNS['quick_menu'].search(colors)):
        return None
    scale = min(viewport[0]/1280, viewport[1]/720)
    x, y = point
    # The disabled strip must be on the next row below the pause witness.
    # Don't interpret a disabled control in a different submenu as Matchmaking.
    if not any(abs(m.start() % (stride//4) - x) <= 24*scale
               and 42*scale <= m.start() // (stride//4) - y <= 76*scale
               for m in DISABLED.finditer(colors)):
        return None
    # Orange band along the top of Resume, above the translated label.
    row = y + round(13*scale)
    for offset in (0, 20, 42, 66):
        col = x + round(offset*scale)
        i = row*stride + col*4
        if col*4 >= stride or i + 3 > len(frame):
            return None
        b, g, r = frame[i:i+3]
        if not (r >= 190 and 75 <= g <= 190 and r-g >= 55 and b < 80):
            return None
    return point


def check_frame(frame, stride, stage, viewport=None):
    # Check vetoes and the target on the very same frame.
    # Multiple or partially visible dialog strips also veto input.
    colors = indexed(frame)
    if DIALOG.search(colors):
        return 'dialog'
    if stage == 'confirm':
        if (locate(colors, stride//4, 'yesno') and not PATTERNS['pause_menu'].search(colors)):
            return locate(colors, stride//4, 'confirm')
        return None
    if PATTERNS['yesno'].search(colors) or PATTERNS['confirm'].search(colors):
        return 'dialog'
    if stage == 'resume':
        return resume_target(frame, stride, colors, viewport)
    if stage in VISUALS and DISABLED.search(colors):
        return 'disabled'
    if stage in VISUALS and PATTERNS[stage+'_focus'].search(colors):
        point = locate(colors, stride//4, stage+'_focus')
        if point and not PATTERNS[stage].search(colors):
            return (*point, True)
        return None
    if stage == 'play':
        if PATTERNS['quick_menu'].search(colors):
            return 'matchmaking'
        if PATTERNS['pause_menu'].search(colors):
            return 'menu'
        if viewport and lan_notice(frame, stride, *viewport):
            return 'lan'
    point = locate(colors, stride//4, stage)
    if not point and stage == 'play' and viewport:
        return faded_play(frame, stride, *viewport)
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
        # Include the bottom of the message feed during gameplay.
        w, h = width//2, height*5//6 if stage in ('play', 'confirm') else height*2//3
        image = lib.XGetImage(display, window, 0, 0, w, h, 0xffffffff, 2)
        if not image:
            return None
        try:
            frame = image.contents
            if (frame.bpp, frame.order, frame.stride) != (32, 0, 4*w):
                return None
            return check_frame(C.string_at(frame.data, h*frame.stride), frame.stride, stage, (width, height))
        finally:
            lib.XDestroyImage(image)
    finally:
        lib.XCloseDisplay(display)


def same_target(previous, target):
    """A menu can still drift by a couple of pixels during the focus animation."""
    return bool(previous and target and previous[0] == target[0] and previous[3:] == target[3:]
                and abs(previous[1] - target[1]) <= 3 and abs(previous[2] - target[2]) <= 3)


class Seat:
    def __init__(self, env):
        self.env = env
        self.blocked = None
        self.window = None
        self.notice = False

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
        self.window = None
        self.notice = False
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
            self.window = window
            if stage == 'play' and point == 'lan':
                self.notice = True
                # Escape is a keypress. The notice is never a click target.
                return window, 0, 0
            if isinstance(point, str):
                self.blocked = point
                return None
            if point and 0 <= point[0] < w and 0 <= point[1] < h:
                return window, *point
        except (subprocess.SubprocessError, KeyError, ValueError):
            return None

    def activate(self, stage, target):
        if (stage not in CONTROLS and stage not in ('resume', 'confirm')) or self.focused() != target[0]:
            return False
        current = self.observe(stage)
        if not current or current[0] != target[0] or self.focused() != target[0]:
            return False
        if stage != 'play' and not same_target(target, current):
            return False
        key = action_key(stage, current)
        self.x('keydown', key, 'sleep', '0.16' if key == 'Escape' else '0.10', 'keyup', key)
        return True


def action_key(stage, target):
    if stage in ('play', 'resume'):
        return 'Escape'
    if stage == 'confirm' or target[3:] == (True,):
        return 'Return'
    return {'pause': 'Down', 'quick': 'Up'}[stage]


def log(message):
    print(f'PartyDeck Dying Light auto-join: {message}', flush=True)


def confirm_join(guest, window, active, wait, clock, paused_at):
    """Only accept a new Yes prompt immediately following our Quick Join."""
    previous = None
    for _ in range(24):
        wait(.25)
        if not active():
            return False
        target = guest.observe('confirm')
        if guest.blocked or guest.window != window:
            log('confirm: other dialog or guest window changed, leaving control to player')
            return False
        if same_target(previous, target) and target[0] == window:
            if not active() or not guest.activate('confirm', target):
                break
            log(f'confirm: Yes visible, Return sent ({clock()-paused_at:.2f}s after Escape)')
            cleared = 0
            for _ in range(12):
                wait(.25)
                if not active():
                    return False
                visible = guest.observe('confirm')
                if guest.window != window or guest.blocked:
                    break
                cleared = 0 if visible else cleared + 1
                if cleared == 2:
                    log('confirm: prompt closed, LAN connection not verified')
                    return True
            log('confirm: prompt closure not confirmed, no further input')
            return False
        previous = target
    log('confirm: no confirmed Yes prompt after Quick Join, check guest screen')
    return False


def attempt(host, guest, active, wait=time.sleep, *, network=None, clock=time.monotonic):
    # Only the pause step may be retried. Never repeat a validation.
    guest_window = None
    paused_at = None
    ready = {}
    retries = 0
    stage = 'play'
    while True:
        interval = .5 if stage == 'play' else .3
        previous = None
        waiting = None
        stable = checks = 0
        grey = 0
        play = Gameplay()
        status = None
        sent = rearm = False
        moved = False
        menu_seen = disabled_seen = button_seen = interrupted = False
        for index in range(1200 if stage == 'play' else 60):
            if not active():
                return False
            target = guest.observe(stage)
            barrier = guest.blocked
            side = 'guest'
            needed = 2
            if stage == 'play':
                if barrier == 'matchmaking':
                    log('play: guest opened matchmaking manually, stopping auto-join')
                    return False
                # The two notices are transient and may be minutes apart.
                # Latch them independently, including while the other seat
                # is in a tutorial. A different window must prove LAN again.
                other = host.observe('play')
                seats = (('host', host, other), ('guest', guest, target))
                for name, seat, point in seats:
                    if seat.blocked == 'menu' or (seat.window and ready.get(name) != seat.window):
                        ready.pop(name, None)
                    if point and seat.notice is True and name not in ready:
                        log(f'play: {name} LAN notice detected')
                        ready[name] = point[0]
                if not barrier and host.blocked:
                    barrier, side = host.blocked, 'host'
                # Ports alone can be present at the title screen. Require
                # continuous in-game HUDs with neither seat in a menu/dialog.
                ports = network() if network else (False, False)
                delay = RETRY_GRACE if retries else play.grace(ports, seats, ready)
                elapsed = play.seconds(clock(), ports, other, target if not barrier else None)
                notices = (target and target[0] == ready.get('guest')
                           and host.window and host.window == ready.get('host'))
                if (ports, delay) != status or index % 24 == 0:
                    status = ports, delay
                    log(f'play: UDP host={int(ports[0])} guest={int(ports[1])}, '
                        f'HUD host={int(bool(other))} guest={int(bool(target))}, '
                        f'notices={len(ready)}/2, stable={elapsed}/{delay}s')
                if notices or elapsed >= delay:
                    if not stable and not barrier:
                        log('play: both LAN notices' if notices else
                            f'play: both UDP pairs and HUDs stable for {delay}s')
                    target = (target[0], 0, 0)
                else:
                    target = None
                needed = PLAY_SAMPLES
            elif stage == 'pause' and barrier == 'disabled' and guest.window == guest_window:
                disabled_seen = True
                grey += 1
                # Only close a pause page opened by this attempt. A separate
                # capture must confirm grey Matchmaking AND highlighted Resume.
                if network and grey == 3:
                    resume = guest.observe('resume')
                    if (resume and resume[0] == guest_window and active()
                            and guest.activate('resume', resume)):
                        log('pause: Matchmaking disabled, returning to gameplay')
                        ready.pop('guest', None)
                        rearm = True
                        break
            elif stage == 'pause' and disabled_seen and not target and not barrier:
                # The player returned from a grey Matchmaking menu. Do not
                # time out looking for the button while the game is running.
                gameplay = guest.observe('play')
                if gameplay and gameplay[0] == guest_window:
                    ready.pop('guest', None)
                    if guest.notice is True:
                        log('play: guest LAN notice detected after pause')
                        ready['guest'] = guest_window
                    rearm = True
                    break
            if barrier != 'disabled':
                grey = 0
            if barrier in ('dialog', 'disabled', 'menu', 'matchmaking'):
                if waiting != (side, barrier):
                    reason = {'dialog': 'waiting for player to dismiss dialog',
                              'disabled': 'waiting for enabled button',
                              'menu': 'waiting for player to return to gameplay',
                              'matchmaking': 'waiting for player to return to gameplay'}[barrier]
                    log(f'{stage}: {side} {reason}')
                    waiting = side, barrier
                previous = None
                stable = checks = 0
                wait(.5 if stage == 'play' else 1)
                continue
            if waiting:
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
            if stable >= needed:
                if not active():
                    return False
                key = action_key(stage, target)
                if moved and key in ('Down', 'Up'):
                    # Do not cycle through other commands if navigation failed.
                    wait(interval)
                    continue
                try:
                    sent = guest.activate(stage, target)
                except (subprocess.SubprocessError, ValueError) as error:
                    log(f'{stage} input failed ({type(error).__name__}), use matchmaking')
                    return False
                if sent:
                    guest_window = target[0]
                    if stage == 'play':
                        paused_at = clock()
                    if key in ('Down', 'Up'):
                        log(f'{stage}: {key} sent, waiting for selection')
                        moved, sent = True, False
                        previous, stable = None, 0
                        wait(.2)
                        continue
                    action = {'play': 'Escape sent', 'pause': 'Matchmaking selected, Return sent',
                              'quick': 'Quick Join selected, Return sent'}[stage]
                    if stage == 'play' and not notices:
                        action += f' ({paused_at - play.since:.2f}s after stable HUDs + UDP)'
                    log(f'{stage}: {action}')
                    break
                # The HUD may fade or a dialog appear on the final check.
                # No input was sent. Resume observation in the same session.
                if stage == 'play' or guest.blocked in ('dialog', 'disabled', 'menu'):
                    if guest.blocked == 'matchmaking':
                        log('play: guest opened matchmaking manually, stopping auto-join')
                        return False
                    if stage == 'play':
                        play = Gameplay()
                    previous = None
                    stable = 0
                    wait(interval)
                    continue
                # Retry observation once after a focus change without input.
                if interrupted:
                    log(f'{stage} interrupted (selection or focus changed), use matchmaking')
                    return False
                interrupted = True
                stable = 0
            previous = target
            # Recheck an identified button quickly. Keep the full polling
            # window for slow menu transitions and the final pre-key check.
            recheck = .25 if stage == 'play' else .15
            wait(recheck if target else interval)
        if rearm:
            if retries >= MAX_RETRIES:
                log('pause: Matchmaking still unavailable, use matchmaking manually')
                return False
            retries += 1
            log(f'pause: waiting for gameplay and LAN again (retry {retries}/{MAX_RETRIES})')
            stage = 'play'
            wait(.5)
            continue
        if not sent:
            if waiting:
                reason = f'{waiting[0]} {waiting[1]} still blocking'
            elif interrupted:
                reason = 'button seen, selection or focus changed'
            elif moved:
                reason = 'selection not confirmed after navigation'
            elif button_seen:
                reason = 'button unstable'
            elif menu_seen:
                reason = 'menu visible, button not detected'
            elif stage == 'pause' and guest.observe('play'):
                reason = 'guest HUD still visible after Escape'
            elif stage == 'quick' and guest.observe('pause'):
                reason = 'still on pause menu after Matchmaking'
            else:
                reason = 'waiting for LAN and gameplay' if stage == 'play' else 'menu not detected'
            log(f'{stage} not confirmed ({reason}), use matchmaking')
            return False
        if stage == 'quick':
            return confirm_join(guest, guest_window, active, wait, clock, paused_at)
        stage = 'pause' if stage == 'play' else 'quick'
        wait(.25)


def run(host, states, get_env, holders=()):
    # These are the two private Xwayland displays from the current session.
    parent = os.getppid()

    def active():
        return parent > 1 and os.getppid() == parent and all(s.with_suffix('.display').is_file() for s in states)

    if host not in (1, 2) or [s.parent.name for s in states] != ['j1', 'j2']:
        return
    if holders and (len(holders) != 2 or len(set(holders)) != 2 or min(holders) < 2):
        return

    def network():
        return tuple(lan_ports(holders[slot-1], slot) for slot in (host, 3-host))

    for _ in range(120):
        if os.getppid() != parent:
            return
        if active():
            break
        time.sleep(1)
    else:
        log('private displays not ready, use matchmaking')
        return
    envs = [get_env(s) for s in states]
    if not all(envs) or len({e['DISPLAY'].split('.')[0] for e in envs}) != 2:
        log('missing separate displays, use matchmaking')
        return
    log(f'J{3-host} -> J{host}, checking LAN notices and private UDP sockets')
    attempt(Seat(envs[host-1]), Seat(envs[2-host]), active, network=network if holders else None)
