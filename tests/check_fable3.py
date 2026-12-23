"""Verify the Fable III profile and private mod staging without a copy of the game."""
import hashlib
import math
import os
from ipaddress import IPv4Address
from pathlib import Path
import sys
import struct
import tempfile
import zlib
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import partydeck_fable3 as fable3
import partydeck_fable3_display as display
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, private_lan_enabled, validate

# Game defaults bypass both camera archives. Explicit 65° is a real override
# because the native sprint and interaction profiles start at other angles.
with patch.object(display.subprocess, 'run') as mount:
    display.mount_display(Path('/unused'), 0, 100)
    mount.assert_not_called()
with patch.object(display, 'mount_banks') as mount:
    display.mount_display(Path('/unused'), 0, 100, nearby_voice=True)
    mount.assert_called_once_with(Path('/unused'), {'gamescripts': 0, 'gamescripts_r': 0}, 0, True)
assert display.portrait_scale(960, 1080, True) == 0.48
assert display.portrait_scale(960, 1080, False) == display.portrait_scale(1920, 540, True) == 1

# Physical J2 can publish and physical J1 can consume the private audio state.
with tempfile.TemporaryDirectory() as tmp:
    for slot, role in (('j2', 'j1'), ('j1', 'j2')):
        player = Path(tmp) / slot
        game = player / 'game'
        game.mkdir(parents=True)
        for name, size in (('movie', 128), ('guild', fable3.SPEECH_STATE_SIZE)):
            (player / f'fable3-{name}.state').write_bytes(bytes(size))
        with patch.dict(os.environ, {fable3.MOVIE_ROLE: role}), patch.object(fable3.subprocess, 'run') as mount:
            assert fable3.prepare_movie_audio(game, player)
            pairs = [(call.args[0][-2], call.args[0][-1]) for call in mount.call_args_list]
            for name in ('movie', 'guild'):
                assert (str(player / f'fable3-{name}.state'), str(game / f'pd{name}.dat')) in pairs

# Small compiled-function fixture with a state write and a render-angle load.
# The call still takes the original camera handle and argument register.
stock = (0x1e060100, 0x1603, 0x4060101)
code = struct.pack('<3I', *stock)
pool = struct.pack('<IBf', 1, 3, 65)
raw = code + pool + b'child functions'
function = ((0, 0), len(code), len(code)+len(pool), ((1, stock[1]),))
with patch.dict(display.CAMERA_FUNCTIONS, base=(function,)):
    for angle in display.FOV[1:]:
        assert display.camera_fov(raw, 'base', angle, False) == (
            struct.pack('<3IIBfBf', stock[0], 0x32000103, stock[2], 2, 3, 65, 3, angle) + b'child functions')
    try:
        display.camera_fov(raw[:4] + bytes(4) + raw[8:], 'base', 100, True)
    except ValueError:
        pass
    else:
        raise AssertionError('unrecognized camera code accepted')


def fixture_bank(entries):
    index = bytearray(struct.pack('>2I', 0, len(entries)))
    data = bytearray()
    for key, (name, pages) in enumerate(entries):
        packed = [zlib.compress(page) for page in pages]
        blob = b''.join(chunk.ljust(32768, b'\0') for chunk in packed[:-1]) + packed[-1]
        sizes = tuple(map(len, pages))
        index.extend(struct.pack('>5I', key, len(data), sum(sizes), len(blob), len(pages)))
        index.extend(struct.pack('>' + 'I'*len(pages), *sizes))
        data.extend(blob)
    for name, _ in entries:
        name = name.encode() + b'\0'
        index.extend(struct.pack('>I', len(name)) + name + bytes(28))
    page = zlib.compress(index)
    return struct.pack('>I5xII', 17 + len(page), len(page), len(index)) + page, bytes(data)


def bank_entries(header, data):
    index = zlib.decompressobj().decompress(header[17:])
    pos = 8
    entries = []
    for _ in range(struct.unpack_from('>I', index, 4)[0]):
        offset, length, size, blocks = struct.unpack_from('>4I', index, pos + 4)
        contents = data[offset:offset+size]
        pages = [zlib.decompressobj().decompress(contents[j:j+32768])
                 for j in range(0, size, 32768)]
        assert tuple(map(len, pages)) == struct.unpack_from('>' + 'I'*blocks, index, pos + 20)
        assert length == sum(map(len, pages))
        entries.append(b''.join(pages))
        pos += 20 + 4 * blocks
    return entries


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


# Language selection also works before joining a session and with no display overrides.
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    player = root / 'j2'
    player.mkdir()
    game = root / 'Fable3.exe'
    offset = 0x3189ad
    stock = bytes.fromhex('e8 6e762e01 50 8d8424 a1000000 6a55 50 e8 35abe000 83c40c')
    original = bytes(offset) + stock + b'end'
    game.write_bytes(original)
    def check_language(args, *, check):
        staged = Path(args[2])
        assert args[:2] == ['mount', '--bind'] and Path(args[3]) == game and check
        assert staged.is_relative_to(player)
        data = staged.read_bytes()
        assert data[:offset] == original[:offset] and data[offset + len(stock):] == b'end'
        block = data[offset:offset + len(stock)]
        assert block[:9] == bytes.fromhex('8d8424 9d000000 c700') and block[13:16] == bytes.fromhex('c74004')
        assert (block[9:13] + block[16:20]).split(b'\0', 1)[0].decode('ascii') == language
    with (patch.object(display, 'GAME_HASH', digest(original)),
          patch.object(display.subprocess, 'run', side_effect=check_language) as mount):
        for language in ('auto', 'fr-fr'):
            display.mount_game_image(root, player, 1, False, language=language)
        mount.assert_not_called()
        for language in ('fr-fr', 'zh-cht'):
            pack = root / 'Data' / 'Language' / language.upper() / 'Text'
            pack.mkdir(parents=True)
            (pack / 'Book.Babel').write_bytes(b'localized text')
            display.mount_game_image(root, player, 1, False, language=language)
        assert mount.call_count == 2 and game.read_bytes() == original
        display.mount_game_image(root, player, 1, False, language='auto')
        assert mount.call_count == 2

