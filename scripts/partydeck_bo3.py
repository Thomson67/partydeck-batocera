"""Black Ops III: a single private ezz BOIII session with up to four pads."""
from http.client import HTTPException
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import BadZipFile, ZipFile

from partydeck_borderlands2 import child, write_bytes
from partydeck_i18n import tr

ADAPTER = 'black-ops-3'
LABEL = 'COD Black Ops III · Écran scindé 4 joueurs'
CLIENT = 'boiii.exe'
PLUGIN = 'boiii/plugins/bo3_local_splitscreen.dll'
CORE = (PLUGIN, *(f'boiii/ui_scripts/zz_{name}/__init__.lua'
                  for name in ('table_insert', 'splitscreen', 'mplan')))
EXTRA = tuple(f'boiii/ui_scripts/zz_splitscreen_{name}/__init__.lua' for name in ('roster', 'settings'))
FILES = CORE + EXTRA
MOD = 'BO3-Local-Splitscreen-2.7.0.zip'
SOURCES = {'github': 'Automatique · 2.7.0', 'nexus': 'ZIP Nexus · 2.8.0', 'game': 'Déjà installé dans le jeu · 2.8.0'}
CHECKSUM = 0x06531394


def matches(rom):
    return bool(re.search(r'(?<![a-z0-9])(?:(?:callofduty)?black[\s._-]*ops[\s._-]*(?:iii|3)|bo3|boiii)(?![a-z0-9])',
                          rom.stem, re.I))


def defaults():
    return dict(source='github', names=[''] * 4)


def validate(options):
    if options is None:
        return defaults()
    if not isinstance(options, dict) or options.get('source', 'github') not in tuple(SOURCES):
        raise ValueError(tr('Réglages de Black Ops III invalides.'))
    names = options.get('names', [''] * 4)
    if (not isinstance(names, list) or len(names) != 4 or
            any(not isinstance(n, str) or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029";\\]', n)
                or len(n.encode()) > 31 for n in names)):
        raise ValueError(tr('BO3 · Nom invalide (31 octets UTF-8 maximum, sans guillemets, point-virgule ni barre inverse).'))
    return dict(source=options.get('source', 'github'), names=names.copy())


def local_path(root, relative):
    path = root
    for part in relative.split('/'):
        path = child(path, part)
        if path.is_symlink():
            raise ValueError(tr('BO3 · Lien symbolique interdit pour {p0}.', p0=path))
    return path


def mod_files(path, source):
    """Only take the plugin and its UI entry points, never unpack arbitrary paths."""
    expected = CORE if source == "github" else FILES
    result = {}
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError(tr('Archive invalide : {p0}', p0=path))
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename.replace('\\', '/').casefold()
            for item in expected:
                if name == item or name.endswith('/' + item):
                    if item in result or not 0 < entry.file_size <= 4 * 1024**2:
                        raise ValueError(tr('Archive invalide : {p0}', p0=path))
                    result[item] = archive.read(entry)
    if set(result) != set(expected) or not result[PLUGIN].startswith(b'MZ'):
        raise ValueError(tr('BO3 · Plugin ou scripts Lua manquants dans le ZIP du mod.'))
    return result


def packages(base, source, *, fetch):
    from partydeck_dependencies import RESOURCES, ensure
    if source == 'nexus':
        manual = local_path(base, 'bo3')
        archives = [p for p in manual.glob('*') if p.suffix.lower() == '.zip' and p.is_file()]
        if len(archives) != 1:
            raise ValueError(tr('BO3 · Déposez uniquement le ZIP du mod Nexus 53 v2.8.0 dans {p0}.', p0=manual))
        archive = local_path(manual, archives[0].name)
    else:
        archive = ensure(base, RESOURCES[MOD], fetch=fetch)
    files = mod_files(archive, source)
    files[CLIENT] = ensure(base, RESOURCES[CLIENT], fetch=fetch).read_bytes()
    return files


def provision(base, source):
    from partydeck_bottles import regular_directory
    if source == 'nexus':
        regular_directory(base / 'bo3')
    try:
        packages(base, source, fetch=True)
    except (OSError, BadZipFile, HTTPException, RuntimeError) as error:
        raise ValueError(tr('BO3 · Préparation du client ou du mod impossible ({p0}).', p0=error)) from error


def game_directory(player, directory, root):
    from partydeck_bottles import private_windows_paths
    if (player.name != 'j1' or os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or os.environ.get('PARTYDECK_SESSION_PLAYERS') != '1'):
        raise ValueError(tr('BO3 · Une seule instance privée est nécessaire.'))
    root = root.resolve(strict=True)
    allowed = (root, *private_windows_paths(player))
    for candidate in (directory, root / 'drive_c/game', root):
        game = candidate.resolve()
        if not any(game.is_relative_to(path) for path in allowed) or '\n' in str(game):
            raise ValueError(tr('BO3 · Dossier hors de la vue privée du jeu.'))
        if local_path(game, 'BlackOps3.exe').is_file():
            return game
    raise ValueError(tr('BO3 · BlackOps3.exe introuvable. Vérifiez DIR dans autorun.cmd.'))


