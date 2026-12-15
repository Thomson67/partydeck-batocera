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
MAX_XML = 16 * 1024 * 1024


def layout(width, height, hud, text):
    """Visual top-left corners in HUD_DI's centered 1280 × 720 coordinate system."""
    if not (0 < width <= 16384 and 0 < height <= 16384 and width * 9 < height * 16):
        return {}
    if not hud or hud not in HUD_SCALES or text not in TEXT_SCALES:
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
        'HudMpMessages': (left, health + 210*s, s),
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


def properties(data):
    """Find only the scene and its direct widgets. Leave nested animations byte-exact."""
    parser = expat.ParserCreate()
    stack, blocks = [], []

    def start(name, attrs):
        stack.append((name, parser.CurrentByteIndex))

    def end(name):
        _, begin = stack.pop()
        if (name == 'Properties' and len(stack) in (2, 3)
                and stack[0][0] == 'XuiCanvas' and stack[1][0] == 'XuiScene'):
            stop = parser.CurrentByteIndex + len(b'</Properties>')
            blocks.append((len(stack), begin, stop, ET.fromstring(data[begin:stop])))

    def reject_dtd(*args):
        raise ValueError('unsupported XUI doctype')

    parser.StartDoctypeDeclHandler = reject_dtd
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(data, True)
    scenes = [p for depth, _, _, p in blocks if depth == 2]
    if (len(scenes) != 1 or scenes[0].findtext('Id') != 'HUD_DI'
            or float(scenes[0].findtext('Width', '0')) != 1280
            or float(scenes[0].findtext('Height', '0')) != 720):
        raise ValueError('unknown HUD canvas')
    return [(begin, stop, p) for depth, begin, stop, p in blocks if depth == 3]


def vector(p, name):
    xyz = tuple(map(float, p.findtext(name, '0,0,0').split(',')))
    if len(xyz) != 3 or not all(map(isfinite, xyz)):
        raise ValueError(f'invalid {name}')
    return xyz


def adjust(data, targets):
    edits, found = [], set()
    for start, end, p in properties(data):
        name = p.findtext('Id')
        if name not in targets:
            continue
        if name in found or p.find('Position') is None:
            raise ValueError(f'ambiguous HUD widget {name}')
        found.add(name)
        x, y, scale = targets[name]
        px, py, _ = vector(p, 'Pivot')
        _, _, z = vector(p, 'Position')
        # XUI scales about Pivot, which is near the radar centre.
        position = p.find('Position')
        position.text = f'{x + (scale-1)*px:.6f},{y + (scale-1)*py:.6f},{z:.6f}'
        size = p.find('Scale')
        if size is None:
            size = ET.Element('Scale')
            size.tail = position.tail
            p.insert(list(p).index(position) + 1, size)
        size.text = f'{scale:.6f},{scale:.6f},1.000000'
        edits.append((start, end, ET.tostring(p, encoding='utf-8', short_empty_elements=False)))
    if 'StackObjectives' not in found or not found.intersection(('health_wrap', 'HudHealthIndicator', 'HudRadar')):
        raise ValueError('unrecognized HUD widgets')
    output = bytearray(data)
    for start, end, replacement in reversed(edits):
        output[start:end] = replacement
    return bytes(output), len(found)


def hud_entry(archive):
    entries = [e for e in archive.infolist() if e.filename.replace('\\', '/').casefold() == HUD_FILE]
    if len(entries) > 1:
        raise ValueError('duplicate HUD entries')
    return entries[0] if entries else None


def read_hud(dw):
    for index in (3, 2, 1, 0):
        path = child(dw, f'Data{index}.pak')
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f'unsupported {path.name}')
        if not path.exists() or not path.stat().st_size:
            continue
        with ZipFile(path) as archive:
            entry = hud_entry(archive)
            if entry:
                if entry.file_size > MAX_XML:
                    raise ValueError('oversized HUD')
                return path, archive.read(entry)
    raise ValueError('hud.xui not found')


def write_pak(output, original, source, data):
    """Keep installed mods. No extraction to disk and no per-seat ZIP timestamps."""
    exists = original.is_file() and original.stat().st_size
    if exists and source != original:
        with original.open('rb') as previous:
            shutil.copyfileobj(previous, output)
    with ZipFile(output, 'a' if output.tell() else 'w') as archive:
        entry = ZipInfo(HUD_FILE)
        entry.compress_type = ZIP_DEFLATED
        if exists and source == original:
            with ZipFile(original) as previous:
                archive.comment = previous.comment
                old = hud_entry(previous)
                for item in previous.infolist():
                    if item is old:
                        entry = copy(item)
                        continue
                    with previous.open(item) as src, archive.open(copy(item), 'w') as dest:
                        shutil.copyfileobj(src, dest)
        archive.writestr(entry, data)


def mount_hud(player, directory, hud, text):
    from partydeck_managed_mods import activate, private_directory
    from partydeck_umu import private_game_file

    label = f'PartyDeck Dying Light {player.name.upper()} HUD:'
    try:
        width, height = (int(os.environ.get('PARTYDECK_PLAYER_' + k, '0')) for k in ('WIDTH', 'HEIGHT'))
        targets = layout(width, height, hud, text)
        if not targets:
            return
        dw = child(directory, 'DW')
        if dw.is_symlink() or not dw.is_dir():
            raise ValueError('missing game DW directory')
        dest = child(dw, 'Data3.pak')
        source, data = read_hud(dw)
        patched, count = adjust(data, targets)
        if patched == data:
            return dest if source == dest else None
        target = dest if dest.exists() else dw
        if target == dest:
            with private_game_file(player, dest) as tmp:
                write_pak(tmp, dest, source, patched)
        else:
            view = private_directory(player, 'dying-light-hud', dw, set())
            with (view/dest.name).open('xb') as tmp:
                write_pak(tmp, dest, source, patched)
            activate(view, dw)
        print(f'{label} {width}x{height} {hud}% missions={text}% ({count} widgets, '
              f'{source.name} -> private {dest.name})', flush=True)
        return target
    except (OSError, ValueError, RuntimeError, LookupError, BadZipFile, EOFError, zlib.error, ET.ParseError,
            expat.ExpatError, subprocess.SubprocessError) as error:
        print(f'{label} original ({error})', flush=True)
