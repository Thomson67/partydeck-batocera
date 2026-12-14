"""Build small Unity v22 fixtures. No game files or installed Wine required."""
import math
import os
from pathlib import Path
from struct import pack, pack_into, unpack_from
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_element_td2_ui as ui
import partydeck_element_td2_icons as icons
import partydeck_element_td2 as element
import partydeck_umu as umu


# RectTransform measurements from the 1.9.5 in-game asset, with unrelated IDs.
# Keep the actual float32 scales. Both wave buttons are slightly above 1.
# Each tuple contains name, parent, scale, top anchor X, position, size, pivot.
HUD = {
    51: ('UIHUD', 0, 1, 0, 0, 0, 0, 0, .5, .5),
    52: ('UIScoreBoard', 0, 1, 0, 0, 0, 0, 0, .5, .5),
    53: ('UIDamageTracker', 0, 1, 0, 0, 0, 0, 0, .5, .5),
    54: ('Window', 52, .7, 0, -2, 2, 955, 435, 0, 1),
    55: ('BaseInfo', 51, .7, 1, 0, 0, 475, 165, 1, 1),
    56: ('WaveInfo', 51, .8, .5, 20, -10, 300, 60, .5, 1),
    57: ('ButtonMenu', 51, .7999999523162842, 1, -370, -30, 50, 50, .5, .5),
    58: ('Panel', 53, 1, 1, 0, -165, 330, 200, 1, 1),
    59: ('ButtonOpen', 53, 1, 1, 0, -165, 225, 55, 1, 1),
    60: ('ButtonReady_WaveBreak', 51, 1.000349998474121, .5, 20, -120, 210, 60, .5, 1),
    61: ('ButtonStart', 51, 1.000349998474121, .5, 20, -120, 210, 60, .5, 1),
    62: ('NextWaveTimer', 51, .9997984766960144, .5, 20, -185, 275, 45, .5, 1),
    63: ('CampaignWaveInfo', 51, .7000875473022461, .5, 20, 5, 225, 60, .5, 1),
    64: ('CampaignScore', 51, .7000875473022461, .5, 20, -40, 225, 50, .5, 1),
    65: ('ChangePlayerLabel', 51, .5, .5, 20, -115, 400, 30, .5, 1),
    66: ('ButtonClose', 58, 1, 0, -5, 0, 40, 40, 1, 1),
    67: ('ItemList', 54, 1, 0, 10, -45, -20, 50, 0, 1),
    68: ('Window', 51, .7, 0, -2, 2, 955, 435, 0, 1),
    69: ('TextGameTime', 51, 1, 1, -15, 200, 0, 0, 1, 0),
    70: ('TextKillCount', 51, .7996500134468079, 0, 10, -200, 0, 0, 0, 1),
}

# Full anchor, position, size and pivot for the bottom bars and map in 1.9.5.
FILL = (0, 0, 1, 1, 0, 0, 0, 0, .5, .5)
LOWER = {
    81: ('UIMinimap', 0, .9, (1, 0, 1, 0, -2, 2, 300, 150, 1, 0)),
    82: ('BG', 81, 1.0001, (0, 0, 1, 1, 0, 8, 16, 16, .5, 1)),
    83: ('UIBuildButton', 0, 1, FILL),
    84: ('BG', 83, .6, (.5, 0, .5, 0, 0, -5, 1230, 120, .5, 0)),
    85: ('BuildButtonList', 84, 1, (0, 0, 1, 0, -315.080078, 15.00151, 630.000122, 0, 0, .5)),
    86: ('UITowerSelect', 51, 1, FILL),
    87: ('BG', 86, .6, (.5, 0, .5, 0, 0, -2, 1130, 210, .5, 0)),
    88: ('UpgradeButtonList', 87, 1, (0, 0, 0, 0, 234, 15.001728, 1075, 0, 0, .5)),
    89: ('UICreepSelect', 51, 1, FILL),
    90: ('BG', 89, .6, (.5, 0, .5, 0, 0, -2, 950, 170, .5, 0)),
    91: ('UIAbilityButton', 0, 1, FILL),
    92: ('BG', 91, .6, (.5, 0, .5, 0, -18, -8, 830, 245, .5, 0)),
    93: ('SummonPopup', 51, 1, FILL),
    94: ('BG', 93, .6, (.5, 0, .5, 0, 0, 240, 770, 125, .5, .5)),
}


