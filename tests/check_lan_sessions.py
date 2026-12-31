"""Plan each catalog game on both PCs without Gamescope, downloads or a ROM."""
from contextlib import ExitStack, nullcontext, redirect_stdout
import importlib
import io
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_lan as lan
import lan_fixture
import partydeck_es as es
import partydeck_couch as couch
import partydeck_d2rloader as d2r
from partydeck_catalog import COMMON
from partydeck_profiles import save_profile, read_profile
from partydeck_bo2 import PROFILE_KEYS, SELECTABLE_MODES, T5_REMOTE_JOIN, PUBLISH_DISPLAY

coop = importlib.import_module('partydeck-batocera-coop')


def check_display(launch, call, profile, total):
    """Build the real Gamescope command, stopping before hardware access."""
    count = call.kwargs['screen_count']
    adapter = profile.get('adapter')
    if adapter == 'fable3-coop':
        profile[adapter].update(fov=80, text_scale=125, portrait_menu_scale=120)
    if adapter == 'd2rloader':
        profile[adapter]['fine_zoom'] = 4
    with (patch.dict(os.environ, {coop.bo3.PAIR_ENV: '1'}),
          patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
          patch('partydeck_profiles.read_profile', return_value=profile),
          patch.object(coop, 'sandbox_arguments', return_value=[]),
          patch.object(coop, 'dying_seat', return_value=([], '')),
          patch.object(coop.element, 'controls', return_value=nullcontext(Mock(nodes=[]))),
          patch.object(coop, 'start_compositor') as start,
          redirect_stdout(io.StringIO())):
        orientations = (call.kwargs['split'],) if adapter == 'fh2' else ('vertical', 'horizontal')
        for orientation in orientations:
            launch(*call.args, **(call.kwargs | {'exit_state': None, 'split': orientation}))
            args, env = start.call_args.args[:2]
            assert (env.get('PARTYDECK_TWO_PC') == '1') == (profile['play_mode'] == 'lan'), adapter
            assert env['PARTYDECK_SCREEN_PLAYERS'] == str(count)
            assert env['PARTYDECK_SESSION_PLAYERS'] == str(1 if adapter == 'black-ops-3' else total)
            assert env['PARTYDECK_SESSION_SPLIT'] == (orientation if count > 1 else '')
            assert (env.get(coop.bo3.JOIN_ENV) == '1') == (adapter == coop.bo3.ADAPTER
                    and profile['play_mode'] == 'lan' and not call.kwargs['network'].link.host)
            assert (env.get(coop.bo3.PAIR_ENV) == '1') == (adapter == coop.bo3.ADAPTER
                    and profile['play_mode'] == 'lan' and 1 <= len(call.kwargs['network'].link.slots) <= 2)
            if adapter == 'fh2':
                assert args[args.index(coop.fh2.RELAY)+1] == '192.168.247.11'
                assert args[args.index(coop.fh2.RUNNER)+1] == 'GE-Proton11-16-UMU'
                assert args[args.index('UMU_DIRECT_GAME')+1] == '1'
                width, height = call.args[5][2:]
                assert args[args.index('-W')+1] == env['PARTYDECK_PLAYER_WIDTH'] == str(width)
                assert args[args.index('-H')+1] == env['PARTYDECK_PLAYER_HEIGHT'] == str(height)
                if count == 1:
                    expected = {'auto': (1920, 1080), '900': (1600, 900), 'keep': None}
                    render = expected[profile['fh2']['render_resolution']]
                else:
                    render = ((1280, 720) if count > 2 else
                              (2560, 720) if orientation == 'horizontal' else (960, 1080))
                if render is None:
                    assert '-w' not in args and '-h' not in args and '-S' not in args
                else:
                    assert args[args.index('-w')+1] == str(render[0])
                    assert args[args.index('-h')+1] == str(render[1])
                    assert args[args.index('-S')+1] == 'fit'
            if adapter == 'nfsu2-lan':
                assert ('-S' in args and args[args.index('-S')+1] == 'fit') == (count == 2)
                assert '--nested-refresh' not in args and '--nested-unfocused-refresh' not in args
                assert not any('d3d9.presentInterval' in str(item) for item in args)
                ports = call.kwargs['nfsu2_ports']
                assert (coop.NFSU2_LAN_PORTS in args) == (ports is not None)
                if ports is not None:
                    assert args[args.index(coop.NFSU2_LAN_PORTS)+1] == ','.join(map(str, ports))
            if adapter == 'nfsmw-lan':
                key = 'PARTYDECK_NFSMW_TOGETHER_HOST'
                assert key not in env
                assert (key in args) == (call.kwargs['mw_mode'] == 'together')
                if key in args:
                    assert args[args.index(key)+1] == '192.168.247.11'
            if adapter == 'dying-light':
                assert args[args.index(coop.dying.HOST_ENV)+1] == '1'
                assert (coop.dying.JOIN_ENV in args) == profile[adapter]['auto_join']
                if profile[adapter]['auto_join']:
                    assert args[args.index(coop.dying.JOIN_ENV)+1] == '1'
            if adapter in SELECTABLE_MODES:
                enabled = call.kwargs['bo2_settings']['automatic_join']
                assert (PUBLISH_DISPLAY in env) == enabled
                assert (T5_REMOTE_JOIN in env) == (enabled and profile['play_mode'] == 'lan'
                                                   and not call.kwargs['network'].link.host and
                                                   call.kwargs['bo2_settings']['mode'] == 't5sp')
                if T5_REMOTE_JOIN in env:
                    expected = 'terminal' if call.kwargs['join_terminal'] else 'startup'
                    assert env[T5_REMOTE_JOIN] == expected
                if call.kwargs['join_terminal'] is not None:
                    with patch.object(coop.subprocess, 'Popen') as wine:
                        launch(*call.args, **call.kwargs)
                        wine.assert_called_once()
                        assert '_await-display' in wine.call_args.args[0]
                        assert wine.call_args.kwargs['stdin'] == call.kwargs['join_terminal'].slave
            if adapter == 'fable3-coop':
                for key, value in (('FOV', '0'), ('TEXT_SCALE', '100'), ('PORTRAIT_MENU_SCALE', '100')):
                    assert args[args.index('PARTYDECK_FABLE3_' + key) + 1] == value
                assert coop.fable3.PEER in args
            if adapter == 'd2rloader':
                zoom = '3' if count == 2 and orientation == 'horizontal' else '4' if count > 1 else None
                assert env.get('PARTYDECK_D2R_ZOOM') == zoom
                assert env['PARTYDECK_D2R_HOST'] == '192.168.247.11'
                assert ('PARTYDECK_D2R_HORIZONTAL' in env) == (count == 2 and orientation == 'horizontal')
                assert ('PARTYDECK_D2R_ULTRAWIDE' in env) == (
                    call.kwargs['d2r_ultrawide'] and count == 2 and orientation == 'horizontal')
                assert env['PARTYDECK_D2R'] == 'automatic'


