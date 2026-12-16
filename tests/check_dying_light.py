"""Dying Light profile and per-seat launch settings, using synthetic data only."""
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_dying_light as dl
import partydeck_profiles as profiles
import partydeck_umu as umu
from partydeck_catalog import recipe_for


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f'{fn.__name__} accepted invalid input')


for filename in ('Dying Light.wsquashfs', 'DyingLight [v1.2.0].wine',
                 'Dying Light - The Following Enhanced Edition.pc', 'Dying Light 1.wine'):
    rom = Path('/games') / filename
    assert dl.matches(rom) and recipe_for(rom).id == dl.ADAPTER
    profile = profiles.validate(profiles.defaults(rom), rom)
    assert profile['adapter'] == dl.ADAPTER and profile[dl.ADAPTER] == dl.DEFAULTS
    assert not profiles.private_lan_enabled(profile, 1)
    assert all(profiles.private_lan_enabled(profile, n) for n in (2, 3, 4))
    profile[dl.ADAPTER]['private_lan'] = False
    assert not profiles.private_lan_enabled(profile, 2) and dl.DEFAULTS['private_lan']
    assert profiles.validate(dict(profile, adapter='standard'), rom)['adapter'] == 'standard'
for filename in ('Dying Light 2.wine', 'DyingLight2.pc', 'Dying Light II.pc',
                 'Dying Light The Beast.wine', 'Dying Light Bad Blood.wine', 'Undying Light.wine'):
    assert not dl.matches(Path(filename))
legacy = dl.validate({'private_lan': False, 'fit_resolution': True})
assert legacy == dict(dl.DEFAULTS, private_lan=False)
assert legacy['vertical_fov'] == 45 and legacy['horizontal_fov'] == dl.KEEP_FOV
assert dl.validate({'fit_resolution': False}) == dl.DEFAULTS
assert dl.validate({'vertical_fov': -1})['vertical_mode'] == 'auto'
assert dl.validate(dl.VERTICAL_AUTO)['vertical_mode'] == 'auto'
assert dl.validate(dl.VERTICAL_GAME)['vertical_mode'] == 'game'
custom = dl.validate({'vertical_fov': 60, 'vertical_text_scale': 180})
assert custom['vertical_mode'] == 'custom'
for mode, expected in [('auto', dl.VERTICAL_AUTO), ('game', dl.VERTICAL_GAME), ('custom', custom)]:
    result = dl.display_settings(dict(custom, vertical_mode=mode))
    assert all(result[k] == expected[k] for k in dl.VERTICAL_AUTO)
assert custom['vertical_fov'] == 60 and custom['vertical_text_scale'] == 180
assert legacy['vertical_hud_scale'] == 140 and legacy['vertical_text_scale'] == 160
assert legacy['vertical_prompt_scale'] == 160
assert legacy['horizontal_mode'] == 'auto'
# Previously horizontal FOV was independent of the shared HUD preset.
for mode, effective in [('auto', (140, 160, 160)), ('game', (0, 100, 100)), ('custom', (120, 180, 170))]:
    for fov in (dl.KEEP_FOV, -20, 0, 10):
        old = dict(vertical_mode=mode, vertical_fov=55, vertical_hud_scale=120,
                   vertical_text_scale=180, vertical_prompt_scale=170, horizontal_fov=fov)
        converted = dl.validate(old)
        assert converted['horizontal_mode'] == (mode if fov == dl.KEEP_FOV else 'custom')
        assert dl.validate(converted) == converted and old.items() <= converted.items()
        resolved = dl.display_settings(converted)
        assert tuple(resolved[k] for k in dl.HORIZONTAL_AUTO) == (fov, *effective)
        converted.update(vertical_mode='game', vertical_prompt_scale=110)
        assert all(dl.display_settings(converted)[k] == resolved[k] for k in dl.HORIZONTAL_AUTO)
