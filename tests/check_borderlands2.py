"""Private BL2 INI application, dimensions, presets, backups and launcher ordering."""
import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'  # Existing French UI contract checks.
import codecs
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_borderlands2 as bl2
from partydeck_anchor import instrument_native
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, save_profile, read_profile

ORIGINAL = ('; Exemple privé\r\n[SystemSettings]\r\nFullscreen=True\r\nWindowedFullscreen=False\r\n'
            'ResX=1920\r\nResY=1080\r\nTextureQuality=1\r\nPhysXLevel=0\r\n'
            'UseVsync=True\r\nShadowSplit=0.1\r\nShadowSplit=0.5\r\n'
            '[SystemSettingsMobile]\r\nFullscreen=True\r\nResX=800\r\n'
            '[Core.System]\r\nSuppress=DevOne\r\nSuppress=DevTwo\r\n')

assert bl2.matches(Path('Borderlands 2 [GE-Proton].wsquashfs'))
assert bl2.matches(Path('Borderlands_II.wine'))
assert not bl2.matches(Path('Borderlands 3.pc'))
assert not bl2.matches(Path('Borderlands 2 VR.wsquashfs'))
for name in ('Borderlands GOTY.wsquashfs','BorderlandsGOTYEnhanced.pc',
             'Borderlands - Game of the Year Enhanced [GE-Proton].wine'):
    rom = Path(name)
    assert defaults(rom)['adapter']==bl2.GOTY
    assert recipe_for(rom).id==bl2.GOTY
for name in ('Borderlands GOTY Classic.wine','Borderlands 2 GOTY.wsquashfs','Borderlands 3 GOTY.pc'):
    assert not bl2.matches_goty(Path(name))

retired = {'automatic':True, 'port':7781, 'isolated_startup':True, 'portrait_scaler':'stretch'}
assert bl2.validate(retired, bl2.GOTY) == bl2.defaults(bl2.GOTY)
chosen = dict(private_matchmaking=True, host_player=2, fov=95, weapon_fov_offset=15, hud_scale=140, preset='high', names=['Élodie', '', '', ''], language='french')
assert bl2.validate(retired | chosen, bl2.GOTY) == bl2.defaults(bl2.GOTY) | chosen
automatic = bl2.validate({}, bl2.GOTY)
assert bl2.goty_split_camera(automatic, 2, 'vertical') == {'world':100, 'weapon_percent':20}
assert bl2.goty_split_camera(chosen, 2, 'vertical') == {'world':95, 'weapon_degrees':15}
assert bl2.goty_split_camera(automatic, 2, 'horizontal') == {'world':75}
assert bl2.goty_split_camera(chosen, 2, 'horizontal') == {'world':95}
for count, split in ((1, 'vertical'), (3, 'vertical'), (4, 'vertical')):
    assert bl2.goty_split_camera(automatic, count, split) == {}
native = bl2.validate({'fov':-1, 'weapon_fov_offset':-1}, bl2.GOTY)
assert bl2.goty_split_camera(native, 2, 'vertical') == {}
assert bl2.goty_split_camera(native, 2, 'horizontal') == {}
assert 'FOVAngle' not in bl2.goty_overrides(native, 960, 1080)['SystemSettings']
assert bl2.goty_split_camera(native | {'fov':0}, 2, 'vertical') == {'world':100}
assert bl2.goty_split_camera(native | {'weapon_fov_offset':0}, 2, 'vertical') == {'weapon_percent':20}
for invalid in ({'host_player':0}, {'host_player':5}, {'host_player':True}, {'fov': True}, {'fov': 200}, {'fov': '90'}, {'preset': 'ultra'},
                {'weapon_fov_offset': True}, {'weapon_fov_offset': 99}, {'hud_scale': True}, {'hud_scale': '125'}, {'hud_scale': 500}):
    try:
        bl2.validate(invalid, bl2.GOTY)
    except ValueError:
        pass
    else:
        raise AssertionError(invalid)
for level, preset in enumerate(bl2.PRESETS[1:]):
    changes = bl2.goty_overrides(bl2.defaults(bl2.GOTY) | dict(preset=preset), 960, 1080)
    assert changes['SystemSettings']['MaxShadowResolution'] == (512, 1024, 2048, 4096)[level]
    assert changes['SystemSettings']['TextureQuality'] == (2, 1, 0, 0)[level]
    assert changes['SystemSettings']['AmbientOcclusion'] == changes['HBAO']['Enable']
    assert 'FOVAngle' not in changes['SystemSettings']
try:
    bl2.validate({'names':['bad\nname', '', '', '']}, bl2.GOTY)
except ValueError:
    pass
