"""FH2 smoke test, no game required. Set FH2_MIRROR to a local fh2/ mirror
for an additional test with the real ZIPs and private UMU mounts on Linux.
"""
from contextlib import ExitStack, nullcontext
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
from io import BytesIO
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dependencies as deps
import partydeck_es as es
import partydeck_fh2 as fh
import partydeck_profiles as profiles
import partydeck_umu as umu
from partydeck_private_lan import PrivateLAN


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def controllers(root):
    coop = import_module('partydeck-batocera-coop')

    def pad(index, bus, vendor, product):
        hid = root/f'{bus}:{vendor}:{product}.{index:04d}'
        sysfs = hid/f'input/input{index}'
        (sysfs/'id').mkdir(parents=True)
        for key, value in (('vendor', vendor), ('product', product), ('bustype', bus)):
            (sysfs/'id'/key).write_text(value + '\n')
        raw = root/f'raw/hidraw{index}'
        raw.mkdir(parents=True)
        (raw/'device').symlink_to(hid)
        return coop.Device(Path(f'/dev/input/event{index}'), coop.GAMEPADS, '', sysfs)

    sony = pad(1, '0005', '054c', '0ce6')
    edge = pad(2, '0003', '054C', '0DF2')
    xbox = pad(3, '0003', '045e', '028e')
    ds4 = pad(4, '0005', '054c', '09cc')
    other = pad(5, '0003', '1234', '0ce6')
    spare = pad(6, '0005', '054c', '0ce6')
    detected = [sony, edge, xbox, ds4, other, spare]
    bridge = Mock()
    bridge.attach.side_effect = lambda d, seat, *_: replace(d, sysfs=root/'virtual'/seat)
    with ExitStack() as stack:
        stack.enter_context(patch.dict(sys.modules, partydeck_reconnect=bridge))
        stack.enter_context(patch.object(coop, 'UMU_HOME', root/'offline'))
        stack.enter_context(patch.object(coop, 'player_paths', return_value=[]))
        raw_nodes = {Path('/dev')/p.name for p in (root/'raw').iterdir()}
        exists = Path.exists
        stack.enter_context(patch.object(Path, 'exists', lambda p: p in raw_nodes or exists(p)))
        # Reverse the seats to catch routing by slot instead of physical device.
        seats = coop.reconnect_players([[edge], [sony]], 0, detected, stack, adapter=fh.ADAPTER)
        assert seats == [[edge], [sony]]
        bridge.attach.assert_not_called()
        for slot, devices in enumerate(seats, 1):
            args = coop.sandbox_arguments(root/f'j{slot}', devices, hidraw=root/'raw')
            for index, device in enumerate(detected, 1):
                node = f'/dev/hidraw{index}'
                if device in devices:
                    assert node not in args and str(device.node) in args
                else:
                    assert str(device.node) not in args
                    assert args[args.index(node)-2:args.index(node)] == ['--ro-bind', '/dev/null']

        mixed = coop.reconnect_players([[sony], [xbox]], 2, detected, stack, adapter=fh.ADAPTER)
        bridge.attach.assert_called_once_with(xbox, 'j4', detected, coop.read_input_devices, stack)
        assert mixed[0] == [sony] and mixed[1][0].sysfs == root/'virtual/j4'
        streamed = replace(sony, streamed=True)
        bridge.attach.reset_mock()
        seats = coop.reconnect_players([[ds4], [other], [streamed]], 0, detected, stack, adapter=fh.ADAPTER)
        assert [c.args[0] for c in bridge.attach.call_args_list] == [ds4, other]
        assert seats[2] == [streamed]
        bridge.attach.reset_mock()
        coop.reconnect_players([[sony], [edge]], 0, detected, stack, adapter=coop.dying.ADAPTER)
        assert [c.args[0] for c in bridge.attach.call_args_list] == [sony, edge]


def runner(root, name, direct=True):
    path = root/name
    (path/'bin').mkdir(parents=True)
    (path/'proton').touch()
    binary = path/'bin/wine'
    binary.write_text('#!/bin/bash\n' + ('# UMU_DIRECT_GAME\n' if direct else '') +
                      'echo "$UMU_DIRECT_GAME|$WINEDLLOVERRIDES|$OTHER|$*|${VKD3D_CONFIG-unset}"\n')
    if not direct:
        binary.write_text('#!/bin/bash\nexit 1\n')
    binary.chmod(0o755)
    return binary


def launchers(root):
    runners = root/'custom'
    runner(runners, 'GE-Proton12-1-UMU', False)
    runner(runners, 'Proton-14-UMU')
    rejects(fh.select_runner, None, runners)
    old = runner(runners, 'GE-Proton11-9-UMU')
    chosen = runner(runners, 'GE-Proton11-16-UMU')
    assert fh.select_runner(old.parents[1].name, runners) == old.parents[1].name
    assert fh.select_runner('wine-tkg', runners) == chosen.parents[1].name
    game = root/'Game with spaces'
    game.mkdir()
    (game/'Azimuth.exe').touch()
    line = ' (cd "${WINEPOINT}/${WINE_DIR}" && WINEPREFIX=$WINEPOINT eval "${WINE_ENV}" "${WINE}" ${VDESKTOP} ${WINE_CMD})\n'
    template = '() {\n if [[ -n "$WINE_LANG" ]]; then\n' + line + ' else\n' + line + ' fi\n}\n'
    src = ''.join('play_'+name + (template.replace('WINEPOINT}/', 'GAMENAME}/') if name=='pc' else template)
                  for name in ('pc', 'wine', 'winetgz', 'squashfs'))
    launch = fh.instrument(src, ['true'], single_queue=True, mesa_cache=True, amd_layer=True)
    assert 'VK_EXT_descriptor_buffer' in launch and 'MESA_SHADER_CACHE_DIR=' in launch
    assert not any(key in launch for key in ('VKD3D_LOG_FILE', 'VKD3D_DEBUG=err', 'MESA_SHADER_CACHE_SHOW_STATS'))
    assert 'VK_EXT_descriptor_buffer' not in fh.instrument(src, ['true'], amd_layer=True)
    assert 'VK_EXT_descriptor_buffer' not in fh.instrument(src, ['true'], single_queue=True)
    rejects_source = src.replace('play_wine()', 'legacy()')
    try:
        fh.instrument(rejects_source, ['true'])
    except RuntimeError:
        pass
    else:
        raise AssertionError('unsupported launcher')
    preamble = """WINEPOINT=$1
GAMENAME=$1
WINE_DIR=.
WINE=$2
VDESKTOP=desktop
WINE_CMD='azimuth.exe --skip-launcher --game=5a9771a4'
WINE_ENV='UMU_DIRECT_GAME=0 OTHER=kept WINEDLLOVERRIDES=dxgi=n'
"""
    trial = 'pipeline_library_app_cache,single_queue,no_descriptor_heap'
    for enabled, inherited, override, expected in (
            (False, None, '', 'unset'), (False, 'nodxr', '', 'nodxr'),
            (False, 'single_queue', '', 'single_queue'),
            (True, None, '', trial), (True, 'nodxr', '', 'nodxr,' + trial),
            (True, 'no_descriptor_heap', '', 'no_descriptor_heap,pipeline_library_app_cache,single_queue'),
            (True, 'nodxr,single_queue,vk_debug', '', 'nodxr,single_queue,vk_debug,pipeline_library_app_cache,no_descriptor_heap'),
            (True, trial, '', trial),
            (True, 'no_descriptor_heap;single_queue vk_debug', '', 'no_descriptor_heap;single_queue vk_debug,pipeline_library_app_cache'),
            (True, 'no_descriptor_heap_extra', '', 'no_descriptor_heap_extra,' + trial),
            (True, 'nodxr', ' VKD3D_CONFIG=vk_debug', 'vk_debug,' + trial),
            (True, 'nodxr', ' VKD3D_CONFIG=single_queue', 'single_queue,pipeline_library_app_cache,no_descriptor_heap'),
            (True, '$(echo literal)', '', '$(echo literal),' + trial)):
        env = os.environ.copy()
        env.pop('VKD3D_CONFIG', None)
        if inherited is not None:
            env['VKD3D_CONFIG'] = inherited
        for skip, args in [(True, ' --skip-launcher --game=fh2'), (False, '')]:
            script = fh.instrument(src, ['true'], skip, single_queue=enabled) + preamble
            script += f"WINE_ENV+='{override}'\n"
            script += 'for WINE_LANG in "" C; do play_pc; play_wine; play_winetgz; play_squashfs; done'
            lines = subprocess.check_output(['bash', '-c', script, 'test', game, chosen],
                                            env=env, text=True).splitlines()
            assert lines == [f'1|dxgi=n;winmm=n,b|kept|Azimuth.exe{args}|{expected}'] * 8, lines