for key, choices in dl.HUD_CHOICES.items():
    for value in choices:
        assert dl.validate({key: value})[key] == value
    for value in (True, 105, -1, 100.0, '140', None):
        rejects(dl.validate, {key: value})
rejects(dl.validate, {'vertical_text_scale': 0})
rejects(dl.validate, {'horizontal_mode': []})
rejects(dl.validate, {'horizontal_mode': 'default'})
for invalid in (False, [], {'private_lan': 'yes'}, {'fit_resolution': 1}, {'horizontal_fov': False},
                {'vertical_fov': 65}, {'vertical_fov': -5}, {'horizontal_fov': -30}, {'host_player': True},
                {'host_player': 5}, {'auto_join': 'yes'}, {'language': 'unknown'}, {'vertical_mode': 'default'},
                {'vertical_fov': '20'}, {'horizontal_fov': 7}, {'vertical_fov': 15.0}):
    rejects(dl.validate, invalid)

settings = dict(username='Host', epicid='a'*32, productuserid='b'*32, enable_lan=False,
                appid='example', savepath='appdata', language='fr', ice_servers=[],
                disable_online_networking=False, more={'test': True})
source = json.dumps(settings).encode('utf-8-sig')
seats = [json.loads(dl.local_config(source, slot)) for slot in range(1, 5)]
assert seats[0] == dict(settings, enable_lan=True)
for key in ('username', 'epicid', 'productuserid'):
    assert len({seat[key] for seat in seats}) == 4
for slot, seat in enumerate(seats, 1):
    assert json.loads(dl.local_config(source, slot)) == seat
    assert all(re.fullmatch('[0-9a-f]{32}', seat[key]) for key in ('epicid', 'productuserid'))
    assert seat['enable_lan']
    assert all(seat[k] == v for k, v in settings.items()
               if k not in ('username', 'epicid', 'productuserid', 'enable_lan'))
assert json.loads(dl.local_config(source, 2, 'de')) == dict(seats[1], language='de')
cmd = r'"C:\game\DyingLightGame.exe" -nologos'
assert dl.language_command(cmd, 'keep') == cmd
assert dl.language_command('another.exe', 'fr') == 'another.exe'
assert dl.language_command(cmd + ' && exit', 'fr') == cmd + ' && exit'
for code in set(dl.LANGUAGES) - {'keep'}:
    changed = dl.language_command(cmd, code)
    assert changed == cmd + ' -forcelang=' + dl.PACK_CODES.get(code, code.capitalize())
    assert dl.language_command(changed, 'fr') == cmd + ' -forcelang=Fr'
for bad in (0, 5, True, '2'):
    rejects(dl.local_config, source, bad)
for bad in (b'{', b'[]', b'{"language":"fr"}'):
    rejects(dl.local_config, bad, 1)
incomplete = json.loads(dl.local_config(b'{"username":"Tester","epicid":"0x1A"}', 1))
assert incomplete['epicid'] == '0x1A' and len(incomplete['productuserid']) == 32

video = '!Resolution(i,i)\r\n  Resolution(1920, 1080) // game\r\nVSync()\r\n'
for codec in ('utf-8-sig', 'utf-16', 'cp1252'):
    data = video.encode(codec)
    assert dl.resolution(data, 960, 1080) == video.replace('1920, 1080', '960,1080').encode(codec)
    assert dl.resolution(data + data, 960, 1080) == data + data
assert dl.resolution(b'// Resolution(8,9)', 960, 1080) == b'// Resolution(8,9)'