def session(adapter, host, seats, remote, *, automatic=False, pad_count=None, keyboard=False,
            allow_keyboard=True, input_mode='auto', early=False, zombies=False, auto_join=True, no_pty=False,
            wide=False, peer_wide=False, pinned=None, expect_wide_runtime=False, via_es=False, mw_mode=None):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        def mock(target, *args, **kwargs):
            return stack.enter_context(patch(target, *args, **kwargs))

        base = Path(tmp)
        stack.enter_context(patch.object(es, 'CONFIG', base/'batocera.conf'))
        rom = base/'Game.wine'
        rom.mkdir()
        profile = couch.Model(base, rom).data
        choice = 'auto' if automatic else str(seats)
        split_only = remote == 0
        orientation = 'horizontal' if wide else 'vertical'
        profile.update(play_mode='split' if split_only else 'lan', lan_players=choice, players='4', split=orientation,
                       keyboard_player=allow_keyboard, input=input_mode,
                       adapter=adapter, lan_role='host' if host else 'guest', lan_code=lan.new_code())
        if early:
            profile['lan_start'] = 'early'
        if adapter == d2r.ADAPTER:
            # Old profiles can request the opposite of the current screen layout.
            profile[adapter]['horizontal_ultrawide'] = not wide
        profile['borderlands-goty'].update(private_matchmaking=host, host_player=2)
        if adapter in SELECTABLE_MODES:
            profile[PROFILE_KEYS[adapter]]['automatic_join'] = auto_join
        if adapter == 'black-ops-2' and zombies:
            profile['bo2']['zombie_bots'] = 1
        profile['sm64coopdx']['host_player'] = 2
        if adapter == 'nfsmw-lan' and not auto_join:
            profile['nfsmw']['auto_lan'] = False
        profile['dying-light'].update(private_lan=False, auto_join=auto_join, host_player=2)
        save_profile(base, rom, profile)
        if adapter == 'standard':
            profile.pop('adapter')
            save_profile(base, rom, profile)
        if via_es:
            # Opposite saved choices. Host inherits the system, guest uses
            # explicit game keys. Exercise the normal launcher and Wine plan.
            save_profile(base, rom, profile | dict(play_mode='split', lan_role='guest' if host else 'host'))
            global_code = lan.save_global_code(base, lan.new_code())
            es.CONFIG.write_text('windows-party.party_play_mode=lan\nwindows-party.party_lan_role=host\n')
            if not host:
                es.write({'lan_role':'guest'}, rom)
        mode = SELECTABLE_MODES.get(adapter, (None,))[int(zombies)]
        link = lan.Link(Mock(), host, seats, remote, b'k'*32)
        link.remote.update(paired=True, mode=mode, launch=True, quick_join=auto_join)
        if adapter == 'nfsmw-lan':
            if mw_mode is None:
                mw_mode = 'together' if link.total > 4 else 'lan'
            link.remote['mode'] = mw_mode
        if adapter == d2r.ADAPTER:
            if pinned is not None:
                link.remote['d2r_runtime'] = pinned
            else:
                link.remote['d2r_wide'] = peer_wide
        parallel_t6 = adapter == 'black-ops-2' and not split_only
        if parallel_t6:
            # The other PC is still preparing its client after verification.
            del link.remote['launch']
            pending_mode = not host and not automatic
            if pending_mode:
                del link.remote['mode']
            wait = link.wait

            def wait_for_peer(key, pump, **kwargs):
                assert key not in ('launch', 'match'), key
                if key == 'mode':
                    link.remote['mode'] = mode
                return wait(key, pump, **kwargs)

            link.wait = wait_for_peer
        # Guests must launch even before J1 starts a map.
        if no_pty:
            mock('partydeck_bo2.guest_terminal', side_effect=lambda: nullcontext(None))
        pairing = mock('partydeck_lan.connected', return_value=nullcontext(link))
        waiting = mock('partydeck_lan.waiting', side_effect=lambda *args, **kwargs: nullcontext(lambda: None))
        listen = mock('partydeck_lan.OpenHost.start', autospec=True)
        stack.enter_context(patch.dict(os.environ, WAYLAND_DISPLAY='wayland-0', PARTYDECK_PRIVATE_LAN='' if split_only else '0'))
        mock('partydeck_bottles.ROOT', base/'bottles')
        mock('partydeck_virtual_input.probe', return_value=False)
        managed = mock('partydeck_managed_mods.prepare')
        ultrawide = mock('partydeck_d2rloader.prepare_ultrawide')
        startup = mock('partydeck_bo3.Startup')
        bo3_join = mock('partydeck_bo3.GuestJoin')
        bo3_host = mock('partydeck_bo3.HostMatch')
        bo3_provision = mock('partydeck_bo3.provision')
        monitor = mock('partydeck_bo2.AutoJoin')
        wait_map = mock('partydeck_bo2.wait_zombies_map', return_value=3)
        mock('partydeck_bo2.startup_ready', return_value=True)
        client = mock('partydeck_plutonium.prepare')
        bots = mock('partydeck_bo2.prepare_t6_zombie_bots')
        select = mock('partydeck_couch.choose_bo2_mode', return_value=mode)
        campaign = mock('partydeck_couch.choose_l4d2_session', return_value={'campaign':'menu'})
        mock('partydeck_fable3.prepare_dependency')
        mw_prepare = mock('partydeck_nfsmw.prepare_multiplayer')
        mw_select = mock('partydeck_couch.choose_nfsmw_mode', return_value=mw_mode)
        mw_lan = mock('partydeck_controls.MostWantedLAN')
        mock('partydeck_element_td2.prepare_invites')
        goldberg = mock('partydeck_dependencies.prepare_goldberg')
        sdk = mock('partydeck_autoconnect.prepare_sdk')
        mock('partydeck_autoconnect.bl2_owns_port', return_value=False)
        race_routing = mock('partydeck_nfsu2.RaceRouting')
        affinity = mock('partydeck_nfsu2.SplitAffinity')
        nat = mock('partydeck_nfsu2.has_nat', return_value=host)
        relay = mock('partydeck_nfsu2_lobby.LobbySearchRelay')
        ports = {i: tuple(42000 + 10*i + j for j in range(link.total)) for i in link.slots}
        relay.return_value.ports = ports
        mock('partydeck_story_coop.prepare_game_skin', return_value='')
        mock('partydeck_story_skins.prepare')
        story = mock('partydeck_story_coop.start_server')
        mock('partydeck_story_coop.stop_server')
        celeste = mock('partydeck_celestenet.start_server')
        join = mock('partydeck_celestenet.start_join')
        mock('partydeck_celestenet.stop')
        mock('partydeck_mono.prepare_mono')
        mock('partydeck_d2rloader.sync_readiness')
        if adapter == 'fh2':
            mock('partydeck_fh2.provision', return_value='GE-Proton11-16-UMU')
            mock('partydeck_fh2_assets.prepare')
        network = mock('partydeck_private_lan.PrivateLAN').return_value
        if parallel_t6:
            client.side_effect = lambda *_: network.verify_link.assert_called_once()
        network.holders = [Mock(pid=i+50) if i in link.slots else None for i in range(link.total)]
        network.address.side_effect = lambda i: f'192.168.247.{11 + i}'
        network.link = None if split_only else link
        network.count = link.total
        network.child_prefix.return_value = []
        if pad_count is None:
            pad_count = seats
        pads = [coop.Device(base/str(i), coop.GAMEPADS, str(i), base/'sys') for i in range(pad_count)]
        keys = [coop.Device(base/tag, tag, tag, base/'sys') for tag in (coop.KEYBOARDS, coop.MICE)]
        detected = pads + keys if keyboard else pads
        for owner, name, value in (
            (coop, 'PARTY_SAVES', base/'saves'), (coop, 'primary_monitor', Mock(return_value=(0,0,1920,1080))),
            (coop, 'read_input_devices', Mock(return_value=detected)),
            (coop, 'graphics_environment', Mock(return_value={})), (coop, 'stop_players', Mock()),
            (coop, 'session_result', Mock(return_value=0)), (coop.shutil, 'which', Mock(return_value='/tool')),
            (coop.subprocess, 'run', Mock(return_value=Mock(returncode=0))), (coop.signal,'signal',Mock())):
            stack.enter_context(patch.object(owner, name, value))
        launch = coop.start_player
        routed = stack.enter_context(patch.object(coop, 'reconnect_players', side_effect=lambda seats, *args, **kw: seats))
        start = stack.enter_context(patch.object(coop, 'start_player'))
        with redirect_stdout(io.StringIO()):
            count = str(seats) if split_only else '4'
            assert coop._run_session(base, base, rom, rom, count, orientation, input_mode, party=True) == 0
        coop.read_input_devices.assert_called_once()
        if adapter == coop.bo3.ADAPTER:
            bo3_provision.assert_called_once_with(base, link=None if split_only else link)
        if adapter == coop.bo3.ADAPTER and host and not split_only:
            bo3_host.assert_called_once()
            assert startup.return_value.join is bo3_host.return_value
            assert bo3_host.call_args.args[1] == start.call_args.args[1]
            assert bo3_host.call_args.args[3] is network
        else:
            bo3_host.assert_not_called()
        if adapter == coop.bo3.ADAPTER and not host and not split_only:
            bo3_join.assert_called_once()
            assert link.local['launch']
            bo3_join.return_value.wait.assert_not_called()
            assert startup.return_value.join is bo3_join.return_value
            assert bo3_join.call_args.args[1] == start.call_args.args[1]
            assert bo3_join.call_args.args[2:4] == (link.token, network)
        else:
            bo3_join.assert_not_called()
        routed.assert_called_once()
        assert routed.call_args.kwargs['adapter'] == adapter
        assert routed.call_args.args[1] == (0 if host or split_only or adapter == coop.bo3.ADAPTER else remote)
        assert 'trace' not in routed.call_args.kwargs
        assert routed.call_args.args[2] is detected
        if adapter == 'nfsu2-lan':
            if 2 <= seats <= 4:
                affinity.assert_called_once()
                assert [s.parent.name for s in affinity.call_args.args[0]] == [f'j{i+1}' for i in link.slots]
                affinity.return_value.poll.assert_called()
            else:
                affinity.assert_not_called()
            nat.assert_called_once_with(network)
            relay.assert_called_once_with(network, use_plugin=not host)
            relay.return_value.start.assert_called_once()
            relay.return_value.close.assert_called_once()
            for index, call in zip(link.slots, start.call_args_list, strict=True):
                assert call.kwargs['nfsu2_ports'] == (None if host else ports[index])
                race_routing.assert_called_once_with(network, host_marker=call.kwargs['nfsu2_ready'] / 'ready',
                                                     use_plugin=not host)
        else:
            affinity.assert_not_called()
            nat.assert_not_called()
            relay.assert_not_called()
        if adapter == 'nfsmw-lan':
            race_routing.assert_not_called()
            mw_prepare.assert_called_once_with(base, mw_mode)
            assert mw_select.call_count == int(host)
            if host and not split_only:
                assert link.local['mode'] == network.link.setup['mode'] == mw_mode
            for call in start.call_args_list:
                assert call.kwargs['mw_mode'] == mw_mode
                check_display(launch, call, profile, link.total)
            assert read_profile(base, rom)['nfsmw']['multiplayer'] == 'ask'
        if adapter == 'nfsmw-lan' and mw_mode == 'lan' and auto_join and 2 <= link.total <= 4:
            mw_lan.assert_called_once()
            states, bridge = mw_lan.call_args.args
            assert bridge is network
            assert [state.parent.name for state in states] == [f'j{i+1}' for i in link.slots]
            mw_lan.return_value.start.assert_called_once()
            mw_lan.return_value.close.assert_called_once()
        else:
            mw_lan.assert_not_called()
        if adapter == d2r.ADAPTER:
            local_wide = wide and seats == 2
            shared_wide = expect_wide_runtime or (early and host)
            managed.assert_called_with(base, adapter, d2r_wide=shared_wide, required=not split_only)
            assert ultrawide.called == (local_wide and shared_wide)
            assert all(call.kwargs['d2r_ultrawide'] == ultrawide.called for call in start.call_args_list)
            if not split_only:
                if not (host and early):
                    assert link.local['d2r_wide'] is local_wide
                if host:
                    runtime = d2r.D2R_WIDE_RUNTIME if shared_wide else d2r.D2R_RUNTIME
                    assert listen.call_args.args[0].setup['d2r_runtime'] == runtime
            assert 'horizontal_ultrawide' not in read_profile(base, rom)[adapter]
        active = mode is not None and auto_join
        if parallel_t6:
            assert link.local['launch'] and 'match' not in link.remote
            client.assert_called_once_with(base, 't6zm' if zombies else 't6mp')
            assert bots.called == (zombies and host and link.total < 4)
            # Pairing and the LAN check suffice when the mode is already known.
            assert waiting.call_count == 2 + int(pending_mode)
        delayed = mode == 't5sp' and active and not host and no_pty
        if active:
            terminals = {c.args[1]: c.kwargs['join_terminal'] for c in start.call_args_list
                         if c.args[1].name != 'j1'}
            assert monitor.call_args.kwargs['terminals'] == terminals
            assert len(terminals) == seats - int(host)
            monitor.return_value.start.assert_called_once()
            if no_pty:
                assert terminals and all(t is None for t in terminals.values())
            else:
                assert all(terminals.values())
                assert len({t.slave for t in terminals.values()}) == len(terminals)
                assert 'match' not in link.remote
            if not split_only:
                monitor.return_value.use_link.assert_called_once_with(network.link, startup_map=3 if delayed else None)
        if active and not split_only and (not host or mode == 't5sp'):
            slots = range(seats, link.total) if host else link.slots
            assert link.local['launch'] and set(link.game_udp.players.values()) == {f'j{i+1}' for i in slots}
        else:
            assert link.game_udp is None
        if delayed:
            wait_map.assert_called_once()
        else:
            wait_map.assert_not_called()
        if split_only:
            pairing.assert_not_called()
            waiting.assert_not_called()
            monitor.return_value.use_link.assert_not_called()
            network.start.assert_called_once()
            network.verify_link.assert_not_called()
            network.close.assert_called_once()
            assert monitor.called == active and start.call_count == seats
            for i, call in enumerate(start.call_args_list):
                assert (call.kwargs['join_terminal'] is not None) == (active and i > 0 and not no_pty)
                check_display(launch, call, profile, seats)
            return
        if early and host and adapter in lan.OPEN_HOSTS:
            waiting.assert_not_called()
            pairing.assert_not_called()
            network.verify_link.assert_not_called()
            listen.assert_called_once()
            opened, bridge = listen.call_args.args
            assert bridge is network and opened.stopped.is_set()
            assert opened.total == min(lan.capacity(adapter), seats + 4)
            assert opened.slots == range(seats) and opened.profile['lan_players'] == str(seats)
            assert start.call_count == seats
            for i, call in enumerate(start.call_args_list):
                assert call.args[1].name == f'j{i+1}'
                assert call.kwargs['session_token'] == opened.token
                assert call.kwargs['screen_count'] == seats
                assert call.kwargs['network_index'] == i
            assert read_profile(base, rom)['lan_players'] == choice
            network.close.assert_called_once()
            return
        if host:
            listen.assert_called_once_with(network.link, network)
            assert network.link.peer is link and network.link.token == link.token
            assert network.link.total == link.total and network.link.slots == link.slots
            assert network.link.setup['return_seats'] == remote and network.link.stopped.is_set()
            if mode:
                assert network.link.setup['mode'] == mode
            if adapter == 'dying-light':
                assert network.link.setup['quick_join'] is auto_join
            if adapter == 'hollowknight-hkmultiplayer':
                assert network.link.setup['hk_room'] == os.environ['PARTYDECK_HKMULTIPLAYER_CODE']
        else:
            listen.assert_not_called()
        pairing.assert_called_once()
        assert pairing.call_args.args[0]['lan_role'] == ('host' if host else 'guest')
        if via_es:
            assert pairing.call_args.args[0]['lan_pairing'] == 'code'
            assert pairing.call_args.args[0]['lan_code'] == global_code
            assert global_code not in es.CONFIG.read_text()
        requested = pairing.call_args.kwargs
        assert pairing.call_args.args[0]['lan_players'] == choice
        initial = seats
        if automatic and adapter != 'fable3-coop':
            use_keys = keyboard and allow_keyboard and (pad_count < 2 or input_mode != 'auto')
            initial = min(4, pad_count + int(use_keys))
            assert requested['extra_second'] == (use_keys and initial == 2 and input_mode == 'auto')
        assert requested['detected'] == initial
        stored = read_profile(base, rom)
        assert stored['lan_players'] == choice and stored['players'] == '4'
        if adapter == 'borderlands-goty':
            actual = pairing.call_args.args[0][adapter]
            assert actual['private_matchmaking'] and actual['host_player'] == 1
            assert stored[adapter]['private_matchmaking'] is host and stored[adapter]['host_player'] == 2
            goldberg.assert_called_once()
            sdk.assert_called_once()
        network.start.assert_called_once()
        network.verify_link.assert_called_once()
        network.close.assert_called_once()
        native = adapter == 'black-ops-3'
        assert start.call_count == (1 if native else seats)
        if keyboard:
            needs_keys = allow_keyboard and (seats > pad_count or input_mode != 'auto')
            key_seat = 0 if seats == 1 or input_mode == 'clavier-j1' else 1
            for i, call in enumerate(start.call_args_list):
                assert (call.args[4] == keys) == (needs_keys and i == key_seat)
        for i, call in enumerate(start.call_args_list):
            slot = 'j1' if native else f'j{link.offset+i+1}'
            assert call.args[1].name == call.kwargs['saves'].name == slot
            assert call.kwargs['network_index'] == link.offset + i
            assert (call.kwargs['join_terminal'] is not None) == (active and slot != 'j1' and not no_pty)
            assert call.kwargs['player_count'] == (1 if native else seats + remote)
            assert call.kwargs['screen_count'] == (1 if native else seats)
            expected = [(0,0,1920,1080)] if seats == 1 or native else (
                [(0,0,1920,540), (0,540,1920,540)] if seats == 2 and wide else
                [(0,0,960,1080), (960,0,960,1080)] if seats == 2 else
                [(0,0,960,540), (960,0,960,540), (0,540,960,540), (960,540,960,540)])
            assert call.args[5] == expected[i]
            assert call.kwargs['session_token'] == link.token
            if automatic and not keyboard and remote <= 2:
                check_display(launch, call, stored, link.total)
                if adapter == 'fh2' and seats == 1 and via_es:
                    assert stored['fh2']['render_resolution'] == 'auto'
                    for resolution in ('900', 'keep'):
                        with patch.dict(stored['fh2'], render_resolution=resolution):
                            check_display(launch, call, stored, link.total)
            if mode:
                assert call.kwargs['bo2_settings']['mode'] == mode
        assert select.called == (host and mode is not None)
        assert campaign.called == (host and adapter == 'l4d2-goldberg')
        assert story.called == (host and adapter == 'ocarina-story-coop')
        assert celeste.called == (host and adapter == 'celestenet')
        if adapter == 'celestenet':
            assert [c.args[1] for c in join.call_args_list] == list(link.slots)
        assert read_profile(base, rom)['sm64coopdx']['host_player'] == 2