def sessions(root):
    from partydeck_couch import Model
    rom = root/'Forza Horizon 2 (Azimuth).wsquashfs'
    rom.touch()
    assert fh.matches(rom) and fh.matches(root/'FH2.pc')
    assert fh.matches(root/'FH2 + Fast & Furious.wine')
    assert not any(fh.matches(root/name) for name in (
        'FH20.pc', 'Forza Horizon 5.wine', 'Forza Horizon 2 Presents Fast & Furious.pc',
        'Forza Horizon 2 Presents Fast and Furious.wine', 'FH2 F&F.wsquashfs', 'FH2 FnF.pc',
        'FH2 (5A9771A4).wine', 'Forza Horizon 2 Presents Fast + Furious.pc', 'FH2 F+F.wine'))
    legacy = fh.validate({'server': 'old.net:5101', 'names': ['Pilot']*8})
    assert legacy['skip_launcher'] and legacy['music_j1_only'] and legacy['names'][0] == 'Pilot'
    assert legacy['auto_join'] and legacy['host_mode'] == 'choose' and legacy['festival_fix']
    assert legacy['single_queue'] and legacy['online_amd'] and 'single_queue' not in fh.VIDEO
    assert legacy['auto_confirm'] and not fh.validate({'auto_confirm': False})['auto_confirm']
    assert legacy['online_auto_host'] and not fh.validate({'online_auto_host': False})['online_auto_host']
    assert legacy['rivals'] == 'off' and legacy['grid_mode'] == 'random'
    assert legacy['host_player'] == 1 and legacy['king_count'] == 6 and legacy['vertical_fov'] == 0
    assert legacy['infected_count'] == 10
    assert legacy['vertical_distance'] == 'auto' and legacy['vertical_height'] == 0
    for name in ('vertical_distance', 'vertical_height'):
        for invalid in (False, None, [], 0.0, '10', 1000, -200):
            rejects(fh.validate, {name: invalid})
    for value in range(1, 11):
        settings = fh.validate({'king_count': 4, 'infected_count': value})
        assert settings['infected_count'] == value and settings['king_count'] == 4
    for invalid in (0, 11, -1, True, 3.0, '5', None, []):
        rejects(fh.validate, {'infected_count': invalid})
    assert all(legacy[k] for k in ('ai_free', 'ai_trip', 'ai_king', 'ai_infected'))
    assert fh.host_seats(dict(play_mode='split', players='2')) == [1, 2]
    assert fh.host_seats(dict(play_mode='lan', lan_role='guest')) == []
    assert fh.host_seats(dict(play_mode='online')) == []
    assert fh.validate({'rivals': 'expert'})['grid_mode'] == 'random'
    assert not legacy['map_travel'] and legacy['traffic'] is False and legacy['native_events']
    assert fh.validate({'traffic': True})['traffic'] == 'road'
    for traffic in (False, 'road'):
        assert fh.validate({'traffic': traffic})['traffic'] == traffic
    for bad in (0, 'on', 'always', [], {}):
        rejects(fh.validate, {'traffic':bad})
    proxy = root/'d3d12.dll'
    proxy.write_bytes(b'unknown')
    assert not fh.dualsense20(proxy)
    with patch.object(fh, 'DUALSENSE20_SHA256', sha256(b'known').hexdigest()):
        proxy.write_bytes(b'known')
        assert fh.dualsense20(proxy)
        link = root/'redirect.dll'
        link.symlink_to(proxy)
        assert not fh.dualsense20(link)
    split = dict(adapter='fh2', play_mode='split', fh2=legacy)
    with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='1'):
        assert not fh.use_single_queue(split)
        for count in ('2', '3', '4'):
            os.environ['PARTYDECK_SESSION_PLAYERS'] = count
            assert fh.use_single_queue(split)
            assert not fh.use_single_queue(dict(split, fh2=dict(legacy, single_queue=False)))
            assert not fh.use_single_queue(dict(split, adapter='standard'))
            for mode in ('lan', 'online'):
                assert not fh.use_single_queue(dict(split, play_mode=mode))
    assert all(legacy[k] == 'keep' for k in fh.VIDEO)
    assert legacy['render_resolution'] == 'auto'
    for key, choices in {**fh.VIDEO, 'host_mode': fh.HOST_MODES, 'rivals': fh.RIVALS,
                         'grid_mode': fh.GRID_MODES, 'render_resolution': fh.RENDER_RESOLUTIONS}.items():
        for value in choices:
            assert fh.validate({key: value})[key] == value
        for bad in (None, [], False, 'invalid', '30\nvsync=off'):
            rejects(fh.validate, {key: bad})
    for flag in ('skip_launcher', 'music_j1_only', 'auto_join', 'festival_fix', 'single_queue', 'online_amd',
                 'auto_confirm', 'map_travel', 'traffic', 'native_events', 'online_auto_host'):
        for bad in (1, 'false', None):
            rejects(fh.validate, {flag: bad})
    with patch.object(es, 'CONFIG', root/'batocera.conf'), patch.object(subprocess, 'run'):
        es.CONFIG.touch()
        es.write({'play_mode':'lan'})
        es.write({'play_mode':'split'}, rom)
        model = Model(root, rom)
        assert model.data['adapter'] == 'fh2'
        assert model.data['fh2']['skip_launcher'] and model.data['fh2']['music_j1_only']
        assert model.data['fh2']['single_queue']
        assert model.data['fh2']['traffic'] is False
        custom = dict(host_mode='roadtrip', rivals='average', grid_mode='last', king_count=2, infected_count=7,
                      vertical_fov=15, vertical_distance=-75, vertical_height=20,
                      graphics='high', frame_rate='60', vsync='off', antialiasing='msaax2',
                      festival_fix=False, single_queue=False, auto_confirm=False, map_travel=True, traffic='road',
                      native_events=False, online_auto_host=False)
        model.data['fh2'].update(skip_launcher=False, music_j1_only=False, **custom)
        model.data['play_mode'] = 'online'
        model.data['fh2']['server'] = ' FRIEND.ply.gg:12345 '
        model.save()
        # A profile saved before the option was retired must work on direct
        # launch and in the configurator, without having to resave it first.
        path = profiles.profile_path(root, rom)
        old = json.loads(path.read_text())
        old['fh2']['traffic'] = True
        path.write_text(json.dumps(old))
        assert profiles.read_profile(root, rom)['fh2']['traffic'] == 'road'
        model = Model(root, rom)
        assert model.data['fh2']['traffic'] == 'road'
        model.save()
        assert json.loads(path.read_text())['fh2']['traffic'] == 'road'
        profile = profiles.read_profile(root, rom)
        assert fh.online(profile) and es.read(rom) == ({'play_mode':'lan'}, {'play_mode':'online'})
        assert profile['fh2']['server'] == 'friend.ply.gg:12345'
        assert profile['fh2']['online_auto_host'] is False
        assert fh.sandbox(profile, None, 0, 'ge')[-1] == 'online'
        rejects(fh.sandbox, profile, PrivateLAN(2), 0, 'ge')
        rejects(fh.sandbox, profile, None, 1, 'ge')
        es.write({'play_mode':'lan'}, rom)
        lan = profiles.read_profile(root, rom)
        assert lan['play_mode'] == 'lan' and len(lan['fh2']['names']) == 8
        assert not lan['fh2']['skip_launcher'] and not lan['fh2']['music_j1_only']
        assert all(lan['fh2'][key] == value for key, value in custom.items())
        rejects(fh.sandbox, lan, None, 0, 'ge')
        assert fh.sandbox(lan, PrivateLAN(2), 1, 'ge')[-1] == '192.168.247.11'
    for bad in ('abc', 'example.com:1\n[bad]', 'bad:0', 'a:70000', 'foo bar:12', None):
        rejects(fh.server_address, bad)
    for name in ('', 'bad-name', 'a\nb', 'a'*16):
        rejects(fh.validate, {'names': [name] + fh.defaults()['names'][1:]})


