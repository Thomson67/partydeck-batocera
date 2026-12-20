"""Experimental MW LAN configuration, isolation, CLI outcome and FR/EN UI."""
import os
os.environ['SDL_VIDEODRIVER']='dummy';os.environ['PARTYDECK_LANGUAGE']='fr'
import hashlib
import io
import json
import sys,tempfile,subprocess
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_nfsmw as mw
from partydeck_profiles import defaults, save_profile, read_profile, profile_path, private_lan_enabled
from partydeck_catalog import recipe_for
from partydeck_couch import App,fields,choose_nfsmw_mode
from partydeck_i18n import set_language
from partydeck_controls import MostWantedLAN, MostWantedLanMenu, MW_NAME_ENTRY, MW_SERVER_SELECT, most_wanted_screen

assert mw.matches(Path('Need for Speed Most Wanted 2005.wsquashfs'))
assert not mw.matches(Path('Need for Speed Most Wanted 2012.wsquashfs'))
assert not mw.matches(Path('Need for Speed Underground 2.wine'))
assert mw.address('192.168.247.11') == '192.168.247.11'
for ip in (None, 'auto', '0.0.0.0', '127.0.0.1', '255.255.255.255', '224.0.0.1', '192.168.1.2:9900'):
    try:
        mw.address(ip)
    except ValueError:
        pass
    else:
        raise AssertionError(ip)
for value in ('lan', 'together', 'lan-together'):
    migrated = mw.validate(dict(mode=value, private_lan=False, host='auto', start_delay=30, throttle=10,
                                together_asi_loader='recommended', together_perf='on'))
    assert migrated == mw.defaults() | {'throttle': 10}
assert mw.defaults()['auto_lan'] is True
assert mw.defaults()['multiplayer'] == 'ask'
with patch('partydeck_couch.choose_session_screen', return_value=None) as prompt:
    for mode in mw.SESSIONS:
        assert choose_nfsmw_mode(mw.validate({'multiplayer': mode}), 3) == mode
    for total in (5, 6, 7, 8):
        assert choose_nfsmw_mode(mw.defaults(), total) == 'together'
    prompt.assert_not_called()
    assert choose_nfsmw_mode(mw.defaults(), 3) is None
    assert tuple(prompt.call_args.args[1]['labels']) == mw.SESSIONS
    assert prompt.call_args.args[3] == 'lan'
assert mw.validate({})['anti_aliasing'] == 'keep'
assert mw.video_settings(mw.validate({})) == {'g_VisualTreatment': 0}
for preset in mw.PRESETS:
    for sync in ('keep', 'on', 'off'):
        for treatment in ('keep', 'on', 'off'):
            options = mw.validate(dict(preset=preset, vsync=sync, visual_treatment=treatment))
            values = mw.video_settings(options)
            for aa, level in [('keep', None), ('off', 0), ('smaa', 0), ('fsaa1', 1), ('fsaa2', 2), ('fsaa3', 3)]:
                configured = mw.video_settings(mw.validate(dict(options, anti_aliasing=aa)))
                assert configured.pop('g_FSAALevel', None) == level and configured == values
            for key, setting in [('g_VSyncOn', sync), ('g_VisualTreatment', treatment)]:
                assert values.pop(key, None) == {'keep': None, 'off': 0, 'on': 1}[setting]
            assert set(values) == (set() if preset == 'keep' else set(mw.PRESET_LEVELS))
            assert values.get('g_PerformanceLevel') == dict(keep=None, low=1, medium=3, high=4, max=5)[preset]
            assert values.get('g_WorldLodLevel') == dict(keep=None, low=0, medium=1, high=2, max=3)[preset]
