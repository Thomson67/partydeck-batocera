"""Per-seat Dying Light HUD for side-by-side and stacked windows."""
from copy import copy
from hashlib import sha256
from math import isfinite
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from xml.parsers import expat
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

from partydeck_borderlands2 import child
from partydeck_dying_log import debug, diagnostics_enabled

HUD_SCALES = (0, *range(100, 161, 10))
TEXT_SCALES = tuple(range(100, 201, 10))
HUD_FILE = 'data/menu/hud/hud.xui'
OVERLAY_FILE = 'data/menu/hud/hud_overlay.xui'
TUTORIAL_FILE = 'data/menu/scr/menutimefreezingtutorial.xui'
FONT_FILE = 'data/menu/fontdefs/fontstyles.scr'
SKIN_FILE = 'data/menu/scr/menuskin.xui'
MENUS = {'data/menu/scr/' + name.lower() + '.xui': name for name in (
    'MenuMap', 'MenuQuestLog', 'MenuInventory', 'MenuCraftItem', 'MenuSkills',
    'MenuBlueprintDevelopment', 'MenuStorage', 'MenuPerks', 'MenuUpgradeCharacter')}
MENUS['data/menu/scr/menubackgroundgameplaytabs.xui'] = 'MenuBackgroundTab'
MENU_VISUALS = frozenset((
    'ListButtonWeaponCraftingV', 'ListButtonCraftingV', 'ListButtonGroupCraftingV',
    'ListButtonOutfitV', 'ListButtonQuestsV', 'ListBoxQuestsV', 'ListBoxCraftingV',
    'UiInvItemInfoV', 'UIBDevSlotButton'))
PLAYER_TAG = 'HudPlayerInfo/PlayerInfoElement/G_Inner'
RADAR_POINTS = 'HudRadar/G_Group/G_ParentPoints'
WHEELS = ('HudWeaponSelection', 'HudEquipmentSelection', 'HudArrowsSelection', 'HudBoltSelection')
BANNERS = {name + '/G_Inner/g/G_Text/T_Text'
           for name in ('HudTutorialDI', 'HudInfoPanel', 'HudOutOfMap')}
DEFAULT_PROMPTS = 160
MAX_XML = 16 * 1024 * 1024


