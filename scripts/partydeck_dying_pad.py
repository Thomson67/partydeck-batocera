"""Dying Light 1 DualSense support, scoped to one assigned controller and game."""
import os
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import BadZipFile, ZipFile

CHOICES = ('auto', 'xinput', 'off')
MODE = 'PARTYDECK_DYING_PAD'
NATIVE = ('usb', 'bluetooth')
VIEW = 'dying-light-dualsense'
XINPUT_VIEW = 'dying-light-xinput'
XINPUT_DLLS = ('xinput1_3.dll', 'xinput1_4.dll')
XINPUT_FRAME = 'partydeck-pad.bin'
FILES = ('version.dll', 'DyingLightScePad.asi', 'DyingLightScePad.ini')


def detect(paths, option, hidraw=Path('/sys/class/hidraw'), dev=Path('/dev')):
    """Use the same HID parent as the sandbox. Never select by controller name."""
    if option == 'off':
        return ''
    for pad in paths:
        try:
            vendor, product, bus = (int((pad/'id'/k).read_text().strip(), 16)
                                    for k in ('vendor', 'product', 'bustype'))
            if vendor != 0x054c or product not in (0x0ce6, 0x0df2):
                continue
            if option == 'auto' and bus in (3, 5):
                for raw in hidraw.glob('hidraw[0-9]*'):
                    if (pad.is_relative_to((raw/'device').resolve())
                            and os.access(dev/raw.name, os.R_OK | os.W_OK)):
                        return 'usb' if bus == 3 else 'bluetooth'
            return 'xinput'
        except (OSError, ValueError):
            continue
    return ''


def effective_mode(mode):
    from partydeck_managed_mods import ENV, DUALSENSE

    return 'xinput' if mode in NATIVE and os.environ.get(ENV) != DUALSENSE else mode


def seat_arguments(player, mode):
    mode = effective_mode(mode)
    if not mode:
        return ['--unsetenv', MODE]
    print(f'PartyDeck Dying Light {player.name.upper()} DualSense: {mode}', flush=True)
    if mode == 'virtual-x360':
        return ['--setenv', MODE, mode, '--setenv', 'SDL_JOYSTICK_HIDAPI', '0',
                '--unsetenv', 'PROTON_SONY_HIDRAW_XINPUT']
    args = ['--setenv', MODE, mode, '--setenv', 'PROTON_SONY_HIDRAW_XINPUT',
            '0' if mode in NATIVE else '1']
    if mode in NATIVE:
        args.extend(['--setenv', 'PROTON_SONY_AUTO_XINPUT', '0',
                     '--setenv', 'PROTON_SONY_DUALSENSE_AS_DUALSHOCK4', '0'])
    return args


def configure_wine(source, mode):
    from partydeck_profiles import instrument_runner

    # Batocera also sets winebus in the prefix before starting the game.
    # Override get_setting in the private launcher, including on GE-Proton 11.
    native = mode in NATIVE
    try:
        # No physical HID path for the virtual Xbox. Keep the runner's
        # default for a direct XInput fallback if uinput is unavailable.
        hidraw = '1' if native else ('0' if mode == 'virtual-x360' else '')
        source = instrument_runner(source, None, hidraw)
    except RuntimeError as error:
        print(f'PartyDeck Dying Light: using runner HID defaults ({error})', flush=True)
    if native:
        source = source.replace('export PROTON_SONY_HIDRAW_XINPUT=1',
                                'export PROTON_SONY_HIDRAW_XINPUT=0')
    return source


def loader(player, mode=None):
    if mode == 'virtual-x360':
        return player/'managed-mods'/XINPUT_VIEW/XINPUT_DLLS[0]
    return player/'managed-mods'/VIEW/'version.dll'


def mount_xinput(player, directory):
    from partydeck_dying_xbox import FRAME_PATH, FRAME_SIZE
    from partydeck_managed_mods import activate, private_directory
    from partydeck_storage import mounted_paths

    frame = Path(FRAME_PATH)
    if (str(player) != os.environ.get('PARTYDECK_PRIVATE_PLAYER') or
            frame not in mounted_paths() or not frame.is_file() or frame.is_symlink() or
            frame.stat().st_size != FRAME_SIZE or frame.read_bytes()[:4] != b'PDX1'):
        raise ValueError('missing private XInput frame')
    reserved = {*XINPUT_DLLS, XINPUT_FRAME}
    if any(entry.name.casefold() in reserved for entry in directory.iterdir()):
        raise ValueError('existing game XInput files')
    binary = Path(__file__).resolve().parent/'plugins/DyingLight/pad.dll'
    data = binary.read_bytes()
    view = private_directory(player, XINPUT_VIEW, directory, set(), size_mb=8)
    for name in XINPUT_DLLS:
        (view/name).write_bytes(data)
    target = view/XINPUT_FRAME
    target.touch()
    subprocess.run(['mount', '--bind', str(frame), str(target)], check=True)
    activate(view, directory)


def unpack(archive, view, usb):
    """Only materialize the three mod files and (on USB) the audio effects."""
    with ZipFile(archive) as release:
        effects = [n for n in release.namelist() if re.fullmatch(r'haptics/[^/\\:]+\.wav', n)]
        if len(effects) != 141 or len(set(n.casefold() for n in effects)) != len(effects):
            raise ValueError('unexpected DualSense effects')
        for name in FILES:
            data = release.read(name)
            if not usb and name.endswith('.ini'):
                for setting in (b'Speaker', b'HapticFeedback'):
                    data = data.replace(setting + b' = true', setting + b' = false')
            (view/name).write_bytes(data)
        if usb:
            (view/'haptics').mkdir()
            for name in effects:
                with release.open(name) as src, (view/name).open('xb') as dst:
                    shutil.copyfileobj(src, dst)


def mount_mod(player, directory):
    from partydeck_managed_mods import DUALSENSE, activate, private_directory, verified

    mode = os.environ.get(MODE)
    label = f'PartyDeck Dying Light {player.name.upper()}'
    if mode == 'virtual-x360':
        try:
            mount_xinput(player, directory)
            print(f'{label} XInput: private DLLs mounted', flush=True)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            print(f'{label} XInput: using virtual Xbox only ({error})', flush=True)
        return
    if mode not in NATIVE:
        return
    label += ' DualSense'
    try:
        archive = verified(player, DUALSENSE)
        if archive is None:
            return
        usb = mode == 'usb'
        names = {name.casefold() for name in FILES}
        if usb:
            names.add('haptics')
        omit = set()
        for path in directory.iterdir():
            if path.name.casefold() not in names:
                continue
            if path.name.casefold() == 'version.dll':
                with ZipFile(archive) as release:
                    if (path.is_symlink() or not path.is_file()
                            or path.stat().st_size != release.getinfo('version.dll').file_size
                            or path.read_bytes() != release.read('version.dll')):
                        raise ValueError('existing version.dll conflict')
            omit.add(path.name)
        view = private_directory(player, VIEW, directory, omit, size_mb=192 if usb else 8)
        unpack(archive, view, usb)
        activate(view, directory)
        print(f'{label}: DyingLightScePad 4.0 mounted ({mode})', flush=True)
    except (OSError, RuntimeError, BadZipFile, KeyError, ValueError, subprocess.SubprocessError) as error:
        print(f'{label}: mod skipped ({error})', flush=True)