# Proton can substitute an exclusive 3:4 mode for a portrait Gamescope display.
# Keep the existing declarations, disable exclusive mode and reset stale offsets.
proton = '/usr/wine/wine-proton/bin/wine'
pair = dict(PARTYDECK_SESSION_SPLIT='vertical', PARTYDECK_SCREEN_PLAYERS='2')
with patch.dict(os.environ, pair, clear=True):
    assert dl.proton_vertical(proton)
    for wine in ('', '/usr/wine/TKG-v41/bin/wine', 'wine-proton-custom/bin/wine'):
        assert not dl.proton_vertical(wine)
    for override in (dict(PARTYDECK_SESSION_SPLIT='horizontal'), dict(PARTYDECK_SCREEN_PLAYERS='1'),
                     dict(PARTYDECK_SCREEN_PLAYERS='4')):
        with patch.dict(os.environ, override):
            assert not dl.proton_vertical(proton)
for codec in ('utf-8-sig', 'utf-16', 'cp1252'):
    source_video = (video + '!Fullscreen()\r\n!Borderless()\r\n// Fullscreen() été\r\n'
                    'Fullscreen() // mode\r\nWindowOffset(-20,12)\r\nExtraGameFov(30.00)')
    expected = source_video.replace('1920, 1080','960,1080').replace(
        'Fullscreen() // mode','Borderless() // mode').replace('-20,12','0,0')
    changed = dl.borderless_video(source_video.encode(codec), 960, 1080)
    assert changed == expected.encode(codec)
    assert dl.borderless_video(changed, 960, 1080) == changed
assert dl.borderless_video(b'', 960, 1080) == b'Resolution(960,1080)\r\nWindowOffset(0,0)\r\nBorderless()\r\n'
duplicate = dl.borderless_video(b'Borderless()\nFullscreen()\nResolution(800,600)\nResolution(1024,768)',960,1080)
assert b'Fullscreen()' not in duplicate and duplicate.count(b'Borderless()') == duplicate.count(b'Resolution(') == 1

# Keep the game's declaration, comments, encoding and line endings intact.
for codec in ('utf-8-sig', 'utf-16', 'cp1252'):
    text = video + '!ExtraGameFov(f)\r\n// ExtraGameFov(40) été\r\n ExtraGameFOV ( 12.5 ) // old\r\n'
    data = text.encode(codec)
    assert dl.extra_fov(data, dl.KEEP_FOV) == data
    assert dl.extra_fov(data, 0) == text.replace('12.5', '0.00').encode(codec)
    assert dl.extra_fov(data, -25) == text.replace('12.5', '-25.00').encode(codec)
    assert dl.extra_fov(data, 60) == text.replace('12.5', '60.00').encode(codec)
    assert dl.extra_fov(data, 50) == text.replace('12.5', '50.00').encode(codec)
    applied = dl.extra_fov(dl.resolution(data, 960, 1080), 30)
    assert applied == text.replace('1920, 1080', '960,1080').replace('12.5', '30.00').encode(codec)
    assert dl.extra_fov(applied, 30) == applied
assert dl.extra_fov(b'!ExtraGameFov(f)\nVSync()', 10) == b'!ExtraGameFov(f)\nVSync()\nExtraGameFov(10.00)\n'
assert dl.extra_fov(b'ExtraGameFov(20)\r\n', 15) == b'ExtraGameFov(15.00)\r\n'
rejects(dl.extra_fov, b'ExtraGameFov(unknown)', 25)
rejects(dl.extra_fov, b'', 90)