# The SSH diagnostic detects the same inputs without opening a game. Reject
# an empty local setup before creating any sockets or private namespaces.
with ExitStack() as stack:
    root = Path('/tmp')
    devices = [coop.Device(root/tag, tag, tag, root) for tag in (coop.GAMEPADS, coop.KEYBOARDS, coop.MICE)]
    inputs = stack.enter_context(patch.object(coop, 'read_input_devices', return_value=devices))
    pairing = stack.enter_context(patch.object(lan, 'connected', return_value=nullcontext(Mock(total=3))))
    net = stack.enter_context(patch('partydeck_private_lan.PrivateLAN')).return_value
    stack.enter_context(patch.object(lan.time, 'sleep'))
    for pads_only, count in ((False,2), (True,1)):
        lan_fixture.diagnose('guest', players='auto', pads_only=pads_only)
        assert pairing.call_args.kwargs['detected'] == count
        assert net.verify_link.call_args.kwargs['all_players']
    inputs.return_value = []
    pairing.reset_mock()
    try:
        lan_fixture.diagnose('host', players='auto')
        raise AssertionError('no local controls')
    except ValueError:
        pass
    pairing.assert_not_called()


session('nfsmw-lan', True, 4, 0)
session('nfsmw-lan', True, 1, 2)
session('nfsmw-lan', False, 2, 1)
session('nfsmw-lan', False, 2, 2, auto_join=False)
session('nfsmw-lan', True, 2, 0, mw_mode='together')
session('nfsmw-lan', True, 1, 2, mw_mode='together')
session('nfsmw-lan', False, 2, 1, mw_mode='together')
session('nfsmw-lan', False, 4, 4, mw_mode='together')
for invalid in ('lan', 'anything'):
    try:
        session('nfsmw-lan', False, 3, 2, mw_mode=invalid)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid mode or race with five players')