def vertical_cameras(root):
    # Synthetic settings file. Exercise the original digest guard separately.
    entries = {f'{cam}\\FOV': initial for cam, (initial, _) in fh.PD_CAMERA29.items()}
    for cam, (radius, height, ground, _, _) in fh.FOLLOW_CAMERAS.items():
        entries.update({f'{cam}\\RadiusOffsetGlobal': radius, f'{cam}\\HeightOffsetGlobal': height,
                        f'{cam}\\HeightMinAboveGround': ground, f'{cam}\\HeightMaxAboveGround': ground,
                        f'{cam}\\TargetYOffsetGlobal': '0.8'})
    data = ''.join(f'{key} {value}\r\n' for key, value in entries.items()).encode()
    rejects(fh.pd_cam29, data)
    with patch.object(fh, 'sha256') as digest:
        digest.return_value.hexdigest.return_value = '730701ef97101257cc2e6f3ded8419275126ed05f8f815fa3935da6c5c1ba7b2'
        assert fh.pd_cam29(data, 'stock') == data
        for offset in fh.VERTICAL_FOV:
            result = fh.pd_cam29(data, offset)
            values = dict(line.split() for line in result.decode().splitlines())
            assert values.keys() == entries.keys()
            for cam, (initial, target) in fh.PD_CAMERA29.items():
                expected = float(initial) if offset == 'stock' else min(90, int(target) + offset)
                assert float(values[cam + '\\FOV']) == expected
            for cam in fh.FOLLOW_CAMERAS:
                key = cam + '\\RadiusOffsetGlobal'
                if offset == 'stock' or offset <= 0:
                    assert values[key] == entries[key]
                else:
                    assert float(values[key]) < float(entries[key])
                assert values[cam + '\\TargetYOffsetGlobal'] == entries[cam + '\\TargetYOffsetGlobal']
        manual = dict(line.split() for line in fh.pd_cam29(data, 20, -50, 20).decode().splitlines())
        assert manual['FollowLowCam\\RadiusOffsetGlobal'] == '-0.65'
        assert manual['FollowHighCam\\RadiusOffsetGlobal'] == '-0.7'
        assert manual['FollowLowCam\\HeightMinAboveGround'] == '2'
        assert manual['FollowHighCam\\HeightMaxAboveGround'] == '2.28'
        assert fh.pd_cam29(data, 0) == fh.pd_cam29(data, 0, 0, 0)
        assert fh.pd_cam29(data, 20) != fh.pd_cam29(data, 20, 0, 0)
        # 76 + 15 and 76 + 20 both reach the same 90 degree cap.
        high = fh.camera_offsets('FollowHighCam', 20, 'auto', 0)
        assert high == fh.camera_offsets('FollowHighCam', 15, 'auto', 0)
        assert high[0] < 0 and high[1] < 0
        assert fh.camera_offsets('FollowLowCam', 20, 'auto', 0) != high
        assert fh.camera_offsets('FollowHighCam', 20, 'auto', 20) == (high[0], high[1] + .2)
        assert fh.camera_offsets('FollowLowCam', 20, 25, -10) == (.25, -.1)
        rejects(fh.pd_cam29, data.replace(b'RadiusOffsetGlobal', b'Unknown'), 20)


def downloads(root):
    # A missing chunk or a complete but corrupted assembly falls back to the original.
    data = b'abcdef'
    asset = replace(deps.RESOURCES[fh.CONNECT], parts=2, size=len(data), sha256=sha256(data).hexdigest())
    for i, second in enumerate((b'def', b'bad', b'overflow', OSError('absent'))):
        path = root/str(i)
        responses = [BytesIO(b'abc'), BytesIO(second) if isinstance(second, bytes) else second, BytesIO(data)]
        with patch.object(deps, 'urlopen', side_effect=responses) as get:
            assert deps.ensure(path, asset).read_bytes() == data
            assert deps.ensure(path, asset, fetch=False).read_bytes() == data
            assert [c.args[0] for c in get.call_args_list] == [
                asset.origin+'.part00', asset.origin+'.part01'] + ([] if not i else [asset.fallback])


def fake_game(folder, stamp=0x565501ed, size=0x03a18000):
    header = bytearray(4096)
    header[:2] = b'MZ'
    struct.pack_into('<I', header, 60, 128)
    struct.pack_into('<4sHHI', header, 128, b'PE\0\0', 0x8664, 1, stamp)
    struct.pack_into('<I', header, 128+80, size)
    (folder/'Mount').mkdir(parents=True, exist_ok=True)
    (folder/'Mount'/fh.EXE).write_bytes(header)


def installation(directory, *, game_root=None):
    (directory/'data').mkdir(parents=True)
    (directory/'Azimuth.exe').touch()
    (directory/'data/azimuth.ini').write_text(
        '[launcher]\ngame=other\ndisplay=windowed\n[video]\nheight=720\n'
        '[title-1a96545b]\naspect=16:9\nresolution=2160\ngraphics=high\n'
        'frame_rate=75\nvsync=on\nantialiasing=msaax4\nshadow_detail=high\n'
        '[title-5a9771a4]\naspect=21:9\nresolution=900\ngraphics=default\n', encoding='utf-16')
    fake_game((game_root or directory.parent)/'Forza Horizon 2')


def displays(root):
    # count is per monitor, including hybrid LAN and multiple outputs.
    assert fh.split_display(1920, 1080, 1) == (1920, 1080)
    assert fh.split_display(3840, 2160, 1) == (3840, 2160)
    assert fh.split_display(1920, 1080, 1, 'keep') is None
    assert fh.split_display(1920, 1080, 1, '900') == (1600, 900)
    assert fh.split_display(1920, 1080, 1, '2160') == (3840, 2160)
    assert fh.split_display(1920, 1200, 1, '900') == (1440, 900)
    for choice in fh.RENDER_RESOLUTIONS:
        assert fh.split_display(960, 1080, 2, choice) == (960, 1080)
        assert fh.split_display(1920, 540, 2, choice) == (2560, 720)
    for width, height, count, expected in (
            (1920, 540, 2, (2560, 720)), (960, 1080, 2, (960, 1080)),
            (1280, 360, 2, (2560, 720)), (640, 720, 2, (640, 720)),
            (2560, 720, 2, (2560, 720)), (1280, 1440, 2, (1280, 1440)),
            (3840, 1080, 2, (3840, 1080)), (1920, 2160, 2, (1920, 2160)),
            (960, 540, 3, (1280, 720)), (960, 540, 4, (1280, 720)),
            (1280, 400, 2, (2304, 720)), (640, 800, 2, (640, 800))):
        assert fh.split_display(width, height, count) == expected
        assert width * expected[1] == height * expected[0]
    for w, h in ((1366, 384), (683, 768), (1921, 541), (2560, 719)):
        rw, rh = fh.split_display(w, h, 2)
        assert rh >= 720 and rw % 2 == rh % 2 == 0 and abs(rw*h - w*rh) <= h
    rejects(fh.split_display, 0, 540, 2)
    rejects(fh.split_display, 960, 0, 2)


def graphics_presets(root):
    game = root/'drive_c/game'
    installation(game, game_root=game)
    path = game/'data/azimuth.ini'
    details = dict(Shadow_Detail='ultra', shadow_distance='ultra', shadow_redraw='ultra',
                   reflections='ultra', scenery_detail='ultra', car_detail='ultra',
                   particles='high', motion_blur='on', texture_filtering='16x')
    cfg = fh.ini(path.read_bytes())
    title = cfg['title-'+fh.TITLE]
    del title['shadow_detail']
    title.update(details, graphics='ultra', language='fr-FR')
    other = cfg['title-5a9771a4']
    other.update(details)
    original = fh.render(cfg)
    path.write_bytes(original)
    for preset in ('high', 'low', 'default', 'ultra', 'custom', 'keep'):
        video = dict(graphics=preset, frame_rate='60', antialiasing='msaax2', vsync='off')
        out = BytesIO()
        with patch.object(umu, 'private_game_file', return_value=nullcontext(out)):
            fh.configure_azimuth(game, root, 'J1', player=root/'j1', display=(2560, 720), video=video)
        assert path.read_bytes() == original
        applied = fh.ini(out.getvalue())
        assert dict(applied['title-5a9771a4']) == dict(other)
        actual = applied['title-'+fh.TITLE]
        assert actual['graphics'] == ('ultra' if preset == 'keep' else preset)
        assert actual['language'] == 'fr-FR' and actual['resolution'] == '720'
        assert all(actual[k] == video[k] for k in ('frame_rate', 'antialiasing', 'vsync'))
        if preset in ('custom', 'keep'):
            assert all(actual[k] == v for k, v in details.items())
        else:
            assert not ({k.lower() for k in actual} & {k.lower() for k in details}), preset


def mock_flow(folder, encoding='utf-8'):
    media = folder/'Mount/Media'
    media.mkdir(parents=True, exist_ok=True)
    request = ('<node state="matchmake" start_matchmaking_state="request_{}_{}" '
               'wait_matchmaking_state="wait_for_{}_match_request" show_join_confirmation="true"/>')
    requests = [request.format(role, mode, role) for role in ('private', 'public')
                for mode in ('freeroam', 'road_trip', 'island_freeroam', 'car_meet')]
    network = '<test>\r\n<!--' + requests[0] + '-->' + ''.join(requests) + '</test>'
    journey = ('<state id="fast_travel_to_position"><node state="place_player_car"/>'
               '<!-- preserve me --><node state="wait_for_fast_travel" />'
               '<node state="place_player_car"/><node state="post_fast_travel"/></state>')
    travel = ('<test><behavior id="WaitForFastTravelStreaming"/>' + journey +
              '<state id="other"><node state="wait_for_fast_travel" /></state></test>')
    call = '<node id="fast_travel" state="fast_travel.fast_travel_to_position"/>'
    pause = '<test><!--' + call + '-->' + call * 2 + '</test>'
    path = media/'StateFlow.zip'
    with ZipFile(path, 'w') as archive:
        for key, xml in [('network_matchmaking', network), ('fast_travel', travel), ('pause', pause)]:
            archive.writestr(key+'.xml', xml.encode(encoding))
    return path, network, travel, pause


