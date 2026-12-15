"""Sony device assignment, local-only mod activation and fallback without hardware."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_dying_light as dl
import partydeck_dying_pad as pad
import partydeck_dying_xbox as bridge
import partydeck_managed_mods as mods
from partydeck_anchor import instrument_native

assert dl.validate({})['dualsense'] == 'auto'
for option in pad.CHOICES:
    assert dl.validate({'dualsense': option})['dualsense'] == option
for invalid in (False, None, 'dualshock', 1, []):
    try:
        dl.validate({'dualsense': invalid})
    except ValueError:
        continue
    raise AssertionError(invalid)

with TemporaryDirectory(prefix='dying light ') as root, patch.dict(os.environ, clear=True):
    base = Path(root)
    player = base/'j2'
    dev, hidraw = base/'dev', base/'sys/class/hidraw'
    dev.mkdir()
    def device(n, vendor, product, bus):
        parent = base/'devices'/str(n)
        path = parent/'input'/f'input{n}'
        (path/'id').mkdir(parents=True)
        for k, v in zip(('vendor', 'product', 'bustype'), (vendor, product, bus)):
            (path/'id'/k).write_text(v+'\n')
        raw = hidraw/f'hidraw{n}'
        raw.mkdir(parents=True)
        (raw/'device').symlink_to(parent)
        (dev/raw.name).touch()
        return path

    wired = device(0, '054c', '0ce6', '0003')
    edge = device(1, '054C', '0DF2', '0005')
    xbox = device(2, '045e', '0ce6', '0003')
    ds4 = device(3, '054c', '09cc', '0005')
    assert pad.detect([wired], 'auto', hidraw, dev) == 'usb'
    assert pad.detect([edge], 'auto', hidraw, dev) == 'bluetooth'
    assert pad.detect([edge], 'xinput', hidraw, dev) == 'xinput'
    assert not pad.detect([edge], 'off', hidraw, dev)
    assert not pad.detect([ds4, xbox, base/'missing'], 'auto', hidraw, dev)
    (dev/'hidraw0').unlink()
    assert pad.detect([wired], 'auto', hidraw, dev) == 'xinput'
    assert pad.detect([edge], 'auto', hidraw, dev) == 'bluetooth'

    asset = mods.RESOURCES[mods.DUALSENSE]
    assert asset.profile == dl.ADAPTER and asset.path(base).name == mods.DUALSENSE
    assert asset.origin.endswith('/Dying-Light-1-DUALSENSE-MOD/releases/download/4.0/Release.zip')
    with patch.object(mods, 'ensure', side_effect=OSError('offline')):
        mods.prepare(base, dl.ADAPTER)
    assert 'xinput' in pad.seat_arguments(player, 'bluetooth')
    with patch.object(mods, 'ensure') as ensure:
        mods.prepare(base, dl.ADAPTER)
        ensure.assert_called_once_with(base, asset)
    assert 'usb' in pad.seat_arguments(player, 'usb')
    assert pad.seat_arguments(player, '') == ['--unsetenv', pad.MODE]

    archive = base/'sample.zip'
    ini = b'Speaker = true\r\nHapticFeedback = true\r\nLightbar = true'
    with ZipFile(archive, 'w') as release:
        for name in pad.FILES:
            release.writestr(name, ini if name.endswith('.ini') else name.encode())
        for i in range(141):
            release.writestr(f'haptics/sound {i}.wav', b'data')
        release.writestr('haptics/../../unexpected.wav', b'bad')
    game = base/'game'
    game.mkdir()
    (game/dl.GAME).touch()
    os.environ.update(PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_DYING_PAD='usb')
    with patch.object(mods, 'private_directory') as stage, patch.object(mods, 'activate') as mount:
        pad.mount_mod(player, game)  # Host namespace must never work.
        stage.assert_not_called()
        with patch.object(mods, 'verified', return_value=archive):
            conflict = game/'Version.DLL'
            conflict.write_bytes(b'other loader')
            pad.mount_mod(player, game)
            stage.assert_not_called()
            assert conflict.read_bytes() == b'other loader'
            conflict.unlink()
            for mode in pad.NATIVE:
                view = base/mode
                view.mkdir()
                stage.return_value = view
                os.environ[pad.MODE] = mode
                pad.mount_mod(player, game)
                mount.assert_called_with(view, game)
                assert not (game/'version.dll').exists()
                assert not (base/'unexpected.wav').exists()
                config = (view/'DyingLightScePad.ini').read_bytes()
                assert (view/'version.dll').is_file() and (view/'DyingLightScePad.asi').is_file()
                if mode == 'usb':
                    assert len(list((view/'haptics').iterdir())) == 141 and config == ini
                else:
                    assert not (view/'haptics').exists() and config.count(b'false') == 2
                    assert b'Lightbar = true' in config
            os.environ[pad.MODE] = 'xinput'
            pad.mount_mod(player, game)
            assert mount.call_count == 2

    line = ' (cd "${WINEPOINT}/${WINE_DIR}" && eval "$WINE_ENV" env | grep "^WINEDLLOVERRIDES=")\n'
    native = 'get_setting() {\n echo 0\n}\nexport PROTON_SONY_HIDRAW_XINPUT=1\n' + ''.join(
        name + '() {\n' + line*2 + '}\n' for name in ('play_wine','play_pc','play_squashfs'))
    assert 'PROTON_SONY_HIDRAW_XINPUT=1' in pad.configure_wine(native, 'xinput')
    virtual = pad.configure_wine(native, 'virtual-x360')
    assert subprocess.check_output(['bash', '-ec', virtual+'get_setting enable_hidraw'], text=True) == '0\n'
    sony = pad.configure_wine(native, 'usb')
    assert 'PROTON_SONY_HIDRAW_XINPUT=0' in sony
    script = instrument_native(sony, ['true'], dll_override='version=n,b',
                               version_source=pad.loader(player))
    script += '\nget_setting enable_hidraw\nplay_pc\n'
    def launch():
        env = dict(WINEPOINT=str(base), WINE_DIR='game', WINEDLLOVERRIDES='existing=b')
        return subprocess.check_output(['bash', '-ec', script], text=True, env=env).splitlines()

    assert launch() == ['1'] + ['WINEDLLOVERRIDES=existing=b'] * 2
    pad.loader(player).parent.mkdir(parents=True)
    pad.loader(player).hardlink_to(base/'usb'/'version.dll')
    (game/'version.dll').hardlink_to(pad.loader(player))
    assert launch() == ['1'] + ['WINEDLLOVERRIDES=existing=b;version=n,b'] * 2
    # Native XInput overrides only apply once this player's DLLs are mounted.
    direct = pad.loader(player, 'virtual-x360')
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
print('Dying Light DualSense controller isolation, USB/BT staging and Wine overrides verified.')
