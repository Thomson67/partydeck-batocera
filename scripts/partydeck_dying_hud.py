"""Per-seat Dying Light HUD for two side-by-side windows."""
from copy import copy
from math import isfinite
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from xml.parsers import expat
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

from partydeck_borderlands2 import child

HUD_SCALES = (0, *range(100, 161, 10))
TEXT_SCALES = tuple(range(100, 201, 10))
HUD_FILE = 'data/menu/hud/hud.xui'
OVERLAY_FILE = 'data/menu/hud/hud_overlay.xui'
TUTORIAL_FILE = 'data/menu/scr/menutimefreezingtutorial.xui'
DEFAULT_PROMPTS = 160
MAX_XML = 16 * 1024 * 1024


def layout(width, height, hud, text, prompts=DEFAULT_PROMPTS):
    """Visual top-left corners in HUD_DI's centered 1280 × 720 coordinate system."""
    if not (0 < width <= 16384 and 0 < height <= 16384 and width * 9 < height * 16):
        return {}
    if not hud or hud not in HUD_SCALES or text not in TEXT_SCALES or prompts not in TEXT_SCALES:
        return {}
    top = 360 - 640 * height / width
    bottom = 720 - top
    s, t = hud / 100, text / 100
    # Reserve the full health wrap (legend, HP, boosters). At large scales the
    # XP icons extend past the left edge of the bar, so stagger the two rows.
    left = 32
    health = top + (28 if left + 320*s + 12 < 640 - 194*s else 24 + 34*s)
    xp = top + 18 + 15*s
    radar = 1280 - 20 - 195*s
    return {
        'health_wrap': (left, health, s),
        'HudHealthIndicator': (left, health + 9*s, s),
        'HudBoosters': (left + 132*s, health + 5*s, s),
        'HudPlayersList': (left, health + 76*s, s),
        'HudMpMessages': (left, health + 210*s, prompts / 100),
        **prompt_layout(prompts / 100, bottom),
        'HudXpBars': (640 - 155*s, xp, s),
        'HudDriverXp': (640 - 155*s, xp, s),
        'HudBossHpBar': (640 - 155*s, health + 66*s, s),
        'HudRadar': (radar, top + 8, s),
        'HudAggroIndicator': (radar - 10*s, top + 8 + 55.5*s, s),
        # Scale the entire stack once. This keeps wrapping, icons and spacing
        # proportional and makes mission text independent of the radar scale.
        'StackObjectives': (1280 - 52 - 260*t, top + 8 + 195*s, t),
        'HudSecondaryWeaponIndicator': (left, bottom - 30 - 48*s, s),
        'HudPrimaryWeaponIndicator': (1280 - left - 96*s, bottom - 30 - 48*s, s),
        'HudVehicleCondition': (left + 98*s, bottom - 30 - 90*s, s),
        'HudVehicleFuel': (1280 - left - 190*s, bottom - 30 - 109*s, s),
        'HudCarLeftItem': (left + 18*s, bottom - 30 - 88*s, s),
        'HudCarRightItem': (1280 - left - 159*s, bottom - 30 - 88*s, s),
    }


def prompt_layout(scale, bottom):
    """Scale whole labels with their glyphs. Never scale the world projection."""
    if scale == 1:
        return {}
    # G_Trigger gets its position from the game (doors, pickups, etc.).
    # Scaling the enclosing 980x520 projection would move it away from the door.
    dialogue = min(scale, 1.65)  # 719 units including the subtitle background
    window_top = min(198, bottom - 304 - 200*dialogue - 12)
    return {
        'HudTrigger/G_Trigger': (None, None, scale),
        'HudItemPickup': (640 - 78*scale, 360 - 12*scale, scale),
        'HudReloadNotify': (640 - 53*scale, 423 - 11*scale, scale),
        'HudQte': (644 - 18*scale, 455 - 18*scale, scale),
        'HudFastBreak': (640 - 56*scale, 479 - 9*scale, scale),
        'HudKnockDown': (640 - 72*scale, 489 - 24*scale, scale),
        'HudMedkit': (640 - 48*scale, 496 - 19*scale, scale),
        'HudNageWaza': (760, 360 - 12*scale, scale),
        'HudLockpicking': (640 - 100*scale, 585 - 20*scale, scale),
        'HudInfoPanel': (640 - 100*scale, 576 - 12*scale, scale),
        'HudOutOfMap': (640 - 100*scale, 576 - 12*scale, scale),
        # Two separate anchored panels share this parent. Scaling the parent
        # would push the hint with a title outside the left side of the screen.
        'HudTutorialDI/G_Inner': (100 - 145.6*scale, 12 - 12*scale, scale),
        'HudTutorialDI/G_InnerHithTitle': (None, None, scale),
        'HudBigMessages/G_Center': (640 - 129*scale, 360 - 130*scale, scale),
        'HudDialogue/G_Window': (168 - 336*dialogue, window_top, dialogue),
        'HudDialogue/G_WindowSmall': (168 - 260.5*dialogue, window_top, dialogue),
        'HudDialogue/T_SkipHint': (744 - 150*scale, -266, scale),
    }