def private_switches(root):
    from xml.etree import ElementTree as ET
    # Minimal graph. The original state is shared with public matchmaking.
    graph = """<state id="wait_for_join_session_without_confirmation">
<node state="can_join_session"><exit id="yes" target="_fire_matchmaking_join_session" /></node>
<node id="_fire_matchmaking_join_session" state="fire_matchmaking_join_session" />
<node id="wait_for_next_frame_before_joining" state="global.wait_for_next_frame" />
<node state="wait_for_able_to_join_session" />
<node state="network.apply_online_feature_state_for_joining_limbo"/>
<node id="_cancel_matchmaking" state="cancel_matchmaking"/>
</state>
<state id="matchmake">
<node state="{start_matchmaking_state}" />
<!-- keep confirmation links in the copy -->
<node state="{wait_matchmaking_state}" />
<node id="show_join_confirmation" state="global.check_bool" argument="{show_join_confirmation}">
<exit id="true" target="_wait_for_join_session_confirmation" />
<exit id="false" target="_join_and_wait_for_session_join" />
</node>
<node id="_wait_for_join_session_confirmation" state="wait_for_join_session_confirmation">
<exit id="failed" target=".exit"/>
</node>
<node id="_join_and_wait_for_session_join" state="join_and_wait_for_session_join" start_join_state="join_matchmaking_found_session"/>
</state>"""
    for encoding in ('utf-8-sig', 'utf-16', 'utf-16-be'):
        path, network, _, _ = mock_flow(root, encoding)
        network = network.replace('<test>', '<test>' + graph + '<!--<state id="matchmake"></state>-->')
        with ZipFile(path, 'w') as archive:
            archive.writestr('network_matchmaking.xml', network.encode(encoding))
        original = path.read_bytes()
        assert fh.session_media(root, False, False)['network_matchmaking.xml'] is None
        raw = fh.session_media(root, True, False)['network_matchmaking.xml']
        result = raw.decode(encoding)
        assert path.read_bytes() == original and graph in result
        assert fh.private_matchmaking(result) is None
        tree = ET.fromstring(result)
        calls = {node.get('start_matchmaking_state'): node for node in tree.findall('node')}
        for key, node in calls.items():
            direct = key in ('request_private_freeroam', 'request_private_road_trip')
            assert node.get('state') == ('pd_private_matchmake' if direct else 'matchmake')
            if not direct:
                assert node.get('show_join_confirmation') == 'true'
        switch, = tree.findall('state[@id="pd_private_matchmake"]')
        nodes = {node.get('id'): node for node in switch.findall('node')}
        gate = nodes['show_join_confirmation']
        assert gate.get('state') == 'network.is_in_network_session'
        targets = {link.get('id'): nodes[link.get('target')] for link in gate.findall('exit')}
        assert targets['not_in_network_session'].get('start_join_state') == 'join_matchmaking_found_session'
        wait = targets['in_network_session']
        assert wait.get('state') == 'wait_for_join_session_without_confirmation'
        assert wait.find('exit').get('target') == '.exit'
        implicit = network.replace('<exit id="true" target="_wait_for_join_session_confirmation" />', '')
        assert 'pd_private_matchmake' in fh.private_matchmaking(implicit)
        # Missing or ambiguous built-in states retain the previous direct path.
        for edited in (network.replace('fire_matchmaking_join_session"', 'unknown"'),
                       network.replace('join_matchmaking_found_session', 'unknown'),
                       network.replace(graph, graph * 2),
                       network.replace('state="global.check_bool"', 'state="different"'),
                       network.replace('id="false"', 'id="other"'),
                       network.replace('target="_join_and_wait_for_session_join"', 'target="_other"')):
            fallback = fh.private_matchmaking(edited)
            assert 'pd_private_matchmake' not in fallback
            assert fallback.count('show_join_confirmation="false"') == 2


def stateflows(root):
    from xml.etree import ElementTree as ET
    for encoding in ('utf-8-sig', 'utf-16', 'utf-16-be'):
        path, network, travel, pause = mock_flow(root, encoding)
        original = path.read_bytes()
        media = fh.session_media(root, True, True)
        tree = ET.fromstring(media['network_matchmaking.xml'].decode(encoding))
        assert [node.get('start_matchmaking_state') for node in tree if node.get('show_join_confirmation') == 'false'] == [
            'request_private_freeroam', 'request_private_road_trip']
        restored = media['network_matchmaking.xml'].decode(encoding).replace('confirmation="false"', 'confirmation="true"')
        assert restored.encode(encoding) == network.encode(encoding)
        route = ET.fromstring(media['fast_travel.xml'].decode(encoding))
        assert route.find('state[@id="fast_travel_to_position"]')[1].get('state') == 'wait_for_fast_travel'
        assert route.find('state[@id="pd_travel_from_map_view"]')[1].get('state') == 'global.wait_for_streaming_around_local_human_car'
        assert route.find('state[@id="other"]')[0].get('state') == 'wait_for_fast_travel'
        assert [n.get('state') for n in ET.fromstring(media['pause.xml'].decode(encoding))] == [
            'fast_travel.pd_travel_from_map_view'] * 2
        assert fh.private_matchmaking(network * 2) is None
        assert fh.private_matchmaking(network.replace('request_private_freeroam', 'unknown')) is None
        assert fh.map_destination(travel.replace('place_player_car', 'other')) is None
        assert fh.map_calls(pause * 2) is None
        assert not any(fh.session_media(root, False, False).values())
        assert path.read_bytes() == original
    with ZipFile(path, 'w') as archive:
        archive.writestr('pause.xml', pause)
    assert not any(fh.session_media(root, True, True).values())
    path.write_bytes(b'bad')
    assert not any(fh.session_media(root, True, True).values())


def multi_title(root):
    base = root/'drive_c/game'
    azimuth = base/'Azimuth'
    installation(azimuth)
    fast = base/'Fast & Furious'
    fake_game(fast, stamp=123)
    # A launcher used for FnF last, with a stale FH2 path and the same EXE name.
    path = azimuth/'data/azimuth.ini'
    path.write_text('[launcher]\ngame=5a9771a4\n[title-5a9771a4]\nfolder=C:\\game\\Fast & Furious\n'
                    '[title-1A96545B]\nFolder=C:\\game\\Fast & Furious\ncontent=StormIsland\n', encoding='utf-16')
    fh.configure_azimuth(azimuth, root, 'Pilot')
    cfg = fh.ini(path.read_bytes())
    assert cfg['launcher']['game'] == '1a96545b'
    assert cfg['title-1A96545B']['Folder'] == r'C:\game\Forza Horizon 2'
    assert cfg['title-1A96545B']['content'] == 'StormIsland'
    assert cfg['title-5a9771a4']['folder'] == r'C:\game\Fast & Furious'
    # Two valid copies require an explicit path. A lone FnF must never win.
    fake_game(base/'Backup')
    rejects(fh.title_folder, azimuth, root, '')
    fh.configure_azimuth(azimuth, root, 'Pilot')
    fake_game(base/'Backup', size=123)
    (base/'Forza Horizon 2/Mount'/fh.EXE).write_bytes(b'MZ')
    before = path.read_bytes()
    rejects(fh.configure_azimuth, azimuth, root, 'Other')
    assert path.read_bytes() == before


def festival(root):
    def apply(data):
        return fh.session_fixes(data, festival=True, events=False)

    frame = b'<node state="global.wait_one_frame" />'
    wait = b'<node state="global.wait_for_streaming" />'
    pair = frame + wait + b'\0'
    # A standalone wait or a similarly named state must not change.
    prefix = wait + b'\0<node state="global.wait_for_streaming_around_local_human_car" />\0'
    source = prefix + pair + b'unchanged'
    rejects(apply, source)
    with patch.object(fh, 'WINMM_SHA256', sha256(source).hexdigest()):
        assert apply(source) == prefix + frame + b' ' * len(wait) + b'\0unchanged'
    for invalid in (prefix, pair * 2, pair[:-1] + b'x'):
        with patch.object(fh, 'WINMM_SHA256', sha256(invalid).hexdigest()):
            rejects(apply, invalid)


def race_starts(root):
    def apply(data):
        return fh.session_fixes(data, festival=False, events=True)

    route = struct.pack('<III', 0x7cacea, 0x30bda0, 0x810ce1)
    extra = struct.pack('<III', 0x9ee766, 0x22c300, 0x9eea74)
    other = struct.pack('<III', 0x899335, 0x899010, 0x816f04)
    data = route + other + extra
    expected = route[:8] + route[4:8] + other + extra[:8] + extra[4:8]
    assert fh.session_fixes(data, festival=False, events=False) == data
    rejects(apply, data)
    for key in ('WINMM_SHA256', 'MUTED_WINMM_SHA256'):
        with patch.object(fh, key, sha256(data).hexdigest()):
            assert apply(data) == expected
    for invalid in (route, extra, data + route, extra + data, data[:-1]):
        with patch.object(fh, 'WINMM_SHA256', sha256(invalid).hexdigest()):
            rejects(apply, invalid)


