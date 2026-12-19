"""One opt-in Quick Join attempt per guest in a private Dying Light session."""
import ctypes as C
from functools import lru_cache
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from partydeck_dying_log import diagnostics_enabled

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
GUEST_PC_GRACE = 4
GUEST_PC_SPACING = 2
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
        self.startup = [None, None]

    def grace(self, ports, host, guest):
        """Recognize startup without interpreting the translated notification feed."""
        for i, seat in enumerate((host, guest)):
            window = seat.window
            if not window or seat.blocked in ('menu', 'matchmaking'):
                self.startup[i] = None
            elif not ports[i] or seat.blocked == 'dialog':
                # The dialogs may close before the two ports open or vice versa.
                self.startup[i] = window
            elif self.startup[i] != window:
                self.startup[i] = None
        return STARTUP_GRACE if all(ports) and all(self.startup) else LAN_GRACE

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
        # A button can appear before the page marker during a transition.
        # Never toggle pause on a HUD still visible behind a menu.
        if any(PATTERNS[key].search(colors) for key in ('quick_menu', 'quick', 'quick_focus')):
            return 'matchmaking'
        if DISABLED.search(colors) or any(PATTERNS[key].search(colors)
                                         for key in ('pause_menu', 'pause', 'pause_focus')):
            return 'menu'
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
        # Include low dialog markers when checking either gameplay or confirmation.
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
    def __init__(self, env, *, direct_keys=False):
        self.env = env
        self.direct_keys = direct_keys
        self.blocked = None
        self.window = None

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
        if self.direct_keys:
            # XSendEvent targets the verified Wine window for press AND release.
            self.x('keydown', '--window', current[0], key, 'sleep', '0.32' if key == 'Escape' else '0.16',
                   'keyup', '--window', current[0], key)
        else:
            self.x('keydown', key, 'sleep', '0.16' if key == 'Escape' else '0.10', 'keyup', key)
        return True


def action_key(stage, target):
    if stage in ('play', 'resume'):
        return 'Escape'
    if stage == 'confirm' or target[3:] == (True,):
        return 'Return'
    return {'pause': 'Down', 'quick': 'Up'}[stage]


label = ''


def log(message):
    print(f'PartyDeck Dying Light auto-join: {label}{message}', flush=True)


def trace(message):
    if diagnostics_enabled():
        log(message)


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
            trace(f'confirm: Yes visible, Return sent ({clock()-paused_at:.2f}s after Escape)')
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


def retry_pause(host, guest, window, active, wait, network):
    """Only try the other key path if both campaigns are still playable."""
    for sample in range(PLAY_SAMPLES):
        if sample:
            wait(.3)
        if not active() or not host.observe('play') or host.blocked or not all(network()):
            return False
        target = guest.observe('play')
        if not target or target[0] != window or guest.blocked:
            return False
    if not active():
        return False
    guest.direct_keys = not guest.direct_keys
    try:
        return guest.activate('play', target)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


