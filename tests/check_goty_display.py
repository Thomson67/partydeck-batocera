"""Small original GFx fixture: keep gameplay elements centered and the HUD unstretched."""
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_goty_hud as hud
from partydeck_bl2_session import PortraitCamera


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
             (70, b'level', 230, 12200), (26, b'reload', 300, 7100)]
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
        x_offset, y_offset = {b'map': (dx, -dy), b'health': (-dx, dy), b'level': (0, dy), b'reload': (0, 0)}[name]
        assert translation(body, kind) == (x + x_offset, y + y_offset)
assert hud.gameplay_package(b'custom HUD', 960, 1080, 125) is None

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
print('GOTY portrait stage, HUD anchors, centered prompts and gameplay camera verified.')
