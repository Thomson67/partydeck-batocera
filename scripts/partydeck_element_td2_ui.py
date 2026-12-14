"""Fit Element TD 2's menus and apply each player's private HUD."""
from dataclasses import dataclass
from functools import partial
import math
import mmap
import os
import struct
import subprocess
import tempfile


# Scene layout from Element TD 2 1.9.5 (Unity 2021.3). Match named pairs,
# never path IDs or byte offsets from a particular installation.
FRAMES = {
    'UISettings', 'UIMultiplayer', 'UILobby', 'UISingleplayer', 'UIExtra',
    'UIProfile', 'UILeaderBoard_NoWave', 'UICampaignUnlockScreen',
    'UICampaignUnlockScreen_Backup', 'PopupMapSelector',
}
TABLES = {'UITowerTable', 'UITowerTable_OldLayer', 'UITowerTable_MainMenu',
          'UITowerTable_MainMenu_Special'}
BAR_SIZES = {'UIBuildButton': (1230, 120), 'UITowerSelect': (1130, 210),
             'UICreepSelect': (950, 170), 'UIAbilityButton': (830, 245)}
ENTRY = struct.Struct('<qqIi')
MAX_SCENE = 96 * 1024 * 1024


@dataclass(frozen=True)
class Rect:
    name: str
    parent: int
    start: int
    sx: float
    sy: float
    centered: bool
    x: float
    width: float
    box_start: int


def object_table(data):
    """Validate a stripped little-endian Unity 2021.3 v22 asset."""
    version = struct.unpack_from('>I', data, 8)[0]
    size, base = struct.unpack_from('>QQ', data, 24)
    if (version != 22 or data[16] or size != len(data) or not 64 < base < size
            or data[48:55] != b'2021.3.'):
        raise ValueError('unsupported Unity scene')
    pos = 49 + data[48:min(base, 96)].index(b'\0')
    platform, tree, count = struct.unpack_from('<iBI', data, pos)
    if tree or platform not in (5, 19) or not 0 < count <= 10000:
        raise ValueError('unexpected Unity type table')
    pos += 9
    types = []
    for _ in range(count):
        kind = struct.unpack_from('<i', data, pos)[0]
        types.append(kind)
        pos += 39 if kind == 114 else 23  # extra script hash for MonoBehaviour
    count_pos = pos
    count = struct.unpack_from('<I', data, pos)[0]
    pos = (pos + 7) & ~3
    if not 0 < count <= 500000 or pos + count * ENTRY.size > base:
        raise ValueError('invalid Unity object table')
    return types, count_pos, count, pos, base


def objects(data):
    types, _, count, pos, base = object_table(data)
    for i in range(count):
        row = pos + i * ENTRY.size
        ident, offset, length, kind = ENTRY.unpack_from(data, row)
        start = base + offset
        end = start + length
        if not 0 <= kind < len(types) or offset < 0 or end > len(data):
            raise ValueError('invalid Unity object bounds')
        yield ident, row, start, length, types[kind]


def scene_rects(data):
    """Read RectTransform links and the names of their GameObjects."""
    names, transforms = {}, {}
    for ident, _, start, length, kind in objects(data):
        end = start + length
        if kind == 1 and length >= 12:  # GameObject
            components = struct.unpack_from('<I', data, start)[0]
            key = start + 8 + 12 * components
            if key + 4 > end:
                raise ValueError('invalid component list')
            n = struct.unpack_from('<I', data, key)[0]
            if key + 4 + n > end:
                raise ValueError('invalid GameObject name')
            if n <= 96:
                names[ident] = data[key+4:key+4+n].decode('utf-8', 'replace')
        elif kind == 224 and length >= 108:  # RectTransform
            children = struct.unpack_from('<I', data, start + 52)[0]
            if length != 108 + 12 * children:
                continue
            file_id, owner = struct.unpack_from('<iq', data, start)
            external, parent = struct.unpack_from('<iq', data, end - 52)
            if not file_id and not external:
                transforms[ident] = owner, parent, start, end

    rects = {}
    for ident, (owner, parent, start, end) in transforms.items():
        sx, sy = struct.unpack_from('<ff', data, start + 40)
        box = struct.unpack_from('<10f', data, end - 40)
        centered = box[:4] == (.5, .5, .5, .5) and box[8:] == (.5, .5)
        rects[ident] = Rect(names.get(owner, ''), parent, start, sx, sy, centered, box[4], box[6], end - 40)
    return rects


