"""Dying Light HUD layout and private archive checks using synthetic widgets only."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from math import cos, hypot, radians, sin
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_dying_light as dl
import partydeck_umu as umu
from partydeck_dying_light import hud


def widget(name, extra='', children=''):
    return (f'<AdvGroup><Properties><Id>{name}</Id><Position>100,40,0</Position>{extra}'
            f'</Properties>{children}</AdvGroup>')


nested = widget('HudHealthIndicator', '<Opacity>0.6</Opacity>')
untouched = widget('HudCrosshair') + widget('HudPlayersIndicator') + widget('Hud3dObjective')
widgets = (untouched + widget('health_wrap', children=nested) + widget('HudPlayersList')
           + widget('HudRadar', '<Pivot>98.5,98.5,0</Pivot>') + widget('HudXpBars')
           + widget('StackObjectives', '<Scale>1,1,1</Scale>', widget('HudQuestObjective'))
           + widget('HudSecondaryWeaponIndicator') + widget('HudPrimaryWeaponIndicator'))
xml = ('<XuiCanvas><XuiScene><Properties><Id>HUD_DI</Id><Width>1280</Width><Height>720</Height>'
       '</Properties><!-- café -->' + widgets + '</XuiScene></XuiCanvas>').encode()


def adjusted(data, h, t):
    targets = hud.layout(960, 1080, h, t)
    result, count = hud.adjust(data, targets)
    assert count == 7 and untouched.encode() in result
    if b'health_wrap' in data:
        assert nested.encode() in result
    assert hud.adjust(result, targets)[0] == result
    return {p.findtext('Id'): p for _, _, p in hud.properties(result)}


for w, h in ((0, 0), (0, 1080), (1920, 540), (1920, 1080), (960, -1), (960, 65535)):
    assert not hud.layout(w, h, 140, 160)
assert not hud.layout(960, 1080, 0, 160)
for w, h in ((1280, 360), (1920, 540), (2560, 720), (3840, 1080)):
    stacked = hud.layout(w, h, 140, 160, horizontal=True)
    portrait = hud.layout(h*8//9, h, 140, 160)
    for key in ('HudRadar', 'StackObjectives', 'HudTrigger/G_Trigger', 'HudPlayersList', hud.RADAR_POINTS):
        assert stacked[key][2] == portrait[key][2]
    assert stacked['HudRadar'][1] == 8 and stacked['StackObjectives'][1] == 281
    scale = h/720
    def screen_x(key):
        return (w - 1280*scale)/2 + stacked[key][0]*scale

    assert abs(screen_x('health_wrap') - 32*scale) < .001
    assert screen_x('HudHealthIndicator') == screen_x('HudMpMessages') == screen_x('health_wrap')
    assert abs(screen_x('HudBoosters') - screen_x('health_wrap') - 132*1.4*scale) < .001
    assert abs(screen_x('HudPlayersList') - 44*scale) < .001
    assert abs(screen_x('HudRadar') + (195*1.4 + 20)*scale - w) < .001
    assert abs(screen_x('HudAggroIndicator') + 10*1.4*scale - screen_x('HudRadar')) < .001
    assert abs(screen_x('StackObjectives') + (260*1.6 + 52)*scale - w) < .001
    assert abs(screen_x('HudXpBars') + 155*1.4*scale - w/2) < .001
    assert stacked['HudPrimaryWeaponIndicator'][1] + 48*1.4 == 690
    assert 216*stacked[hud.WHEELS[0]][2] <= 348
    extras = hud.extra_scenes(w, h, 160)
    assert extras[hud.OVERLAY_FILE][1]['HudMessages'] == (99, 349, 1.6)
    assert 275*extras[hud.TUTORIAL_FILE][1]['G_Content/G_Normal/G_Info'][2] <= 348
for w, h in ((960, 1080), (1920, 1080), (0, 0)):
    assert not hud.layout(w, h, 140, 160, horizontal=True)
assert not hud.layout(1920, 540, 0, 160, horizontal=True)
for size in hud.HUD_SCALES[1:]:
    for text in hud.TEXT_SCALES:
        layout = hud.layout(960, 1080, size, text)
        assert layout == hud.layout(1920, 2160, size, text)
        x, y, s = layout['HudRadar']
        tx, ty, t = layout['StackObjectives']
        assert s == size / 100 and t == text / 100
        assert x + 195*s <= 1280 and -360 <= y <= -320
        assert ty >= y + 195*s and 640 < tx < tx + 260*t <= 1280
        assert -360 < layout['health_wrap'][1] < layout['HudPlayersList'][1] < 0
        assert 900 < layout['HudPrimaryWeaponIndicator'][1] + 48*s < 1080
        assert layout['HudSecondaryWeaponIndicator'][0] > 0
        assert layout['HudPrimaryWeaponIndicator'][0] + 96*s < 1280

p = adjusted(xml, 140, 160)
assert hud.vector(p['StackObjectives'], 'Scale') == (1.6, 1.6, 1)
assert hud.vector(p['health_wrap'], 'Scale') == (1.4, 1.4, 1)
x, y, z = hud.vector(p['HudRadar'], 'Position')
assert abs((x-98.5*.4) - 987) < .001 and abs((y-98.5*.4) + 352 - 78.8) < .001 and z == 0
bigger = adjusted(xml, 140, 200)
assert all(hud.vector(p[k], 'Position') == hud.vector(bigger[k], 'Position')
           for k in p if k != 'StackObjectives')
flat = xml.replace(widget('health_wrap', children=nested).encode(), nested.encode())
assert hud.vector(adjusted(flat, 100, 160)['HudHealthIndicator'], 'Position')[1] < -300

# The prompt follows the object. Its glyph, text and hold animations must all
# retain their relative positions and the parent projection must stay unscaled.
projection = widget('HudTrigger', children=widget('G_Trigger', children=widget('G_Key')))
other = widget('Other', children=widget('G_Trigger'))
dialog = widget('HudDialogue', children=widget('G_Window'))
rich = xml.replace(b'<!--', (projection + other + dialog).encode() + b'<!--')
base_targets = hud.layout(960, 1080, 140, 160, 100)
assert projection.encode() in hud.adjust(rich, base_targets)[0]
assert hud.extra_scenes(960, 1080, 100) == {}
for prompt in hud.TEXT_SCALES[1:]:
    targets = hud.layout(960, 1080, 140, 160, prompt)
    assert targets['StackObjectives'] == base_targets['StackObjectives']
    assert targets['HudRadar'] == base_targets['HudRadar']
    data, count = hud.adjust(rich, targets)
    assert count == 9 and other.encode() in data and widget('G_Key').encode() in data
    assert hud.adjust(data, targets)[0] == data
    parts = {k: p for k, _, _, p in hud.blocks_for(data, 'HUD_DI', targets)}
    assert parts['HudTrigger'].find('Scale') is None
    trigger = parts['HudTrigger/G_Trigger']
    assert trigger.findtext('Position') == '100,40,0'
    assert hud.vector(trigger, 'Scale') == (prompt/100, prompt/100, 1)
    assert hud.vector(parts['HudDialogue/G_Window'], 'Scale')[0] <= 1.65
    for w, h in ((960, 1080), (1280, 1080), (1600, 1000), (640, 720)):
        scenes = hud.extra_scenes(w, h, prompt)
        x, y, scale = scenes[hud.TUTORIAL_FILE][1]['G_Content/G_Normal/G_Info']
        assert 0 < x + 264*scale < x + 1016*scale < 1280
        assert 0 < y + 139*scale < y + 635*scale < 1280*h/w
        assert abs(x + 640*scale - 640) < .001 and scale <= 1.6
        feed = scenes[hud.OVERLAY_FILE][1]
        assert feed['HudMessages'][1] + 110*prompt/100 < feed['HudChatInput'][1]
        assert feed['HudChatInput'][1] + 17*prompt/100 < 360 + 640*h/w


def panel(name, children):
    return (xml[:xml.index(b'<!--')].replace(b'HUD_DI', name.encode())
            + children.encode() + b'</XuiScene></XuiCanvas>')


def branch(path, child):
    for name in reversed(path.split('/')):
        child = widget(name, children=child)
    return child


# Radar points rotate about the same centre as the arrow at every HUD scale.
# Only move the point container, not the player, terrain, or full-screen map.
point_group = ('<AdvGroup><Properties><Id>G_ParentPoints</Id>'
               '<Width>195</Width><Height>195.000000</Height></Properties></AdvGroup>')
radar_children = widget('I_Player') + widget('G_Map')
radar_xml = xml.replace(
    b'</Pivot></Properties>', b'</Pivot></Properties>' +
    widget('G_Group', children=radar_children + point_group).encode())
for pct in hud.HUD_SCALES[1:]:
    targets = hud.layout(960, 1080, pct, 160)
    data, _ = hud.adjust(radar_xml, targets)
    assert hud.adjust(data, targets)[0] == data and radar_children.encode() in data
    points = dict((k, p) for k, _, _, p in hud.blocks_for(data, 'HUD_DI'))[hud.RADAR_POINTS]
    assert points.find('Scale') is None
    dx, dy, z = hud.vector(points, 'Position')
    s = pct/100
    for angle in range(0, 360, 15):
        x = 97.5*s + dx + 71*cos(radians(angle))
        y = 97.5*s + dy + 71*sin(radians(angle))
        assert abs(hypot(x-97.5, y-97.5) - 71) < .001
    if pct == 140:
        # Two measured bearings from the same stationary player at 960 x 1080.
        distances = [hypot(x + dx*s*.75 - 843, y + dy*s*.75 - 109)
                     for x, y in ((911, 81), (842, 88), (880, 224), (942, 195))]
        assert max(distances) - min(distances) < 2
    if pct == 100:
        assert point_group.encode() in data


tag = '<AdvGroup><Properties><Id>G_Inner</Id><Width>96</Width></Properties></AdvGroup>'
hint = widget('T_Text', '<TextStyle>4352</TextStyle><AutoSizeToText>true</AutoSizeToText>')
coop = (branch('HudPlayerInfo/PlayerInfoElement', tag) + branch('Other', hint)
        + ''.join(widget(k) for k in hud.WHEELS)
        + ''.join(branch(path.rsplit('/', 1)[0], hint) for path in sorted(hud.BANNERS)))
coop_xml = xml.replace(b'<!--', coop.encode() + b'<!--')
assert coop.encode() in hud.adjust(coop_xml, hud.layout(960, 1080, 100, 160, 100))[0]
for size in hud.HUD_SCALES[2:]:
    targets = hud.layout(960, 1080, size, 160)
    data, _ = hud.adjust(coop_xml, targets)
    assert hud.adjust(data, targets)[0] == data
    parts = {k: p for k, _, _, p in hud.blocks_for(data, 'HUD_DI')}
    for name in hud.WHEELS:
        x, y, _ = hud.vector(parts[name], 'Position')
        s = hud.vector(parts[name], 'Scale')[0]
        assert 1 < s <= 2 and abs(x + 169*s - 640) < .001 and abs(y + 169*s - 360) < .001
    s = hud.vector(parts[hud.PLAYER_TAG], 'Scale')[0]
    assert s == targets['HudPlayersList'][2] and s > size / 100
    assert abs(hud.vector(parts[hud.PLAYER_TAG], 'Position')[0] + 48*s - 48) < .001
    assert parts['HudPlayerInfo/PlayerInfoElement'].find('Scale') is None
    assert targets['HudPlayersList'][1] + 128*s < targets['HudMpMessages'][1]
    assert all(parts[k].findtext('TextStyle') == '1024' for k in hud.BANNERS)
    assert branch('Other', hint).encode() in data

root3d = '<ClassOverride>UI3dRotatingGroup</ClassOverride><Width>1280</Width><Height>720</Height>'
markers = widget('INDICATOR_DUMMY', '<Width>48</Width><Height>48</Height>')
cursor = widget('G_Cursor', children=widget('G_Stack', children=widget('T_Desc')))
chart = branch('map/G_Viewport/G_Map', cursor + widget('indicators_layer', children=markers))
map_panel = panel('MenuMap', widget('G_Screen', root3d, chart))
map_key = 'data/menu/scr/menumap.xui'
assert hud.adjust_menu(map_panel, 'MenuMap', 100) == (map_panel, 0)
result, count = hud.adjust_menu(map_panel, 'MenuMap', 160)
assert count == 3 and hud.adjust_menu(result, 'MenuMap', 160) == (result, 0)
parts = {p.findtext('Id'): p for _, _, _, p in hud.blocks_for(result, 'MenuMap')}
for k in ('G_Map', 'G_Viewport', 'G_Cursor', 'T_Desc'):
    assert parts[k].find('Scale') is None
assert hud.vector(parts['G_Stack'], 'Scale') == (1.4, 1.4, 1)
assert hud.vector(parts['INDICATOR_DUMMY'], 'Pivot') == (24, 24, 0)
assert hud.vector(parts['INDICATOR_DUMMY'], 'Position') == (100, 40, 0)
assert hud.vector(parts['INDICATOR_DUMMY'], 'Scale') == (1.28, 1.28, 1)
rows = widget('L_Quests', '<ClassOverride>UIListBox</ClassOverride><Visual>ListBoxQuestsV</Visual>'
              '<Width>448</Width><Height>520</Height><NavRight>Details</NavRight>')
wrap = '<MultiLine>true</MultiLine><AutoSizeToText>true</AutoSizeToText><UseMask>true</UseMask>'
journal = widget('T_Journal', '<Font>boxed_r_i_11</Font><TextColor>0xff4c4c4c</TextColor>' + wrap)
synopsis = widget('T_Description', '<Font>boxed_r_11</Font><TextColor>0xff8b9194</TextColor>'
                  '<AutoSizeParentToText>true</AutoSizeParentToText>' + wrap)
objective = widget('T_Objective', '<Font>boxed_r_11</Font><TextColor>0xffe5e5e5</TextColor>' + wrap)
quests = panel('MenuQuestLog', widget('3dmenu', root3d, rows + journal + synopsis + objective))
assert hud.adjust_menu(quests, 'MenuQuestLog', 100) == (quests, 0)
result, count = hud.adjust_menu(quests, 'MenuQuestLog', 160)
assert count == 4 and hud.adjust_menu(result, 'MenuQuestLog', 160) == (result, 0)
wide, count = hud.adjust_menu(quests, 'MenuQuestLog', 160, horizontal=True)
assert count == 4 and wide == result.replace(b'1.040000,1.040000', b'1.240000,1.240000')
assert b'1.240000,1.240000' in wide and hud.adjust_menu(wide, 'MenuQuestLog', 200, horizontal=True) == (wide, 0)
assert hud.adjust_menu(quests, 'MenuQuestLog', 100, horizontal=True) == (quests, 0)
assert rows.encode() in result and b'<NavRight>Details' in result
for percent, fonts in ((130, ['boxed_r_i_13', 'boxed_r_13', 'boxed_r_14']),
                       (160, ['boxed_r_i_17', 'boxed_r_15', 'boxed_r_17']),
                       (200, ['boxed_r_i_17', 'boxed_r_15', 'boxed_r_17'])):
    page, _ = hud.adjust_menu(quests, 'MenuQuestLog', percent)
    fields = [p for _, _, _, p in hud.blocks_for(page, 'MenuQuestLog') if p.find('Font') is not None]
    assert [p.findtext('Font') for p in fields] == fonts
    assert [p.findtext('TextColor') for p in fields] == ['0xffbcbcbc', '0xffe6e6e6', '0xffe5e5e5']
    assert all(p.findtext(tag) == 'true' for p in fields for tag in ('MultiLine', 'AutoSizeToText', 'UseMask'))
    assert fields[1].findtext('AutoSizeParentToText') == 'true'
other = panel('MenuMap', widget('3dmenu', root3d, synopsis))
assert b'boxed_r_12' in hud.adjust_menu(other, 'MenuMap', 160)[0]
xp = widget('T_MaxXp', '<Width>54</Width><Font>boxed_l_12</Font><Anchor>4</Anchor>'
            '<TextColor>0xff777777</TextColor><Text>100000</Text>')
skills = panel('MenuSkills', widget('screen', root3d, xp))
scaled, _ = hud.adjust_menu(skills, 'MenuSkills', 160)
xp_node = hud.blocks_for(scaled, 'MenuSkills')[-1][-1]
assert xp_node.findtext('Text') == '100000' and xp_node.findtext('Font') == 'boxed_r_14'
assert float(xp_node.findtext('Width')) == 84 and hud.vector(xp_node, 'Position')[0] + 84 == 154
assert hud.adjust_menu(scaled, 'MenuSkills', 160) == (scaled, 0)
desc = widget('T_Desc', '<Font>boxed_l_11</Font><TextColor>0xff7f7f7f</TextColor>')
effect = widget('T_EffText', '<Width>170</Width><Font>boxed_l_10</Font><TextColor>0xffd92b3f</TextColor>')
plans = panel('MenuCraftItem', widget('screen', root3d, desc + effect))
scaled, _ = hud.adjust_menu(plans, 'MenuCraftItem', 160)
assert b'boxed_r_14' in scaled and b'204.000000' in scaled and b'0xffd92b3f' in scaled
assert hud.adjust_menu(scaled, 'MenuCraftItem', 160) == (scaled, 0)
# Keep the native 520-unit scroller inside its panel, above the y=647 footer.
scroller = rows.replace('L_Quests', 'L_LstCraftplans').replace('ListBoxQuestsV', 'ListBoxCraftingV')
scroller = scroller.replace('100,40,0', '65,113,0')
footer = widget('G_MenuButtons', '<ClassOverride>UIVerticalGroup</ClassOverride>'
                '<Width>1014</Width><Height>38</Height>').replace('100,40,0', '75,647,0')
page = panel('MenuCraftItem', widget('screen', root3d, scroller + footer))
# In the stock skin, the black panel, scroll track and two possible row
# windows are all stretched to the list height by the same bottom anchor.
extents = ('ItemGroup', 'D_ItemGroupSize_NoScrollbar', 'D_ItemGroupSize_Scrollbar')
list_parts = ''.join(widget(key, f'<Height>{513 if key == "bg_left" else 514}</Height>'
                            f'<Anchor>{anchor}</Anchor>').replace('100,40,0', '0,36,0')
                     for key, anchor in [('bg', 15), ('bg_left', 10), ('LBScrollBar', 14)]
                     + [(key, 15) for key in extents])
visual = ('<XuiVisual><Properties><Id>ListBoxCraftingV</Id><Height>550</Height></Properties>'
          + list_parts + '<Timelines></Timelines></XuiVisual>').encode()
list_skin = b'<XuiCanvas>' + visual + b'</XuiCanvas>'
wardrobe = scroller.replace('L_LstCraftplans', 'L_Wardrobe')
storage = panel('MenuStorage', widget('3d', root3d, widget('G_Wardrobe', children=wardrobe) + footer))
for invalid in (list_skin.replace(b'LBScrollBar', b'other'), list_skin.replace(b'514', b'500'),
                list_skin.replace(visual, visual * 2)):
    assert hud.horizontal_list_skins(invalid, 1.24) == (invalid, {})
for pct in hud.TEXT_SCALES:
    modified, _ = hud.adjust_menu(page, 'MenuCraftItem', pct)
    assert scroller.encode() in modified
    parts = {p.findtext('Id'): p for _, _, _, p in hud.blocks_for(modified, 'MenuCraftItem')}
    row, controls = parts['L_LstCraftplans'], parts['G_MenuButtons']
    assert hud.vector(row, 'Position')[1] + float(row.findtext('Height')) < hud.vector(controls, 'Position')[1]
    assert row.find('Scale') is None
    if pct > 100:
        assert hud.vector(controls, 'Scale')[0] > 1
    # A horizontal list spaces its rows by the parent zoom, but the
    # scrollbar takes the unscaled height. Keep the final row above y=647.
    assert wardrobe.encode() in hud.adjust_menu(storage, 'MenuStorage', pct)[0]
    factor = 1 + .24 * min(1, (pct - 100) / 60)
    styled, names = hud.horizontal_list_skins(list_skin, factor)
    assert visual in styled and hud.horizontal_list_skins(styled, factor) == (styled, {})
    assert set(names) == ({520, 484, 396, 324} if pct > 100 else set())
    visuals = {node.findtext('Properties/Id'): node for node in ET.fromstring(styled)}
    for scene, key, width, height in (('MenuCraftItem', 'L_LstCraftplans', 448, 520),
                                       ('MenuCraftItem', 'L_LstWeapons', 448, 520),
                                       ('MenuInventory', 'L_Backpack', 448, 520),
                                       ('MenuInventory', 'L_QuickSlots', 560, 324),
                                       ('MenuBlueprintDevelopment', 'L_ComponentsList', 448, 396),
                                       ('MenuStorage', 'L_List', 448, 520),
                                       ('MenuStorage', 'L_ListStorage', 560, 324),
                                       ('MenuStorage', 'L_Wardrobe', 448, 520),
                                       ('MenuStorage', 'L_Wardrobe', 448, 484)):
        box = scroller.replace('L_LstCraftplans', key).replace('448', str(width)).replace('520', str(height))
        if key == 'L_ComponentsList':
            box = box.replace('UIListBox', 'UiBlueprintDevList')
        screen = panel(scene, widget('screen', root3d, box + footer))
        changed, _ = hud.adjust_menu(screen, scene, pct, horizontal=True, list_skins=names)
        assert hud.adjust_menu(changed, scene, pct, horizontal=True) == (changed, 0)
        parts = {p.findtext('Id'): p for _, _, _, p in hud.blocks_for(changed, scene)}
        size = float(parts[key].findtext('Height'))
        zoom = 1 if pct == 100 else hud.vector(parts['screen'], 'Scale')[0]
        outfit = key == 'L_Wardrobe' and pct > 100
        extent = 484 if outfit else height
        assert parts[key].findtext('NavRight') == 'Details'
        if outfit:
            sx, sy, _ = hud.vector(parts[key], 'Scale')
            assert sx == sy and abs(zoom*sy-1) < .000001
            assert abs(float(parts[key].findtext('Width'))*sx-width) < .001
            assert size == 484
        else:
            assert extent - zoom < size*zoom <= extent, (key, pct, size, zoom, extent)
            assert parts[key].find('Scale') is None
            assert float(parts[key].findtext('Width')) == width
        if scene == 'MenuInventory':
            assert parts['G_MenuButtons'].find('Scale') is None
            assert float(parts['G_MenuButtons'].findtext('Width')) == (1110 if pct > 100 else 1014)
        if pct == 100:
            assert changed == screen
            continue
        style = visuals[parts[key].findtext('Visual')]
        layers = {p.findtext('Id'): p for p in style.findall('./*/Properties')}
        assert style.find('Timelines') is not None
        for layer in layers.values():
            assert layer.findtext('KeepHeightOnParentSizeChange') == 'true'
            assert not int(layer.findtext('Anchor')) & 8
        for part in extents:
            assert float(layers[part].findtext('Height')) == size - 36
        for part in ('bg', 'bg_left', 'LBScrollBar'):
            bottom = 36 + float(layers[part].findtext('Height'))
            if outfit:
                # The game reinstates the filter height while scrolling.
                assert 482 <= bottom*sy <= 484.001
                assert 113 + 36 + max(bottom*sy, size) < 647
            else:
                assert (size - 36)*zoom + 36 <= bottom <= extent
                assert 113 + bottom < 647

module = widget('T_Info', '<Width>168.337</Width><Height>14</Height><Font>boxed_r_10</Font>')
module_skin = ('<XuiCanvas><XuiVisual><Properties><Id>UIBDevSlotButton</Id></Properties>'
               + module.replace('100,40,0', '81,47,0') + '</XuiVisual></XuiCanvas>').encode()
slot, n = hud.adjust_menu(module_skin, None, 160, horizontal=True)
assert n == 1 and b'boxed_r_14' in slot and b'352.000000' in slot and b'24.000000' in slot
assert hud.adjust_menu(slot, None, 160, horizontal=True) == (slot, 0)
upgrades = panel('MenuBlueprintDevelopment', widget('G_Content', root3d,
                 widget('txt5', '<Font>boxed_l_10</Font><TextColor>0xff3e3e3e</TextColor>')))
for horiz, expected in [(False, 1.20), (True, 1.40)]:
    data, n = hud.adjust_menu(upgrades, 'MenuBlueprintDevelopment', 160, horizontal=horiz)
    assert n == 2 and b'boxed_r_14' in data and b'0xffbcbcbc' in data
    assert hud.vector(hud.blocks_for(data, 'MenuBlueprintDevelopment')[0][-1], 'Scale')[0] == expected
    assert hud.adjust_menu(upgrades, 'MenuBlueprintDevelopment', 100, horizontal=horiz) == (upgrades, 0)

modded = page.replace(b'<Height>520</Height>', b'<Height>490</Height>')
assert b'<Height>490</Height>' in hud.adjust_menu(modded, 'MenuCraftItem', 160, horizontal=True)[0]
modded = page.replace(root3d.encode(), root3d.encode() + b'<Scale>1.1,1.1,1</Scale>')
assert scroller.encode() in hud.adjust_menu(modded, 'MenuCraftItem', 160, horizontal=True)[0]
skin = ('<XuiCanvas>' + widget('ListButtonOutfitV', children=journal +
        widget('T_Selected', '<TextColor>0xff0a0a0a</TextColor>')).replace('AdvGroup', 'XuiVisual')
        + widget('Other', children=journal).replace('AdvGroup', 'XuiVisual') + '</XuiCanvas>').encode()
result, count = hud.adjust_menu(skin, None, 160)
assert count == 1 and b'0xff0a0a0a' in result and result.count(b'0xff4c4c4c') == 1
row_style = ('<XuiCanvas><XuiVisual><Properties><Id>ListButtonWeaponCraftingV</Id>'
             '<Height>32</Height></Properties>' + widget('T_Name', '<Font>boxed_r_12</Font>')
             + widget('T_NameB', '<Font>boxed_b_12</Font>')
             + widget('I_P_WeaponIcon', '<Scale>0.8,0.8,1</Scale>') + '</XuiVisual></XuiCanvas>').encode()
style, count = hud.adjust_menu(row_style, None, 160)
assert count == 3 and b'boxed_r_14' in style and b'boxed_b_14' in style
assert b'<Height>32</Height>' in style and b'0.960000,0.960000' in style
assert hud.adjust_menu(style, None, 160) == (style, 0)
styles = (b'FontStyle("boxed_r_10", "regular", 1, 1, 0, 1)\r\n'
          b'FontStyle("boxed_r_15", "medium", 1, 1, 0, 1)\r\n'
          b'FontStyle("boxed_r_17", "large", 1, 1, 0, 1)\r\n'
          b'HtmlFontStyleAlias("html_other", 1, "boxed_r_10")\r\n'
          b'HtmlFontStyleAlias("html_boxed_r", 1, "boxed_r_10")')
body = b'<DefaultFont>html_boxed_r</DefaultFont>'
assert hud.tutorial_fonts(styles, 1, body) == styles
assert hud.tutorial_fonts(styles, 1.6, b'') == styles
assert hud.tutorial_fonts(b'unknown', 1.6, body) == b'unknown'
new_styles = hud.tutorial_fonts(styles, 1.6, body)
assert new_styles == styles.replace(b'"html_boxed_r", 1, "boxed_r_10"', b'"html_boxed_r", 1, "boxed_r_17"')
assert hud.tutorial_fonts(new_styles, 1.6, body) == new_styles
wide_styles = hud.tutorial_fonts(styles, 1.6, body, horizontal=True)
assert wide_styles == styles.replace(b'"html_boxed_r", 1, "boxed_r_10"', b'"html_boxed_r", 1, "boxed_r_15"')
assert hud.tutorial_fonts(wide_styles, 1.6, body, horizontal=True) == wide_styles


overlay = panel('Overlay', widget('HudMessages') + widget('HudChatInput'))
card = panel('MenuTimeFreezingTutorial', widget('G_Content', children=widget(
    'G_Normal', children='<AdvGroup><Properties><Id>G_Info</Id></Properties></AdvGroup>'
    + widget('G_Control') + widget('G_PieOut'))))

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    player = root/'j1'
    game = root/'game'
    dw = game/'dw'
    dw.mkdir(parents=True)
    player.mkdir()
    (game/dl.GAME).touch()
    env = dict(PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_PLAYERS='2',
               PARTYDECK_SCREEN_PLAYERS='2', PARTYDECK_SESSION_SPLIT='vertical',
               PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080')
    with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'receipt'), \
            patch.object(dl, 'prepare_video'), patch.object(hud, 'mount_hud') as mount:
        for key, value in (('PARTYDECK_SESSION_SPLIT', 'grid'), ('PARTYDECK_SCREEN_PLAYERS', '1'),
                           ('PARTYDECK_SESSION_PLAYERS', '3'), ('PARTYDECK_SCREEN_PLAYERS', '4')):
            with patch.dict(os.environ, {key: value}):
                dl.prepare(player, game, root, True, hud_scale=140, text_scale=160)
        dl.prepare(player, game, root, False, hud_scale=140, text_scale=160)
        dl.prepare(player, game, root, True, hud_scale=0, text_scale=160)
        mount.assert_not_called()
        dl.prepare(player, game, root, True, hud_scale=130, text_scale=180)
        mount.assert_called_once_with(player, game, 130, 180, 160, join=None)
        mount.reset_mock()
        with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT='horizontal',
                        PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540'):
            dl.prepare(player, game, root, True, hud_scale=0, text_scale=160)
            dl.prepare(player, game, root, True, hud_scale=140, text_scale=160)
            mount.assert_called_once_with(player, game, 140, 160, 160, join=None)

        for n in range(1, 5):
            seat = root/f'j{n}'
            seat.mkdir(exist_ok=True)
            for local in (1, 2, 3):
                mount.reset_mock()
                with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_SESSION_PLAYERS='4',
                                PARTYDECK_SCREEN_PLAYERS=str(local), PARTYDECK_PRIVATE_PLAYER=str(seat),
                                PARTYDECK_DYING_AUTO_JOIN='1', PARTYDECK_DYING_HOST='1',
                                PARTYDECK_PRIVATE_LAN_IP=f'192.168.247.1{n}'), patch.object(dl, 'prepare_lan'):
                    dl.prepare(seat, game, root, local > 1, hud_scale=140, text_scale=160)
                    mount.assert_called_once_with(seat, game, 140 if local == 2 else 0, 160, 160,
                                                  join='host' if n == 1 else 'guest')

    # A controller overlay can already have a recursive DW mount. When
    # Data3.pak is missing, UMU needs the entire replacement DW view.
    with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'receipt'), \
            patch.object(dl, 'prepare_video'), patch.object(hud, 'mount_hud', return_value=dw), \
            patch('partydeck_storage.mounted_paths', return_value={dw, player, game/'saves'}):
        dl.prepare(player, game, root, True, hud_scale=140, text_scale=160)
        assert json.loads(umu.GAME_MOUNTS.read_bytes())['paths'] == ['dw']

    mod = dw/'DATA3.PAK'
    with ZipFile(dw/'Data0.pak', 'w') as archive:
        archive.writestr(hud.HUD_FILE.upper(), xml)
    copies, sources = [], []

    def capture(args, check):
        assert check and args[:2] == ['mount', '--bind'] and Path(args[-1]) == mod
        sources.append(Path(args[2]))
        copies.append(sources[-1].read_bytes())

    for custom in (False, True):
        with ZipFile(mod, 'w') as archive:
            archive.comment = b'preserve'
            archive.writestr('data/existing.txt', b'unchanged')
            if custom:
                archive.writestr(hud.HUD_FILE, xml.replace(b'HudCrosshair', b'CustomCrosshair'))
        before = mod.read_bytes()
        with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'receipt'), \
                patch.object(hud.subprocess, 'run', side_effect=capture):
            for seat in ('j1', 'j2'):
                (root/seat).mkdir(exist_ok=True)
                os.environ['PARTYDECK_PRIVATE_PLAYER'] = str(root/seat)
                with redirect_stdout(StringIO()) as log:
                    hud.mount_hud(root/seat, game, 140, 160)
                assert not log.getvalue(), log.getvalue()
        assert copies[-1] == copies[-2] and len(copies) == (4 if custom else 2)
        assert sources[-1] != sources[-2] and all(path.is_file() for path in sources)
        with ZipFile(BytesIO(copies[-1])) as archive:
            assert archive.comment == b'preserve' and archive.testzip() is None
            assert archive.read('data/existing.txt') == b'unchanged'
            assert len(archive.namelist()) == 2
            data = archive.read(hud.HUD_FILE)
            assert (b'CustomCrosshair' in data) == custom
            assert b'1.600000,1.600000,1.000000' in data
        assert mod.read_bytes() == before and not list(player.iterdir())

    # A quiet launch must not compute the UI digest or change the mounted data.
    for debug in ('0', '1'):
        with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'receipt'), \
                patch.object(hud.subprocess, 'run', side_effect=capture), \
                patch('partydeck_dying_join.marked_scenes', return_value={}), \
                patch.object(hud, 'sha256', wraps=hud.sha256) as digest, redirect_stdout(StringIO()) as log:
            os.environ['PARTYDECK_DYING_DEBUG'] = debug
            os.environ['PARTYDECK_PRIVATE_PLAYER'] = str(root/'j1')
            hud.mount_hud(root/'j1', game, 140, 160, join='host')
            assert digest.called == (debug == '1')
            assert ('UI fingerprint=' in log.getvalue()) == (debug == '1')
    assert copies[-2] == copies[-1] and mod.read_bytes() == before

    # Resolve each member separately. A modified overlay in Data3 wins over
    # Data0, with its original spelling preserved and zero duplicate members.
    with ZipFile(dw/'Data0.pak', 'w') as archive:
        archive.writestr(hud.HUD_FILE, rich)
        archive.writestr(hud.OVERLAY_FILE, overlay)
        archive.writestr(hud.TUTORIAL_FILE, card)
    custom_key = hud.OVERLAY_FILE.upper().replace('/', '\\')
    with ZipFile(mod, 'w') as archive:
        archive.writestr(custom_key, overlay.replace(b'100,40,0', b'112,42,0').replace(
            b'</XuiScene>', b'<!--mod--></XuiScene>'))
        archive.writestr('other.dat', b'unchanged')
    before = mod.read_bytes()
    with patch.dict(os.environ, env, clear=True), patch.object(hud.subprocess, 'run', side_effect=capture):
        for seat in ('j1', 'j2'):
            os.environ['PARTYDECK_PRIVATE_PLAYER'] = str(root/seat)
            hud.mount_hud(root/seat, game, 140, 160, 180)
    assert copies[-1] == copies[-2] and before == mod.read_bytes()
    with ZipFile(BytesIO(copies[-1])) as a:
        assert len(a.namelist()) == 4 and a.testzip() is None
        assert a.read('other.dat') == b'unchanged'
        assert b'<!--mod-->' in a.read(custom_key) and b'1.800000,1.800000' in a.read(custom_key)
        assert b'1.600000,1.600000' in a.read(hud.TUTORIAL_FILE)
        assert b'1.800000,1.800000' in a.read(hud.HUD_FILE)
    with ZipFile(mod, 'w') as archive:
        archive.writestr(custom_key, b'unsupported')
    with patch.dict(os.environ, env, clear=True), patch.object(hud.subprocess, 'run', side_effect=capture):
        hud.mount_hud(player, game, 140, 160)
    with ZipFile(BytesIO(copies[-1])) as a:
        assert a.read(custom_key) == b'unsupported' and hud.OVERLAY_FILE not in a.namelist()
        assert b'1.600000,1.600000' in a.read(hud.TUTORIAL_FILE)
        assert b'1.400000,1.400000' in a.read(hud.HUD_FILE)

    presenter = widget('T_Info_Horizontal', '<DefaultFont>html_boxed_r</DefaultFont>'
                       '<DefaultFontColor>0xff7a7a7a</DefaultFontColor>')
    full_card = card.replace(b'<Id>G_Info</Id></Properties>', b'<Id>G_Info</Id></Properties>' + presenter.encode())
    with ZipFile(dw/'Data1.pak', 'w') as archive:
        archive.writestr(hud.FONT_FILE, styles)
        archive.writestr(hud.TUTORIAL_FILE, full_card)
        archive.writestr(map_key, map_panel)
        archive.writestr('data/menu/scr/menuinventory.xui', b'unsupported')
        archive.writestr('data/menu/scr/menuquestlog.xui', quests)
        archive.writestr(hud.SKIN_FILE, list_skin)
        archive.writestr('data/menu/scr/menustorage.xui', storage)
    for prompts in (100, 160):
        with patch.dict(os.environ, env, clear=True), patch.object(hud.subprocess, 'run', side_effect=capture):
            hud.mount_hud(player, game, 140, 160, prompts)
        with ZipFile(BytesIO(copies[-1])) as a:
            assert 'data/menu/scr/menuinventory.xui' not in a.namelist()
            assert hud.SKIN_FILE not in a.namelist()
            if prompts == 100:
                assert not set(a.namelist()).intersection({*hud.MENUS, hud.TUTORIAL_FILE, hud.FONT_FILE})
            else:
                assert a.read(hud.FONT_FILE) == new_styles
                assert body in a.read(hud.TUTORIAL_FILE)
                assert b'0xffe6e6e6' in a.read(hud.TUTORIAL_FILE)
                assert b'1.280000' in a.read(map_key)
                assert b'boxed_r_i_17' in a.read('data/menu/scr/menuquestlog.xui')

    wide_env = dict(env, PARTYDECK_SESSION_SPLIT='horizontal',
                    PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540')
    with patch.dict(os.environ, wide_env, clear=True), patch.object(hud.subprocess, 'run', side_effect=capture):
        with patch.dict(os.environ, PARTYDECK_DYING_DEBUG='1'), redirect_stdout(StringIO()) as log:
            hud.mount_hud(player, game, 140, 160)
        assert 'widgets, extras=' in log.getvalue()
    with ZipFile(BytesIO(copies[-1])) as a:
        assert a.read(hud.FONT_FILE) == wide_styles
        assert b'1.265455,1.265455' in a.read(hud.TUTORIAL_FILE)
        assert b'1.240000,1.240000' in a.read(map_key)
        assert a.read('data/menu/scr/menuquestlog.xui') == wide
        assert b'<Visual>PartyDeckList484V</Visual>' in a.read('data/menu/scr/menustorage.xui')
        assert b'<Id>PartyDeckList484V</Id>' in a.read(hud.SKIN_FILE)
        assert b'1.400000,1.400000' in a.read(hud.HUD_FILE)

    for invalid in (b'not xml', xml.replace(b'HUD_DI', b'UNKNOWN'), b'<!DOCTYPE x>' + xml,
                    xml.replace(b'StackObjectives', b'Other'), xml.replace(b'98.5', b'nan')):
        with ZipFile(mod, 'w') as archive:
            archive.writestr(hud.HUD_FILE, invalid)
        with patch.dict(os.environ, env), patch.object(hud.subprocess, 'run') as command, \
                redirect_stdout(StringIO()) as log:
            hud.mount_hud(player, game, 140, 160)
            command.assert_not_called()
            assert 'HUD: original' in log.getvalue()

print('Dying Light: vertical and horizontal HUD, objective scaling, private archives and fallback verified.')
