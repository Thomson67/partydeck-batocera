"""Real command hooks, private batch rollback, Source readiness and SDK states."""
from configparser import ConfigParser
from contextlib import nullcontext
import os
os.environ['PARTYDECK_LANGUAGE']='fr'
import gzip
import hashlib
import json
import math
from pathlib import Path
import shlex
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import Mock,patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_autoconnect as auto
import partydeck_bl2_session as bl2_session
from partydeck_bl2_session import Session
from partydeck_borderlands2 import GOTY
from partydeck_profiles import defaults,save_profile
from partydeck_i18n import EN

for kind in auto.EXECUTABLES:
    config=auto.options({},kind)
    assert config['automatic'] and config['host_player']==1
    for invalid in (dict(automatic=1),dict(port=True),dict(port=65536),dict(host_player=0)):
        try:auto.options(invalid,kind);raise AssertionError(invalid)
        except ValueError:pass

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);player=root/'players/j1';player.mkdir(parents=True)
    prefix=player/'prefix';game=prefix/'drive_c/game';game.mkdir(parents=True)
    plan=dict(player=str(player),token='a'*32,count=2,index=0,host_player=1,
              port=7777,automatic=True,kind='sm64coopdx',base=str(root))
    for command in ('"sm64coopdx.exe"','start "" sm64coopdx.exe -f','"C:\\A B\\sm64coopdx.exe"'):
        out,found=auto.command_arguments(command,plan)
        assert found and out==command+' --server 7777'
    for command in ('sm64coopdx-helper.exe','launcher.exe','sm64coopdx.exe > log','sm64coopdx.exe & exit'):
        assert auto.command_arguments(command,plan)==(command,False)
    try:auto.command_arguments('sm64coopdx.exe --client 1.2.3.4 7777',plan);raise AssertionError('conflicting network')
    except ValueError:pass
    other=dict(plan,index=1)
    assert auto.game_arguments(other)==['--client','127.0.0.1','7777']
    assert '+map' not in auto.game_arguments(dict(plan,kind='l4d2',campaign='menu'))
    assert auto.game_arguments(dict(plan,kind='l4d2',campaign='c1m1_hotel'))[-3:]==['+map','c1m1_hotel','coop']
    startup=dict(plan,kind='l4d2',campaign='c1m1_hotel',difficulty='hard')
    assert auto.game_arguments(startup)[-5:]==['+z_difficulty','hard','+map','c1m1_hotel','coop']
    assert '+z_difficulty' not in auto.game_arguments(dict(startup,campaign_mode='versus'))
    assert '+z_difficulty' not in auto.game_arguments(dict(startup,campaign='menu'))
    for mode in ('realism','versus'):
        campaign=dict(plan,kind='l4d2',campaign='c1m1_hotel',campaign_mode=mode)
        assert auto.game_arguments(campaign)[-3:]==['+map','c1m1_hotel',mode]
        assert '+map' not in auto.game_arguments(dict(campaign,campaign='menu'))
        assert '+map' not in auto.game_arguments(dict(campaign,index=1))
    source_client=dict(plan,kind='l4d2',index=1,direct=True,port=27015)
    cfg=game/'left4dead2/cfg'
    cfg.mkdir(parents=True)
    for address in ('192.168.1.141','192.168.1.162',False):
        client=dict(source_client)
        with patch.object(auto,'wait_host',return_value=address) as wait:
            out=auto.launch_command('left4dead2.exe -novid',client)
        wait.assert_called_once_with(client,timeout=120)
        assert client['direct']
        if address:
            assert out.endswith(f'+connect {address}:27015')
        else:
            assert '+connect' not in out
    source_batch=game/'source.bat'
    source_batch.write_bytes(b'@echo off\r\nstart "" left4dead2.exe -novid\r\n')
    client=dict(source_client)
    with patch.object(auto,'wait_host',return_value='192.168.1.141') as wait:
        assert auto.launch_command('cmd /c source.bat',client)=='cmd /c source.bat'
        auto.prepare_game(game,prefix,client)
    wait.assert_called_once()
    assert b'+connect 192.168.1.141:27015' in source_batch.read_bytes()
    auto.prepare_game(game,prefix,dict(client,automatic=False))
    assert b'+connect' not in source_batch.read_bytes()
    lan_client=dict(source_client,count=3,lan_host='192.168.247.11')
    with patch.object(auto,'wait_host',side_effect=AssertionError('unexpected host wait')):
        for index in (1,2):
            out=auto.launch_command('left4dead2.exe',dict(lan_client,index=index))
            assert out.endswith('+connect 192.168.247.11:27015')
        for change in (dict(index=0),dict(automatic=False)):
            assert '+connect' not in auto.launch_command('left4dead2.exe',dict(lan_client,**change))
        batch_guest=dict(lan_client)
        assert auto.launch_command('cmd /c source.bat',batch_guest)=='cmd /c source.bat'
        auto.prepare_game(game,prefix,batch_guest)
        assert b'+connect 192.168.247.11:27015' in source_batch.read_bytes()
        auto.prepare_game(game,prefix,dict(batch_guest,automatic=False))
        assert b'+connect' not in source_batch.read_bytes()
    cautious=dict(lan_client,lan_wait_map=True)
    with patch.object(auto,'wait_host',return_value=lan_client['lan_host']) as wait:
        assert auto.launch_command('left4dead2.exe',cautious).endswith('+connect 192.168.247.11:27015')
    wait.assert_called_once_with(cautious,timeout=120)
    original_host_cfg=cfg/'listenserver.cfg'
    original_host_cfg.write_text('sv_allow_lobby_connect_only 1\n')
    source_host=dict(source_client,index=0)
    for address in ('192.168.1.141','192.168.1.162'):
        with patch.object(auto,'udp_bound',return_value=False), \
             patch.object(auto,'lan_ipv4_address',return_value=address):
            auto.prepare_game(game,prefix,source_host)
        assert json.loads(auto.marker(source_client).read_text())['address']==address
        with patch.object(auto,'source_ready',return_value=True) as probe:
            assert auto.wait_host(source_client,timeout=1)==address
        probe.assert_called_once_with(27015,address=address)
    with patch.object(auto,'source_ready',side_effect=[False,True]) as probe:
        assert auto.wait_host(source_client,timeout=1)=='127.0.0.1'
    assert original_host_cfg.read_text()=='sv_allow_lobby_connect_only 1\n'
    for source_plan in (source_host, source_client):
        assert '+con_logfile' not in auto.game_arguments(source_plan)
    assert (cfg/auto.SOURCE_HOST).read_text().splitlines()==[
        'exec listenserver.cfg','sv_lan 1','sv_allow_lobby_connect_only 0']
    for native_host_cfg in ('',' +lservercfgfile custom.cfg'):
        out,found=auto.command_arguments('left4dead2.exe'+native_host_cfg,source_host)
        assert found and out.count('+lservercfgfile')==1
        assert ('custom.cfg' if native_host_cfg else auto.SOURCE_HOST) in out
    command='"Borderlands2.exe"'
    for index in (0,1):
        assert auto.command_arguments(command,dict(plan,kind='borderlands2',index=index))==(command,True)
    custom=auto.command_arguments(command,dict(plan,kind='borderlands2',port=7781))
    assert custom==(command+' -port=7781',True)

    # A discovered BL2 lobby used Wine's loopback address for the actual join.
    # Only the LAN host owns .11, including when a guest shares its screen.
    bl_lan = dict(plan, kind=auto.BL2, lan_host='192.168.247.11', count=4)
    binding = ' -multihome=192.168.247.11'
    for automatic in (True, False):
        for index in range(4):
            current = dict(bl_lan, index=index, automatic=automatic)
            assert auto.launch_command(command, current) == (command if index else command + binding)
        for extra in (' -MultiHome=10.10.0.2', ' "-MULTIHOME=192.168.247.11"', ' MULTIHOME=10.10.0.1'):
            assert auto.command_arguments(command + extra, dict(bl_lan, automatic=automatic))[0] == command + extra
    assert auto.command_arguments(command, dict(bl_lan, count=1, automatic=False)) == (command, False)
    note = ' -label="note -multihome=other"'
    assert auto.command_arguments(command + note, dict(bl_lan, port=7781, bl2_locale='FRA',
                                  portrait_resolution=[960,1080])) == (
        command + note + ' -port=7781' + binding + ' -languageforcooking=FRA -ResX=960 -ResY=1080 -WindowedFullscreen', True)

    # The character, port and other arguments belong to the launcher. Only the chosen locale is replaced.
    decorated = r'start "" "C:\Games\Borderlands 2\Borderlands2.exe" -NoSplash "-language=INT" -LANGUAGEFORCOOKING="DEU"'
    note = ' -label="note -language=ESN here"'
    for index in range(4):
        for automatic in (False, True):
            lang_plan = dict(plan, kind=auto.BL2, index=index, host_player=2, port=7781, automatic=automatic, bl2_locale='FRA')
            expected = decorated.split(' "-language')[0] + note
            if index == 1 and automatic:
                expected += ' -port=7781'
            assert auto.command_arguments(decorated + note, lang_plan) == (expected + ' -languageforcooking=FRA', True)
    manual = dict(lang_plan, automatic=False)
    assert auto.command_arguments('Borderlands2.exe -port=8888', manual) == (
        'Borderlands2.exe -port=8888 -languageforcooking=FRA', True)
    assert auto.command_arguments('Helper.exe', manual) == ('Helper.exe', False)
    assert auto.command_arguments(decorated, dict(manual, bl2_locale=None)) == (decorated, False)

    for automatic in (False, True):
        for index in (0, 1):
            portrait = dict(plan, kind=auto.BL2, automatic=automatic, index=index,
                            portrait_resolution=[960, 1080], port=7777)
            previous = 'Borderlands2.exe -PoRtRaIt ResX=1080 "-ResY=960" -windowed -fullscreen -nosplash'
            expected = 'Borderlands2.exe -nosplash -ResX=960 -ResY=1080 -WindowedFullscreen'
            assert auto.command_arguments(previous, portrait) == (expected, True)
            assert auto.command_arguments(expected, portrait) == (expected, True)
            batch = game / 'bl2-portrait.cmd'
            batch.write_text(previous)
            with patch.object(auto, 'configure_sdk', return_value=False):
                auto.prepare_game(game, prefix, dict(portrait, original_command='cmd /c bl2-portrait.cmd'))
                assert batch.read_text() == expected
                auto.prepare_game(game, prefix, dict(portrait, portrait_resolution=None, automatic=False))
                assert batch.read_text() == previous
            horizontal = dict(plan, kind=auto.BL2, automatic=automatic, index=index,
                              horizontal_resolution=[1920, 540])
            expected = 'Borderlands2.exe -nosplash -ResX=1920 -ResY=540 -WindowedFullscreen'
            assert auto.command_arguments(previous, horizontal) == (expected, True)
            assert auto.command_arguments(expected, horizontal) == (expected, True)
            assert auto.launch_command('Borderlands2.exe', horizontal) == expected.replace(' -nosplash', '')
            with patch.object(auto, 'configure_sdk', return_value=False):
                wrapped = dict(horizontal, direct=False, original_command='cmd /c bl2-portrait.cmd')
                auto.prepare_game(game, prefix, wrapped)
                assert batch.read_text() == expected
                auto.prepare_game(game, prefix, dict(wrapped, horizontal_resolution=None, automatic=False))
                assert batch.read_text() == previous

    # Only the batch actually selected by the native launcher is modified.
    batch=game/'start.bat';original=b'@echo off\r\nrem sm64coopdx.exe\r\nstart "" "sm64coopdx.exe" -f\r\n'
    batch.write_bytes(original)
    unused=game/'other.bat';unused.write_bytes(original)
    plan.update(original_command='cmd /c start.bat',direct=False)
    with patch.object(auto,'udp_bound',return_value=False):auto.prepare_game(game,prefix,plan)
    assert b'--server 7777' in batch.read_bytes() and unused.read_bytes()==original
    # Repeat launches don't accumulate arguments; manual mode restores originals.
    with patch.object(auto,'udp_bound',return_value=False):auto.prepare_game(game,prefix,plan)
    assert batch.read_bytes().count(b'--server')==1
    auto.prepare_game(game,prefix,dict(plan,automatic=False))
    assert batch.read_bytes()==original
    with patch.object(auto,'udp_bound',return_value=False):auto.prepare_game(game,prefix,plan)
    batch.write_bytes(b'USER CHANGED')
    auto.prepare_game(game,prefix,dict(plan,automatic=False))
    assert batch.read_bytes()==b'USER CHANGED'
    # Stale host readiness cannot launch a client in a new session.
    auto.write_bytes(auto.marker(plan),json.dumps(dict(token='b'*32)).encode())
    with patch.object(auto,'udp_bound',return_value=True),patch.object(auto.time,'monotonic',side_effect=[0,0,2]),patch.object(auto.time,'sleep'):
        assert not auto.wait_host(other,timeout=1)

    # Native command parsing runs before the private configuration hook.
    native=root/'batocera-wine'
    source='#!/bin/bash\ngetWine_var() { echo sm64coopdx.exe; }\n'
    for name in ('play_wine','play_pc','play_squashfs'):
        source+=name+'() {\n WINE_CMD=$(getWine_var "${WINEPOINT}" "CMD" "explorer")\n'
        for _ in range(2):source+=' (cd "${WINEPOINT}/${WINE_DIR}" && printf "%s\\n" "$WINE_CMD")\n'
        source+='}\n'
    source+='WINEPOINT='+shlex.quote(str(prefix))+'\nWINE_DIR=drive_c/game\nplay_wine\n'
    native.write_text(source)
    rom=root/'SM64CoopDX.wsquashfs';rom.touch()
    profile=defaults(rom)
    scripts=Path(auto.__file__).parent
    env=dict(PARTYDECK_SESSION_TOKEN='a'*32,PARTYDECK_SESSION_PLAYERS='2',PARTYDECK_PRIVATE_PLAYER=str(player))
    with patch('partydeck_profiles.profile_path',return_value=rom),patch('partydeck_profiles.read_profile',return_value=profile), \
         patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'),patch.dict(os.environ,env):
        auto.install_hook(scripts,rom,player)
    replacement=player/'batocera-wine-autoconnect'
    # Bind a real local UDP socket only after the host marker is reset, so the
    # hook should refuse hosting into somebody else's occupied port.
    auto.marker(plan).unlink(missing_ok=True)
    result=subprocess.run(['bash',str(replacement)],env=dict(os.environ,**env),capture_output=True,text=True,timeout=10)
    assert result.returncode==0,(result.stdout,result.stderr)
    assert result.stdout.count('sm64coopdx.exe --server 7777')==2,result.stdout
    # Selecting the default adapter restores private batches and disables SDK
    # state left by a previous multiplayer profile, even in a new session.
    with patch('partydeck_profiles.profile_path',return_value=rom),patch('partydeck_profiles.read_profile',return_value=dict(adapter='standard')), \
         patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'),patch.dict(os.environ,env):
        auto.install_hook(scripts,rom,player)
    cleanup=json.loads((player/'autoconnect-launch.json').read_text())
    assert not cleanup['automatic'] and cleanup['count']==1
    result=subprocess.run(['bash',str(replacement)],env=dict(os.environ,**env),capture_output=True,text=True,timeout=10)
    assert result.returncode==0,(result.stdout,result.stderr)
    assert '--server' not in result.stdout

    rom=root/'Left 4 Dead 2.wsquashfs';rom.touch()
    profile=defaults(rom)
    profile['l4d2'].update(campaign='c1m1_hotel',campaign_mode='versus')
    with patch('partydeck_profiles.profile_path',return_value=rom),patch('partydeck_profiles.read_profile',return_value=profile), \
         patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'),patch.dict(os.environ,env):
        auto.install_hook(scripts,rom,player)
    assert json.loads((player/'autoconnect-launch.json').read_text())['campaign_mode']=='versus'
    chosen=dict(campaign='c2m1_highway',campaign_mode='realism',difficulty='impossible')
    with patch('partydeck_profiles.profile_path',return_value=rom),patch('partydeck_profiles.read_profile',return_value=profile), \
         patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'), \
         patch.dict(os.environ,dict(env,PARTYDECK_L4D2_LAUNCH=json.dumps(chosen))):
        auto.install_hook(scripts,rom,player)
    loaded=json.loads((player/'autoconnect-launch.json').read_text())
    assert {key:loaded[key] for key in chosen}==chosen
    assert profile['l4d2']['campaign']=='c1m1_hotel'
    assert loaded['lan_wait_map'] is False
    profile['play_mode']='lan'
    profile['l4d2']['lan_wait_map']=True
    with patch('partydeck_profiles.profile_path',return_value=rom),patch('partydeck_profiles.read_profile',return_value=profile), \
         patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'), \
         patch.dict(os.environ,dict(env,PARTYDECK_L4D2_LAUNCH=json.dumps(chosen))):
        auto.install_hook(scripts,rom,player)
    loaded=json.loads((player/'autoconnect-launch.json').read_text())
    assert loaded['lan_wait_map'] is True and loaded['lan_host']=='192.168.247.11'

    # Solo and LAN share the profile language. The .pc game is mounted outside the Wine prefix.
    pc_game = root/'Borderlands 2.pc'
    pc_game.mkdir()
    bl_profile = defaults(pc_game)
    bl_profile[auto.BL2].update(game_language='FRA', automatic=False)
    wrapped = pc_game/'Start.cmd'
    original_bl = b'@echo off\r\nstart "" Borderlands2.exe -nosplash -LanguageForCooking=INT\r\n'
    wrapped.write_bytes(original_bl)
    # Two PCs, two players each. Force J1 at runtime, preserving the Split profile.
    with patch('partydeck_profiles.profile_path', return_value=pc_game), patch('partydeck_profiles.read_profile', return_value=bl_profile), \
         patch('shutil.which', return_value=str(native)), patch.object(auto.subprocess, 'run'), \
         patch.dict(os.environ, dict(env, PARTYDECK_SESSION_PLAYERS='4', PARTYDECK_SCREEN_PLAYERS='2')):
        bl_profile.update(play_mode='lan')
        bl_profile[auto.BL2].update(host_player=3, game_language='keep')
        for index in range(4):
            seat = player.with_name(f'j{index+1}')
            auto.install_hook(scripts, pc_game, seat)
            lan_plan = json.loads((seat/'autoconnect-launch.json').read_text())
            assert lan_plan['host_player'] == 1
            assert auto.launch_command(command, lan_plan) == (command if index else command + binding)
        assert bl_profile[auto.BL2]['host_player'] == 3
    bl_profile.update(play_mode='split')
    bl_profile[auto.BL2].update(host_player=1, game_language='FRA')
    # Patch the private batch even with default port, language and viewport.
    for suffix in ('cmd', 'bat'):
        batch = game / ('bl2-lan.' + suffix)
        batch.write_bytes(original_bl)
        for automatic in (True, False):
            wrapped_plan = dict(bl_lan, automatic=automatic)
            assert auto.launch_command('cmd /c ' + batch.name, wrapped_plan) == 'cmd /c ' + batch.name
            with patch.object(auto, 'configure_sdk', return_value=automatic):
                auto.prepare_game(game, prefix, wrapped_plan)
                assert batch.read_bytes() == original_bl[:-2] + binding.encode() + b'\r\n'
                auto.prepare_game(game, prefix, dict(wrapped_plan, lan_host=None))
                assert batch.read_bytes() == original_bl
    with patch('partydeck_profiles.profile_path', return_value=pc_game), patch('partydeck_profiles.read_profile', return_value=bl_profile), \
         patch('shutil.which', return_value=str(native)), patch.object(auto.subprocess, 'run'), patch.dict(os.environ, env):
        for count in ('1', '2'):
            os.environ['PARTYDECK_SESSION_PLAYERS'] = count
            auto.install_hook(scripts, pc_game, player)
            lang_plan = json.loads((player/'autoconnect-launch.json').read_text())
            assert lang_plan['bl2_locale'] == 'FRA' and not lang_plan['automatic']
            assert auto.launch_command('cmd /c Start.cmd', lang_plan) == 'cmd /c Start.cmd'
            auto.prepare_game(pc_game, prefix, lang_plan)
            assert wrapped.read_bytes() == original_bl.replace(b'-LanguageForCooking=INT', b'-languageforcooking=FRA')
            assert not (player/'autoconnect-sdk-ready').exists()
        bl_profile[auto.BL2]['game_language'] = 'keep'
        auto.install_hook(scripts, pc_game, player)
        lang_plan = json.loads((player/'autoconnect-launch.json').read_text())
        assert 'bl2_locale' not in lang_plan
        auto.launch_command('cmd /c Start.cmd', lang_plan)
        auto.prepare_game(pc_game, prefix, lang_plan)
        assert wrapped.read_bytes() == original_bl

        os.environ.update(PARTYDECK_SESSION_PLAYERS='2', PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080')
        for split in ('vertical', 'horizontal'):
            os.environ['PARTYDECK_SESSION_SPLIT'] = split
            auto.install_hook(scripts, pc_game, player)
            plan_ui = json.loads((player/'autoconnect-launch.json').read_text())
            if split == 'vertical':
                assert plan_ui['portrait_layout'] == dict(world_fov=0, hud_scale=125, echo_scale=120, weapon_fov_offset=0,
                                                          weapon_size=70, weapon_left=0, weapon_down=4)
            else:
                assert 'portrait_layout' not in plan_ui
        bl_profile[auto.BL2].update(world_fov=135, weapon_fov_offset=10)
        os.environ['PARTYDECK_SESSION_SPLIT'] = 'vertical'
        for mode in ('custom', 'game', 'auto', 'custom'):
            bl_profile[auto.BL2]['portrait_mode'] = mode
            for player_dir in (player, player.with_name('j2')):
                player_dir.mkdir(exist_ok=True)
                auto.install_hook(scripts, pc_game, player_dir)
                launch = json.loads((player_dir/'autoconnect-launch.json').read_text())
                assert launch['portrait_resolution'] == [960, 1080]
                if mode == 'game':
                    assert launch['portrait_layout'] is None
                else:
                    assert launch['portrait_layout']['world_fov'] == (135 if mode == 'custom' else 0)
                    assert launch['portrait_layout']['weapon_fov_offset'] == (10 if mode == 'custom' else 0)

        os.environ.update(PARTYDECK_SESSION_SPLIT='horizontal', PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540')
        bl_profile[auto.BL2].update(horizontal_fov=90, horizontal_hud_scale=150, horizontal_hud_spread=25, horizontal_menu_scale=102)
        for mode in ('custom', 'game', 'auto', 'custom'):
            bl_profile[auto.BL2]['horizontal_mode'] = mode
            for player_dir in (player, player.with_name('j2')):
                auto.install_hook(scripts, pc_game, player_dir)
                launch = json.loads((player_dir/'autoconnect-launch.json').read_text())
                assert not launch['automatic'] and 'portrait_layout' not in launch
                assert launch['horizontal_resolution'] == [1920, 540]
                assert auto.launch_command('Borderlands2.exe', launch) == (
                    'Borderlands2.exe -ResX=1920 -ResY=540 -WindowedFullscreen')
                if mode == 'game':
                    assert 'horizontal_layout' not in launch and not auto.needs_willow_sdk(launch)
                else:
                    assert auto.needs_willow_sdk(launch)
                    expected = ((80, 120, 75, 104) if mode == 'auto' else (90, 150, 25, 102))
                    assert tuple(launch['horizontal_layout'][k] for k in ('world_fov', 'hud_scale', 'hud_spread', 'menu_scale')) == expected
        for count in ('1', '3', '4'):
            os.environ['PARTYDECK_SESSION_PLAYERS'] = count
            auto.install_hook(scripts, pc_game, player)
            launch = json.loads((player/'autoconnect-launch.json').read_text())
            assert 'horizontal_layout' not in launch and 'portrait_layout' not in launch
            assert not auto.bl2_window(launch)

    # Pinned SDK fixture: files stay under the player's game view. Never
    # overwrite an existing loader or change the source SDK zip.
    archive=root/'dependencies/willow2-sdk-v3.8.zip';archive.parent.mkdir()
    with zipfile.ZipFile(archive,'w') as sdk:
        sdk.writestr('Binaries/Win32/ddraw.dll',b'LOADER')
        sdk.writestr('Binaries/Win32/Plugins/unrealsdk.dll',b'SDK')
        sdk.writestr('sdk_mods/__main__.py',b'# bootstrap')
    (root/'partydeck_bl2_session.py').write_bytes(b'# companion')
    blplan=dict(plan,kind='borderlands2')
    with patch.object(auto,'SDK_SHA256',hashlib.sha256(archive.read_bytes()).hexdigest()):
        auto.prepare_game(game,prefix,blplan)
        assert (player/'autoconnect-sdk-ready').exists()
        assert json.loads((game/'sdk_mods/partydeck_session.json').read_text())['automatic']
        auto.prepare_game(game,prefix,dict(blplan,host_player=2))
        assert (player/'autoconnect-sdk-ready').exists()
        assert (game/'Binaries/Win32/ddraw.dll').read_bytes()==b'LOADER'
        assert json.loads((game/'sdk_mods/partydeck_session.json').read_text())['automatic']
        auto.configure_sdk(game,player,dict(blplan,automatic=False),(prefix,player))
        assert not json.loads((game/'sdk_mods/partydeck_session.json').read_text())['automatic']
        (game/'Binaries/Win32/ddraw.dll').write_bytes(b'OTHER LOADER')
        auto.configure_sdk(game,player,blplan,(prefix,player))
        assert (game/'Binaries/Win32/ddraw.dll').read_bytes()==b'OTHER LOADER'
    # A socket held only by P2 cannot publish P1's readiness.
    proc=root/'proc';(proc/'net').mkdir(parents=True)
    (proc/'net/udp').write_text('header\n  0: 00000000:1E61 00000000:0000 07 0 0 0 0 0 42\n')
    sample=proc/'123';(sample/'fd').mkdir(parents=True)
    (sample/'fd/4').symlink_to('socket:[42]')
    environ=sample/'environ'
    environ.write_bytes(b'PARTYDECK_PRIVATE_PLAYER='+os.fsencode(player.with_name('j2'))+b'\0')
    assert not auto.bl2_owns_port(player,'192.168.1.141',7777,proc)
    environ.write_bytes(b'PARTYDECK_PRIVATE_PLAYER='+os.fsencode(player)+b'\0')
    assert auto.bl2_owns_port(player,'192.168.1.141',7777,proc)
    private_udp = sample/'net/udp'
    private_udp.parent.mkdir()
    private_udp.write_text('header\n  0: 0BF7A8C0:1E61 00000000:0000 07 0 0 0 0 0 96\n')
    assert not auto.bl2_owns_port(player,'192.168.247.11',7777,proc,private_udp)
    (sample/'fd/5').symlink_to('socket:[96]')
    assert auto.bl2_owns_port(player,'192.168.247.11',7777,proc,private_udp)
    private_udp.with_name('udp6').write_text('header\n  0: ' + '0'*32 + ':1E62 00000000:0000 07 0 0 0 0 0 97\n')
    assert not auto.bl2_owns_port(player,'192.168.247.11',7778,proc,private_udp)
    (sample/'fd/6').symlink_to('socket:[97]')
    assert auto.bl2_owns_port(player,'192.168.247.11',7778,proc,private_udp)
    host=auto.WillowHost(player,7777,blplan['token'],'192.168.1.141')
    with patch.object(auto,'bl2_owns_port',return_value=True):
        host.poll()
    path=host.path;clock=[0]
    assert json.loads(path.read_text())==dict(token='a'*32,ready=True,address='192.168.1.141',port=7777)
    cfg=dict(blplan,index=1,host_marker=str(path))

    # An empty host override leaves the actual LAN persona up to the game.
    # Only use a name observed by the host in this local session.
    local = dict(cfg, automatic=True, host_name='')
    host_pc = SimpleNamespace(PlayerReplicationInfo=SimpleNamespace(PlayerName='  Nom LAN  '))
    bl2_session.publish_local_host(dict(local, index=0), host_pc)
    identity = bl2_session.local_host_file(local)
    assert identity.is_file()
    assert bl2_session.local_host_name(local, 'j1') == 'nom lan'
    assert bl2_session.local_host_name(dict(local, host_name='Alice'), 'alice') == 'alice'
    assert bl2_session.local_host_name(dict(local, lan_host='192.168.247.11'), 'j1') == 'j1'
    assert bl2_session.local_host_name(dict(local, token='b'*32), 'j1') == 'j1'
    browser = Mock(bSearchingForGames=False, IncompatibleGameVersionsServerIndex=[])
    join = bl2_session.NativeJoin(local, 'j1', lambda func, ServerIndex: ServerIndex)
    for names in (['j1'], ['Nom LAN', 'NOM LAN']):
        browser.SortedResults = [SimpleNamespace(Name=name) for name in names]
        join.select(browser)
    browser.SortedResults = [SimpleNamespace(Name='j1'), SimpleNamespace(Name='Nom LAN')]
    for blocked in ([1], 1):
        browser.IncompatibleGameVersionsServerIndex = blocked
        join.select(browser)
    browser.HandleServerBrowserItemClick.assert_not_called()
    browser.IncompatibleGameVersionsServerIndex = [0]
    join.select(browser)
    join.select(browser)
    browser.HandleServerBrowserItemClick.assert_called_once_with(1)
    identity.write_text('{')
    assert bl2_session.local_host_name(local, 'j1') == 'j1'

    # Willow2 auto_enable restores saved settings only. A fresh PartyDeck
    # session must explicitly activate the registered local-player hook.
    module_path=game/'sdk_mods/partydeck_session/__init__.py'
    config_path=module_path.parent.parent/'partydeck_session.json'
    config_path.write_text(json.dumps(cfg))
    mod=Mock()
    local_pc=Mock(WorldInfo=SimpleNamespace(NetMode=0))
    registered = {}
    def register(name, timing=None):
        def bind(callback):
            registered[name] = callback
            return callback
        return bind
    sdk=SimpleNamespace(build_mod=Mock(return_value=mod),get_pc=lambda:local_pc,hook=register)
    wrap = Mock()
    with patch.object(bl2_session,'__file__',str(module_path)),patch.dict(sys.modules,{
            'mods_base':sdk,'unrealsdk':SimpleNamespace(logging=Mock()),
            'unrealsdk.hooks':SimpleNamespace(Type=SimpleNamespace(PRE='pre',POST_UNCONDITIONAL='post')),
            'unrealsdk.unreal':SimpleNamespace(WeakPointer=lambda obj:lambda:obj, WrappedStruct=wrap)}):
        for index in (0,1):
            registered.clear()
            mod.reset_mock()
            config_path.write_text(json.dumps(dict(cfg,index=index,host_name='Alice')))
            clock_now = [0]
            frontend_class = bl2_session.LanFrontend
            with patch.object(bl2_session, 'LanFrontend', side_effect=lambda *args, **kw:
                              frontend_class(*args, **kw, now=lambda: clock_now[0])):
                bl2_session.load()
            mod.enable.assert_called_once_with()
            menu = Mock()
            registered['WillowGame.FrontendGFxMovie:Start'](menu,None,None,None)
            tick = registered['Engine.PlayerController:PlayerTick']
            clock_now[0] = 2
            tick(local_pc,None,None,None)
            local_pc.AttemptNetworkTransition.assert_called_with(1,2,True)
            clock_now[0] = 4
            tick(local_pc,None,None,None)
            selection = registered.get('WillowGame.LANServerBrowserGFxMovie:OnFindGamesComplete')
            if index:
                menu.ShowLanBrowser.assert_called_once_with()
                browser = Mock(bSearchingForGames=False, IncompatibleGameVersionsServerIndex=-1)
                for names in (['Other'], ['Alice', 'Alice']):
                    browser.SortedResults = [SimpleNamespace(Name=name) for name in names]
                    selection(browser, SimpleNamespace(bWasSuccessful=True), None, None)
                browser.HandleServerBrowserItemClick.assert_not_called()
                browser.SortedResults = [SimpleNamespace(Name='Other'), SimpleNamespace(Name='Alice')]
                for _ in range(2):
                    selection(browser, SimpleNamespace(bWasSuccessful=True), None, None)
                wrap.assert_called_once_with(browser.HandleServerBrowserItemClick.func,ServerIndex=1)
                browser.HandleServerBrowserItemClick.assert_called_once_with(wrap.return_value)
            else:
                assert selection is None
                menu.ShowLanBrowser.assert_not_called()
            local_pc.ClientTravel.assert_not_called()
        mod.reset_mock()
        config_path.write_text('{"automatic":false}')
        bl2_session.load()
        mod.enable.assert_not_called()
    # BL2 filters and indexes its own list separately from the active viewport.
    # An existing inverse aspect mode is a separate choice, including after reload.
    config_path.write_text(json.dumps(dict(cfg, kind=auto.BL2, automatic=False,
                                           portrait_resolution=[960, 1080], portrait_layout=dict(weapon_size=75))))
    shown = 1
    sdk_ui = SimpleNamespace(
        hook=lambda name, *timing: lambda callback: callbacks.setdefault(name, callback),
        build_mod=Mock(return_value=mod), get_pc=lambda: local_pc)
    callbacks = {}
    reflected = SimpleNamespace(logging=Mock(), find_all=Mock(return_value=[]),
        find_enum=lambda name: SimpleNamespace(SM_ShowAll=shown),
        make_struct=lambda name, **values: SimpleNamespace(**values))
    local_pc.Player.ViewportClient.GetViewportSize.return_value = (None, SimpleNamespace(X=960, Y=1080))
    with patch.object(bl2_session, '__file__', str(module_path)), patch.dict(sys.modules, {
            'mods_base': sdk_ui, 'unrealsdk': reflected,
            'unrealsdk.hooks': SimpleNamespace(Type=SimpleNamespace(POST='post'))}):
        dlc_banner = Mock(bMovieIsOpen=True)
        closed_banner = Mock(bMovieIsOpen=False)
        reflected.find_all.return_value = [dlc_banner, closed_banner]
        bl2_session.load()
        reflected.find_all.assert_called_once_with('OnlineMessageGFxMovie')
        dlc_banner.SetViewport.assert_called_once_with(0, 270, 960, 540)
        closed_banner.SetViewport.assert_not_called()
        reflected.find_all.return_value = []
        reload_settings = callbacks['WillowGame.WillowSystemSettings:LoadSystemSettings']
        option = SimpleNamespace(Name='Resolution', CurrValue=0, ValueCount=2, ValueStrings=['480x640', '1080x960'])
        settings = SimpleNamespace(SystemOptions=[option], QueuedResolution=-1,
            SupportedResolutions=[SimpleNamespace(Width=480, Height=640), SimpleNamespace(Width=1080, Height=960)])
        for _ in range(2):
            reload_settings(settings, None, None, None)
            assert [(r.Width, r.Height) for r in settings.SupportedResolutions] == [(480, 640), (1080, 960), (960, 1080)]
            assert option.ValueStrings == ['480x640', '1080x960', '960x1080']
            assert (option.ValueCount, option.CurrValue) == (3, 2)
        settings.QueuedResolution = 1
        option.CurrValue = 1
        reload_settings(settings, None, None, None)
        assert option.CurrValue == 1
        settings.QueuedResolution = -1
        local_pc.Player.ViewportClient.GetViewportSize.return_value = (None, SimpleNamespace(X=480, Y=640))
        option.CurrValue = 0
        reload_settings(settings, None, None, None)
        assert option.CurrValue == 0

        movie = Mock(bMovieIsOpen=True, bFullscreenMovie=False)
        movie.MyDefinition._path_name.return_value = 'UI_StatusMenu.StatusMenu_Definition'
        movie.MyDefinition.View3DScale = 1.0
        movie.GetMovieDimensions.return_value = SimpleNamespace(X=1280, Y=720)
        start = callbacks['WillowGame.WillowGFxMovie3D:Start']
        opened = callbacks['WillowGame.WillowGFxUIManager:PlayMovie']
        start(movie, None, True, None)
        opened(None, None, movie, None)
        assert movie.MyDefinition.View3DScale == 0.5
        movie.Set3DMatrices.assert_called_once_with()
        movie.SetViewScaleMode.assert_not_called()
        movie.bFullscreenMovie = True
        movie.MyDefinition._path_name.return_value = 'UI_FrontEnd_TitleMenusClik.Lobby_DEF'
        opened(None, None, movie, None)
        movie.SetViewScaleMode.assert_called_once_with(shown)
        movie.MyDefinition._path_name.return_value = 'UI_Inworld.Definitions.FastTravelSign'
        opened(None, None, movie, None)
        movie.SetViewScaleMode.assert_called_once_with(shown)

        pause = Mock(bMovieIsOpen=True, bFullscreenMovie=True)
        pause.MyDefinition._path_name.return_value = 'UI_FrontEnd_TitleMenusClik.Pause_DEF'
        pause.GetMovieDimensions.return_value = SimpleNamespace(X=1280, Y=720)
        for event in ('Start', 'extFrontEndMenuOnLoad'):
            callbacks['WillowGame.PauseGFxMovie:' + event](pause, None, None, None)
            pause.SetViewport.assert_called_with(0, 270, 960, 540)
            pause.SetViewScaleMode.assert_called_with(shown)

        for _ in range(2):  # Fresh Options movie for each local instance.
            options_movie = Mock(bMovieIsOpen=True, bFullscreenMovie=True)
            options_movie.MyDefinition._path_name.return_value = 'UI_Options.Options_DEF'
            reframe = callbacks['WillowGame.OptionsGFxMovie:UpdateFrameForAspectRatio']
            options_movie.SetViewport.side_effect = lambda *rect: reframe(options_movie, None, None, None)
            opened(None, None, options_movie, None)
            for event in ('Start', 'extOptionsMenuOnLoad', 'OnScrollingListChanged', 'UpdateFrameForAspectRatio'):
                callbacks['WillowGame.OptionsGFxMovie:' + event](options_movie, None, None, None)
            show_options = callbacks['WillowGame.FrontendGFxMovie:ShowOptions']
            frontend = SimpleNamespace(OptionsMovie=options_movie)
            show_options(frontend, None, None, None)
            options_movie.bMovieIsOpen = False
            show_options(frontend, None, None, None)
            options_movie.bMovieIsOpen = True
            show_options(frontend, None, None, None)
            assert options_movie.SetViewport.call_count == 7
            assert all(call.args == (0, 270, 960, 540) for call in options_movie.SetViewport.call_args_list)
            options_movie.SetViewScaleMode.assert_called_with(shown)

        # Both the blocking DLC check and non-blocking join notices use this
        # pooled 2D movie, which can restore SM_NoBorder on each appearance.
        dlc_banner.MyDefinition._path_name.return_value = 'UI_OnlineMessage.OnlineMessage_Definition'
        opened(None, None, dlc_banner, None)
        dlc_banner.SetViewport.assert_called_with(0, 270, 960, 540)
        assert dlc_banner.SetViewport.call_count == 2
        for event in ('Start', 'extOnlineMessageOnLoad', 'UpdateAspectRatio', 'DisplayMessageInternal'):
            dlc_banner.reset_mock()
            dlc_banner.MyDefinition.ScaleMode = 'SM_NoBorder'
            callbacks['WillowGame.OnlineMessageGFxMovie:' + event](dlc_banner, None, None, None)
            assert dlc_banner.MyDefinition.ScaleMode == shown
            dlc_banner.SetViewport.assert_called_once_with(0, 270, 960, 540)
            dlc_banner.SetViewScaleMode.assert_called_once_with(shown)

        travel = Mock(bMovieIsOpen=True, bFullscreenMovie=False)
        travel.MyDefinition._path_name.return_value = 'UI_FastTravelStation.FastTravelStation_ThirdPerson_Definition'
        travel.MyDefinition.View3DScale = 1.0
        travel.GetMovieDimensions.return_value = SimpleNamespace(X=1280, Y=720)
        for _ in range(2):
            callbacks['WillowGame.FastTravelStationGFxMovie:HandleOpen'](travel, None, None, None)
            assert travel.MyDefinition.View3DScale == .5
        assert travel.Set3DMatrices.call_count == 2

        layout = bl2_session.Bl2SplitUI((960, 1080), shown, dict(echo_scale=120, hud_scale=110))
        movie.bFullscreenMovie = False
        movie.MyDefinition._path_name.return_value = 'UI_StatusMenu.StatusMenu_Definition'
        movie.MyDefinition.View3DScale = 1
        for _ in range(3):
            layout.fit(movie)
            assert movie.MyDefinition.View3DScale == .6

        positions = {}
        clips = {}
        for element, x, y in (('health', 30, 690), ('minimapEcho', 1200, 40), ('xp', 640, 690),
                              ('ring', 640, 360), ('MissionNotifications', 1200, 120),
                              ('training', 50, 520), ('challenges', 40, 650)):
            point = {'_x': x, '_y': y}
            positions[element] = point
            clips[element] = SimpleNamespace(GetFloat=point.__getitem__, SetFloat=point.__setitem__)
        tracker = clips['MissionNotifications']
        tracker.GetString = lambda key: '/p1/MissionNotifications'
        hud = Mock(bMovieIsOpen=True, MyMissionWidget=tracker, MyDefinition=None,
                   MyHUDDefinition=SimpleNamespace(HUDMovieDefinition=None))
        hud.GetVariableObject.return_value.GetObject.side_effect = clips.get
        hud.GetMovieDimensions.return_value = SimpleNamespace(X=1280, Y=720)
        layout.place_hud(hud)  # HUDDefinition is ready before the movie definition.
        assert positions['health'] == {'_x': 30, '_y': 690}
        elements = [SimpleNamespace(ElementName=n, Anchor=SimpleNamespace(Name='Anchor_'+a))
            for n, a in zip(clips, ('BottomLeft', 'TopRight', 'BottomCenter', 'CenterCenter', 'CenterRight',
                                    'CenterLeft', 'BottomLeft'))]
        hud.MyHUDDefinition.HUDMovieDefinition = SimpleNamespace(ScaledElements=elements)
        layout.place_hud(hud)
        assert positions['health']['_x'] < 30 and positions['health']['_y'] > 690
        assert positions['minimapEcho']['_x'] > 1200 and positions['minimapEcho']['_y'] < 40
        assert positions['xp']['_x'] == 640 and positions['xp']['_y'] > 690
        assert positions['ring'] == {'_x': 640, '_y': 360}
        assert math.isclose(positions['MissionNotifications']['_y'] - positions['minimapEcho']['_y'], 80)
        saved_health = positions['health'].copy()
        positions['health']['_y'] += 3
        for _ in range(2):
            # Flash slides the notification in again when the next guest joins.
            positions['training']['_x'] += 10
            banner_x = positions['training']['_x']
            layout.place_hud(hud)
            assert positions['health'] == saved_health
            assert positions['training'] == {'_x': banner_x, '_y': 520}
            assert positions['challenges']['_x'] == 40
        assert banner_x == 70

        plain_positions = {name: dict(point) for name, point in positions.items()}
        plain_positions['health'].update(_x=30, _y=690)
        plain_positions['minimapEcho'].update(_x=1200, _y=40)
        plain_positions['MissionNotifications'].update(_x=1200, _y=120)
        for width, height, size, spread, shift in ((1920, 540, 80, 50, 320), (1920, 540, 150, 50, 320),
                                                    (1920, 1080, 80, 50, 0), (1920, 540, 200, 0, 0)):
            for name in positions:
                positions[name].update(plain_positions[name])
            wide_ui = bl2_session.Bl2SplitUI((width, height), shown, dict(hud_scale=size, hud_spread=spread))
            for _ in range(3):
                wide_ui.place_hud(hud)
            assert positions['health'] == {'_x': 30 - shift, '_y': 690}
            assert positions['minimapEcho'] == {'_x': 1200 + shift, '_y': 40}
            assert positions['MissionNotifications'] == {'_x': 1200 + shift, '_y': 120}
            for name in ('xp', 'ring', 'training', 'challenges'):
                assert positions[name] == plain_positions[name]

        # A 1920x540 inventory has little clearance above the tabs or below
        # the footer. Refit a taller tooltip and a reused menu without drift.
        menu = Mock(bMovieIsOpen=True)
        menu.Class.Name = 'StatusMenuExGFxMovie'
        menu.GetVisibleFrameRect.return_value = (None, 0, 0, 1920, 540)
        root_clip = menu.GetVariableObject.return_value
        attrs = dict(_xscale=100., _yscale=100., _x=0., _y=0.)
        root_clip.GetFloat.side_effect = lambda name: attrs.get(name, 0.)
        root_clip.SetFloat.side_effect = attrs.__setitem__
        root_clip.SetPosition.side_effect = lambda x, y: attrs.update(_x=x, _y=y)
        def menu_bounds(key):
            return {'x': attrs['_x'] + 625 * attrs['_xscale'] / 100,
                    'y': attrs['_y'] + tab_top * attrs['_yscale'] / 100,
                    'width': 600 * attrs['_xscale'] / 100,
                    'height': (540 - 2 * tab_top) * attrs['_yscale'] / 100}[key]
        root_clip.GetObject.return_value.GetObject.return_value.GetFloat.side_effect = menu_bounds
        tab_top = 22
        wide_menus = bl2_session.Bl2HorizontalMenus(104)
        wide_menus.opened(menu)
        for _ in range(3):
            wide_menus.refresh()
        assert attrs['_yscale'] == attrs['_xscale'] == 104
        tab_top = 8
        wide_menus.refresh()
        assert 100 < attrs['_yscale'] < 102
        assert menu_bounds('y') >= 5.399 and menu_bounds('y') + menu_bounds('height') <= 534.601
        tab_top = 0
        wide_menus.refresh()
        assert math.isclose(attrs['_yscale'], 100)
        menu.bMovieIsOpen = False
        wide_menus.refresh()
        assert not wide_menus.active

        # Painted bounds include long localized text and its registration offset.
        # p1 itself is scaled. Each opening may reset the clip's position.
        hud_width = 1280
        x = {'_x': 12.}
        banner = Mock()
        banner.GetFloat.side_effect = x.__getitem__
        banner.SetFloat.side_effect = x.__setitem__
        bounds = banner.GetObject.return_value.GetObject.return_value
        bounds.GetFloat.side_effect = lambda key: {'x': .8 * x['_x'] - 110, 'width': 440}[key]
        group = Mock()
        group.GetObject.return_value.GetObject.return_value.GetFloat.return_value = .8
        notice = Mock(bMovieIsOpen=True)
        notice.GetVariableObject.side_effect = {'_root.p1': group, '_root.p1.training': banner}.get
        notice.GetMovieDimensions.return_value = SimpleNamespace(X=hud_width, Y=720)
        notice_ui = bl2_session.Bl2SplitUI((960, 1080), shown, dict(hud_scale=125))
        notice_ui.fit_training_message(notice)
        assert math.isclose(bounds.GetFloat('x'), 179.2)  # five percent inside the visible stage
        notice_ui.fit_training_message(notice)
        assert banner.SetFloat.call_count == 1
        for event in ('DrawTrainingText', 'extTrainingTextBoxOpened'):
            x['_x'] = 12.
            callbacks['WillowGame.WillowHUDGFxMovie:' + event](notice, None, None, None)
            assert math.isclose(bounds.GetFloat('x'), 64.)  # test launch uses native HUD scale
        banner.GetBool.return_value = False
        x['_x'] = -500.
        notice_ui.fit_training_message(notice)
        assert x['_x'] == -500.

        def weapon(fov, offset):
            definition = SimpleNamespace(FirstPersonMeshFOV=fov, PlayerViewOffset=SimpleNamespace(Y=offset, Z=2))
            return SimpleNamespace(GetZoomEffect=Mock(return_value=0.), DefinitionData=SimpleNamespace(WeaponTypeDefinition=definition)), definition
        rifle, rifle_type = weapon(45, 4)
        pistol, pistol_type = weapon(55, 3)
        pc = Mock(bCinematicMode=False)
        pc.UsingFirstPersonCamera.return_value = True
        pc.Pawn.Weapon = rifle
        view = bl2_session.Bl2WeaponView(extra_fov=15, left=2, down=3, size=75)
        def apparent_size(original, current):
            return math.tan(math.radians(original) / 2) / math.tan(math.radians(current) / 2)
        view.tick(pc)
        hip_fov = rifle_type.FirstPersonMeshFOV
        assert math.isclose(apparent_size(60, hip_fov), .75)
        for zoom in (.25, .6, .3, 0., .5, 1., .5, 0.):
            rifle.GetZoomEffect.return_value = zoom
            view.tick(pc)
            assert math.isclose(rifle_type.FirstPersonMeshFOV, hip_fov + (45 - hip_fov) * zoom)
            assert math.isclose(rifle_type.PlayerViewOffset.Y, 4 - 2 * (1 - zoom))
            assert math.isclose(rifle_type.PlayerViewOffset.Z, 2 - 3 * (1 - zoom), abs_tol=1e-10)
            calls = pc.Pawn.SetArmPosition.call_count
            view.tick(pc)
            assert pc.Pawn.SetArmPosition.call_count == pc.UpdateForegroundFOV.call_count == calls
        # A new instance can share a type with the old gun but already be aiming.
        pc.Pawn.Weapon = SimpleNamespace(GetZoomEffect=lambda: 1., DefinitionData=rifle.DefinitionData)
        view.tick(pc)
        assert (rifle_type.FirstPersonMeshFOV, rifle_type.PlayerViewOffset.Y, rifle_type.PlayerViewOffset.Z) == (45, 4, 2)
        pc.Pawn.Weapon = pistol
        view.tick(pc)
        assert (rifle_type.FirstPersonMeshFOV, rifle_type.PlayerViewOffset.Y) == (45, 4)
        assert rifle_type.PlayerViewOffset.Z == 2 and pistol_type.PlayerViewOffset.Z == -1
        assert math.isclose(apparent_size(70, pistol_type.FirstPersonMeshFOV), .75)
        assert pistol_type.PlayerViewOffset.Y == 1
        pc.Pawn = None
        view.tick(pc)
        assert (pistol_type.FirstPersonMeshFOV, pistol_type.PlayerViewOffset.Y) == (55, 3)
        assert pistol_type.PlayerViewOffset.Z == 2
        pc.Pawn = Mock(Weapon=pistol)
        pc.UpdateForegroundFOV.reset_mock()
        height_only = bl2_session.Bl2WeaponView(extra_fov=0, left=0, down=10, size=100)
        height_only.tick(pc)
        assert pistol_type.FirstPersonMeshFOV == 55
        assert (pistol_type.PlayerViewOffset.Y, pistol_type.PlayerViewOffset.Z) == (3, -8)
        pistol.GetZoomEffect.return_value = .5
        height_only.tick(pc)
        assert pistol_type.PlayerViewOffset.Z == -3
        pistol.GetZoomEffect.return_value = 1.
        height_only.tick(pc)
        assert (pistol_type.PlayerViewOffset.Y, pistol_type.PlayerViewOffset.Z) == (3, 2)
        pc.UpdateForegroundFOV.assert_not_called()

        # A missing Flash clip cannot defer the next weapon update on release.
        with patch.object(bl2_session.Bl2SplitUI, 'place_hud', side_effect=AttributeError('HUD')) as place, \
             patch.object(bl2_session.Bl2WeaponView, 'tick') as weapon_tick, \
             patch.object(bl2_session.time, 'monotonic', side_effect=(10, 10.02)), \
             patch.object(Session, 'tick'):
            for _ in range(2):
                callbacks['Engine.PlayerController:PlayerTick'](local_pc, None, None, None)
            assert place.call_count == 1 and weapon_tick.call_count == 2
        fov_hook = 'WillowGame.WillowPlayerController:SetPlayerFOVFromProfile'
        assert fov_hook not in callbacks
        local_pc.SetPlayerFOV.assert_not_called()

        config_path.write_text(json.dumps(dict(cfg, kind=auto.BL2, automatic=False,
                                               portrait_resolution=[960, 1080], portrait_layout=dict(world_fov=135))))
        callbacks.clear()
        bl2_session.load()
        player_tick = callbacks['Engine.PlayerController:PlayerTick']
        profile_reload = callbacks[fov_hook]
        local_pc.bCinematicMode = False
        local_pc.UsingFirstPersonCamera.return_value = True
        local_pc.IsZoomed.return_value = False
        remote = Mock()
        remote.IsLocalPlayerController.return_value = False
        with patch.object(bl2_session.Bl2SplitUI, 'place_hud'), patch.object(Session, 'tick'):
            player_tick(remote, None, None, None)
            for _ in range(2):
                player_tick(local_pc, None, None, None)
            local_pc.SetPlayerFOV.assert_called_once_with(135)
            profile_reload(remote, None, None, None)
            player_tick(local_pc, None, None, None)
            assert local_pc.SetPlayerFOV.call_count == 1
            remote.SetPlayerFOV.assert_not_called()
            local_pc.IsZoomed.return_value = True
            profile_reload(local_pc, None, None, None)
            player_tick(local_pc, None, None, None)
            assert local_pc.SetPlayerFOV.call_count == 1
            local_pc.IsZoomed.return_value = False
            player_tick(local_pc, None, None, None)
            assert local_pc.SetPlayerFOV.call_count == 2
            local_pc.WorldInfo = Mock()
            player_tick(local_pc, None, None, None)
            player_tick(local_pc, None, None, None)
            assert local_pc.SetPlayerFOV.call_count == 3

        config_path.write_text(json.dumps(dict(cfg, kind=auto.BL2, automatic=False,
                                               portrait_resolution=[960, 1080], portrait_layout=None)))
        callbacks.clear()
        with patch.object(bl2_session.Bl2WeaponView, '__init__') as weapon_init, \
             patch.object(bl2_session.Bl2SplitUI, 'place_hud') as place, patch.object(Session, 'tick'):
            bl2_session.load()
            assert fov_hook not in callbacks
            assert 'WillowGame.WillowSystemSettings:LoadSystemSettings' in callbacks
            assert 'WillowGame.PauseGFxMovie:Start' in callbacks
            callbacks['Engine.PlayerController:PlayerTick'](local_pc, None, None, None)
            place.assert_not_called()
            weapon_init.assert_not_called()

        # Stock BL2 grows the map about y=5% and the mission text about y=50%.
        # Model the native anchor transform in a 540px-tall player viewport.
        top = SimpleNamespace(Name='Anchor_TopRight', y=.05 * 540)
        middle = SimpleNamespace(Name='Anchor_CenterRight', y=.5 * 540)

        def hud_definition():
            return SimpleNamespace(ScaledElements=[
                SimpleNamespace(ElementName='MissionNotifications', Anchor=middle),
                SimpleNamespace(ElementName='other', Anchor=middle),
                SimpleNamespace(ElementName='minimapEcho', Anchor=top)])

        def mission_gap(definition, scale):
            mission, other, minimap = definition.ScaledElements
            assert minimap.Anchor == top and other.Anchor == middle
            map_bottom = top.y + (111 - top.y) * scale
            text_top = mission.Anchor.y + (119 - mission.Anchor.y) * scale
            return text_top - map_bottom

        loaded_hud = hud_definition()
        assert mission_gap(loaded_hud, 1.2) < 0
        # Assets already present at startup and a new HUD loaded on map travel.
        reflected.find_all.side_effect = lambda cls: [loaded_hud] if cls == 'WillowHUDGFxMovieDefinition' else []
        config_path.write_text(json.dumps(dict(cfg, kind=auto.BL2, automatic=False,
            horizontal_resolution=[1920, 540], horizontal_layout=dict(world_fov=80, hud_scale=150, hud_spread=50, menu_scale=104))))
        callbacks.clear()
        local_pc.SetPlayerFOV.reset_mock()
        with patch.object(bl2_session.Bl2SplitUI, 'place_hud') as place, patch.object(Session, 'tick'):
            bl2_session.load()
            for scale in (1.05, 1.2, 1.5, 2.):
                assert math.isclose(mission_gap(loaded_hud, scale), 8 * scale)
            reload_settings = callbacks['WillowGame.WillowSystemSettings:LoadSystemSettings']
            local_pc.Player.ViewportClient.GetViewportSize.return_value = (None, SimpleNamespace(X=1920, Y=540))
            option = SimpleNamespace(Name='Resolution', CurrValue=0, ValueCount=1, ValueStrings=['1280x720'])
            settings = SimpleNamespace(SystemOptions=[option], QueuedResolution=-1,
                                       SupportedResolutions=[SimpleNamespace(Width=1280, Height=720)])
            for _ in range(2):
                reload_settings(settings, None, None, None)
            assert option.ValueStrings == ['1280x720', '1920x540'] and option.CurrValue == 1
            settings.QueuedResolution = option.CurrValue = 0
            reload_settings(settings, None, None, None)
            assert option.CurrValue == 0
            assert 'WillowGame.PauseGFxMovie:Start' not in callbacks
            player_tick = callbacks['Engine.PlayerController:PlayerTick']
            local_pc.IsZoomed.return_value = True
            player_tick(local_pc, None, None, None)
            assert local_pc.HUDScaleE == 1.5 and place.call_count == 1
            local_pc.SetPlayerFOV.assert_not_called()
            local_pc.IsZoomed.return_value = False
            for _ in range(2):
                player_tick(local_pc, None, None, None)
            local_pc.SetPlayerFOV.assert_called_once_with(80)
            local_pc.HUDScaleE = 1.
            callbacks['WillowGame.WillowPlayerController:SetHUDScaleFromProfile'](local_pc, None, None, None)
            assert local_pc.HUDScaleE == 1.5
            hud_movie = local_pc.GetHUDMovie.return_value
            hud_movie.GetPrimaryPlayerWPC.return_value = local_pc
            hud_movie.HUDGFxDef = None
            hud_movie.MyDefinition = hud_definition()
            for event in ('Start', 'ApplyElementScaling', 'ApplyElementScaling'):
                local_pc.HUDScaleE = 1.
                callbacks['WillowGame.WillowHUDGFxMovie:' + event](hud_movie, None, None, None)
                assert local_pc.HUDScaleE == 1.5
                assert mission_gap(hud_movie.HUDGFxDef or hud_movie.MyDefinition, 1.5) == 12
                if event == 'Start':
                    hud_movie.HUDGFxDef = hud_definition()
            hud_movie.ApplyElementScaling.assert_not_called()
            hud_movie.GetPrimaryPlayerWPC.return_value = remote
            remote.HUDScaleE = .9
            callbacks['WillowGame.WillowHUDGFxMovie:Start'](hud_movie, None, None, None)
            assert remote.HUDScaleE == .9

        for size in (0, 80, 100, 120):
            loaded_hud = hud_definition()
            config_path.write_text(json.dumps(dict(cfg, kind=auto.BL2, automatic=False,
                horizontal_resolution=[1920, 540], horizontal_layout=dict(hud_scale=size, hud_spread=0))))
            callbacks.clear()
            bl2_session.load()
            assert loaded_hud.ScaledElements[0].Anchor == (top if size > 100 else middle)

    # A guest's native callback, including on a fresh save, must reach the
    # same session that drives PlayerTick. Back never starts the campaign.
    registered_goty = {}
    def goty_hook(path, *timing):
        def register(callback):
            registered_goty[path] = callback
            registered_goty[path, timing[0] if timing else None] = callback
            return callback
        return register
    lobby = SimpleNamespace(Class=SimpleNamespace(Name='WillowGFxMenuLobby2'), ScreenStack=[],
                            extChangeCharacter=Mock(), DoStartGame=Mock())
    guest_pc = SimpleNamespace(Player=SimpleNamespace(ControllerId=0), PlayerReplicationInfo=None,
        GFxUIManager=SimpleNamespace(GetPlayingMovie=lambda:lobby), Pawn=None,
        WorldInfo=SimpleNamespace(bIsMenuLevel=True, NetMode=0))
    sdk_goty = SimpleNamespace(hook=goty_hook, build_mod=Mock(return_value=mod), get_pc=lambda:guest_pc)
    test_session = Session(dict(cfg, kind=GOTY, camera={'world':95, 'weapon_degrees':15}, framerate_mode=auto.GOTY_FRAMERATE_MODE), now=lambda:clock[0])
    config_path.write_text(json.dumps(test_session.config))
    with patch.object(bl2_session,'__file__',str(module_path)),patch.object(bl2_session,'Session',return_value=test_session),patch.dict(sys.modules,{
            'mods_base':sdk_goty, 'unrealsdk':SimpleNamespace(logging=Mock()),
            'unrealsdk.unreal':SimpleNamespace(WeakPointer=lambda obj: lambda: obj),
            'unrealsdk.hooks':SimpleNamespace(Type=SimpleNamespace(POST='post', PRE='pre'),
                Block='block', Unset=Ellipsis, prevent_hooking_direct_calls=nullcontext)}):
        bl2_session.load()
        weapon = registered_goty['WillowGame.WillowPlayerController:GetFOVAngleForeground', 'pre']
        pawn = SimpleNamespace(Weapon=object())
        armed = SimpleNamespace(Pawn=pawn, ViewTarget=pawn, bCinematicMode=False, bUIPlaneFOV=False,
                                IsZoomed=lambda:False, IsLocalPlayerController=lambda:True)
        assert weapon(armed, None, Ellipsis, lambda:75.0) == ('block', 90.0)
        for event in ('ApplyCharacterClassDefaults', 'OnPlayerClassChange'):
            apply_fov = registered_goty['WillowGame.WillowPlayerController:' + event, 'post']
            controller = Mock()
            controller.IsLocalPlayerController.return_value = True
            apply_fov(controller, None, None, None)
            controller.IsLocalPlayerController.return_value = False
            apply_fov(controller, None, None, None)
            controller.ConsoleCommand.assert_called_once_with('FOV 95', False)
        assert 'WillowGame.WillowPlayerCamera:UpdateViewTarget' not in registered_goty
        profile_hook = 'WillowGame.WillowPlayerController:SetSettingsFromProfile'
        assert (profile_hook, 'pre') not in registered_goty
        restore_cap = registered_goty[profile_hook, 'post']
        for is_local in (True, False):
            controller = Mock()
            controller.IsLocalPlayerController.return_value = is_local
            for _ in range(2):
                restore_cap(controller, None, None, None)
            assert controller.SetFramerateMode.call_count == (2 if is_local else 0)
            if is_local:
                controller.SetFramerateMode.assert_called_with(3)
            controller.ProfileSettings.SetProfileSettingValueIdByName.assert_not_called()
            controller.ConsoleCommand.assert_not_called()
        observe = registered_goty['WillowGame.WillowPlayerController:LoadPlayerProfile']
        loaded = SimpleNamespace(SaveGameId=1, PlayerClassDefinition=SimpleNamespace(Name='Mordecai'))
        observe(guest_pc, SimpleNamespace(NewProfile=loaded), None, None)
        assert test_session.guest_profile.loaded() is loaded
        unrelated = SimpleNamespace(PlayerReplicationInfo=None, WorldInfo=guest_pc.WorldInfo)
        observe(unrelated, SimpleNamespace(NewProfile=None), None, None)
        guest_pc.WorldInfo.NetMode = 3
        observe(guest_pc, SimpleNamespace(NewProfile=None), None, None)
        assert test_session.guest_profile.loaded() is loaded
        observe_switch = registered_goty['WillowGame.WillowPlayerController:ServerSwitchPlayerClass']
        test_session.guest_profile.selected = (1, 'Mordecai')
        switch_args = SimpleNamespace(NewPlayerClass=loaded.PlayerClassDefinition)
        observe_switch(unrelated, switch_args, None, None)
        assert not test_session.guest_profile.ready_sent
        observe_switch(guest_pc, switch_args, None, None)
        assert test_session.guest_profile.ready_sent
        guest_pc.WorldInfo.NetMode = 0
        tick = registered_goty['Engine.PlayerController:PlayerTick']
        select = registered_goty['WillowGame.WillowGFxMenuLobby2:extSelectCharacter']
        tick(guest_pc,None,None,None)
        lobby.extChangeCharacter.assert_called_once_with(PlayerID=0, MenuTag='SelChar')
        for tag in ('Back', 'ExistingChar'):
            select(lobby,SimpleNamespace(MenuTag=tag),None,None)
            clock[0] += 1
            tick(guest_pc,None,None,None)
        lobby.DoStartGame.assert_not_called()
        select(lobby,SimpleNamespace(MenuTag='NewChar'),None,None)
        for _ in range(2):
            clock[0] += 1
            tick(guest_pc,None,None,None)
        lobby.DoStartGame.assert_called_once_with()
    # Auto camera on a wide vertical tile also works without LAN or portrait resizing.
    config_path.write_text(json.dumps(dict(cfg, kind=GOTY, automatic=False, auto_world_fov=True,
                                          camera={'world':100, 'weapon_percent':20})))
    registered_goty.clear()
    mod.reset_mock()
    with patch.object(bl2_session, '__file__', str(module_path)), patch.dict(sys.modules, {
            'mods_base':sdk_goty, 'unrealsdk':SimpleNamespace(logging=Mock()),
            'unrealsdk.hooks':SimpleNamespace(Type=SimpleNamespace(POST='post', PRE='pre'),
                Block='block', Unset=Ellipsis, prevent_hooking_direct_calls=nullcontext)}):
        bl2_session.load()
        mod.enable.assert_called_once_with()
        world_fov = registered_goty['WillowGame.WillowPlayerController:ApplyCharacterClassDefaults', 'post']
        controller = Mock()
        controller.IsLocalPlayerController.return_value = True
        world_fov(controller, None, None, None)
        controller.ConsoleCommand.assert_called_once_with('FOV 100', False)
        # Restore the split camera in memory only, even after profile reloads.
        restore_world = registered_goty['WillowGame.WillowPlayerController:SetFOVFromProfile', 'post']
        controller.ConsoleCommand.reset_mock()
        restore_world(controller, None, None, None)
        controller.ConsoleCommand.assert_called_once_with('FOV 100', False)
        controller.ProfileSettings.SetProfileSettingValueIntByName.assert_not_called()
        # Exact native menu order: store the slider value, restore from profile,
        # then reapply character defaults on travel.
        slider = registered_goty['WillowGame.WillowGFxMenu:SetIntProfileValue', 'pre']
        menu_owner = SimpleNamespace(wpOwner=controller)
        slider(menu_owner, SimpleNamespace(SettingName='FOV', IValue=105), None, None)
        slider(menu_owner, SimpleNamespace(SettingName='Brightness', IValue=75), None, None)
        restore_world(controller, None, None, None)
        controller.ConsoleCommand.assert_called_with('FOV 105', False)
        world_fov(controller, None, None, None)
        controller.ConsoleCommand.assert_called_with('FOV 105', False)
        controller.ProfileSettings.SetProfileSettingValueIntByName.assert_not_called()
        controller.ConsoleCommand.reset_mock()
        controller.IsLocalPlayerController.return_value = False
        restore_world(controller, None, None, None)
        controller.ConsoleCommand.assert_not_called()
        weapon = registered_goty['WillowGame.WillowPlayerController:GetFOVAngleForeground', 'pre']
        assert weapon(armed, None, Ellipsis, lambda:80.0) == ('block', 96.0)
        assert weapon(armed, None, Ellipsis, lambda:75.0) == ('block', 90.0)
        armed.IsZoomed = lambda:True
        assert weapon(armed, None, Ellipsis, lambda:50.0) is None
    # Reproduce the reported 320x200 selection / 774x688 client. Only the
    # native positive confirmation may persist the mode. Refusing borderless
    # gets at most one fullscreen fallback and no continuous size requests.
    rate = SimpleNamespace(Numerator=60000, Denominator=1001)
    modes = [SimpleNamespace(Width=w, Height=h, RefreshRate=rate)
             for w, h in ((320, 200), (960, 1080), (1920, 1080))]
    options = [SimpleNamespace(Name='Fullscreen', CurrValue=1),
               SimpleNamespace(Name='Resolution', CurrValue=0)]
    deltas = [SimpleNamespace(OldValue=-1, NewValue=-1) for _ in options]
    pc = Mock()
    pc.IsLocalPlayerController.return_value = True
    menu = SimpleNamespace(wpOwner=pc, SystemOptions=options, SystemOptionDeltas=deltas,
                           SupportedResolutions=modes, InitSystemOptions=Mock())
    pref = player/'borderlands-goty-window-mode'
    clock[0] = 0
    messages = []
    video = bl2_session.GotyPortraitVideo((960, 1080), pref, messages.append, now=lambda:clock[0])
    video.start(menu)
    pc.SetWindowMode.assert_called_once_with(0)
    for moment in (0.25, 0.5, 2.5, 3.0, 5.0, 10.0):
        clock[0] = moment
        video.tick(pc, lambda _: (774, 688))
    assert [c.args for c in pc.SetWindowMode.call_args_list] == [(0,)]
    assert [c.args for c in pc.ConsoleCommand.call_args_list] == [('SetRes 960x1080@60000/1001', False)]
    assert video.check_at is None and video.request_at is None
    video.start(menu)
    assert pc.SetWindowMode.call_count == 1 and pref.read_text() == '0'
    deltas[0].OldValue, deltas[0].NewValue = 2, 1
    deltas[1].NewValue = 2  # the split target still takes precedence
    video.start(menu, accepted=True)
    pc.ProfileSettings.SetProfileSettingValueIdByName.assert_called_once_with('SetWindowMode', 1)
    assert pref.read_text() == '1'
    reopened = bl2_session.GotyPortraitVideo((960, 1080), pref, messages.append, now=lambda:clock[0])
    reopened.start(menu)
    pc.SetWindowMode.assert_called_with(1)
    clock[0] += 1
    reopened.tick(pc, lambda _: (960, 1080))
    clock[0] += 3
    reopened.tick(pc, lambda _: (960, 1080))
    assert reopened.check_at is None and reopened.mode == 1
    # Guests rebuild their local HUD on network travel, sometimes after possession.
    from types import SimpleNamespace
    updates = []
    movie = SimpleNamespace(UpdateMainFrame=updates.append)
    local = SimpleNamespace(WorldInfo=SimpleNamespace(NetMode=2), Pawn=object(), myHUD=None)
    hud = bl2_session.GuestHudLayout(now=lambda: clock[0])
    hud.tick(local)
    local.WorldInfo.NetMode = bl2_session.NET_CLIENT
    hud.tick(local)
    local.myHUD = SimpleNamespace(GetHUDMovie=lambda: movie)
    clock[0] += 2
    hud.tick(local)
    clock[0] += 2
    hud.tick(local)
    assert updates == [True]
    local.WorldInfo.NetMode = 2
    hud.tick(local)
    local.WorldInfo.NetMode = bl2_session.NET_CLIENT
    hud.tick(local)
    assert updates == [True, True]

    horizontal = bl2_session.GotyPortraitVideo((1920, 540), player/'horizontal-mode', messages.append,
                                               now=lambda:clock[0], horizontal=True)
    horizontal.start(menu)
    pc.SetWindowMode.assert_called_with(0)
    clock[0] += 1
    horizontal.tick(pc, lambda _: (1920, 540))
    pc.ConsoleCommand.assert_called_with('SetRes 1920x540', False)
    # Returning from horizontal must discard the previous portrait windowed mode,
    # including when UE3 still enumerates only the horizontal resolution.
    portrait = bl2_session.GotyPortraitVideo((960, 1080), pref, messages.append, now=lambda:clock[0])
    portrait.start(SimpleNamespace(**(vars(menu) | {'SupportedResolutions': [modes[0]]})))
    pc.SetWindowMode.assert_called_with(0)
    clock[0] += 1
    portrait.tick(pc, lambda _: (960, 853))
    pc.ConsoleCommand.assert_called_with('SetRes 960x1080', False)
    assert pref.read_text() == '0'
    # Migrate an existing portrait session, then return to it from horizontal.
    # An explicitly confirmed mode belongs to this player's native portrait tile.
    def native_video():
        return bl2_session.GotyPortraitVideo((960, 1080), pref, messages.append,
                                             now=lambda:clock[0], native_portrait=True)

    native = native_video()
    native.start(menu)
    pc.SetWindowMode.assert_called_with(2)
    clock[0] += 1
    native.tick(pc, lambda _: (960, 1080))
    pc.ConsoleCommand.assert_called_with('SetRes 960x1080@60000/1001', False)
    native.start(menu, accepted=True)
    pc.SetWindowMode.assert_called_with(1)
    bl2_session.GotyPortraitVideo((1920, 540), player/'horizontal-mode', messages.append, horizontal=True).start(menu)
    native = native_video()
    native.start(menu)
    pc.SetWindowMode.assert_called_with(1)
    for step in (1, 3):
        clock[0] += step
        native.tick(pc, lambda _: (774, 688))
    pc.SetWindowMode.assert_called_with(2)
    assert native_video().mode == 1
    assert pref.read_text() == '0'
    # The display module also works without a LAN session. A profile reload
    # can only suppress its nested mode reset; a normal menu call passes.
    registered_goty.clear()
    local_sdk = SimpleNamespace(hook=goty_hook, build_mod=Mock(return_value=mod), get_pc=lambda:pc)
    portrait_guest = player.with_name('j2')
    portrait_guest.mkdir(exist_ok=True)
    display_config = dict(cfg, kind=GOTY, index=1, player=str(portrait_guest), automatic=False,
                          portrait_resolution=[960, 1080], vertical_scope=True, portrait_hip_aim=True)
    config_path.write_text(json.dumps(display_config))
    mod.reset_mock()
    with patch.object(bl2_session, '__file__', str(module_path)), patch.dict(sys.modules, {
            'mods_base': local_sdk,
            'unrealsdk': SimpleNamespace(logging=Mock(), make_struct=Mock()),
            'unrealsdk.hooks': SimpleNamespace(Type=SimpleNamespace(POST='post', PRE='pre',
                                               POST_UNCONDITIONAL='finally'), Block='blocked')}):
        bl2_session.load()
        mod.enable.assert_called_once()
        # Even a plan left by an older installation must use the game's own sights.
        for native_hook in ('Engine.Pawn:GetBaseAimRotation', 'WillowGame.WillowPlayerController:GetAdjustedAimFor',
                            'WillowGame.WillowWeapon:AdjustFOVAngle', 'WillowGame.WillowPlayerController:ShowScreenParticle',
                            'WillowGame.WillowHUD:PostRender'):
            assert native_hook not in registered_goty
        start_video = registered_goty['WillowGame.WillowGFxMenuFrontend:OnScreenActivated', 'post']
        start_video(menu, SimpleNamespace(Screen=SimpleNamespace(MenuTag='Main')), None, None)
        restoring = 'WillowGame.WillowPlayerController:SetSettingsFromProfile'
        resize = registered_goty['WillowGame.WillowPlayerController:SetWindowMode', 'pre']
        assert resize(pc, None, None, None) is None
        registered_goty[restoring, 'pre'](pc, None, None, None)
        assert resize(pc, None, None, None) == 'blocked'
        registered_goty[restoring, 'finally'](pc, None, None, None)
        assert resize(pc, None, None, None) is None
        assert 'WillowGame.WillowGFxMenuLobby2:extSelectCharacter' not in registered_goty
    # BL2 uses the native browser alone, never a second direct connection.
    client=Session(dict(cfg,index=1),now=lambda:clock[0])
    client_pc=Mock()
    for elapsed in (0, 20, 40, 120):
        clock[0] = elapsed
        client.tick(client_pc, SimpleNamespace(NetMode=0))
    client_pc.ClientTravel.assert_not_called()
    client_pc.ConsoleCommand.assert_not_called()
    host.close();assert not path.exists()
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    player = root/'runtime/j3'
    prefix = player/'prefix'
    game = prefix/'drive_c/goty'
    binary = game/'binaries'/'WIN64'
    binary.mkdir(parents=True)
    (binary/'BorderlandsGOTY.exe').touch()
    archive, _, _ = auto.sdk_source(root, GOTY)
    archive.parent.mkdir()
    with zipfile.ZipFile(archive,'w') as sdk:
        sdk.writestr('Binaries/Win64/dinput8.dll',b'LOADER')
        sdk.writestr('Binaries/Win64/Plugins/unrealsdk.dll',b'SDK')
        sdk.writestr('Binaries/Win64/Plugins/pyunrealsdk.dll',b'PYSDK')
        sdk.writestr('sdk_mods/__main__.py',b'# bootstrap')
    compatibility = root/auto.GOTY_COMPATIBILITY
    compatibility.mkdir(parents=True)
    (compatibility/'unrealsdk.dll.gz').write_bytes(gzip.compress(b'COMPATIBLE SDK'))
    (compatibility/'pyunrealsdk.dll.gz').write_bytes(gzip.compress(b'COMPATIBLE PYSDK'))
    plugins = binary/'Plugins'
    plugins.mkdir()
    (plugins/'unrealsdk.dll').write_bytes(b'SDK')
    (plugins/'pyunrealsdk.dll').write_bytes(b'PYSDK')
    (root/'partydeck_bl2_session.py').write_bytes(b'# companion')
    plan = dict(kind=GOTY, base=str(root), player=str(player), token='a'*32,
                count=4, index=2, host_player=3, port=7781, automatic=True, host_address='192.168.247.13')
    command = r'"binaries\WIN64\BorderlandsGOTY.exe" -nosplash'
    expected = command+' -port=7781 -multihome=192.168.247.13'
    assert auto.command_arguments(command,plan)==(expected,True)
    assert auto.command_arguments(command,dict(plan,index=1))==(command,True)
    assert auto.command_arguments('Borderlands.exe',plan)==('Borderlands.exe',False)
    custom = command + ' -windowed -ResX=1280 -ResY=720'
    assert auto.command_arguments(custom, dict(plan, index=1)) == (custom, True)
    batch = game/'start.bat'
    original = ('@echo off\r\nstart "" '+command+'\r\n').encode()
    batch.write_bytes(original)
    with patch.object(auto,'GOTY_SDK_SHA256',hashlib.sha256(archive.read_bytes()).hexdigest()):
        assert auto.launch_command('cmd /c start.bat',plan)=='cmd /c start.bat'
        auto.prepare_game(game,prefix,plan)
        assert batch.read_bytes()==('@echo off\r\nstart "" '+expected+'\r\n').encode()
        assert (binary/'dinput8.dll').read_bytes()==b'LOADER'
        assert (plugins/'unrealsdk.dll').read_bytes()==b'COMPATIBLE SDK'
        assert (plugins/'pyunrealsdk.dll').read_bytes()==b'COMPATIBLE PYSDK'
        previous = b'PREVIOUS COMPATIBLE SDK'
        (plugins/'unrealsdk.dll').write_bytes(previous)
        with patch.object(auto,'GOTY_PREVIOUS_UNREALSDK_SHA256',hashlib.sha256(previous).hexdigest()):
            auto.prepare_game(game,prefix,plan)
        assert (plugins/'unrealsdk.dll').read_bytes()==b'COMPATIBLE SDK'
        auto.prepare_game(game,prefix,plan)
        assert (player/'autoconnect-sdk-ready').is_file()
        assert not (game/'Binaries/Win32').exists()
        cfg = game/'sdk_mods/partydeck_session.json'
        assert json.loads(cfg.read_text())['automatic']
        assert json.loads(cfg.read_text())['framerate_mode'] == 3
        auto.prepare_game(game,prefix,dict(plan,automatic=False))
        assert not json.loads(cfg.read_text())['automatic']
        assert batch.read_bytes()==original
        assert not (player/'autoconnect-sdk-ready').exists()

        # Exercise the PartyDeck profile with the SDK installed in a reused overlay.
        native = root/'batocera-wine'
        source = '#!/bin/bash\ngetWine_var() { echo BorderlandsGOTY.exe; }\n'
        for name in ('play_wine','play_pc','play_squashfs'):
            source += name+'() {\n WINE_CMD=$(getWine_var "${WINEPOINT}" "CMD" "explorer")\n'
            source += ' (cd "${WINEPOINT}/${WINE_DIR}" && eval "$WINE_ENV" /usr/bin/env)\n' * 2
            source += '}\n'
        source += f'WINEPOINT={shlex.quote(str(prefix))}\nWINE_DIR=drive_c/goty/binaries/WIN64\n'
        source += "WINE_ENV='PARTYDECK_TEST_ENV=kept'\nplay_wine\n"
        native.write_text(source)
        rom = root/'Borderlands GOTY Enhanced.wine'
        rom.mkdir()
        profile = defaults(rom)
        profile[GOTY].update(private_matchmaking=True, host_player=2, weapon_fov_offset=10, names=['', '', 'Élodie', ''], language='french')
        env = dict(os.environ, PARTYDECK_SESSION_TOKEN='a'*32, PARTYDECK_SESSION_PLAYERS='4',
                   PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080',
                   PARTYDECK_GOTY_HOST='192.168.247.12',
                   WINEDLLOVERRIDES='dxgi=n')
        with patch('partydeck_profiles.profile_path',return_value=rom), \
             patch('partydeck_profiles.read_profile',return_value=profile), \
             patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'), \
             patch.dict(os.environ,env):
            auto.install_hook(Path(auto.__file__).parent,rom,player)
        assert (binary/'dinput8.dll').read_bytes()==b'LOADER'
        quick_match = json.loads((player/'autoconnect-launch.json').read_text())
        assert quick_match['portrait_resolution'] == [960, 1080]
        assert 'two_player_portrait' not in quick_match
        assert quick_match['camera'] == {'weapon_degrees':10}
        assert quick_match['private_matchmaking'] and quick_match['automatic']
        assert quick_match['host_address'] == '192.168.247.12' and quick_match['host_player'] == 2
        for index in range(4):
            instance = dict(quick_match, index=index, player=str(player.parent/f'j{index+1}'))
            assert auto.marker(instance) == player.parent/'j2/autoconnect-host.json'
            expected_args = ['-port=7777', '-multihome=192.168.247.12'] if index == 1 else []
            assert auto.game_arguments(instance) == expected_args
            assert (Session(instance).guest_menu is None) == (index == 1)
        with patch('partydeck_goty_lobby.prepare_view') as prepare_steam:
            auto.prepare_game(binary, prefix, dict(quick_match, base=str(root)))
        prepare_steam.assert_called_once()
        assert (player/'autoconnect-sdk-ready').is_file()
        assert json.loads(cfg.read_text())['host_address'] == '192.168.247.12'
        assert quick_match['names'][2]=='Élodie' and quick_match['language']=='french'
        launcher = player/'batocera-wine-autoconnect'
        assert 'dinput8=n,b' in launcher.read_text()
        assert 'WINEDEBUG=' not in launcher.read_text()
        subprocess.run(['bash','-n',str(launcher)],check=True)
        profile[GOTY]['private_matchmaking'] = False
        # A guest may reuse this Split profile with a different host and auto-join off.
        linked = dict(profile, play_mode='lan', lan_role='guest')
        with patch('partydeck_profiles.profile_path',return_value=rom), \
             patch('partydeck_profiles.read_profile',return_value=linked), \
             patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'), \
             patch.dict(os.environ,env | dict(PARTYDECK_GOTY_HOST='192.168.247.11', PARTYDECK_SCREEN_PLAYERS='1')):
            auto.install_hook(Path(auto.__file__).parent,rom,player)
        guest = json.loads((player/'autoconnect-launch.json').read_text())
        assert guest['automatic'] and guest['private_matchmaking'] and guest['host_player'] == 1
        assert not {'camera', 'auto_world_fov', 'portrait_resolution', 'horizontal_resolution'} & guest.keys()
        assert guest['host_address'] == guest['lan_host'] == '192.168.247.11'
        assert auto.marker(guest) == player.parent/'j1/autoconnect-host.json'
        assert not linked[GOTY]['private_matchmaking'] and linked[GOTY]['host_player'] == 2

        with patch('partydeck_profiles.profile_path',return_value=rom), \
             patch('partydeck_profiles.read_profile',return_value=profile), \
             patch('shutil.which',return_value=str(native)),patch.object(auto.subprocess,'run'), \
             patch.dict(os.environ,env):
            auto.install_hook(Path(auto.__file__).parent,rom,player)
        assert 'WINEDEBUG=' not in launcher.read_text()
        assert 'dinput8=b' not in launcher.read_text()
        offline_plan = json.loads((player/'autoconnect-launch.json').read_text())
        assert not offline_plan['automatic'] and 'camera' not in offline_plan
        assert offline_plan['portrait_resolution'] == [960, 1080]
        auto.prepare_game(binary, prefix, dict(offline_plan, base=str(root)))
        display_only = json.loads(cfg.read_text())
        assert not display_only['automatic'] and display_only['portrait_resolution'] == [960, 1080]
        assert (player/'autoconnect-sdk-ready').is_file() and 'framerate_mode' not in display_only

        profile[GOTY].update(fov=0, weapon_fov_offset=0)
        with patch('partydeck_profiles.profile_path', return_value=rom), \
             patch('partydeck_profiles.read_profile', return_value=profile), \
             patch('shutil.which', return_value=str(native)), patch.object(auto.subprocess,'run'), \
             patch.dict(os.environ, env | dict(PARTYDECK_SESSION_PLAYERS='2', PARTYDECK_SESSION_SPLIT='vertical',
                                                PARTYDECK_PLAYER_WIDTH='1920')):
            for private in (False, True):
                profile[GOTY]['private_matchmaking'] = private
                auto.install_hook(Path(auto.__file__).parent, rom, player)
                vertical = json.loads((player/'autoconnect-launch.json').read_text())
                assert vertical['auto_world_fov'] is True
                assert vertical['camera'] == {'world':100, 'weapon_percent':20}
                assert 'portrait_resolution' not in vertical and vertical['automatic'] == private
                with patch('partydeck_goty_lobby.prepare_view'):
                    auto.prepare_game(binary, prefix, dict(vertical, base=str(root)))
                assert json.loads(cfg.read_text())['camera'] == vertical['camera']
            os.environ['PARTYDECK_PLAYER_WIDTH'] = '960'
            auto.install_hook(Path(auto.__file__).parent, rom, player)
            portrait_plan = json.loads((player/'autoconnect-launch.json').read_text())
            assert portrait_plan['two_player_portrait']
            with patch('partydeck_goty_lobby.prepare_view'):
                for matched in (False, True):
                    with patch.object(auto, 'bind_goty_portrait_executable', return_value=matched) as bind:
                        auto.prepare_game(binary, prefix, dict(portrait_plan, base=str(root)))
                    bind.assert_called_once_with(auto.child(binary, 'borderlandsgoty.exe'), player)
                    active = json.loads(cfg.read_text())
                    assert active['portrait_resolution'] == [960, 1080] and active['camera'] == portrait_plan['camera']
                    assert active.get('native_portrait', False) == matched
                    for key in ('portrait_hip_aim', 'portrait_ads_calibration', 'vertical_scope'):
                        assert key not in active and key not in portrait_plan
            os.environ.update(PARTYDECK_SESSION_SPLIT='horizontal', PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540')
            auto.install_hook(Path(auto.__file__).parent, rom, player)
            horizontal_plan = json.loads((player/'autoconnect-launch.json').read_text())
            assert horizontal_plan['auto_world_fov'] is True
            assert 'two_player_portrait' not in horizontal_plan
            assert horizontal_plan['horizontal_resolution'] == [1920, 540] and horizontal_plan['camera'] == {'world':75}
            with patch('partydeck_goty_lobby.prepare_view'), patch.object(auto, 'bind_goty_portrait_executable') as bind:
                auto.prepare_game(binary, prefix, dict(horizontal_plan, base=str(root)))
                bind.assert_not_called()

        (plugins/'pyunrealsdk.dll').write_bytes(b'OTHER PYSDK')
        assert not auto.configure_sdk(binary,player,plan,(prefix,player))
        assert (plugins/'pyunrealsdk.dll').read_bytes()==b'OTHER PYSDK'
        (binary/'dinput8.dll').write_bytes(b'OTHER LOADER')
        assert not auto.configure_sdk(binary,player,plan,(prefix,player))
        assert (binary/'dinput8.dll').read_bytes()==b'OTHER LOADER'

    clock = [0]
    host = auto.WillowHost(player,7781,plan['token'],plan['host_address'],GOTY)
    gameplay = bl2_session.GotyHost(host.gameplay,now=lambda:clock[0])
    world = Mock(NetMode=0, bIsMenuLevel=False, NextURL='', GRI=None,
                 GetMapName=Mock(return_value='Arid_SkagGully_P'))
    pc = SimpleNamespace(Pawn=None, bCinematicMode=False, bIgnoreMoveInput=0, PlayerReplicationInfo=None)
    gameplay.tick(pc,world)
    world.ServerTravel.assert_not_called()
    pc.Pawn = object()
    pc.bCinematicMode = True
    for _ in range(gameplay.PLAYABLE_DELAY + 1):
        clock[0] += 1
        gameplay.tick(pc,world)
    world.ServerTravel.assert_not_called()
    pc.bCinematicMode = False
    pc.bIgnoreMoveInput = 1
    for _ in range(gameplay.PLAYABLE_DELAY + 1):
        clock[0] += 1
        gameplay.tick(pc,world)
    world.ServerTravel.assert_not_called()
    pc.bIgnoreMoveInput = 0
    for _ in range(gameplay.PLAYABLE_DELAY):
        clock[0] += 1
        gameplay.tick(pc,world)
    world.ServerTravel.assert_not_called()
    world.GetMapName.return_value = 'Arid_Badlands_P'
    for _ in range(gameplay.PLAYABLE_DELAY):
        clock[0] += 1
        gameplay.tick(pc,world)
    world.ServerTravel.assert_not_called()
    clock[0] += 1
    gameplay.tick(pc,world)
    world.ServerTravel.assert_called_once_with('Arid_Badlands_P?listen?bIsLanMatch=1',False)
    assert not host.gameplay.exists()
    with patch.object(auto,'bl2_owns_port',return_value=True):
        host.poll()
    assert not host.path.exists()
    # A listening socket and a queued LAN URL still belong to the old world.
    clock[0] += 1
    world.NextURL = 'Arid_Badlands_P?listen?bIsLanMatch=1'
    gameplay.tick(pc,world)
    assert not host.gameplay.exists()
    clock[0] += 1
    world.NextURL = ''
    world.NetMode = 2
    pc.bCinematicMode = True
    gameplay.tick(pc,world)
    assert not host.gameplay.exists()
    clock[0] += 1
    pc.bCinematicMode = False
    gameplay.tick(pc,world)
    host.next_check = 0
    with patch.object(auto,'bl2_owns_port',return_value=False):
        host.poll()
    assert not host.path.exists()
    host.next_check = 0
    with patch.object(auto,'bl2_owns_port',return_value=True):
        host.poll()
    native_marker = root/'native-lan-ready'
    native_host = bl2_session.GotyHost(native_marker,now=lambda:clock[0])
    native_world = Mock(NetMode=2, bIsMenuLevel=False, NextURL='', GRI=None,
                        GetLocalURL=Mock(return_value='Arid_Badlands_P?listen?bIsLanMatch=0'),
                        GetMapName=Mock(return_value='Arid_Badlands_P'))
    native_host.tick(pc,native_world)
    assert native_marker.exists()
    for _ in range(native_host.PLAYABLE_DELAY + 2):
        clock[0] += 1
        native_host.tick(pc,native_world)
    native_world.ServerTravel.assert_not_called()
    assert native_marker.exists()
    world.ServerTravel.assert_called_once()
    host_controller = Mock(Pawn=None)
    Session(dict(plan,host_marker=str(host.path)),now=lambda:clock[0]).tick(
        host_controller,SimpleNamespace(NetMode=0))
    host_controller.ConsoleCommand.assert_not_called()
    host_controller.ClientTravel.assert_not_called()
    # Each guest gets one trip into their own selection screen. Closing the
    # picker, pressing Back or waiting in a dialog must leave the pad in control.
    for index in range(4):
        private_session = Session(dict(plan, index=index, host_player=1), now=lambda:clock[0])
        ui = SimpleNamespace(GetPlayingMovie=Mock())
        local_pc = SimpleNamespace(Pawn=None, GFxUIManager=ui, Player=SimpleNamespace(ControllerId=0))
        local_world = SimpleNamespace(NetMode=0, bIsMenuLevel=True)
        local_pc.WorldInfo = local_world
        screens = {}
        for name in ('WillowGFxMoviePressStart', 'WillowGFxDialogBox', 'WillowGFxMenuFrontend',
                     'WillowGFxMenuLobby2', 'WillowGFxLobbyLoadCharacter', 'WillowGFxMenuLobby2'):
            if name not in screens:
                screens[name] = SimpleNamespace(Class=SimpleNamespace(Name=name))
            movie = screens[name]
            action = {'WillowGFxMoviePressStart':'extContinue','WillowGFxMenuFrontend':'OpenSP',
                      'WillowGFxMenuLobby2':'extChangeCharacter'}.get(name)
            if action and not hasattr(movie,action):
                setattr(movie,action,Mock())
                if action == 'extChangeCharacter':
                    def open_picker(*, PlayerID, MenuTag):
                        assert PlayerID == 0 and MenuTag == 'SelChar'
                    movie.extChangeCharacter.side_effect = open_picker
            ui.GetPlayingMovie.return_value = movie
            for _ in range(2):
                clock[0] += 1
                private_session.tick(local_pc,local_world)
        for screen, action in [('WillowGFxMoviePressStart','extContinue'),
                               ('WillowGFxMenuFrontend','OpenSP'),
                               ('WillowGFxMenuLobby2','extChangeCharacter')]:
            assert getattr(screens[screen],action).call_count == int(index != 0)
        if index:
            screens['WillowGFxMenuLobby2'].extChangeCharacter.assert_called_once_with(PlayerID=0, MenuTag='SelChar')
            lobby = screens['WillowGFxMenuLobby2']
            lobby.DoStartGame = Mock()
            picker = SimpleNamespace(Class=SimpleNamespace(Name='WillowGFxMenuScreenSelectChar'))
            lobby.ScreenStack = [picker]
            private_session.guest_menu.selected()
            private_session.guest_menu.tick(local_pc)
            lobby.DoStartGame.assert_not_called()
            lobby.ScreenStack.clear()
            for _ in range(2):
                private_session.guest_menu.tick(local_pc)
            lobby.DoStartGame.assert_called_once_with()
    # Guests select their own save in the regular offline campaign. Seeing the
    # host's world from a spectator camera must not count as a playable join.
    player_class = object()
    profile = SimpleNamespace(SaveGameId=2, PlayerClassDefinition=SimpleNamespace(Name='CharClass_Siren'))
    saves = SimpleNamespace(GetCachedPlayerProfile=Mock(return_value=profile))
    globals_ = SimpleNamespace(GetWillowSaveGameManager=lambda: saves)
    classes = {'WillowPlayerPawn': player_class, 'WillowGlobals': SimpleNamespace(
        ClassDefaultObject=SimpleNamespace(GetWillowGlobals=lambda: globals_))}
    sdk = SimpleNamespace(find_class=classes.__getitem__)
    with patch.dict(sys.modules, {'unrealsdk': sdk, 'unrealsdk.unreal':
                                 SimpleNamespace(WeakPointer=lambda obj: lambda: obj)}):
        for index in (0,1,3):
            guest_events = []
            client = Session(dict(plan,index=index,host_marker=str(host.path)),
                             now=lambda:clock[0], log=guest_events.append)
            pawn = SimpleNamespace(Class=SimpleNamespace(_inherits=lambda cls: cls is player_class))
            camera = SimpleNamespace(Class=SimpleNamespace(Name='Spectator', _inherits=lambda _: False))
            guest = SimpleNamespace(Pawn=None, ConsoleCommand=Mock(return_value=''), SaveGameName='',
                                    Player=SimpleNamespace(ControllerId=0, UserId=7), GetCachedProfile=lambda: saves.GetCachedPlayerProfile(7),
                                    ClientPublishCachedProfileToPRI=Mock(), ServerSwitchPlayerClass=Mock(),
                                    SetLobbyShown=Mock(), bLoadedClientCharacter=False,
                                    PlayerClass=SimpleNamespace(Name='CharClass_Siren'),
                                    bCinematicMode=False, bIgnoreMoveInput=0, bStatusMenuOpen=False,
                                    IsPaused=lambda: False, PlayerReplicationInfo=SimpleNamespace(bGFxMenuOpen=False))
            local = SimpleNamespace(NetMode=0 if index == 0 else 2, bIsMenuLevel=True, NextURL='')

            def tick_guest():
                clock[0] += 1
                client.tick(guest,local)

            tick_guest()
            clock[0] += 180  # Waiting on a character picker must not expire the join.
            guest.Pawn = pawn
            tick_guest()
            local.bIsMenuLevel = False
            tick_guest()
            guest.SaveGameName = 'Save0002.sav'
            guest.Pawn = camera
            tick_guest()
            guest.Pawn = pawn
            guest.bCinematicMode = True
            tick_guest()
            guest.bCinematicMode = False
            guest.PlayerReplicationInfo.bGFxMenuOpen = True
            tick_guest()
            guest.PlayerReplicationInfo.bGFxMenuOpen = False
            local.NextURL = 'Arid_Badlands_P'
            tick_guest()
            guest.ConsoleCommand.assert_not_called()
            local.NextURL = ''
            # A playable guest and an open host port are insufficient. Keep control
            # locally while the game assigns the new profile a real save id.
            loaded_profile = SimpleNamespace(SaveGameId=-1, PlayerClassDefinition=profile.PlayerClassDefinition)
            client.guest_profile.profile_loaded(loaded_profile)
            saves.GetCachedPlayerProfile.return_value = None
            tick_guest()
            clock[0] += 180
            tick_guest()
            guest.ConsoleCommand.assert_not_called()
            assert client.deadline is None and client.attempts == 0
            loaded_profile.SaveGameId = 2
            other_slot = SimpleNamespace(SaveGameId=1, PlayerClassDefinition=profile.PlayerClassDefinition)
            saves.GetCachedPlayerProfile.return_value = other_slot
            tick_guest()
            guest.ConsoleCommand.assert_not_called()
            saves.GetCachedPlayerProfile.return_value = None
            def cache_profile(*, UserId, Profile):
                assert UserId == 7 and Profile is loaded_profile
                saves.GetCachedPlayerProfile.return_value = Profile
            saves.SetCachedPlayerProfile = Mock(side_effect=cache_profile)
            # A stale frontend must not block a join from a loaded campaign.
            guest.GFxUIManager = SimpleNamespace(GetPlayingMovie=Mock(side_effect=TypeError('menu unavailable')))
            tick_guest()
            guest.GFxUIManager.GetPlayingMovie.assert_not_called()
            guest.ConsoleCommand.assert_called_once_with('open 192.168.247.13:7781',False)
            saves.SetCachedPlayerProfile.assert_called_once_with(UserId=7, Profile=loaded_profile)
            assert client.guest_profile.selected[0] == 2

            local.NetMode = 3
            guest.Pawn = None
            tick_guest()
            assert client.client_mode and not client.joined
            guest.ClientPublishCachedProfileToPRI.assert_not_called()
            clock[0] += 21
            guest.Pawn = camera
            guest.PlayerClass = None
            saves.GetCachedPlayerProfile.return_value = other_slot
            tick_guest()
            guest.ClientPublishCachedProfileToPRI.assert_not_called()
            guest.ServerSwitchPlayerClass.assert_not_called()
            # A deliberate spectator cannot be spawned by the fallback.
            guest.PlayerReplicationInfo.bOnlySpectator = True
            saves.GetCachedPlayerProfile.return_value = loaded_profile
            clock[0] += 5
            tick_guest()
            guest.ServerSwitchPlayerClass.assert_not_called()
            guest.PlayerReplicationInfo.bOnlySpectator = False
            # The native cache may also be empty after the change of world.
            saves.GetCachedPlayerProfile.return_value = None
            clock[0] += 5
            tick_guest()
            clock[0] += 20
            tick_guest()
            guest.ClientPublishCachedProfileToPRI.assert_called_once_with()
            guest.ServerSwitchPlayerClass.assert_called_once_with(loaded_profile.PlayerClassDefinition)
            guest.SetLobbyShown.assert_called_once_with(True)
            assert guest.bLoadedClientCharacter
            assert not client.joined and guest.ConsoleCommand.call_count == 1
            local.NetMode = 0
            local.bIsMenuLevel = True
            tick_guest()
            assert guest.ConsoleCommand.call_count == 1
            local.bIsMenuLevel = False
            guest.Pawn = pawn
            guest.PlayerClass = loaded_profile.PlayerClassDefinition
            tick_guest()
            assert guest.ConsoleCommand.call_count == 2
            local.NetMode = 3
            guest.bIgnoreMoveInput = 1
            tick_guest()
            assert not client.joined
            guest.bIgnoreMoveInput = 0
            guest.PlayerReplicationInfo.bOnlySpectator = True
            tick_guest()
            assert not client.joined
            guest.PlayerReplicationInfo.bOnlySpectator = False
            guest.PlayerClass = None
            tick_guest()
            assert not client.joined
            guest.PlayerClass = SimpleNamespace(Name='CharClass_Siren')
            tick_guest()
            assert not guest_events
            assert client.joined
            local.NetMode = 0
            clock[0] += 21
            tick_guest()
            assert guest.ConsoleCommand.call_count == 2

            # A normal area change can temporarily drop the marker. It is still
            # the same campaign, even if a disconnected guest is in a menu.
            prior = json.loads(host.path.read_text())['campaign']
            local.bIsMenuLevel = True
            guest.Pawn = guest.PlayerClass = None
            guest.SaveGameName = ''
            world.NextURL = 'AnotherArea'
            gameplay.tick(pc, world)
            assert not host.gameplay.exists()
            clock[0] += 1
            world.NextURL = ''
            gameplay.tick(pc, world)
            assert host.gameplay.read_text() == prior
            tick_guest()
            assert guest.ConsoleCommand.call_count == 2

            # Reopen the same host map, address and port in the same process.
            previous_travels = world.ServerTravel.call_count
            world.bIsMenuLevel = True
            gameplay.tick(pc, world)
            assert not host.gameplay.exists()
            tick_guest()
            world.bIsMenuLevel = False
            world.NetMode = 0
            for _ in range(gameplay.PLAYABLE_DELAY + 1):
                clock[0] += 1
                gameplay.tick(pc, world)
            assert world.ServerTravel.call_count == previous_travels + 1
            world.NetMode = 2
            clock[0] += 1
            gameplay.tick(pc, world)
            host.next_check = 0
            with patch.object(auto, 'bl2_owns_port', return_value=True):
                host.poll()  # The Linux watcher never saw the intervening menu.
            assert json.loads(host.path.read_text())['campaign'] != prior
            if index == 1:
                # Wine can still have the old client world when the host reopens.
                local.NetMode = 3
                for _ in range(7):
                    tick_guest()
                guest.ConsoleCommand.assert_called_with('disconnect', False)
                assert guest.ConsoleCommand.call_count == 3
                local.NetMode = 0
            old_calls = guest.ConsoleCommand.call_count
            local.NextURL = 'MenuMap'
            tick_guest()
            assert not client.joined and guest.ConsoleCommand.call_count == old_calls
            local.NextURL = ''
            if index == 3:
                # The guest switched characters. Offer the usual lobby and do
                # not send the old save. After selection the usual join works.
                saves.GetCachedPlayerProfile.return_value = other_slot
                movie = SimpleNamespace(Class=SimpleNamespace(Name='WillowGFxMenuFrontend'), OpenSP=Mock())
                guest.GFxUIManager = SimpleNamespace(GetPlayingMovie=lambda: movie)
                tick_guest()
                movie.OpenSP.assert_called_once_with()
                assert guest.ConsoleCommand.call_count == 2
                client.guest_profile.profile_loaded(other_slot)
                guest.Pawn, guest.PlayerClass = pawn, other_slot.PlayerClassDefinition
                guest.SaveGameName = 'Save0001.sav'
                local.bIsMenuLevel = False
            tick_guest()
            assert client.attempts == 1 and guest.ConsoleCommand.call_count == old_calls + 1
            guest.ConsoleCommand.assert_called_with('open 192.168.247.13:7781', False)
            assert client.guest_profile.selected == (1 if index == 3 else 2, 'CharClass_Siren')
            local.NetMode, local.bIsMenuLevel = 3, False
            guest.Pawn, guest.PlayerClass = camera, None
            tick_guest()
            clock[0] += 9
            tick_guest()
            assert guest.ServerSwitchPlayerClass.call_count == 2 and guest.SetLobbyShown.call_count == 2
            guest.Pawn, guest.PlayerClass = pawn, loaded_profile.PlayerClassDefinition
            tick_guest()
            assert client.joined
            clock[0] += 121
            tick_guest()
            assert guest.ConsoleCommand.call_count == old_calls + 1
    pc.Pawn = None
    gameplay.tick(pc,world)
    host.next_check = 0
    with patch.object(auto,'bl2_owns_port',return_value=True):
        host.poll()
    assert not host.path.exists() and not host.gameplay.exists()

    # Quick Match uses the private Steam library and settings for just this
    # sandbox. Nothing from the original DLL or settings is overwritten.
    from partydeck_goty_lobby import PEERS, bind_original_language, configured_language, library, prepare_view
    target_dll = binary/'steam_api64.dll'
    original_dll = b'ORIGINAL\0SteamClient020\0SteamClient017\0SteamMatchMaking009\0'
    target_dll.write_bytes(original_dll)
    original_ini = binary/'steam_emu.ini'
    original_ini.write_bytes(b'[Settings]\nLanguage=french\n')
    settings = binary/'steam_settings'
    settings.mkdir()
    (settings/'configs.user.ini').write_bytes(b'ORIGINAL SETTINGS')
    replacement = library(root)
    replacement.parent.mkdir()
    replacement.write_bytes(b'REPLACEMENT')
    env = {'PARTYDECK_PRIVATE_LAN_IP':'192.168.247.13',
           PEERS:'192.168.247.11,192.168.247.12,192.168.247.14'}
    with patch.dict(os.environ,env), patch('partydeck_private_lan.verify_offline') as offline, \
         patch('partydeck_goty_lobby.subprocess.run') as mounts:
        prepare_view(binary,player,dict(plan,names=['', '', 'Élodie', ''],language='keep'))
    private = player/'goty-steam-settings'
    offline.assert_called_once()
    assert [entry.args[0] for entry in mounts.call_args_list] == [
        ['mount','--bind',str(private),str(settings)],
        ['mount','--bind',str(replacement),str(target_dll)],
    ]
    assert (private/'steam_appid.txt').read_text() == '729040\n'
    connectivity = ConfigParser()
    connectivity.read(private/'configs.main.ini')
    assert connectivity.getboolean('main::connectivity', 'offline')
    assert not connectivity.getboolean('main::connectivity', 'disable_networking')
    assert (private/'custom_broadcasts.txt').read_text().splitlines() == [
        '192.168.247.11','192.168.247.12','192.168.247.14']
    assert 'account_name=Élodie\n' in (private/'configs.user.ini').read_text()
    assert 'language=french\n' in (private/'configs.user.ini').read_text()
    assert (private/'steam_interfaces.txt').read_bytes()==b'SteamClient017\nSteamMatchMaking009\n'
    assert target_dll.read_bytes() == original_dll
    assert (settings/'configs.user.ini').read_bytes() == b'ORIGINAL SETTINGS'
    assert configured_language(binary,settings,'japanese')=='japanese'
    with patch('partydeck_goty_lobby.subprocess.run') as mounts:
        bind_original_language(binary,player,'italian')
    assert 'Language=italian' in (player/'goty-steam-emu.ini').read_text()
    assert original_ini.read_bytes()==b'[Settings]\nLanguage=french\n'
    mounts.assert_called_once_with(
        ['mount','--bind',str(player/'goty-steam-emu.ini'),str(original_ini)],check=True)

# Real UDP challenge and response, not a mocked readiness boolean.
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as server:
    server.bind(('127.0.0.2',0));server.settimeout(3)
    def respond():
        request,addr=server.recvfrom(2048)
        server.sendto(b'\xff\xff\xff\xffAabcd',addr)
        request,addr=server.recvfrom(2048)
        assert request.endswith(b'abcd')
        server.sendto(b'\xff\xff\xff\xffI\x11name\0map\0folder\0game\0'+struct.pack('<H',550),addr)
    thread=threading.Thread(target=respond);thread.start()
    assert auto.source_ready(server.getsockname()[1],timeout=2,address='127.0.0.2')
    thread.join(timeout=3);assert not thread.is_alive()

print('Autoconnect: launch arguments, private batches, Source readiness, and both Borderlands SDK sessions verified.')
