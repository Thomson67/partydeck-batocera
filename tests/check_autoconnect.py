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
    assert (cfg/auto.SOURCE_HOST).read_text().splitlines()[:3]==[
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

    # Solo and LAN share the profile language. The .pc game is mounted outside the Wine prefix.
    pc_game = root/'Borderlands 2.pc'
    pc_game.mkdir()
    bl_profile = defaults(pc_game)
    bl_profile[auto.BL2].update(game_language='FRA', automatic=False)
    wrapped = pc_game/'Start.cmd'
    original_bl = b'@echo off\r\nstart "" Borderlands2.exe -nosplash -LanguageForCooking=INT\r\n'
    wrapped.write_bytes(original_bl)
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
        assert not (game/'Binaries/Win32/ddraw.dll').exists()
        auto_lan_marker=player.parent/'bl2-auto-lan.mode'
        auto_lan_marker.touch()
        auto.prepare_game(game,prefix,blplan)
        host_plan=json.loads((game/'sdk_mods/partydeck_session.json').read_text())
        assert host_plan['automatic'] and host_plan['auto_lan']
        assert (player/'autoconnect-sdk-ready').exists()
        auto_lan_marker.unlink()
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
    host=auto.WillowHost(player,7777,blplan['token'],'192.168.1.141')
    with patch.object(auto,'bl2_owns_port',return_value=True):
        host.poll()
    path=host.path;clock=[0]
    assert json.loads(path.read_text())==dict(token='a'*32,ready=True,address='192.168.1.141',port=7777)
    cfg=dict(blplan,index=1,host_marker=str(path))

    # Willow2 auto_enable restores saved settings only. A fresh PartyDeck
    # session must explicitly activate the registered local-player hook.
    module_path=game/'sdk_mods/partydeck_session/__init__.py'
    config_path=module_path.parent.parent/'partydeck_session.json'
    config_path.write_text(json.dumps(cfg))
    mod=Mock()
    local_pc=Mock(WorldInfo=SimpleNamespace(NetMode=0))
    hook=Mock(side_effect=lambda path:lambda callback:callback)
    sdk=SimpleNamespace(build_mod=Mock(return_value=mod),get_pc=lambda:local_pc,hook=hook)
    with patch.object(bl2_session,'__file__',str(module_path)),patch.dict(sys.modules,{
            'mods_base':sdk,'unrealsdk':SimpleNamespace(logging=Mock())}):
        bl2_session.load()
        mod.enable.assert_called_once_with()
        hook.assert_called_once_with('Engine.PlayerController:PlayerTick')
        callback,=sdk.build_mod.call_args.kwargs['hooks']
        callback(Mock(),None,None,None)
        local_pc.ClientTravel.assert_not_called()
        callback(local_pc,None,None,None)
        local_pc.ClientTravel.assert_called_once_with('192.168.1.141:7777',0,False)
        local_pc.AttemptNetworkTransition.assert_not_called()
        mod.reset_mock()
        config_path.write_text('{"automatic":false}')
        bl2_session.load()
        mod.enable.assert_not_called()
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
        # UE3 reads the old horizontal value on a later profile restore.
        restore_world = registered_goty['WillowGame.WillowPlayerController:SetFOVFromProfile', 'pre']
        saved = {'FOV': 75}
        controller.ProfileSettings.SetProfileSettingValueIntByName.side_effect = saved.__setitem__
        restore_world(controller, None, None, None)
        assert saved['FOV'] == 100
        # Exact native menu order: store the slider value, restore from profile,
        # then reapply character defaults on travel.
        slider = registered_goty['WillowGame.WillowGFxMenu:SetIntProfileValue', 'pre']
        menu_owner = SimpleNamespace(wpOwner=controller)
        slider(menu_owner, SimpleNamespace(SettingName='FOV', IValue=105), None, None)
        slider(menu_owner, SimpleNamespace(SettingName='Brightness', IValue=75), None, None)
        restore_world(controller, None, None, None)
        assert saved['FOV'] == 105
        world_fov(controller, None, None, None)
        controller.ConsoleCommand.assert_called_with('FOV 105', False)
        saved['FOV'] = 75
        controller.IsLocalPlayerController.return_value = False
        restore_world(controller, None, None, None)
        assert saved['FOV'] == 75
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
    assert '774x688, target 960x1080' in messages[-1]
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
    assert messages[-1] == 'Portrait viewport: 960x1080, target 960x1080.'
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
    hip_guest = player.with_name('j2')
    hip_guest.mkdir(exist_ok=True)
    hip_config = dict(cfg, kind=GOTY, index=1, player=str(hip_guest), automatic=False,
                      portrait_resolution=[960, 1080], vertical_scope=True, portrait_hip_aim=True)
    config_path.write_text(json.dumps(hip_config))
    mod.reset_mock()
    with patch.object(bl2_session,'__file__',str(module_path)),patch.dict(sys.modules,{
            'mods_base':local_sdk, 'unrealsdk':SimpleNamespace(logging=Mock(),find_class=Mock(),make_struct=lambda name, **kw:SimpleNamespace(**kw),
                find_enum=lambda name:SimpleNamespace(PSA_Rectangle=1)),
            'unrealsdk.hooks':SimpleNamespace(Type=SimpleNamespace(POST='post', PRE='pre',
                    POST_UNCONDITIONAL='finally'), Block='blocked', Unset=Ellipsis, prevent_hooking_direct_calls=nullcontext)}):
        bl2_session.load()
        mod.enable.assert_called_once()
        spawn = registered_goty['WillowGame.WillowPlayerController:ShowScreenParticle', 'pre']
        tables = [[0, x, x, x, 0, x, x, 0] for x in (18, 47, 18, 29)]
        modules = [SimpleNamespace(Class=SimpleNamespace(Name='ParticleModuleSize'),
                                   StartSize=SimpleNamespace(LookupTable=t)) for t in tables]
        fx = SimpleNamespace(Name='fx_part_All_Round_GunScopes')
        # The cooked scope has four local-space emitters. Both LODs share
        # their start distributions, and only the glass lacks a spawn location.
        def location_module():
            return SimpleNamespace(Class=SimpleNamespace(Name='ParticleModuleLocation'),
                                   StartLocation=SimpleNamespace(LookupTable=[0, .1, .1, 0, 0, .1, 0, 0]))
        def emitter(mods):
            emitter = SimpleNamespace()
            emitter.LODLevels = [SimpleNamespace(Modules=list(mods), Outer=emitter,
                SpawnModules=list(mods), RequiredModule=SimpleNamespace(ScreenAlignment=0)) for _ in range(2)]
            return emitter
        mask_locations = [location_module() for _ in range(3)]
        glass_material = SimpleNamespace(Class=SimpleNamespace(Name='ParticleModuleMaterialByParameter'))
        fx.Emitters = [emitter([modules[0], glass_material])] + [
            emitter([m, location]) for m, location in zip(modules[1:], mask_locations)]
        construct = Mock(side_effect=lambda *a, **kw: location_module())
        sys.modules['unrealsdk'].construct_object = construct
        pixels = SimpleNamespace(X=960, Y=853)
        pc.Player.ViewportClient.GetViewportSize.return_value = (None, pixels)
        for _ in range(2):
            spawn(pc, SimpleNamespace(Template=fx), None, None)
        assert [t[1] for t in tables] == [x * .65 for x in (18, 47, 18, 29)]
        for t in tables:
            assert abs(t[3] / t[2] - 853 / 1080) < .0001 and t[3] == t[6]
        assert all(lod.RequiredModule.ScreenAlignment == 1 for e in fx.Emitters for lod in e.LODLevels)
        construct.assert_called_once()
        glass = fx.Emitters[0].LODLevels[0].Modules[-1]
        assert all(lod.Modules[-1] is glass and lod.SpawnModules[-1] is glass
                   and len(lod.Modules) == 3 for lod in fx.Emitters[0].LODLevels)
        tables_loc = [m.StartLocation.LookupTable for m in [glass, *mask_locations]]
        assert [t[2] for t in tables_loc] == [0, .1, .1, .1]
        assert all(t[4] == t[7] == tables_loc[0][4] for t in tables_loc)
        # Observed in-game with the previous lift, independently of sprite size.
        pixels_per_unit = (652.5 - 453) / 1.65955
        assert abs(652.5 - tables_loc[0][4] * pixels_per_unit - 539.5) < 1
        pixels.Y = 1080
        spawn(pc, SimpleNamespace(Template=fx), None, None)
        assert all(t[3] == t[2] for t in tables)
        assert all(t[4] == t[7] == 0 for t in tables_loc)
        scope_hook = registered_goty['WillowGame.WillowWeapon:AdjustFOVAngle', 'pre']
        weapon = pc.Pawn.Weapon
        pc.bBehindView = pc.bCinematicMode = pc.bUIPlaneFOV = False
        pc.ViewTarget = pc.Pawn
        angle = SimpleNamespace(FOVAngle=90)
        # The round sight was identified on equip. ZoomState starts the lens
        # even if neither of the boolean flags has caught up with it yet.
        weapon.ZoomState = 1
        pc.IsZoomed.return_value = weapon.IsScoped.return_value = False
        for native, expected in ((89., 90.), (78., 90.), (65., 85.), (45., 65.)):
            assert scope_hook(weapon, angle, Ellipsis, lambda base: native) == ('blocked', expected)
        weapon.ZoomState = 2
        pc.IsZoomed.return_value = weapon.IsScoped.return_value = True
        assert scope_hook(weapon, angle, Ellipsis, lambda base: 30.) == ('blocked', 50.)
        # On release the flags can clear before the engine has opened the lens.
        # A dropped +20 here would briefly zoom the scene back in.
        pc.IsZoomed.return_value = weapon.IsScoped.return_value = False
        weapon.ZoomState = 3
        for native, expected in ((31., 51.), (48., 68.), (70., 90.), (88., 90.), (90., 90.)):
            assert scope_hook(weapon, angle, Ellipsis, lambda base: native) == ('blocked', expected)
        assert scope_hook(weapon, angle, Ellipsis, None) is None
        # A shot from the guest on a 960x853 view lands 113.5 px low. Its host
        # must use that guest's correction, even when its own view has full height.
        pc.GetFOVAngle.return_value = 90
        pc.Pawn.IsFirstPerson.return_value = True
        pc.WorldInfo.NetMode = bl2_session.NET_CLIENT
        pc.PlayerReplicationInfo.PlayerID = 258
        weapon.ZoomState = 0
        weapon.DefinitionData.SightPartDefinition = None
        pixels.Y = 853
        tick_hip = registered_goty['Engine.PlayerController:PlayerTick']
        fire = registered_goty['WillowGame.WillowPlayerController:GetAdjustedAimFor', 'pre']
        args = SimpleNamespace(W=weapon, StartFireLoc=object())
        native = SimpleNamespace(Pitch=65500, Yaw=512, Roll=7)
        original = Mock(return_value=native)
        with patch.object(bl2_session.time, 'monotonic', return_value=15):
            tick_hip(pc, None, None, None)
            block, shot = fire(pc, args, Ellipsis, original)
        assert block == 'blocked' and (shot.Yaw, shot.Roll) == (512, 7)
        pitch100 = bl2_session.portrait_hip_pitch((960, 1080), (960, 853), 100)
        # Replay the measured normal-fire impacts before and after the original
        # correction. Interpolate on the projected plane, where pixels are linear.
        original_y, overshoot_y, reticle_y = 654, 484, 540
        for fov, pitch in ((90, shot.Pitch + 36), (100, pitch100)):
            previous_slope = 227 / 960 * math.tan(math.radians(fov / 2))
            fraction = math.tan(pitch * math.tau / 65536) / previous_slope
            predicted_y = original_y + fraction * (overshoot_y - original_y)
            assert abs(predicted_y - reticle_y) < 2
        assert bl2_session.portrait_hip_pitch((960, 1080), (0, 0), 100) == 0
        original.assert_called_once_with(weapon, args.StartFireLoc)
        assert native.Pitch == 65500
        base_aim = registered_goty['Engine.Pawn:GetBaseAimRotation', 'pre']
        assert base_aim(pc.Pawn, None, Ellipsis, None) is None
        def first_person_aim(w, start):
            _, base = base_aim(pc.Pawn, None, Ellipsis, lambda:native)
            return SimpleNamespace(Pitch=base.Pitch + 3, Yaw=300, Roll=base.Roll)
        _, spread_shot = fire(pc, args, Ellipsis, first_person_aim)
        assert spread_shot.Pitch == shot.Pitch + 3 and spread_shot.Yaw == 300
        assert base_aim(pc.Pawn, None, Ellipsis, None) is None
        remote = Mock(PlayerReplicationInfo=pc.PlayerReplicationInfo, WorldInfo=SimpleNamespace(NetMode=2))
        remote.IsLocalPlayerController.return_value = False
        host_aim = bl2_session.PortraitHipAim(hip_guest.with_name('j1'), dict(hip_config, index=0))
        assert host_aim.pitch_for(remote) == shot.Pitch + 36
        stale = bl2_session.PortraitHipAim(hip_guest.with_name('j1'), dict(hip_config, index=0, token='other'))
        assert stale.pitch_for(remote) == 0
        remote.PlayerReplicationInfo = SimpleNamespace(PlayerID=259)
        assert host_aim.pitch_for(remote) == 0
        weapon.ZoomState = 1
        # The input changed, but the camera is still in its hip-fire pose.
        assert fire(pc, args, Ellipsis, original)[1].Pitch == shot.Pitch
        weapon.ZoomState = 0
        # Without moving the controls, the camera plus the ballistic residual
        # must give the same total world angle as hip-fire, at every zoom step.
        pc.Rotation = SimpleNamespace(Pitch=1300, Yaw=512, Roll=7)
        pc.SetRotation.side_effect = lambda r: setattr(pc, 'Rotation', r)
        weapon.DefinitionData.SightPartDefinition = SimpleNamespace(WeaponBehaviors=SimpleNamespace(
            OnZoomIn=[SimpleNamespace(ParticleSystem=fx)]))
        pc.GetFOVAngle.return_value = 100
        remote.PlayerReplicationInfo = pc.PlayerReplicationInfo
        with patch.object(bl2_session.time, 'monotonic', return_value=15.5):
            tick_hip(pc, None, None, None)
            assert pc.Rotation.Pitch == 1300
            pc.IsZoomed.return_value = True
            for state, fov in ((1, 82), (2, 55), (2, 55), (3, 82)):
                weapon.ZoomState = state
                pc.GetFOVAngle.return_value = fov
                tick_hip(pc, None, None, None)
                _, scoped = fire(pc, args, Ellipsis, lambda w, start: pc.Rotation)
                residual = host_aim.pitch_for(remote, scoped=True)
                assert scoped.Pitch == 1300 + pitch100 == pc.Rotation.Pitch + residual
                old_residual = bl2_session.portrait_hip_pitch((960, 1080), (960, 853), fov)
                slope_ratio = math.tan(residual * math.tau / 65536) / math.tan(old_residual * math.tau / 65536)
                for impact_y in (400, 416):
                    assert abs(652.5 - (652.5 - impact_y) * slope_ratio - 539.5) < 5
                assert (scoped.Yaw, scoped.Roll) == (512, 7)
            # Player input during ADS survives releasing the sight.
            pc.Rotation.Pitch += 51
            pc.IsZoomed.return_value = False
            weapon.ZoomState = 0
            pc.GetFOVAngle.return_value = 100
            tick_hip(pc, None, None, None)
            assert pc.Rotation.Pitch == 1351 and host_aim.pitch_for(remote) == pitch100
            assert host_aim.pitch_for(remote, scoped=True) == pitch100
            # Equip the iron sights from the other capture. The model's native
            # ray must land on the hip target, without a second offset at fire.
            # A spawned round overlay can belong to a weapon even when both
            # weapons report the same sight definition.
            shared_sight = SimpleNamespace(WeaponBehaviors=SimpleNamespace(OnZoomIn=[]))
            weapon.DefinitionData.SightPartDefinition = shared_sight
            spawn(pc, SimpleNamespace(Template=fx), None, None)
            iron = Mock()
            iron.DefinitionData.SightPartDefinition = shared_sight
            pc.Pawn.Weapon = args.W = iron
            pc.IsZoomed.return_value = True
            for state in (1, 2, 2, 3):
                iron.ZoomState = state
                pc.GetFOVAngle.return_value = 72
                tick_hip(pc, None, None, None)
                assert pc.Rotation.Pitch == 1351 + pitch100
                assert fire(pc, args, Ellipsis, None) is None
                assert host_aim.pitch_for(remote, scoped=True) == 0
            pc.IsZoomed.return_value = False
            iron.ZoomState = 0
            pc.GetFOVAngle.return_value = 100
            tick_hip(pc, None, None, None)
            assert pc.Rotation.Pitch == 1351 and host_aim.pitch_for(remote) == pitch100
        pixels.Y = 1080
        with patch.object(bl2_session.time, 'monotonic', return_value=16):
            tick_hip(pc, None, None, None)
            assert fire(pc, args, Ellipsis, None) is None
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
    clock[0]=1
    events=[]
    client=Session(dict(cfg,index=1),now=lambda:clock[0],log=events.append);client_pc=Mock()
    client.tick(client_pc,SimpleNamespace(NetMode=0))
    client_pc.ClientTravel.assert_called_once_with('192.168.1.141:7777',0,False)
    client_pc.ConsoleCommand.assert_not_called()
    # Joining and leaving can both happen inside the 20-second retry delay.
    # The still-ready host must not pull the client back into the game.
    clock[0]=2;client.tick(client_pc,SimpleNamespace(NetMode=3))
    clock[0]=21;client.tick(client_pc,SimpleNamespace(NetMode=0))
    assert client_pc.ClientTravel.call_count==1 # No forced rejoin after leaving.
    assert events==['Host UDP endpoint verified: 192.168.1.141:7777.',
                    'Automatic join attempt 1: ClientTravel 192.168.1.141:7777.',
                    'Entered client mode.', 'Left client mode.']
    host.close();assert not path.exists()
    trigger=player/'bl2-native-trace.start'
    toggles=[]
    trace=bl2_session.NativeTrace(trigger,toggles.append,events.append,now=lambda:clock[0])
    trace.tick();assert toggles==[]
    trigger.touch()
    trace.tick();assert toggles==[True] and not trigger.exists()
    clock[0]+=14
    trace.tick();assert toggles==[True]
    clock[0]+=1
    trace.tick();assert toggles==[True,False]
    # Native discovery/join calls are observed without changing their arguments.
    args=SimpleNamespace(SessionName='Game',URL='192.168.1.141:7777?Name=Player',
                         PlatformData=123456,UserIndex=0)
    args._type=SimpleNamespace(_properties=lambda: [SimpleNamespace(Name=name)
                                                   for name in ('SessionName','URL','PlatformData','UserIndex')])
    records=[]
    observers=bl2_session.native_argument_hooks(lambda name,post: lambda callback:callback,
                                               'POST',records.append)
    observers[-1](None,args,True,None)
    assert records==[dict(call='Engine.PlayerController:ClientTravel',result=True,
                         params=dict(SessionName='Game',URL='192.168.1.141:7777',UserIndex=0))]
    registered={}
    def register(name,timing):
        def bind(callback):
            registered[name]=(timing,callback)
            return callback
        return bind
    bl2_session.native_argument_hooks(register,'POST',records.append,pre='PRE')
    timing,click=registered[bl2_session.SERVER_BROWSER+'HandleServerBrowserItemClick']
    browser=SimpleNamespace(SortedResults=[SimpleNamespace(
        GameSettings=SimpleNamespace(OwningPlayerName='j1'),PlatformData=123456)])
    click(browser,args,None,None)
    assert timing=='PRE' and records[-1]['result_count']==1
    assert records[-1]['results']==[dict(GameSettings=dict(OwningPlayerName='j1'))]

    # Do not click a different or duplicate host, or trust a previous launch.
    marker=player/'native-ready.json'
    native_config=dict(token=cfg['token'],port=7777,host_marker=str(marker))
    click=Mock(func=object())
    wrapped=object()
    wrap=Mock(return_value=wrapped)
    native=bl2_session.NativeJoin(native_config,'J1',wrap,events.append)
    j1=SimpleNamespace(Name='j1')
    browser=SimpleNamespace(bSearchingForGames=False,SortedResults=[j1],
                            IncompatibleGameVersionsServerIndex=-1,HandleServerBrowserItemClick=click)
    native.select(browser)
    marker.write_text(json.dumps(dict(token='b'*32,ready=True,port=7777)))
    native.select(browser)
    marker.write_text(json.dumps(dict(token=native_config['token'],ready=True,port=7777)))
    for rows in ([SimpleNamespace(Name='other')],[j1,j1]):
        browser.SortedResults=rows
        native.select(browser)
    click.assert_not_called()
    browser.SortedResults=[SimpleNamespace(Name='other'),j1]
    native.select(browser)
    native.select(browser)
    wrap.assert_called_once_with(click.func,ServerIndex=1)
    click.assert_called_once_with(wrapped)
    local_pc=Mock(WorldInfo=SimpleNamespace(NetMode=0))
    menu=Mock()
    boot=bl2_session.LanFrontend(native_config,events.append,now=lambda:clock[0],
                                 weak=lambda obj:lambda:obj)
    boot.tick(local_pc,True)
    local_pc.AttemptNetworkTransition.assert_not_called()
    boot.menu_started(lambda:menu)
    boot.tick(local_pc,True)
    local_pc.AttemptNetworkTransition.assert_not_called()
    clock[0]+=0.5
    local_pc.WorldInfo.NetMode=2
    boot.tick(local_pc,True)
    local_pc.AttemptNetworkTransition.assert_called_once_with(1,2,True)
    assert events[-1]=='Native LAN mode requested from the main menu.'
    menu.ShowLanBrowser.assert_not_called()
    original_world=local_pc.WorldInfo
    local_pc.WorldInfo=SimpleNamespace(NetMode=0)
    clock[0]+=1
    boot.tick(local_pc,True)
    menu.ShowLanBrowser.assert_not_called()
    local_pc.WorldInfo=original_world
    clock[0]+=1
    boot.tick(local_pc,False)
    menu.ShowLanBrowser.assert_not_called()
    clock[0]+=1
    boot.tick(local_pc,True)
    boot.tick(local_pc,True)
    menu.ShowLanBrowser.assert_called_once_with()
    trace.tick();assert toggles==[True,False]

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
        assert 'portrait_hip_aim' not in quick_match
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
                assert vertical['vertical_scope'] is True
                assert vertical['camera'] == {'world':100, 'weapon_percent':20}
                assert 'portrait_resolution' not in vertical and vertical['automatic'] == private
                with patch('partydeck_goty_lobby.prepare_view'):
                    auto.prepare_game(binary, prefix, dict(vertical, base=str(root)))
                assert json.loads(cfg.read_text())['camera'] == vertical['camera']
            os.environ['PARTYDECK_PLAYER_WIDTH'] = '960'
            auto.install_hook(Path(auto.__file__).parent, rom, player)
            portrait_plan = json.loads((player/'autoconnect-launch.json').read_text())
            assert portrait_plan['portrait_hip_aim']
            with patch('partydeck_goty_lobby.prepare_view'):
                for matched in (False, True):
                    with patch.object(auto, 'bind_goty_portrait_executable', return_value=matched) as bind:
                        auto.prepare_game(binary, prefix, dict(portrait_plan, base=str(root)))
                    bind.assert_called_once_with(auto.child(binary, 'borderlandsgoty.exe'), player)
                    active = json.loads(cfg.read_text())
                    assert active['portrait_resolution'] == [960, 1080] and active['camera'] == portrait_plan['camera']
                    assert active.get('native_portrait', False) == matched
                    for key in ('portrait_hip_aim', 'portrait_ads_calibration', 'vertical_scope'):
                        assert (key in active) == (not matched)
            os.environ.update(PARTYDECK_SESSION_SPLIT='horizontal', PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540')
            auto.install_hook(Path(auto.__file__).parent, rom, player)
            horizontal_plan = json.loads((player/'autoconnect-launch.json').read_text())
            assert horizontal_plan['auto_world_fov'] is True
            assert 'portrait_hip_aim' not in horizontal_plan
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
    events = []
    host = auto.WillowHost(player,7781,plan['token'],plan['host_address'],GOTY)
    gameplay = bl2_session.GotyHost(host.gameplay,events.append,now=lambda:clock[0])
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
    native_host = bl2_session.GotyHost(native_marker,events.append,now=lambda:clock[0])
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
            private_session.guest_menu.selected('NewChar')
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
            assert any('Save0002.sav' in event for event in guest_events)

            local.NetMode = 3
            guest.Pawn = None
            tick_guest()
            assert 'Entered client mode.' in guest_events and not client.joined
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
            assert guest_events[-1] == 'Guest has a pawn on the map and movement is enabled.'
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