def plugins(root):
    game = root/'FH2.pc'/'Azimuth'
    installation(game)
    fh.configure_azimuth(game, game.parent, 'Éric')
    cfg = fh.ini((game/'data/azimuth.ini').read_bytes())
    assert cfg['video']['height'] == '720' and cfg['launcher']['player_name'] == 'Éric'
    assert cfg['title-'+fh.TITLE]['folder'].startswith('Z:\\')
    eo, hc, dll = (root/name for name in (fh.LOADER, fh.CONNECT, fh.PLUGIN))
    with ZipFile(eo, 'w') as archive:
        archive.writestr('winmm.dll', b'loader')
        archive.writestr('FH2_ExtraOptions.ini', b'[Frontend]\nEnableSocial=0\n'
                         b'[Compatibility]\nDisableParentalLocks=1\nGenerateMissingSaveCommits=1')
    with ZipFile(dll, 'w') as archive:
        archive.writestr('HorizonConnect-PartyDeck.dll', b'patched')
        archive.writestr('HorizonConnect-Online.dll', b'paired')
        archive.writestr('fh2srv.py', b'offers')
        archive.writestr('relay.py', b'private')
        archive.writestr('pd_rivals.py', b'drivers')
        archive.writestr('pd_routes.py', b'tracks')
        archive.writestr('roadtrip.py', b'group')
        archive.writestr('traffic.py', b'recover')
    with ZipFile(hc, 'w') as archive:
        archive.writestr('Horizon Connect/plugins/HorizonConnect.ini', '[xbl]\nXuid=auto\n[servers]\nS1=Original')
        archive.writestr('Horizon Connect/plugins/HorizonConnect.dll', b'original')
        archive.writestr('Horizon Connect/plugins/HorizonConnect/server/fh2srv.py', b'upstream')
        archive.writestr('Horizon Connect/plugins/HorizonConnect/server/relay.py', b'upstream')
        archive.writestr('Horizon Connect/plugins/HorizonConnect/server/roadtrip.py', b'upstream')
        archive.writestr('Horizon Connect/plugins/HorizonConnect/server/traffic.py', b'upstream')
    ids = set()
    for i in (1, 2):
        area = root/f'j{i}'
        def configure(host, server='', auto=True, mode='choose', confirm=True, split=True, traffic=False,
                      rivals='off', grid_mode='random', agent_id='', internet=0):
            _, options = fh.setup_plugins(area, (eo, hc, dll), f'J{i}', host, i==1, server,
                                          music_j1_only=False, auto_join=auto, host_mode=mode,
                                          auto_confirm=confirm, dualsense=True, split=split, traffic=traffic,
                                          rivals=rivals, grid_mode=grid_mode, agent_id=agent_id, internet=internet)
            extra = fh.ini(options)
            assert extra['Frontend']['EnableSocial'] == '1'
            assert extra['Compatibility']['DisableParentalLocks'] == '1'
            assert extra['Compatibility']['GenerateMissingSaveCommits'] == '1'
            settings = area/'mods/Forza Horizon 2/Horizon Connect/plugins/HorizonConnect.ini'
            assert settings.with_suffix('.dll').read_bytes() == (b'paired' if agent_id and host == 'online' else b'patched')
            relay = settings.parent/'HorizonConnect/server/relay.py'
            assert relay.read_bytes() == (b'private' if i == 1 and host != 'online' else b'upstream')
            trip = relay.with_name('roadtrip.py')
            assert trip.read_bytes() == (b'group' if internet or (i == 1 and host == '192.168.247.11') else b'upstream')
            cfg = fh.ini(settings.read_bytes())
            private_split = host == '192.168.247.11' and split
            host_split = i == 1 and private_split
            assert relay.with_name('traffic.py').read_bytes() == (b'recover' if host_split else b'upstream')
            assert cfg['PartyDeck']['Split'] == str(int(private_split))
            assert cfg['PartyDeck']['RoadTraffic'] == str(int(private_split and bool(traffic)))
            assert cfg['PartyDeck']['NoTraffic'] == str(int(host_split and not traffic))
            if host_split:
                assert {cfg['PartyDeck']['NoTraffic'], cfg['PartyDeck']['RoadTraffic']} == {'0', '1'}
            assert cfg['PartyDeck']['AutoJoin'] == str(int(auto and i != 1 and host == '192.168.247.11'))
            expected = fh.HOST_MODES[mode] if i == 1 and host == '192.168.247.11' else 0
            assert cfg['PartyDeck']['HostMode'] == str(expected)
            active = host == '192.168.247.11' and (mode != 'manual' if i == 1 else auto)
            assert cfg['PartyDeck']['DualSense20'] == str(int(active or bool(internet)))
            assert cfg['PartyDeck']['InternetHost'] == str(internet)
            assert cfg['PartyDeck']['AutoConfirm'] == str(int(active and confirm))
            private_host = host == '192.168.247.11' and i == 1
            if private_host:
                # Synthetic scripts lack the pd13 anchors. The safe fallback is humans only.
                assert relay.with_name('partydeck-rivals.txt').read_text() == 'off'
                if rivals != 'off':
                    assert relay.with_name('pd_rivals.py').read_bytes() == b'drivers'
                    assert relay.with_name('pd_routes.py').read_bytes() == b'tracks'
            elif i == 2:
                assert not relay.with_name('partydeck-rivals.txt').exists()
            offers = (host == '192.168.247.11' and confirm) or (host_split and bool(traffic)) or (
                private_host and rivals != 'off')
            assert relay.with_name('fh2srv.py').read_bytes() == (b'offers' if offers else b'upstream')
            return cfg
        cfg = configure('192.168.247.11', 'unused.invalid:1')
        for split in (True, False, True):
            for grid_mode in fh.GRID_MODES:
                configure('192.168.247.11', split=split, rivals='expert', grid_mode=grid_mode, confirm=False)
            for value in ('road', True, False):
                result = configure('192.168.247.11', split=split, traffic=value, confirm=False)
                assert result['xbl']['Xuid'] == cfg['xbl']['Xuid']
        configure('online', traffic='road')
        configure('192.168.247.11', traffic='road', auto=False, mode='manual')
        assert cfg['online']['OpenToLan'] == str(int(i==1))
        assert cfg['PartyDeck']['Relay'] == '192.168.247.11:5101'
        assert cfg['servers']['S1'] == 'Original'
        assert cfg['servers']['S2'] == 'PartyDeck LAN|192.168.247.11:5101'
        assert dict(configure('192.168.247.11', auto=False)['servers']) == dict(cfg['servers'])
        assert configure('192.168.247.11', confirm=False)['xbl']['Xuid'] == cfg['xbl']['Xuid']
        for mode in ('roadtrip', 'manual', 'freeroam', 'choose'):
            assert configure('192.168.247.11', mode=mode)['xbl']['Xuid'] == cfg['xbl']['Xuid']
        ids.add(cfg['xbl']['Xuid'])
        if i==1:
            online = configure('online', 'friend.ply.gg:12345')
            assert dict(online['servers']) == {'S1':'Original'}
            assert online['online']['OpenToLan'] == '0' and online['PartyDeck']['Relay'] == 'friend.ply.gg:12345'
            # A saved tunnel and an already resolved invitation reach the same
            # numeric relay in Horizon Connect, without a Wine DNS lookup.
            import socket
            endpoint = (socket.AF_INET, socket.SOCK_DGRAM, 17, '', ('93.184.216.34', 12345))
            for activity, address in [(1, 'friend.ply.gg:12345'), (2, '93.184.216.34:12345')]:
                with patch.object(socket, 'getaddrinfo', return_value=[endpoint]) as resolve:
                    fh.setup_plugins(area, (eo, hc, dll), 'J1', 'online', True, address, joining=activity)
                    assert resolve.call_count == (1 if activity == 1 else 0)
                folder = area/'mods/Forza Horizon 2/Horizon Connect/plugins'
                guest = fh.ini((folder/'HorizonConnect.ini').read_bytes())
                assert (folder/'HorizonConnect.dll').read_bytes() == b'paired'
                assert guest['PartyDeck']['Relay'] == '93.184.216.34:12345'
                assert guest['PartyDeck']['InternetJoin'] == str(activity)
                assert guest['PartyDeck']['InternetHost'] == '0'
                assert dict(guest['servers']) == {'S1':'Original'}
            chooser = configure('online')
            linked = configure('online', agent_id='1234567812345678')
            assert linked['online']['SecretName'] == 'partydeck-playit.txt'
            assert not linked['online']['HostAddress']
            ini_path = area/'mods/Forza Horizon 2/Horizon Connect/plugins/HorizonConnect.ini'
            linked['online']['HostAddress'] = 'host.ply.gg:12345'
            ini_path.write_bytes(fh.render(linked))
            assert configure('online', agent_id='1234567812345678')['online']['HostAddress'] == 'host.ply.gg:12345'
            assert not configure('online', agent_id='2345678923456789')['online']['HostAddress']
            for activity in (1, 2):
                cfg = configure('online', agent_id='2345678923456789', internet=activity)
                assert cfg['PartyDeck']['Relay'] == '' and cfg['PartyDeck']['HostMode'] == '0'
            assert configure('online', agent_id='2345678923456789')['PartyDeck']['InternetHost'] == '0'
            assert not chooser['PartyDeck']['Relay'] and chooser['xbl']['Xuid'] == cfg['xbl']['Xuid']
            local = configure('127.0.0.1')
            assert local['servers']['S2'] == 'PartyDeck LAN|127.0.0.1:5101'
            assert local['xbl']['Xuid'] == cfg['xbl']['Xuid']
    assert len(ids)==2
    for saved in ('Home|192.168.247.11:5101', '192.168.247.11:5101'):
        cfg = fh.ini(('[servers]\ns1=' + saved).encode())
        fh.private_server_tile(cfg, '192.168.247.11:5101')
        fh.private_server_tile(cfg, '')
        assert dict(cfg['servers']) == {'s1':saved}
    cfg = fh.ini(b'[servers]')
    full = {f'S{i}':f'Friend {i}|host{i}:5101' for i in range(1,13)}
    cfg['servers'].update(full)
    fh.private_server_tile(cfg, '192.168.247.11:5101')
    assert dict(cfg['servers']) == full
    rejects(fh.mute_music, b'unsupported version')
    with patch.object(fh, 'mute_music', return_value=b'music off') as mute:
        for i in range(1, 9):
            for enabled in (True, False):
                winmm, _ = fh.setup_plugins(root/f'j{i}'/'fh2', (eo, hc, dll), f'J{i}', '192.168.247.11',
                                            i==1, music_j1_only=enabled)
                assert winmm == (b'music off' if i > 1 and enabled else b'loader')
        assert fh.setup_plugins(root/'j1'/'fh2', (eo, hc, dll), 'J1', 'online', True,
                                music_j1_only=True)[0] == b'loader'
        assert mute.call_count == 7
        # The host can move to J2. The music setting stays with the first screen.
        for i in (1, 2):
            winmm, _ = fh.setup_plugins(root/f'j{i}'/'fh2', (eo, hc, dll), f'J{i}',
                                        '192.168.247.11', i == 2, music_j1_only=True)
            assert winmm == (b'loader' if i == 1 else b'music off')
        assert mute.call_count == 8
    with ZipFile(hc, 'a') as archive:
        archive.writestr('Horizon Connect/../../escaped', b'bad')
    rejects(fh.setup_plugins, root/'j1', (eo, hc, dll), 'J1', '192.168.247.11', True)