def scene(hud=False, pause=False, lower=None, graphics=False):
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
    if hud:
        nodes = {i: (row[0], row[1], row[6], row[2]) for i, row in HUD.items()}
    if lower:
        nodes.update({i: (name, parent, box[6], scale)
                      for i, (name, parent, scale, box) in lower.items()})
    if pause:
        nodes.update({
            71: ('UIPauseScreen_Settings', 0, 0, 1),
            72: ('Frame', 71, 1300, .8),
            73: ('UIGameOverLeaderBoard', 0, 0, 1),
            74: ('Frame', 73, 1200, .8),
            75: ('ButtonList', 72, 300, 1),
        })
    types = (224, 114, 1, 28, 222, 213) if graphics else (224, 114, 1)
    meta = bytearray(b'2021.3.34f1\0') + pack('<iBI', 19, 0, len(types))
    for cls in types:
        meta += pack('<iBh', cls, 0, -1) + bytes(32 if cls == 114 else 16)
    meta += pack('<I', len(nodes)*2 + 2 * bool(graphics) + (graphics == 'sprite'))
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
        if lower and ident in lower:
            rect += pack('<iq10f', 0, parent, *lower[ident][3])
        elif ident == 71:
            rect += pack('<iq10f', 0, parent, 0, 0, 1, 1, 2156, 1078, 0, 0, 0, 1)
        elif ident in (72, 74):
            rect += pack('<iq10f', 0, parent, .5, .5, .5, .5, 0, 0 if ident == 72 else 20, width, 900, .5, .5)
        elif ident in HUD:
            anchor, *box = HUD[ident][3:]
            rect += pack('<iq10f', 0, parent, anchor, 1, anchor, 1, *box)
        else:
            rect += pack('<iq10f', 0, parent, .5, .5, .5, .5, offsets, 20, width, 750, .5, .5)
        for key, obj, kind in ((ident, rect, 0), (owner, go, 2)):
            meta += pack('<qqIi', key, len(body), len(obj), kind)
            body += obj
            body += bytes(-len(body) % 8)
    if graphics:
        image = bytearray(132 if graphics == 'sprite' else 116)
        pack_into('<iq', image, 16, 2, 450)
        if graphics == 'sprite':
            meta += pack('<qqIi', 70030, len(body), 16, 5)
            body += bytes(16)
            pack_into('<iq', image, 88, 0, 70030)
            pack_into('<If', image, 108, 4, 1.)
        else:
            pack_into('<4f', image, 100, 0, 0, 1, 1)
        meta += pack('<qqIi', 70031, len(body), len(image), 1)
        body += image
        body += bytes(-len(body) % 8)
        meta += pack('<qqIi', 70032, len(body), 13, 4)
        body += pack('<iqB', 0, 50299, 1)
        meta += bytes(13)  # script references, externals, reference types and user info
    base = len(meta) + 48
    if graphics:
        base += -base % 16
        meta += bytes(base - len(meta) - 48)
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

hud = scene(hud=True)
original_hud = ui.scene_rects(hud)
for width, height, players in ((960, 1080, 2), (640, 720, 2), (1920, 2160, 2), (800, 1000, 2),
                               (1080, 1080, 2), (960, 1080, 3), (960, 1080, 4)):
    data = bytearray(hud)
    result = ui.hud_layout(data, width, height, players=players)
    if width * 9 == height * 8:
        assert result == {'HUD': 80}
    after = ui.scene_rects(data)
    canvas = math.sqrt(1280 * 720 * width / height)

    def bounds(index, overhang=0):
        node = after[index]
        ax, _, _, _, x, y, w, h, px, py = unpack_from('<10f', data, node.box_start)
        left = canvas * ax + x - w * px * node.sx
        top = -y - h * (1 - py) * node.sy
        return left - overhang * node.sx, top, left + (w + overhang) * node.sx, top + h * node.sy

    board, resources, waves = bounds(54, 10), bounds(55, 10), bounds(56, 65)
    menu, damage, start, timer = bounds(57), bounds(58, 45), bounds(61, 12), bounds(62, 90)
    # Unity fits the player list to its header and live rows. Include the
    # header margins, wave background, start button glow and French countdown.
    bottom = board[1] + (60 + players * 50) * after[54].sy
    assert 0 <= board[1] < 10 and .05 * canvas < board[0] < board[2] < resources[0]
    assert bottom < min(menu[1], waves[1] - 20 * after[56].sy, start[1] - 12 * after[61].sy)
    assert 0 < menu[0] < menu[2] < waves[0] < waves[2] < start[0] < start[2] < damage[0]
    assert max(menu[1], waves[1], start[1]) < min(menu[3], waves[3], start[3])
    assert 0 < timer[0] < timer[2] < bounds(70)[0]
    assert bottom < bounds(63)[1] < bounds(63)[3] < bounds(64)[1] < bounds(64)[3] < timer[1]
    assert waves[3] < timer[1] and start[3] < bounds(65)[1]
    if players == 2:
        assert max(waves[3], start[3]) < damage[1]
    assert resources[3] < damage[1] and bounds(59)[1] == damage[1]
    assert bounds(60, 12) == start
    for i in (*range(54, 66), 70):
        node = after[i]
        assert 0 < node.sx == node.sy < original_hud[i].sx
        for offset, length in ((node.start + 40, 8), (node.box_start, 24)):
            data[offset:offset+length] = hud[offset:offset+length]
    assert data == hud  # children, other windows, game clock and metadata unchanged

