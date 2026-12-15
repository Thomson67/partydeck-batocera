"""Dying Light HUD layout and private archive checks using synthetic widgets only."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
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
        for key, value in (('PARTYDECK_SESSION_SPLIT', 'horizontal'), ('PARTYDECK_SCREEN_PLAYERS', '1'),
                           ('PARTYDECK_SESSION_PLAYERS', '3'), ('PARTYDECK_SCREEN_PLAYERS', '4')):
            with patch.dict(os.environ, {key: value}):
                dl.prepare(player, game, root, True, hud_scale=140, text_scale=160)
        dl.prepare(player, game, root, False, hud_scale=140, text_scale=160)
        dl.prepare(player, game, root, True, hud_scale=0, text_scale=160)
        mount.assert_not_called()
        dl.prepare(player, game, root, True, hud_scale=130, text_scale=180)
        mount.assert_called_once_with(player, game, 130, 180, 160)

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
                hud.mount_hud(root/seat, game, 140, 160)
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

    for invalid in (b'not xml', xml.replace(b'HUD_DI', b'UNKNOWN'), b'<!DOCTYPE x>' + xml,
                    xml.replace(b'StackObjectives', b'Other'), xml.replace(b'98.5', b'nan')):
        with ZipFile(mod, 'w') as archive:
            archive.writestr(hud.HUD_FILE, invalid)
        with patch.dict(os.environ, env), patch.object(hud.subprocess, 'run') as command, \
                redirect_stdout(StringIO()) as log:
            hud.mount_hud(player, game, 140, 160)
            command.assert_not_called()
            assert 'HUD: original' in log.getvalue()

print('Dying Light: vertical HUD, objective scaling, private archives and fallback verified.')