def check_host_mode(server):
    """Only the host's synced, unambiguous activity may trigger a join."""
    from types import SimpleNamespace
    import threading
    sys.path.insert(0, str(server))
    import relay
    udp = Mock()
    peer = SimpleNamespace(user=17, synced=True, is_bot=False, joined=0)
    other = SimpleNamespace(user=23, synced=True, is_bot=False)
    class World(SimpleNamespace):
        pd_ip = staticmethod(relay.Relay.pd_ip)
        pd_guest_session = relay.Relay.pd_guest_session

    free = World(mu=threading.Lock(), peers={}, leader_xuid=17)
    trip = World(mu=threading.Lock(), peers={})
    hub = relay.Hub(udp, {'freeroam':free, 'roadtrip':trip})
    def request_status(request, addr, mode, session):
        udp.recvfrom.side_effect = [(request, addr), StopIteration]
        udp.sendto.reset_mock()
        try:
            hub.run()
        except StopIteration:
            pass
        reply = request[:-1] + b'!' + bytes([mode])
        if session is not None:
            reply += session.to_bytes(4, 'little')
        udp.sendto.assert_called_once_with(reply, addr)
    def expect(mode, session=None):
        request_status(b'PDH2?' if session is None else b'PDS2?', ('192.168.247.12', 5100), mode, session)
    def recovery(busy, ticket):
        for addr in [('192.168.247.11', 42012), ('::ffff:192.168.247.11', 42012, 0, 0)]:
            request_status(b'PDR2?', addr, busy, ticket)
    recovery(0, 0)
    free.peers[0] = other
    expect(0)
    hub.race_exit = 13
    recovery(0, 13)
    trip.peers[1] = peer
    peer.synced = False
    expect(0)
    recovery(1, 0)
    peer.synced = True
    expect(2)
    free.peers[1] = peer
    expect(0)
    expect(0,0)
    trip.peers.clear()
    expect(1)
    expect(1,1)
    free.peers.clear()
    expect(0)
    expect(0,0)
    peer.joined = 2
    free.peers[1] = peer
    expect(1,3)
    recovery(1, 0)
    print('FH2 host activity: waiting, late join, Road Trip, transition, Free Roam and exit passed.')
    check_roadtrip(relay.roadtrip)


def check_roadtrip(rt):
    """Replay the two-player case where P2 reaches the race before P1."""
    from types import SimpleNamespace
    r = Mock(event_state=None)
    r.now.return_value = 10_000
    a, b = [SimpleNamespace(synced=True, rt_started=True, ready=False, rt_pstate=rt.DRIVE,
                            index=i, console_id=i, is_bot=False) for i in (1, 2)]
    r.who.side_effect = lambda p: f'J{p.index}'
    r.peers = {1:a}
    trip = rt.RoadTrip(r, None)
    trip.broadcast = Mock()
    trip.joining = lambda: set()
    trip.race = lambda: 13
    trip.new_round = Mock()
    trip.party_seats = 2
    trip.state, trip.end_ms, trip.votes = rt.VOTE, 70_000, {1:0}
    trip.check_all_voted()
    assert trip.end_ms == 70_000
    r.peers[2] = b
    trip.votes[2] = 1
    trip.check_all_voted()
    assert trip.end_ms == 20_000
    trip.state, trip.end_ms = rt.DRIVE, 361_000
    b.rt_pstate, b.ready = rt.ARRIVED, True
    for now in (248_000, 278_000, 351_000, 398_000):
        r.now.return_value = now
        trip.tick()
        assert trip.state == rt.DRIVE and trip.end_ms > now
    r.roadtrip_event.assert_not_called()
    a.rt_pstate = rt.ARRIVED
    trip.tick()
    assert trip.state == rt.PREPARE
    r.roadtrip_event.assert_not_called()
    a.ready = True
    trip.tick()
    r.roadtrip_event.assert_called_once_with(13)
    # Even if the second Ready never arrives, there is no one-player grid.
    r.roadtrip_event.reset_mock()
    a.ready = False
    trip.check_ready(True)
    r.roadtrip_event.assert_not_called()
    trip.new_round.assert_called_once()
    # A disconnected console cannot keep a remaining driver waiting.
    del r.peers[1]
    b.ready = True
    trip.check_ready(False)
    r.roadtrip_event.assert_called_once_with(13)
    print('Road Trip vote, late arrival, simultaneous start, missing Ready and disconnect passed.')


def check_relay(server):
    """Run the verified mod's Python relay, with one network namespace per seat."""
    import select
    check_host_mode(server)
    server_code = """import sys, threading
sys.path.insert(0,sys.argv[1])
import relay
relay.start(None, threading.Lock(), 5101, host='::', traffic_models=[42], road_traffic=True)
print('READY',flush=True)
sys.stdin.buffer.read()
"""
    probe = """import json, socket
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(3)
sock.bind(('', 5100))
sock.sendto(b'FH2O?', ('192.168.247.11', 5101))
data, sender = sock.recvfrom(1400)
assert sender == ('192.168.247.11',5101) and data.startswith(b'FH2O!')
info = json.loads(data[5:])
assert info['players']==0 and info['roadtrip']==0 and info['max']>=8
sock.sendto(b'PDH2?', ('192.168.247.11', 5101))
assert sock.recvfrom(1400) == (b'PDH2!'+bytes([0]), sender)
sock.sendto(b'PDT2'+bytes([1]), ('192.168.247.11', 5101))
sock.sendto(b'PDS2?', ('192.168.247.11', 5101))
assert sock.recvfrom(1400) == (b'PDS2!'+bytes(5), sender)
"""
    if not os.getenv('FH2_NETNS'):
        # Restricted CI machines may forbid the netlink socket needed by ip.
        # Keep the relay local and use four separate loopback client addresses.
        import socket
        import threading
        sys.path.insert(0,str(server))
        import relay
        # The communication stays in this one process until the child exits.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as port:
            port.bind(('127.0.0.1', 0))
            number = port.getsockname()[1]
        relay.start(None, threading.Lock(), number, host='127.0.0.1', traffic_models=[42], road_traffic=True)
        for idx in range(1,5):
            client = probe.replace('192.168.247.11','127.0.0.1').replace('5101',str(number))
            client = client.replace("('', 5100)", f"('127.0.0.{idx}', 0)")
            subprocess.run([sys.executable,'-c',client],check=True)
        print('Free Roam and Road Trip status received by four loopback clients.')
        return
    network = PrivateLAN(4)
    try:
        network.start()
        with subprocess.Popen([*network.prefix(0),sys.executable,'-I','-B','-u','-c',server_code,str(server)],
                              pass_fds=(network.fds[0],), stdin=subprocess.PIPE, stdout=subprocess.PIPE) as host:
            try:
                while select.select([host.stdout],[],[],5)[0]:
                    line = host.stdout.readline()
                    assert line, 'Horizon Connect relay exited'
                    if line == b'READY\n':
                        break
                else:
                    raise RuntimeError('Horizon Connect relay timeout')
                for i in network.indices:
                    network.command(i,[sys.executable,'-c',probe])
                print('Four isolated seats received Free Roam and Road Trip status on UDP 5101.')
            finally:
                host.terminate()
    finally:
        network.close()