def layout(width, height, hud, text, prompts=DEFAULT_PROMPTS, *, horizontal=False):
    """Visual top-left corners in HUD_DI's centered 1280 × 720 coordinate system."""
    if not (0 < width <= 16384 and 0 < height <= 16384):
        return {}
    aspect = width * 9 - height * 16
    if not aspect or (aspect > 0) != horizontal:
        return {}
    if not hud or hud not in HUD_SCALES or text not in TEXT_SCALES or prompts not in TEXT_SCALES:
        return {}
    # Stacked windows have extra space along X, never along Y. The game
    # centres its 16:9 canvas and fits it to the full height of the seat.
    top = 0 if horizontal else 360 - 640 * height / width
    # XUI's origin is the left edge of the centred 16:9 canvas. Use the
    # extra width on both sides for the two upper HUD clusters only.
    side = 360 * width / height - 640 if horizontal else 0
    bottom = 720 - top
    s, t = hud / 100, text / 100
    # Reserve the full health wrap (legend, HP, boosters). At large scales the
    # XP icons extend past the left edge of the bar, so stagger the two rows.
    left = 32
    health = top + (28 if left + 320*s + 12 < 640 - 194*s else 24 + 34*s)
    xp = top + 18 + 15*s
    radar = 1280 + side - 20 - 195*s
    players = 1 + (hud - 100) / 40
    roster = health + 76*s
    # Keep the projected tag attached to its centre. Transform the contents
    # only, never the projected parent or the off-screen direction indicator.
    extra = {}
    if s > 1:
        extra[PLAYER_TAG] = (48*(1-players), 0, players)
        # The game places radar blips relative to an already scaled centre.
        # Their parent inherits the radar scale again. Cancel only the extra
        # translation in local units, leaving the radius and player untouched.
        offset = 97.5 * (1-s)
        extra[RADAR_POINTS] = (offset, offset, 1)
        # 338-square wheels, including the space above them for the caption.
        wheel = min(2*s - 1, 2, (bottom - 360 - 12) / 216)
        for name in WHEELS:
            extra[name] = (640 - 169*wheel, 360 - 169*wheel, wheel)
    return {
        **extra,
        'health_wrap': (left - side, health, s),
        'HudHealthIndicator': (left - side, health + 9*s, s),
        'HudBoosters': (left - side + 132*s, health + 5*s, s),
        'HudPlayersList': (max(left, 4 + 20*players) - side, roster, players),
        'HudMpMessages': (left - side, roster + 128*players + 6, prompts / 100),
        **prompt_layout(prompts / 100, bottom),
        'HudXpBars': (640 - 155*s, xp, s),
        'HudDriverXp': (640 - 155*s, xp, s),
        'HudBossHpBar': (640 - 155*s, health + 66*s, s),
        'HudRadar': (radar, top + 8, s),
        'HudAggroIndicator': (radar - 10*s, top + 8 + 55.5*s, s),
        # Scale the entire stack once. This keeps wrapping, icons and spacing
        # proportional and makes mission text independent of the radar scale.
        'StackObjectives': (1280 + side - 52 - 260*t, top + 8 + 195*s, t),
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
    hint = min(scale, 1.7)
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
        'HudInfoPanel': (640 - 100*hint, 576 - 12*hint, hint),
        'HudOutOfMap': (640 - 100*hint, 576 - 12*hint, hint),
        # Two separate anchored panels share this parent. Scaling the parent
        # would push the hint with a title outside the left side of the screen.
        'HudTutorialDI/G_Inner': (100 - 145.6*hint, 12 - 12*hint, hint),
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
    half_height = max(360, 640 * height / width)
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


def blocks_for(data, scene, paths=None):
    """Read only scene properties and requested widget branches, never timelines."""
    skin = scene is None
    root = 'XuiVisual' if skin else 'XuiScene'
    parser = expat.ParserCreate()
    stack, blocks, scenes = [], [], []
    parents = {''}
    for path in paths or ():
        while '/' in path:
            path = path.rsplit('/', 1)[0]
            parents.add(path)

    def start(name, attrs):
        stack.append([name, parser.CurrentByteIndex, None])

    def end(name):
        _, begin, _ = stack.pop()
        if (name != 'Properties' or not 2 <= len(stack) <= 16 or
                stack[0][0] != 'XuiCanvas' or stack[1][0] != root):
            return
        parent = '' if len(stack) <= (2 if skin else 3) else stack[-2][2]
        if parent is None or (paths is not None and parent not in parents):
            return
        if data[parser.CurrentByteIndex:parser.CurrentByteIndex+13] != b'</Properties>':
            return
        stop = parser.CurrentByteIndex + len(b'</Properties>')
        p = ET.fromstring(data[begin:stop])
        if len(stack) == 2 and not skin:
            scenes.append(p)
            return
        name = p.findtext('Id')
        if not name or '/' in name:
            return
        if skin and len(stack) == 2 and name not in MENU_VISUALS:
            return
        key = (parent + '/' if parent else '') + name
        stack[-1][2] = key
        if paths is None or key in paths or len(stack) == 3:
            blocks.append((key, begin, stop, p))

    def reject_dtd(*args):
        raise ValueError('unsupported XUI doctype')

    parser.StartDoctypeDeclHandler = reject_dtd
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(data, True)
    if not skin and (len(scenes) != 1 or scenes[0].findtext('Id') != scene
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


def replace_blocks(data, edits):
    output = bytearray(data)
    for start, end, properties in reversed(edits):
        output[start:end] = ET.tostring(properties, encoding='utf-8', short_empty_elements=False)
    return bytes(output)


def adjust(data, targets, scene='HUD_DI', required=('StackObjectives',)):
    edits, found = [], set()
    hints = BANNERS if scene == 'HUD_DI' and 'HudInfoPanel' in targets else set()
    cards = {'G_Content/G_Normal/G_Info/' + name for name in
             ('T_InfoBig', 'T_Info', 'T_Info_Horizontal', 'T_HeaderInfo_Horizontal')
             if scene == 'MenuTimeFreezingTutorial'}
    for name, start, end, p in blocks_for(data, scene, targets.keys() | hints | cards):
        if name in hints and p.findtext('TextStyle') == '4352':
            # The 24-unit row already has a 2-unit inset above its 20-unit
            # font. Vertical centring adds the scaled autosize gap a second time.
            p.find('TextStyle').text = '1024'
            edits.append((start, end, p))
        if name in cards:
            colour = p.findtext('DefaultFontColor', '').lower()
            if colour == '0xff7a7a7a':
                p.find('DefaultFontColor').text = '0xffe6e6e6'
                edits.append((start, end, p))
        if name not in targets:
            continue
        if name in found:
            raise ValueError(f'ambiguous HUD widget {name}')
        found.add(name)
        x, y, scale = targets[name]
        position = p.find('Position')
        if name == RADAR_POINTS:
            if not all(re.fullmatch(r'195(?:\.0+)?', p.findtext(dim, '')) for dim in ('Width', 'Height')):
                continue
            # Do not overwrite another mod's offsets or touch point animations.
            if vector(p, 'Position') == (0, 0, 0) and p.find('Scale') is None:
                set_property(p, 'Position', f'{x:.6f},{y:.6f},0.000000')
                edits.append((start, end, p))
            continue
        if x is not None:
            px, py, _ = vector(p, 'Pivot')
            _, _, z = vector(p, 'Position')
            if position is None:
                if name not in ('G_Content/G_Normal/G_Info', PLAYER_TAG):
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
        edits.append((start, end, p))
    if not found.issuperset(required) or (scene == 'HUD_DI' and
            not found.intersection(('health_wrap', 'HudHealthIndicator', 'HudRadar'))):
        raise ValueError(f'unrecognized {scene} widgets')
    return replace_blocks(data, edits), len(found)


def tutorial_fonts(data, scale, card, *, horizontal=False):
    """Redirect the HTML sizes used by the card, including explicit inline faces."""
    if scale <= 1 or b'\0' in data:
        return data
    # MyHtmlPresenter can ignore DefaultFont for styled text. Keep the original
    # family names and use real, larger font atlases rather than scaling a copy.
    faces = {
        b'html_boxed_r': (b'r', (10, 11)),
        b'html_boxed_l_hint': (b'l', (10, 11, 12, 14)),
        b'html_boxed_m_hint': (b'm', (11, 13, 17)),
    }
    styles = set(re.findall(rb'(?m)^[ \t]*FontStyle\(\s*"([^"]+)"', data))
    alias = re.compile(rb'(?m)^[ \t]*HtmlFontStyleAlias\(\s*"(html_boxed_\w+)"\s*,'
                       rb'\s*(\d{1,2})\s*,\s*"(\w+)"\s*\)')

    def larger(match):
        family, level, old = match.groups()
        if family not in faces or b'<DefaultFont>' + family + b'</DefaultFont>' not in card:
            return match[0]
        weight, sizes = faces[family]
        if not 1 <= int(level) <= len(sizes):
            return match[0]
        size = sizes[int(level)-1]
        if old != b'boxed_%s_%d' % (weight, size) or old not in styles:
            return match[0]
        # Body and header use different weights. Leave oversized titles alone.
        face = b'm' if weight != b'r' else b'r'
        # Six lines of the co-op explanation must fit between the image
        # divider and the footer of the shorter, stacked tutorial panel.
        limit = 15 if horizontal and family == b'html_boxed_r' else 22
        target = min(round(size * scale), limit)
        choices = [n for n in range(size+1, limit+1) if b'boxed_%s_%d' % (face, n) in styles]
        if not choices:
            return match[0]
        best = min(choices, key=lambda n: (abs(n-target), -n))
        if abs(best - target) > 2:
            return match[0]
        return match[0].replace(b'"' + old + b'"', b'"boxed_%s_%d"' % (face, best))

    return alias.sub(larger, data)


def set_property(p, key, value):
    node = p.find(key)
    if node is None:
        node = ET.SubElement(p, key)
    node.text = value


def zoom_widget(p, factor, *, fit=False, centre=False):
    """Keep list items in their original viewport or zoom about a fixed anchor."""
    if p.findtext('Scale') is not None and vector(p, 'Scale') != (1, 1, 1):
        return False  # authored animation, custom mod or already scaled
    if fit or centre:
        w, h = (float(p.findtext(k, '0')) for k in ('Width', 'Height'))
        if not (0 < w <= 1281 and 0 < h <= 722):
            return False
        if fit:
            if vector(p, 'Pivot') != (0, 0, 0):
                return False
            set_property(p, 'Width', f'{w/factor:.6f}')
            set_property(p, 'Height', f'{h/factor:.6f}')
        elif p.find('Pivot') is None:
            set_property(p, 'Pivot', f'{w/2:.6f},{h/2:.6f},0.000000')
    set_property(p, 'Scale', f'{factor:.6f},{factor:.6f},1.000000')
    return True


def list_row(path, p, strength, horizontal=False):
    """Enlarge the contents of a row without changing the list's scroll units."""
    visual = path.split('/', 1)[0]
    if not visual.startswith('ListButton'):
        return False
    if p.findtext('Id') in ('I_P_WeaponIcon', 'I_P_WeaponIconColor') and vector(p, 'Scale') == (.8, .8, 1):
        scale = .8 + .16*strength
        set_property(p, 'Scale', f'{scale:.6f},{scale:.6f},1.000000')
        return True
    if strength < .5:
        return False
    # Category strips are only 16 units high, versus 32 for selectable rows.
    if visual == 'ListButtonGroupCraftingV':
        sizes = {'boxed_r_i_10': 'boxed_r_i_11'}
    elif visual == 'ListButtonOutfitV' and horizontal and strength == 1:
        # L_Wardrobe cancels its parent zoom to keep native row pitch.
        sizes = {'boxed_r_12': 'boxed_r_17', 'boxed_b_12': 'boxed_b_17'}
    else:
        sizes = {'boxed_r_12': 'boxed_r_14', 'boxed_b_12': 'boxed_b_14',
                 'boxed_r_11': 'boxed_r_13', 'boxed_m_13': 'boxed_m_15'}
    font = p.findtext('Font')
    if font not in sizes:
        return False
    set_property(p, 'Font', sizes[font])
    return True


def upgrade_slot(p, strength):
    """The 448 x 87 upgrade slot reserves the first 81 units for its icon."""
    fonts = {'T_Info': ('boxed_r_10', 'boxed_r_14'), 'T_EmptySlot': ('boxed_b_12', 'boxed_b_17'),
             'T_ItemName': ('boxed_b_12', 'boxed_b_17')}
    pair = fonts.get(p.findtext('Id'))
    if not pair or strength < .5 or p.findtext('Font') != pair[0]:
        return False
    if vector(p, 'Position')[0] != 81 or not 168 <= float(p.findtext('Width', '0')) <= 169:
        return False
    set_property(p, 'Font', pair[1])
    set_property(p, 'Width', '352.000000')
    set_property(p, 'Height', '24.000000')
    return True


def menu_text(p, strength, scene):
    """Keep black selected text, status colours and large headers intact."""
    changed = False
    colour = p.findtext('TextColor', '').lower()
    if re.fullmatch(r'0xff([0-9a-f]{2})\1\1', colour) and 0x40 <= int(colour[-2:], 16) <= 0xaa:
        set_property(p, 'TextColor', '0xffbcbcbc' if int(colour[-2:], 16) < 0x70 else '0xffdedede')
        changed = True
    key = p.findtext('Id')
    font = p.findtext('Font')
    # Increase wrapping paragraphs independently of the fixed-height row styles.
    if strength < .5 or (scene is None and key != 'T_ShortDesc'):
        return changed
    if scene == 'MenuSkills' and font == 'boxed_l_12' and key in (
            'T_Xp', 'T_MaxXp', 'T_Level', 'txt1', 'txt2', 'txt3'):
        # All skill columns share 24-unit rows. Reserve room for six digits
        # without moving the right edge during the overview/detail transition.
        if key in ('T_Xp', 'T_MaxXp') and p.findtext('Anchor') == '4':
            w = float(p.findtext('Width', '0'))
            x, y, z = vector(p, 'Position')
            if 0 < w < 84 <= x:
                set_property(p, 'Width', '84.000000')
                set_property(p, 'Position', f'{x+w-84:.6f},{y:.6f},{z:.6f}')
        sizes = {'boxed_l_12': 'boxed_r_14'}
    elif scene == 'MenuBlueprintDevelopment' and key in ('txt5', 'txt6', 'txt7'):
        # Leave room for two lines in each 52-unit panel.
        if colour == '0xff3e3e3e':
            set_property(p, 'TextColor', '0xffbcbcbc')
            changed = True
        sizes = {'boxed_l_10': 'boxed_r_14'}
    elif scene == 'MenuBlueprintDevelopment' and key in ('txt2', 'txt3', 'txt4'):
        sizes = {'boxed_r_11': 'boxed_m_14'}
    elif scene == 'MenuQuestLog' and key in ('T_Description', 'T_Journal', 'T_Objective'):
        # These fields wrap in the scrollable detail pane. The DLC synopsis
        # uses a blue-grey tint that bypasses the neutral greys above.
        if key == 'T_Description' and colour == '0xff8b9194':
            set_property(p, 'TextColor', '0xffe6e6e6')
            changed = True
        if key == 'T_Journal':
            sizes = {'boxed_r_i_11': 'boxed_r_i_17' if strength == 1 else 'boxed_r_i_13'}
        elif key == 'T_Objective':
            sizes = {'boxed_r_11': 'boxed_r_17' if strength == 1 else 'boxed_r_14'}
        else:
            sizes = {'boxed_r_11': 'boxed_r_15' if strength == 1 else 'boxed_r_13'}
    elif scene == 'MenuCraftItem' and key == 'T_EffText':
        # The 280-unit cell leaves 215 units after its icon.
        if font == 'boxed_l_10' and float(p.findtext('Width', '0')) == 170:
            set_property(p, 'Width', '204.000000')
        sizes = {'boxed_l_10': 'boxed_m_11'}
    elif scene == 'MenuCraftItem' and key in ('T_Desc', 'T_AnyCraftplansInfo', 'T_Qty', 'qty'):
        sizes = {'boxed_l_11': 'boxed_r_14' if key == 'T_Desc' else 'boxed_r_13'}
    elif key in ('T_Journal', 'T_Objective', 'T_SkillDesc', 'T_ShortDesc', 'T_Hint'):
        sizes = {'boxed_r_i_11': 'boxed_r_i_13', 'boxed_r_11': 'boxed_r_14',
                 'boxed_l_10': 'boxed_r_13', 'boxed_l_11': 'boxed_r_13',
                 'boxed_l_12': 'boxed_r_14', 'boxed_r_12': 'boxed_r_14'}
    else:
        sizes = {'boxed_l_9': 'boxed_m_10', 'boxed_l_10': 'boxed_r_12',
                 'boxed_r_10': 'boxed_r_12', 'boxed_r_i_10': 'boxed_r_i_11',
                 'boxed_m_11': 'boxed_m_12',
                 'boxed_r_11': 'boxed_r_12', 'boxed_l_12': 'boxed_r_13'}
    if font in sizes:
        set_property(p, 'Font', sizes[font])
        changed = True
    return changed


def menu_scale(prompts, horizontal):
    strength = min(1, max(0, (prompts - 100) / 60))
    return strength, 1 + (.24 if horizontal else .04)*strength


def upgrade_zoom(zoom):
    # The standalone module page has no tabs and a shorter 542-unit body.
    # At full strength its horizontal zoom increases from 1.24 to 1.40.
    return round(1 + (zoom - 1) * 5/3, 6)


def horizontal_list_skins(data, zoom):
    """Keep the panel and its scroll track independent of the visible row count."""
    ident = b'<Id>ListBoxCraftingV</Id>'
    if (zoom <= 1 or data.count(ident) != 1 or b'<Id>PartyDeckList' in data
            or b'<!DOCTYPE' in data):
        return data, {}
    start = data.rfind(b'<XuiVisual>', 0, data.index(ident))
    end = data.find(b'</XuiVisual>', start)
    if start < 0 or end < 0:
        return data, {}
    end += len(b'</XuiVisual>')
    template = ET.fromstring(data[start:end])
    if (template.findtext('Properties/Id') != 'ListBoxCraftingV'
            or float(template.findtext('Properties/Height', '0')) != 550):
        return data, {}
    groups = ('ItemGroup', 'D_ItemGroupSize_NoScrollbar', 'D_ItemGroupSize_Scrollbar')
    panels = ('bg', 'bg_left', 'LBScrollBar')
    anchors = {'bg_left': 10, 'LBScrollBar': 14}
    parts = {p.findtext('Id'): p for p in template.findall('./*/Properties')}
    for key in panels + groups:
        p = parts.get(key)
        if (p is None or vector(p, 'Position')[1] != 36 or p.find('Scale') is not None
                or p.findtext('Anchor') != str(anchors.get(key, 15))
                or float(p.findtext('Height', '0')) != (513 if key == 'bg_left' else 514)):
            return data, {}
        set_property(p, 'Anchor', str(anchors.get(key, 15) & ~8))
        set_property(p, 'KeepHeightOnParentSizeChange', 'true')

    # Give each stock panel its own visual. Other pages can still use the
    # original skin. Anchor to the top and preserve the horizontal anchors.
    clones, names = [], {}
    for height in (520, 324, 484, 396):
        names[height] = f'PartyDeckList{height}V'
        set_property(template.find('Properties'), 'Id', names[height])
        for key in panels + groups:
            p = parts[key]
            # The wardrobe restores its own height at runtime. Its list
            # cancels the parent scale, so extend only the painted panel.
            if height == 484:
                extent = height if key in groups else int(height * zoom)
            else:
                scale = upgrade_zoom(zoom) if height == 396 else zoom
                extent = int(height / scale) if key in groups else height
            inset = 37 if key == 'bg_left' else 36
            set_property(p, 'Height', f'{extent - inset:.6f}')
        clones.append(ET.tostring(template, encoding='utf-8', short_empty_elements=False))
    return data[:end] + b''.join(clones) + data[end:], names


def adjust_menu(data, scene, prompts, *, horizontal=False, list_skins=None):
    """Only gameplay tabs. Preserve map coordinates, masks and control bindings."""
    if prompts <= 100:
        return data, 0
    strength, zoom = menu_scale(prompts, horizontal)
    if scene == 'MenuBlueprintDevelopment':
        zoom = upgrade_zoom(zoom) if horizontal else 1 + .20 * strength
    zoomed = set()
    blocks = blocks_for(data, scene)
    if scene is not None and not any('/' not in path and p.findtext('ClassOverride') == 'UI3dRotatingGroup'
                                     for path, _, _, p in blocks):
        return data, 0
    edits = []
    for path, begin, end, p in blocks:
        key = p.findtext('Id')
        kind = p.findtext('ClassOverride')
        visual = p.findtext('Visual')
        changed = False
        if scene is None:
            changed = menu_text(p, strength, scene)
            changed = list_row(path, p, strength, horizontal) or changed
            if path.startswith('UIBDevSlotButton/'):
                changed = upgrade_slot(p, strength) or changed
        elif '/' not in path and kind == 'UI3dRotatingGroup':
            # The tabs and the individual pages are separate 3D scenes.
            # At 1920x540 a native tab is ~400 px tall. Leave ~20 px at
            # both edges for perspective motion and the controller footer.
            changed = zoom_widget(p, zoom, centre=True)
            if changed:
                zoomed.add(path)
        elif kind in ('UIListBox', 'UiBlueprintDevList'):
            # The crafting list spaces rows at the parent zoom, but counts
            # visible items using unscaled units. Keep the shortened scroll
            # window even if a custom skin prevents installing panel visuals.
            if (horizontal and path.partition('/')[0] in zoomed
                    and visual == 'ListBoxCraftingV' and p.find('Scale') is None):
                w, h = (float(p.findtext(k, '0')) for k in ('Width', 'Height'))
                if kind == 'UiBlueprintDevList':
                    if scene != 'MenuBlueprintDevelopment' or key != 'L_ComponentsList' or (w, h) != (448, 396):
                        continue
                elif scene == 'MenuStorage' and key == 'L_Wardrobe' and w == 448 and h in (520, 484):
                    # The filter rebuilds this viewport even if we shorten
                    # Height. Prevent a second zoom on each row at the source.
                    h = 484
                    set_property(p, 'Width', f'{w*zoom:.6f}')
                    set_property(p, 'Scale', f'{1/zoom:.6f},{1/zoom:.6f},1.000000')
                elif (w, h) not in ((448, 520), (560, 324)):
                    continue
                if list_skins and h in list_skins:
                    set_property(p, 'Visual', list_skins[h])
                set_property(p, 'Height', f'{int(h if h == 484 else h/zoom):.6f}')
                changed = True
        elif kind == 'UIVerticalGroup' and key in ('G_MenuButtons', 'G_Buttons', 'G_Menu'):
            if scene == 'MenuInventory' and key == 'G_MenuButtons':
                # The two right-anchored hints share the line with as many
                # as six auto-sized left hints. Use the spare money column
                # and the page zoom alone, preserving all button bindings.
                if (float(p.findtext('Width', '0')) == 1014 and vector(p, 'Position') == (75, 647, 0)
                        and p.find('Scale') is None):
                    set_property(p, 'Width', '1110.000000')
                    changed = True
            else:
                changed = zoom_widget(p, 1 + .16*strength, fit=True)
        elif visual in ('SkillButtonBigV', 'SkillButtonLegend'):
            changed = zoom_widget(p, 1 + .16*strength, centre=True)
        elif scene == 'MenuMap' and '/G_Map/indicators_layer/' in path and key in ('INDICATOR_DUMMY', 'G_Ping'):
            changed = zoom_widget(p, 1 + .28*strength, centre=True)
        elif scene == 'MenuMap' and path.endswith('/G_Map/G_Cursor/G_Stack'):
            # Scale labels, their backgrounds and line gaps as one block.
            changed = zoom_widget(p, 1 + .4*strength)
        elif scene == 'MenuMap' and '/G_Legend/legend/grp/' in path and key.startswith('I_Icon'):
            changed = zoom_widget(p, 1 + .16*strength, centre=True)
        elif scene == 'MenuMap' and key == 'ZONE_NAME_DUMMY' and p.findtext('Font') == 'boxed_m_13':
            if strength >= .5:
                set_property(p, 'Font', 'boxed_m_15')
                changed = True
        elif p.find('Font') is not None and '/G_Stack/G_Desc' not in path and '/G_Buttons/' not in path:
            changed = menu_text(p, strength, scene)
        if changed:
            edits.append((begin, end, p))
    return replace_blocks(data, edits), len(edits)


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
                try:
                    scenes[key] = (path, archive.read(entry))
                except (BadZipFile, RuntimeError, EOFError, zlib.error):
                    if key == HUD_FILE:
                        raise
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


def mount_hud(player, directory, hud, text, prompts=DEFAULT_PROMPTS, *, join=None):
    import partydeck_dying_join as joining
    from partydeck_managed_mods import activate, private_directory
    from partydeck_umu import private_game_file

    label = f'PartyDeck Dying Light {player.name.upper()} HUD:'
    try:
        width, height = (int(os.environ.get('PARTYDECK_PLAYER_' + k, '0')) for k in ('WIDTH', 'HEIGHT'))
        horizontal = os.environ.get('PARTYDECK_SESSION_SPLIT') == 'horizontal'
        targets = layout(width, height, hud, text, prompts, horizontal=horizontal)
        if not targets and not join:
            return
        dw = child(directory, 'DW')
        if dw.is_symlink() or not dw.is_dir():
            raise ValueError('missing game DW directory')
        dest = child(dw, 'Data3.pak')
        extras = extra_scenes(width, height, prompts) if targets else {}
        menus = {SKIN_FILE: None, **MENUS} if targets and prompts > 100 else {}
        names = {HUD_FILE, *extras, *menus}
        if join:
            names.update(joining.DIALOGS)
            names.update((joining.PAUSE_FILE, joining.MATCH_FILE, SKIN_FILE))
        if TUTORIAL_FILE in extras:
            names.add(FONT_FILE)
        scenes = read_scenes(dw, names)
        source, data = scenes[HUD_FILE]
        patched, count = adjust(data, targets) if targets else (data, 0)
        changes = {HUD_FILE: (source, patched)} if patched != data else {}
        applied = []
        for key, (scene, widgets, required) in extras.items():
            if key not in scenes:
                continue
            path, raw = scenes[key]
            try:
                result, changed = adjust(raw, widgets, scene, required)
                if key == TUTORIAL_FILE and FONT_FILE in scenes:
                    font_path, styles = scenes[FONT_FILE]
                    scaled = tutorial_fonts(styles, min(1.6, prompts / 100), result, horizontal=horizontal)
                    if scaled != styles:
                        changes[FONT_FILE] = (font_path, scaled)
                        applied.append('TutorialFonts')
            except (ValueError, ET.ParseError, expat.ExpatError) as error:
                print(f'{label} {key} unchanged ({error})', flush=True)
                continue
            if result != raw:
                changes[key] = (path, result)
            applied.append(scene)
            count += changed
        list_skins = {}
        for key, scene in menus.items():
            if key not in scenes:
                continue
            path, raw = scenes[key]
            try:
                result, changed = adjust_menu(raw, scene, prompts, horizontal=horizontal,
                                              list_skins=list_skins)
                if key == SKIN_FILE and horizontal:
                    _, zoom = menu_scale(prompts, horizontal)
                    result, list_skins = horizontal_list_skins(result, zoom)
                    changed += len(list_skins)
            except (ValueError, ET.ParseError, expat.ExpatError) as error:
                print(f'{label} {key} unchanged ({error})', flush=True)
                continue
            if result != raw:
                changes[key] = (path, result)
                applied.append(scene or 'MenuSkin')
                count += changed
        if join:
            try:
                marked = joining.marked_scenes(scenes, changes, join)
                changes.update(marked)
                applied.append('QuickJoin-' + join)
                applied.append(f'Dialogs={len(marked.keys() & joining.DIALOGS.keys())}')
            except (ValueError, ET.ParseError, expat.ExpatError) as error:
                print(f'{label} auto-join unavailable ({error})', flush=True)
        if not changes:
            return dest if source == dest else None
        if join and diagnostics_enabled():
            fingerprint = sha256()
            for name, (_, content) in sorted(changes.items()):
                fingerprint.update(name.encode('utf-8'))
                fingerprint.update(sha256(content).digest())
            print(f'{label} UI fingerprint={fingerprint.hexdigest()[:16]}', flush=True)
        target = dest if dest.exists() else dw
        if target == dest:
            with private_game_file(player, dest) as tmp:
                write_pak(tmp, dest, changes)
        else:
            view = private_directory(player, 'dying-light-hud', dw, set())
            with (view/dest.name).open('xb') as tmp:
                write_pak(tmp, dest, changes)
            activate(view, dw)
        debug(f'{label} {width}x{height} {hud}% missions={text}% prompts={prompts}% '
              f'({count} widgets, extras={",".join(applied) or "-"}, '
              f'{source.name} -> private {dest.name})')
        return target
    except (OSError, ValueError, RuntimeError, LookupError, BadZipFile, EOFError, zlib.error, ET.ParseError,
            expat.ExpatError, subprocess.SubprocessError) as error:
        print(f'{label} original ({error})', flush=True)
