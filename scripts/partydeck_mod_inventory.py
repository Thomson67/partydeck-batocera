"""List external mod files in supported games without mounting their images."""
from collections import defaultdict
import os
from pathlib import Path
import subprocess

from partydeck_catalog import catalog_rows, recipe_for

# Match distinctive files. Generic Steam API and proxy DLL names alone cannot
# establish which implementation the user installed.
SIGNATURES = {
    'dying-light': {'DyingLightScePad': ('dyinglightscepad.asi', 'dyinglightscepad.ini')},
    'hkmultiplayer': {'HKMultiplayer': ('hkmultiplayer.dll',),
                      'Modding API': ('mmhook_assembly-csharp.dll',)},
    'celestenet': {'Everest': ('everest.dll', 'everest-launch.txt', 'everestcore.dll'),
                  'CelesteNet (client)': ('celestenet.client.dll', 'celestenet.client.zip', 'celestenetclient*.zip')},
    'd2rloader': {'D2RLoader': ('d2rloader.exe',), 'D2RCore': ('d2rcore.dll',)},
    'ocarina-story-coop': {'Story Co-op': ('soh.exe', 'ocarina*coop*.exe')},
    'l4d2': {'Goldberg (configuration)': ('*/steam_settings/configs.user.ini',)},
    'dst': {'Goldberg (configuration)': ('*/steam_settings/configs.user.ini', '*/steam_settings/force_steamid.txt')},
    'nfsu2': {'proxy ASI possible': ('dinput8.dll', 'dinput.dll', 'dsound.dll', 'd3d9.dll', 'version.dll', 'winmm.dll'),
              'Extra Options': ('*extraopts*.asi', '*extraoptions*.asi', 'nfsu2extraoptionssettings.ini')},
}


def listing(rom):
    if rom.is_dir():
        for directory, _, files in os.walk(rom):
            parent = Path(directory).relative_to(rom)
            for name in files:
                yield (parent / name).as_posix()
    else:
        with subprocess.Popen(['unsquashfs', '-ls', str(rom)], stdout=subprocess.PIPE,
                              text=True, errors='replace') as process:
            for line in process.stdout:
                if line.startswith('squashfs-root/'):
                    yield line.rstrip('\n').removeprefix('squashfs-root/')
            if process.wait():
                raise OSError(f'unsquashfs: {rom}')


def identify(names, rules):
    from fnmatch import fnmatchcase
    found = defaultdict(list)
    for name in names:
        key = name.casefold()
        if 'drive_c/windows/' in key or '/winsxs/' in key:
            continue
        leaf = key.rsplit('/', 1)[-1]
        for label, patterns in rules.items():
            if any(fnmatchcase('/' + key if '/' in pattern else leaf, pattern) for pattern in patterns):
                found[label].append(name)
    return found


def audit(source):
    if source.suffix.lower() in ('.wsquashfs', '.wine', '.pc'):
        recipe = recipe_for(source)
        if recipe is None:
            raise ValueError(f'Profil inconnu / Unknown profile: {source}')
        games = [(recipe.id, source)]
    else:
        if not source.is_dir():
            raise FileNotFoundError(source)
        games = [(r.id, path) for r in catalog_rows(source) for path in r.matches]
        if not games:
            print('Aucun jeu reconnu / No recognized game.')
    for profile, rom in games:
        print(f'{profile} · {rom}', flush=True)
        if profile in SIGNATURES:
            found = identify(listing(rom), SIGNATURES[profile])
            for label in SIGNATURES[profile]:
                paths = found.get(label, [])
                print('  ', label, '·', ', '.join(paths) if paths else 'non repéré / no match')