def check_mod_layout(command, mods, private):
    # Wine marks a directory as a reparse point if its device differs from
    # its parent's. Extra Options rejects such roots before loading any DLL.
    probe = """
from pathlib import Path
import sys
mods = Path(sys.argv[1])
title = mods/'Forza Horizon 2'
addon = title/'Horizon Connect'
for path in (mods, title, mods/'Cache', mods/'Forza Motorsport 5', addon):
    path.mkdir(exist_ok=True)
    assert not path.is_symlink() and path.is_dir()
    here, parent = path.stat(), (path/'..').stat()
    assert here.st_dev == parent.st_dev and here.st_ino != parent.st_ino, ('EO error 267', path)
assert not (mods/'solo.txt').exists()
assert (addon/'mod.json').is_file()
assert not (addon/'plugins/solo.dll').exists()
(title/'loadorder.txt').write_text('Horizon Connect\\r\\n')
(addon/'plugins/HorizonConnect.log').write_text('J2 test')
"""
    subprocess.run([*command, sys.executable, '-B', '-c', probe, mods], check=True)
    package = Path('Forza Horizon 2/Horizon Connect')
    assert (mods/package/'mod.json').read_bytes() == (private/package/'mod.json').read_bytes()
    assert (private/package/'plugins/HorizonConnect.log').read_text() == 'J2 test'
    print(f'Extra Options directory checks and private plugin writes passed for {mods}.')


def linux_test(source):
    from check_umu_mounts import mount
    mount('--make-rprivate', '/')
    for width, height, render_height in ((1920, 540, 720), (960, 1080, 1080)):
        video = dict(graphics='high' if render_height == 720 else 'custom',
                     frame_rate='60', vsync='off', antialiasing='msaax2')
        linux_view(source, 2, width, height, render_height, video, traffic='road')
    linux_view(source, 2, 1920, 540, 720, dict(graphics='high', frame_rate='60', vsync='off',
                                             antialiasing='msaax2'), rivals='average')
    linux_view(source, 1, 1920, 1080, None, {}, mode='lan', resolution='keep')
    linux_view(source, 1, 1920, 1080, 1080, dict(graphics='low', frame_rate='60', vsync='off', antialiasing='msaax2'))
    linux_view(source, 1, 1920, 1080, 900, {}, resolution='900')
    linux_view(source, 1, 1920, 1080, 1080, {}, mode='online', internet_role='host')
    linux_view(source, 1, 1920, 1080, None, {}, mode='online', internet_role='guest', resolution='keep')
    linux_view(source, 1, 1920, 1080, None, dict(graphics='low', antialiasing='off'),
               festival_fix=False, native_events=False, resolution='keep')


