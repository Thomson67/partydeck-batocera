"""Automatic DualSense assignment, private XInput loading and fallback without hardware."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_dying_light as dl
import partydeck_dying_pad as pad
import partydeck_dying_xbox as bridge
import partydeck_managed_mods as mods
from partydeck_anchor import instrument_native

assert 'dualsense' not in dl.DEFAULTS
for option in ('auto', 'off', 'xinput'):
    original = dict(dl.DEFAULTS, dualsense=option, vertical_fov=35, vertical_text_scale=180)
    assert dl.validate(original) == dict(dl.DEFAULTS, vertical_fov=35, vertical_text_scale=180)
    assert original['dualsense'] == option

with TemporaryDirectory(prefix='dying light ') as root, patch.dict(os.environ, clear=True):
    base = Path(root)
    player = base/'j2'
    def device(n, vendor, product, bus):
        parent = base/'devices'/str(n)
        path = parent/'input'/f'input{n}'
        (path/'id').mkdir(parents=True)
        for k, v in zip(('vendor', 'product', 'bustype'), (vendor, product, bus)):
            (path/'id'/k).write_text(v+'\n')
        return path

    wired = device(0, '054c', '0ce6', '0003')
    edge = device(1, '054C', '0DF2', '0005')
    xbox = device(2, '045e', '0ce6', '0003')
    ds4 = device(3, '054c', '09cc', '0005')
    assert pad.is_dualsense(wired) and pad.is_dualsense(edge)
    assert not any(pad.is_dualsense(p) for p in (ds4, xbox, base/'missing'))
    (wired/'id/product').write_text('invalid')
    assert not pad.is_dualsense(wired)

    os.environ[mods.ENV] = 'DyingLightScePad-4.0.zip'
    with patch.object(mods, 'ensure') as ensure:
        mods.prepare(base, dl.ADAPTER)
        ensure.assert_not_called()
    assert mods.ENV not in os.environ
    assert pad.seat_arguments(player, '') == ['--unsetenv', pad.MODE]

    game = base/'game'
    game.mkdir()
    (game/dl.GAME).touch()
    os.environ['PARTYDECK_PRIVATE_PLAYER'] = str(player)
    with patch.object(pad, 'mount_xinput') as mount:
        for mode in ('', 'usb', 'bluetooth', 'xinput'):
            os.environ[pad.MODE] = mode
            pad.mount_mod(player, game)
        mount.assert_not_called()

    line = ' (cd "${WINEPOINT}/${WINE_DIR}" && eval "$WINE_ENV" env | grep "^WINEDLLOVERRIDES=")\n'
    native = 'get_setting() {\n echo 1\n}\nexport PROTON_SONY_HIDRAW_XINPUT=1\n' + ''.join(
        name + '() {\n' + line*2 + '}\n' for name in ('play_wine','play_pc','play_squashfs'))
    assert 'PROTON_SONY_HIDRAW_XINPUT=1' in pad.configure_wine(native, 'xinput')
    virtual = pad.configure_wine(native, 'virtual-x360')
    assert subprocess.check_output(['bash', '-ec', virtual+'get_setting enable_hidraw'], text=True) == '0\n'
    def launch():
        env = dict(WINEPOINT=str(base), WINE_DIR='game', WINEDLLOVERRIDES='existing=b')
        return subprocess.check_output(['bash', '-ec', script], text=True, env=env).splitlines()

    # Native XInput overrides only apply once this player's DLLs are mounted.
    direct = pad.loader(player)
    script = instrument_native(virtual, ['true'], dll_override='xinput1_3,xinput1_4=n,b',
                               version_source=direct)
    script += '\nget_setting enable_hidraw\nplay_pc\n'
    assert launch() == ['0'] + ['WINEDLLOVERRIDES=existing=b'] * 2
    channel = base/'frame'
    channel.write_bytes(b'PDX1' + bytes(bridge.FRAME_SIZE-4))
    os.environ[pad.MODE] = 'virtual-x360'
    direct.parent.mkdir(parents=True)
    package = Path(__file__).resolve().parents[1]
    with patch.object(bridge, 'FRAME_PATH', str(channel)), patch.object(pad, '__file__', str(package/'dummy')), \
            patch('partydeck_storage.mounted_paths', return_value=set()) as visible, \
            patch.object(mods, 'private_directory', return_value=direct.parent) as stage, \
            patch.object(mods, 'activate') as activate, patch.object(subprocess, 'run') as mount:
        pad.mount_mod(player, game)
        stage.assert_not_called()
        visible.return_value = {channel}
        conflict = game/'XINPUT1_4.dll'
        conflict.write_bytes(b'other')
        pad.mount_mod(player, game)
        stage.assert_not_called()
        assert conflict.read_bytes() == b'other'
        conflict.unlink()
        channel.write_bytes(b'bad')
        pad.mount_mod(player, game)
        stage.assert_not_called()
        channel.write_bytes(b'PDX1' + bytes(bridge.FRAME_SIZE-4))
        pad.mount_mod(player, game)
        stage.assert_called_once()
        mount.assert_called_once_with(['mount', '--bind', str(channel), str(direct.parent/pad.XINPUT_FRAME)], check=True)
        activate.assert_called_once_with(direct.parent, game)
        for dll in pad.XINPUT_DLLS:
            assert not (game/dll).exists()
            assert (direct.parent/dll).read_bytes() == (package/'plugins/DyingLight/pad.dll').read_bytes()
            (game/dll).hardlink_to(direct.parent/dll)
    assert launch() == ['0'] + ['WINEDLLOVERRIDES=existing=b;xinput1_3,xinput1_4=n,b'] * 2
print('Dying Light DualSense controller isolation, automatic USB/BT XInput and Wine overrides verified.')