def menu_scale(data, width, height):
    """Change local X/Y scale in a private copy. Children retain Unity hit testing."""
    if not 0 < width <= 16384 or not 0 < height <= 16384 or width * 9 >= height * 16:
        return {}
    return _fit_menus(data, scene_rects(data), width, height, pause=False)


def _fit_menus(data, rects, width, height, *, pause):
    # The 1280x720 canvas matches width and height equally (geometric mean).
    # At 960x1080 this leaves ~905 canvas units. Leave 2.5% clear per side.
    available = .95 * math.sqrt(1280 * 720 * width / height)
    groups = {}
    for ident, rect in rects.items():
        parent = rects.get(rect.parent)
        if not parent or not rect.centered or not 0 < rect.width <= 4096:
            continue
        table = parent.name in TABLES and rect.name == 'Window'
        if pause:
            # The in-game settings panel is a separate prefab. Leave the
            # pause backdrop, HUD, tower table and endgame windows alone.
            if (parent.name, rect.name) != ('UIPauseScreen_Settings', 'Frame'):
                continue
        elif not (table or (parent.name in FRAMES and rect.name == 'Frame')
                  or (parent.name == 'UICampaignUnlockScreen_Backup' and rect.name == 'Window')
                  or (parent.name.startswith('UIPopup_') and rect.name == 'PopupPrompt')):
            continue
        # The tower table has a left navigation bar and several offset pages.
        # Scale the group once so the bar and all pages stay aligned.
        target = rect.parent if table else ident
        if not table and abs(rect.x) > .01:
            continue
        extent = 2 * abs(rect.x) + rect.width * rect.sx
        if not 0 < extent < 8192:
            continue
        groups[target] = max(groups.get(target, 0), extent)

    # Fit outer panels first. A nested popup inherits any reduction already made.
    paths = {}
    for target in groups:
        chain = []
        cursor = rects[target].parent
        while cursor in rects and rects[cursor].name != 'Canvas':
            if cursor in chain or len(chain) >= 64:
                raise ValueError('invalid panel hierarchy')
            chain.append(cursor)
            cursor = rects[cursor].parent
        paths[target] = chain

    applied = {}
    changes = {}
    for ident in sorted(groups, key=lambda key: len(paths[key])):
        rect = rects[ident]
        if not 0 < rect.sx <= 2 or not math.isclose(rect.sx, rect.sy, rel_tol=1e-4):
            continue
        inherited = math.prod(rects[k].sx * applied.get(k, 1.) for k in paths[ident])
        extent = groups[ident] * inherited
        if rect.name in TABLES:
            extent *= rect.sx
        if not available < extent < 8192:
            continue
        factor = available / extent
        applied[ident] = factor
        struct.pack_into('<ff', data, rect.start + 40, rect.sx * factor, rect.sy * factor)
        name = rect.name if rect.name in TABLES else rects[rect.parent].name
        changes[name] = round(factor * 100)
    return changes


def _fit_tower_tooltip(data, rects, width, height):
    """Move the tower card's visible contents independently of its hover position."""
    cards = []
    for ident, rect in rects.items():
        if rect.name != 'PopupUpgradeTower':
            continue
        anchor = rects.get(rect.parent)
        root = anchor and rects.get(anchor.parent)
        if root and not root.parent and (root.name, anchor.name) == ('UITooltip', 'Anchor'):
            cards.append((ident, rect))
    if len(cards) != 1:
        return
    card_id, card = cards[0]
    box = struct.unpack_from('<10f', data, card.box_start)
    if (box[:4] != (.5, 0., .5, 0.) or box[6:] != (330., 450., .5, 0.)
            or not all(math.isclose(s, .7, abs_tol=.001) for s in (card.sx, card.sy))):
        return

    # Changing the popup pivot alone has no effect in 1.9.5. Validate the
    # complete set before moving any text, icons or the background.
    anchors = {
        'TextName': (0, 0), 'TextStatsLabel': (0, 0), 'TextStatsValue': (0, 0),
        'TextCostEssence': (1, 1), 'ImageEleList': (1, 1),
        'BG': (0, 1), 'TextDesp': (0, 1), 'PopupSpecial': (0, 1),
    }
    parts = [r for r in rects.values() if r.parent == card_id]
    if len(parts) != len(anchors) or {r.name for r in parts} != anchors.keys():
        return
    for part in parts:
        if struct.unpack_from('<f4xf', data, part.box_start) != anchors[part.name]:
            return

    # Start at the centre of the game's popup. Adding half a parent width
    # to both X anchors preserves stretches and follows runtime resizes.
    # Stat rows and the extra panel's contents inherit the move once.
    for part in parts:
        left, right = anchors[part.name]
        struct.pack_into('<f', data, part.box_start, left + .5)
        struct.pack_into('<f', data, part.box_start + 8, right + .5)
    # At 960x1080 the last tower has room for the full frame. In narrower
    # views limit its width in proportion to the space per unit of height.
    factor = min(1., (width * 9) / (height * 8))
    if factor < 1:
        struct.pack_into('<ff', data, card.start + 40, card.sx * factor, card.sy * factor)
    return round(factor * 100)


