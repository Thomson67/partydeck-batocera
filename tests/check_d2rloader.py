"""D2RLoader profile, private launch and passive LAN readiness."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_d2rloader as d2r
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, private_lan_enabled, validate
from partydeck_couch import fields
from partydeck_i18n import set_language

rom = Path('/userdata/roms/windows/Diablo II Resurrected [Reimagined].wsquashfs')
profile = defaults(rom)
assert recipe_for(rom).adapter == profile['adapter'] == d2r.ADAPTER
horizontal = {'legacy_resolution': '640x480', 'fine_zoom': 3, 'automap': 'right',
              'large_font': 'on', 'chat_font': 'medium'}
display_defaults = {'legacy_resolution': 'keep', 'large_font': 'keep', 'chat_font': 'keep', 'ultrawide_hud': 'full',
                    'horizontal': horizontal,
                    'fine_zoom': 0, 'automap': 'keep', 'text_scale': 0,
                    'hud_mode': 'auto', 'display_reset': '', 'music_j1_only': True, 'hudScale': 120, 'potionScale': 110,
                    'promptScale': 125, 'hudBottomGap': 6, 'panelScale': 108,
                    'menuTextFit': 'adjusted', 'menuLayout': 'wide', 'resolution_scale': 'keep', 'anti_aliasing': 'keep',
                    'graphics_preset': 'keep', 'dynamic_resolution': 'keep', 'vsync': 'keep',
                    'text_locale': 'keep', 'audio_locale': 'keep'}
assert validate(profile, rom)[d2r.ADAPTER] == {'automatic': True, **display_defaults}
assert d2r.validate({'automatic': False}) == {'automatic': False, **display_defaults}
assert d2r.validate({'fine_zoom': 4, 'zoom_key': 'Z'}) == d2r.defaults() | {
    'fine_zoom': 4, 'horizontal': horizontal | {'fine_zoom': 4}}
legacy = d2r.defaults()
legacy.pop('horizontal')
assert d2r.validate(legacy | horizontal) == d2r.defaults()
assert d2r.validate(legacy | horizontal | {'horizontal_ultrawide': False}) == d2r.defaults()
old_horizontal = horizontal | {'legacy_resolution': '800x600'}
assert d2r.validate(legacy | old_horizontal) == d2r.defaults() | {'horizontal': old_horizontal}
assert d2r.validate({'horizontal': old_horizontal}) == d2r.defaults() | {'horizontal': old_horizontal}
assert d2r.validate(legacy | {'horizontal_ultrawide': False, 'ultrawide_hud': 'keep'}) == d2r.defaults()
assert d2r.validate(legacy | {'horizontal_ultrawide': True, 'ultrawide_hud': 'keep'}) == d2r.defaults()
assert d2r.validate(legacy | {'ultrawide_hud': 'centered'})['ultrawide_hud'] == 'centered'
disabled = d2r.defaults() | {'horizontal_ultrawide': False, 'ultrawide_hud': 'keep'}
assert d2r.validate(disabled) == d2r.defaults() | {'ultrawide_hud': 'keep'}
custom = d2r.validate(legacy | {'automap': 'left', 'horizontal_ultrawide': False, 'large_font': 'off'})
assert custom['horizontal']['automap'] == 'left' and custom['horizontal']['large_font'] == 'off'
assert 'horizontal_ultrawide' not in custom and d2r.validate(custom) == custom
assert d2r.validate(d2r.restore_display_defaults(custom))['horizontal'] == d2r.HORIZONTAL_STOCK
for bad in (None, {}, horizontal | {'automap': 'bad'}, horizontal | {'fine_zoom': True}, horizontal | {'vsync': 'off'}):
    try:
        d2r.validate({'horizontal': bad})
        raise AssertionError('Invalid horizontal options accepted')
    except ValueError:
        pass
assert d2r.validate({'anti_aliasing': 'smaa_t2x'})['anti_aliasing'] == 'taa'
for key, value in (('resolution_scale', '0'), ('anti_aliasing', 'unknown'), ('vsync', True), ('audio_locale', 'unknown')):
    try:
        d2r.validate({key: value})
    except ValueError:
        pass
    else:
        raise AssertionError(f'invalid {key} accepted')
assert private_lan_enabled(profile, 2) and private_lan_enabled(profile, 4)
assert not private_lan_enabled(profile, 1)
assert not d2r.matches(Path('Diablo II.wine'))
for lang, label, music, text, voice in (
        ('fr', 'Hébergement et jonction LAN automatiques', 'Musique uniquement pour J1', 'Langue des textes', 'Langue des voix'),
        ('en', 'Automatic LAN hosting and joining', 'Music on player 1 only', 'Text language', 'Voice language')):
    set_language(lang)
    assert fields(1, d2r.ADAPTER) == [('d2rloader.automatic', label, [True, False]),
                                     ('d2rloader.music_j1_only', music, [True, False]),
                                     ('d2rloader.text_locale', text, list(d2r.LANGUAGES)),
                                     ('d2rloader.audio_locale', voice, list(d2r.LANGUAGES))]
for players, horizontal, size, mode in ((1, True, 100, 'stock'), (2, False, 100, 'stock'),
                                        (2, True, 125, 'custom'), (3, False, 125, 'custom'),
                                        (4, True, 125, 'custom')):
    resolved = d2r.resolve_hud(d2r.defaults() | {'text_scale': 85, 'panelScale': 110}, players, horizontal)
    assert resolved['text_scale'] == size and resolved['hud_mode'] == mode
    assert resolved['panelScale'] == (108 if mode == 'custom' else 100)
for preset, size, bar in (('small', 110, 100), ('medium', 115, 110),
                           ('large', 125, 120), ('extra_large', 135, 130)):
    resolved = d2r.resolve_hud(d2r.validate({'hud_mode': preset}), 2, False)
    assert (resolved['text_scale'], resolved['hudScale'], resolved['hud_mode']) == (size, bar, 'custom')
    assert all(resolved[key] in choices for key, choices in d2r.HUD_VALUES.items())
assert d2r.validate({'text_scale': 100})['text_scale'] == 0
assert d2r.validate({'hud_mode': 'auto', 'text_scale': 100})['text_scale'] == 100
assert d2r.resolve_hud(d2r.validate({'hud_mode': 'original', 'text_scale': 90}), 4, True)['text_scale'] == 90
assert d2r.resolve_hud(d2r.validate({'hud_mode': 'custom'}), 2, False)['hud_mode'] == 'custom'
assert d2r.ultrawide_mode(1920, 540) == (2560, 720)
assert d2r.ultrawide_mode(2560, 720) == (2560, 720)
assert d2r.ultrawide_mode(3440, 720) == (2560, 720)
assert d2r.ultrawide_mode(960, 540) is None

with TemporaryDirectory() as tmp:
    base = Path(tmp)
    player = base / 'j2'
    prefix = player / 'prefix'
    pc = base / 'Diablo II Resurrected.pc'
    plugin = base / d2r.PLUGIN
    plugin.write_bytes(b'bridge')
    dll = b'official fixture'
    host = b'loader executable fixture'
    retail = b'retail game executable fixture'
    archive = base / 'ultrawide.zip'
    with ZipFile(archive, 'w') as package:
        package.writestr('d2rloader/plugins/Ultrawide.dll', b'wide plugin')
        package.writestr('d2rloader/data/hd/tc22sh/terrain.bin', b'wide shader')
        package.writestr('unexpected.txt', b'other data')
    exported = base / 'private-saves'
    player_saves = exported / 'Diablo II Resurrected'
    mod_saves = player_saves / 'mods' / 'Reimagined'
    mod_saves.mkdir(parents=True)
    user = prefix / 'drive_c/users/steamuser'
    user.mkdir(parents=True)
    (user / 'Saved Games').symlink_to(exported, target_is_directory=True)
    native_settings = player_saves / 'Settings.json'
    mod_settings = mod_saves / 'settings.json'
    for target in (native_settings, mod_settings):
        target.write_text(json.dumps({'Resolution Scale': 75, 'Game Resolution': 1, 'Low Vision Mode': 0}))
    display = {'legacy_resolution': '640x480', 'large_font': 'on', 'chat_font': 'extra_large', 'ultrawide_hud': 'full'}
    with patch.object(d2r, 'WINDOWS_SAVES', exported):
        assert d2r.prepare(prefix, prefix, player, plugin, False, rom, display=display, lan=False) is None
        for target in (native_settings, mod_settings):
            assert json.loads(target.read_text()) == {
                'Resolution Scale': 75, 'Game Resolution': 0, 'Low Vision Mode': 1, 'Chat Font Size': 3,
            }
        for mode, value in (('left', 1), ('right', 2), ('full', 0)):
            d2r.prepare(prefix, prefix, player, plugin, False, rom, display={'automap': mode}, lan=False)
            for target in (native_settings, mod_settings):
                assert json.loads(target.read_text()) == {
                    'Resolution Scale': 75, 'Game Resolution': 0, 'Low Vision Mode': 1,
                    'Chat Font Size': 3, 'AutoMapMode': value,
                }
        before = native_settings.read_bytes()
        d2r.prepare(prefix, prefix, player, plugin, False, rom, lan=False)
        assert native_settings.read_bytes() == before
        # A horizontal game may run twice before returning to the same player's
        # fullscreen, vertical or grid save. Restore absent and existing keys.
        original_settings = {'Framerate Target': 60, 'Game Resolution': 1, 'AutoMapMode': 1}
        for count, horizontal_split in ((1, False), (2, False), (3, True), (4, True)):
            for target in (native_settings, mod_settings):
                target.write_text(json.dumps(original_settings))
            for _ in range(2):
                d2r.prepare(prefix, prefix, player, plugin, False, rom, lan=False, players=2, horizontal=True)
                for target in (native_settings, mod_settings):
                    assert json.loads(target.read_bytes()) == original_settings | {
                        'Game Resolution': 0, 'AutoMapMode': 2, 'Low Vision Mode': 1, 'Chat Font Size': 1}
            edited = json.loads(mod_settings.read_bytes()) | {'Chat Font Size': 3, 'Framerate Target': 120}
            mod_settings.write_text(json.dumps(edited))
            with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_SCREEN_PLAYERS=str(count)):
                d2r.prepare(prefix, prefix, player, plugin, False, rom, lan=False,
                            players=count, horizontal=horizontal_split)
            assert json.loads(native_settings.read_bytes()) == original_settings
            assert json.loads(mod_settings.read_bytes()) == original_settings | {'Chat Font Size': 3, 'Framerate Target': 120}
            assert not native_settings.with_name(d2r.HORIZONTAL_BACKUP).exists()
            assert not mod_settings.with_name(d2r.HORIZONTAL_BACKUP).exists()
        native_settings.write_bytes(before)
        originals = {native_settings: json.loads(before) | {d2r.MUSIC_VOLUME: 36, 'Sound Volume': 72},
                     mod_settings: json.loads(mod_settings.read_bytes())}
        for target, settings_data in originals.items():
            target.write_text(json.dumps(settings_data))
        for _ in range(2):
            d2r.configure_display(prefix, player, d2r.defaults(), (prefix, player), mute_music=True)
            for target, settings_data in originals.items():
                assert json.loads(target.read_bytes()) == settings_data | {d2r.MUSIC_VOLUME: 0}
        d2r.configure_display(prefix, player, d2r.defaults(), (prefix, player), mute_music=False)
        for target, settings_data in originals.items():
            assert json.loads(target.read_bytes()) == settings_data
            assert not target.with_name(d2r.MUSIC_BACKUP).exists()
        reset = d2r.restore_display_defaults(d2r.validate(display))
        for key in d2r.DISPLAY_CHOICES:
            assert reset[key] == 'keep'
        assert d2r.resolve_hud(reset, 4, True)['text_scale'] == 100 and reset['hud_mode'] == 'stock'
        d2r.prepare(prefix, prefix, player, plugin, False, rom, display=reset, lan=False)
        for target, settings_data in originals.items():
            unchanged = {key: value for key, value in settings_data.items()
                         if key not in {setting for setting, _ in d2r.DISPLAY_VALUES.values()}}
            assert json.loads(target.read_bytes()) == unchanged
            target.write_text(json.dumps(unchanged | {'Game Resolution': 1}))
        d2r.prepare(prefix, prefix, player, plugin, False, rom, display=reset, lan=False)
        for target in originals:
            assert json.loads(target.read_bytes())['Game Resolution'] == 1
        d2r.prepare(prefix, prefix, player, plugin, False, rom,
                    display=d2r.restore_display_defaults(reset), lan=False)
        for target in originals:
            assert 'Game Resolution' not in json.loads(target.read_bytes())
        fresh_mod = player_saves / 'mods' / 'New Mod' / 'Settings.json'
        graphics = {'graphics_preset': 'low', 'resolution_scale': '75', 'anti_aliasing': 'smaa',
                    'dynamic_resolution': 'on', 'vsync': 'off'}
        for target in originals:
            target.write_text(json.dumps({'Framerate Target': 60, 'Game Resolution': 1}))
        d2r.prepare(prefix, prefix, player, plugin, False, rom, display=graphics, lan=False,
                    wine_command='D2R.exe -mod "New Mod" -w')
        for target in (*originals, fresh_mod):
            settings = json.loads(target.read_bytes())
            assert {key: settings[key] for key in (
                'Graphic Presets', 'Resolution Scale', 'Anti Aliasing', 'Dynamic Resolution Scaling', 'VSync',
                'Texture Quality', 'Shadow Quality', 'Ambient Occlusion Quality',
            )} == {'Graphic Presets': 0, 'Resolution Scale': 75, 'Anti Aliasing': 2,
                   'Dynamic Resolution Scaling': 1, 'VSync': 0,
                   'Texture Quality': 2, 'Shadow Quality': 1, 'Ambient Occlusion Quality': 1}
            if target != fresh_mod:
                assert settings['Framerate Target'] == 60 and settings['Game Resolution'] == 1
        d2r.prepare(prefix, prefix, player, plugin, False, rom,
                    display={'graphics_preset': 'very_high', 'dynamic_resolution': 'off', 'vsync': 'on'}, lan=False)
        updated = json.loads(native_settings.read_bytes())
        assert updated['Graphic Presets'] == 3 and updated['Texture Quality'] == 4 and updated['Shadow Quality'] == 4
        assert updated['Anti Aliasing'] == 2 and updated['VSync'] == 1 and updated['Dynamic Resolution Scaling'] == 0
        assert updated['Resolution Scale'] == 75
        d2r.prepare(prefix, prefix, player, plugin, False, rom, display={'anti_aliasing': 'taa'}, lan=False)
        assert json.loads(native_settings.read_bytes())['Anti Aliasing'] == 3
        d2r.prepare(prefix, prefix, player, plugin, False, rom,
                    display=d2r.restore_display_defaults(d2r.validate(graphics)), lan=False)
        assert json.loads(native_settings.read_bytes()) == {'Framerate Target': 60}
    for entry, original, game in (
        ('play_wine', rom.with_suffix('.wine'), prefix / 'drive_c' / 'game'),
        ('play_pc', pc, pc),
        ('play_squashfs', rom, prefix / 'drive_c' / 'squashfs-game'),
    ):
        game.mkdir(parents=True, exist_ok=True)
        (game / 'D2R.exe').write_bytes(retail)
        (game / 'D2RLoader.exe').write_bytes(host)
        (game / 'D2RCore.dll').write_bytes(dll)
        loader = game / 'd2rloader'
        config = loader / 'config' / 'd2rloader.toml'
        state = loader / 'data' / 'state.json'
        config.parent.mkdir(parents=True, exist_ok=True)
        state.parent.mkdir(parents=True, exist_ok=True)
        config.write_text('[d2rloader]\ndefault_mod = "Reimagined"\nskip_title_screen = false\n'
                          '[d2rloader.advanced]\ngame_port = 4555\n')
        state.write_text(json.dumps({'version': 1, 'tutorialSeen': True,
                                     'multiplayer': {'maxPlayers': 2, 'difficulty': 'nightmare'}}))
        with patch.object(d2r, 'CORE_131', hashlib.sha256(dll).hexdigest()), patch.dict(
            os.environ, PARTYDECK_D2R_HOST='192.168.247.11', PARTYDECK_SESSION_PLAYERS='3',
        ):
            assert d2r.prepare(game, prefix, player, plugin, True, original) == 'D2RLoader.exe'
        cfg = tomllib.loads(config.read_text())['d2rloader']
        assert cfg == {'default_mod': 'Reimagined', 'skip_title_screen': True,
                       'show_tcpip_button': True, 'check_for_updates': False,
                       'advanced': {'game_port': 4000, 'automatic_port_mapping': False, 'hosting_check': False}}
        config_before = config.read_bytes()
        vanilla = 'D2R.exe -w'
        assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False, wine_command=vanilla) is None
        package = game / 'mods/D2RMM/D2RMM.mpq'
        layouts = package / 'data/global/ui/layouts'
        (layouts / 'controller').mkdir(parents=True, exist_ok=True)
        layout = layouts / '_profilelv.json'
        controller = layouts / 'controller/_profilelv.json'
        interface = {'TooltipFontSize': 54, 'items': [{'pointSize': 31, 'width': 300},
                                                     {'pointSize': '$TooltipFontSize', 'ChatFontSizeLarge': 39}]}
        for path in (layout, controller):
            path.write_text(json.dumps(interface))
        with patch.object(d2r.subprocess, 'run') as mount:
            for scale, size in ((115, 62), (85, 46)):
                view = base / f'text-{entry}-{scale}'
                view.mkdir()
                with patch.object(d2r, 'mkdtemp', return_value=str(view)):
                    assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                                       wine_command=vanilla, display={'hud_mode': 'custom', 'text_scale': scale}
                                       ) == 'D2RLoader.exe -w -mod D2RMM'
                for path in (layout, controller):
                    mounted = view / path.relative_to(layouts)
                    adjusted = json.loads(mounted.read_text())
                    assert adjusted['TooltipFontSize'] == size
                    assert adjusted['items'][0] == {'pointSize': 36 if scale == 115 else 26, 'width': 300}
                    assert adjusted['items'][1]['pointSize'] == '$TooltipFontSize'
                    assert json.loads(path.read_text()) == interface
                assert [call.args[0] for call in mount.call_args_list] == [
                    ['mount', '--bind', str(view / path.relative_to(layouts)), str(path)]
                    for path in (layout, controller)
                ]
                mount.reset_mock()
            with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_SCREEN_PLAYERS='1'):
                custom = {'hud_mode': 'custom', 'text_scale': 115, 'fine_zoom': 4}
                assert d2r.prepare(game, prefix, player, plugin, False, original, players=1,
                                   lan=False, wine_command=vanilla, display=custom) == 'D2RLoader.exe -w -mod D2RMM'
                assert custom == {'hud_mode': 'custom', 'text_scale': 115, 'fine_zoom': 4}
                mount.assert_not_called()
            assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                               wine_command='D2RLoader.exe -mod Reimagined -w',
                               display={'hud_mode': 'stock'}) == 'D2RLoader.exe -mod D2RMM -w'
            mount.assert_not_called()
            assert tomllib.loads(config.read_text())['d2rloader'] == cfg | {'default_mod': 'D2RMM'}
            parked = package.with_suffix('.disabled')
            package.rename(parked)
            assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                               wine_command='D2RLoader.exe -w') is None
            assert tomllib.loads(config.read_text())['d2rloader'] == cfg
            assert not (config.parent / d2r.D2RMM_BACKUP).exists()
            config.write_bytes(config_before)
        data = json.loads(state.read_text())
        assert data['tutorialSeen']
        assert data['multiplayer'] == {'maxPlayers': 4, 'difficulty': 'nightmare', 'lanOnly': True,
                                       'unlisted': False, 'password': '', 'directJoinAddress': '192.168.247.11'}
        assert (loader / 'plugins' / d2r.PLUGIN).read_bytes() == b'bridge'
        config.unlink()
        assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                           wine_command=vanilla) is None
        assert not config.exists()
        assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                           wine_command='D2RLoader.exe -w') is None
        assert tomllib.loads(config.read_text()) == {'d2rloader': {'skip_title_screen': True}}
        config.write_text('[d2rloader]\naudio_locale = "deDE" # existing audio\n[d2rloader.advanced]\ngame_port = 4050\n')
        assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False, wine_command=vanilla,
                           display={'text_locale': 'frFR'}) == 'D2RLoader.exe -w'
        locale_cfg = tomllib.loads(config.read_text())['d2rloader']
        assert locale_cfg['text_locale'] == 'frFR' and locale_cfg['audio_locale'] == 'deDE'
        assert locale_cfg['advanced']['game_port'] == 4050
        assert '# existing audio' in config.read_text()
        assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False, wine_command='D2RLoader.exe',
                           display={'text_locale': 'default', 'audio_locale': 'enUS'}) is None
        locale_cfg = tomllib.loads(config.read_text())['d2rloader']
        assert locale_cfg['text_locale'] == '' and locale_cfg['audio_locale'] == 'enUS'
        config.unlink()
        parked.rename(package)
        for _ in range(2):
            assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                               wine_command=vanilla) == 'D2RLoader.exe -w -mod D2RMM'
            assert tomllib.loads(config.read_text()) == {
                'd2rloader': {'default_mod': 'D2RMM', 'skip_title_screen': True},
            }
        config.unlink()
        for _ in range(2):
            assert d2r.prepare(game, prefix, player, plugin, False, original,
                               wine_command=vanilla) == 'D2RLoader.exe -mod D2RMM'
            assert tomllib.loads(config.read_text())['d2rloader'] == cfg | {'default_mod': 'D2RMM'}
        package.rename(parked)
        assert d2r.prepare(game, prefix, player, plugin, False, original, lan=False,
                           wine_command=vanilla) is None
        assert tomllib.loads(config.read_text())['d2rloader'] == cfg | {'default_mod': ''}
        assert not (config.parent / d2r.D2RMM_BACKUP).exists()
        config.write_text('[d2rloader]\ndefault_mod = "Reimagined"\n')
        assert d2r.prepare(game, prefix, player, plugin, False, original) == 'D2RLoader.exe'
        assert tomllib.loads(config.read_text())['d2rloader'] == cfg
        config.write_bytes(config_before)
        before = state.read_bytes()
        assert d2r.prepare(game, prefix, player, plugin, True, original) == 'D2RLoader.exe'
        assert not (loader / 'plugins' / d2r.PLUGIN).exists()
        assert state.read_bytes() == before
        with patch.object(d2r, 'CORE_131', hashlib.sha256(dll).hexdigest()):
            d2r.prepare(game, prefix, player, plugin, False, original, display={'fine_zoom': 4})
            assert (loader / 'plugins' / d2r.PLUGIN).read_bytes() == b'bridge'
            assert state.read_bytes() == before  # Zoom alone does not request LAN automation.
            d2r.prepare(game, prefix, player, plugin, False, original)
            assert not (loader / 'plugins' / d2r.PLUGIN).exists()

        wide_dll = loader / 'plugins' / d2r.ULTRAWIDE_PLUGIN
        assert d2r.prepare(game, prefix, player, plugin, False, original, ultrawide=archive) == 'D2RLoader.exe'
        assert not wide_dll.exists()
        view = base / f'ultrawide-{entry}'
        view.mkdir()
        other_plugin = wide_dll.with_name('Other.dll')
        other_plugin.write_bytes(b'user plugin')
        with (patch.object(d2r, 'CORE_131', hashlib.sha256(dll).hexdigest()),
              patch.object(d2r, 'ULTRAWIDE_LOADER', hashlib.sha256(host).hexdigest()),
              patch.object(d2r, 'mkdtemp', return_value=str(view)),
              patch.object(d2r.subprocess, 'run') as mount):
            assert d2r.prepare(game, prefix, player, plugin, False, original, ultrawide=archive) == 'D2RLoader.exe'
            assert not wide_dll.exists()
            assert (view / d2r.ULTRAWIDE_PLUGIN).read_bytes() == b'wide plugin'
            assert [call.args[0] for call in mount.call_args_list] == [
                ['mount', '--bind', str(other_plugin), str(view / other_plugin.name)],
                ['mount', '--rbind', str(view), str(wide_dll.parent)],
            ]
            assert (loader / 'data/hd/tc22sh/terrain.bin').read_bytes() == b'wide shader'
            wide_cfg = tomllib.loads((loader / 'config/ultrawide.toml').read_text())['ultrawide']
            assert wide_cfg == {'enable_monster_pop_in_fix': False, 'enable_monster_ai_range': False}
            assert not (game / 'unexpected.txt').exists() and (game / 'D2R.exe').read_bytes() == retail
            assert (game / 'D2RLoader.exe').read_bytes() == host
            wide_dll.write_bytes(b'user ultrawide')
            mount.reset_mock()
            wide_config = loader / 'config/ultrawide.toml'
            wide_config.write_text('[ultrawide]\nhud_mode = "centered"\nenable_corner_minimap = false\n')
            wide_values = {'hud_mode': 'stock', 'ultrawide_hud': 'full'}
            d2r.prepare(game, prefix, player, plugin, False, original, players=2, horizontal=False,
                        display=wide_values)
            mount.assert_not_called()
            d2r.prepare(game, prefix, player, plugin, False, original, players=2, horizontal=True,
                        display=wide_values)
            assert wide_dll.read_bytes() == b'user ultrawide'
            assert tomllib.loads(wide_config.read_text())['ultrawide'] == {
                'hud_mode': 'centered', 'enable_corner_minimap': False,
            }
            assert tomllib.loads((view / wide_config.name).read_text())['ultrawide']['hud_mode'] == 'full'
            mount.assert_called_once_with(['mount', '--bind', str(view / wide_config.name), str(wide_config)], check=True)
        d2r.prepare(game, prefix, player, plugin, False, original)
        assert wide_dll.read_bytes() == b'user ultrawide' and other_plugin.read_bytes() == b'user plugin'
        wide_dll.unlink()
        other_plugin.unlink()
        wide_config.unlink()

        launcher = base / 'launcher.sh'
        shell = ''
        for function in ('play_wine', 'play_pc', 'play_squashfs'):
            mount = 'GAMENAME' if function == 'play_pc' else 'WINEPOINT'
            shell += f'{function}() {{\n    if [[ -n "$USE_LANGUAGE" ]]; then\n'
            shell += f'        (cd "${{{mount}}}/${{WINE_DIR}}" && printf "%s\\n" ${{WINE_CMD}})\n    else\n'
            shell += f'        (cd "${{{mount}}}/${{WINE_DIR}}" && printf "%s\\n" ${{WINE_CMD}})\n    fi\n}}\n'
        launcher.write_text(d2r.instrument_native(shell, ['prepare'])
                            + 'prepare() { case "$3" in D2R.exe) printf "%s\\n" D2RLoader.exe;; esac; }\n"$1"\n')
        env = dict(os.environ, WINEPOINT=str(prefix), GAMENAME=str(pc),
                   WINE_DIR='' if entry == 'play_pc' else str(game.relative_to(prefix)))
        assert subprocess.check_output(['bash', str(launcher), entry], env=env | {'WINE_CMD': 'D2R.exe'}, text=True).splitlines() == ['D2RLoader.exe']
        assert subprocess.check_output(['bash', str(launcher), entry], env=env | {
            'WINE_CMD': 'D2RLoader.exe -mod Reimagined', 'USE_LANGUAGE': '1',
        }, text=True).splitlines() == ['D2RLoader.exe', '-mod', 'Reimagined']
        launcher.write_text(d2r.instrument_native(shell, ['prepare'])
                            + 'prepare() { [[ "$2" == "$WINEPOINT" ]]; }\n"$1"\n')
        assert subprocess.check_output(['bash', str(launcher), entry], env=env | {'WINE_CMD': 'D2R.exe -direct'},
                                       text=True).splitlines() == ['D2R.exe', '-direct']

    ready_dir = d2r.readiness_dir(player, 'f' * 32)
    ready_dir.mkdir()
    marker = ready_dir / 'ready'
    proc = base / 'proc'
    tables = proc / '508' / 'net'
    tables.mkdir(parents=True)
    listening = 'header\n  0: 00000000:0FA0 00000000:0000 0A 00000000:00000000\n'
    (tables / 'tcp').write_text(listening)
    d2r.sync_readiness(marker, 508, proc)
    assert marker.is_file()
    (tables / 'tcp').write_text(listening.replace(' 0A ', ' 01 '))
    d2r.sync_readiness(marker, 508, proc)
    assert not marker.exists()
    (tables / 'tcp6').write_text(listening)
    d2r.sync_readiness(marker, 508, proc)
    assert marker.is_file()

with TemporaryDirectory() as tmp:
    base = Path(tmp)
    game = base / 'game'
    ui = game / 'mods/D2RMM/D2RMM.mpq/data/global/ui'
    layouts = ui / 'layouts'
    (layouts / 'controller').mkdir(parents=True)
    game_files = tuple(game / name for name in ('D2RLoader.exe', 'D2RCore.dll', 'D2R.exe'))
    for file in game_files:
        file.touch()
    menu = 'controller/skillstreepanelhd.json'
    extra = 'controller/settingspanelhd.json'
    (layouts / menu).write_text('{"before":true}')
    (layouts / '_profilehd.json').write_text('{"pointSize":24}')
    manifest = {'version': 1, 'original': {menu: 0, extra: None},
                'payloads': [{'base': True}, {'selected': True}, {'new': True}],
                'sections': {'hud': {'120,110,125,6': {}},
                             'menus': {'108,adjusted,wide': {menu: 1, extra: 2},
                                       '108,original,original': {}}}}
    path = ui / d2r.HUD_MANIFEST
    path.write_text(json.dumps(manifest))
    view = base / 'layout-view'
    view.mkdir()
    settings = game / 'd2rloader.toml'
    with (patch.object(d2r, 'mkdtemp', return_value=str(view)),
          patch.object(d2r.subprocess, 'run') as mount,
          patch.object(d2r, 'mount_text_layouts', return_value=1) as fonts):
        options = d2r.resolve_hud(d2r.defaults(), 4, False)
        result = d2r.configure_d2rmm(d2r.child, base / 'j1', options, game_files, settings,
                                     'D2RLoader.exe')
        assert result == 'D2RLoader.exe -mod D2RMM'
        assert tomllib.loads(settings.read_text())['d2rloader']['default_mod'] == 'D2RMM'
        mount.assert_called_once_with(['mount', '--bind', str(view), str(layouts)], check=True)
        assert json.loads((view / menu).read_bytes()) == {'selected': True}
        assert json.loads((view / extra).read_bytes()) == {'new': True}
        assert json.loads((view / '_profilehd.json').read_bytes()) == {'pointSize': 24}
        assert json.loads((layouts / menu).read_bytes()) == {'before': True}
        assert not (layouts / extra).exists()
        assert fonts.call_args.args[-1] == 125
        assert d2r.hud_layouts(manifest, options | {'menuTextFit': 'original', 'menuLayout': 'original'}) == {
            menu: {'base': True}, extra: None,
        }

        mount.reset_mock()
        fonts.reset_mock()
        settings.write_text('[d2rloader]\ndefault_mod = "Reimagined"\n')
        assert d2r.configure_d2rmm(d2r.child, base / 'j1', options, game_files, settings,
                                   'D2RLoader.exe') == 'D2RLoader.exe -mod D2RMM'
        assert json.loads((view / menu).read_bytes()) == {'selected': True}
        mount.assert_called_once()
        fonts.assert_called_once()
        mount.reset_mock()
        fonts.reset_mock()

        reset = d2r.restore_display_defaults(options)
        assert d2r.configure_d2rmm(d2r.child, base / 'j1', reset, game_files, settings,
                                   'D2RLoader.exe') == 'D2RLoader.exe -mod D2RMM'
        assert json.loads((view / menu).read_bytes()) == {'base': True}
        assert not (view / extra).exists()
        assert json.loads((layouts / menu).read_bytes()) == {'before': True}
        mount.assert_called_once()
        fonts.assert_not_called()

print('D2RLoader: profile, private launcher configuration, and passive readiness verified.')
