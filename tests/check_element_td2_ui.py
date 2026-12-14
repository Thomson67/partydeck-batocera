"""Build small Unity v22 fixtures. No game files or installed Wine required."""
import math
import os
from pathlib import Path
from struct import pack
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_element_td2_ui as ui
import partydeck_element_td2 as element
import partydeck_umu as umu


def scene():
    # RectTransform hierarchy, using measured panel sizes but made-up IDs.
    nodes = {
        10: ('Canvas', 0, 0, 1),
        11: ('UISettings', 10, 0, 1),
        12: ('Frame', 11, 1400, .8),
        13: ('UIProfile', 10, 0, 1),
        14: ('Frame', 13, 1475, .8),
        15: ('UIMultiplayer', 10, 0, 1),
        16: ('Frame', 15, 1400, .8),
        17: ('UILobby', 10, 0, 1),
        18: ('Frame', 17, 1500, .8),
        19: ('UIPopup_LobbyType', 10, 0, 1),
        20: ('PopupPrompt', 19, 1250, .8),
        21: ('UIMenu', 10, 0, 1),
        22: ('Image_Title', 21, 1964, .3),
        23: ('HUD', 10, 0, 1),
        24: ('Frame', 23, 1400, .8),
        25: ('UITowerTable_MainMenu', 10, 0, 1),
        26: ('Window', 25, 1160, 1),
        27: ('Window', 25, 1192, 1),
        28: ('UISingleplayer', 10, 0, 1),
        29: ('Frame', 28, 1250, .8),
        30: ('UILeaderBoard_NoWave', 10, 0, 1),
        31: ('Frame', 30, 1600, .8),
        32: ('PopupMapSelector', 18, 0, 1),
        33: ('Frame', 32, 960, 1),
        34: ('PopupMapSelector', 10, 0, 1),
        35: ('Frame', 34, 960, 1),
        36: ('UIExtra', 10, 0, 1),
        37: ('Frame', 36, 1475, .8),
        38: ('Frame', 36, 300, .8),
        39: ('Frame', 21, 1400, .8),
    }
    meta = bytearray(b'2021.3.34f1\0') + pack('<iBI', 19, 0, 3)
    for cls in (224, 114, 1):
        meta += pack('<iBh', cls, 0, -1) + bytes(32 if cls == 114 else 16)
    meta += pack('<I', len(nodes)*2)
    meta += bytes(-len(meta) % 4)
    body = bytearray()
    for ident, (name, parent, width, scale) in reversed(nodes.items()):
        owner = ident + 50000
        go = pack('<IiqII', 1, 0, ident, 5, len(name)) + name.encode()
        go += bytes(-len(go) % 4 + 4)
        offsets = 140. if ident in (26, 27) else 0.
        children = [k for k, v in nodes.items() if v[1] == ident]
        rect = pack('<iq4f3f3fI', 0, owner, 0, 0, 0, 1, 0, 0, 0, scale, scale, 1, len(children))
        rect += b''.join(pack('<iq', 0, c) for c in children)
        rect += pack('<iq10f', 0, parent, .5, .5, .5, .5, offsets, 20, width, 750, .5, .5)
        for key, obj, kind in ((ident, rect, 0), (owner, go, 2)):
            meta += pack('<qqIi', key, len(body), len(obj), kind)
            body += obj
            body += bytes(-len(body) % 8)
    base = len(meta) + 48
    return pack('>5IIQQQ', 0, 0, 22, 0, 0, len(meta), base + len(body), base, 0) + meta + body


baseline = scene()
before = ui.scene_rects(baseline)
for width, height in ((960, 1080), (640, 720), (1920, 2160)):
    data = bytearray(baseline)
    result = ui.menu_scale(data, width, height)
    assert result['UISettings'] == result['UIMultiplayer'] == 77
    assert result['UILobby'] == 72 and result['UILeaderBoard_NoWave'] == 67
    assert result['UIPopup_LobbyType'] == result['UISingleplayer'] == 86
    assert result['UIProfile'] == result['UIExtra'] == 73
    after = ui.scene_rects(data)
    edited = (12, 14, 16, 18, 20, 25, 29, 31, 35, 37)
    for i in edited:
        node = after[i]
        assert node.sx == node.sy < before[i].sx
        span = 1472 if i == 25 else node.width
        assert math.isclose(node.sx * span * math.sqrt(width * height / (1280 * 720)),
                            width * .95, rel_tol=1e-6)
        start = node.start + 40
        data[start:start+8] = baseline[start:start+8]
    # No extra reduction for the map picker inside the already fitted lobby.
    assert data == baseline and before[33] == after[33]

for dims in ((1920, 1080), (1920, 540), (0, 0)):
    data = bytearray(baseline)
    assert ui.menu_scale(data, *dims) == {} and data == baseline
for off, value in ((8, 23), (16, 1), (31, 0), (48, 0)):
    data = bytearray(baseline)
    data[off] = value
    expected = data[:]
    try:
        ui.menu_scale(data, 960, 1080)
    except ValueError:
        pass
    else:
        raise AssertionError('unsupported file accepted')
    assert data == expected

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    player, game = root/'j1', root/'drive_c'/'game'
    player.mkdir()
    original = game/'Element TD 2_Data'/'level1'
    original.parent.mkdir(parents=True)
    (game/'Element TD 2.exe').touch()
    original.write_bytes(baseline)
    original.chmod(0o444)
    def mount(cmd, check):
        assert check and cmd[:2] == ['mount', '--bind'] and cmd[-1] == str(original)
        assert Path(cmd[2]).parent == player
        assert ui.scene_rects(Path(cmd[2]).read_bytes())[18].sx < before[18].sx
    with patch.object(umu, 'GAME_MOUNTS', root/'mounts'), \
         patch('partydeck_storage.mounted_paths', side_effect=[set(), {original}]), \
         patch.dict(os.environ, {'PARTYDECK_PRIVATE_PLAYER': str(player), 'PARTYDECK_SESSION_SPLIT': 'vertical',
                                 'PARTYDECK_SCREEN_PLAYERS': '2', 'PARTYDECK_PLAYER_WIDTH': '960',
                                 'PARTYDECK_PLAYER_HEIGHT': '1080'}, clear=True), \
         patch.object(ui.subprocess, 'run', side_effect=mount) as run:
        element.prepare(player, game, root, '')
        run.assert_called_once()
        assert 'Element TD 2_Data/level1' in umu.GAME_MOUNTS.read_text()
    assert original.read_bytes() == baseline and not list(player.iterdir())

print('Element TD 2: private scene, proportional submenus, HUD and main menu OK')