def _fit_bottom_bars(data, rects, width, height):
    """Keep the live map and its pointer coordinates intact. Fit the bars to its left."""
    maps = [r for r in rects.values() if not r.parent and r.name == 'UIMinimap']
    if len(maps) != 1:
        return {}
    minimap = maps[0]
    box = struct.unpack_from('<10f', data, minimap.box_start)
    if (box[:4] != (1., 0., 1., 0.) or box[6:] != (300., 150., 1., 0.)
            or not -10 <= minimap.x <= 0 or not .5 <= minimap.sx <= 1.1):
        return {}

    # The map frame extends 8 units past the left edge of the map. Moving
    # a bottom-centred bar by half the occupied width centres it in the gap.
    reserved = (minimap.width + 8) * minimap.sx - minimap.x
    canvas = math.sqrt(1280 * 720 * width / height)
    available = .94 * canvas - reserved
    if available <= 0:
        return {}
    changes = {}
    for rect in rects.values():
        if rect.name != 'BG':
            continue
        parent = rects.get(rect.parent)
        if not parent or parent.name not in BAR_SIZES:
            continue
        box = struct.unpack_from('<10f', data, rect.box_start)
        if (box[:4] != (.5, 0., .5, 0.) or box[6:8] != BAR_SIZES[parent.name] or box[8:] != (.5, 0.)
                or not math.isclose(rect.sx, rect.sy, rel_tol=1e-4) or not 0 < rect.sx <= 1):
            continue
        # Account for the borders and icons that extend beyond the BG rect.
        # Move and scale the group once so its buttons keep their hit areas.
        factor = min(1., available / (rect.width * rect.sx + 32))
        struct.pack_into('<ff', data, rect.start + 40, rect.sx * factor, rect.sy * factor)
        struct.pack_into('<ff', data, rect.box_start + 16, -reserved / 2, box[5] * factor)
        changes[parent.name] = round(factor * 100)
    if 'UIBuildButton' in changes:
        scale = _fit_tower_tooltip(data, rects, width, height)
        if scale is not None:
            changes['PopupUpgradeTower content'] = scale
    return changes


def hud_layout(data, width, height, *, players=2):
    """Fit the pause settings and HUD in the same private game asset."""
    if not 0 < width <= 16384 or not 0 < height <= 16384 or width * 3 >= height * 4:
        return {}
    rects = scene_rects(data)
    changes = _fit_menus(data, rects, width, height, pause=True)
    changes.update(_fit_bottom_bars(data, rects, width, height))
    # At 960x1080 use 80% of each panel's own scale. Narrower views have
    # less logical canvas width. Keep the two columns clear of each other.
    factor = min(.90, .80 * math.sqrt((width / height) / (8 / 9)))
    targets, layout = _top_panels(data, rects, players)
    if not targets:
        return changes
    for key, rect in targets.items():
        _, _, anchor, x, y = layout[key]
        struct.pack_into('<ff', data, rect.start + 40, rect.sx * factor, rect.sy * factor)
        struct.pack_into('<6f', data, rect.box_start, anchor, 1., anchor, 1., x * factor, y * factor)
    return {**changes, 'HUD': round(factor * 100)}


