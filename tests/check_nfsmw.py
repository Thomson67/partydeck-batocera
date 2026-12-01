"""Experimental MW LAN configuration, isolation, CLI outcome and FR/EN UI."""
import os
os.environ['SDL_VIDEODRIVER']='dummy';os.environ['PARTYDECK_LANGUAGE']='fr'
import hashlib
import io
import json
import sys,tempfile,subprocess
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_nfsmw as mw
from partydeck_profiles import defaults,save_profile,read_profile
from partydeck_catalog import recipe_for
from partydeck_couch import App,fields
from partydeck_i18n import set_language

assert mw.matches(Path('Need for Speed Most Wanted 2005.wsquashfs'))
assert not mw.matches(Path('Need for Speed Most Wanted 2012.wsquashfs'))
assert not mw.matches(Path('Need for Speed Underground 2.wine'))
for ip in ('auto','192.168.1.20','10.0.0.2'):mw.validate(dict(host=ip))
for ip in ('0.0.0.0','127.0.0.1','255.255.255.255','224.0.0.1','x','192.168.1.2:9900'):
    try:mw.validate(dict(host=ip));raise AssertionError(ip)
    except ValueError:pass
with patch.object(mw.subprocess,'check_output',return_value='[{"prefsrc":"192.168.1.20"}]'):
    assert mw.host_ip('auto')=='192.168.1.20'
from partydeck_profiles import private_lan_enabled
assert mw.defaults()['private_lan'] is True
assert mw.validate(dict(host='auto'))['private_lan'] is True  # Existing profiles migrate by default.
assert mw.validate(dict(host='auto'))['mode'] == 'lan'
assert mw.validate(dict(host='auto'))['together_asi_loader'] == 'game'
assert mw.validate(dict(host='auto'))['together_skip_prologue'] == 'keep'
try:mw.validate(dict(together_skip_prologue=True));raise AssertionError('invalid prologue setting')
except ValueError:pass
for adapter in ('standard','soh-anchor','borderlands2','sm64coopdx','l4d2-goldberg'):
    assert not private_lan_enabled(dict(adapter=adapter),2)
for count in (2,3,4):
    assert private_lan_enabled(dict(adapter='nfsmw-lan',nfsmw={}),count)
    assert not private_lan_enabled(dict(adapter='nfsmw-lan',nfsmw=dict(private_lan=False)),count)