def checksum(exe):
    with exe.open('rb') as stream:
        dos = stream.read(64)
        if len(dos) == 64 and dos[:2] == b'MZ':
            stream.seek(int.from_bytes(dos[60:64], 'little'))
            header = stream.read(92)
            if len(header) == 92 and header[:6] == b'PE\0\0\x64\x86':
                return int.from_bytes(header[88:92], 'little')
    raise ValueError(tr('BO3 · BlackOps3.exe x64 invalide.'))


def prepare(base, player, directory, root, options):
    """Runs after Batocera has mounted its private Wine, PC or squashfs view."""
    settings = validate(options)
    game = game_directory(player, directory, root)
    version = checksum(local_path(game, 'BlackOps3.exe'))
    if version != CHECKSUM:
        print(tr('BO3 · Version {p0} détectée. ezz BOIII peut proposer la version compatible 06531394.',
                 p0=f'{version:08X}'), file=sys.stderr, flush=True)
    paths = {name: local_path(game, name) for name in (CLIENT, *FILES)}
    if settings['source'] == 'game':
        for path in paths.values():
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=path))
    else:
        files = packages(base, settings['source'], fetch=False)
        # A previous Nexus session can have left 2.8-only scripts in the
        # persistent overlay. Hide these for 2.7 without deleting user files.
        if settings['source'] == 'github':
            for name in EXTRA:
                if paths[name].is_file():
                    empty = local_path(player, 'bo3-empty')
                    empty.mkdir(exist_ok=True)
                    subprocess.run(['mount', '--bind', str(empty), str(paths[name].parent)], check=True)
        for name, data in files.items():
            dest = paths[name]
            if not dest.is_file() or dest.stat().st_size != len(data) or dest.read_bytes() != data:
                write_bytes(dest, data)
    # The mod's codec requires LF, four UTF-8 lines and a final newline.
    names = settings['names']
    if settings['source'] != 'github':
        config = local_path(game, 'boiii_players/splitscreen_names.cfg')
        last = local_path(player, 'bo3-names.last')
        if any(names) or (last.is_file() and config.is_file() and config.read_bytes() == last.read_bytes()):
            data = ('splitscreen_names_v1\n' + '\n'.join(names) + '\n').encode()
            write_bytes(config, data)
            write_bytes(last, data)
    print(tr('BO3 · Choisissez Jouer hors ligne, puis Zombies ou Multijoueur. Appuyez sur A avec chaque manette invitée.'),
          file=sys.stderr, flush=True)
    # The command is evaluated by batocera-wine. Do not copy arguments from
    # the solo autorun (in particular splitscreen_playerCount 2 or -noplugins).
    return game, './' + paths[CLIENT].name + ' -launch -noupdate -splitscreen_noupdate'


def check_error(player, token):
    path = player / f'bo3-{token}.error'
    if path.is_file() and not path.is_symlink():
        message = path.read_text()[:1000]
        path.unlink()
        raise ValueError(message)


def install_hook(base, player, rom):
    from partydeck_bo2 import instrument_native
    from partydeck_profiles import atomic_write
    binary = shutil.which('batocera-wine')
    if not binary:
        raise RuntimeError(tr('batocera-wine introuvable.'))
    binary = Path(binary).resolve()
    hook = [sys.executable, str(base/'partydeck_bo3.py'), str(player), str(rom)]
    launcher = player / 'batocera-wine-bo3'
    atomic_write(launcher, instrument_native(binary.read_text(), hook, ADAPTER), 0o755)
    subprocess.run(['bash', '-n', str(launcher)], check=True)
    subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)


if __name__ == '__main__':
    from partydeck_profiles import atomic_write, read_profile
    seat, rom, mode, directory, root = sys.argv[1:]
    player = Path(seat)
    base = Path(__file__).resolve().parent
    try:
        profile = read_profile(base, Path(rom))
        if mode != ADAPTER or profile.get('adapter') != ADAPTER:
            raise ValueError(tr('Réglages de Black Ops III invalides.'))
        cwd, command = prepare(base, player, Path(directory), Path(root), profile['bo3'])
        print(cwd, command, sep='\n')
    except (OSError, ValueError, RuntimeError, BadZipFile, subprocess.CalledProcessError) as error:
        print(f'PartyDeck BO3: {error}', file=sys.stderr)
        token = os.environ.get('PARTYDECK_SESSION_TOKEN', '')
        if re.fullmatch('[a-f0-9]{32}', token) and os.environ.get('PARTYDECK_PRIVATE_PLAYER') == seat:
            atomic_write(player / f'bo3-{token}.error', str(error))
        raise SystemExit(1)
