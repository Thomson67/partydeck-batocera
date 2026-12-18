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
import partydeck_couch as couch
from partydeck_catalog import COMMON
from partydeck_profiles import save_profile, read_profile
from partydeck_bo2 import SELECTABLE_MODES

coop = importlib.import_module('partydeck-batocera-coop')


def session(adapter, host, seats, remote):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        def mock(target, *args, **kwargs):
            return stack.enter_context(patch(target, *args, **kwargs))

        base = Path(tmp)
        rom = base/'Game.wine'
        rom.mkdir()
        profile = couch.Model(base, rom).data
        profile.update(play_mode='lan', lan_players=str(seats), players='4', split='vertical',
                       adapter=adapter, lan_role='host' if host else 'guest', lan_code=lan.new_code())
        profile['borderlands-goty'].update(private_matchmaking=True, host_player=2)
        profile['sm64coopdx']['host_player'] = 2
        profile['nfsu2']['auto_lan'] = True
        profile['dying-light'].update(private_lan=False, auto_join=True, host_player=2)
        save_profile(base, rom, profile)
        if adapter == 'standard':
            profile.pop('adapter')
            save_profile(base, rom, profile)
        mode = SELECTABLE_MODES.get(adapter, (None,))[0]
        link = lan.Link(Mock(), host, seats, remote, b'k'*32)
        link.remote.update(paired=True, mode=mode, launch=True, quick_join=True)
        mock('partydeck_lan.connected', return_value=nullcontext(link))
        mock('partydeck_lan.waiting', side_effect=lambda *args: nullcontext(lambda: None))
        stack.enter_context(patch.dict(os.environ, WAYLAND_DISPLAY='wayland-0', PARTYDECK_PRIVATE_LAN='0'))
        mock('partydeck_bottles.ROOT', base/'bottles')
        mock('partydeck_virtual_input.probe', return_value=False)
        mock('partydeck_managed_mods.prepare')
        mock('partydeck_bo3.Startup')
        mock('partydeck_bo3.provision')
        mock('partydeck_bo2.AutoJoin')
        mock('partydeck_bo2.startup_ready', return_value=True)
        mock('partydeck_plutonium.prepare')
        select = mock('partydeck_couch.choose_bo2_mode', return_value=mode)
        campaign = mock('partydeck_couch.choose_l4d2_session', return_value={'campaign':'menu'})
        mock('partydeck_fable3.prepare_dependency')
        mock('partydeck_nfsmw.prepare_together')
        mock('partydeck_element_td2.prepare_invites')
        mock('partydeck_dependencies.prepare_goldberg')
        mock('partydeck_autoconnect.prepare_sdk')
        mock('partydeck_autoconnect.bl2_owns_port', return_value=False)
        mock('partydeck_nfsu2.RaceRouting')
        mock('partydeck_story_coop.prepare_game_skin', return_value='')
        mock('partydeck_story_skins.prepare')
        story = mock('partydeck_story_coop.start_server')
        mock('partydeck_story_coop.stop_server')
        celeste = mock('partydeck_celestenet.start_server')
        join = mock('partydeck_celestenet.start_join')
        mock('partydeck_celestenet.stop')
        mock('partydeck_mono.prepare_mono')
        mock('partydeck_d2rloader.sync_readiness')
        network = mock('partydeck_private_lan.PrivateLAN').return_value
        network.holders = [Mock(pid=i+50) if i in link.slots else None for i in range(link.total)]
        network.address.side_effect = lambda i: f'192.168.247.{11 + i}'
        network.link = link
        pads = [coop.Device(base/str(i), coop.GAMEPADS, str(i), base/'sys') for i in range(seats)]
        for owner, name, value in (
            (coop, 'PARTY_SAVES', base/'saves'), (coop, 'primary_monitor', Mock(return_value=(0,0,1920,1080))),
            (coop, 'read_input_devices', Mock(return_value=pads)),
            (coop, 'graphics_environment', Mock(return_value={})), (coop, 'stop_players', Mock()),
            (coop, 'session_result', Mock(return_value=0)), (coop.shutil, 'which', Mock(return_value='/tool')),
            (coop.subprocess, 'run', Mock(return_value=Mock(returncode=0))), (coop.signal,'signal',Mock())):
            stack.enter_context(patch.object(owner, name, value))
        start = stack.enter_context(patch.object(coop, 'start_player'))
        with redirect_stdout(io.StringIO()):
            assert coop._run_session(base, base, rom, rom, '4', 'vertical', 'auto', party=True) == 0
        network.start.assert_called_once()
        network.verify_link.assert_called_once()
        network.close.assert_called_once()
        native = adapter == 'black-ops-3'
        assert start.call_count == (1 if native else seats)
        for i, call in enumerate(start.call_args_list):
            slot = 'j1' if native else f'j{link.offset+i+1}'
            assert call.args[1].name == call.kwargs['saves'].name == slot
            assert call.kwargs['network_index'] == link.offset + i
            assert call.kwargs['player_count'] == (1 if native else seats + remote)
            assert call.kwargs['screen_count'] == (1 if native else seats)
            expected = [(0,0,1920,1080)] if seats == 1 or native else (
                [(0,0,960,1080), (960,0,960,1080)] if seats == 2 else
                [(0,0,960,540), (960,0,960,540), (0,540,960,540), (960,540,960,540)])
            assert call.args[5] == expected[i]
            assert call.kwargs['session_token'] == link.token
            if mode:
                assert call.kwargs['bo2_settings']['mode'] == mode
        assert select.called == (host and mode is not None)
        assert campaign.called == (host and adapter == 'l4d2-goldberg')
        assert story.called == (host and adapter == 'ocarina-story-coop')
        assert celeste.called == (host and adapter == 'celestenet')
        if adapter == 'celestenet':
            assert [c.args[1] for c in join.call_args_list] == list(link.slots)
        assert read_profile(base, rom)['sm64coopdx']['host_player'] == 2


cases = 0
for adapter in ['standard', *(game.adapter for game in COMMON)]:
    for host in (True, False):
        for seats, remote in ((a,b) for a in range(1,5) for b in range(1,5)):
            if seats + remote > lan.capacity(adapter):
                continue
            session(adapter, host, seats, remote)
            cases += 1
print(f'LAN: {cases} simulated starts across {len(COMMON)+1} adapters passed.')