cases = 0
for wide in (False, True):
    session('fh2', True, 2, 0, automatic=True, wide=wide)
    session('fh2', False, 2, 1, automatic=True, wide=wide)
    cases += 2
for local in (2, 3, 4):
    session('nfsu2-lan', True, local, 0)
    cases += 1
for adapter in ['standard', *(game.adapter for game in COMMON)]:
    for host in (True, False):
        session(adapter, host, 1, 1, automatic=True, via_es=True)
        cases += 1
        if lan.capacity(adapter) >= 4:
            session(adapter, host, 2, 2, automatic=True, via_es=True)
            cases += 1
        for seats, remote in ((a,b) for a in range(1,5) for b in range(1,5)):
            if seats + remote > lan.capacity(adapter):
                continue
            for automatic in (False, True):
                session(adapter, host, seats, remote, automatic=automatic)
                cases += 1

for host in (True, False):
    for game, seats, remote, pads, keys, allow, inputs in (
        ('sm64coopdx', 1, 2, 0, True, True, 'auto'),
        ('sm64coopdx', 2, 1, 1, True, True, 'auto'),
        ('sm64coopdx', 1, 4, 1, True, False, 'auto'),
        ('sm64coopdx', 4, 4, 6, False, True, 'auto'),
        ('dying-light', 1, 3, 1, True, True, 'auto'),
        ('borderlands2', 1, 3, 2, True, True, 'clavier-j2'),
        ('borderlands2', 2, 2, 4, False, True, 'auto'),
        ('dont-starve-together', 3, 3, 4, False, True, 'auto'),
        ('fable3-coop', 1, 1, 3, False, True, 'auto'),
    ):
        session(game, host, seats, remote, automatic=True, pad_count=pads, keyboard=keys,
                allow_keyboard=allow, input_mode=inputs)
        cases += 1