for original_data, dims in ((baseline, (960, 1080)), (hud, (1920, 540)), (hud, (1280, 960))):
    data = bytearray(original_data)
    assert ui.hud_layout(data, *dims) == {} and data == original_data
for offset in (original_hud[54].box_start + 24, original_hud[56].box_start, original_hud[58].start + 40):
    data = bytearray(hud)
    pack_into('<f', data, offset, 99.)
    expected = data[:]
    assert ui.hud_layout(data, 960, 1080) == {} and data == expected

# An unfamiliar optional control must be left intact. Its scale must not
# prevent the scoreboard and other panels from being moved.
data = bytearray(hud)
button = original_hud[60]
pack_into('<ff', data, button.start + 40, 1.5, 1.5)
end = button.box_start + 40
unchanged = data[button.start:end]
assert ui.hud_layout(data, 960, 1080) == {'HUD': 80}
assert data[button.start:end] == unchanged
assert -10 < unpack_from('<f', data, original_hud[54].box_start + 20)[0] < 0
assert ui.scene_rects(data)[61].sx < 1

# Settings use a different Frame in the game and in the main menu. Compare
# the whole file to a HUD-only run to catch any extra edits to the backdrop,
# controls, or the similar frame in the endgame leaderboard.
in_game = scene(hud=True, pause=True)
settings = ui.scene_rects(in_game)[72]
for width, height in ((960, 1080), (640, 720), (1920, 2160), (800, 1000), (1080, 1080)):
    data = bytearray(in_game)
    result = ui.hud_layout(data, width, height)
    if width * 9 == height * 8:
        assert result == {'HUD': 80, 'UIPauseScreen_Settings': 83}
    fitted = ui.scene_rects(data)[72]
    assert fitted.centered and fitted.x == 0 and 0 < fitted.sx == fitted.sy < settings.sx
    pixels = math.sqrt(width * height / (1280 * 720))
    assert math.isclose(fitted.sx * fitted.width * pixels, .95 * width, rel_tol=1e-6)
    assert fitted.sy * 900 * pixels < height
    with patch.object(ui, '_fit_menus', return_value={}):
        expected = bytearray(in_game)
        ui.hud_layout(expected, width, height)
    scale = settings.start + 40
    data[scale:scale+8] = in_game[scale:scale+8]
    assert data == expected

for dims in ((1920, 540), (1920, 1080), (0, 0)):
    data = bytearray(in_game)
    assert ui.hud_layout(data, *dims) == {} and data == in_game
data = bytearray(in_game)
pack_into('<f', data, ui.scene_rects(data)[54].box_start + 24, 99.)
assert ui.hud_layout(data, 960, 1080) == {'UIPauseScreen_Settings': 83}

complete = scene(hud=True, pause=True, lower=LOWER)
bottom = ui.scene_rects(complete)
for width, height in ((960, 1080), (640, 720), (1920, 2160), (800, 1000), (1080, 1080), (720, 1280)):
    data = bytearray(complete)
    result = ui.hud_layout(data, width, height)
    after = ui.scene_rects(data)
    canvas = math.sqrt(1280 * 720 * width / height)
    # Check both the nominal canvas and the slightly larger UI scale observed
    # in the 960x1080 capture (the map starts at pixel 655).
    for pixels in (width / canvas, 1.09 * width / 960 * math.sqrt((8 / 9) * height / width)):
        minimap = after[81]
        map_left = width + (minimap.x - (minimap.width + 8) * minimap.sx) * pixels
        for i in (84, 87, 90, 92):
            node = after[i]
            assert 0 < node.sx == node.sy <= bottom[i].sx
            center = width / 2 + node.x * pixels
            half_span = (node.width + 32) * node.sx * pixels / 2
            assert 0 < center - half_span < center + half_span < map_left
            assert math.isclose(center, map_left / 2, abs_tol=.001)
    if (width, height) == (960, 1080):
        assert result['HUD'] == 80 and result['UIPauseScreen_Settings'] == 83
        # Visible widths of the two states in the original screenshot.
        for i, span in ((84, 726), (87, 760)):
            half_span = span * after[i].sx / bottom[i].sx / 2
            center = 480 + after[i].x * 1.09
            assert 10 < center - half_span and center + half_span < 655 - 10
    # Only each panel's scale and position may change. Leave map, clock,
    # buttons, element picker, upper HUD and settings identical to before.
    for i in (84, 87, 90, 92):
        for offset in (bottom[i].start + 40, bottom[i].box_start + 16):
            data[offset:offset+8] = complete[offset:offset+8]
    with patch.object(ui, '_fit_bottom_bars', return_value={}):
        expected = bytearray(complete)
        ui.hud_layout(expected, width, height)
    assert data == expected