# Gameface projects run origins and rasterizes glyphs separately. Both must
# produce the same pixel scale, including when a second line has a new origin.
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    exe = root / 'FABLE3.EXE'
    original = bytearray(240)
    struct.pack_into('<fII', original, 0, 10.2, 0x112, 0x1bf97dc)
    struct.pack_into('<5I', original, 180, 0x1b3791c, 0x1b37914, 0x1b37974, 0x1d9e200, 0x1d9e200)
    struct.pack_into('<8I', original, 208, *([0x1b63a60] * 5 + [0x1b63a58] * 3))
    original[110:112] = bytes.fromhex('72 05')
    stock_size = display.KEYCAP_POINT_SIZE
    for pos in (32, 40):
        original[pos:pos+len(stock_size)] = stock_size
    original[64:96] = b'\xcc' * 32
    struct.pack_into('<I', original, 24, 0x1b683dc)
    original[28:32] = bytes([6, 12, 12, 12])
    exe.write_bytes(original)
    player = root / 'j1'
    player.mkdir()
    def check_staged(args, *, check):
        command, bind, source, target = args
        staged = Path(source)
        assert [command, bind, Path(target), check] == ['mount', '--bind', exe, True]
        assert staged.is_relative_to(player) and os.access(staged, os.X_OK)
        contents = staged.read_bytes()
        expected = original.copy()
        if scale != 1 or zoom != 100:
            struct.pack_into('<I', expected, 4, 0x114 + (40 if scale != 1 else 24))
        if zoom != 100:
            struct.pack_into('<f', expected, 144, 4/3 * min(zoom/100, 150/menu_pct))
            struct.pack_into('<2I', expected, 192, 0x5688, 0x5688)
        if scale != 1:
            angle, = struct.unpack_from('<f', contents)
            glyph_unit, = struct.unpack_from('<f', contents, 128)
            projection = math.tan(math.radians(10.2 / 2)) / math.tan(math.radians(angle / 2))
            assert math.isclose(1280 * height / 720 * projection, 0.96 * width, rel_tol=1e-6)
            assert math.isclose(height * glyph_unit, height / 720 * projection, rel_tol=1e-6)
            struct.pack_into('<f', expected, 0, angle)
            struct.pack_into('<I', expected, 8, 0x5678)
            struct.pack_into('<f', expected, 128, glyph_unit)
            struct.pack_into('<2f', expected, 136, 16*scale, 32*scale)
            struct.pack_into('<f', expected, 148, 128/3*scale)
            struct.pack_into('<3I', expected, 180, 0x5680, 0x5684, 0x568c)
            for slot, stock, base in ((152, 14, 20), (160, 16, 22)):
                measure, draw = struct.unpack_from('<2f', contents, slot)
                assert math.isclose(draw, min(base * menu_pct / 100, stock / scale), rel_tol=1e-6)
                assert math.isclose(draw * scale, measure, rel_tol=1e-6) and measure <= stock
                struct.pack_into('<2f', expected, slot, measure, draw)
            struct.pack_into('<8I', expected, 208, *([0x5690] * 3 + [0x5694] * 2 + [0x5698] * 2 + [0x569c]))
            margin = round(12*scale)
            struct.pack_into('<f', expected, 132, margin)
            struct.pack_into('<I', expected, 24, 0x567c)
            struct.pack_into('4B', expected, 28, round(6*scale), margin, margin, margin)
            for pos in (32, 40):
                assert contents[pos] == 0xe8 and pos + 5 + struct.unpack_from('<i', contents, pos+1)[0] == 64
                assert contents[pos+5:pos+8] == b'\x90' * 3
                expected[pos:pos+8] = contents[pos:pos+8]
            routine = stock_size + b'\x68' + struct.pack('<f', scale) + bytes.fromhex('f30f590424 8d642404 c3')
            expected[64:64+len(routine)] = routine
        if skip:
            expected[110:112] = bytes.fromhex('90 90')
        assert contents == expected
    with (patch.multiple(display, GAME_HASH=digest(original), GUI_LENS_OFFSET=0,
                         RDATA_SIZE_OFFSET=4, RDATA_SIZE=0x112, GLYPH_SCALE_OFFSET=128,
                         GLYPH_OPERAND_OFFSET=8, GLYPH_SCALE_ADDRESS=0x5678,
                         KEYCAP_SIZE_SITES=(32, 40), KEYCAP_SIZE_ROUTINE=64,
                         KEYCAP_MARGIN_OPERAND=24, KEYCAP_MARGIN_BYTES=((28, 6), (29, 12), (30, 12), (31, 12)),
                         SPLASH_MEASURE_OPERANDS=(180,), SPLASH_CAP_OPERANDS=(184,), SPLASH_NARROW_MARGIN=188,
                         WORLD_CAPTIONS=((0x1b63a60, 14, 20, (208, 212, 216), (220, 224)),
                                         (0x1b63a58, 16, 22, (228, 232), (236,))),
                         FONT_PIXEL_OPERANDS=(192, 196), STARTUP_PLAY_NEXT_OFFSET=110),
          patch.object(display.subprocess, 'run', side_effect=check_staged) as mounted):
        for width, height in ((960, 1080), (720, 1080), (1080, 1440), (1920, 540)):
            scale = display.portrait_scale(width, height, True)
            for skip in (True, False):
                for zoom in display.TEXT_SCALE:
                    for menu_pct in (display.PORTRAIT_MENU_SCALE if scale != 1 else (100,)):
                        mounted.reset_mock()
                        display.mount_game_image(root, player, scale, skip, zoom, menu_pct)
                        assert mounted.call_count == int(scale != 1 or skip or zoom != 100)
                        assert exe.read_bytes() == original and not list(player.iterdir())
        mounted.reset_mock()
        exe.write_bytes(original + b'other build')
        for scale, skip in ((0.48, False), (1, True)):
            try:
                display.mount_game_image(root, player, scale, skip)
            except ValueError:
                pass
            else:
                raise AssertionError('unsupported executable accepted')
        mounted.assert_not_called()
        assert not list(player.iterdir())