def attempt(host, guest, active, wait=time.sleep, *, network, clock=time.monotonic,
            stagger=0, grace_limit=LAN_GRACE):
    # Only the pause step may be retried. Never repeat a validation.
    guest_window = None
    paused_at = None
    retries = 0
    switched_keys = False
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
        untouched = True
        moved = False
        menu_seen = disabled_seen = button_seen = interrupted = False
        for index in range(1200 if stage == 'play' else 60):
            if not active():
                return False
            target = guest.observe(stage)
            barrier = guest.blocked
            if stage == 'pause' and (target or barrier or guest.window != guest_window):
                untouched = False
            side = 'guest'
            needed = 2
            if stage == 'play':
                if barrier == 'matchmaking':
                    log('play: guest opened matchmaking manually, stopping auto-join')
                    return False
                other = host.observe('play')
                if not barrier and host.blocked:
                    barrier, side = host.blocked, 'host'
                # The same gate in every language: sockets can be open at
                # the title screen, and a health bar alone can mean solo.
                ports = network()
                if retries:
                    delay = RETRY_GRACE
                else:
                    delay = min(play.grace(ports, host, guest), grace_limit) + stagger
                elapsed = play.seconds(clock(), ports, other, target if not barrier else None)
                if diagnostics_enabled() and ((ports, delay) != status or index % 24 == 0):
                    status = ports, delay
                    log(f'play: UDP host={int(ports[0])} guest={int(ports[1])}, '
                        f'HUD host={int(bool(other))} guest={int(bool(target))}, stable={elapsed}/{delay}s')
                # Escape needs a stable window, not a fixed health bar position.
                target = (target[0], 0, 0) if elapsed >= delay else None
                needed = PLAY_SAMPLES
            elif stage == 'pause' and barrier == 'disabled' and guest.window == guest_window:
                disabled_seen = True
                grey += 1
                # Only close a pause page opened by this attempt. A separate
                # capture must confirm grey Matchmaking AND highlighted Resume.
                if grey == 3:
                    resume = guest.observe('resume')
                    if (resume and resume[0] == guest_window and active()
                            and guest.activate('resume', resume)):
                        trace('pause: Matchmaking disabled, returning to gameplay')
                        rearm = True
                        break
            elif stage == 'pause' and disabled_seen and not target and not barrier:
                # The player returned from a grey Matchmaking menu. Do not
                # time out looking for the button while the game is running.
                gameplay = guest.observe('play')
                if gameplay and gameplay[0] == guest_window:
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
                    trace(f'{stage}: {side} {reason}')
                    waiting = side, barrier
                previous = None
                stable = checks = 0
                wait(.5 if stage == 'play' else 1)
                continue
            if waiting:
                trace(f'{stage}: {waiting[0]} clear, checking stability')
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
                    if witness or guest.blocked or guest.window != guest_window:
                        untouched = False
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
                        trace(f'{stage}: {key} sent, waiting for selection')
                        moved, sent = True, False
                        previous, stable = None, 0
                        wait(.2)
                        continue
                    action = {'play': 'Escape sent', 'pause': 'Matchmaking selected, Return sent',
                              'quick': 'Quick Join selected, Return sent'}[stage]
                    if stage == 'play':
                        action += f' ({paused_at - play.since:.2f}s after stable HUDs + UDP)'
                    trace(f'{stage}: {action}')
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
            trace(f'pause: waiting for gameplay and LAN again (retry {retries}/{MAX_RETRIES})')
            stage = 'play'
            wait(.5)
            continue
        if not sent:
            # Wait out the normal menu timeout. Do not retry a page that
            # opened even briefly, or repeat navigation, Return or confirmation.
            if (stage == 'pause' and untouched and not switched_keys and checks > 24
                    and retry_pause(host, guest, guest_window, active, wait, network)):
                switched_keys = True
                paused_at = clock()
                method = 'window' if guest.direct_keys else 'XTest'
                log(f'pause: guest HUD still visible, retrying Escape ({method})')
                wait(.25)
                continue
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


# One process per private display. Xlib may terminate its caller when a display
# disappears, and XAUTHORITY must never leak to a different player. Only the
# host's readiness is relayed, never screenshots, keys or display names.
STATUS = struct.Struct('!dQ??')  # local monotonic time, window, playable, ports
OFFLINE = (0., 0, False, False)


def latest(channel, status):
    while True:
        try:
            packet = channel.recv(STATUS.size)
        except BlockingIOError:
            return status
        if not packet:
            raise EOFError
        status = STATUS.unpack(packet)


def notify(channel, status):
    try:
        channel.send(STATUS.pack(*status))
    except BlockingIOError:
        pass  # The next sample supersedes this one.


class HostView:
    blocked = window = None
    status = OFFLINE

    def observe(self, stage):
        stamp, window, playing, _ = self.status
        fresh = time.monotonic() - stamp < 1.5
        self.window = window if fresh and window else None
        if stage == 'play' and self.window and playing:
            return (window, 0, 0)


def watch(channel, host, number, holder, *, guest_seat=0):
    seat = Seat(dict(os.environ), direct_keys=bool(guest_seat))
    channel.setblocking(False)
    if number == host:
        while True:
            target = seat.observe('play')
            notify(channel, (time.monotonic(), int(seat.window or 0), bool(target), lan_ports(holder, number)))
            time.sleep(.5)

    view = HostView()

    def active():
        view.status = latest(channel, view.status)
        return True

    def network():
        return view.status[3], lan_ports(holder, number)

    # The remote feed only reports gameplay and ports, so startup dialogs
    # on J1 are normally invisible here. Stagger only seats on this PC.
    if guest_seat:
        grace_limit = GUEST_PC_GRACE
        stagger = (guest_seat - 1) * GUEST_PC_SPACING
    else:
        grace_limit = LAN_GRACE
        stagger = (number - 1 - int(number > host)) * 3
    method = 'window' if seat.direct_keys else 'XTest'
    log(f'waiting for J{host}, LAN and gameplay (keys: {method})')
    attempt(view, seat, active, network=network, stagger=stagger, grace_limit=grace_limit)