for dims in ((1920, 540), (1920, 1080), (1280, 960)):
    data = bytearray(complete)
    assert ui.hud_layout(data, *dims) == {} and data == complete
data = bytearray(complete)
pack_into('<f', data, bottom[81].box_start, .5)
assert ui.hud_layout(data, 960, 1080) == {'HUD': 80, 'UIPauseScreen_Settings': 83}
assert ui.scene_rects(data)[87] == bottom[87]

# Measured 1.9.5 hierarchy. UIOverlayBuild contains small progress items,
# not the tower card. Both trees have an identically named zero-size anchor.
overlays = {
    101: ('UIOverlayBuild', 0, .9998, (0, 0, 1, 1, 0, .0002, 0, 0, .5, .5)),
    102: ('Anchor', 101, 1, (0,) * 10),
    103: ('AnchorAB', 101, 1, (0,) * 10),
    104: ('UITooltip', 0, 1, (0, 0, 1, 1, 0, 1064, 0, 0, .5, .5)),
    105: ('Anchor', 104, 1, (0,) * 10),
    106: ('Item', 102, 1, (.5, .5, .5, .5, 379, 95, 60, 7, .5, .5)),
    107: ('Item', 103, 1, (.5, .5, .5, .5, 379, 95, 60, 7, .5, .5)),
    108: ('TowerTableTooltipPos', 104, 1, (.5, .5, .5, .5, 410, 260, 0, 0, .5, .5)),
    109: ('Popup', 105, .7002, (.5, 0, .5, 0, 1168, 356.9999, 420, 185, .5, 0)),
    110: ('PopupTitled', 105, .7002, (.5, 0, .5, 0, 436, 356.9999, 550, 185, .5, 0)),
    111: ('PopupUpgradeTower', 105, .7, (.5, 0, .5, 0, 800.0001, 357, 330, 450, .5, 0)),
    # All eight direct children in the 1.9.5 tower popup. The stat
    # columns and special panel have their own children, which move once.
    112: ('ImageEleList', 111, 1.0003, (1, 1, 1, 1, -15, -15, 300, 80, 1, 1)),
    113: ('PopupSpecial', 111, 1, (0, 0, 1, 0, 0, -30, 0, 185, 0, 1)),
    114: ('TextName', 111, 1.0003, (0, 1, 0, 1, 20, -18, 0, 0, .5, .5)),
    115: ('TextStatsLabel', 111, 1.0003, (0, 1, 0, 1, 20, -65, 0, 0, .5, .5)),
    116: ('TextStatsValue', 111, 1.0003, (0, 1, 0, 1, 180, -65, 0, 0, .5, .5)),
    117: ('TextCostEssence', 111, 1.0003, (1, 1, 1, 1, -55, -64.6, 0, 0, .5, .5)),
    118: ('TextDesp', 111, 1.0003, (0, 1, 1, 1, 0, -295, -40, 0, .5, 1)),
    119: ('BG', 111, 1.0003, (0, 0, 1, 1, 0, -5, 10, 10, .5, 0)),
    120: ('StatsLabel_Cost', 115, 1, (0, 0, 0, 0, 0, 0, 0, 25, .5, .5)),
    121: ('TextStatsCost', 116, 1, (0, 0, 0, 0, 0, 0, 0, 25, .5, .5)),
    122: ('BG', 113, 1.0003, (0, 0, 1, 1, 0, -5, 10, 10, .5, 0)),
}
cards = scene(hud=True, lower={**LOWER, **overlays})
native_card = ui.scene_rects(cards)[111]


def tower_span(data, rect, parent_width):
    # Local left and right edges when the game recentres the popup on hover.
    amin, _, amax, _, x, _, delta, _, pivot, _ = unpack_from('<10f', data, rect.box_start)
    size = (amax - amin) * parent_width + delta
    left = (amin - .5) * parent_width + x - delta * pivot
    return left, left + size