fonts = b'TEXT\r\n1\r\nfont\r\n0\r\n20\r\n' * 105
screen = b'original menu presentation'
header, packed = fixture_bank((('hud.fac', (fonts,)), ('options.bgf', (screen,))))
with (patch.dict(display.BANKS, guiscripts=digest(header)),
      patch.object(display, 'HUD_FONTS', ('fonts', 8, digest(fonts)))):
    for zoom in (100, 125):
        h, d = display.patched_bank('guiscripts', header, packed, zoom)
        updated_fonts, options = bank_entries(h, d)
        assert updated_fonts == (fonts if zoom == 100 else fonts.replace(b'20', b'25'))
        assert options == screen

# The menu root and inactive reticles occur in both authored and compiled
# scenes. A multi-page resource must keep all subsequent page boundaries.
hud_behavior = b'function self:onInitialize() end'
resources = [('hud.lua', (hud_behavior,))]
# Location and enemy introductions use one centred, wrapping label. Its
# authored style and runtime font must scale without zooming the scene.
assert {name for name, *_ in display.PORTRAIT_OPTIONS if name.startswith('intermissionbox.')} == {
    'intermissionbox.bgf', 'intermissionbox.fac'}
assert display.MENU_FONT_COUNTS['intermissionbox'] == 1
for kind, layout in display.PORTRAIT_TRANSFORMS.items():
    scene, extension = kind.split('.')
    widgets = display.HUD_WIDGETS.get(scene, ())
    widget_positions = []
    for index, position, *_ in widgets:
        base = 0x30 + index * 0x60
        widget_positions += ([position+48, position+56] if extension == 'bgf' else [base+36, base+40])
    last = max([pos for pos, _ in layout] + widget_positions, default=0)
    first = bytearray(last + 4)
    for position in widget_positions:
        struct.pack_into('>f', first, position, 1)
    for offset, stock in layout:
        struct.pack_into('>f', first, offset, stock)
    if extension == 'bgf':
        point = display.POINT_SIZE + struct.pack('>f', 16) + display.TEXT_RED
        # The point-size property crosses the compression page boundary.
        count = display.MENU_FONT_COUNTS[scene]
        pages = (bytes(first) + point[:5], point[5:] + point * (count-1))
    else:
        pages = (bytes(first),)
    resources.append((kind, pages))
