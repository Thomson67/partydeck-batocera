"""Use pinned mod files only inside the multiplayer player's mount namespace."""
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile, BadZipFile

from partydeck_bottles import regular_directory
from partydeck_dependencies import RESOURCES, ensure
from partydeck_borderlands2 import child

HK = 'HKMultiplayer-PartyDeck-0.53.2.zip'
CELESTE = 'celestenetclient_v2.4.0.zip'
D2R_RUNTIME = 'D2RLoader-1.4.1-beta.zip'
D2R_WIDE_RUNTIME = 'D2RLoader-1.4.0-beta.zip'
DUALSENSE = 'DyingLightScePad-4.0.zip'
PACKAGES = {'dying-light': DUALSENSE, 'd2rloader': D2R_RUNTIME,
            'hollowknight-hkmultiplayer': HK, 'celestenet': CELESTE}
ENV = 'PARTYDECK_MANAGED_MOD'


def prepare(base, adapter, *, d2r_wide=False):
    os.environ.pop(ENV, None)
    os.environ.pop(ENV + '_HOST_NS', None)
    if adapter not in PACKAGES:
        return
    name = D2R_WIDE_RUNTIME if adapter == 'd2rloader' and d2r_wide else PACKAGES[adapter]
    try:
        ensure(base, RESOURCES[name])
    except (OSError, ValueError) as error:
        if d2r_wide:
            raise
        if name == DUALSENSE:
            print(f'PartyDeck Dying Light: {name} unavailable ({error}), using XInput', flush=True)
            return
        print(f'{name}: {error}\nUsing installed game mod / Utilisation du mod du jeu.', flush=True)
        return
    os.environ[ENV + '_HOST_NS'] = os.readlink('/proc/self/ns/mnt')
    os.environ[ENV] = name


def verified(player, key):
    if os.environ.get(ENV) != key:
        return None
    if (str(player) != os.environ.get('PARTYDECK_PRIVATE_PLAYER')
            or os.environ.get(ENV + '_HOST_NS', '') in ('', os.readlink('/proc/self/ns/mnt'))):
        raise ValueError('Private multiplayer namespace required / Session multijoueur privée requise.')
    return ensure(Path(__file__).resolve().parent, RESOURCES[key], fetch=False)


def private_directory(player, name, target, omit, *, size_mb=64):
    """Keep other mods and their writes on the existing per-player COW mount."""
    if target.is_symlink() or not target.is_dir():
        raise ValueError(f'Invalid mod directory: {target}')
    view = regular_directory(player / 'managed-mods' / name)
    subprocess.run(['mount', '-t', 'tmpfs', '-o', f'size={size_mb}m,mode=0755', 'tmpfs', str(view)], check=True)
    for entry in target.iterdir():
        if entry.name in omit:
            continue
        dest = view / entry.name
        if entry.is_symlink():
            dest.symlink_to(os.readlink(entry))
        elif entry.is_dir():
            dest.mkdir()
            subprocess.run(['mount', '--rbind', str(entry), str(dest)], check=True)
        elif entry.is_file():
            dest.touch()
            subprocess.run(['mount', '--bind', str(entry), str(dest)], check=True)
    return view


def activate(view, target):
    subprocess.run(['mount', '--rbind', str(view), str(target)], check=True)


def hollow_knight(player, managed, mods):
    archive = verified(player, HK)
    if archive is None:
        return
    if not child(managed, 'MMHOOK_Assembly-CSharp.dll').is_file() or not mods.is_dir():
        if child(child(mods, 'HKMultiplayer'), 'HKMultiplayer.dll').is_file():
            print('Unknown modding API / API inconnue : utilisation du mod Hollow Knight intégré.', flush=True)
            return
        raise ValueError('Hollow Knight Modding API required / API de modding Hollow Knight requise.')
    target = child(mods, 'HKMultiplayer')
    if target.is_symlink():
        raise ValueError(str(target))
    members = ('HKMultiplayer.dll', 'BouncyCastle.Cryptography.dll')
    with ZipFile(archive) as release:
        data = {n: release.read('HKMultiplayer-0.53.2/files/hollow_knight_Data/Managed/Mods/HKMultiplayer/' + n)
                for n in members}
    if target.is_dir():
        omitted = {entry.name for entry in target.iterdir() if entry.name.casefold() in
                   {n.casefold() for n in members}}
        view = private_directory(player, 'hk-client', target, omitted)
        output = view
    else:
        target = mods
        view = private_directory(player, 'hk-mods', target, set())
        output = view / 'HKMultiplayer'
        output.mkdir()
    for name, content in data.items():
        (output / name).write_bytes(content)
    activate(view, target)


def celeste_client(entry):
    """Recognize the client even when Everest archives have been renamed."""
    if entry.is_symlink():
        return False
    if entry.is_dir():
        return child(entry, 'CelesteNet.Client.dll').is_file()
    if entry.suffix.casefold() == '.zip' and entry.is_file():
        try:
            with ZipFile(entry) as release:
                return any(n.casefold() == 'celestenet.client.dll' for n in release.namelist())
        except BadZipFile:
            return False
    return False


def celeste(player, mods):
    archive = verified(player, CELESTE)
    if archive is None:
        return
    existing = [entry for entry in mods.iterdir() if celeste_client(entry)]
    # Retain the archive name used by Everest's enable/disable lists.
    name = next((entry.name for entry in existing if entry.is_file()), 'CelesteNet.Client.zip')
    omitted = {entry.name for entry in existing}
    if any(entry.name.casefold() == name.casefold() and entry.name not in omitted for entry in mods.iterdir()):
        raise ValueError(f'Conflicting file / Fichier en conflit : {name}')
    view = private_directory(player, 'everest-mods', mods, omitted)
    (view / name).write_bytes(archive.read_bytes())
    activate(view, mods)