for width, height in ((960, 1080), (640, 720), (1920, 2160), (800, 1000), (1080, 1080), (720, 1280)):
    data = bytearray(cards)
    result = ui.hud_layout(data, width, height)
    nodes = ui.scene_rects(data)
    card = nodes[111]
    # The captured Arrow panel ends at x=232 and its values start at x=39.
    # Model both the saved size and a wider panel set at hover time.
    for span in (330, 430, 550):
        left, right = tower_span(data, nodes[119], span)
        assert (left, right) == (-5, span + 5)
        for i in range(112, 120):
            start, end = tower_span(cards, nodes[i], span)
            assert tower_span(data, nodes[i], span) == (start + span / 2, end + span / 2)
        pixels = card.sx * 1.09 * height / 1080
        for x in (10, 65, 114, 198, 505):
            origin = x * width / 960
            assert 0 < origin + left * pixels < origin + right * pixels < width
    assert result['PopupUpgradeTower content'] == round(card.sx / native_card.sx * 100)
    assert 0 < card.sx == card.sy <= native_card.sx
    if width * 9 >= height * 8:
        assert card.sx == native_card.sx
    # No pivot changes, double shifts of nested text or edits to other tips.
    with patch.object(ui, '_fit_tower_tooltip', return_value=None):
        expected = bytearray(cards)
        ui.hud_layout(expected, width, height)
    for i in range(112, 120):
        for offset in (nodes[i].box_start, nodes[i].box_start + 8):
            data[offset:offset+4] = cards[offset:offset+4]
    data[card.start+40:card.start+48] = cards[card.start+40:card.start+48]
    assert data == expected

for extra in ({123: overlays[111]}, {105: ('Anchor', 101, 1, (0,) * 10)},
              {111: ('PopupUpgradeTower', 105, .7, overlays[109][3])}, {84: LOWER[87]},
              {123: overlays[112]}, {119: overlays[114]}, {119: ('BG', 111, 1, (0,) * 10)},
              {114: ('TextName', 113, 1, overlays[114][3])}):
    old = scene(hud=True, lower={**LOWER, **overlays, **extra})
    data = bytearray(old)
    assert 'PopupUpgradeTower content' not in ui.hud_layout(data, 720, 1280)
    with patch.object(ui, '_fit_tower_tooltip', return_value=None):
        expected = bytearray(old)
        ui.hud_layout(expected, 720, 1280)
    assert data == expected
data = bytearray(cards)
assert ui.hud_layout(data, 1920, 540) == {} and data == cards
ui.horizontal_hud_layout(data, 1920, 540, scale=150)
for i in overlays:
    node = ui.scene_rects(cards)[i]
    assert data[node.start:node.box_start+40] == cards[node.start:node.box_start+40]

# Horizontal split uses the same top prefabs but has room for a wider HUD.
wide = bytearray(scene(hud=True, pause=True, lower={
    **LOWER,
    69: ('TextGameTime', 51, 1, (1, 0, 1, 0, -15, 200, 0, 0, 1, 0)),
    95: ('UITimeControl', 0, .9, (1, 0, 1, 0, 0, 147, 300, 50, 1, 0)),
    96: ('Popup', 93, .6, (.5, 0, .5, 0, 0, 240, 800, 70, .5, .5)),
    97: ('TextManaPrompt', 51, .5, (.5, 0, .5, 0, 0, 175, 400, 30, .5, 0)),
    98: ('AbilityTooltip', 86, .7002, (.5, 0, .5, 0, 0, 185, 800, 210, .5, 0)),
}))
pack_into('<f', wide, ui.scene_rects(wide)[95].start + 40, .915)
original = ui.scene_rects(wide)
for width, height, scale in ((1920, 540, 100), (1920, 1080, 175), (960, 1080, 150), (1920, 0, 150)):
    data = bytearray(wide)
    assert ui.horizontal_hud_layout(data, width, height, scale=scale) == {} and data == wide
for width, height in ((1920, 540), (1280, 360), (2560, 720), (1920, 720)):
    for scale in element.HORIZONTAL_HUD_SCALES[1:]:
        data = bytearray(wide)
        change = ui.horizontal_hud_layout(data, width, height, scale=scale)
        after = ui.scene_rects(data)
        factor = after[58].sx
        assert change == {'Horizontal HUD': round(factor * 100)}
        if width * 9 == height * 32:
            assert math.isclose(factor, scale / 100, rel_tol=1e-6)
        else:
            assert 1 < factor <= scale / 100 + 1e-6
        canvas = 1080 * width / height
        # Include the longest countdown, the damage close button and gear.
        center = canvas / 2 + after[56].x
        assert 0 < after[54].x < after[54].x + 955 * after[54].sx < center - 220 * factor
        damage_left = canvas + after[58].x - (330 + 45) * factor
        assert center + 220 * factor < damage_left
        assert after[58].x == after[59].x < after[57].x - 25 * after[57].sx
        assert after[57].x + 25 * after[57].sx < -475 * after[55].sx
        map_left = canvas + after[81].x - (300 + 8) * after[81].sx
        assert canvas / 2 + 400 * factor < map_left
        assert unpack_from('<f', data, after[95].box_start + 20)[0] > 150 * after[81].sy
        # The map mask, buttons, shortcut geometry and pause menu are untouched.
        for i in (*range(54, 66), 69, 70, 81, 84, 87, 90, 92, 94, 95, 96, 97, 98):
            node = after[i]
            assert math.isclose(node.sx, original[i].sx * factor, rel_tol=1e-6)
            assert math.isclose(node.sy, original[i].sy * factor, rel_tol=1e-6)
            for offset in (node.start + 40, node.box_start + 16):
                data[offset:offset+8] = wide[offset:offset+8]
        assert data == wide