def _top_panels(data, rects, players):
    """Validate the common HUD prefabs and return their side-by-side placement."""
    # The scoreboard's 435-unit template shrinks to the active player rows
    # at runtime. Reserve the header and two rows, plus 40 units per extra
    # player when this screen is one half of a multi-monitor session.
    row = 176 + 40 * (min(4, max(2, players)) - 2)
    # Original anchor/pivot X, new anchor X, then scaled offsets from the top.
    # Leave room for the FPS counter before the board. The gear, wave arrows
    # (65 units beyond each edge) and start button share the row below it.
    layout = {
        ('UIScoreBoard', 'Window'):       (0., 0., 0., 72, -8),
        ('UIHUD', 'ButtonMenu'):          (1., .5, 0., 32, -row),
        ('UIHUD', 'WaveInfo'):            (.5, .5, 0., 248, 24 - row),
        ('UIHUD', 'ButtonReady_WaveBreak'): (.5, .5, 0., 564, 30 - row),
        ('UIHUD', 'ButtonStart'):         (.5, .5, 0., 564, 30 - row),
        ('UIHUD', 'NextWaveTimer'):       (.5, .5, 0., 248, -row - 72),
        ('UIHUD', 'ChangePlayerLabel'):   (.5, .5, 0., 564, -row - 48),
        ('UIHUD', 'CampaignWaveInfo'):    (.5, .5, 0., 248, 40 - row),
        ('UIHUD', 'CampaignScore'):       (.5, .5, 0., 248, -row - 6),
        ('UIHUD', 'TextKillCount'):       (0., 0., 0., 496, -row - 72),
        ('UIHUD', 'BaseInfo'):            (1., 1., 1., 0, 0),
        ('UIDamageTracker', 'Panel'):     (1., 1., 1., -6, -220),
        ('UIDamageTracker', 'ButtonOpen'): (1., 1., 1., -6, -220),
    }
    targets = {}
    skipped = set()
    for rect in rects.values():
        parent = rects.get(rect.parent)
        if not parent:
            continue
        key = parent.name, rect.name
        if key not in layout or key in skipped:
            continue
        anchor, pivot, *_ = layout[key]
        box = struct.unpack_from('<10f', data, rect.box_start)
        pivot_y = .5 if rect.name == 'ButtonMenu' else 1.
        # Both wave buttons in 1.9.5 have a scale of 1.00035. Keep the
        # original proportions and allow 0.1% above unit scale on either axis.
        if (key in targets or box[:4] != (anchor, 1., anchor, 1.) or box[8:] != (pivot, pivot_y)
                or not math.isclose(rect.sx, rect.sy, rel_tol=1e-4)
                or not 0 < rect.sx <= 1.001 or not 0 < rect.sy <= 1.001):
            # Ignore an ambiguous or unfamiliar accessory without losing the
            # whole layout. All four main panels must still pass below.
            skipped.add(key)
            targets.pop(key, None)
            continue
        targets[key] = rect

    # Only touch the known in-game prefab set. Menu and endgame leaderboards
    # have similar children but different parents and sizes.
    required = {('UIScoreBoard', 'Window'): 955, ('UIHUD', 'BaseInfo'): 475,
                ('UIHUD', 'WaveInfo'): 300, ('UIDamageTracker', 'Panel'): 330}
    for key, size in required.items():
        if key not in targets or not math.isclose(targets[key].width, size, abs_tol=.01):
            print(f'PartyDeck Element TD 2: unsupported HUD panel {"/".join(key)}', flush=True)
            return {}, {}
    if skipped:
        names = ', '.join('/'.join(key) for key in sorted(skipped))
        print(f'PartyDeck Element TD 2: unchanged HUD controls {names}', flush=True)
    return targets, layout