def extra_scenes(width, height, prompts):
    """The feed uses a centered canvas. The tutorial starts at the viewport top."""
    if prompts == 100:
        return {}
    scale = prompts / 100
    half_height = 640 * height / width
    # Keep the last line and the input underneath it together as the log grows up.
    baseline = 525 + (half_height - 360) * .55
    feed = {
        'HudMessages': (99, baseline - 110*scale, scale),
        'HudChatInput': (99, baseline + 2*scale, scale),
    }
    # The widest card spans 752 units. Leave room for its frame and controls.
    card = min(scale, 1.6, (half_height - 12) / 275)
    x, y = 640 * (1 - card), half_height - 360 * card
    prefix = 'G_Content/G_Normal/'
    tutorial = {
        prefix + 'G_Info': (x, y, card),
        prefix + 'G_Control': (x, y + 585*card, card),
        prefix + 'G_PieOut': (x + 865*card, y + 162.53*card, card),
    }
    return {
        OVERLAY_FILE: ('Overlay', feed, {'HudMessages'}),
        TUTORIAL_FILE: ('MenuTimeFreezingTutorial', tutorial, {prefix + 'G_Info', prefix + 'G_Control'}),
    }


def blocks_for(data, scene, paths):
    """Read only scene properties and requested widget branches, never timelines."""
    parser = expat.ParserCreate()
    stack, blocks, scenes = [], [], []
    parents = {''}
    for path in paths:
        while '/' in path:
            path = path.rsplit('/', 1)[0]
            parents.add(path)

    def start(name, attrs):
        stack.append([name, parser.CurrentByteIndex, None])

    def end(name):
        _, begin, _ = stack.pop()
        if (name != 'Properties' or not 2 <= len(stack) <= 5 or
                stack[0][0] != 'XuiCanvas' or stack[1][0] != 'XuiScene'):
            return
        parent = '' if len(stack) <= 3 else stack[-2][2]
        if parent not in parents or data[parser.CurrentByteIndex:parser.CurrentByteIndex+13] != b'</Properties>':
            return
        stop = parser.CurrentByteIndex + len(b'</Properties>')
        p = ET.fromstring(data[begin:stop])
        if len(stack) == 2:
            scenes.append(p)
            return
        name = p.findtext('Id')
        if not name or '/' in name:
            return
        key = (parent + '/' if parent else '') + name
        stack[-1][2] = key
        if key in paths or len(stack) == 3:
            blocks.append((key, begin, stop, p))

    def reject_dtd(*args):
        raise ValueError('unsupported XUI doctype')

    parser.StartDoctypeDeclHandler = reject_dtd
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(data, True)
    if (len(scenes) != 1 or scenes[0].findtext('Id') != scene
            or float(scenes[0].findtext('Width', '0')) != 1280
            or float(scenes[0].findtext('Height', '0')) != 720):
        raise ValueError(f'unknown {scene} canvas')
    return blocks


def properties(data):
    return [(begin, stop, p) for _, begin, stop, p in blocks_for(data, 'HUD_DI', ())]


def vector(p, name):
    xyz = tuple(map(float, p.findtext(name, '0,0,0').split(',')))
    if len(xyz) != 3 or not all(map(isfinite, xyz)):
        raise ValueError(f'invalid {name}')
    return xyz


def adjust(data, targets, scene='HUD_DI', required=('StackObjectives',)):
    edits, found = [], set()
    for name, start, end, p in blocks_for(data, scene, targets):
        if name not in targets:
            continue
        if name in found:
            raise ValueError(f'ambiguous HUD widget {name}')
        found.add(name)
        x, y, scale = targets[name]
        position = p.find('Position')
        if x is not None:
            px, py, _ = vector(p, 'Pivot')
            _, _, z = vector(p, 'Position')
            if position is None:
                if name != 'G_Content/G_Normal/G_Info':
                    raise ValueError(f'missing position for {name}')
                position = ET.SubElement(p, 'Position')
            # At 140% on 960x1080 the radar centre was 59 px above its
            # expected position. Compensate on Y only, in proportion to zoom.
            # The aggro bar and objectives already use the correct origin.
            if name == 'HudRadar':
                y += 2 * py * (scale - 1)
            position.text = f'{x + (scale-1)*px:.6f},{y + (scale-1)*py:.6f},{z:.6f}'
        size = p.find('Scale')
        if size is None:
            size = ET.Element('Scale')
            if position is not None:
                size.tail = position.tail
                p.insert(list(p).index(position) + 1, size)
            else:
                p.append(size)
        size.text = f'{scale:.6f},{scale:.6f},1.000000'
        edits.append((start, end, ET.tostring(p, encoding='utf-8', short_empty_elements=False)))
    if not found.issuperset(required) or (scene == 'HUD_DI' and
            not found.intersection(('health_wrap', 'HudHealthIndicator', 'HudRadar'))):
        raise ValueError(f'unrecognized {scene} widgets')
    output = bytearray(data)
    for start, end, replacement in reversed(edits):
        output[start:end] = replacement
    return bytes(output), len(found)