unknown = wide.replace(b'UIScoreBoard', b'UIScoreOther')
data = bytearray(unknown)
assert ui.horizontal_hud_layout(data, 1920, 540, scale=150) == {} and data == unknown

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    player, game = root/'j1', root/'drive_c'/'game'
    player.mkdir()
    original = game/'Element TD 2_Data'/'level1'
    original.parent.mkdir(parents=True)
    (game/'Element TD 2.exe').touch()
    original.write_bytes(baseline)
    original.chmod(0o444)
    game_hud = original.with_name('sharedassets2.assets')
    game_hud.write_bytes(complete)
    game_hud.chmod(0o444)
    def mount(cmd, check):
        assert check and cmd[:2] == ['mount', '--bind'] and cmd[-1] in (str(original), str(game_hud))
        assert Path(cmd[2]).parent == player
        mounted = Path(cmd[2]).read_bytes()
        rects = ui.scene_rects(mounted)
        if cmd[-1] == str(original):
            assert rects[18].sx < before[18].sx
        else:
            assert math.isclose(rects[54].sx, .56, rel_tol=1e-6)
            assert .66 < rects[72].sx == rects[72].sy < .67
            assert rects[81] == bottom[81] and rects[84].x == rects[87].x < 0
            assert -10 < unpack_from('<f', mounted, rects[54].box_start + 20)[0] < 0
            assert unpack_from('<f', mounted, rects[58].box_start + 20)[0] == -176
    with patch.object(umu, 'GAME_MOUNTS', root/'mounts'), \
         patch('partydeck_storage.mounted_paths', side_effect=[set(), {original, game_hud}]), \
         patch.dict(os.environ, {'PARTYDECK_PRIVATE_PLAYER': str(player), 'PARTYDECK_SESSION_SPLIT': 'vertical',
                                 'PARTYDECK_SCREEN_PLAYERS': '2', 'PARTYDECK_PLAYER_WIDTH': '960',
                                 'PARTYDECK_PLAYER_HEIGHT': '1080'}, clear=True), \
         patch.object(ui.subprocess, 'run', side_effect=mount) as run:
        element.prepare(player, game, root, '')
        assert run.call_count == 2
        assert 'Element TD 2_Data/level1' in umu.GAME_MOUNTS.read_text()
        assert 'Element TD 2_Data/sharedassets2.assets' in umu.GAME_MOUNTS.read_text()
    assert original.read_bytes() == baseline and game_hud.read_bytes() == complete and not list(player.iterdir())

assert icons.bindings() == {'A': ('X',), 'C': ('Y',), 'L': ('RB',), 'D': ('LB', 'A'),
                            'W': ('LB', 'B'), 'F': ('LB', 'X'), 'N': ('LB', 'Y'),
                            'E': ('LB', 'RB'), 'X': ('L3',), 'U': ('R3',),
                            'P': ('LB', 'R3'), 'SPACE': ('SELECT',)}
buttons = {**LOWER, **overlays}
for n in range(9):
    # IDs intentionally unrelated to the visible order.
    buttons[299-n] = (f'Button ({n})' if n else 'Button', 85, 1, (0, 0, 0, 0, 0, 0, 90, 90, .5, .5))
    buttons[300+n] = ('ShortcutKey', 299-n, 1, (1, 1, 1, 1, -20, -20, 20, 20, .5, .5))
    buttons[400+n] = ('Text (1)', 300+n, .5, FILL)
# Guard showed LB+Y (button 5) over Light, RB (button 1) over Water and
# LB+A (button 2) over Fire. Reproduce the mismatch independently of IDs.
for i, (name, parent) in enumerate((('ButtonSell', 88), ('ButtonUpgrade', 88),
                                    ('ButtonSellBG_NoSellMode', 88), ('ButtonSell', 85),
                                    ('Button_TowerTable', 85), ('Button_Block', 85),
                                    *((f'Button ({n})', 88) for n in (5, 6, 1, 2, 3, 4)))):
    buttons[500+i] = (name, parent, 1, buttons[299][3])
    buttons[600+i] = ('ShortcutKey', 500+i, 1, buttons[300][3])
    buttons[700+i] = ('Text (1)', 600+i, .5, FILL)