topic_font = b'TEXT\r\n%d\r\nTOPIC\r\n0\r\n20\r\n0.75\r\n0.25\r\n2\r\n1\r\n'
for scene, count in display.MENU_FONT_COUNTS.items():
    text = fonts[:len(fonts)//105] * count
    if scene == 'interactionmode':
        text = b''.join(topic_font % i for i in range(1, count+1))
    resources.append((scene + '.fac', (text,)))
header, data = fixture_bank(resources)
records = []
record = 8
for kind, pages in resources:
    records.append((kind, record, digest(b''.join(pages))))
    record += 20 + 4*len(pages)
targets = {name for name, *_ in display.PORTRAIT_TARGETS}
with (patch.dict(display.BANKS, guiscripts=digest(header)),
      patch.object(display, 'PORTRAIT_TARGETS', [r for r in records if r[0] in targets]),
      patch.object(display, 'PORTRAIT_OPTIONS', [r for r in records if r[0] not in targets])):
    for size in (0, *display.PORTRAIT_MENU_SCALE):
        text = 125 if size == 120 else 100
        changed = bank_entries(*display.patched_bank('guiscripts', header, data, text, size))
        for (kind, pages), actual in zip(resources, changed):
            scene, extension = kind.split('.')
            original = b''.join(pages)
            if not size or (size == 100 and kind not in targets):
                assert actual == original, kind
                continue
            if kind == 'hud.lua':
                assert actual == original + b'\n' + (ROOT / 'scripts/fable3-corner-panel.lua').read_bytes()
                continue
            if extension == 'fac':
                points = (20 * size + 50) // 100
                if scene == 'interactionmode':
                    rows = actual.split(b'TEXT\r\n')[1:]
                    assert len(rows) == display.MENU_FONT_COUNTS[scene]
                    for row in rows:
                        oid, _, mode, font, width, _, align, _ = row.splitlines()
                        assert int(font) == points
                        expected = (b'1', b'0.225', b'0') if int(oid) in (19, 21, 39, 60) else (b'0', b'0.75', b'2')
                        assert (mode, width, align) == expected
                else:
                    assert actual == original.replace(b'20', str(points).encode()), kind
                continue
            for offset, _ in display.PORTRAIT_TRANSFORMS[kind]:
                expected = -8192.0 if scene == 'hud' else size / 100
                assert math.isclose(struct.unpack_from('>f', actual, offset)[0], expected, rel_tol=1e-6)
            if extension == 'bgf':
                points = (16 * size + 50) // 100
                assert actual.count(display.POINT_SIZE + struct.pack('>f', points) + display.TEXT_RED) == display.MENU_FONT_COUNTS[scene]
            if scene == 'interactionmode' and extension == 'bgf':
                for width_at in display.DIALOGUE_TITLES.values():
                    assert math.isclose(struct.unpack_from('>f', actual, width_at)[0], 288 / 1280, rel_tol=1e-6)
                    assert struct.unpack_from('>I', actual, width_at+0x120)[0] == 1
                    assert struct.unpack_from('>I', actual, width_at+0x170)[0] == 0
            if size > 100:
                for index, position, x, y, left, right, bottom, top in display.HUD_WIDGETS.get(scene, ()):
                    base = 0x30 + index * 0x60
                    offsets = ((position, position+8, position+48, position+56) if extension == 'bgf'
                               else (base+12, base+16, base+36, base+40))
                    dx, dy, sx, sy = [struct.unpack_from('>f', actual, offset)[0] for offset in offsets]
                    assert 0 < sx <= size/100 + 1e-6 and sx == sy
                    assert -640 <= x + dx + left*sx <= x + dx + right*sx <= 640
                    assert -640 <= y + dy + bottom*sy <= y + dy + top*sy <= 640
                    if scene == 'hud' and index == 509:
                        gauge_top = y + dy - 204 * sy
                    if scene == 'hud' and index == 536:
                        assert y + dy + bottom*sy >= gauge_top + 8*sy - 1e-4

# Dialogue masks are authored at their left edge. The compiled mask and
# the outgoing title store pivot compensation, separately from placement.
authored = bytearray(0x10800)
compiled = bytearray(0x30 + 38 * 0x60)
mask = 0x30 + 35 * 0x60
outgoing = 0x30 + 14 * 0x60
for offset, value in ((0x1055d, -50.), (0x10575, -12.), (0x1057d, -71.),
                      (0x105a5, 3.5), (0x105ad, 1.5), (0xf07c, -67.), (0xf084, 2.)):
    struct.pack_into('>f', authored, offset, value)
struct.pack_into('>2f', compiled, mask+12, 50., 0.)
struct.pack_into('>2f', compiled, mask+36, 3.5, 1.5)
struct.pack_into('>2f', compiled, outgoing+12, 37., 0.)
titles = ((16, 0xf2c5, -77.), (22, 0xf88e, -70.), (29, 0xff6d, -70.))
for index, offset, old_x in titles:
    struct.pack_into('>f', authored, offset, old_x)
    struct.pack_into('>f', compiled, 0x30 + index*0x60 + 12, old_x)
display.fit_dialogue_rows(authored, 'bgf')
display.fit_dialogue_rows(compiled, 'bsg')
assert struct.unpack_from('>2f', compiled, mask+12) == (50., 0.)
assert struct.unpack_from('>2f', compiled, outgoing+12) == (37., 0.)
assert struct.unpack_from('>f', authored, 0xf07c)[0] + 37 == -38.
for index, offset, old_x in titles:
    x, = struct.unpack_from('>f', authored, offset)
    assert x == struct.unpack_from('>f', compiled, 0x30 + index*0x60 + 12)[0]
    assert x == old_x + 32 and x + 288 == old_x + 320
pivot, = struct.unpack_from('>f', authored, 0x1055d)
mask_x, = struct.unpack_from('>f', authored, 0x10575)
mask_y, = struct.unpack_from('>f', authored, 0x1057d)
sx, sy = struct.unpack_from('>2f', compiled, mask+36)
assert sx == struct.unpack_from('>f', authored, 0x105a5)[0]
assert sy == struct.unpack_from('>f', authored, 0x105ad)[0]
left, right = mask_x + (-50-pivot)*sx, mask_x + (50-pivot)*sx
# Button1/2/3 local title starts (including the Buttons and button pivots).
for start in (73-43+67-38, 73-42+67-38, 73-30+67-45):
    assert left < start and start + 288 < right
# Top and bottom rows keep their full button height inside the scroll mask.
assert mask_y - 50*sy <= -28 + (-107-16)*1.75
assert mask_y + 50*sy >= -28 + (-37+16)*1.75

# At 140% an offset background can exceed the viewport while its contents
# still fit. Shorten only the overflowing dimension in both scene formats.
tree = bytearray(48 + 2*96)
struct.pack_into('>I', tree, 36, 2)
struct.pack_into('>iIB', tree, 48, -1, 1, 1)
struct.pack_into('>2f', tree, 48+36, 1, 1)
mesh = 48+96
struct.pack_into('>iIB', tree, mesh, 0, 7, 2)
struct.pack_into('>f', tree, mesh+12, 12)
struct.pack_into('>2f', tree, mesh+36, 1, 1)
struct.pack_into('>6f', tree, mesh+60, -512, -128, 0, 512, 128, 0)
assert not display.menu_frame_limits(tree, 1.2)
limits = display.menu_frame_limits(tree, 1.4)
assert list(limits) == [7]
props = [(0x9c65440c, 1.), (0x9c66444b, 1.)] + [(i, 0.) for i in range(8)]
authored = bytearray(struct.pack('>IBBI', 7, 1, 1, len(props)))
authored.extend(b''.join(struct.pack('>If', key, value) for key, value in props))
display.fit_menu_frames(authored, 'bgf', limits)
display.fit_menu_frames(tree, 'bsg', limits)
sx, sy = struct.unpack_from('>2f', tree, mesh+36)
assert sx == struct.unpack_from('>f', authored, 14)[0] < 1 and sy == struct.unpack_from('>f', authored, 22)[0] == 1
for width, height in ((960, 1080), (600, 800), (720, 721)):
    px = height / 720 * display.portrait_scale(width, height, True)
    assert (12 + 512*sx) * 1.4 * px < width/2 and 128 * 1.4 * px < height/2

# A left-aligned text field close to the right edge has less available
# width than a right-aligned one at the same pivot. Both scene formats
# must pass the same width to the game's word wrapping code.
struct.pack_into('>B', tree, mesh+8, 5)
struct.pack_into('>f', tree, mesh+12, 400)
struct.pack_into('>2f', tree, mesh+36, 1.4, 1.4)
widths = display.text_width_limits(tree)
assert 0 < widths[7][0] < widths[7][1] < widths[7][2]
assert 400 + widths[7][0]*1.4*1280 <= 638
keys = [(0x996b7105, struct.pack('>f', 0.75)), (0x88ba002a, bytes(4)), (0x2134b04c, bytes(4))]
keys.extend((i, bytes(4)) for i in range(32-len(keys)))
text_node = bytearray(struct.pack('>IBBI', 7, 4, 1, len(keys)))
text_node.extend(b''.join(struct.pack('>I', key)+value for key, value in keys))
display.bound_text_boxes(text_node, widths)
assert struct.unpack_from('>f', text_node, 14)[0] == widths[7][0]
assert struct.unpack_from('>I', text_node, 30)[0] == 1
text_record = b'TEXT\r\n7\r\nTEST\r\n0\r\n16\r\n0.75\r\n0.25\r\n0\r\n1\r\n2\r\n'
lines = display.scale_fonts(text_record, 140, 1, widths).splitlines()
assert lines[4] == b'22' and math.isclose(float(lines[5]), widths[7][0], abs_tol=1e-6)

camera_header, camera_data = fixture_bank((('camera.lua', (raw,)),))
camera_record = (('base', 8, digest(raw)),)
with (tempfile.TemporaryDirectory() as temporary,
      patch.dict(display.BANKS, gamescripts=digest(camera_header), gamescripts_r=digest(camera_header)),
      patch.dict(display.CAMERA_ENTRIES, gamescripts=camera_record, gamescripts_r=camera_record),
      patch.dict(display.CAMERA_FUNCTIONS, base=(function,))):
    directory = Path(temporary)
    root = directory / 'data'
    root.mkdir()
    for name in ('gamescripts', 'gamescripts_r'):
        (root / (name + '.bnk')).write_bytes(camera_header)
        (root / (name + '.bnk.dat')).write_bytes(camera_data)
    for angle in (65, 100):
        with patch.object(display.subprocess, 'run') as mount:
            display.mount_display(directory, angle, 100)
            assert [Path(call.args[0][-1]).name for call in mount.call_args_list] == [
                name + suffix for name in ('gamescripts', 'gamescripts_r') for suffix in ('.bnk', '.bnk.dat')
            ]

# A camera error must leave the HUD available even with automatic joining off.
for join in ('', 'j2'):
    for failed in ('gamescripts', 'guiscripts'):
        attempts = []
        def record_group(directory, banks, menu_scale, nearby_voice):
            assert menu_scale == 120 and not nearby_voice
            attempts.append(tuple(banks))
            if failed in banks:
                raise ValueError(failed)
        with (patch.dict(os.environ, {fable3.AUTOJOIN: join}),
              patch.object(display, 'mount_banks', side_effect=record_group)):
            display.mount_display(Path('/unused'), 100, 125, 120)
        assert attempts == [('gamescripts', 'gamescripts_r'), ('guiscripts',)]

with tempfile.TemporaryDirectory() as temporary:
    base = Path(temporary)
    rom = base / 'Fable III.wsquashfs'
    data = validate(defaults(rom), rom)
    assert data['players'] == '2' and data['adapter'] == fable3.ADAPTER
    assert data[fable3.ADAPTER]['music_j1_only'] is True
    data[fable3.ADAPTER]['music_j1_only'] = False
    assert validate(data, rom)[fable3.ADAPTER]['music_j1_only'] is False
    del data[fable3.ADAPTER]['music_j1_only']
    assert validate(data, rom)[fable3.ADAPTER]['music_j1_only'] is True
    assert private_lan_enabled(data, 2) and not private_lan_enabled(data, 1)
    assert recipe_for(rom).adapter == fable3.ADAPTER
    del data[fable3.ADAPTER]
    assert validate(data, rom)[fable3.ADAPTER]['vsync'] is False
    assert data[fable3.ADAPTER]['skip_intro'] is False
    data[fable3.ADAPTER]['skip_intro'] = True
    assert validate(data, rom)[fable3.ADAPTER]['skip_intro'] is True
    assert data[fable3.ADAPTER]['host_player'] == 1
    assert data[fable3.ADAPTER]['portrait_menu_scale'] == 120
    data[fable3.ADAPTER]['host_player'] = 2
    assert validate(data, rom)[fable3.ADAPTER]['host_player'] == 2
    del data[fable3.ADAPTER]['nearby_voice']
    assert validate(data, rom)[fable3.ADAPTER]['nearby_voice'] is True
    data[fable3.ADAPTER]['nearby_voice'] = False
    assert validate(data, rom)[fable3.ADAPTER]['nearby_voice'] is False
    assert data[fable3.ADAPTER]['language'] == 'auto'
    data[fable3.ADAPTER]['language'] = 'fr-fr'
    assert validate(data, rom)[fable3.ADAPTER]['language'] == 'fr-fr'
    data[fable3.ADAPTER]['portrait_menu_scale'] = 140
    assert validate(data, rom)[fable3.ADAPTER]['portrait_menu_scale'] == 140
    for key, bad in (('host_player', 3), ('host_player', True), ('portrait_menu_scale', 130), ('language', 'unknown')):
        saved = data[fable3.ADAPTER][key]
        data[fable3.ADAPTER][key] = bad
        try:
            validate(data, rom)
        except ValueError:
            pass
        else:
            raise AssertionError((key, bad))
        data[fable3.ADAPTER][key] = saved
    assert data[fable3.ADAPTER]['auto_join'] is True
    data[fable3.ADAPTER]['auto_join'] = False
    assert validate(data, rom)[fable3.ADAPTER]['auto_join'] is False
    assert data[fable3.ADAPTER]['fov'] == -1 and data[fable3.ADAPTER]['text_scale'] == 0
    data[fable3.ADAPTER].update(fov=80, text_scale=125)
    assert validate(data, rom)[fable3.ADAPTER]['text_scale'] == 125
    for bad in (True, '80', 180):
        data[fable3.ADAPTER]['fov'] = bad
        try:
            validate(data, rom)
        except ValueError:
            pass
        else:
            raise AssertionError('unsupported camera angle accepted')
    data[fable3.ADAPTER]['fov'] = 80
    data[fable3.ADAPTER]['vsync'] = True
    assert validate(data, rom)[fable3.ADAPTER]['vsync'] is True

    prefix = base / 'prefix'
    game = prefix / 'game'
    game.mkdir(parents=True)
    (game / 'FABLE3.EXE').write_bytes(b'patch 2 fixture')
    (game / 'FableLauncher.exe').touch()
    (game / 'XLIVE.DLL').write_bytes(b'original')
    (game / 'XLiveLessNess').mkdir()
    (game / 'XLiveLessNess' / 'friends.ini').write_bytes(b'solo friends')
    archive = base / 'mod.zip'
    with ZipFile(archive, 'w') as package:
        for index, name in enumerate(fable3.PAYLOAD):
            package.writestr(f'{fable3.RELEASE}/payload/{name}', f'payload {index}')

    player = base / 'j1'
    peer = IPv4Address('192.168.247.12')
    with patch.object(fable3.subprocess, 'run') as mount:
        try:
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
        except ValueError as error:
            assert fable3.GAME_HASH in str(error)
        else:
            raise AssertionError('unsupported executable accepted')
        mount.assert_not_called()

    digest = hashlib.sha256((game / 'FABLE3.EXE').read_bytes()).hexdigest()
    with patch.object(fable3, 'GAME_HASH', digest), patch.object(fable3.subprocess, 'run'):
        try:
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
        except ValueError:
            pass
        else:
            raise AssertionError('unverified archive accepted')
        assert not (player / fable3.ADAPTER).exists()

    with (patch.object(fable3, 'GAME_HASH', digest),
          patch.object(fable3, 'ARCHIVE_HASH', hashlib.sha256(archive.read_bytes()).hexdigest()),
          patch.object(fable3, '__file__', str(ROOT / 'partydeck_fable3.py')),
          patch.object(fable3.subprocess, 'run') as mount):
        for index in (1, 2):
            player = base / f'j{index}'
            other = 3 - index
            peer = IPv4Address(f'192.168.247.{10 + other}')
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            upper = player / fable3.ADAPTER / 'upper'
            xlln = upper / 'XLiveLessNess'
            assert (upper / 'XLIVE.DLL').read_bytes() == b'payload 0'
            assert (xlln / 'modules/xlln-fable-3.dll').read_bytes() == b'payload 1'
            ini = xlln / 'xlln-config-1.ini'
            friends = xlln / 'friends.ini'
            assert f'xlive_username_p1 = PartyDeck J{index}' in ini.read_text()
            assert f'IP={peer}' in friends.read_text()
            assert f'Name=PartyDeck J{other}' in friends.read_text()
            mount.assert_called_with(
                ['mount', '-t', 'overlay', '-o',
                 f'lowerdir={game},upperdir={upper},workdir={upper.parent / "work"}',
                 'overlay', str(game)], check=True)
            assert (upper / 'pdnet.dll').read_bytes() == (ROOT / 'plugins/pdnet.dll').read_bytes()
            with patch.dict(os.environ, {fable3.AUTOJOIN: f'j{other}'}):
                fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            module = xlln / 'modules' / fable3.JOIN_MODULE
            assert module.read_bytes() == (ROOT / 'plugins' / fable3.JOIN_MODULE).read_bytes()
            ini.write_text('persisted profile')
            friends.write_text('persisted friends')
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            assert not module.exists()
            assert ini.read_text() == 'persisted profile'
            assert friends.read_text() == 'persisted friends'
        users = prefix / 'drive_c/users'
        users.mkdir(parents=True)
        with tempfile.TemporaryDirectory(dir=users) as profile:
            roaming = Path(profile) / 'AppData/Roaming'
            roaming.mkdir(parents=True)
            with patch.object(fable3, 'write_bytes', side_effect=PermissionError('read-only video settings')) as write:
                fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            assert write.call_args.args[0] == roaming / 'Lionhead Studios/Fable 3/VideoOptions.xml'

    video = Path('drive_c/users/steamuser/AppData/Roaming/Lionhead Studios/Fable 3/VideoOptions.xml')
    xml = ('<Settings><ScreenResolutionX type="int">800</ScreenResolutionX>'
           '<ScreenResolutionY type="int">600</ScreenResolutionY><VSync>True</VSync></Settings>')
    other_prefix = player / 'umu-private/compatdata/fable/pfx'
    for location in (prefix, other_prefix):
        (location / video).parent.mkdir(parents=True)
        (location / video).write_text(xml, encoding='utf-16')
    for width, height in ((1920, 540), (960, 1080), (1920, 1080)):
        assert fable3.apply_video_resolution(prefix, player, width, height) == 2
        for location in (prefix, other_prefix):
            assert (location / video).read_text(encoding='utf-16') == (
                xml.replace('800', str(width)).replace('600', str(height)).replace('True', 'False'))
    (prefix / video).write_text(xml.replace('ScreenResolutionY', 'Missing'))
    assert fable3.apply_video_resolution(prefix, player, 1280, 720) == 1
    assert (prefix / video).read_text() == xml.replace('ScreenResolutionY', 'Missing')

    # Observed on Batocera: a valid root user and Roaming directory, but the
    # game's per-user video file has never been generated in this prefix.
    fresh = base / 'clean-prefix'
    root_video = fresh / str(video).replace('/steamuser/', '/root/')
    roaming = root_video.parents[2]
    roaming.mkdir(parents=True)
    (fresh / 'drive_c/users/Public').mkdir()
    assert fable3.apply_video_resolution(fresh, base / 'j1', 1920, 540) == 1
    doc = ET.parse(root_video).getroot()
    assert doc.tag == 'VideoOptions' and doc.findtext('Version') == '3'
    assert doc.findtext('ScreenResolutionX') == '1920' and doc.findtext('ScreenResolutionY') == '540'
    assert doc.findtext('Calibrated') == 'True' and doc.findtext('TextureDetail') == '2'
    assert not list((fresh / 'drive_c/users/Public').iterdir())
    assert doc.findtext('VSync') == 'False'
    assert fable3.apply_video_resolution(fresh, base / 'j1', 1920, 540, vsync=True) == 1
    assert ET.parse(root_video).getroot().findtext('VSync') == 'True'
    first = root_video.read_bytes()
    assert fable3.apply_video_resolution(fresh, base / 'j1', 960, 1080) == 1
    assert root_video.read_bytes() == first.replace(b'1920', b'960').replace(b'540', b'1080').replace(b'>True</VSync>', b'>False</VSync>')

    # Keep the original preference and other menu edits across layout switches.
    for previous in ('True', '0', None):
        contents = first.decode().replace('>True</Fullscreen>', f'>{previous}</Fullscreen>')
        if previous is None:
            contents = contents.replace('<Fullscreen type="bool">None</Fullscreen>', '')
        root_video.write_text(contents, encoding='utf-16')
        with patch.dict(os.environ, {fable3.SPLIT_WINDOW: '1'}):
            for width, height in ((960, 1080), (1920, 540)):
                fable3.apply_video_resolution(fresh, player, width, height)
                doc = ET.parse(root_video).getroot()
                assert doc.findtext('Fullscreen') in ('False', '0')
                assert (doc.findtext('ScreenResolutionX'), doc.findtext('ScreenResolutionY')) == (str(width), str(height))
                changed = root_video.read_text(encoding='utf-16').replace('>2</WaterDetail>', '>1</WaterDetail>')
                root_video.write_text(changed, encoding='utf-16')
        fable3.apply_video_resolution(fresh, player, 1920, 1080)
        doc = ET.parse(root_video).getroot()
        assert doc.findtext('Fullscreen') == previous and doc.findtext('WaterDetail') == '1'
        assert not root_video.with_name('.partydeck-fullscreen').exists()

    # The prefix may link directly to the player's backing store. One bad
    # link (including another player's saves) must not cancel a valid target.
    linked = base / 'linked-prefix/drive_c/users'
    owned = base / 'party-saves/j1/windows'
    foreign = base / 'party-saves/j2/windows'
    for name, dest in (('root', owned), ('other', foreign)):
        dest.mkdir(parents=True)
        appdata = linked / name / 'AppData'
        appdata.mkdir(parents=True)
        (appdata / 'Roaming').symlink_to(dest, target_is_directory=True)
    linked_prefix = linked.parents[1]
    assert fable3.apply_video_resolution(linked_prefix, base / 'j1', 1920, 540, (owned,)) == 1
    assert (owned / 'Lionhead Studios/Fable 3/VideoOptions.xml').is_file()
    assert not list(foreign.iterdir())
    assert fable3.apply_video_resolution(linked_prefix, base / 'j1', 960, 1080) == 0

    for index, profile_id in enumerate(('9000083D5CB15', '900001ADC9AAF'), start=1):
        slot = base / f'j{index}'
        saves = base / 'windows-party/Fable III' / slot.name / 'windows'
        source = saves / 'Fable 3' / profile_id
        source.mkdir(parents=True)
        hero = 'hero1autosave_mainsave.bin'
        (source / hero).write_bytes(b'original hero')
        bottle = base / 'bottles' / slot.name
        active = bottle / 'wine-proton'
        target = active / 'drive_c/users/steamuser/Saved Games/Lionhead Studios/Fable 3' / profile_id
        target.mkdir(parents=True)
        (target / hero).write_bytes(b'new hero')
        cfg = slot / 'xlln-config-1.ini'
        cfg.write_bytes(fable3.config(fable3.NAMES[slot.name]))
        assert b'xlln_debug_log_level = 0x00000000' in cfg.read_bytes()
        with patch.object(fable3.subprocess, 'run') as mount:
            fable3.bind_saved_hero(active, slot, bottle, saves, cfg)
            mount.assert_any_call(['mount', '--bind', str(source), str(target)], check=True)
            assert all(call.args[0][2] == str(source) for call in mount.call_args_list)
        assert (source / hero).read_bytes() == b'original hero'
        assert (target / hero).read_bytes() == b'new hero'

    # Observed in the two XLLN title blobs: only bytes 32..35 in the
    # 112-byte profile are the music slider. Other settings change on exit.
    xlln = base / 'private-xlln'
    prefs = xlln / 'profile/title/4D53090A/PartyDeck J2'
    prefs.mkdir(parents=True)
    cfg = xlln / 'xlln-config-1.ini'
    cfg.write_bytes(fable3.config('PartyDeck J2'))
    settings = prefs / '63E83FFF.dat'
    original = bytes(range(32)) + struct.pack('<f', .975) + bytes(range(76))
    settings.write_bytes(original)
    fable3.configure_guest_music(base / 'j1', xlln, cfg, True)
    assert settings.read_bytes() == original
    for _ in range(2):
        fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
        assert settings.read_bytes() == original[:32] + bytes(4) + original[36:]
    settings.write_bytes(settings.read_bytes()[:-1] + b'x')
    fable3.configure_guest_music(base / 'j2', xlln, cfg, False)
    assert settings.read_bytes() == original[:-1] + b'x'
    assert not (prefs / '.partydeck-music-volume').exists()
    fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
    user_choice = original[:32] + struct.pack('<f', .4) + original[36:]
    settings.write_bytes(user_choice)
    fable3.configure_guest_music(base / 'j2', xlln, cfg, False)
    assert settings.read_bytes() == user_choice
    settings.write_bytes(b'unknown profile')
    fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
    assert settings.read_bytes() == b'unknown profile'
    settings.unlink()
    fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
    assert not settings.exists()
    prefixes = base / 'marker-bottle' / 'prefixes'
    relative = 'Fable III.wsquashfs.wine/drive_c/users/steamuser/AppData/Roaming/Lionhead Studios/Fable 3'
    markers = []
    for runner in ('wine-proton', 'other-runner', 'nonempty', 'linked'):
        marker = prefixes / runner / relative / 'abnormal_shutdown.tmp'
        marker.parent.mkdir(parents=True)
        markers.append(marker)
    markers[0].touch()
    markers[1].touch()
    os.utime(markers[1], (1, 1))
    markers[2].write_bytes(b'other contents')
    markers[3].symlink_to(markers[2])
    fable3.clear_requested_exit_markers(prefixes.parent, player, 2_000_000_000)
    assert not markers[0].exists() and all(p.exists() for p in markers[1:])

    # HK+Start can end the launcher before it reaches its final cleanup.
    # A previous run's empty marker must also be cleared from the mounted view.
    active = base / 'mounted-prefix'
    active.symlink_to(prefix, target_is_directory=True)
    mounted_marker = (active / video).with_name('abnormal_shutdown.tmp')
    mounted_marker.touch()
    os.utime(mounted_marker, (1, 1))
    other_player = base / 'unrelated-player'
    outside = other_player / 'Lionhead Studios/Fable 3/abnormal_shutdown.tmp'
    outside.parent.mkdir(parents=True)
    outside.touch()
    redirect = active / 'drive_c/users/redirect/AppData/Roaming'
    redirect.parent.mkdir(parents=True)
    redirect.symlink_to(other_player, target_is_directory=True)
    for _ in range(2):
        fable3.clear_shutdown_markers(prefixes, player, active_prefix=active)
    assert not markers[1].exists() and not mounted_marker.exists()
    assert markers[2].read_bytes() == b'other contents' and markers[3].is_symlink()
    assert outside.exists()

    assert (game / 'XLIVE.DLL').read_bytes() == b'original'
    assert (game / 'XLiveLessNess' / 'friends.ini').read_bytes() == b'solo friends'
    assert not (game / 'XLiveLessNess' / 'xlln-config-1.ini').exists()

print('Fable III: catalogue, checksums, two private identities and preserved game files.')