def entry_key(entry):
    return entry.filename.replace('\\', '/').casefold()


def read_scenes(dw, names):
    """Resolve each XUI independently. Never override a broken mod with a lower layer."""
    missing = set(names)
    scenes = {}
    for index in (3, 2, 1, 0):
        if not missing:
            break
        path = child(dw, f'Data{index}.pak')
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f'unsupported {path.name}')
        if not path.exists() or not path.stat().st_size:
            continue
        with ZipFile(path) as archive:
            entries = {}
            for entry in archive.infolist():
                key = entry_key(entry)
                if key in missing:
                    entries[key] = None if key in entries else entry
            for key, entry in entries.items():
                missing.remove(key)
                if entry is None or entry.file_size > MAX_XML:
                    if key == HUD_FILE:
                        raise ValueError('duplicate or oversized HUD')
                    continue
                scenes[key] = (path, archive.read(entry))
    if HUD_FILE not in scenes:
        raise ValueError('hud.xui not found')
    return scenes


def write_pak(output, original, changes):
    """Replace matching members once. Preserve all unrelated mods and the ZIP comment."""
    exists = original.is_file() and original.stat().st_size
    rebuild = any(source == original for source, _ in changes.values())
    if exists and not rebuild:
        with original.open('rb') as previous:
            shutil.copyfileobj(previous, output)
    with ZipFile(output, 'a' if output.tell() else 'w') as archive:
        replaced = set()
        if rebuild:
            with ZipFile(original) as previous:
                archive.comment = previous.comment
                for item in previous.infolist():
                    key = entry_key(item)
                    if key in changes:
                        archive.writestr(copy(item), changes[key][1])
                        replaced.add(key)
                    else:
                        with previous.open(item) as src, archive.open(copy(item), 'w') as dest:
                            shutil.copyfileobj(src, dest)
        for key, (_, data) in changes.items():
            if key not in replaced:
                archive.writestr(ZipInfo(key), data, compress_type=ZIP_DEFLATED)


def mount_hud(player, directory, hud, text, prompts=DEFAULT_PROMPTS):
    from partydeck_managed_mods import activate, private_directory
    from partydeck_umu import private_game_file

    label = f'PartyDeck Dying Light {player.name.upper()} HUD:'
    try:
        width, height = (int(os.environ.get('PARTYDECK_PLAYER_' + k, '0')) for k in ('WIDTH', 'HEIGHT'))
        targets = layout(width, height, hud, text, prompts)
        if not targets:
            return
        dw = child(directory, 'DW')
        if dw.is_symlink() or not dw.is_dir():
            raise ValueError('missing game DW directory')
        dest = child(dw, 'Data3.pak')
        extras = extra_scenes(width, height, prompts)
        scenes = read_scenes(dw, (HUD_FILE, *extras))
        source, data = scenes[HUD_FILE]
        patched, count = adjust(data, targets)
        changes = {HUD_FILE: (source, patched)} if patched != data else {}
        applied = []
        for key, (scene, widgets, required) in extras.items():
            if key not in scenes:
                continue
            path, raw = scenes[key]
            try:
                result, changed = adjust(raw, widgets, scene, required)
            except (ValueError, ET.ParseError, expat.ExpatError) as error:
                print(f'{label} {key} unchanged ({error})', flush=True)
                continue
            if result != raw:
                changes[key] = (path, result)
            applied.append(scene)
            count += changed
        if not changes:
            return dest if source == dest else None
        target = dest if dest.exists() else dw
        if target == dest:
            with private_game_file(player, dest) as tmp:
                write_pak(tmp, dest, changes)
        else:
            view = private_directory(player, 'dying-light-hud', dw, set())
            with (view/dest.name).open('xb') as tmp:
                write_pak(tmp, dest, changes)
            activate(view, dw)
        print(f'{label} {width}x{height} {hud}% missions={text}% prompts={prompts}% '
              f'({count} widgets, extras={",".join(applied) or "-"}, '
              f'{source.name} -> private {dest.name})', flush=True)
        return target
    except (OSError, ValueError, RuntimeError, LookupError, BadZipFile, EOFError, zlib.error, ET.ParseError,
            expat.ExpatError, subprocess.SubprocessError) as error:
        print(f'{label} original ({error})', flush=True)