def horizontal_hud_layout(data, width, height, *, scale):
    """Enlarge anchored groups in a wide viewport, leaving the world and menus alone."""
    if not (0 < height <= 16384 and 0 < width <= 16384 and 100 < scale <= 175):
        return {}
    # The in-game canvas has a 1080-unit reference height. Keep room for
    # the central countdown, the damage panel's outer buttons and the gear.
    factor = min(scale / 100, 1080 * width / height / 2112)
    if factor <= 1:
        return {}
    rects = scene_rects(data)
    targets, _ = _top_panels(data, rects, 2)
    if not targets:
        return {}

    # Extra panels: fixed anchor, pivot Y and unscaled dimensions. Only
    # resize the containers. Shortcuts and hit areas inherit their scale.
    panels = {
        **{(name, 'BG'): (.5, 0, 0, *size) for name, size in BAR_SIZES.items()},
        ('UITowerSelect', 'AbilityTooltip'): (.5, 0, 0, 800, 210),
        ('UICreepSelect', 'AbilityTooltip'): (.5, 0, 0, 800, 180),
        ('SummonPopup', 'BG'):              (.5, 0, .5, 770, 125),
        ('SummonPopup', 'Popup'):           (.5, 0, .5, 800, 70),
        ('SummonPopup', 'Tooltip'):         (.5, 0, 1, 600, 140),
        ('UIHUD', 'TextManaPrompt'):        (.5, 0, 0, 400, 30),
        ('', 'UIMinimap'):                  (1, 0, 0, 300, 150),
        ('', 'UITimeControl'):              (1, 0, 0, 300, 50),
        ('UIHUD', 'TextGameTime'):          (1, 0, 0, 0, 0),
        ('UIHUD', 'ScoreMultiplier'):       (1, 0, 0, 400, 30),
        ('UIHUD', 'GoldTooltip'):           (1, 1, 1, 280, 0),
        ('UIHUD', 'ElementTooltip'):        (1, 1, 1, 590, 140),
    }
    seen = set()
    for rect in rects.values():
        parent = rects.get(rect.parent)
        if rect.parent and not parent:
            continue
        key = (parent.name if parent else '', rect.name)
        if key not in panels:
            continue
        ax, ay, py, w, h = panels[key]
        box = struct.unpack_from('<10f', data, rect.box_start)
        if (key in seen or box[:4] != (ax, ay, ax, ay) or box[6:] != (w, h, ax, py)
                or not 0 < rect.sx <= 1.001 or not 0 < rect.sy <= 1.001):
            targets.pop(key, None)
        else:
            targets[key] = rect
        seen.add(key)

    for key, rect in targets.items():
        x, y = struct.unpack_from('<ff', data, rect.box_start + 16)
        if key[0] == 'UIDamageTracker':
            # Use the spare width beside the resources instead of extending
            # the growing list of towers down towards the minimap.
            x, y = -420, -8
        elif key == ('UIScoreBoard', 'Window'):
            x, y = 4, -4
        struct.pack_into('<ff', data, rect.start + 40, rect.sx * factor, rect.sy * factor)
        struct.pack_into('<ff', data, rect.box_start + 16, x * factor, y * factor)
    return {'Horizontal HUD': round(factor * 100)}


def fit_scene(player, scene, width, height, adjust, *, icons=False):
    if scene.resolve() != scene or not scene.is_file() or not 64 < scene.stat().st_size <= MAX_SCENE:
        raise ValueError('unrecognized scene')
    # ACCESS_COPY keeps all writes private even if the ROM is a writable .wine.
    # Unlink the temporary file immediately after binding it into this namespace.
    with scene.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_COPY) as data:
        changes = adjust(data, width, height) if adjust else {}
        output = data
        count = 0
        if icons:
            # Keep all successful layout changes if this version of the game
            # uses a different shortcut prefab. Publish just one private copy.
            try:
                from partydeck_element_td2_icons import controller_hud
                output, count = controller_hud(data)
            except (ImportError, OSError, ValueError, struct.error) as error:
                print(f'PartyDeck Element TD 2 {player.name.upper()}: original shortcut labels ({error})', flush=True)
        if not changes and output is data:
            print(f'PartyDeck Element TD 2: no matching panels in {scene.name}', flush=True)
            return
        with tempfile.NamedTemporaryFile(dir=player, prefix='.element-ui-') as temp:
            temp.write(output)
            temp.flush()
            subprocess.run(['mount', '--bind', temp.name, str(scene)], check=True)
    summary = ', '.join(f'{name}={factor}%' for name, factor in sorted(changes.items()))
    if count:
        summary = (summary + ', ' if summary else '') + f'Xbox HUD ({count})'
    print(f'PartyDeck Element TD 2 {player.name.upper()} {scene.name} {width}x{height}: {summary}', flush=True)


def fit_interface(player, directory, width, height, *, vertical=True, icons=False, horizontal_scale=100):
    adjust_hud = None
    if vertical:
        players = os.environ.get('PARTYDECK_SESSION_PLAYERS')
        adjust_hud = partial(hud_layout, players=int(players) if players in ('3', '4') else 2)
    elif horizontal_scale > 100:
        adjust_hud = partial(horizontal_hud_layout, scale=horizontal_scale)
    for name, adjust in (('level1', menu_scale if vertical else None), ('sharedassets2.assets', adjust_hud)):
        pad_hud = icons and name == 'sharedassets2.assets'
        if not adjust and not pad_hud:
            continue
        try:
            fit_scene(player, directory/'Element TD 2_Data'/name, width, height, adjust, icons=pad_hud)
        except (OSError, ValueError, struct.error, subprocess.SubprocessError) as error:
            print(f'PartyDeck Element TD 2: original {name} ({error})', flush=True)