else:
    raise AssertionError('GOTY name may not inject a line in the Steam settings')

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    rom = root/'Borderlands GOTY Enhanced.wsquashfs'
    profile = defaults(rom)
    player = root/'j2'
    prefix = player/'prefix'
    willow = prefix/'drive_c/users/steamuser/Documents/My Games'
    bl2_ini = willow/'Borderlands 2/WillowGame/Config/WillowEngine.ini'
    goty_ini = willow/'Borderlands Game of the Year/WillowGame/Config/WillowEngine.ini'
    for path in (bl2_ini,goty_ini):
        path.parent.mkdir(parents=True)
        path.write_bytes(ORIGINAL.encode())
    old_goty = ORIGINAL.replace('[SystemSettings]\r\n', '[SystemSettings]\r\nFramerateMode=8\r\n')
    old_goty += '[VoIP]\r\nbHasVoiceEnabled=True ; voice\r\n'
    goty_ini.write_bytes(old_goty.encode())
    profile[bl2.GOTY].update(host_player=2,port=7781,vsync='off')
    save_profile(root,rom,profile)
    settings = read_profile(root,rom)[bl2.GOTY]
    bl2.apply_config(prefix,dict(kind=bl2.GOTY, settings=settings, player=str(player),
                                 index=1, width=1920, height=540),private_binds=())
    assert 'ResY=540' in goty_ini.read_text() and 'WindowMode=' not in goty_ini.read_text()
    assert 'UseVsync=False' in goty_ini.read_text()
    assert 'PhysXLevel=0' in goty_ini.read_text()
    assert 'FramerateMode=3\r\n' in goty_ini.read_bytes().decode()
    assert '[VoIP]\r\nbHasVoiceEnabled=False ; voice\r\n' in goty_ini.read_bytes().decode()
    assert bl2_ini.read_bytes()==ORIGINAL.encode()
    assert next((player/f'{bl2.GOTY}-before').glob('*.ini')).read_bytes()==old_goty.encode()

    for mode in (0, 1, 2):
        window_settings = (f'WindowMode={mode}\r\n' + f'Fullscreen={mode == 0}\r\n'
                           + f'WindowedFullscreen={mode == 2}\r\n')
        selected = old_goty.replace('Fullscreen=True\r\nWindowedFullscreen=False\r\n', window_settings)
        selected += '[WinDrv.WindowsClient]\r\nStartupFullscreen=False\r\n'
        goty_ini.write_bytes(selected.encode())
        bl2.apply_config(prefix, dict(kind=bl2.GOTY, settings=settings, player=str(player),
                                     index=1, width=960, height=1080), private_binds=())
        after = goty_ini.read_bytes().decode()
        assert window_settings in after and 'StartupFullscreen=False\r\n' in after
        assert 'ResX=960\r\nResY=1080\r\n' in after

    # A new GOTY prefix must let the game generate its package search paths.
    player = root/'j3'
    prefix = player/'prefix'
    user = prefix/'drive_c/users/steamuser'
    goty_ini = user/'Documents/My Games/Borderlands Game of the Year/WillowGame/Config/WillowEngine.ini'
    payload = dict(kind=bl2.GOTY, settings=settings, player=str(player), index=2, width=960, height=1080)
    bl2.apply_config(prefix,payload,private_binds=())
    assert not prefix.exists()
    user.mkdir(parents=True)
    bl2.apply_config(prefix,payload,private_binds=())
    registry = prefix/'user.reg'
    registry.write_bytes(b'WINE REGISTRY Version 2\n#arch=win64\n\n[Other]\n"unchanged"="1"\n')
    with patch.object(bl2.subprocess, 'run') as imported:
        bl2.apply_config(prefix, payload, private_binds=(), wine='wine-proton')
        imported.assert_not_called()
    from partydeck_display import native_mode_registry
    apps = ('explorer.exe', 'wineboot.exe', 'BorderlandsGOTY.exe', 'partydeck-goty-display.exe')
    legacy_registry = native_mode_registry(registry.read_bytes(), apps)
    registry.write_bytes(legacy_registry.replace(b'"EmulateModelist"="Y"', b'"EmulateModelist"="N"', 1))
    with patch('partydeck_display.import_wine_registry') as imported:
        bl2.apply_config(prefix, payload, private_binds=(), wine='wine-proton')
        imported.assert_called_once()
        wine, old_prefix, _, request, bits = imported.call_args.args
        assert wine == 'wine-proton' and old_prefix == prefix and bits == 64
        assert len(request) == 4 and all('explorer.exe' not in key for key in request)
        assert all(key.endswith('"EmulateModelist"=-') for key in request[1:])
    assert not goty_ini.exists()

    # Give the game's generator a private template for the first launch.
    game = prefix/'drive_c/Borderlands GOTY Enhanced'
    binary = game/'binaries/WIN64'
    binary.mkdir(parents=True)
    template = game/'willowgame/Config/DEFAULTENGINE.ini'
    template.parent.mkdir(parents=True)
    stock = b'[Configuration]\r\nBasedOn=..\\..\\Engine\\Config\\BaseEngine.ini\r\n'
    stock += b'[SystemSettings.SupportedAspectRatios]\r\nSupportedAspectRatio(0)=1.777778\r\nSupportedAspectRatio(1)=2.333333\r\n'
    template.write_bytes(stock)
    template_mtime = template.stat().st_mtime_ns
    with patch.object(bl2.subprocess, 'run') as mount:
        for cwd in (binary, game):
            mount.reset_mock()
            bl2.apply_config(prefix, payload, private_binds=(), directory=cwd)
            private = player/'goty-coop-DefaultEngine.ini'
            mount.assert_called_once_with(['mount', '--bind', str(private), str(template)], check=True)
            first = private.read_bytes()
            assert first.startswith(stock) and b'SupportedAspectRatio(3)' not in first
            for line in (b'ResX=960', b'ResY=1080', b'StartupResolutionY=1080',
                         b'FramerateMode=3', b'UseVsync=False'):
                assert line + b'\r\n' in first
            assert b'WindowMode=' not in first and b'Fullscreen=' not in first
            assert b'FOVAngle' not in first and b'MaxShadowResolution' not in first
            assert b'[VoIP]\r\nbHasVoiceEnabled=False\r\n' in private.read_bytes()
            assert private.stat().st_mtime_ns == template_mtime
            assert template.read_bytes() == stock and not goty_ini.exists()

    # Upgrade with the previous private template and a generated player INI.
    # Only values that still match the old injected slots should be retired.
    legacy = stock.replace(b'(0)=1.777778', b'(0)=0.888889') + b'SupportedAspectRatio(3)=1.777778\r\n'
    old_template = legacy + b'[SystemSettings]\r\nResX=960\r\nResY=1080\r\n'
    private.write_bytes(old_template)
    goty_ini.parent.mkdir(parents=True, exist_ok=True)
    goty_ini.write_bytes(legacy + b'[SystemSettings]\r\nWindowMode=1\r\n')
    with patch.object(bl2.subprocess, 'run'):
        bl2.apply_config(prefix, payload, private_binds=(), directory=game)
        cleaned = goty_ini.read_bytes()
        assert cleaned.startswith(stock) and b'SupportedAspectRatio(3)' not in cleaned and b'WindowMode=1' in cleaned
        private.write_bytes(old_template)
        goty_ini.write_bytes(legacy.replace(b'0.888889', b'1.900000').replace(b'(3)=1.777778', b'(3)=1.500000'))
        bl2.apply_config(prefix, payload, private_binds=(), directory=game)
        assert b'(0)=1.900000' in goty_ini.read_bytes() and b'(3)=1.500000' in goty_ini.read_bytes()
    bl2.backup_path(player, goty_ini, bl2.GOTY).unlink()
    goty_ini.unlink()

    # In a .pc launch, the content mount and the user's prefix are siblings.
    pc_game = root/'Borderlands GOTY.pc'
    nested = pc_game/'Binaries/Win64'
    nested.mkdir(parents=True)
    pc_default = pc_game/'WillowGame/Config/DefaultEngine.ini'
    pc_default.parent.mkdir(parents=True)
    pc_default.write_bytes(stock)
    with patch.object(bl2.subprocess, 'run') as mount:
        bl2.apply_config(prefix, payload | dict(pc_content=str(pc_game)), private_binds=(), directory=nested)
        assert mount.call_args.args[0][-1] == str(pc_default)
        assert b'ResY=1080' in (player/'goty-coop-DefaultEngine.ini').read_bytes()

    # Recover stubs written by the previous version, including materialized UMU
    # prefixes and stubs using a different resolution and VSync setting.
    reused = player/'umu-private/materialized-prefixes/game/drive_c/users/steamuser'
    reused_ini = reused/goty_ini.relative_to(user)
    stub = bl2.patch_ini('', bl2.overrides({'vsync': 'on'}, 1920, 1080, bl2.BL2)).encode()
    for path in (goty_ini,reused_ini):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(stub)
    saves = goty_ini.parent.parent/'SaveData'
    saves.mkdir()
    (saves/'Save0001.sav').write_bytes(b'PROGRESSION')
    bl2.apply_config(prefix,payload,private_binds=())
    for path in (goty_ini,reused_ini):
        assert not path.exists()
        assert bl2.backup_path(player,path,bl2.GOTY).read_bytes() == stub
    bl2.apply_config(prefix,payload,private_binds=())
    assert not goty_ini.exists() and not reused_ini.exists()

    generated = (b'[Core.System]\r\n'
                 b'Paths=../../Engine/Content\r\n'
                 b'Paths=../../WillowGame/CookedPC\r\n'
                 b'[SystemSettings]\r\nResX=1280\r\n')
    payload['settings'] = settings | dict(preset='medium', fov=95)
    goty_ini.write_bytes(generated)
    bl2.backup_path(player,reused_ini,bl2.GOTY).write_bytes(generated)
    reused_ini.write_bytes(stub)
    bl2.apply_config(prefix,payload,private_binds=())
    for path in (goty_ini,reused_ini):
        config = path.read_bytes()
        assert b'Paths=../../Engine/Content\r\nPaths=../../WillowGame/CookedPC\r\n' in config
        assert b'FOVAngle=95\r\n' in config and b'MaxShadowResolution=1024\r\n' in config
        assert b'ResX=960\r\n' in config and b'UseVsync=False\r\n' in config
        assert b'FramerateMode=3\r\n' in config and b'bHasVoiceEnabled=False\r\n' in config
    assert (saves/'Save0001.sav').read_bytes() == b'PROGRESSION'

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder)
    rom=root/'Borderlands 2.wsquashfs'
    profile=defaults(rom)
    assert profile['adapter']=='borderlands2'
    save_profile(root,rom,profile)
    assert read_profile(root,rom)['borderlands2']==bl2.defaults()
    retired=defaults(rom);retired['borderlands2']['language']='english'
    save_profile(root,rom,retired)
    assert read_profile(root,rom)['borderlands2'] == bl2.defaults()
    try:
        bl2.validate(dict(game_language='INVALID'))
    except ValueError:
        pass
    else:
        raise AssertionError('unsupported game language accepted')
    legacy=dict(windowed_fullscreen=False,fit_resolution=False,config='../old.ini',preset='keep',physx='keep')
    assert bl2.validate(legacy)==bl2.defaults()
    old=defaults(rom);old['borderlands2']=legacy
    save_profile(root,rom,old)
    assert read_profile(root,rom)['borderlands2']==bl2.defaults()
    forced=bl2.overrides(legacy,960,1080)
    assert forced['SystemSettings']['WindowedFullscreen']=='True' and forced['SystemSettings']['ResX']==960
    # A new prefix may have no Wine user yet. UE3 must generate its own full
    # INI using the player's actual tile, even when starting from Binaries/Win32.
    import partydeck_umu as umu
    fresh = root/'fresh'
    game = fresh/'Borderlands 2.pc'
    binary = game/'Binaries/Win32'
    binary.mkdir(parents=True)
    template = game/'WillowGame/Config/DefaultEngine.ini'
    template.parent.mkdir(parents=True)
    original = (ORIGINAL.replace('1920', '1280').replace('1080', '720')
                + '[WinDrv.WindowsClient]\r\nStartupResolutionX=1280\r\nStartupResolutionY=720\r\n')
    template.write_bytes(original.encode())
    for seat, height in (('j1', 540), ('j2', 541)):
        player = fresh/seat
        prefix = player/'prefix'
        user = prefix/'drive_c/users/steamuser'
        if seat == 'j2':
            user.mkdir(parents=True)
        payload = dict(player=str(player), kind=bl2.BL2, settings=bl2.defaults(), pc_content=str(game),
                       width=1920, height=height, horizontal_pair=True)
        record = player/'mounts.json'
        with patch.object(umu, 'GAME_MOUNTS', record), patch.object(bl2.subprocess, 'run') as mount, \
                patch('partydeck_storage.mounted_paths', side_effect=[set(), {template}]):
            bl2.apply_config(prefix, payload, private_binds=(), directory=binary)
            private = player/'bl2-coop-DefaultEngine.ini'
            mount.assert_called_once_with(['mount', '--bind', str(private), str(template)], check=True)
            assert json.loads(record.read_text())['paths'] == [str(template.relative_to(game))]
            assert private.stat().st_mtime_ns == template.stat().st_mtime_ns
            text = private.read_text()
            assert 'ResX=1920' in text and f'ResY={height}' in text and 'bAutoDetectSettings=False' in text
            assert 'StartupResolutionX=1920' in text and f'StartupResolutionY={height}' in text
            assert 'WindowedFullscreen=True' in text and text.count('Suppress=') == 2
            assert template.read_bytes() == original.encode()
        ini = user/'Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
        assert not ini.exists()
        ini.parent.mkdir(parents=True)
        ini.write_bytes(ORIGINAL.encode())
        with patch.object(bl2.subprocess, 'run') as mount:
            bl2.apply_config(prefix, payload, private_binds=(), directory=game)
            mount.assert_not_called()
        assert f'ResY={height}' in ini.read_text() and ini.read_text().count('ShadowSplit=') == 2
    for index,(width,height) in enumerate(((1920,540),(960,1080),(960,540),(1280,720)),1):
        player=root/f'j{index}'
        prefix=player/'prefix'
        path=prefix/'drive_c/users/steamuser/Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
        path.parent.mkdir(parents=True)
        path.write_bytes(ORIGINAL.encode())
        saves=path.parent.parent/'SaveData/slot.sav'
        saves.parent.mkdir()
        saves.write_bytes(b'PROGRESSION')
        payload=dict(player=str(player),settings=bl2.defaults(),width=width,height=height)
        bl2.apply_config(prefix,payload,private_binds=())
        text=path.read_bytes().decode()
        assert 'Fullscreen=False\r\nWindowedFullscreen=True' in text
        assert 'bPauseLostFocusWindowed=False' in text
        assert f'ResX={width}\r\nResY={height}' in text
        assert 'TextureQuality=1\r\nPhysXLevel=0\r\nUseVsync=True' in text
        assert '[SystemSettingsMobile]\r\nFullscreen=True\r\nResX=800' in text
        assert text.count('ShadowSplit=')==2 and text.count('Suppress=')==2
        assert '\n' not in text.replace('\r\n','')
        assert list((player/'borderlands2-before').glob('*.ini'))[0].read_bytes()==ORIGINAL.encode()
        for preset in bl2.PRESETS[1:]:
            payload['settings']['preset']=preset
            bl2.apply_config(prefix,payload,private_binds=())
        assert 'MaxShadowResolution=4096' in path.read_text()
        assert 'MaxAnisotropy=16' in path.read_text() and 'ViewDistance=3' in path.read_text()
        for mode,expected in (('on','True'),('off','False'),('keep','False')):
            payload['settings']['vsync']=mode
            bl2.apply_config(prefix,payload,private_binds=())
            assert 'UseVsync='+expected in path.read_text()
        assert saves.read_bytes()==b'PROGRESSION'
        assert len(list((player/'borderlands2-before').glob('*.ini')))==1
        assert list((player/'borderlands2-before').glob('*.ini'))[0].read_bytes()==ORIGINAL.encode()
    # Legitimate Documents redirection into the player's private save bind works.
    player=root/'linked'; prefix=player/'prefix with spaces'
    user=prefix/'drive_c/users/root'; user.mkdir(parents=True)
    private_saves=player/'private-saves';private_saves.mkdir()
    (user/'Documents').symlink_to(private_saves,target_is_directory=True)
    payload=dict(player=str(player),settings=bl2.defaults(),width=1920,height=540)
    bl2.apply_config(prefix,payload,private_binds=())
    assert (private_saves/'My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini').is_file()
    (user/'Documents').unlink()
    solo=root/'solo';solo.mkdir()
    untouched=solo/'precious';untouched.write_bytes(b'SOLO')
    (user/'Documents').symlink_to(solo,target_is_directory=True)
    try:
        bl2.apply_config(prefix,payload,private_binds=())
        raise AssertionError('wrote through a solo symlink')
    except ValueError:
        assert list(solo.iterdir())==[untouched] and untouched.read_bytes()==b'SOLO'
    (user/'Documents').unlink()
    # Existing UMU private prefixes reused after interruption get the same options.
    reused=player/'umu-private/materialized-prefixes/game'
    reused_ini=reused/'drive_c/users/steamuser/Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
    reused_ini.parent.mkdir(parents=True);reused_ini.write_text(ORIGINAL)
    bl2.apply_config(prefix,payload,private_binds=())
    assert 'WindowedFullscreen=True' in reused_ini.read_text()
    # UTF-16 configs and case-insensitive existing Windows paths stay usable.
    original_ini=user/'Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
    explicit=original_ini.with_name('WILLOWENGINE.INI');original_ini.rename(explicit)
    explicit.write_bytes(codecs.BOM_UTF16_LE+ORIGINAL.encode('utf-16-le'))
    # Test automatic discovery separately from the unrelated cached prefixes.
    shutil_path=player/'umu-private'
    import shutil
    shutil.rmtree(shutil_path)
    bl2.apply_config(prefix,payload,private_binds=())
    assert explicit.read_bytes().startswith(codecs.BOM_UTF16_LE)
    assert 'WindowedFullscreen=True' in explicit.read_bytes().decode('utf-16')
    for key,value in (('preset','ultra-invalid'),('vsync','invalid'),('physx','invalid'),
                      ('world_fov', 111), ('world_fov', 135.0),
                      ('names',['one']),('names',['bad\nLanguage=foo','','','']),
                      ('names',['bad;name','','','']),('names',[' ']*4),('names',['x'*65]*4)):
        try:
            bl2.validate(dict(bl2.defaults(),**{key:value}))
            raise AssertionError('invalid options accepted')
        except ValueError:
            pass
    # Execute a native-shaped launcher: apply only after mounting/setup, before Wine.
    payload_file=player/'payload.json';payload_file.write_text(json.dumps(payload))
    explicit.write_bytes(ORIGINAL.encode())
    source='#!/bin/bash\nset -e\n'
    for name in ('play_wine','play_pc','play_squashfs'):
        source+=name+'() {\n if [[ -n "${WINE_LANG:-}" ]]; then\n'
        source+=' (cd "${WINEPOINT}/${WINE_DIR}" && grep -q WindowedFullscreen=True "drive_c/users/root/Documents/My Games/Borderlands 2/WillowGame/Config/WILLOWENGINE.INI")\n else\n'
        source+=' (cd "${WINEPOINT}/${WINE_DIR}" && grep -q WindowedFullscreen=True "drive_c/users/root/Documents/My Games/Borderlands 2/WillowGame/Config/WILLOWENGINE.INI")\n fi\n}\n'
    source+=f'WINEPOINT={shlex.quote(str(prefix))}\nWINE_DIR=.\nplay_squashfs\n'
    native=player/'native.sh'
    hook=[sys.executable,str(Path(bl2.__file__)),str(payload_file)]
    native.write_text(instrument_native(source,hook,prefix_argument=True))
    subprocess.run(['bash',str(native)],env=dict(os.environ,PARTYDECK_PRIVATE_PLAYER=str(player)),check=True)
    # Real hook installation preserves the host launcher and uses private replacement.
    native.write_text(source)
    with patch.object(bl2.shutil,'which',return_value=str(native)),patch.object(bl2.subprocess,'run') as run, \
         patch.dict(os.environ,dict(PARTYDECK_PLAYER_WIDTH='960',PARTYDECK_PLAYER_HEIGHT='540')):
        bl2.install_hook(root,rom,root/'j1')
        assert run.call_args_list[-1].args[0]==['mount','--bind',str(root/'j1/batocera-wine-borderlands2'),str(native)]
        assert json.loads((root/'j1/borderlands2-launch.json').read_text())['index']==0
    assert native.read_text()==source
    # The same player can be fullscreen on the host while the guests share a
    # monitor. Only players sharing a screen use the profile's image controls.
    goty = root/'Borderlands GOTY Enhanced.wsquashfs'
    data = defaults(goty)
    data[bl2.GOTY].update(chosen, vsync='off')
    data.update(play_mode='lan', lan_role='host')
    save_profile(root, goty, data)
    solo = root/'goty-display-test'/'j1'
    solo.mkdir(parents=True)
    view = solo/'prefix'
    game = view/'drive_c/game'
    template = game/'WillowGame/Config/DefaultEngine.ini'
    template.parent.mkdir(parents=True)
    template.write_bytes(b'[SystemSettings]\r\nTextureQuality=1\r\nFOVAngle=82\r\n')
    ini = view/'drive_c/users/root/Documents/My Games/Borderlands Game of the Year/WillowGame/Config/WillowEngine.ini'
    ini.parent.mkdir(parents=True)
    personal = ORIGINAL.replace('TextureQuality=1', 'TextureQuality=1\r\nFOVAngle=87 ; native\r\nFramerateMode=8')
    ini.write_bytes(personal.encode())
    def display(local, total, width, height):
        env = dict(PARTYDECK_SCREEN_PLAYERS=str(local), PARTYDECK_SESSION_PLAYERS=str(total),
                   PARTYDECK_PLAYER_WIDTH=str(width), PARTYDECK_PLAYER_HEIGHT=str(height))
        with patch.dict(os.environ, env), patch.object(bl2.shutil, 'which', return_value=str(native)), \
             patch.object(bl2.subprocess, 'run'), patch('partydeck_goty_hud.bind_gameplay_hud') as hud:
            bl2.install_hook(root, goty, solo)
            plan = json.loads((solo/'borderlands-goty-launch.json').read_text())
            assert plan['screen_players'] == local and plan['session_players'] == total
            bl2.apply_config(view, plan, private_binds=(), directory=game)
            if local == 1:
                hud.assert_not_called()
            else:
                hud.assert_called_once()
                assert hud.call_args.args[-3:] == (width, height, 140)
            return ini.read_text()
    for local, dimensions in ((2, (960,1080)), (2, (1920,540)), (3, (960,540)), (4, (960,540))):
        split_text = display(local, 4, *dimensions)
        assert 'FOVAngle=95' in split_text and 'UseVsync=False' in split_text and 'MaxShadowResolution=2048' in split_text
        # A player change unrelated to the layout survives a switch back to fullscreen.
        ini.write_bytes(ini.read_bytes().replace(b'PhysXLevel=0', b'PhysXLevel=2'))
        full = display(1, 3, 1920, 1080)
        assert 'FOVAngle=87 ; native' in full and 'UseVsync=True' in full and 'MaxShadowResolution' not in full
        assert 'PhysXLevel=2' in full and 'ResX=1920\nResY=1080' in full and 'FramerateMode=3' in full
        assert 'FOVAngle=82' in (solo/'goty-coop-DefaultEngine.ini').read_text()
    # Fullscreen on a portrait monitor, and true single-player without co-op settings.
    display(2, 2, 960, 1080)
    ini.write_bytes(ini.read_bytes().replace(b'FOVAngle=95', b'FOVAngle=91'))
    data['play_mode'] = 'split'
    save_profile(root, goty, data)
    full = display(1, 1, 1080, 1920)
    assert 'FOVAngle=91' in full and 'FramerateMode=8' in full and 'bHasVoiceEnabled' not in full
    assert 'ResX=1080\nResY=1920' in full and 'UseVsync=True' in full and 'TextureQuality=1' in full
    assert read_profile(root, goty)[bl2.GOTY] == data[bl2.GOTY]
    assert bl2.backup_path(solo, ini, bl2.GOTY).read_bytes() == personal.encode()

    # Upgrade an old overlay that had no per-layout record yet. Restore only
    # identifiable overrides and preserve the player's own later changes.
    backup = bl2.backup_path(solo, ini, bl2.GOTY)
    record = backup.with_suffix('.display.json')
    record.unlink()
    old_changes = bl2.goty_overrides(data[bl2.GOTY], 960, 1080)
    private = solo/'goty-coop-DefaultEngine.ini'
    private.write_text(bl2.patch_ini(template.read_text(), old_changes))
    ini.write_text(bl2.patch_ini(personal, old_changes).replace('MaxShadowResolution=2048', 'MaxShadowResolution=512'))
    full = display(1, 1, 1920, 1080)
    assert 'FOVAngle=87 ; native' in full and 'MaxShadowResolution=512' in full and 'UseVsync=True' in full
    assert 'ShadowSplit=0.1\nShadowSplit=0.5' in full and 'FramerateMode=8' in full
    # The first game-generated INI may have inherited the Split template.
    record.unlink()
    backup.unlink()
    private.write_text(bl2.patch_ini(template.read_text(), old_changes))
    ini.write_bytes(private.read_bytes())
    full = display(1, 2, 1920, 1080)
    assert 'FOVAngle=82' in full and 'TextureQuality=1' in full and 'UseVsync=' not in full
    assert 'FramerateMode=3' in full and 'MaxShadowResolution=' not in full

    spec=importlib.util.spec_from_file_location('bl2_coop',Path(bl2.__file__).parent/'partydeck-batocera-coop.py')
    coop=importlib.util.module_from_spec(spec);sys.modules[spec.name]=coop;spec.loader.exec_module(coop)
    with patch('partydeck_profiles.profile_path',return_value=root/'profiles'/'exists'), \
         patch('partydeck_profiles.read_profile',return_value=profile) as read, \
         patch.object(coop,'sandbox_arguments',return_value=[]),patch.object(coop.subprocess,'Popen') as launch:
        (root/'profiles'/'exists').touch()
        coop.start_player(root,player,rom,rom,[],(0,0,1920,540),'test',saves=root/'saves')
        args=launch.call_args.args[0]
        assert args[args.index('-w')+1]=='1920' and args[args.index('-h')+1]=='540'
        assert launch.call_args.kwargs['env']['PARTYDECK_PLAYER_HEIGHT']=='540'

        assert '-S' not in args
        goty_rom = root/'Borderlands GOTY Enhanced.wsquashfs'
        goty_profile = defaults(goty_rom)
        read.return_value = goty_profile
        goty_profile[bl2.GOTY].update(private_matchmaking=True, host_player=2)
        from partydeck_private_lan import PrivateLAN
        network = PrivateLAN(2)
        for index in range(2):
            with patch.object(network, 'child_prefix', return_value=[]):
                coop.start_player(root, root/f'j{index+1}', goty_rom, goty_rom, [], (960*index,0,960,1080),
                                  'test', saves=root/'saves', player_count=2, network=network, network_index=index,
                                  split='vertical')
            compositor = launch.call_args.args[0]
            assert compositor[compositor.index('PARTYDECK_GOTY_HOST') + 1] == network.address(1)
            assert compositor[compositor.index('PARTYDECK_GOTY_MATCH_PEERS') + 1] == network.address(1 - index)
            compositor = compositor[:compositor.index('--')]
            assert launch.call_args.kwargs['env']['PARTYDECK_PLAYER_WIDTH'] == '960'
            assert launch.call_args.kwargs['env']['PARTYDECK_PLAYER_HEIGHT'] == '1080'
            for flag, value in (('-w','960'), ('-h','1080'), ('-W','960'), ('-H','1080')):
                assert compositor.count(flag) == 1 and compositor[compositor.index(flag)+1] == value
            assert '-S' not in compositor and '--force-windows-fullscreen' not in compositor
        coop.start_player(root, player, goty_rom, goty_rom, [], (0,0,1920,540), 'test',
                          saves=root/'saves', player_count=2, split='horizontal')
        assert '-S' not in launch.call_args.args[0]

    # Names change independently; retired language options are ignored.
    original=(b'### legacy header \xdc\xb2\r\n[Settings]\r\nAppId=49520\r\nUserName=CODEX\r\n'
              b'Language=french\r\nOffline=0\r\nLobbyEnabled=1\r\n#AccountId=0\r\n'
              b'[DLC]\r\nDLCUnlockall=0\r\n[Interfaces]\r\nSteamFriends=SteamFriends013\r\n')
    names=['Alice','Benoît','Charlie','David']
    configs=[]
    for index in range(4):
        player=root/f'persona/j{index+1}'
        prefix=player/'prefix';game=prefix/'drive_c/game'
        ini=game/'binaries/WIN32/STEAM_EMU.INI'
        ini.parent.mkdir(parents=True);ini.write_bytes(original)
        (prefix/'drive_c/users/steamuser').mkdir(parents=True)
        payload=dict(player=str(player),index=index,width=960,height=540,
                     settings=dict(bl2.defaults(),language='english',names=names))
        bl2.apply_config(prefix,payload,private_binds=(),directory=game)
        after=ini.read_bytes()
        assert after==original.replace(b'UserName=CODEX',('UserName='+names[index]).encode())
        assert any(p.read_bytes()==original for p in (player/'borderlands2-before').glob('*.ini'))
        configs.append(ini)
        payload['settings']=bl2.defaults()
        bl2.apply_config(prefix,payload,private_binds=(),directory=game)
        assert ini.read_bytes()==after  # Keep leaves the current player values intact.
    assert b'UserName=Alice' in configs[0].read_bytes() and b'UserName=David' in configs[3].read_bytes()
    # Simulate the previous version: an altered language, an original backup,
    # no migration stamp. Restore only Language, retaining all player identities.
    for index,ini in enumerate(configs):
        player=root/f'persona/j{index+1}';prefix=player/'prefix';game=prefix/'drive_c/game'
        shutil.rmtree(player/'borderlands2-language-retired')
        ini.write_bytes(ini.read_bytes().replace(b'Language=french',b'Language=english'))
        payload=dict(player=str(player),index=index,width=960,height=540,
                     settings=dict(bl2.defaults(),language='english'))
        bl2.apply_config(prefix,payload,private_binds=(),directory=game)
        assert ini.read_bytes()==original.replace(b'UserName=CODEX',('UserName='+names[index]).encode())
        # Later manual language changes are respected, even if stale profiles
        # still contain the removed key. No repeated restoration occurs.
        ini.write_bytes(ini.read_bytes().replace(b'Language=french',b'Language=english'))
        bl2.apply_config(prefix,payload,private_binds=(),directory=game)
        assert b'Language=english' in ini.read_bytes()
    payload['settings']=dict(bl2.defaults(),names=names)
    bl2.apply_config(prefix,payload,private_binds=(),directory=game)
    assert b'Language=english' in ini.read_bytes() and b'UserName=David' in ini.read_bytes()
    # Refuse another game's config, external links or missing configurations,
    # validating everything before any of the Willow display edits are written.
    willow=prefix/'drive_c/users/steamuser/Documents/My Games/Borderlands 2/WillowGame/Config/WillowEngine.ini'
    unchanged=willow.read_bytes()
    for kind in ('appid','symlink','missing','directory-link'):
        ini.unlink(missing_ok=True)
        if kind=='appid':ini.write_bytes(original.replace(b'AppId=49520',b'AppId=123'))
        if kind=='symlink':ini.symlink_to(configs[0])
        if kind=='directory-link':
            ini.parent.rmdir();ini.parent.symlink_to(configs[0].parent,target_is_directory=True)
        try:
            bl2.apply_config(prefix,payload,private_binds=(),directory=game)
            raise AssertionError('invalid Steam config accepted: '+kind)
        except ValueError:
            assert willow.read_bytes()==unchanged
            assert b'UserName=Alice' in configs[0].read_bytes()

print('Borderlands 2 : INI, préréglages, dimensions J1–J4, sauvegardes, liens privés, UMU et application avant Wine vérifiés.')
