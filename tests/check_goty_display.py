"""Small original GFx fixture: keep gameplay elements centered and the HUD unstretched."""
import hashlib
import struct
import zlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_goty_hud as hud
from partydeck_bl2_session import PortraitCamera, PortraitViewport, weapon_view_offset


def sprite(name, x, y, code):
    # Identity scale/rotation and a named symbol. PlaceObject3 has a second flags byte.
    flags = b'\x26\x00' if code == 70 else b'\x26'
    return flags + struct.pack('<HH', 1, 21) + hud.pack_bits('00' + hud.signed_fields((x, y))) + name + b'\x00'


def translation(data, code):
    start = 6 if code == 70 else 5
    bits = ''.join(f'{v:08b}' for v in data[start:])
    assert bits[:2] == '00'
    size = int(bits[2:7], 2)
    return tuple(hud.signed(bits[7+i*size:7+(i+1)*size]) for i in range(2))


positions = [(26, b'map', 20, 100), (26, b'health', -60, 12000),
             (70, b'bullets', 800, 11500), (26, b'check1', 816, 300), (70, b'level', 230, 12200), (26, b'reload', 300, 7100)]
end = hud.pack_tag(0, b'', False)
child = struct.pack('<HH', 933, 1)
for code, name, x, y in positions:
    child += hud.pack_tag(code, sprite(name, x, y, code), True)
root = hud.pack_tag(39, child + end, True)
root += hud.pack_tag(26, sprite(b'p1', 400, 600, 26), False) + end
stage = hud.pack_bits(hud.signed_fields((0, hud.STAGE_WIDTH, 0, hud.STAGE_HEIGHT)))
movie = b'GFX\x09' + bytes(4) + stage + struct.pack('<HH', 24 << 8, 1) + root

for w, h, scale in ((960, 1080, 100), (960, 1080, 125), (720, 1280, 150), (1920, 540, 125)):
    data = hud.gameplay_movie(movie, w, h, scale)
    assert struct.unpack_from('<I', data, 4)[0] == len(data)
    stage_width = round(hud.STAGE_WIDTH * 100 / scale)
    base_height = hud.STAGE_WIDTH * h / w if w < h else hud.STAGE_HEIGHT
    stage_height = round(base_height * 100 / scale)
    expected_stage = hud.pack_bits(hud.signed_fields((0, stage_width, 0, stage_height)))
    assert data[8:8+len(expected_stage)] == expected_stage
    tags = list(hud.tags(data[12+len(expected_stage):]))
    dx = (stage_width - hud.STAGE_WIDTH) // 2
    dy = (stage_height - hud.STAGE_HEIGHT) // 2
    assert translation(tags[1][1], 26) == (400 + dx, 600 + dy)
    elements = list(hud.tags(tags[0][1][4:]))
    for (code, name, x, y), (kind, body, long_header) in zip(positions, elements[:-1], strict=True):
        assert kind == code and long_header and body.endswith(name + b'\x00')
        edge = 50 * 20 if w < h else 0
        bar_edge = edge + 16 * 20 if w < h else 0
        x_offset, y_offset = {b'map': (dx+edge, -dy), b'health': (-dx-bar_edge, dy), b'bullets': (dx+bar_edge, dy),
                              b'check1': (dx+edge, -dy), b'level': (0, dy), b'reload': (0, 0)}[name]
        assert translation(body, kind) == (x + x_offset, y + y_offset)
assert hud.gameplay_package(b'custom HUD', 960, 1080, 125) is None

# Construct a cooked package with a second copy of this movie and an unrelated
# chunk. A standard-library test codec keeps this fixture runnable without LZO.
class TestCodec:
    @staticmethod
    def unpack(data):
        return 0, 64, bytearray(zlib.decompress(data))

    @staticmethod
    def pack(tag, block_size, raw):
        return zlib.compress(raw)


label = hud.pack_tag(43, b'HUDFrame'+bytes(1), True)
test_movie = movie[:-len(end)] + label + end
export = bytearray(32)
struct.pack_into('<I', export, 28, len(test_movie))
export.extend(test_movie + b'private references')
header = bytearray(105 + 16 * 3 + 8)
struct.pack_into('<I', header, 101, 3)
table = bytearray(96)
chunks = [table, b'other exports', b'before' + export + b'after']
table_offset = 113
start = table_offset + len(table) + len(chunks[1]) + len(b'before')
struct.pack_into('<II', table, 32, len(export), start)
original = bytearray(header)
offset = table_offset
for i, chunk in enumerate(chunks):
    packed = zlib.compress(chunk)
    struct.pack_into('<4I', original, 105 + 16 * i, offset, len(chunk), len(original), len(packed))
    original.extend(packed)
    offset += len(chunk)