buttons[604] = ('ShortcutKey', 504, 1, (.5, 1, .5, 1, 0, -17, 70, 20, .5, .5))
bars = scene(hud=True, pause=True, lower=buttons, graphics=True)
original_rects = ui.scene_rects(bars)
expected_shortcuts = {
    300: 'A', 301: 'C', 302: 'L', 303: 'D', 304: 'W', 305: 'F', 306: 'N',
    307: 'E', 308: 'P', 604: 'SPACE', 600: 'X', 601: 'U', 606: 'L', 607: 'D', 608: 'W',
    609: 'F', 610: 'N', 611: 'E',
}
slots = {s.ident: s.letter for s in icons._shortcuts(bars)}
for first in (302, 606):  # build bar, then the selected tower
    assert [icons.bindings()[slots[first+i]] for i in range(6)] == [
        ('RB',), ('LB', 'A'), ('LB', 'B'), ('LB', 'X'), ('LB', 'Y'), ('LB', 'RB')]
assert slots == expected_shortcuts

# If Unity stores actual positions, the leftmost slot can be the last
# sibling. Changing the layout must never change the sell/upgrade prompts.
placed = bytearray(bars)
for n in range(6):
    pack_into('<f', placed, original_rects[506+n].box_start+16, (5-n)*110.)
placed_slots = {s.ident: s.letter for s in icons._shortcuts(placed)}
assert [placed_slots[i] for i in range(611, 605, -1)] == list('LDWFNE')
assert (placed_slots[600], placed_slots[601]) == ('X', 'U')

# Never shift the neighbouring badges to fill a missing label. When the
# button order itself is ambiguous, keep native labels for all six.
damaged = bytearray(bars)
pack_into('<f', damaged, original_rects[606].box_start+16, -99.)
assert {s.ident: s.letter for s in icons._shortcuts(damaged)} == {
    k: v for k, v in expected_shortcuts.items() if k != 606}
pack_into('<f', placed, original_rects[506].box_start+16, 0.)
duplicate = {**buttons, 506: buttons[507]}
missing = {k: v for k, v in buttons.items() if k not in (506, 606, 706)}
for unknown in (placed, scene(hud=True, lower=duplicate), scene(hud=True, lower=missing)):
    assert {s.ident: s.letter for s in icons._shortcuts(unknown)} == {
        k: v for k, v in expected_shortcuts.items() if k < 606}

atlas_keys = [*'ACLDWFNEP', 'SPACE', 'X', 'U']
private, count = icons.controller_hud(bars)
assert count == 18
fitted = ui.scene_rects(private)
assert len(fitted) == len(original_rects) + count
parts = {i: (kind, private[a:a+z]) for i, _, a, z, kind in ui.objects(private)}
texture, = [i for i, (kind, _) in parts.items() if kind == 28]
assert unpack_from('<3I', parts[texture][1], 24) == (288 * len(atlas_keys), 128, 288 * len(atlas_keys) * 128 * 4)
for i, old in original_rects.items():
    if i in expected_shortcuts:
        text, icon = icons._children(private, fitted[i])
        assert text == i+100 and fitted[text].sx == fitted[text].sy == 0
        assert fitted[icon].parent == i and fitted[icon].name == 'PartyDeckPad'
        xy = (0, 17) if i == 604 else (-25, 12 if i >= 600 else 20)
        assert unpack_from('<4f', private, fitted[icon].box_start+16) == (*xy, 90, 38)
        owner, = unpack_from('<q', parts[icon][1], 4)
        go = parts[owner][1]
        assert unpack_from('<q', go, 8)[0] == icon
        renderer, graphic = (unpack_from('<q', go, offset)[0] for offset in (20, 32))
        assert parts[renderer][0] == 222 and parts[graphic][0] == 114
        image = parts[graphic][1]
        assert len(image) == 116 and image[60] == 0
        assert unpack_from('<iq', image, 16) == (2, 450)
        assert unpack_from('<iq', image, 88) == (0, texture)
        x, y, w, h = unpack_from('<4f', image, 100)
        index = atlas_keys.index(expected_shortcuts[i])
        assert math.isclose(x + w/2, (index+.5)/len(atlas_keys), abs_tol=.0001)
        assert 0 < y < y+h < 1 and 0 < x < x+w < 1
    elif i-100 not in expected_shortcuts:
        # All original transforms, including the actual clickable towers,
        # the remaining letters and the minimap, are byte-for-byte unchanged.
        new = fitted[i]
        assert bars[old.start:old.box_start+40] == private[new.start:new.box_start+40]