for invalid in (dict(multiplayer='both'), dict(together_skip_prologue=True), dict(unlock_content='yes'), dict(auto_lan=1),
                dict(preset='bad'), dict(vsync=1), dict(visual_treatment=False),
                dict(anti_aliasing='fsaa4'), dict(anti_aliasing=2), dict(anti_aliasing=[]),
                dict(language='unknown'), dict(language=[])):
    try:
        mw.validate(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError(invalid)

# Follow the observed PC LAN screens and only send input to the active stage.
host, guest = MostWantedLanMenu(True), MostWantedLanMenu(False)
assert host.action('Dialog.fng', False, False, 0) is None
assert host.action(MW_SERVER_SELECT, False, False, 1) is None
assert host.action(MW_SERVER_SELECT, False, False, 6) is None
assert host.action(MW_NAME_ENTRY, False, False, 7) is None
assert host.action(MW_NAME_ENTRY, True, False, 8) == 'name'
assert host.action(MW_NAME_ENTRY, True, False, 9) is None
assert host.action(MW_SERVER_SELECT, False, False, 10) is None
host.action('MainMenu.fng', False, False, 11)
assert host.action(MW_SERVER_SELECT, False, False, 12) is None
assert host.action(MW_SERVER_SELECT, False, False, 19.4) is None
assert host.action(MW_SERVER_SELECT, False, False, 19.5) == '1'
assert host.action(MW_SERVER_SELECT, False, False, 20) is None
assert host.action(MW_NAME_ENTRY, True, False, 21) == 'name'
assert guest.action(MW_SERVER_SELECT, False, False, 1) is None
assert guest.action(MW_SERVER_SELECT, False, True, 2) is None
assert guest.action(MW_SERVER_SELECT, False, True, 3) == 'Return'
assert guest.action(MW_SERVER_SELECT, False, True, 4) is None
assert guest.action(MW_SERVER_SELECT, False, False, 5) is None
assert guest.action(MW_NAME_ENTRY, True, True, 6) == 'name'
assert guest.action('UI_OLISPConnect.fng', False, True, 7) is None
assert guest.action('OL_MAIN.fng', False, True, 8) is None

memory = {0x40003c: 0x80, 0x4000a8: 0x3c4040, 0x925e90: 3,
          0x91cadc: 0x1000000, 0x1000000: 0x1001000, 0x10010e4: 0x1002000,
          0x1002008: 0x1003000, 0x1003020: 1, 0x100300c: 0x1004000, 0x91d8c4: 0x1005000}

def read_screen(address, size):
    if address == 0x1004000:
        return MW_NAME_ENTRY.encode('ascii') + b'\0'
    return memory.get(address, 0).to_bytes(4, 'little')[:size]

assert most_wanted_screen(read_screen) == (MW_NAME_ENTRY, True)
memory[0x925e90] = 6
assert most_wanted_screen(read_screen) == (None, False)

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    base = root / 'system'
    base.mkdir()
    rom = root / 'Most Wanted 2005.wsquashfs'
    rom.write_bytes(b'SOLO')
    profile = defaults(rom)
    assert profile['adapter'] == 'nfsmw-lan' and recipe_for(rom).id == 'nfsmw'
    legacy = profile | {'players': '1', 'nfsmw': {'mode': 'lan', 'private_lan': False}}
    path = profile_path(base, rom)
    path.parent.mkdir()
    path.write_text(json.dumps(legacy))
    profile = read_profile(base, rom)
    assert profile['players'] == '1' and profile['nfsmw'] == mw.defaults()
    assert all(private_lan_enabled(profile, count) for count in (2, 3, 4))
    profile['nfsmw'].update(auto_lan=False, preset='medium', vsync='off', visual_treatment='on', anti_aliasing='smaa')
    save_profile(base, rom, profile)
    assert read_profile(base, rom)['nfsmw'] == profile['nfsmw']
    profile['nfsmw'] = mw.defaults()
    save_profile(base, rom, profile)
    wine = base / 'batocera-wine'
    wine.write_text('#!/bin/bash\n')
    solo = (b'# ORIGINAL\r\nLAN_THROTTLE=30\r\nACCOUNT=1\r\n'
            b'TRUST_MATCH=%%bind("159.153.253.82")\r\n'
            b'ADDR=%%bind("159.153.253.82") ; stock address\r\n')
    app = App(base, rom, windowed=True)
    assert app.available_tabs() == (0, 1, 2, 4, 3)
    for language in ('fr', 'en'):
        set_language(language)
        for tab in app.available_tabs():
            app.tab = tab
            app.draw()
    app.pg.quit()
    assert '1' in fields(0, 'nfsmw-lan')[1][2]

    # A stock solo installation needs neither the Together downloads nor any
    # LAN support files. Exercise both the native wrapper setup and its hook.
    player = base / 'solo' / 'j1'
    prefix = player / 'prefix'
    game = prefix / 'drive_c' / 'Most Wanted'
    game.mkdir(parents=True)
    (game / 'speed.exe').touch()
    env = dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_PLAYERS='1',
               PARTYDECK_PRIVATE_LAN_IP='', PARTYDECK_NFSMW_TOGETHER_HOST='',
               PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='1080')
    with patch.dict(os.environ, env), patch.object(mw.shutil, 'which', return_value=str(wine)), \
         patch.object(mw.subprocess, 'run'), patch('partydeck_anchor.instrument_native', return_value=wine.read_text()):
        result = mw.install_hook(base, rom, player)
    launch = player / 'nfsmw-launch.json'
    payload = json.loads(launch.read_text())
    assert payload['count'] == 1 and payload['host'] is None and payload['lan_host'] is None
    done = subprocess.run([sys.executable, mw.__file__, str(launch), str(game), str(prefix)],
                          env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert mw.finish_launch(result, 0) == 0
    assert sorted(p.name for p in game.iterdir()) == ['speed.exe']
    languages = game / 'LANGUAGES'
    languages.mkdir()
    (languages / 'ENGLISH.BIN').touch()
    (prefix / 'system.reg').write_bytes(b'WINE REGISTRY Version 2\n#arch=win32\n\n')
    english = payload | {'settings': payload['settings'] | {'language': 'english_uk'}}
    mw.apply_config(game, prefix, english, private_binds=(), base=base)
    assert b'"Language"="English UK"' in (prefix / 'system.reg').read_bytes()
    assert not (game / 'scripts').exists()
    native_aa = payload | {'settings': dict(payload['settings'], anti_aliasing='fsaa2')}
    mw.apply_config(game, prefix, native_aa, private_binds=(), base=base)
    assert b'"g_FSAALevel"=dword:00000002' in (prefix / 'system.reg').read_bytes()
    unsupported = payload | {'settings': dict(payload['settings'], anti_aliasing='smaa')}
    with redirect_stdout(io.StringIO()) as log:
        mw.apply_config(game, prefix, unsupported, private_binds=(), base=base)
    assert 'SMAA' in log.getvalue() and not (game / 'scripts').exists()
    assert b'"g_FSAALevel"=dword:00000002' in (prefix / 'system.reg').read_bytes()

    players = [root / name / 'session.json' for name in ('j1', 'j2', 'j3', 'j4')]
    network = Mock(link=None, holders=[Mock(pid=number) for number in (11, 12, 13, 14)],
                   address=lambda index: f'192.168.247.{index + 11}')
    automation = MostWantedLAN(players, network)
    assert list(automation.states) == players
    header = ' sl local_address rem_address st\n'
    for state in players:
        state.parent.mkdir()
    automation.listeners = [(state.with_suffix('.tcp'), address)
                            for (_, address), state in zip(automation.listeners, players)]
    for table, _ in automation.listeners:
        table.write_text(header)
    assert not automation.host_ready()
    automation.listeners[0][0].write_text(header + '0: 00000000:26AC 00000000:0000 0A\n')
    assert automation.host_ready()
    automation.listeners[2][0].write_text(header + '0: 0DF7A8C0:26AC 00000000:0000 0A\n')
    assert not automation.host_ready()
    automation.listeners[2][0].write_text(header)

    # Exercise the monitor with all seats local, then with J2-J4 or J3-J4 on
    # the guest PC. Its first local window must never try to host a server.
    for offset in (0, 1, 2, 3):
        local = players[offset:]
        link = Mock(host=False, remote={'mw': False}) if offset else None
        bridge = Mock(link=link, holders=[None] * offset + network.holders[offset:], address=network.address)
        watch = MostWantedLAN(local, bridge)
        watch.listeners = automation.listeners[offset:]
        if link:
            link.stopped.is_set.return_value = False
            assert not watch.host_ready()
            link.remote['mw'] = True
            assert watch.host_ready()
            watch.listeners[-1][0].write_text(header + '0: 00000000:26AC 00000000:0000 0A\n')
            assert not watch.host_ready()
            watch.listeners[-1][0].write_text(header)
        actions = []
        ticks = [10, 11, 12]
        def find(markers):
            assert set(markers) == set(local)
            return {state: state.parent for state in local}
        def screen(proc):
            return (MW_NAME_ENTRY, True) if ticks[0] == 12 else (MW_SERVER_SELECT, False)
        def advance(_):
            ticks.pop(0)
            if not ticks:
                watch.stop.set()
        with patch.object(watch, 'discover', side_effect=find), \
             patch.object(watch.stop, 'wait', side_effect=advance), \
             patch('partydeck_controls.time.monotonic', side_effect=lambda: ticks[0]), \
             patch('partydeck_controls.mw_screen', side_effect=screen), \
             patch.object(watch, 'perform', side_effect=lambda state, *args: actions.append((state.parent.name, args[-1]))):
            watch.run()
        assert sorted(actions) == sorted([(s.parent.name, 'Return') for s in local if s != players[0]]
                                         + [(s.parent.name, 'name') for s in local])

    with patch.object(automation, 'host_ready', return_value=True), \
         patch('partydeck_controls.mw_screen', return_value=(MW_SERVER_SELECT, False)), \
         patch('partydeck_controls.game_window', return_value='222') as window, \
         patch('partydeck_controls.subprocess.run') as keys, patch.dict(os.environ, DISPLAY=':0'):
        players[1].with_suffix('.display').write_text('{"DISPLAY":":2"}')
        automation.perform(players[1], root / 'proc', MW_SERVER_SELECT, False, 'Return')
        assert window.call_args.args[1]['DISPLAY'] == ':2'
        assert keys.call_args.args[0] == ['xdotool', 'key', '--window', '222', '--delay', '80', 'Return']
        assert keys.call_args.kwargs['env']['DISPLAY'] == ':2'
        keys.reset_mock()
        automation.perform(players[0], root / 'proc', MW_NAME_ENTRY, True, '1')
        keys.assert_not_called()
        players[0].with_suffix('.display').write_text('{"DISPLAY":":1"}')
        automation.perform(players[0], root / 'proc', MW_SERVER_SELECT, False, '1')
        assert keys.call_args.args[0] == ['xdotool', 'keydown', '--window', '222', '1',
                                         'sleep', '0.18', 'keyup', '--window', '222', '1']
        assert keys.call_args.kwargs['env']['DISPLAY'] == ':1'

    # Startup compatibility is isolated per player and preserves the user's ASIs.
    plugins = base / 'plugins'
    plugins.mkdir()
    (plugins / mw.STARTUP_PLUGIN).write_bytes(b'LAUNCH ASI')
    scripts = root / 'mode-scripts'
    scripts.mkdir()
    fix = scripts / 'NFSMostWanted.WidescreenFix.asi'
    fix.write_bytes(b'Known Widescreen Fix')
    known_wsf = hashlib.sha256(fix.read_bytes()).hexdigest()
    with patch.object(mw.nfsu2, 'mount_private_scripts') as mount:
        mw.configure_startup(scripts, base, (root,), 1, True, 1920, 540)
        assert mount.call_args.args == (scripts, {mw.STARTUP_PLUGIN: b'LAUNCH ASI',
                                                 mw.STARTUP_CONFIG: b'[MostWanted]\nHostLAN=0\n'})
        mw.configure_startup(scripts, base, (root,), 0, True, 1920, 540)
        assert mount.call_args.args == (scripts, {mw.STARTUP_PLUGIN: b'LAUNCH ASI',
                                                    mw.STARTUP_CONFIG: b'[MostWanted]\nHostLAN=1\n'})
        with patch.object(mw, 'WSF_SEPTEMBER_SHA256', known_wsf):
            mw.configure_startup(scripts, base, (root,), 1, True, 1920, 540)
            assert mount.call_args.args[1][mw.STARTUP_CONFIG] == b'[MostWanted]\nHostLAN=0\nWidth=1920\nHeight=540\n'
            mw.configure_startup(scripts, base, (root,), 0, True, 1920, 1080, private_lan=False)
            assert mount.call_args.args[1][mw.STARTUP_CONFIG] == b'[MostWanted]\nHostLAN=0\nWidth=1920\nHeight=1080\n'
            ini = scripts / 'NFSMostWanted.WidescreenFix.ini'
            ini.write_bytes(b'[MAIN]\r\nHudAspectRatioConstraint = Auto ; default\r\nAutoFitFE=1\r\n')
            adapter = scripts / 'NFSMWHUDAdapter.asi'
            adapter.touch()
            mw.configure_startup(scripts, base, (root,), 1, True, 960, 1080)
            overlays = mount.call_args.args[1]
            assert overlays[mw.STARTUP_CONFIG] == b'[MostWanted]\nHostLAN=0\nWidth=960\nHeight=1080\nAnchorRaceHUD=1\n'
            assert overlays[ini.name] == b'[MAIN]\r\nHudAspectRatioConstraint = 20\r\nAutoFitFE=1\r\n'
            assert mount.call_args.kwargs['omit'] == {ini.name, adapter.name}
            assert adapter.name not in overlays
            assert b'HudAspectRatioConstraint = Auto ; default' in ini.read_bytes()
            with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_SCREEN_PLAYERS='1'):
                mw.configure_startup(scripts, base, (root,), 0, True, 960, 1080)
                startup = mount.call_args.args[1]
                assert startup[mw.STARTUP_CONFIG] == b'[MostWanted]\nHostLAN=1\nWidth=960\nHeight=1080\n'
                assert ini.name not in startup and adapter.name not in mount.call_args.kwargs['omit']
            for setting in (b'AutoFitFE=0', b'FEScale=1.1'):
                ini.write_bytes(b'[MAIN]\r\n' + setting + b'\r\n')
                mw.configure_startup(scripts, base, (root,), 1, True, 960, 1080)
                assert b'AnchorRaceHUD' not in mount.call_args.args[1][mw.STARTUP_CONFIG]
            mw.configure_startup(scripts, base, (root,), 1, True, 1920, 540)
            assert ini.name not in mount.call_args.args[1]
            assert b'AnchorRaceHUD' not in mount.call_args.args[1][mw.STARTUP_CONFIG]
            assert not mount.call_args.kwargs['omit']
            mw.configure_startup(scripts, base, (root,), 0, False, 960, 1080, private_lan=False)
            assert ini.name not in mount.call_args.args[1]
            assert b'AnchorRaceHUD' not in mount.call_args.args[1][mw.STARTUP_CONFIG]
            (scripts / 'NFSMostWanted.FusionFix.asi').touch()
            mount.reset_mock()
            mw.configure_startup(scripts, base, (root,), 1, True, 1920, 540)
            assert mount.call_args.args[1][mw.STARTUP_CONFIG] == b'[MostWanted]\nHostLAN=0\n'
        assert fix.read_bytes() == b'Known Widescreen Fix'

    private_scripts = root / 'private-scripts'
    private_scripts.mkdir()
    with patch.object(mw.nfsu2, 'mkdtemp', return_value=private_scripts), \
         patch.object(mw.nfsu2.subprocess, 'run') as mount:
        mw.nfsu2.mount_private_scripts(scripts, overlays, omit={ini.name, adapter.name})
        assert (private_scripts / ini.name).read_bytes() == overlays[ini.name]
        assert not (private_scripts / adapter.name).exists()
        mount.assert_any_call(['mount', '--bind', str(fix), str(private_scripts / fix.name)], check=True)
        assert mount.call_args.args[0] == ['mount', '--rbind', str(private_scripts), str(scripts)]

    from dataclasses import replace
    import partydeck_dependencies

    def package(asset, files):
        buffer = io.BytesIO()
        with ZipFile(buffer, 'w') as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        data = buffer.getvalue()
        return replace(asset, sha256=hashlib.sha256(data).hexdigest(), size=len(data)), data

    mod, mod_zip = package(mw.TOGETHER_ASSETS, {
        'scripts\\MWTogether.asi': b'ASI',
        'scripts\\MWTogether-logo.dds': b'LOGO',
        'scripts\\MWTogether.default.ini': b'[Network]\nPort=1\n[Coop]\nSharedPursuits=0\nStreamAroundPeer=0\n',
    })
    loader, loader_zip = package(mw.ASI_LOADER, {'dinput8.dll': b'ASI LOADER'})
    real_run = subprocess.run
    def run_without_bind(command, **kwargs):
        if command[:2] == ['mount', '--bind']:
            return subprocess.CompletedProcess(command, 0)
        return real_run(command, **kwargs)
    with (patch.object(mw, 'TOGETHER_ASSETS', mod), patch.object(mw, 'ASI_LOADER', loader),
          patch.object(mw.subprocess, 'run', side_effect=run_without_bind),
          patch.object(mw.nfsu2, 'mount_private_scripts') as mount_startup):
        with patch.object(partydeck_dependencies, 'urlopen', side_effect=[io.BytesIO(loader_zip), io.BytesIO(mod_zip)]) as fetch:
            mw.prepare_multiplayer(base, 'lan')
            assert fetch.call_count == 1
            mw.prepare_multiplayer(base, 'together')
            mw.prepare_multiplayer(base, 'together')
            assert fetch.call_count == 2
        for index in range(4):
            player = base / f'j{index + 1}'
            prefix = player / 'together-prefix'
            game = prefix / 'drive_c' / 'Most Wanted'
            game.mkdir(parents=True)
            (game / 'speed.exe').touch()
            (game / 'server.cfg').write_bytes(solo)
            (game / 'server.dll').write_bytes(b'LAN DLL')
            local_ip = f'192.168.247.{11 + index}'
            scripts = game / 'Scripts'
            scripts.mkdir()
            ini = scripts / 'MWTogether.ini'
            extra = scripts / 'NFSMWExtraOptionsSettings.ini'
            extra.write_text('[Hotkeys]\nUnlockAllThings = 116\n[Gameplay]\nUnlockAllThings = 0\n'
                             f'[Misc]\nSkipCareerIntro = {index % 2}\nOther=keep\n')
            extra_plugin = scripts / 'NFSMWExtraOptions.asi'
            extra_plugin.touch()
            if index == 1:
                ini.write_text('[Network]\nAutoConnect=0\n[Start]\nLastProfile=Existing career\n[Debug]\nPerf=1\n')
                (scripts / 'MWTOGETHER.ASI').write_bytes(b'USER ASI')
                (scripts / mw.LEGACY_TOGETHER_PLUGIN).write_bytes(b'OLD PARTYDECK ASI')
                (scripts / 'MWTogether-logo.dds').write_bytes(b'OLD LOGO')
                (game / 'DINPUT8.dll').write_bytes(b'USER LOADER')
            elif index == 0:
                # An older default template is not an existing player preference.
                (scripts / 'MWTogether.default.ini').write_bytes(b'[Coop]\nSharedPursuits=1\n')
            host = '192.168.247.11'
            with patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=f'192.168.247.{11 + index}',
                            PARTYDECK_SCREEN_PLAYERS='2', PARTYDECK_SESSION_SPLIT='horizontal',
                            PARTYDECK_SESSION_PLAYERS='4', PARTYDECK_PLAYER_WIDTH='1920',
                            PARTYDECK_PLAYER_HEIGHT='540', PARTYDECK_NFSMW_TOGETHER_HOST=host), \
                 patch.object(mw.shutil, 'which', return_value=str(wine)), \
                 patch.object(mw.subprocess, 'run'), \
                 patch('partydeck_anchor.instrument_native', return_value=wine.read_text()) as instrument:
                with patch.dict(os.environ, PARTYDECK_NFSMW_TOGETHER_HOST=''):
                    race_result = mw.install_hook(base, rom, player)
                    race = json.loads((player / 'nfsmw-launch.json').read_text())
                    assert race['host'] is None and race['lan_host'] == local_ip
                    assert mw.finish_launch(race_result, 0) == 1
                result = mw.install_hook(base, rom, player)
            assert instrument.call_args.kwargs['dll_override'] == 'dinput8=n,b'
            assert instrument.call_args.kwargs['wine_argument'] is True
            assert instrument.call_args.kwargs['native_display'] is True
            payload = json.loads((player / 'nfsmw-launch.json').read_text())
            wide = scripts / 'NFSMostWanted.WidescreenFix.ini'
            classic = scripts / 'NFSMostWanted.WidescreenFix.asi'
            registry = prefix / 'system.reg'
            user_registry = prefix / 'user.reg'
            documents = prefix / 'drive_c' / 'users' / 'root' / 'Documents'
            if index < 2:
                classic.write_bytes(b'MZ legacy Widescreen Fix')
                if index == 1:
                    wide.write_text('[MAIN]\nResX=1280\nResY=720\nFixHUD=1\n')
            elif index == 2:
                classic.write_bytes(b'MZ OPT_VO_PC_RES_{}X{}')
                # Import the 32-bit registry settings even before system.reg exists.
                def import_registry(command, *, env, check, timeout):
                    assert command[:3] == [str(wine), 'reg', 'import']
                    assert command[-1] == '/reg:32' and command[3].startswith('//?/unix/')
                    assert check and timeout == 15 and env['WINEPREFIX'] == str(prefix)
                    file = Path(command[3].removeprefix('//?/unix'))
                    data = file.read_bytes().decode('utf-16')
                    assert file.parent == player
                    assert '[HKEY_CURRENT_USER\\Software\\EA Games\\Need for Speed Most Wanted]' in data
                    assert 'HKEY_LOCAL_MACHINE' not in data
                    assert '"FirstTime"=dword:00000000' in data
                    assert '"g_RacingResolution"=dword:8780021c' in data
                    assert data.count('"EmulateModelist"="Y"') == 2
                    assert '"g_VisualTreatment"=dword:00000000' in data
                    assert 'g_VSyncOn' not in data and 'g_WorldLodLevel' not in data
                with patch.object(mw.subprocess, 'run', side_effect=import_registry) as imported, \
                        patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS='2', PARTYDECK_SESSION_SPLIT='horizontal'):
                    mw.apply_config(game, prefix, payload, private_binds=(), base=base, wine=str(wine))
                    imported.assert_called_once()
                assert not list(player.glob('nfsmw-settings-*.reg'))
                assert not registry.exists()
                registry.write_bytes(b'WINE REGISTRY Version 2\n#arch=win64\n\n'
                                     b'[Software\\\\Other] 12\n"g_RacingResolution"=dword:00000002\n')
                user_registry.write_bytes(b'WINE REGISTRY Version 2\n#arch=win64\n\n'
                                          b'[Software\\\\EA Games\\\\Need for Speed Most Wanted] 12\n'
                                          b'"g_RacingResolution"=dword:828001e0\n"FirstTime"=dword:00000001\n')
                original_wide = (b'[MAIN]\r\nFixHUD = 0 ; proportions\r\nFixFOV=1\r\nScaling=1\r\n'
                                 b'[MISC]\r\nWindowedMode=0\r\nWriteSettingsToFile=0\r\n')
                wide.write_bytes(original_wide)
            else:
                (scripts / 'NFSMostWanted.FusionFix.asi').touch()
                (scripts / 'NFSMostWanted.FusionFix.cfg').write_text('[MAIN]\nPortableSettings = 1 ; portable\n')
                documents.mkdir(parents=True)
            mw.apply_config(game, prefix, payload, private_binds=(), base=base)
            mounted_scripts, mounted_files = mount_startup.call_args.args
            assert mounted_scripts == scripts
            assert mounted_files[mw.STARTUP_PLUGIN] == b'LAUNCH ASI'
            assert mounted_files[mw.STARTUP_CONFIG] == b'[MostWanted]\nHostLAN=0\n'
            assert mounted_files['MWTogether.asi'] == b'ASI'
            assert mounted_files['MWTogether-logo.dds'] == b'LOGO'
            assert 'SharedPursuits=0' in mounted_files['MWTogether.default.ini'].decode()
            omitted = mount_startup.call_args.kwargs['omit']
            visible = [p.name for p in scripts.iterdir() if p.name not in omitted] + list(mounted_files)
            assert [name for name in visible if name.casefold() in
                    ('mwtogether.asi', mw.LEGACY_TOGETHER_PLUGIN)] == ['MWTogether.asi']
            assert payload['host'] == host and payload['lan_host'] == local_ip
            # Switch from campaign to native race in the same private prefix.
            # Preserve the player's settings, even with both ASI aliases installed.
            saved = {p: p.read_bytes() for p in scripts.iterdir() if 'together' in p.name.lower()}
            with patch.object(mw, 'configure_together') as campaign:
                mw.apply_config(game, prefix, race, private_binds=(), base=base)
                campaign.assert_not_called()
            files = mount_startup.call_args.args[1]
            omit = mount_startup.call_args.kwargs['omit']
            names = {p.name.casefold() for p in scripts.iterdir() if p.name not in omit}
            names.update(name.casefold() for name in files)
            assert not names.intersection(('mwtogether.asi', mw.LEGACY_TOGETHER_PLUGIN))
            assert files[mw.STARTUP_PLUGIN] == b'LAUNCH ASI'
            assert files[mw.STARTUP_CONFIG] == f'[MostWanted]\nHostLAN={int(index == 0)}\n'.encode()
            assert all(p.read_bytes() == before for p, before in saved.items())
            server = (game / 'server.cfg').read_text()
            native, section = server.split('[SERVER]\n')
            native_addr = 'ADDR=%%bind("159.153.253.82")'
            section_addr = f'ADDR=%%bind("{local_ip}:9900")'
            assert f'{native_addr} ; stock address\n' in native and f'{section_addr}\n' in section
            assert 'TRUST_MATCH=%%bind("159.153.253.82")\n' in native
            assert 'LAN_THROTTLE=30\n' in native and 'ACCOUNT=1\n' in native
            assert f'TRUST_MATCH=%%bind("{local_ip}")\n' in section
            assert 'PORT=9900\n' in section and 'LAN_THROTTLE=6\n' in section
            config = game / 'server.cfg'
            bad = config.read_bytes().replace(native_addr.encode(), f'ADDR={local_ip}'.encode())
            bad = bad.replace(section_addr.encode(), f'ADDR={local_ip}'.encode())
            config.write_bytes(bad)
            mw.apply_config(game, prefix, payload, private_binds=(), base=base)
            assert config.read_text() == server
            assert (game / 'server.dll').read_bytes() == b'LAN DLL'
            assert f'EnableMusic={int(index == 0)}\n' in extra.read_text()
            if index < 2:
                assert 'ResX=1920\nResY=540\n' in wide.read_text()
                if index:
                    assert 'FixHUD=1\n' in wide.read_text()
            elif index == 2:
                assert b'"g_RacingResolution"=dword:8780021c' in user_registry.read_bytes()
                assert b'"FirstTime"=dword:00000000' in user_registry.read_bytes()
                assert b'Wow6432Node' not in user_registry.read_bytes()
                assert b'EA Games' not in registry.read_bytes()
                assert b'"g_RacingResolution"=dword:00000002' in registry.read_bytes()
                assert wide.read_bytes() == original_wide.replace(b'FixHUD = 0', b'FixHUD = 1')
                assert any(p.read_bytes() == original_wide for p in (player / 'nfsmw-before').glob('*.bak'))
                with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_SCREEN_PLAYERS='1'):
                    mw.apply_config(game, prefix, payload, private_binds=(), base=base)
                    assert wide.read_bytes() == original_wide
                    os.environ['PARTYDECK_SCREEN_PLAYERS'] = '2'
                    mw.apply_config(game, prefix, payload, private_binds=(), base=base)
                    assert wide.read_bytes() == original_wide.replace(b'FixHUD = 0', b'FixHUD = 1')
                # Reproduce the remote screen: Max, VSync unchanged, treatment
                # off, an old 640x480 preference and a timed-out reg import.
                desired = payload | {'settings': dict(payload['settings'], preset='max', anti_aliasing='smaa')}
                verified = hashlib.sha256(classic.read_bytes()).hexdigest()
                before_override = extra.read_bytes()
                extra.write_bytes(before_override + b'[VisualTreatment]\nEnableVisualTreatmentOverride=1 ; custom\nRed=0.8\n')
                old = (b'WINE REGISTRY Version 2\n#arch=win64\n\n'
                       b'[Software\\\\EA Games\\\\Need for Speed Most Wanted] 12\n'
                       b'"g_RacingResolution"=dword:828001e0\n"g_VisualTreatment"=dword:00000001\n'
                       b'"g_VSyncOn"=dword:00000001\n"g_PerformanceLevel"=dword:00000001\n')
                with patch.object(mw, 'WSF_SEPTEMBER_SHA256', verified), \
                        patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_SCREEN_PLAYERS='2'):
                    for w, h in ((1920, 540), (960, 1080)):
                        desired.update(width=w, height=h)
                        user_registry.write_bytes(old)
                        with patch.object(mw, 'import_wine_settings',
                                          side_effect=subprocess.TimeoutExpired('reg', 15)) as timeout:
                            mw.apply_config(game, prefix, desired, private_binds=(), base=base, wine=str(wine))
                        timeout.assert_called_once()
                        assert user_registry.read_bytes() == old
                        mounted = mount_startup.call_args.args[1][mw.STARTUP_CONFIG].decode()
                        assert f'Width={w}\nHeight={h}\n' in mounted
                        assert '[Video]\nApplyHKCU=1\n' in mounted
                        assert 'g_PerformanceLevel=5\n' in mounted and 'g_VisualTreatment=0\n' in mounted
                        assert 'g_FSAALevel=0\n' in mounted and 'SMAA=1\n' in wide.read_text()
                        if w < h:
                            assert b'SMAA=1' in mount_startup.call_args.args[1][wide.name]
                        assert 'g_VSyncOn' not in mounted
                        overlay = mount_startup.call_args.args[1][extra.name]
                        assert b'EnableVisualTreatmentOverride=0 ; custom\nRed=0.8' in overlay
                        assert b'EnableVisualTreatmentOverride=1' in extra.read_bytes()
                        for k, levels in mw.PRESET_LEVELS.items():
                            assert f'{k}={levels[-1]}\n' in mounted
                        mw.apply_config(game, prefix, desired, private_binds=(), base=base)
                        saved = user_registry.read_bytes()
                        assert b'"g_VSyncOn"=dword:00000001' in saved
                        assert b'"g_PerformanceLevel"=dword:00000005' in saved
                        assert b'"g_VisualTreatment"=dword:00000000' in saved
                        assert b'"g_FSAALevel"=dword:00000000' in saved
                        assert saved.count(b'"EmulateModelist"="Y"') == 2
                        assert f'"g_RacingResolution"=dword:{0x80000000 | w << 16 | h:08x}'.encode() in saved
                        with patch.object(mw, 'import_wine_settings') as repeat:
                            mw.apply_config(game, prefix, desired, private_binds=(), base=base, wine=str(wine))
                        repeat.assert_not_called()
                        assert mount_startup.call_args.args[1][mw.STARTUP_CONFIG].decode() == mounted
                    with patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS='1'):
                        mw.apply_config(game, prefix, desired, private_binds=(), base=base)
                        assert 'FixHUD = 0' in wide.read_text() and 'SMAA=1' in wide.read_text()
                    for aa, level in [('fsaa1', 1), ('keep', 1), ('fsaa3', 3), ('off', 0)]:
                        tuned = desired | {'settings': dict(desired['settings'], anti_aliasing=aa)}
                        mw.apply_config(game, prefix, tuned, private_binds=(), base=base)
                        assert 'SMAA=0\n' in wide.read_text() and wide.read_text().count('SMAA=') == 1
                        saved = user_registry.read_bytes()
                        assert f'"g_FSAALevel"=dword:{level:08x}'.encode() in saved
                        active = mount_startup.call_args.args[1][mw.STARTUP_CONFIG].decode()
                        assert (f'g_FSAALevel={level}\n' in active) == (aa != 'keep')
                    # The verified ASI must leave portable settings in the INI.
                    wide.write_bytes(wide.read_bytes().replace(b'WriteSettingsToFile=0', b'WriteSettingsToFile=1'))
                    documents.mkdir(parents=True, exist_ok=True)
                    mw.apply_config(game, prefix, desired, private_binds=(), base=base)
                    assert b'[Video]' not in mount_startup.call_args.args[1][mw.STARTUP_CONFIG]
                    assert user_registry.read_bytes() == saved
                    portable = (documents / 'NFS Most Wanted' / 'Settings.ini').read_text()
                    assert 'g_PerformanceLevel=5\n' in portable and 'g_VisualTreatment=0\n' in portable
                    assert 'g_RacingResolution=2210399288\n' in portable and 'g_VSyncOn' not in portable
                    assert 'g_FSAALevel=0\n' in portable and 'SMAA=1\n' in wide.read_text()
                    keep = desired | {'settings': dict(desired['settings'], visual_treatment='keep')}
                    mw.apply_config(game, prefix, keep, private_binds=(), base=base)
                    assert extra.name not in mount_startup.call_args.args[1]
                    extra.write_bytes(before_override)
                    wide.write_bytes(original_wide.replace(b'FixHUD = 0', b'FixHUD = 1'))
            else:
                settings = documents / 'NFS Most Wanted' / 'Settings.ini'
                assert 'g_RacingResolution=2273313308\n' in settings.read_text()
                assert 'FirstTime=0\n' in settings.read_text()
                assert 'g_VisualTreatment=0\n' in settings.read_text()
                assert 'g_VSyncOn' not in settings.read_text()
                config = scripts / 'NFSMostWanted.FusionFix.cfg'
                assert 'AntiAliasing=' not in config.read_text()
                for aa, expected, level in [('smaa', 1, 0), ('fsaa2', 0, 2), ('off', 0, 0)]:
                    tuned = payload | {'settings': dict(payload['settings'], anti_aliasing=aa)}
                    mw.apply_config(game, prefix, tuned, private_binds=(), base=base)
                    assert mw.value(config.read_text(), 'GRAPHICS', 'AntiAliasing') == str(expected)
                    assert f'g_FSAALevel={level}\n' in settings.read_text()
            if index >= 2:
                for preset, level in [('max', 3), ('low', 0), ('keep', 0)]:
                    tuned = dict(payload, settings=dict(payload['settings'], preset=preset, vsync='off', visual_treatment='on'))
                    mw.apply_config(game, prefix, tuned, private_binds=(), base=base)
                    if index == 2:
                        data = user_registry.read_text()
                        assert f'"g_WorldLodLevel"=dword:{level:08x}' in data
                        assert '"g_VisualTreatment"=dword:00000001' in data
                        assert '"g_VSyncOn"=dword:00000000' in data
                        assert data.count('"g_VisualTreatment"') == 1
                    else:
                        data = settings.read_text()
                        assert f'g_WorldLodLevel={level}\n' in data
                        assert 'g_VisualTreatment=1\n' in data and 'g_VSyncOn=0\n' in data
                        assert data.count('g_VisualTreatment=') == 1
                        assert 'g_RacingResolution=2273313308\n' in data
                mw.apply_config(game, prefix, payload, private_binds=(), base=base)
            assert f'SkipCareerIntro = {index % 2}\n' in extra.read_text()
            for enabled in (True, False):
                unlock = payload | {'settings': payload['settings'] | {'unlock_content': enabled}}
                mw.apply_config(game, prefix, unlock, private_binds=(), base=base)
                edited = extra.read_text()
                assert f'[Gameplay]\nUnlockAllThings = {int(enabled)}\n' in edited
                assert '[Hotkeys]\nUnlockAllThings = 116\n' in edited
                assert 'Other=keep\n' in edited
            for value, expected in (('on', 1), ('off', 0)):
                prologue = payload | {'settings': payload['settings'] | {'together_skip_prologue': value}}
                mw.apply_config(game, prefix, prologue, private_binds=(), base=base)
                assert f'SkipCareerIntro = {expected}\n' in extra.read_text()
                assert 'Other=keep\n' in extra.read_text()
            text = ini.read_text()
            assert f'Mode={"host" if index == 0 else "client"}\n' in text
            assert f'HostIP={host}\n' in text and 'Port=47555\n' in text
            assert 'MaxPlayers=4\n' in text and 'AutoConnect=1\n' in text and 'TogetherSetupDone=1\n' in text
            assert 'AutoConnect=0\n' not in text
            if index == 0:
                assert 'StreamAroundPeer=0\n' in text and 'Perf=' not in text
                mw.apply_config(game, prefix, payload | {'count': 8}, private_binds=(), base=base)
                assert 'MaxPlayers=8\n' in ini.read_text() and 'AutoConnect=1\n' in ini.read_text()
                assert b'HostLAN=0' in mount_startup.call_args.args[1][mw.STARTUP_CONFIG]
                performance = payload | {'settings': payload['settings'] | {
                    'together_peer_stream': 'on', 'together_perf': 'on'}}
                mw.apply_config(game, prefix, performance, private_binds=(), base=base)
                assert 'StreamAroundPeer=1\n' in ini.read_text() and 'Perf=' not in ini.read_text()
                performance['settings']['together_peer_stream'] = 'off'
                mw.apply_config(game, prefix, performance, private_binds=(), base=base)
                text = ini.read_text()
                assert 'StreamAroundPeer=0\n' in text and 'Perf=' not in text
                extra_plugin.unlink()
                enabled = payload | {'settings': payload['settings'] | {'together_skip_prologue': 'on',
                                                                      'unlock_content': True}}
                with redirect_stdout(io.StringIO()) as log:
                    mw.apply_config(game, prefix, enabled, private_binds=(), base=base)
                assert 'requires Extra Options and its INI file' in log.getvalue()
                assert 'Unlocking content requires Extra Options' in log.getvalue()
                assert 'SkipCareerIntro = 0\n' in extra.read_text()
                assert '[Gameplay]\nUnlockAllThings = 0\n' in extra.read_text()
            if index == 1:
                assert 'LastProfile=Existing career\n' in text
                assert '[Debug]\nPerf=1\n' in text
                assert (scripts / 'MWTOGETHER.ASI').read_bytes() == b'USER ASI'
                assert (scripts / 'MWTogether-logo.dds').read_bytes() == b'OLD LOGO'
                original_loader = game / 'DINPUT8.dll'
                assert original_loader.read_bytes() == b'USER LOADER'
                legacy_loader = payload | {'settings': payload['settings'] | {'together_asi_loader': 'recommended'}}
                with patch.object(mw.subprocess, 'run') as mount:
                    mw.apply_config(game, prefix, legacy_loader, private_binds=(), base=base)
                mount.assert_called_once_with(['mount', '--bind', str(player / 'nfsmw-dinput8.dll'),
                                               str(original_loader)], check=True)
                assert (player / 'nfsmw-dinput8.dll').read_bytes() == b'ASI LOADER'
                assert original_loader.read_bytes() == b'USER LOADER'
            else:
                assert 'SharedPursuits=0\n' in text
                assert not (scripts / 'MWTogether.asi').exists()
                assert (game / 'dinput8.dll').read_bytes() == b'ASI LOADER'
            assert any(p.read_bytes() == solo for p in (player / 'nfsmw-before').glob('*.bak'))
            snapshots = {p: p.read_bytes() for p in (game / 'server.cfg', ini, extra)}
            mw.apply_config(game, prefix, payload, private_binds=(), base=base)
            assert all(p.read_bytes() == raw for p, raw in snapshots.items())
            resized = payload | {'width': 960, 'height': 1080}
            if index >= 2:
                # The game and Explorer must use the native RandR modes.
                # Fusion Fix portable settings still own the resolution.
                def import_portrait(command, **kwargs):
                    request = Path(command[3].removeprefix('//?/unix')).read_text(encoding='utf-16')
                    assert kwargs['env']['WINEPREFIX'] == str(prefix)
                    for app in ('explorer.exe', 'speed.exe'):
                        assert f'[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\{app}\\X11 Driver]' in request
                    assert request.count('"EmulateModelist"="Y"') == 2
                    assert ('"g_RacingResolution"=dword:83c00438' in request) == (index == 2)
                    assert 'dword:843803c0' not in request
                with patch.object(mw.subprocess, 'run', side_effect=import_portrait) as imported, \
                        patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS='2', PARTYDECK_SESSION_SPLIT='vertical'):
                    mw.apply_config(game, prefix, resized, private_binds=(), base=base, wine=str(wine))
                    imported.assert_called_once()
                user_registry.write_bytes(b'WINE REGISTRY Version 2\n#arch=win64\n\n'
                                          b'[Software\\\\Other] 12\n"EmulateModelist"="N"\n')
            mw.apply_config(game, prefix, resized, private_binds=(), base=base)
            if index >= 2:
                assert user_registry.read_bytes().count(b'"EmulateModelist"="Y"') == 2
                assert b'[Software\\\\Other] 12\n"EmulateModelist"="N"' in user_registry.read_bytes()
            if index < 2:
                assert 'ResX=960\nResY=1080\n' in wide.read_text()
            elif index == 2:
                assert b'"g_RacingResolution"=dword:83c00438' in user_registry.read_bytes()
            else:
                assert 'g_RacingResolution=2210399288\n' in settings.read_text()

            french = resized | {'settings': resized['settings'] | {'language': 'french'}}
            if index == 0:
                try:
                    mw.apply_config(game, prefix, french, private_binds=(), base=base)
                except ValueError as error:
                    assert 'LANGUAGES/FRENCH.BIN' in str(error)
                else:
                    raise AssertionError('missing French text file')
            languages = game / 'Languages'
            languages.mkdir()
            (languages / 'French.bin').write_bytes(b'LOCALIZED TEXT')
            fusion_config = scripts / 'NFSMostWanted.FusionFix.cfg'
            if index == 3:
                (scripts / 'NFSMostWanted.FusionFix.asi').write_bytes(b'LANGUAGE.Language')
                movies = game / 'Movies'
                movies.mkdir()
                try:
                    mw.apply_config(game, prefix, french, private_binds=(), base=base)
                except ValueError as error:
                    assert 'MOVIES/blacklist_01_french_pal.vp6' in str(error)
                else:
                    raise AssertionError('missing Fusion Fix movie')
                (movies / 'BLACKLIST_01_ENGLISH_PAL.VP6').touch()
            if not registry.exists():
                registry.write_bytes(b'WINE REGISTRY Version 2\n#arch=win64\n\n')

            # The stock fix ships the key blank on a CRLF line. Older PartyDeck
            # launches could instead put successive choices before its comment.
            if index < 3:
                legacy = (b'', b'English UKFrench', b'German')[index]
                comment = b'; "English US", "English UK", "French"'
                header = b'[LANGUAGE]\r\nLanguage = \r\n'
                wide.write_bytes(header + legacy + comment + b'\r\n' + wide.read_bytes())
            def import_french(command, **kwargs):
                if command[:2] == ['mount', '--bind']:
                    return run_without_bind(command, **kwargs)
                request = Path(command[3].removeprefix('//?/unix')).read_text(encoding='utf-16')
                assert '"Language"="French"' in request
                assert ('"g_RacingResolution"=dword:83c00438' in request) == (index == 2)
                assert ('"EmulateModelist"="Y"' in request) == (index >= 2)

            with patch.object(mw.subprocess, 'run', side_effect=import_french) as imported:
                mw.apply_config(game, prefix, french, private_binds=(), base=base, wine=str(wine))
                assert sum(call.args[0][:3] == [str(wine), 'reg', 'import'] for call in imported.call_args_list) == 1
            mw.apply_config(game, prefix, french, private_binds=(), base=base)
            assert b'"Language"="French"\n' in registry.read_bytes()
            language_config = fusion_config if index == 3 else wide
            assert mw.value(language_config.read_text(), 'LANGUAGE', 'Language') == 'French'
            if index < 3:
                assert language_config.read_bytes().startswith(b'[LANGUAGE]\r\nLanguage = French\r\n' + comment + b'\r\n')
                (languages / 'English.bin').touch()
                switched = french | {'settings': french['settings'] | {'language': 'english_uk'}}
                mw.apply_config(game, prefix, switched, private_binds=(), base=base)
                assert mw.value(wide.read_text(), 'LANGUAGE', 'Language') == 'English UK'
                mw.apply_config(game, prefix, resized, private_binds=(), base=base)
                assert mw.value(wide.read_text(), 'LANGUAGE', 'Language') == 'English UK'
            if index == 3:
                assert 'Language=French\n' in settings.read_text()
                assert 'g_RacingResolution=2210399288\n' in settings.read_text()

            if index in (0, 1):
                # The same bottle can alternate between multiplayer and solo.
                old_alias = scripts / mw.LEGACY_TOGETHER_PLUGIN
                if index == 0:
                    old_alias.write_bytes(b'LEGACY')
                    (player / 'nfsmw-together.asi.sha256').write_text(hashlib.sha256(b'LEGACY').hexdigest())
                private_files = {p: p.read_bytes() for p in (game / 'server.cfg', game / 'server.dll', ini)}
                solo_payload = payload | {'index': 0, 'count': 1, 'host': None, 'lan_host': None,
                                          'width': 1920, 'height': 1080}
                mount_startup.reset_mock()
                with patch.object(mw.subprocess, 'run') as mount_loader:
                    mw.apply_config(game, prefix, solo_payload, private_binds=(), base=base)
                mount_loader.assert_not_called()
                mount_startup.assert_not_called()
                if index == 1:
                    assert (scripts / 'MWTOGETHER.ASI').read_bytes() == b'USER ASI'
                    assert old_alias.read_bytes() == b'OLD PARTYDECK ASI'
                    assert original_loader.read_bytes() == b'USER LOADER'
                else:
                    assert not old_alias.exists()
                assert all(p.read_bytes() == before for p, before in private_files.items())
                assert 'ResX=1920\nResY=1080\n' in wide.read_text()
                mw.apply_config(game, prefix, payload, private_binds=(), base=base)
                assert mount_startup.call_args.args[1]['MWTogether.asi'] == b'ASI'

            launch = player / 'nfsmw-launch.json'
            env = dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_NFSMW_TOGETHER_HOST=host,
                       PARTYDECK_PRIVATE_LAN_IP='192.168.247.99')
            done = subprocess.run([sys.executable, mw.__file__, str(launch), str(game), str(prefix)],
                                  env=env, capture_output=True, text=True)
            assert done.returncode == 1 and 'Contexte privé Most Wanted invalide' in done.stderr
            assert mw.finish_launch(result, 0) == 1
            cfg = game / 'server.cfg'
            cfg.unlink()
            external = root / f'solo-{index}.cfg'
            external.write_bytes(solo)
            cfg.symlink_to(external)
            try:
                mw.apply_config(game, prefix, payload, private_binds=(), base=base)
            except ValueError:
                pass
            else:
                raise AssertionError('outside edit')
            assert external.read_bytes() == solo and rom.read_bytes() == b'SOLO'

registry = (b'WINE REGISTRY Version 2\n#arch=win32\n\n'
            b'[Software\\\\EA Games\\\\Need for Speed Most Wanted] 12\n'
            b'#time=1dc000000000000\n"Install Dir"="C:\\\\[NFSMW]"\n"FirstTime"=dword:00000001\n\n'
            b'[Software\\\\Other] 12\n"FirstTime"=dword:00000001\n')
values = {'g_RacingResolution': 'dword:8780021c', 'Language': '"French"'}
patched = mw.patch_wine_game_settings(registry, values)
assert patched.count(b'"FirstTime"=dword:00000001') == 2
assert patched.count(b'[Software\\\\EA Games') == 1
assert b'"g_RacingResolution"=dword:8780021c' in patched
assert b'"Language"="French"' in patched and b'Wow6432Node' not in patched
assert mw.patch_wine_game_settings(patched, values) == patched
print('Most Wanted : migration, LAN privé à quatre, Together, résolution, langue et UI FR/EN vérifiés.')