with patch.object(hud, 'CookedLZO', TestCodec), patch.object(hud, 'WILLOW_HUD_ENTRY', table_offset), \
     patch.object(hud, 'WILLOW_SHA256', hashlib.sha256(original).hexdigest()):
    result = hud.embedded_gameplay_package(original, 960, 1080, 125)
    decoded = []
    for i, original_chunk in enumerate(chunks):
        offset, length, pos, packed = struct.unpack_from('<4I', result, 105 + 16 * i)
        assert length == len(original_chunk) and offset == table_offset + sum(map(len, chunks[:i]))
        decoded.append(zlib.decompress(result[pos:pos + packed]))
    new_size, new_start = struct.unpack_from('<II', decoded[0], 32)
    assert new_start == start and new_size <= len(export)
    assert decoded[0][:32] == table[:32] and decoded[0][36:] == table[36:]
    assert decoded[1] == chunks[1] and decoded[2][:6] == b'before'
    assert decoded[2][6:6 + new_size] == hud.resize_export(export, 960, 1080, 125)
    assert decoded[2][6 + new_size:] == chunks[2][6 + new_size:]
assert hud.embedded_gameplay_package(b'custom WillowGame', 960, 1080, 125) is None

camera = SimpleNamespace(bConstrainAspectRatio=True, ConstrainedAspectRatio=16/9)
pc = SimpleNamespace(PlayerCamera=camera, Pawn=object(), bCinematicMode=False)
portrait = PortraitCamera(8/9)
portrait.after_update(camera, pc, pc.Pawn)
assert camera.ConstrainedAspectRatio == 8/9
portrait.before_update(camera)
assert camera.ConstrainedAspectRatio == 16/9
for cinematic, target in ((True, pc.Pawn), (False, object()), (False, None)):
    pc.bCinematicMode = cinematic
    portrait.after_update(camera, pc, target)
    assert camera.ConstrainedAspectRatio == 16/9
# Inspect the engine in the menu even when the guest has not entered a map.
clock = [0]
logs = []
viewport = PortraitViewport((960, 1080), logs.append, now=lambda: clock[0])
vector = object()
read_view = Mock()
player = SimpleNamespace(ViewportClient=SimpleNamespace(GetViewportSize=read_view))
pc = SimpleNamespace(Player=player, WorldInfo=SimpleNamespace(bIsMenuLevel=True), ConsoleCommand=Mock())
with patch.dict(sys.modules, {'unrealsdk': SimpleNamespace(make_struct=lambda name: vector)}):
    for timestamp, width, height in ((0, 0, 0), (1, 0, 0), (2, 774, 688), (3, 960, 1067),
                                     (4, 960, 1080), (6, 320, 200)):
        clock[0] = timestamp
        read_view.return_value = (Ellipsis, SimpleNamespace(X=width, Y=height))
        viewport.tick(pc)
    pc.ConsoleCommand.assert_called_once_with('setres 960x1080', False)
    assert logs[-1] == 'UE3 viewport (menu): 960x1080, target 960x1080.'
    # A character profile restored the previous resolution. A rejection gets one
    # confirmation after two seconds, even if the player later changes video modes.
    pc.WorldInfo.bIsMenuLevel = False
    read_view.return_value = (Ellipsis, SimpleNamespace(X=960, Y=853))
    for clock[0] in (8, 9, 10, 11, 12, 45):
        viewport.tick(pc)
    assert pc.ConsoleCommand.call_count == 2
    assert logs[-1] == 'UE3 viewport (campaign): 960x853, target 960x1080.'
    pc.ConsoleCommand.reset_mock()
    viewport = PortraitViewport((960, 1080), logs.append, now=lambda: clock[0])
    read_view.return_value = (Ellipsis, SimpleNamespace(X=960, Y=1080))
    for clock[0] in (48, 50, 55):
        viewport.tick(pc)
    pc.ConsoleCommand.assert_not_called()
    assert logs[-1] == 'UE3 viewport (campaign): 960x1080, target 960x1080.'
    viewport = PortraitViewport((960, 1080), logs.append, now=lambda: clock[0])
    for clock[0] in (60, 61):
        viewport.tick(pc)
    read_view.return_value = (Ellipsis, SimpleNamespace(X=774, Y=688))
    clock[0] = 63
    viewport.tick(pc)
    pc.ConsoleCommand.assert_called_once_with('setres 960x1080', False)
    read_view.assert_called_with(vector)

pawn = SimpleNamespace(Weapon=object())
pc = SimpleNamespace(Pawn=pawn, IsLocalPlayerController=lambda: True, bCinematicMode=False,
                     bUIPlaneFOV=False, ViewTarget=pawn, IsZoomed=lambda: False)
native_angle = Mock(return_value=75.0)
assert weapon_view_offset(pc, 15, native_angle) == 90.0
pc.IsZoomed = lambda: True
assert weapon_view_offset(pc, 15, native_angle) is None
pc.IsZoomed = lambda: False
pc.bUIPlaneFOV = True
assert weapon_view_offset(pc, 15, native_angle) is None
native_angle.assert_called_once()
print('GOTY portrait stage, HUD anchors, centered prompts and gameplay camera verified.')