class QuickJoin:
    """Route the host's readiness to all local guests and the other PC."""
    def __init__(self, host, states, get_env, holders, link=None):
        self.host, self.link, self.get_env = host, link, get_env
        self.workers = {}
        self.status = OFFLINE
        self.next_poll = 0
        self.deadline = time.monotonic() + 120
        total = link.total if link else len(states)
        numbers = [i+1 for i in link.slots] if link else list(range(1, total+1))
        if (not 2 <= total <= 4 or not 1 <= host <= total or (link and host != 1)
                or [s.parent.name for s in states] != [f'j{i}' for i in numbers]
                or len(holders) != len(numbers) or len(set(holders)) != len(numbers)
                or not all(pid > 1 for pid in holders)):
            log('invalid player mapping, use matchmaking')
            self.players = {}
        else:
            self.players = {n: (state, pid) for n, state, pid in zip(numbers, states, holders)}

    def start(self):
        envs = {n: self.get_env(s) for n, (s, _) in self.players.items()}
        displays = {e['DISPLAY'].split('.')[0] for e in envs.values() if e}
        if len(displays) != len(self.players):
            raise ValueError('missing separate displays')
        for n, env in envs.items():
            # Zero identifies the host PC or local split. Seats on the guest
            # PC are numbered from one, regardless of J1's local roster.
            guest_seat = n - self.link.offset if self.link and not self.link.host else 0
            parent, child = socket.socketpair(type=socket.SOCK_SEQPACKET)
            try:
                with child:
                    parent.setblocking(False)
                    fd = child.fileno()
                    holder = self.players[n][1]
                    process = subprocess.Popen([sys.executable, __file__, str(fd), str(self.host),
                                                str(n), str(holder), str(guest_seat)], pass_fds=(fd,), env=env)
                self.workers[n] = process, parent
            except BaseException:
                parent.close()
                raise

    def poll(self):
        now = time.monotonic()
        if not self.players or now < self.next_poll:
            return
        self.next_poll = now + .25
        if self.link and self.link.stopped.is_set():
            self.close()
            return
        if not all(s.with_suffix('.display').is_file() for s, _ in self.players.values()):
            if self.workers or now > self.deadline:
                log('private displays unavailable, use matchmaking')
                self.close()
            return
        if not self.workers:
            try:
                self.start()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                log(f'{error}, use matchmaking')
                self.close()
                return
        if self.host in self.workers:
            try:
                self.status = latest(self.workers[self.host][1], self.status)
            except (EOFError, OSError):
                log('host display closed, stopping auto-join')
                self.close()
                return
            if self.link:
                stamp, _, playing, ports = self.status
                self.link.publish(playing=playing and now - stamp < 1.5, ports=ports)
        else:
            remote = self.link.remote
            playing = remote.get('playing') is True
            # The remote PC publishes only booleans, never its window ID.
            self.status = (self.link.updated, int(playing), playing, remote.get('ports') is True)
        for n, (process, channel) in list(self.workers.items()):
            if n == self.host:
                continue
            if process.poll() is not None:
                if process.returncode:
                    log(f'J{n} helper exited ({process.returncode}), use matchmaking')
                channel.close()
                del self.workers[n]
            else:
                try:
                    notify(channel, self.status)
                except OSError:
                    pass  # The helper can exit just before the next poll.
        if not self.workers or (not self.link and len(self.workers) == 1):
            self.close()

    def close(self):
        if self.link and self.link.host:
            self.link.publish(playing=False, ports=False)
        for process, channel in self.workers.values():
            channel.close()
            if process.poll() is None:
                process.terminate()
        for process, _ in self.workers.values():
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        self.workers.clear()
        self.players.clear()


if __name__ == '__main__':
    fd, host, number, holder, guest_seat = map(int, sys.argv[1:])
    label = f'J{number} · '
    try:
        with socket.socket(fileno=fd) as channel:
            watch(channel, host, number, holder, guest_seat=guest_seat)
    except (EOFError, BrokenPipeError, ConnectionResetError):
        pass
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        log(f'{error}, use matchmaking')
