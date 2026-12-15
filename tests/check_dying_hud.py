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
assert abs((x-98.5*.4) - 987) < .001 and abs((y-98.5*.4) + 352) < .001 and z == 0
bigger = adjusted(xml, 140, 200)
assert all(hud.vector(p[k], 'Position') == hud.vector(bigger[k], 'Position')
           for k in p if k != 'StackObjectives')
flat = xml.replace(widget('health_wrap', children=nested).encode(), nested.encode())
assert hud.vector(adjusted(flat, 100, 160)['HudHealthIndicator'], 'Position')[1] < -300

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
        mount.assert_called_once_with(player, game, 130, 180)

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