def linux_view(source, count, width, height, render_height, video, *, mode='split', festival_fix=True,
               native_events=True, traffic=False, rivals='off', resolution='auto', internet_role=None):
    from check_umu_mounts import aliases, mount, runtime_command
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        mount('-t', 'tmpfs', 'none', base)
        try:
            def local(url, timeout):
                return (source/url.rsplit('/',1)[1]).open('rb')
            with patch.object(deps, 'urlopen', side_effect=local) as get:
                for key in (fh.LOADER, fh.CONNECT, fh.PLUGIN):
                    deps.package(key, base)
                assert get.call_count == 10
            with ZipFile(source/fh.LOADER) as eo:
                original = eo.read('winmm.dll')
            muted = fh.mute_music(original)
            assert sha256(muted).hexdigest() == 'e446776364bc0780474fce0fcabf4b5304e12336f7de92f216ad95c3b0dc246e'
            assert original[0x25e05] == 0 and muted[0x25e05] == 1
            assert original[0x25f90:0x25f93] == b'\x0f\x93\xc0' and muted[0x25f90:0x25f93] == b'\xb0\x01\x90'
            binary = runner(base/'custom', 'GE-Proton11-16-UMU')
            player, rom = base/('j1' if render_height == 720 or internet_role else 'j2'), base/'FH2.wsquashfs'
            stage = player/'.proton-test'
            stage.mkdir(parents=True)
            rom.touch()
            profile = profiles.defaults(rom)
            profile['play_mode'] = mode
            profile['fh2'].update(video, host_mode='roadtrip', festival_fix=festival_fix, map_travel=True,
                                  render_resolution=resolution,
                                  traffic=traffic, native_events=native_events, rivals=rivals, grid_mode='last',
                                  infected_count=3)
            if internet_role:
                from partydeck_voice import save as save_voice
                save_voice(base, dict(online='listen'))
                profile['players'] = '1'
                profile['fh2'].update(online_rivals='easy', online_grid_mode='last',
                                      online_activity='freeroam', join_activity='freeroam',
                                      server='93.184.216.34:12345' if internet_role == 'guest' else '')
            profiles.save_profile(base, rom, profile)
            profiles.save_online_name(base, 'Pilote.67')
            lower, prefix = base/'solo', base/'native'
            # Azimuth can sit directly at S:\drive_c\game or one level below.
            relative = Path('.') if render_height == 720 else Path('Azimuth')
            stock = lower/'drive_c/game'/relative
            installation(stock, game_root=lower/'drive_c/game')
            native = render_height is not None or mode in ('lan', 'online')
            if native:
                statefile = mock_flow(lower/'drive_c/game/Forza Horizon 2')[0]
                original_state = statefile.read_bytes()
            solo = stock/'mods'
            if count == 1:
                # The player's original mod package must stay hidden and intact.
                plugins = solo/'Forza Horizon 2/Horizon Connect/plugins'
                plugins.mkdir(parents=True)
                (plugins/'solo.dll').write_bytes(b'solo')
                (solo/'solo.txt').write_text('original')
            for d in (base/'upper',base/'work',prefix):
                d.mkdir()
            mount('-t','overlay','-o',f'lowerdir={lower},upperdir={base}/upper,workdir={base}/work,userxattr',
                  'overlay',prefix)
            with patch.object(fh,'RUNNERS',base/'custom'), patch.object(umu,'GAME_MOUNTS',base/'mounts.json'), \
                    patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_UMU_GAME_STAGE=str(stage),
                               PARTYDECK_FH2_RUNNER=binary.parents[1].name, PARTYDECK_FH2_RELAY='192.168.247.11',
                               PARTYDECK_SESSION_PLAYERS='4', PARTYDECK_SCREEN_PLAYERS=str(count),
                               PARTYDECK_PLAYER_WIDTH=str(width), PARTYDECK_PLAYER_HEIGHT=str(height),
                               PRESSURE_VESSEL_FILESYSTEMS_RO='', PRESSURE_VESSEL_FILESYSTEMS_RW=''):
                game = prefix/'drive_c/game'
                if internet_role:
                    os.environ.update(PARTYDECK_FH2_RELAY='online', PARTYDECK_SESSION_PLAYERS='1',
                                      PARTYDECK_FH2_HOST_REQUEST=base.name if internet_role == 'host' else '')
                with patch('partydeck_fh2_playit.install_agent', return_value='1234567812345678'):
                    fh.prepare(base, player, rom, game/relative, prefix, str(binary))
                direct, target = aliases(base, game)
                os.chdir(direct/relative)
                applied = umu.prepare_game_mounts(player)
                temporary = bool(render_height or video or internet_role)
                assert len(applied) == (8 if temporary else 6), applied
                for folder in (direct/relative, target/relative):
                    path = folder/'data/azimuth.ini'
                    cfg = fh.ini(subprocess.check_output([*runtime_command(), 'cat', str(path)]))
                    assert cfg['title-'+fh.TITLE]['folder'] == r'C:\game\Forza Horizon 2'
                    player_name = 'Pilote.67' if internet_role else player.name.upper()
                    assert cfg['launcher']['player_name'] == player_name
                    assert cfg['launcher']['display'] == ('fullscreen' if render_height else 'windowed')
                    assert cfg['title-'+fh.TITLE]['aspect'] == ('display' if render_height else '16:9')
                    assert cfg['title-'+fh.TITLE]['resolution'] == str(render_height or 2160)
                    expected_video = dict(graphics='high', frame_rate='75', vsync='on', antialiasing='msaax4')
                    expected_video.update(video)
                    assert all(cfg['title-'+fh.TITLE][k] == v for k,v in expected_video.items())
                    if video.get('graphics') in ('low', 'high'):
                        assert 'shadow_detail' not in cfg['title-'+fh.TITLE]
                    else:
                        assert cfg['title-'+fh.TITLE]['shadow_detail'] == 'high'
                    assert cfg['title-5a9771a4']['graphics'] == 'default'
                    assert 'frame_rate' not in cfg['title-5a9771a4']
                    assert cfg['title-5a9771a4']['aspect'] == '21:9' and cfg['title-5a9771a4']['resolution'] == '900'
                    assert (str(path) in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')) == temporary
                    expected = original if player.name == 'j1' else muted
                    if mode == 'split' and festival_fix:
                        wait = b'<node state="global.wait_for_streaming" />'
                        assert expected.count(wait) == 1
                        expected = expected.replace(wait, b' ' * len(wait))
                    if native_events:
                        # Independent check at the pinned 0.6.1 file offsets.
                        # Only the two call destinations may change in this step.
                        expected = bytearray(expected)
                        for offset, target in ((0xb2090, 0x30bda0), (0xb20d0, 0x22c300)):
                            assert struct.unpack_from('<I', expected, offset+4)[0] == target
                            struct.pack_into('<I', expected, offset+8, target)
                    assert subprocess.check_output([*runtime_command(), 'cat', str(folder/'winmm.dll')]) == expected
                    extra = fh.ini(subprocess.check_output([*runtime_command(), 'cat', str(folder/'FH2_ExtraOptions.ini')]))
                    assert extra['Frontend']['EnableSocial'] == '1'
                    assert extra['Compatibility']['DisableParentalLocks'] == '1'
                    check_mod_layout(runtime_command(), folder/'mods', player/'fh2/mods')
                    assert str(folder/'mods') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
                    assert str(folder/'winmm.dll') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
                    dll = folder/'mods/Forza Horizon 2/Horizon Connect/plugins/HorizonConnect.dll'
                    config = fh.ini(dll.with_suffix('.ini').read_bytes())
                    assert config['xbl']['Gamertag'] == player_name
                    assert profiles.stored_profile(base, rom)['fh2']['names'][0] == 'J1'
                    host_split = mode == 'split' and player.name == 'j1'
                    road = traffic == 'road' and mode == 'split'
                    assert config['PartyDeck']['NoTraffic'] == str(int(host_split and not traffic))
                    assert config['PartyDeck']['RoadTraffic'] == str(int(road))
                    assert config['PartyDeck']['Split'] == str(int(mode == 'split'))
                    traffic_script = (dll.parent/'HorizonConnect/server/traffic.py').read_bytes()
                    assert (b'def recover_traffic(' in traffic_script) == host_split
                    assert config['PartyDeck']['AutoJoin'] == str(int(player.name != 'j1'))
                    assert config['PartyDeck']['AutoConfirm'] == str(int(not native))
                    flow = folder/'mods/Forza Horizon 2/PartyDeck/media/stateflow'
                    assert (flow/'network_matchmaking.xml').exists() == native
                    for filename in ('pause.xml', 'fast_travel.xml'):
                        assert (flow/filename).exists() == (native and mode == 'split')
                    if native:
                        assert (flow/'network_matchmaking.xml').read_bytes().count(b'show_join_confirmation="false"') == 2
                        assert statefile.read_bytes() == original_state
                    assert config['PartyDeck']['DualSense20'] == '0'
                    assert str(dll.parent) in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
                    if internet_role:
                        hosting = internet_role == 'host'
                        assert config['PartyDeck']['HostMode'] == config['online']['OpenToLan'] == '0'
                        assert config['PartyDeck']['InternetHost'] == str(int(hosting))
                        assert config['PartyDeck']['InternetJoin'] == str(int(not hosting))
                        assert config['PartyDeck']['Relay'] == ('' if hosting else '93.184.216.34:12345')
                        with ZipFile(source/fh.PLUGIN) as bundle:
                            assert subprocess.check_output([*runtime_command(), 'cat', dll]) == bundle.read('HorizonConnect-Online.dll')
                        server = dll.parent / 'HorizonConnect/server'
                        control = server / 'partydeck-rivals.txt'
                        assert (control.read_text() if control.exists() else 'off') == ('easy last' if hosting else 'off')
                        assert (b'PD_AI_MODES' in (server / 'relay.py').read_bytes()) == hosting
                        assert config['PartyDeck']['Voice'] == '2'
                        assert (b'VoiceHub(' in (server/'relay.py').read_bytes()) == hosting
                        if hosting:
                            assert (server/'partydeck_voice_hub.py').is_file()
                            compile((server/'relay.py').read_bytes(), 'relay.py', 'exec')
                        continue
                    assert config['PartyDeck']['HostMode'] == ('2' if player.name == 'j1' else '0')
                    assert config['servers']['S1'] == 'PartyDeck LAN|192.168.247.11:5101'
                    with ZipFile(source/fh.PLUGIN) as bundle:
                        expected = bundle.read('HorizonConnect-PartyDeck.dll')
                    assert b'FH2PluginVehicleUpdate\0' in expected
                    assert b'PartyDeck: auto host' in expected and b'PartyDeck: host choice' in expected
                    assert b'PartyDeck: confirm private session' in expected
                    assert b'PartyDeck: host race exit' in expected
                    assert b'PartyDeck: Wine Gamepad fallback' in expected
                    assert (b'X-PartyDeck-Session' in (dll.parent/'HorizonConnect/server/fh2srv.py').read_bytes()) == (
                        not native or (road and host_split) or rivals != 'off')
                    if rivals != 'off':
                        server = dll.parent/'HorizonConnect/server'
                        assert (server/'partydeck-rivals.txt').read_text() == rivals + ' last'
                        assert b"'profiles': DRIVATARS" in (server/'fh2srv.py').read_bytes()
                        with ZipFile(source/fh.PLUGIN) as bundle:
                            for script in ('pd_rivals.py', 'pd_routes.py'):
                                changed = (server/script).read_bytes()
                                assert changed != bundle.read(script)
                                compile(changed, script, 'exec')
                        assert b'PD_KING_COUNT = 6' in (server/'pd_rivals.py').read_bytes()
                        assert b'PD_INFECTED_COUNT = 3' in (server/'pd_rivals.py').read_bytes()
                        subprocess.run([*runtime_command(), sys.executable, '-IB', '-c',
                                        "import sys; sys.path.insert(0,sys.argv[1]); import pd_rivals, relay; "
                                        "assert len(pd_rivals.PACE) == 8 and relay.MAX_PLAYERS == 12",
                                        str(server)], check=True)
                    if mode == 'split':
                        expected = fh.pd_solo_guard23(expected)
                        if not host_split:
                            expected = fh.pd_guest25(expected)
                    assert subprocess.check_output([*runtime_command(), 'cat', dll]) == expected
                    assert (dll.parent/'HorizonConnect/python/python.exe').is_file()
                if temporary:
                    assert not (base/'upper/drive_c/game'/relative/'data/azimuth.ini').exists()
                if render_height == 720:
                    check_relay(dll.parent/'HorizonConnect/server')
                if count == 1:
                    assert (plugins/'solo.dll').read_bytes() == b'solo'
                    assert (solo/'solo.txt').read_text() == 'original'
                    assert not (solo/'Forza Horizon 2/loadorder.txt').exists()
                else:
                    assert not solo.exists()
                assert not (stock/'.partydeck-fh2-mods').exists()
                assert not (stock/'winmm.dll').exists()
                assert 'game=other' in (stock/'data/azimuth.ini').read_text(encoding='utf-16')
        finally:
            os.chdir('/')
            subprocess.run(['umount','-l',base], check=True)


if __name__ == '__main__':
    from check_fh2_online import check_online
    check_online()
    with tempfile.TemporaryDirectory() as temp:
        for index, check in enumerate((launchers, sessions, vertical_cameras, downloads, displays, graphics_presets, festival, race_starts,
                                       multi_title, stateflows, private_switches, plugins, controllers)):
            path = Path(temp)/str(index)
            path.mkdir()
            check(path)
    if os.environ.get('FH2_MIRROR'):
        from check_fh2_v48 import check_release
        check_release(Path(os.environ['FH2_MIRROR']).resolve())
        subprocess.run(['unshare','-Urm',sys.executable,'-B','-c',
                        'import sys; from pathlib import Path; from check_fh2 import linux_test; linux_test(Path(sys.argv[1]))',
                        Path(os.environ['FH2_MIRROR']).resolve()], cwd=Path(__file__).resolve().parent, check=True)
    print('FH2 profile, native launcher, runner, mirror, private and online settings passed.')