for game in SELECTABLE_MODES:
    for zombies in (True, False):
        for enabled, no_pty in ((True, False), (False, False), (True, True)):
            for local in (2, 4):
                session(game, True, local, 0, zombies=zombies, auto_join=enabled, no_pty=no_pty)
            session(game, False, 2, 2, automatic=True, zombies=zombies, auto_join=enabled, no_pty=no_pty)
            cases += 3
    for host in (True, False):
        for local, remote in ((1,1), (2,1), (1,2), (2,2), (3,1), (1,3)):
            session(game, host, local, remote, automatic=True, zombies=True)
            cases += 1
        session(game, host, 1, 1, automatic=True, zombies=True, auto_join=False)
        cases += 1
for game in sorted(lan.OPEN_HOSTS):
    for local in (1, 2):
        session(game, True, local, 1, early=True, automatic=True)
        cases += 1
    session(game, False, 1, 2, early=True)
    cases += 1
session('borderlands-goty', True, 3, 1, early=True, automatic=True, pad_count=4)
for hosting in (True, False):
    session('dying-light', hosting, 2, 2, automatic=True, auto_join=False)
    cases += 1
session('dying-light', True, 1, 1, early=True)
cases += 2
# One fullscreen PC and one horizontal split, in either direction.
for host in (True, False):
    session(d2r.ADAPTER, host, 1, 2, automatic=True, wide=True, peer_wide=True, expect_wide_runtime=True)
    session(d2r.ADAPTER, host, 2, 1, automatic=True, wide=True, expect_wide_runtime=True)
    session(d2r.ADAPTER, host, 1, 1, automatic=True, wide=True)
    session(d2r.ADAPTER, host, 2, 2, automatic=True, wide=True, peer_wide=True, expect_wide_runtime=True)
    session(d2r.ADAPTER, host, 2, 2, automatic=True, peer_wide=True, expect_wide_runtime=True)
    cases += 5
session(d2r.ADAPTER, True, 2, 0, wide=True, expect_wide_runtime=True)
for seats in (3, 4):
    session(d2r.ADAPTER, True, seats, 0, wide=True)
    cases += 1
session(d2r.ADAPTER, True, 1, 2, early=True)
for pinned in (d2r.D2R_WIDE_RUNTIME, d2r.D2R_RUNTIME):
    use_wide = pinned == d2r.D2R_WIDE_RUNTIME
    session(d2r.ADAPTER, False, 2, 1, wide=True, pinned=pinned, automatic=True, expect_wide_runtime=use_wide)
    session(d2r.ADAPTER, False, 1, 2, pinned=pinned, automatic=True, expect_wide_runtime=use_wide)
cases += 6
print(f'LAN: {cases} simulated starts across {len(COMMON)+1} adapters passed.')