with tempfile.TemporaryDirectory(prefix='Dying Light ') as temp:
    root = Path(temp).resolve()
    saved = profiles.defaults(rom)
    settings = saved[dl.ADAPTER]
    settings.update(horizontal_mode='custom', horizontal_fov=10, horizontal_hud_scale=130,
                    horizontal_text_scale=150, horizontal_prompt_scale=200,
                    vertical_fov=35, vertical_mode='custom', host_player=2, auto_join=True,
                    vertical_hud_scale=120, vertical_text_scale=180, vertical_prompt_scale=170)
    profiles.save_profile(root, rom, saved)
    assert profiles.read_profile(root, rom)[dl.ADAPTER] == settings
    for split in ('vertical', 'horizontal'):
        profiles.prepare_profile(root, rom, '2', split, 'auto')
        assert profiles.read_profile(root, rom)[dl.ADAPTER] == settings
    player = root/'j2'
    player.mkdir()
    prefix = root/'wine'
    game = prefix/'drive_c'/'game'
    game.mkdir(parents=True)
    (game/dl.GAME.lower()).touch()
    scr = prefix/'drive_c/users/user/documents/DyingLight/out/settings/video.scr'
    scr.parent.mkdir(parents=True)
    scr.write_bytes(video.encode())
    (root/dl.CONFIG).write_bytes(source)
    (game/'bin').symlink_to(root, target_is_directory=True)
    (game/dl.CONFIG).symlink_to(root/dl.CONFIG)
    assert not list(dl.config_paths(game))
    (game/dl.CONFIG).unlink()
    config = game/'NEpice_Settings'/dl.CONFIG.lower()
    config.parent.mkdir()
    config.write_bytes(source)
    env = dict(PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_PLAYERS='2',
               PARTYDECK_SCREEN_PLAYERS='2', PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540')
    with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'receipt'), \
            patch('partydeck_private_lan.verify_offline') as offline, patch.object(dl, 'bind_copy') as bind, \
            redirect_stdout(io.StringIO()) as log:
        dl.prepare(player, game, prefix, True)
        offline.assert_not_called()
        bind.assert_not_called()
        assert scr.read_bytes() == video.replace('1920, 1080', '1920,540').encode()
        os.environ['PARTYDECK_PRIVATE_LAN_IP'] = '192.168.247.12'
        dl.prepare(player, game, prefix, False)
        offline.assert_called_once()
        bind.assert_called_once_with(player, config, dl.local_config(source, 2))
        assert not log.getvalue(), log.getvalue()
        with patch.dict(os.environ, PARTYDECK_DYING_DEBUG='1'):
            dl.prepare(player, game, prefix, True)
            dl.prepare(player, game, prefix, False)
        assert 'persistent private video.scr' in log.getvalue()
        assert 'NEpice_Settings' in log.getvalue() and not any(
            seat[key] in log.getvalue() for seat in seats for key in ('username','epicid','productuserid'))
        assert config.read_bytes() == source and scr.read_bytes() == video.encode()
        config.rename(game/dl.CONFIG)
        bind.reset_mock()
        dl.prepare(player, game, prefix, False)
        bind.assert_called_once_with(player, game/dl.CONFIG, dl.local_config(source, 2))
        bind.reset_mock()
        offline.side_effect = RuntimeError('unexpected network route')
        dl.prepare(player, game, prefix, False)
        bind.assert_not_called()
        offline.side_effect = None
        (game/dl.CONFIG).unlink()
        dl.prepare(player, game, prefix, False)
        assert 'not found' in log.getvalue()
        bind.assert_not_called()
        rejects(dl.prepare, player, game, root/'another-prefix', True)
        rejects(dl.prepare, root/'j1', game, prefix, False)

    # A new .pc session keeps the game outside the prefix. Create video.scr
    # only in private Documents. Never follow a redirected directory outside it.
    pc = root/'Dying Light.pc'
    pc.mkdir()
    (pc/dl.GAME).touch()
    scr.unlink()
    outside = root/'outside'
    outside.mkdir()
    alias = prefix/'drive_c/users/other/Documents'
    alias.parent.mkdir()
    alias.symlink_to(outside, target_is_directory=True)
    with patch.dict(os.environ, env, clear=True):
        dl.prepare(player, pc, prefix, True, pc)
        assert scr.read_bytes() == b'Resolution(1920,540)\r\nFullscreen()\r\n'
        assert not list(outside.iterdir())
        with patch.dict(os.environ, PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080'), \
                patch.object(dl, 'bind_copy') as bind:
            dl.prepare(player, pc, prefix, True, pc)
            bind.assert_not_called()
            assert scr.read_bytes() == b'Resolution(960,1080)\r\nFullscreen()\r\n'
    state = player/('session-' + '3'*32 + '.json')
    marker = state.with_suffix('.dl-fit')
    with patch.dict(os.environ, {**env, **pair, 'PARTYDECK_PLAYER_WIDTH':'960',
                                'PARTYDECK_PLAYER_HEIGHT':'1080', 'PARTYDECK_EXIT_STATE':str(state)}, clear=True), \
            patch.object(dl, 'bind_copy') as bind:
        dl.prepare(player, pc, prefix, False, pc)
        initial = video.encode() + b'Fullscreen()\r\nWindowOffset(20,30)\r\nExtraGameFov(12.50)\r\n'
        scr.write_bytes(initial)
        dl.prepare(player, pc, prefix, True, pc, 35, '/usr/wine/TKG-v41/bin/wine')
        assert b'Fullscreen()' in scr.read_bytes() and not marker.exists()
        dl.prepare(player, pc, prefix, False, pc, 35, proton)
        assert scr.read_bytes() == initial.replace(b'12.50', b'35.00') and not marker.exists()
        dl.prepare(player, pc, prefix, True, pc, 35, proton)
        applied = initial.replace(b'1920, 1080', b'960,1080').replace(b'Fullscreen', b'Borderless')
        applied = applied.replace(b'20,30', b'0,0').replace(b'12.50', b'35.00')
        assert scr.read_bytes() == applied and marker.is_file()
        # Both writing strategies used by games must survive another launch.
        scr.write_bytes(applied.replace(b'VSync()', b'ShadowMapSize(2048)'))
        dl.prepare(player, pc, prefix, True, pc, 35, proton)
        assert b'ShadowMapSize(2048)' in scr.read_bytes() and b'VSync()' not in scr.read_bytes()
        tmp = scr.with_suffix('.tmp')
        tmp.write_bytes(scr.read_bytes() + b'TextureQuality("High")\r\n')
        tmp.replace(scr)
        with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT='horizontal',
                        PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540'):
            dl.prepare(player, pc, prefix, True, pc, wine=proton)
        native = initial.replace(b'VSync()', b'ShadowMapSize(2048)') + b'TextureQuality("High")\r\n'
        assert scr.read_bytes() == native.replace(b'1920, 1080', b'1920,540')
        dl.prepare(player, pc, prefix, False, pc)
        assert scr.read_bytes() == native
        assert not scr.with_name('.partydeck-video.json').exists()
        bind.assert_not_called()
        scr.unlink()
        dl.prepare(player, pc, prefix, True, pc, wine=proton)
        assert b'Borderless()' in scr.read_bytes()
        marker.unlink()
    # First launch with only a FOV override. The next session must not
    # inherit an injected FOV when returning to the in-game setting.
    with patch.dict(os.environ, env, clear=True), patch.object(dl, 'bind_copy') as bind:
        scr.unlink()
        dl.prepare(player, pc, prefix, False, pc, 35)
        assert scr.read_bytes() == b'ExtraGameFov(35.00)\r\n'
        dl.prepare(player, pc, prefix, True, pc, 0)
        assert b'Resolution(1920,540)' in scr.read_bytes() and b'ExtraGameFov(0.00)' in scr.read_bytes()
        scr.write_bytes(scr.read_bytes() + b'VSync()\r\n')
        dl.prepare(player, pc, prefix, False, pc)
        assert scr.read_bytes() == b'VSync()\r\n'
        scr.write_bytes(video.encode())
        dl.prepare(player, pc, prefix, False, pc, 10)
        assert scr.read_bytes() == video.encode() + b'ExtraGameFov(10.00)\r\n'
        dl.prepare(player, pc, prefix, False, pc)
        assert scr.read_bytes() == video.encode()
        bind.assert_not_called()
    # Per-seat Documents, including mixed-case paths and redirected Wine users.
    # Reload both seats after the second player saves, then restore the native
    # mode while retaining the quality changes and the in-game FOV.
    seats_video = []
    for seat, quality, codec in (('j1', 'High', 'utf-8-sig'), ('j2', 'Low', 'utf-16')):
        slot = root/seat
        docs = slot/'saves'/'Documents'
        wine_prefix = slot/'prefix'
        alias = wine_prefix/'drive_c/users/steamuser/My Documents'
        alias.parent.mkdir(parents=True)
        alias.symlink_to(docs, target_is_directory=True)
        file = docs/'dyinglight/Out/Settings/VIDEO.SCR'
        file.parent.mkdir(parents=True)
        original = video + 'Fullscreen()\r\nExtraGameFov(5.00)\r\n// qualité\r\n'
        file.write_bytes(original.encode(codec))
        local = dict(env, **pair, PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080')
        local['PARTYDECK_PRIVATE_PLAYER'] = str(slot)
        with patch.dict(os.environ, local, clear=True):
            dl.prepare(slot, pc, wine_prefix, True, pc, wine=proton)
            actual = file.read_bytes().decode(codec)
            assert 'Resolution(960,1080)' in actual and 'Borderless()' in actual
            change = f'TextureQuality("{quality}")\r\nExtraGameFov(18.00)'
            file.write_bytes(actual.replace('ExtraGameFov(5.00)', change).encode(codec))
            seats_video.append((slot, wine_prefix, file, local, codec, change))
    for slot, wine_prefix, file, local, codec, change in seats_video:
        with patch.dict(os.environ, local, clear=True):
            dl.prepare(slot, pc, wine_prefix, True, pc, 35, proton)
            assert change.splitlines()[0] in file.read_bytes().decode(codec)
            assert 'ExtraGameFov(35.00)' in file.read_bytes().decode(codec)
            with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='1'), patch.object(dl.pad, 'mount_mod') as mod:
                dl.prepare(slot, pc, wine_prefix, False, pc)
                mod.assert_not_called()
            assert file.read_bytes() == original.replace('ExtraGameFov(5.00)', change).encode(codec)
            # A redirected snapshot cannot be read, written or used to inject settings.
            sidecar = file.with_name('.partydeck-video.json')
            sidecar.symlink_to(root/dl.CONFIG)
            rejects(dl.prepare, slot, pc, wine_prefix, True, pc)
            assert (root/dl.CONFIG).read_bytes() == source
            sidecar.unlink()
    rom = pc
    native = root/'batocera-wine'
    line = ' (cd "${WINEPOINT}/${WINE_DIR}" && true)\n'
    native.write_text('#!/bin/bash\n' + ''.join(
        name + '() {\n' + line*2 + '}\n' for name in ('play_wine','play_pc','play_squashfs')))
    real_run = subprocess.run
    def simulate_mount(command, check):
        if command[0] == 'bash':
            return real_run(command, check=check)
        assert command[:2] == ['mount', '--bind'] and command[-1] == str(native)
        assert Path(command[2]).read_text().count('partydeck_dying_light.py') == 6
    with patch.dict(os.environ, env, clear=True), patch.object(dl.shutil, 'which', return_value=str(native)), \
            patch.object(subprocess, 'run', side_effect=simulate_mount) as run:
        dl.install_hook(root, player, dict(fit_resolution=False), rom)
        assert ' fit "$PWD"' in (player/'batocera-wine-dying-light').read_text()
        dl.install_hook(root, player, dict(language='de'), rom)
        assert (player/'batocera-wine-dying-light').read_text().count('WINE_CMD=$(') == 6
        with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=''):
            run.reset_mock()
            dl.install_hook(root, player, dl.DEFAULTS, rom)
            run.assert_not_called()
        run.reset_mock()
        os.environ['PARTYDECK_PRIVATE_LAN_IP'] = '192.168.247.12'
        with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='1'):
            dl.install_hook(root, player, dl.DEFAULTS, rom)
            launcher = (player/'batocera-wine-dying-light').read_text()
            assert ' -1 native "$PWD"' in launcher and 'VDESKTOP= &&' not in launcher
            assert 'lan-join.so' not in launcher
        run.reset_mock()
        dl.install_hook(root, player, dl.DEFAULTS, rom)
        assert run.call_count == 2
        assert 'lan-join.so' not in (player/'batocera-wine-dying-light').read_text()
        plugin = root/'plugins/DyingLight/lan-join.so'
        plugin.parent.mkdir(parents=True)
        plugin.touch()
        with patch('partydeck_private_lan.verify_offline'):
            dl.install_hook(root, player, dl.DEFAULTS, rom)
        assert (player/'batocera-wine-dying-light').read_text().count('lan-join.so') == 6
        assert ' fit "$PWD"' in (player/'batocera-wine-dying-light').read_text()
        assert 'VDESKTOP= &&' in (player/'batocera-wine-dying-light').read_text()
        assert (player/'batocera-wine-dying-light').read_text().count('"${WINE}"') == 6
        with patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS='1'):
            dl.install_hook(root, player, dl.DEFAULTS, rom)
            assert ' native "$PWD"' in (player/'batocera-wine-dying-light').read_text()

        del os.environ['PARTYDECK_PRIVATE_LAN_IP']
        run.reset_mock()
        for screen_count in ('1', '3', '4'):
            with patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS=screen_count, PARTYDECK_SESSION_SPLIT='vertical'):
                dl.install_hook(root, player, settings, rom)
                mode = 'native' if screen_count == '1' else 'fit'
                assert f' -1 {mode} "$PWD"' in (player/'batocera-wine-dying-light').read_text()
        run.reset_mock()
        for split, expected, scales in (('horizontal', -20, '130 150 200'), ('vertical', 60, '120 180 170'),
                                        ('horizontal', 0, '130 150 200')):
            with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT=split):
                dl.install_hook(root, player, dict(settings, **{split+'_fov':expected}), rom)
                launcher = (player/'batocera-wine-dying-light').read_text()
                assert launcher.count(f' {scales} {expected} fit "$PWD"') == 6 and 'VDESKTOP= &&' in launcher
        assert run.call_count == 6
        for hmode in dl.DISPLAY_MODES:
            for vmode in dl.DISPLAY_MODES:
                options = dict(settings, horizontal_mode=hmode, vertical_mode=vmode)
                for split, mode, auto, custom in [('horizontal', hmode, '140 160 160 -1', '130 150 200 10'),
                                                  ('vertical', vmode, '140 160 160 45', '120 180 170 35')]:
                    with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT=split):
                        dl.install_hook(root, player, options, rom)
                        launcher = (player/'batocera-wine-dying-light').read_text()
                        args = {'auto': auto, 'custom': custom, 'game': '0 100 100 -1'}[mode]
                        assert launcher.count(f' {args} fit "$PWD"') == 6
                assert options == dict(settings, horizontal_mode=hmode, vertical_mode=vmode)

        # A stale saved choice cannot suppress the compiled bridge, even on a dedicated screen.
        with patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS='1', PARTYDECK_DYING_PAD='virtual-x360'):
            dl.install_hook(root, player, dict(dl.DEFAULTS, dualsense='off'), rom)
            launcher = (player/'batocera-wine-dying-light').read_text()
            assert launcher.count('xinput1_3,xinput1_4=n,b') == 6
            assert str(dl.pad.loader(player)) in launcher and 'version=n,b' not in launcher
            with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='1'):
                run.reset_mock()
                dl.install_hook(root, player, dl.DEFAULTS, rom)
                launcher = (player/'batocera-wine-dying-light').read_text()
                assert 'xinput' not in launcher and str(dl.pad.loader(player)) not in launcher

print('Dying Light: profiles, private identities, split FOV, video settings and launcher hooks verified.')