sprites, count = icons.controller_hud(bytearray(scene(hud=True, lower=buttons, graphics='sprite')))
parts = {i: (kind, sprites[a:a+z]) for i, _, a, z, kind in ui.objects(sprites) if i > 70032}
assert count == 18 and sum(kind == 213 for kind, _ in parts.values()) == len(atlas_keys)
sprite_x = []
for kind, blob in parts.values():
    if kind == 114:
        assert len(blob) == 132 and blob[60] == 0
        sprite, = unpack_from('<q', blob, 92)
        assert parts[sprite][0] == 213
    elif kind == 213:
        assert len(blob) == 428 and unpack_from('<2f', blob, 24) == (270., 114.)
        assert parts[unpack_from('<q', blob, 120)[0]][0] == 28
        sprite_x.append(unpack_from('<f', blob, 16)[0])
# Sprite and RawImage use the same atlas, including R3, Select and L3.
assert sprite_x == [9 + 288 * index for index in range(len(atlas_keys))]
for malformed, expected in ((bars.replace(b'ButtonSell', b'OtherThing'), 17),
                            (bars.replace(b'UpgradeButtonList', b'UpgradeButtonLost'), 10)):
    fallback, count = icons.controller_hud(malformed)
    remaining = ui.scene_rects(fallback)
    assert count == expected and remaining[408].sx == 0 and remaining[700].sx == .5
no_table, count = icons.controller_hud(bars.replace(b'Button_TowerTable', b'Button_OtherTable'))
assert count == 17 and ui.scene_rects(no_table)[704].sx == .5
no_upgrade, count = icons.controller_hud(bars.replace(b'ButtonUpgrade', b'OtherUpgradeX'))
assert count == 17 and ui.scene_rects(no_upgrade)[701].sx == .5
for unsupported in (complete, bars.replace(b'ShortcutKey', b'ShortcutXXX'), private):
    try:
        icons.controller_hud(unsupported)
    except ValueError:
        pass
    else:
        raise AssertionError('unsupported or already patched shortcuts accepted')

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    player, game = root/'j1', root/'game'
    player.mkdir()
    asset = game/'Element TD 2_Data'/'sharedassets2.assets'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(bars)
    asset.chmod(0o444)
    copies = []
    def mount_icons(cmd, check):
        assert cmd[:2] == ['mount', '--bind'] and cmd[-1] == str(asset)
        copies.append(Path(cmd[2]).read_bytes())
    with patch.object(ui.subprocess, 'run', side_effect=mount_icons):
        ui.fit_interface(player, game, 1920, 540, vertical=False, icons=False)
        assert not copies
        ui.fit_interface(player, game, 1920, 540, vertical=False, icons=True)
        assert copies == [private]
        ui.fit_interface(player, game, 960, 1080, vertical=True, icons=True)
        ui.fit_interface(player, game, 960, 1080, vertical=True, icons=False)
        with patch.object(icons, 'controller_hud', side_effect=ValueError('unknown scene')):
            ui.fit_interface(player, game, 960, 1080, vertical=True, icons=True)
    assert len(copies) == 4 and copies[2] == copies[3]
    pad_view, kb_view = map(ui.scene_rects, copies[1:3])
    assert pad_view[84].x == kb_view[84].x < 0
    for data, view in zip(copies[1:3], (pad_view, kb_view)):
        assert unpack_from('<10f', data, view[102].box_start) == (0,) * 10
        assert unpack_from('<2f', data, view[111].box_start + 32) == (.5, 0)
        assert tower_span(data, view[119], 430) == (-5, 435)
        assert tower_span(data, view[116], 430)[0] == 180
    assert pad_view[400].sx == 0 and kb_view[400].sx == .5
    for label in (408, 700, 701, 704, 706, 707, 708, 709, 710, 711):
        assert pad_view[label].sx == 0 and kb_view[label].sx == .5
    with patch.object(ui.subprocess, 'run', side_effect=mount_icons):
        for pad in (True, False):
            ui.fit_interface(player, game, 1920, 540, vertical=False, icons=pad, horizontal_scale=150)
        ui.fit_interface(player, game, 960, 1080, vertical=True, icons=False, horizontal_scale=150)
    assert len(copies) == 7 and copies[6] == copies[2]
    pad_view, kb_view = map(ui.scene_rects, copies[4:6])
    assert pad_view[400].sx == 0 and kb_view[400].sx == .5
    for view in (pad_view, kb_view):
        assert math.isclose(view[84].sx, .9, rel_tol=1e-6) and view[84].x == 0
        assert view[87].sx == view[84].sx and view[72].sx == original_rects[72].sx
    assert asset.read_bytes() == bars and not list(player.iterdir())
print('Element TD 2: private scenes, menus, both split layouts and controller shortcuts OK')
