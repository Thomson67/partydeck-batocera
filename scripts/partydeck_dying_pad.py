"""Dying Light 1 DualSense support, scoped to one assigned controller and game."""
import os
from pathlib import Path
import subprocess

from partydeck_dying_log import debug

MODE = 'PARTYDECK_DYING_PAD'
XINPUT_VIEW = 'dying-light-xinput'
XINPUT_DLLS = ('xinput1_3.dll', 'xinput1_4.dll')
XINPUT_FRAME = 'partydeck-pad.bin'


def is_dualsense(path):
    """Match the assigned controller on either USB or Bluetooth, regardless of HIDRAW."""
    try:
        vendor, product = (int((path/'id'/key).read_text().strip(), 16)
                           for key in ('vendor', 'product'))
    except (OSError, ValueError):
        return False
    return vendor == 0x054c and product in (0x0ce6, 0x0df2)


def seat_arguments(player, mode):
    if not mode:
        return ['--unsetenv', MODE]
    debug(f'PartyDeck Dying Light {player.name.upper()} DualSense: {mode}')
    if mode == 'virtual-x360':
        return ['--setenv', MODE, mode, '--setenv', 'SDL_JOYSTICK_HIDAPI', '0',
                '--unsetenv', 'PROTON_SONY_HIDRAW_XINPUT']
    return ['--setenv', MODE, mode, '--setenv', 'PROTON_SONY_HIDRAW_XINPUT', '1']


def configure_wine(source, mode):
    from partydeck_profiles import instrument_runner

    # Batocera also sets winebus in the prefix before starting the game.
    # Override get_setting in the private launcher, including on GE-Proton 11.
    try:
        # No physical HID path for the virtual Xbox. Keep the runner's
        # default for a direct XInput fallback if uinput is unavailable.
        hidraw = '0' if mode == 'virtual-x360' else ''
        source = instrument_runner(source, None, hidraw)
    except RuntimeError as error:
        print(f'PartyDeck Dying Light: using runner HID defaults ({error})', flush=True)
    return source


def loader(player):
    return player/'managed-mods'/XINPUT_VIEW/XINPUT_DLLS[0]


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


def mount_mod(player, directory):
    if os.environ.get(MODE) != 'virtual-x360':
        return
    label = f'PartyDeck Dying Light {player.name.upper()} XInput'
    try:
        mount_xinput(player, directory)
        debug(f'{label}: private DLLs mounted')
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f'{label}: using virtual Xbox only ({error})', flush=True)
