"""Underground 2 discovery, native launcher hook and private server settings."""
from contextlib import ExitStack
import json
import os
import socket
import struct
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_nfsmw as nfs
import partydeck_nfsu2 as u2
from partydeck_catalog import discover, recipe_for
from partydeck_profiles import defaults, private_lan_enabled, read_profile, save_profile


# Two local copies, even when their global numbers are J2 and J3. The first
# two CPUs are SMT siblings. Keep all other thread masks and sessions intact.
with TemporaryDirectory() as temp:
    root = Path(temp)
    states = [root / f'j{n}' / 'session-test.json' for n in (2, 3)]
    def fake_speed(pid, state):
        proc = root / str(pid)
        scripts = proc / 'cwd' / 'Scripts'
        scripts.mkdir(parents=True)
        (proc / 'comm').write_text('write\n')
        (proc / 'environ').write_bytes(b'PARTYDECK_PRIVATE_PLAYER=' + os.fsencode(state.parent) +
                                       b'\0PARTYDECK_EXIT_STATE=' + os.fsencode(state) + b'\0')
        (proc / 'maps').write_text('0000 /game/SPEED2.EXE\n1000 /Scripts/NFSUnderground2.WidescreenFix.asi\n')
        (scripts / 'NFSUnderground2.WidescreenFix.ini').write_text('[MISC]\nSingleCoreAffinity = 1 ; CPU\n')
        return proc
    first, second = [fake_speed(pid, state) for pid, state in zip((100, 200), states)]
    fake_speed(300, states[1].with_name('session-other.json'))
    assert u2.split_processes(states, root) == dict(zip(states, (first, second)))
    duplicate = fake_speed(400, states[1])
    assert u2.split_processes(states, root) == {states[0]: first}
    (duplicate / 'maps').write_text('/SPEED.EXE\n')
    assert u2.split_processes(states, root) == dict(zip(states, (first, second)))
    for i, siblings in enumerate(('0,1', '0,1', '2,3', '2,3')):
        folder = root / f'cpu{i}' / 'topology'
        folder.mkdir(parents=True)
        (folder / 'thread_siblings_list').write_text(siblings + '\n')
    cores = u2.physical_cores({0, 1, 2, 3, 4}, root)
    assert cores == {0: '0,1', 1: '0,1', 2: '2,3', 3: '2,3'}
    assert u2.split_targets({1: 0, 2: 0}, u2.physical_cores({0, 1}, root)) == {}
    assert u2.split_targets({1: 0, 2: 0}, u2.physical_cores({0, 1, 3}, root)) == {2: 3}
    assert u2.split_targets({1: 2, 2: 2}, u2.physical_cores({1, 2, 3}, root)) == {2: 1}
    four = {1: 0, 2: 0, 3: 0, 4: 0}
    assert u2.split_targets(four, cores) == {2: 2, 3: 1, 4: 3}  # two cores with SMT
    assert u2.split_targets(four, {0: '0', 2: '2'}) == {2: 2, 4: 2}
    assert u2.split_targets(four, {}) == {}
    assert u2.split_targets({1: 0, 2: 2, 3: 1}, cores) == {}
    assert u2.split_targets({1: 0, 2: 0, 3: 2}, {0: '0', 2: '2', 4: '4'}) == {2: 4}

    with patch.object(u2.os, 'sched_getaffinity', side_effect=PermissionError('test')):
        unavailable = u2.SplitAffinity(states)
        unavailable.poll()
        assert unavailable.next_poll == float('inf')

    def add_thread(tid, mask):
        proc = first if tid < 200 else second
        (proc / 'task' / str(tid)).mkdir(parents=True)
        masks[tid] = mask
    masks = {0: set(range(4))}
    for base_pid in (100, 200):
        for i in range(41):
            add_thread(base_pid+i, {0} if i < 11 else set(range(4)))
    saved = masks.copy()
    topology = u2.physical_cores
    with (patch.object(u2, 'split_processes', return_value=dict(zip(states, (first, second)))) as discover_pair,
          patch.object(u2, 'physical_cores', side_effect=lambda pool: topology(pool, root)),
          patch.object(u2.os, 'sched_getaffinity', side_effect=masks.__getitem__),
          patch.object(u2.os, 'sched_setaffinity', side_effect=masks.__setitem__) as change,
          patch.object(u2.time, 'monotonic', return_value=0) as clock):
        split = u2.SplitAffinity(states)
        split.poll()
        assert change.call_count == 11
        assert masks == saved | {tid: {2} for tid in range(200, 211)}
        add_thread(241, {0})
        add_thread(242, {1})
        add_thread(243, {0, 1})
        split.poll()
        assert change.call_count == 11
        clock.return_value = 150
        split.poll()
        assert change.call_count == 12 and masks[241] == {2}
        assert masks[242] == {1} and masks[243] == {0, 1}
        split.poll()
        discover_pair.assert_called_once()
        change.reset_mock()
        for mask in ({1}, {0, 1, 2, 3}):
            masks[200] = mask
            u2.SplitAffinity(states).poll()
            change.assert_not_called()
        masks[200] = {0}
        masks[0] = {0,1}
        u2.SplitAffinity(states).poll()
        change.assert_not_called()
        masks[0] = set(range(4))
        masks.update(saved)
        masks[241] = {0}
        before = masks.copy()
        def fail_second(tid, mask):
            if mask == {2} and {2} in masks.values():
                raise PermissionError('test')
            masks[tid] = mask
        change.side_effect = fail_second
        failed = u2.SplitAffinity(states)
        failed.poll()
        assert failed.next_poll == float('inf') and masks == before and change.call_count == 3
        change.reset_mock()
        change.side_effect = masks.__setitem__
        (second / 'cwd/Scripts/NFSUnderground2.WidescreenFix.ini').write_text(
            '[MISC]\n; SingleCoreAffinity = 1\nSingleCoreAffinity = 0\n')
        u2.SplitAffinity(states).poll()
        change.assert_not_called()


    # Four games share one PC. In a 1+3 session only J2 to J4 run here.
    local = [root / f'j{n}' / 'session-multi.json' for n in range(1, 5)]
    games = {s: fake_speed(500 + i*100, s) for i, s in enumerate(local)}
    all_cpus = set(range(8))
    groups = {i: str(i // 2) for i in all_cpus}
    masks = {0: all_cpus}
    for proc in games.values():
        for i in range(41):
            tid = int(proc.name) + i
            (proc / 'task' / str(tid)).mkdir(parents=True)
            masks[tid] = {0} if i < 11 else all_cpus
    initial = masks.copy()
    def check_groups(expected):
        for proc, cpu in zip(games.values(), expected, strict=True):
            for i in range(41):
                assert masks[int(proc.name)+i] == ({cpu} if i < 11 else all_cpus)
    with (patch.object(u2, 'split_processes', side_effect=lambda states: {s: games[s] for s in reversed(states)}) as find,
          patch.object(u2, 'physical_cores', return_value=groups),
          patch.object(u2.os, 'sched_getaffinity', side_effect=masks.__getitem__),
          patch.object(u2.os, 'sched_setaffinity', side_effect=masks.__setitem__) as change,
          patch.object(u2.time, 'monotonic', return_value=0) as clock):
        for slots, expected in ((local, [0,2,4,6]), (local[:3], [0,2,4,0]), (local[1:], [0,0,2,4])):
            masks.update(initial)
            change.reset_mock()
            split = u2.SplitAffinity(slots)
            split.poll()
            check_groups(expected)
            assert change.call_count == 11 * (len(slots)-1)
        # One copy boots late. Late game threads must follow the correct
        # assignment past the initial process discovery deadline.
        masks.update(initial)
        find.side_effect = [dict(list(games.items())[:2]), dict(list(games.items())[2:])]
        split = u2.SplitAffinity(local)
        split.poll()
        check_groups([0,2,0,0])
        clock.return_value = 2
        split.poll()
        check_groups([0,2,4,6])
        for tid in (603, 707, 810):
            masks[tid] = {0}
        clock.return_value = 150
        split.poll()
        check_groups([0,2,4,6])
        # Respect an opt-out without preventing the other copies from moving.
        masks.update(initial)
        (games[local[1]]/'cwd/Scripts/NFSUnderground2.WidescreenFix.ini').write_text('[MISC]\nSingleCoreAffinity=0\n')
        find.side_effect = lambda states: {s: games[s] for s in states}
        split = u2.SplitAffinity(local)
        split.poll()
        check_groups([0,0,2,4])
        # A failed move rolls back just that game. The other player and its
        # future threads still get the separate core.
        masks.update(initial)
        def refuse_one(tid, mask):
            if tid == 705:
                raise PermissionError('test')
            masks[tid] = mask
        change.side_effect = refuse_one
        split = u2.SplitAffinity(local)
        split.poll()
        check_groups([0,0,0,4])
        masks[810] = {0}
        clock.return_value = 155
        split.poll()
        check_groups([0,0,0,4])


with TemporaryDirectory() as temp, ExitStack() as stack:
    root = Path(temp)
    games = root / 'windows'
    games.mkdir()
    names = ['Need for Speed - Underground 2.wine', 'NFSU2.pc', 'NFS Underground 2.wsquashfs']
    for name in names:
        rom = games / name
        if rom.suffix == '.wsquashfs':
            rom.touch()
        else:
            rom.mkdir()
        assert recipe_for(rom).adapter == u2.ADAPTER
        assert defaults(rom)['adapter'] == u2.ADAPTER
    assert {rom.name for rom in discover(games, u2.matches)} == set(names)
    assert not u2.matches(Path('Need for Speed Underground.wine'))
    assert not u2.matches(Path('Need for Speed Most Wanted 2005.wine'))
    assert not u2.matches(Path('NFSU2something.wine'))

    base = root / 'system'
    rom = games / names[0]
    profile = defaults(rom)
    network_keys = ('private_lan', 'controller_enter', 'all_race_types', 'lobby_refresh',
                    'auto_lan', 'auto_join_server', 'auto_join_race')
    assert u2.validate({}) == u2.validate({'private_lan': True}) == profile[u2.PROFILE]
    assert all(profile[u2.PROFILE][key] is True for key in network_keys)
    assert all(u2.lobby_flags(profile[u2.PROFILE], f'j{n}') == 13 for n in range(1, 7))
    manual = defaults(rom)
    manual[u2.PROFILE].update(dict.fromkeys(network_keys, False))
    save_profile(base, rom, manual)
    assert read_profile(base, rom)[u2.PROFILE] == manual[u2.PROFILE]
    assert u2.extra_options(profile[u2.PROFILE], 'j1') == {}
    assert u2.extra_options(profile[u2.PROFILE], 'j2') == {'Misc': {'EnableMusic': 0}}
    assert not private_lan_enabled(profile, 1)
    assert all(private_lan_enabled(profile, count) for count in (2, 3, 4))
    profile[u2.PROFILE]['private_lan'] = False
    save_profile(base, rom, profile)
    assert not private_lan_enabled(read_profile(base, rom), 2)
    profile[u2.PROFILE]['private_lan'] = True
    save_profile(base, rom, profile)

    native = base / 'batocera-wine'
    native.write_text('#!/bin/bash\n' + ''.join(
        f'{function}() {{\n'
        + '    (cd "${WINEPOINT}/${WINE_DIR}" && eval "${WINE_ENV}" printenv WINEDLLOVERRIDES)\n' * 2 + '}\n'
        for function in ('play_wine', 'play_pc', 'play_squashfs')
    ))
    (base / 'partydeck_nfsmw.py').touch()  # Stand-in for the launcher preflight.
    # Mixed-case filenames and Windows newlines are common in existing copies.
    original = (b'# server settings\r\nLAN_THROTTLE=30\r\nMASTER=1\r\n'
                b' #ADDR=unchanged comment\r\n addr = 192.0.2.2\r\n'
                b'[SERVER]\r\nPORT=9000\r\nTRUST_MATCH=192.0.2.2\r\n')
    for index in range(6):
        host = f'192.168.247.{11 + index}'
        player = base / f'j{index + 1}'
        prefix = player / 'prefix'
        game = prefix / 'drive_c' / 'Underground 2'
        game.mkdir(parents=True)
        (game / 'SPEED2.EXE').touch()
        (game / 'Server.DLL').touch()
        cfg = game / 'Server.cfg'
        cfg.write_bytes(original)
        if index == 0:
            with patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=''):
                assert nfs.install_hook(base, rom, player) is None
        with patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=host), \
                patch.object(nfs.shutil, 'which', return_value=str(native)), \
                patch.object(nfs.subprocess, 'run') as run:
            result = nfs.install_hook(base, rom, player)
        wrapper = player / 'batocera-wine-nfsu2'
        subprocess.run(['bash', '-n', str(wrapper)], check=True)
        assert wrapper.read_text().count(str(player / 'nfsu2-launch.json')) == 6
        assert 'dinput8=n,b' not in wrapper.read_text()
        run.assert_called_with(['mount', '--bind', str(wrapper), str(native)], check=True)

        # Exercise the CLI with a harmless stand-in for mount.
        mount = base / 'mount'
        mount.write_text('#!/bin/sh\n[ "$1" = --bind ] && test -f "$2" && test -f "$3"\n')
        mount.chmod(0o755)
        env = dict(os.environ, PATH=f'{base}:{os.environ["PATH"]}',
                   PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_PRIVATE_LAN_IP=host)
        command = [sys.executable, nfs.__file__, str(player / 'nfsu2-launch.json'), str(game), str(prefix)]
        done = subprocess.run(command, env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        patch_file = player / 'nfsu2-server.cfg'
        written = patch_file.read_bytes()
        assert written.startswith(b'PORT=9900\r\n')
        assert not any(line.strip().lower().startswith((b'addr', b'trust_match'))
                       for line in written.splitlines())
        assert b'192.0.2.2' not in written and b'PORT=9000' not in written
        assert b'LAN_THROTTLE=30\r\nMASTER=1\r\n #ADDR=unchanged comment\r\n' in written
        assert u2.server_settings(written.decode()).encode() == written
        assert cfg.read_bytes() == original
        assert nfs.finish_launch(result, 0) == 0

        env.pop('PARTYDECK_PRIVATE_LAN_IP')
        done = subprocess.run(command, env=env, capture_output=True, text=True)
        assert done.returncode == 1 and not result.exists()
        assert cfg.read_bytes() == original

        # Extra Options also works without a private LAN or LAN server files.
        profile[u2.PROFILE]['unlock_content'] = True
        save_profile(base, rom, profile)
        with patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP='', PARTYDECK_SCREEN_PLAYERS='2',
                        PARTYDECK_SESSION_SPLIT='vertical' if index < 2 else 'horizontal',
                        PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080'), \
                patch.object(nfs.shutil, 'which', return_value=str(native)), \
                patch.object(nfs.subprocess, 'run'):
            result = nfs.install_hook(base, rom, player)
        launch = json.loads((player / 'nfsu2-launch.json').read_text())
        assert launch['host'] is None
        assert ('Misc' in launch['extra_options']) == (index > 0)
        scripts = game / 'Scripts'
        scripts.mkdir()
        wide = scripts / 'NFSUnderground2.WidescreenFix.ini'
        original_ui = b'[MAIN]\r\nFEScale = 1.0\r\nAutoFitFE=1\r\nFixFOV=1\r\n'
        wide.write_bytes(original_ui)
        resizer = scripts / 'NFSU2HUDResizer.ini'
        resizer_ui = b'[GENERAL]\r\nHUDScale = 0.92\r\nFMVScale = 1.0\r\n'
        if index == 1:
            (scripts / 'NFSU2HUDResizer.asi').touch()
            resizer.write_bytes(resizer_ui)
            layout = scripts / 'NFSUnderground2.WidescreenFix.dat'
            layout_data = b'Tachometer_Pos_1 142 195 119 0.0\r\nLeaderboard_Pos_1 257 -182 119 1.0\r\nMiniMap_Pos_1 -223 70 -109 0.0\r\nOther 1 2 3 4'
            layout.write_bytes(layout_data)
        ini = scripts / u2.EXTRA_OPTIONS_INI
        settings = (b'[Hotkeys]\r\nUnlockAllThings = 116\r\n'
                    b'[Gameplay]\r\nUnlockAllThings = 0 // current status\r\n'
                    b'[Misc]\r\nEnableMusic = 1 // music\r\nEnableSound = 1\r\n')
        ini.write_bytes(settings)
        cfg.unlink()
        done = subprocess.run(command, env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        private_ui = player / wide.name
        if index == 1:
            assert (player / resizer.name).read_bytes() == resizer_ui.replace(b'0.92', b'0.600000')
            assert layout.read_bytes() == layout_data
            assert (player / layout.name).read_bytes() == layout_data.replace(b' 0.0', b' 105.00').replace(b' 1.0', b' -104.00')
            assert resizer.read_bytes() == resizer_ui
            assert b'HUDWidescreenMode=1' in private_ui.read_bytes()
        elif index == 0:
            assert private_ui.read_bytes() == original_ui.replace(b'1.0', b'0.666667').replace(b'FitFE=1', b'FitFE=0')
        else:
            assert not private_ui.exists()
        assert wide.read_bytes() == original_ui
        edited = (player / u2.EXTRA_OPTIONS_INI).read_text()
        assert '[Gameplay]\nUnlockAllThings = 1\n' in edited
        assert '[Hotkeys]\nUnlockAllThings = 116\n' in edited
        assert 'EnableSound = 1\n' in edited
        assert f'EnableMusic = {int(index == 0)}' in edited
        assert ini.read_bytes() == settings
        assert nfs.finish_launch(result, 0) == 0
        profile[u2.PROFILE]['unlock_content'] = False
        save_profile(base, rom, profile)

    assert u2.extra_options(dict(unlock_content=False, music_j1_only=False), 'j2') == {}
    for previous, refresh in [('manual', False), ('refresh', True), ('join', True)]:
        migrated = u2.validate(dict(lobby_assist=previous, host_create=True))
        assert migrated['lobby_refresh'] is refresh
        assert migrated['auto_lan'] and migrated['auto_join_server'] and migrated['auto_join_race']
        assert set(migrated) == defaults(rom)[u2.PROFILE].keys()
    assert not u2.validate(dict(lobby_assist='join', lobby_refresh=False))['lobby_refresh']
    profile[u2.PROFILE].update(auto_lan=False, lobby_refresh=True, auto_join_server=True, auto_join_race=True)
    save_profile(base, rom, profile)

    addresses = [f'192.168.247.{index}' for index in range(11, 17)]
    slots = [(f'j{index}', ip) for index, ip in enumerate(addresses, 1)]
    for slot, ip in [*slots, ('j2', '')]:
        peers = [address for address in addresses if address != ip] if ip else []
        with patch.dict(os.environ, {'PARTYDECK_PRIVATE_LAN_IP': ip, u2.LOBBY_PEERS: ','.join(peers)}), \
                patch.object(nfs.shutil, 'which', return_value=str(native)), patch.object(nfs.subprocess, 'run'):
            result = nfs.install_hook(base, rom, base / slot)
        launch = json.loads((base / slot / 'nfsu2-launch.json').read_text())
        assert launch['lobby_flags'] == (7 if ip else 0)
        assert launch['lobby_peers'] == peers
        assert nfs.finish_launch(result, 1) == 1

    # Default host mode wins over the previous any-peer join option. Every
    # guest receives J1 as its first peer, including in a six-player LAN.
    profile[u2.PROFILE]['auto_lan'] = True
    save_profile(base, rom, profile)
    for slot, ip in slots:
        peers = [address for address in addresses if address != ip]
        with patch.dict(os.environ, {'PARTYDECK_PRIVATE_LAN_IP': ip, u2.LOBBY_PEERS: ','.join(peers)}), \
                patch.object(nfs.shutil, 'which', return_value=str(native)), patch.object(nfs.subprocess, 'run'):
            result = nfs.install_hook(base, rom, base / slot)
        launch = json.loads((base / slot / 'nfsu2-launch.json').read_text())
        assert launch['lobby_flags'] == u2.AUTO_LAN | 5
        assert launch['lobby_peers'] == peers
        assert slot == 'j1' or launch['lobby_peers'][0] == addresses[0]
        result.unlink()

    # The plugin is present only in the new private scripts view. Existing
    # assets and the Extra Options mount are still visible through it.
    (game / 'DINPUT8.DLL').touch()
    assets = scripts / 'assets'
    assets.mkdir()
    compiled = Path(__file__).resolve().parents[1] / 'plugins' / u2.LOBBY_PLUGIN
    installed = base / 'plugins' / u2.LOBBY_PLUGIN
    installed.parent.mkdir()
    installed.write_bytes(compiled.read_bytes())
    (installed.parent / u2.FOV_PLUGIN).write_bytes((compiled.parent / u2.FOV_PLUGIN).read_bytes())
    view = root / 'appended-scripts'
    view.mkdir()
    with patch.object(u2, '__file__', str(base / 'partydeck_nfsu2.py')), \
            patch.object(u2, 'mkdtemp', return_value=str(view)), patch.object(u2.subprocess, 'run') as run:
        u2.configure_plugins(game, (prefix,), u2.AUTO_LAN | 5, 'j6', addresses[:5], 85, portrait=True)
    assert (view / 'partydeck-nfsu2-lobby.hud').read_bytes() == b'1\n'
    assert (view / 'partydeck-nfsu2-fov.ini').read_bytes() == b'[Camera]\r\nDegrees=85\r\n'
    assert (view / u2.FOV_PLUGIN).read_bytes() == (compiled.parent / u2.FOV_PLUGIN).read_bytes()
    assert (view / u2.LOBBY_PLUGIN).read_bytes() == compiled.read_bytes()
    assert (view / u2.LOBBY_PLUGIN).with_suffix('.cfg').read_bytes() == ('D\nJ6\n' + '\n'.join(addresses[:5]) + '\n').encode()
    assert not (scripts / u2.LOBBY_PLUGIN).exists()
    assert {tuple(call.args[0]) for call in run.call_args_list} == {
        ('mount', '--rbind', str(assets), str(view / assets.name)),
        ('mount', '--bind', str(ini), str(view / ini.name)),
        ('mount', '--bind', str(wide), str(view / wide.name)),
        ('mount', '--rbind', str(view), str(scripts)),
    }

    assert not (view / 'partydeck-nfsu2-lobby.net').exists()
    # With no kernel NAT, keep race routing even when every menu assistant
    # is off. Only a live search relay should supply nonzero ports.
    for ports in ([], [42001, 42002, 42003]):
        with patch.object(u2, '__file__', str(base / 'partydeck_nfsu2.py')), \
                patch.object(u2, 'mount_private_scripts') as mounted:
            u2.configure_plugins(game, (prefix,), 0, 'j2', [addresses[0], addresses[2]], ports=ports)
        files = mounted.call_args.args[1]
        assert files[u2.LOBBY_PLUGIN] == compiled.read_bytes()
        assert files['partydeck-nfsu2-lobby.cfg'].startswith(b'0\nJ2\n')
        assert struct.unpack('<6H', files['partydeck-nfsu2-lobby.net']) == tuple(ports + [0]*(6-len(ports)))
    for bad in ([42001], [42001, 42001], [100, 42001], [9900, 42001], [65536, 42001]):
        with patch.object(u2, '__file__', str(base / 'partydeck_nfsu2.py')), \
                patch.object(u2, 'mount_private_scripts') as mounted:
            try:
                u2.configure_plugins(game, (prefix,), 0, 'j2', addresses[:1], ports=bad)
            except ValueError:
                pass
            else:
                raise AssertionError(bad)
            mounted.assert_not_called()

    # Fixed dimensions must apply to the private INI alongside the portrait
    # menu scale, with only one bind and no edits to unrelated sections.
    fixed_ini = b'[MAIN]\r\nResX = 640\r\nResY = 480\r\nFEScale = 1\r\n[MISC]\r\nFPSLimit = -1\r\nSingleCoreAffinity = 1\r\n[Other]\r\nResX=640\r\n'
    wide.write_bytes(fixed_ini)
    for width, height in ((960, 1080), (1920, 540)):
        with patch.object(u2.subprocess, 'run') as mount, patch.object(u2, 'configure_plugins') as plugins:
            u2.apply_config(game, prefix, dict(player=player, width=width, height=height,
                                               ui_scale=2/3 if width == 960 else None))
        assert plugins.called == (width == 960)
        edited = (player / wide.name).read_text()
        assert f'ResX = {width}\nResY = {height}\n' in edited
        assert ('FEScale = 0.666667' in edited) == (width == 960)
        assert '[Other]\nResX=640\n' in edited
        assert 'FPSLimit = -1\nSingleCoreAffinity = 1\n' in edited
        assert wide.read_bytes() == fixed_ini
        assert [c.args[0][-1] for c in mount.call_args_list].count(str(wide)) == 1

    rom = games / names[2]
    profile = defaults(rom)
    profile[u2.PROFILE].update(campaign_coop=True, undercoop_autoplay=True,
                               unlock_content=True, auto_lan=False, lobby_refresh=False,
                               auto_join_server=False, auto_join_race=True)
    save_profile(base, rom, profile)
    assert 'campaign_coop' not in read_profile(base, rom)[u2.PROFILE]
    local, peer = '192.168.247.12', '192.168.247.11'
    player = base / 'j2'
    with patch.dict(os.environ, {'PARTYDECK_PRIVATE_LAN_IP': local, u2.LOBBY_PEERS: peer}), \
            patch.object(nfs.shutil, 'which', return_value=str(native)), patch.object(nfs.subprocess, 'run'):
        result = nfs.install_hook(base, rom, player)
    payload = json.loads((player / 'nfsu2-launch.json').read_text())
    assert payload['host'] == local
    assert payload['lobby_flags'] == 4 and payload['lobby_peers'] == [peer]
    assert payload['extra_options'] == {'Gameplay': {'UnlockAllThings': 1}, 'Misc': {'EnableMusic': 0}}
    wrapper = (player / 'batocera-wine-nfsu2').read_text()
    assert 'dinput8=n,b' not in wrapper and 'winepulse.drv' not in wrapper
    assert nfs.finish_launch(result, 0) == 1

    profile['nfsu2'].update(horizontal_fov=65, vertical_fov=85)
    save_profile(base, rom, profile)
    for split, count, expected in [('horizontal', '2', 65), ('vertical', '2', 85), ('vertical', '1', 0)]:
        width, height = (1920, 540) if split == 'horizontal' else (960, 1080)
        with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT=split, PARTYDECK_SCREEN_PLAYERS=count,
                        PARTYDECK_PLAYER_WIDTH=str(width), PARTYDECK_PLAYER_HEIGHT=str(height),
                        PARTYDECK_PRIVATE_LAN_IP=local, PARTYDECK_NFSU2_LOBBY_PEERS=peer,
                        PARTYDECK_NFSU2_LAN_PORTS='42100,42101'), \
                patch.object(nfs.shutil, 'which', return_value=str(native)), patch.object(nfs.subprocess, 'run'):
            result = nfs.install_hook(base, rom, player)
        payload = json.loads((player / 'nfsu2-launch.json').read_text())
        assert payload['driving_fov'] == expected
        assert payload['lan_ports'] == [42100, 42101]
        assert (payload['width'], payload['height']) == ((width, height) if count == '2' else (0, 0))
        assert ('VDESKTOP= &&' in (player / 'batocera-wine-nfsu2').read_text()) == (count == '2')
        result.unlink()

def tcp_table(*connections):
    lines = ['sl local_address rem_address st']
    for address, local_port, remote_port, state in connections:
        endpoint = struct.unpack('=I', socket.inet_aton(address))[0]
        lines.append(f'0: 00000000:{local_port:04X} {endpoint:08X}:{remote_port:04X} {state}')
    return '\n'.join(lines)


network = Mock(count=3, indices=range(3), holders=[SimpleNamespace(pid=100 + index) for index in range(3)])
network.address.side_effect = lambda index: f'192.168.247.{11 + index}'
with patch.object(network, 'command') as cmd:
    assert u2.has_nat(network)
    assert cmd.call_args.args == (0, ['iptables', '-w', '2', '-t', 'nat', '-S', 'OUTPUT'])
    for error in (FileNotFoundError(), subprocess.CalledProcessError(3, 'iptables'), subprocess.TimeoutExpired('iptables', 5)):
        cmd.side_effect = error
        assert not u2.has_nat(network)
routing = u2.RaceRouting(network)
local_server = tcp_table(('127.0.0.1', 49000, 9900, '01'))
to_j1 = tcp_table(('192.168.247.11', 49001, 9900, '01'))
to_j2 = tcp_table(('192.168.247.12', 49002, 9900, '01'))
assert u2.connected_lan_servers(tcp_table(
    ('192.168.247.12', 49002, 9900, '02'),
    ('192.168.247.11', 49001, 9900, '01'),
    ('192.168.247.13', 9900, 9900, '01'),
)) == {'192.168.247.11'}

with patch.object(u2, 'Path', return_value=Mock(read_text=Mock(side_effect=[local_server, to_j1, to_j1]))):
    routing.poll()
assert routing.targets == {1: '192.168.247.11', 2: '192.168.247.11'}
assert network.command.call_count == 6
assert network.command.call_args_list[2].args[1][-1] == '192.168.247.11:3658'
assert all(call.args[0] in (1, 2) for call in network.command.call_args_list)

network.command.reset_mock()
routing.next_poll = 0
with patch.object(u2, 'Path', return_value=Mock(read_text=Mock(side_effect=[to_j2, local_server, tcp_table()]))):
    routing.poll()
assert routing.targets == {0: '192.168.247.12', 2: '192.168.247.11'}
assert '/br0/route_localnet' in network.command.call_args_list[0].args[1][-1]
assert network.command.call_args_list[2].args[1][-1] == '192.168.247.12:3658'
assert network.command.call_args_list[3].args[1][5:7] == ['-D', 'OUTPUT']

# The same marker identifies a whole hosting session, including periods when
# the first local client temporarily reconnects. A listening socket alone, or
# J1 connected to a different player's server, must not invite guests.
with TemporaryDirectory() as temp:
    marker = Path(temp) / 'ready'
    watching = u2.RaceRouting(network, host_marker=marker)
    listening = tcp_table(('0.0.0.0', 9900, 0, '0A'))
    def observe_host(table):
        watching.next_poll = 0
        with patch.object(u2, 'Path', return_value=Mock(read_text=Mock(side_effect=[table, tcp_table(), tcp_table()]))):
            watching.poll()
    observe_host(listening + '\n' + to_j2.splitlines()[1])
    assert not marker.exists()
    observe_host(listening + '\n' + local_server.splitlines()[1])
    assert marker.is_file()
    os.utime(marker, (1, 1))
    observe_host(listening)
    observe_host(listening + '\n' + local_server.splitlines()[1])
    assert marker.stat().st_mtime == 1
    observe_host(tcp_table())
    assert not marker.exists()
    observe_host(listening + '\n' + local_server.splitlines()[1])
    assert marker.stat().st_mtime > 1
    marker.unlink()
    network.command.reset_mock()
    watching = u2.RaceRouting(network, host_marker=marker, use_plugin=True)
    observe_host(listening + '\n' + to_j1.splitlines()[1])
    assert marker.exists()
    observe_host(tcp_table())
    assert not marker.exists()
    network.command.assert_not_called()

routing = u2.RaceRouting(network)
network.command.reset_mock()
network.command.side_effect = [None, None, subprocess.CalledProcessError(1, 'iptables'), None]
with patch.object(u2, 'Path', return_value=Mock(read_text=Mock(side_effect=[local_server, to_j1, tcp_table()]))):
    routing.poll()
assert routing.targets == {}
assert routing.disabled == {1}
assert network.command.call_args.args[1][5:7] == ['-D', 'POSTROUTING']
print('Underground 2: discovery, native hook, configuration isolation and race routing verified.')