assert not private_lan_enabled(dict(adapter='nfsmw-lan'),1)
try:mw.validate(dict(private_lan='yes'));raise AssertionError('non-boolean network mode')
except ValueError:pass
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);base=root/'system';base.mkdir();rom=root/'Most Wanted 2005.wsquashfs';rom.write_bytes(b'SOLO')
    profile=defaults(rom);assert profile['adapter']=='nfsmw-lan' and recipe_for(rom).id=='nfsmw'
    save_profile(base,rom,profile)
    wine=base/'batocera-wine';wine.write_text('#!/bin/bash\n')
    solo=b'# ORIGINAL\r\nLAN_THROTTLE=30\r\nACCOUNT=1\r\nADDR=%%bind("159.153.253.82")\r\n'
    for index in range(4):
        player=base/f'j{index+1}';prefix=player/'prefix';game=prefix/'drive_c/game';scripts=game/'scripts';scripts.mkdir(parents=True)
        # Optional distribution icons must not prevent a selected MW profile
        # from starting; the actual LAN files are still required.
        (game/'server.cfg').write_bytes(solo);(game/'server.dll').write_bytes(b'PRIVATE DLL')
        extra=scripts/'NFSMWExtraOptionsSettings.ini';extra.write_text('[Misc]\nWindowedMode=0\nOther=keep\n')
        wide=scripts/'NFSMostWanted.WidescreenFix.ini';wide.write_text('[MAIN]\nResX=1920\nResY=1080\nFixHUD=1\n')
        data=dict(player=str(player),index=index,settings=mw.defaults(),host='192.168.1.20',width=1920,height=540)
        mw.apply_config(game,prefix,data,private_binds=())
        text=(game/'server.cfg').read_text();assert f'PORT={9900+index}' in text
        assert f'ADDR=%%bind("192.168.1.20:{9900+index}")' in text
        assert 'TRUST_MATCH=%%bind("192.168.1.20")' in text and '[SERVER]' in text
        assert 'LAN_THROTTLE=6' in text and 'ACCOUNT=1' in text
        assert 'Other=keep' in extra.read_text() and f'EnableMusic={int(index==0)}' in extra.read_text()
        assert 'ResY=540' in wide.read_text() and 'FixHUD=1' in wide.read_text()
        snapshots={p:p.read_bytes() for p in (game/'server.cfg',extra,wide)}
        mw.apply_config(game,prefix,data,private_binds=())
        assert all(p.read_bytes()==v for p,v in snapshots.items())
        data['settings']['music_j1_only']=False
        mw.apply_config(game,prefix,data,private_binds=())
        assert 'EnableMusic=1' in extra.read_text()
        data['settings']['music_j1_only']=True
        assert (game/'server.dll').read_bytes()==b'PRIVATE DLL' and rom.read_bytes()==b'SOLO'
        assert any(p.read_bytes()==solo for p in (player/'nfsmw-before').glob('*.bak'))
        private_ip=f'192.168.247.{11+index}'
        with patch.dict(os.environ,PARTYDECK_PRIVATE_LAN_IP=private_ip,
                        PARTYDECK_PLAYER_WIDTH='1920',PARTYDECK_PLAYER_HEIGHT='540'), \
             patch.object(mw.shutil,'which',return_value=str(wine)), \
             patch.object(mw.subprocess,'run'), \
             patch('partydeck_anchor.instrument_native',return_value=wine.read_text()):
            result=mw.install_hook(base,rom,player)
        payload=player/'nfsmw-launch.json'
        # Verify the private IP and common port through the real CLI payload.
        env=dict(os.environ,PARTYDECK_PRIVATE_PLAYER=str(player))
        done=subprocess.run([sys.executable,mw.__file__,str(payload),str(game),str(prefix)],env=env,capture_output=True,text=True)
        assert done.returncode==0 and mw.finish_launch(result,0)==0
        text=(game/'server.cfg').read_text()
        assert 'PORT=9900\n' in text
        assert f'ADDR=%%bind("{private_ip}:9900")' in text
        assert f'TRUST_MATCH=%%bind("{private_ip}")' in text
        mw.apply_config(game,prefix,data,private_binds=())
        assert f'PORT={9900+index}\n' in (game/'server.cfg').read_text()
        (game/'server.dll').unlink()
        done=subprocess.run([sys.executable,mw.__file__,str(payload),str(game),str(prefix)],env=env,capture_output=True,text=True)
        assert done.returncode==1 and mw.finish_launch(result,0)==1
        (game/'server.dll').write_bytes(b'PRIVATE DLL')
        # A game config symlink outside the private player area is never edited.
        cfg=game/'server.cfg';cfg.unlink();external=root/f'solo-{index}.cfg';external.write_bytes(solo);cfg.symlink_to(external)
        try:mw.apply_config(game,prefix,data,private_binds=());raise AssertionError('outside edit')
        except ValueError:pass
        assert external.read_bytes()==solo
    app=App(base,rom,windowed=True);assert app.available_tabs()==(0,1)
    app.tab=1
    assert 'nfsmw.host' not in [row[0] for row in app.current_fields()]
    assert not any(row[0].startswith('nfsmw.together_') for row in app.current_fields())
    app.model.data['nfsmw']['private_lan']=False
    assert 'nfsmw.host' in [row[0] for row in app.current_fields()]
    app.model.data['nfsmw']['mode'] = 'together'
    together_fields = [
        'nfsmw.mode', 'nfsmw.together_skip_prologue', 'nfsmw.together_asi_loader', 'nfsmw.together_peer_stream',
        'nfsmw.together_perf', 'nfsmw.music_j1_only', 'nfsmw.controller_enter']
    assert [row[0] for row in app.current_fields()] == together_fields
    app.model.data['nfsmw']['mode'] = 'lan-together'
    assert [row[0] for row in app.current_fields()] == together_fields[:5] + ['nfsmw.throttle'] + together_fields[5:]
    for language in ('fr','en'):
        set_language(language);app.tab=1;app.draw()
        labels=[label for _,label,_ in fields(1,'nfsmw-lan')]
        assert ('PC LAN IP (auto: detect)' if language=='en' else 'IP LAN du PC (auto : détection)') in labels
    app.pg.quit()
    assert read_profile(base,rom)['nfsmw']['host']=='auto'

    def package(asset, files):
        buffer = io.BytesIO()
        with ZipFile(buffer, 'w') as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        data = buffer.getvalue()
        return (asset[0], asset[1], hashlib.sha256(data).hexdigest(), len(data)), data

    mod, mod_zip = package(mw.TOGETHER_ASSETS, {
        'scripts\\MWTogether.asi': b'ASI',
        'scripts\\MWTogether-logo.dds': b'LOGO',
        'scripts\\MWTogether.default.ini': b'[Network]\nPort=1\n[Coop]\nSharedPursuits=0\nStreamAroundPeer=0\n',
    })
    loader, loader_zip = package(mw.ASI_LOADER, {'dinput8.dll': b'ASI LOADER'})
    profile['nfsmw']['mode'] = 'together'
    profile['nfsmw']['start_delay'] = 30
    save_profile(base, rom, profile)
    with patch.object(mw, 'TOGETHER_ASSETS', mod), patch.object(mw, 'ASI_LOADER', loader):
        with patch.object(mw, 'urlopen', side_effect=[io.BytesIO(mod_zip), io.BytesIO(loader_zip)]) as fetch:
            mw.prepare_together(base)
            mw.prepare_together(base)
            assert fetch.call_count == 2
        for index in range(4):
            player = base / f'j{index + 1}'
            prefix = player / 'together-prefix'
            game = prefix / 'drive_c' / 'Most Wanted'
            game.mkdir(parents=True)
            (game / 'speed.exe').touch()
            scripts = game / 'Scripts'
            scripts.mkdir()
            ini = scripts / 'MWTogether.ini'
            extra = scripts / 'NFSMWExtraOptionsSettings.ini'
            extra.write_text(f'[Misc]\nSkipCareerIntro = {index % 2}\nOther=keep\n')
            extra_plugin = scripts / 'NFSMWExtraOptions.asi'
            extra_plugin.touch()
            if index == 1:
                ini.write_text('[Start]\nLastProfile=Existing career\n')
                (scripts / 'MWTogether.asi').write_bytes(b'USER ASI')
                (game / 'DINPUT8.dll').write_bytes(b'USER LOADER')
            host = '192.168.247.11'
            with patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=f'192.168.247.{11 + index}',
                            PARTYDECK_SESSION_PLAYERS='4', PARTYDECK_PLAYER_WIDTH='1920',
                            PARTYDECK_PLAYER_HEIGHT='540', PARTYDECK_NFSMW_TOGETHER_HOST=host), \
                 patch.object(mw.shutil, 'which', return_value=str(wine)), \
                 patch.object(mw.subprocess, 'run'), patch.object(mw.time, 'sleep') as sleep, \
                 patch('partydeck_anchor.instrument_native', return_value=wine.read_text()) as instrument:
                result = mw.install_hook(base, rom, player)
            sleep.assert_not_called()
            assert instrument.call_args.kwargs['dll_override'] == 'dinput8=n,b'
            payload = json.loads((player / 'nfsmw-launch.json').read_text())
            mw.apply_config(game, prefix, payload, private_binds=(), base=base)
            assert f'SkipCareerIntro = {index % 2}\n' in extra.read_text()
            for value, expected in (('on', 1), ('off', 0)):
                prologue = payload | {'settings': payload['settings'] | {'together_skip_prologue': value}}
                mw.apply_config(game, prefix, prologue, private_binds=(), base=base)
                assert f'SkipCareerIntro = {expected}\n' in extra.read_text()
                assert 'Other=keep\n' in extra.read_text()
            text = ini.read_text()
            assert f'Mode={"host" if index == 0 else "client"}\n' in text
            assert f'HostIP={host}\n' in text and 'Port=47555\n' in text
            assert 'MaxPlayers=4\n' in text and 'AutoConnect=1\n' in text and 'TogetherSetupDone=1\n' in text
            if index == 0:
                assert 'StreamAroundPeer=0\n' in text and 'Perf=' not in text
                performance = payload | {'settings': payload['settings'] | {
                    'together_peer_stream': 'on', 'together_perf': 'on'}}
                mw.apply_config(game, prefix, performance, private_binds=(), base=base)
                assert 'StreamAroundPeer=1\n' in ini.read_text() and '[Debug]\nPerf=1\n' in ini.read_text()
                performance['settings']['together_peer_stream'] = 'off'
                mw.apply_config(game, prefix, performance, private_binds=(), base=base)
                text = ini.read_text()
                assert 'StreamAroundPeer=0\n' in text and '[Debug]\nPerf=1\n' in text
                extra_plugin.unlink()
                enabled = payload | {'settings': payload['settings'] | {'together_skip_prologue': 'on'}}
                with redirect_stdout(io.StringIO()) as log:
                    mw.apply_config(game, prefix, enabled, private_binds=(), base=base)
                assert 'requires Extra Options and its INI file' in log.getvalue()
                assert 'SkipCareerIntro = 0\n' in extra.read_text()
            if index == 1:
                assert 'LastProfile=Existing career\n' in text
                assert (scripts / 'MWTogether.asi').read_bytes() == b'USER ASI'
                original_loader = game / 'DINPUT8.dll'
                assert original_loader.read_bytes() == b'USER LOADER'
                recommended = payload | {'settings': payload['settings'] | {'together_asi_loader': 'recommended'}}
                with patch.object(mw.subprocess, 'run') as mount:
                    mw.apply_config(game, prefix, recommended, private_binds=(), base=base)
                replacement = player / 'nfsmw-together-dinput8.dll'
                mount.assert_called_once_with(['mount', '--bind', str(replacement), str(original_loader)], check=True)
                assert replacement.read_bytes() == b'ASI LOADER'
                assert original_loader.read_bytes() == b'USER LOADER'
                with patch.object(mw.subprocess, 'run') as mount:
                    mw.apply_config(game, prefix, payload, private_binds=(), base=base)
                mount.assert_not_called()
                original_loader.write_bytes(replacement.read_bytes())
                with patch.object(mw.subprocess, 'run') as mount:
                    mw.apply_config(game, prefix, recommended, private_binds=(), base=base)
                mount.assert_not_called()
            else:
                assert 'SharedPursuits=0\n' in text
                assert (scripts / mw.TOGETHER_PLUGIN).read_bytes() == b'ASI'
                assert (game / 'dinput8.dll').read_bytes() == b'ASI LOADER'
            assert not (game / 'server.cfg').exists()
            (game / 'server.cfg').write_bytes(solo)
            (game / 'server.dll').write_bytes(b'LAN DLL')
            local_ip = f'192.168.247.{11 + index}'
            combined = profile | {'nfsmw': profile['nfsmw'] | {'mode': 'lan-together', 'throttle': 10}}
            save_profile(base, rom, combined)
            with patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=local_ip, PARTYDECK_SESSION_PLAYERS='4',
                            PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540',
                            PARTYDECK_NFSMW_TOGETHER_HOST=host), \
                 patch.object(mw.shutil, 'which', return_value=str(wine)), \
                 patch.object(mw.subprocess, 'run'), patch.object(mw.time, 'sleep') as sleep, \
                 patch('partydeck_anchor.instrument_native', return_value=wine.read_text()) as instrument:
                combined_result = mw.install_hook(base, rom, player)
            sleep.assert_not_called()
            assert instrument.call_args.kwargs['dll_override'] == 'dinput8=n,b'
            launch = player / 'nfsmw-launch.json'
            combined_payload = json.loads(launch.read_text())
            assert combined_payload['host'] == host and combined_payload['lan_host'] == local_ip
            mw.apply_config(game, prefix, combined_payload, private_binds=(), base=base)
            text = ini.read_text()
            assert 'AutoConnect=0\n' in text and f'HostIP={host}\n' in text and 'Port=47555\n' in text
            assert f'ADDR=%%bind("{local_ip}:9900")' in (game / 'server.cfg').read_text()
            assert 'PORT=9900\n' in (game / 'server.cfg').read_text()
            assert 'LAN_THROTTLE=10\n' in (game / 'server.cfg').read_text()
            assert (game / 'server.dll').read_bytes() == b'LAN DLL'
            assert (scripts / (mw.TOGETHER_PLUGIN if index != 1 else 'MWTogether.asi')).is_file()
            if index == 0:
                env = dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_NFSMW_TOGETHER_HOST=host,
                           PARTYDECK_PRIVATE_LAN_IP='192.168.247.99')
                done = subprocess.run([sys.executable, mw.__file__, str(launch), str(game), str(prefix)],
                                      env=env, capture_output=True, text=True)
                assert done.returncode == 1 and 'Contexte privé Most Wanted invalide' in done.stderr
            combined_result.unlink()
            save_profile(base, rom, profile)
            mw.apply_config(game, prefix, dict(payload, settings=mw.defaults() | {'together_skip_prologue': 'on'}),
                            private_binds=())
            assert 'SkipCareerIntro = 0\n' in extra.read_text()
            assert not (scripts / mw.TOGETHER_PLUGIN).exists()
            assert ini.read_text() == text and rom.read_bytes() == b'SOLO'
            assert (scripts / 'MWTogether.asi').is_file() == (index == 1)
            result.unlink()
print('Most Wanted : port 9900 en LAN privé, ports 9900–9903 en réseau partagé, TRUST_MATCH sans port, DLL privée, échec conservé et UI FR/EN vérifiés.')
