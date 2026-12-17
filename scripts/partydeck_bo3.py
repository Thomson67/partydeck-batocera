"""Black Ops III: a single private ezz BOIII session with up to four pads."""
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from zipfile import BadZipFile, ZipFile

from partydeck_borderlands2 import child, write_bytes
from partydeck_i18n import tr

ADAPTER = 'black-ops-3'
LABEL = 'COD Black Ops III · Écran scindé 4 joueurs'
CLIENT = 'boiii.exe'
PLUGIN = 'boiii/plugins/bo3_local_splitscreen.dll'
FILES = (PLUGIN, *(f'boiii/ui_scripts/zz_{name}/__init__.lua' for name in
                   ('table_insert', 'splitscreen', 'mplan', 'splitscreen_roster', 'splitscreen_settings')))
BUNDLED = 'plugins/BO3/BO3-Local-Splitscreen-2.8.0.zip'
BUNDLED_SHA256 = 'db7fc37e564332c3e7b55bcbe23d93c2b7cb7db0c03cd501e873e45a30dd1376'
MOD_LABEL = 'BO3 Local Splitscreen 2.8.0'
CHECKSUM = 0x06531394
# ezz 3.1.0, src/client/main.cpp. Game data stays local to the owner.
PATCH_FILE = 'bo3/BlackOps3.exe'
PREFIX_TEST = 'PARTYDECK_BO3_PREFIX_EXE'
RUNNER_TEST = 'PARTYDECK_BO3_TEST_WINE'
SYSTEM_WINE = Path('/usr/wine/wine-proton')
PATCH_SIZE = 106059256
PATCH_SHA256 = '51ca63bbc660e0826943c60da67606f6bcb4b3b519528b5e0548c68c9423a323'
PATCH_URLS = ('https://archive.org/download/black-ops-3_20260926/BlackOps3.exe',
              'https://archive.org/download/black-ops-3_20260927/BlackOps3.exe')
DISPLAY_SCRIPT = 'plugins/BO3/partydeck_display.lua'
ORIENTATIONS = {'keep': 'Réglage du jeu', 'horizontal': 'Horizontal', 'vertical': 'Vertical'}
VIEWS = {'keep': 'Réglage du jeu', 'fill': 'Plein écran', 'bars': 'Bandes noires'}
OFFLINE_SCRIPT = 'plugins/BO3/partydeck_offline/__init__.lua'
# BO3 uses two-letter zone prefixes, not the Steam language codes.
PACKS = {'french': ('fr', 'Français'), 'english': ('en', 'Anglais'),
         'german': ('ge', 'Allemand'), 'spanish': ('es', 'Espagnol'),
         'italian': ('it', 'Italien'), 'polish': ('po', 'Polonais'),
         'portuguese': ('bp', 'Portugais brésilien'), 'russian': ('ru', 'Russe'),
         'japanese': ('ja', 'Japonais'), 'simplifiedchinese': ('sc', 'Chinois simplifié'),
         'traditionalchinese': ('tc', 'Chinois traditionnel')}
LANGUAGES = {'keep': 'Réglage du jeu', **{key: label for key, (_, label) in PACKS.items()}}


def matches(rom):
    return bool(re.search(r'(?<![a-z0-9])(?:(?:callofduty)?black[\s._-]*ops[\s._-]*(?:iii|3)|bo3|boiii)(?![a-z0-9])',
                          rom.stem, re.I))


def defaults():
    return dict(language='keep', offline=False, orientation='keep', view='keep', native_download=True, names=[''] * 4)


def validate(options):
    if options is None:
        return defaults()
    if (not isinstance(options, dict)
            or options.get('language', 'keep') not in tuple(LANGUAGES)
            or options.get('orientation', 'keep') not in tuple(ORIENTATIONS)
            or options.get('view', 'keep') not in tuple(VIEWS)
            or type(options.get('native_download', True)) is not bool
            or type(options.get('offline', False)) is not bool):
        raise ValueError(tr('Réglages de Black Ops III invalides.'))
    names = options.get('names', [''] * 4)
    if (not isinstance(names, list) or len(names) != 4 or
            any(not isinstance(n, str) or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029";\\]', n)
                or len(n.encode()) > 31 for n in names)):
        raise ValueError(tr('BO3 · Nom invalide (31 octets UTF-8 maximum, sans guillemets, point-virgule ni barre inverse).'))
    return dict(names=names.copy(), native_download=options.get('native_download', True),
                orientation=options.get('orientation', 'keep'), view=options.get('view', 'keep'),
                language=options.get('language', 'keep'), offline=options.get('offline', False))


def local_path(root, relative):
    path = root
    for part in relative.split('/'):
        path = child(path, part)
        if path.is_symlink():
            raise ValueError(tr('BO3 · Lien symbolique interdit pour {p0}.', p0=path))
    return path


def packages(base, *, fetch):
    from partydeck_dependencies import RESOURCES, ensure
    archive = local_path(base, BUNDLED)
    if (not archive.is_file() or archive.stat().st_size != 188804
            or sha256(archive.read_bytes()).hexdigest() != BUNDLED_SHA256):
        raise ValueError(tr('BO3 · Archive 2.8.0 absente ou altérée. Réinstallez PartyDeck.'))
    # Read only the six known paths from the verified original archive.
    with ZipFile(archive) as package:
        files = {name: package.read(name) for name in FILES}
    files[CLIENT] = ensure(base, RESOURCES[CLIENT], fetch=fetch).read_bytes()
    return files


def provision(base):
    try:
        packages(base, fetch=True)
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


def verify_patch(path, *, label=None):
    if path.is_file() and path.stat().st_size == PATCH_SIZE and checksum(path) == CHECKSUM:
        digest = sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        if digest.hexdigest() == PATCH_SHA256:
            return
    raise ValueError(tr('BO3 · Copie incompatible ou incomplète de BlackOps3.exe ({p0}).', p0=label or path))


def runner_test(base, rom, saves):
    """CLI only, in the session supervisor before any Wine or storage work."""
    from partydeck_bottles import ROOT as bottles, regular_directory
    from partydeck_profiles import read_profile, selected_party_runner
    from partydeck_storage import ensure_idle

    choice = os.environ.get(RUNNER_TEST)
    if not choice:
        return
    if (rom.suffix.lower() != '.wsquashfs' or read_profile(base, rom)['adapter'] != ADAPTER
            or selected_party_runner(rom) not in (None, 'wine-proton', 'proton')):
        raise ValueError(tr('BO3 · Cet essai exige le profil BOIII en .wsquashfs avec Wine-Proton.'))
    ensure_idle(base)
    source = SYSTEM_WINE if choice == 'system' else Path(choice)
    if not source.is_absolute():
        raise ValueError(tr('BO3 · Dossier Wine-Proton invalide ({p0}).', p0=source))
    source = source.resolve(strict=True)
    targets = (bottles, saves, base/'runtime')
    if (not all((source/'bin'/name).is_file() and os.access(source/'bin'/name, os.X_OK)
                for name in ('wine', 'wineserver'))
            or any(source.is_relative_to(path) for path in targets)
            or (choice != 'system' and source.samefile(SYSTEM_WINE))):
        raise ValueError(tr('BO3 · Dossier Wine-Proton invalide ({p0}).', p0=source))
    # Do not let an ordinary mount ever propagate to the host, even if a
    # later command fails. All mounts die with the supervisor and children.
    ns = Path('/proc/self/ns/mnt')
    before = os.readlink(ns)
    if not hasattr(os, 'unshare') or not hasattr(os, 'CLONE_NEWNS'):
        raise RuntimeError(tr('BO3 · Isolation du runner impossible.'))
    os.unshare(os.CLONE_NEWNS)
    if os.readlink(ns) == before:
        raise RuntimeError(tr('BO3 · Isolation du runner impossible.'))
    subprocess.run(['mount', '--make-rprivate', '/'], check=True)
    if choice != 'system':
        subprocess.run(['mount', '--bind', str(source), str(SYSTEM_WINE)], check=True)
        subprocess.run(['mount', '-o', 'remount,bind,ro', str(SYSTEM_WINE)], check=True)
        if not source.samefile(SYSTEM_WINE):
            raise RuntimeError(tr('BO3 · Isolation du runner impossible.'))
    env = dict(os.environ, LD_LIBRARY_PATH=f'{SYSTEM_WINE}/lib64:{SYSTEM_WINE}/lib')
    version = subprocess.check_output([str(SYSTEM_WINE/'bin/wine'), '--version'],
                                      text=True, timeout=10, env=env).strip()
    key = sha256(os.fsencode(source) + b'\0' + version.encode()).hexdigest()[:16]
    area = regular_directory(base/'bo3'/'runner-tests'/key)
    for path, name in zip(targets, ('bottles', 'saves', 'runtime')):
        trial = regular_directory(area/name)
        regular_directory(path)
        subprocess.run(['mount', '--bind', str(trial), str(path)], check=True)
        if not trial.samefile(path):
            raise RuntimeError(tr('BO3 · Isolation du runner impossible.'))
    for flag in (PREFIX_TEST, 'PARTYDECK_BO3_KEEP_GAME_API', 'PARTYDECK_BO3_NO_PLUGINS'):
        os.environ.pop(flag, None)
    os.environ[RUNNER_TEST] = str(source)
    os.environ['PARTYDECK_BO3_TEST_VERSION'] = version
    print(f'BO3 · Wine-Proton [{key}] {version} · {source}', flush=True)


def prefix_exe(base, area, rom, *, launch):
    """Test a regular EXE in the existing private wsquashfs upper while Wine is stopped."""
    from partydeck_storage import ensure_idle, mounted_paths
    marker = area / '.partydeck-bo3-prefix-exe'
    requested = launch and os.environ.get(PREFIX_TEST) == '1'
    if not requested and not marker.exists():
        return
    ensure_idle(base)
    if rom.suffix.lower() != '.wsquashfs' or area.name != 'j1' or area.resolve() != area:
        raise ValueError(f'BO3 · {PREFIX_TEST}: {rom}')
    game = local_path(area, f'prefixes/wine-proton/{rom.name}.wine/drive_c/game')
    target = local_path(game, 'BlackOps3.exe')
    if (marker.is_symlink() or not game.is_dir() or
            any(m == marker or m == target or (area in m.parents and m in target.parents)
                for m in mounted_paths())):
        raise ValueError(f'BO3 · {PREFIX_TEST}: {game}')
    # A second name outside the prefix identifies our exact inode even after
    # an interrupted session. Never unlink a replacement made by Wine.
    if marker.exists():
        verify_patch(marker)
        if target.is_file() and target.samefile(marker):
            target.unlink()
        marker.unlink()
        print('BO3 · prefix test: cleanup', flush=True)
    if not requested:
        return
    if target.exists():
        raise FileExistsError(target)
    source = local_path(base, PATCH_FILE)
    if not source.is_file() or source.stat().st_size != PATCH_SIZE:
        raise ValueError(tr('BO3 · Copie incompatible ou incomplète de BlackOps3.exe ({p0}).', p0=source))
    with tempfile.NamedTemporaryFile(dir=area) as tmp:
        with source.open('rb') as stream:
            shutil.copyfileobj(stream, tmp, length=1024 * 1024)
        tmp.flush()
        verify_patch(Path(tmp.name), label=source)
        os.chmod(tmp.name, 0o700)
        os.link(tmp.name, marker)
        os.link(marker, target)
    print('BO3 · prefix test: BlackOps3.exe SHA-256 OK', flush=True)


@contextmanager
def progress_screen(player, version, enabled):
    """Keep SDL and its output separate from batocera-wine's two-line protocol."""
    child = None
    if enabled and os.environ.get('DISPLAY'):
        try:
            child = subprocess.Popen([sys.executable, __file__, '--progress'], stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, bufsize=0,
                                     env=dict(os.environ, SDL_VIDEODRIVER='x11', PYGAME_HIDE_SUPPORT_PROMPT='1'))
        except OSError as error:
            print(f'BO3 · UI · {error}', file=sys.stderr)

    def update(stage, source=0, path=None):
        if stage != 'launch':
            start_trace(player, version, f'[PartyDeck] stage={stage} source={source or "-"}')
        if child is not None and child.poll() is None:
            try:
                child.stdin.write((json.dumps([stage, source, str(path or '')]) + '\n').encode())
            except OSError:
                pass  # The display may disappear before the game starts.

    try:
        yield update
    finally:
        if child is not None:
            child.stdin.close()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def compatible_patch(base, player, download, update=lambda *args: None):
    """Prefer a user-supplied copy. Only the private seat is writable inside bwrap."""
    supplied = local_path(base, PATCH_FILE)
    if supplied.exists():
        update('local')
        return supplied, 'local'
    if not download:
        return None, 'ezz'
    cached = local_path(player, PATCH_FILE)
    if cached.is_file():
        update('cache')
        try:
            verify_patch(cached)
            return cached, 'cache'
        except ValueError:
            pass
    cached.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    for index, url in enumerate(PATCH_URLS, 1):
        notice = tr('BO3 · Téléchargement de BlackOps3.exe via Batocera ({p0}/2)…', p0=index)
        print(notice, file=sys.stderr, flush=True)
        try:
            with tempfile.TemporaryDirectory(dir=cached.parent) as work:
                temp = Path(work) / 'BlackOps3.exe'
                update('download', index, temp)
                result = subprocess.run(['curl', '-q', '-fsSL', '--proto', '=https', '--connect-timeout', '10',
                                         '--max-time', '180', '--max-filesize', str(PATCH_SIZE),
                                         '--output', str(temp), url], capture_output=True, timeout=185)
                if result.returncode:
                    errors.append(f'curl {result.returncode}')
                    continue
                update('verify', index)
                try:
                    verify_patch(temp)
                except ValueError:
                    errors.append('PE / SHA-256')
                    continue
                os.replace(temp, cached)
                return cached, 'curl'
        except subprocess.TimeoutExpired:
            errors.append('timeout')
    raise ValueError(tr('BO3 · Échec du téléchargement de BlackOps3.exe via Batocera ({p0}).', p0=', '.join(errors)))


# ezz 3.1 checks the 32-bit Steam registration even with -nosteam.
STEAM_KEY = r'HKLM\Software\Valve\Steam'
STEAM_DIR = 'Program Files (x86)/Steam'
STEAM_HOMES = (Path('/userdata/saves/flatpak/data/.var/app/com.valvesoftware.Steam/.local/share/Steam'),
               Path('/userdata/system/.local/share/Steam'))
API_PAIR = ('8b1bd0bea955aaeccd6de92d2a8c6208757dde038fd3c074113f0c2609e04de1',
            '71af8666392acad2080a816b9f1196fe9ccb950e1db8a549f8312c4d231f55a8')


def solo_api(player, game):
    """Expose the matching original Steam API only for this ezz mount namespace."""
    from partydeck_umu import private_game_file
    current = child(game, 'steam_api64.dll')
    original = child(game, 'steam_api64_o.dll')
    if current.is_symlink() or original.is_symlink():
        return 'unchanged'
    if not (current.is_file() and original.is_file()
            and current.stat().st_size == 11429288 and original.stat().st_size == 235600):
        return 'unchanged'
    data = original.read_bytes()
    if (sha256(current.read_bytes()).hexdigest(), sha256(data).hexdigest()) != API_PAIR:
        return 'unchanged'
    # One-launch comparison with the game's normal Wine startup. Keep the
    # verified EXE and all other ezz settings identical for this test.
    if os.environ.get('PARTYDECK_BO3_KEEP_GAME_API') == '1':
        return 'steam_api64.dll (game)'
    with private_game_file(player, current) as stream:
        stream.write(data)
    return 'steam_api64_o.dll (session)'


def steam_components(homes, runners):
    """Locate only installed Valve/Proton compatibility binaries, never user data."""
    for home in homes:
        # Same source and target names used by Valve's Proton prefix setup.
        yield 'legacycompat', home/'legacycompat/SteamService.exe'
    roots = [Path('/usr/wine/wine-proton')]
    if runners.is_dir():
        roots.extend(p/'files' for p in sorted(runners.glob('*-UMU'), reverse=True)
                     if (p/'proton').is_file())
    for root in roots:
        for lib, arch in (('lib64', 'x86_64'), ('lib', 'x86_64'), ('lib', 'i386')):
            yield 'Proton', root/lib/'wine'/f'{arch}-windows/steam.exe'


def steam_registration(prefix, wine, homes=STEAM_HOMES, runners=Path('/userdata/system/wine/custom')):
    """Use the active native Wine runner and the same prefix as the game."""
    if (not wine or not prefix.is_absolute() or not (prefix/'drive_c').is_dir()
            or (prefix/'drive_c').is_symlink()):
        return 'not probed'
    env = dict(os.environ, WINEPREFIX=str(prefix))

    def reg(action, *args):
        return subprocess.run([wine, 'reg', action, STEAM_KEY, '/v', 'InstallPath', '/reg:32', *args],
                              env=env, cwd=prefix, capture_output=True, timeout=15)

    try:
        query = reg('query')
        output = query.stdout
        if b'\x00' in output:
            output = output.decode('utf-16-le', errors='replace').encode()
        entry = re.search(rb'InstallPath\s+REG_SZ\s+([^\r\n]+)', output, re.I)
        installed = entry[1].decode(errors='replace').strip() if entry else ''
        if installed:
            # Respect a custom installation, including a non-C: drive.
            winpath = installed.replace('\\', '/').rstrip('/')
            if winpath.casefold() not in ('c:/program files (x86)/steam', 'c:/program files/steam'):
                return 'custom InstallPath'
        elif not query.returncode:
            return 'unknown InstallPath'
        origin = ''
        names = [STEAM_DIR, 'Program Files/Steam']
        if installed and winpath.casefold() == 'c:/program files/steam':
            names.reverse()
        for name in names:
            exe = local_path(prefix, 'drive_c/' + name + '/steam.exe')
            if exe.is_file() and exe.stat().st_size:
                break
        else:
            for label, service in steam_components(homes, runners):
                if not service.is_file() or service.is_symlink() or not 0 < service.stat().st_size < 32 << 20:
                    continue
                data = service.read_bytes()
                if not data.startswith(b'MZ'):
                    continue
                name = STEAM_DIR
                exe = local_path(prefix, 'drive_c/' + name + '/steam.exe')
                if exe.exists():
                    return 'empty Steam executable'
                write_bytes(exe, data)
                origin = ' (' + label + ')'
                break
            else:
                return 'steam.exe missing'
        path = 'C:\\' + name.replace('/', '\\')
        if installed and winpath.casefold() == path.replace('\\', '/').casefold():
            return 'registered' + origin
        result = reg('add', '/t', 'REG_SZ', '/d', path, '/f')
        return 'registered by Wine' + origin if not result.returncode else 'registration failed'
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return type(error).__name__


def apply_language(player, game, language):
    """Replace only the language token in this session's localization file."""
    from partydeck_umu import private_game_file
    prefix, label = PACKS[language]
    zone = local_path(game, 'zone')
    for suffix in ('core_common.ff', 'core_frontend.ff'):
        required = local_path(zone, f'{prefix}_{suffix}')
        if not required.is_file() or not required.stat().st_size:
            raise ValueError(tr('BO3 · Pack de langue incomplet ({p0}). Fichier manquant : {p1}.',
                                p0=tr(label), p1=required))
    path = local_path(game, 'localization.txt')
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError(tr('BO3 · Fichier de langue absent ou invalide : {p0}.', p0=path))
    original = path.read_bytes()
    token = re.match(rb'\A(?:\xef\xbb\xbf)?[ \t]*(?:language[ \t]*=[ \t]*)?([a-z]+)[ \t]*(?:\r?\n|\Z)',
                     original, re.I)
    if not token:
        raise ValueError(tr('BO3 · Fichier de langue absent ou invalide : {p0}.', p0=path))
    if token[1].lower() != language.encode('ascii'):
        with private_game_file(player, path) as stream:
            stream.write(original[:token.start(1)] + language.encode('ascii') + original[token.end(1):])


def mount_ui(game, name, source):
    target = local_path(game, 'boiii/ui_scripts/' + name)
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ValueError(tr('BO3 · Dossier déjà utilisé : {p0}.', p0=target))
    subprocess.run(['mount', '--bind', str(source), str(target)], check=True)


def apply_display(base, player, game, orientation, view):
    """Provide ezz with an isolated script containing only the selected numeric overrides."""
    from partydeck_umu import GAME_MOUNTS
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player):
        raise ValueError(tr('BO3 · Dossier hors de la vue privée du jeu.'))
    template = local_path(base, DISPLAY_SCRIPT)
    if not template.is_file() or not template.stat().st_size:
        raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=template))
    # BO3's PC graphics menu maps horizontal to 0 despite the dvar name.
    values = []
    if orientation != 'keep':
        values.append('splitscreen_horizontal = ' + {'horizontal': '0', 'vertical': '1'}[orientation])
    if view != 'keep':
        values.append('cg_splitscreen_letterbox = ' + {'fill': '0', 'bars': '1'}[view])
    header = 'local overrides = {' + ', '.join(values) + '}\n'
    # The private /tmp stays alive through any Proton rebind, then disappears with the seat.
    source = Path(tempfile.mkdtemp(dir=GAME_MOUNTS.parent, prefix='partydeck-bo3-view-'))
    (source/'__init__.lua').write_bytes(header.encode('ascii') + template.read_bytes())
    mount_ui(game, 'partydeck_display', source)


def session_options(base, player, game, executable, settings, patch=None):
    from partydeck_umu import private_game_file, remember_game_mounts
    language, offline = settings['language'], settings['offline']
    orientation, view = settings['orientation'], settings['view']
    display = orientation != 'keep' or view != 'keep'
    if patch or offline or language != 'keep' or display:
        with remember_game_mounts(game, player, executable):
            if patch:
                target = local_path(game, 'BlackOps3.exe')
                if not patch.is_file() or patch.stat().st_size != PATCH_SIZE:
                    raise ValueError(tr('BO3 · Copie incompatible ou incomplète de BlackOps3.exe ({p0}).', p0=patch))
                with private_game_file(player, target) as output, patch.open('rb') as source:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                    output.flush()
                    verify_patch(Path(output.name), label=patch)
            if language != 'keep':
                apply_language(player, game, language)
            if offline:
                script = local_path(base, OFFLINE_SCRIPT)
                if not script.is_file() or not script.stat().st_size:
                    raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=script))
                mount_ui(game, 'partydeck_offline', script.parent)
            if display:
                apply_display(base, player, game, orientation, view)
    return f'language={language} · offline_ui={int(offline)} · orientation={orientation} · view={view}'


def prepare(base, player, directory, root, options):
    """Runs after Batocera has mounted its private Wine, PC or squashfs view."""
    settings = validate(options)
    game = game_directory(player, directory, root)
    original = checksum(local_path(game, 'BlackOps3.exe'))
    with progress_screen(player, original, original != CHECKSUM and settings['native_download']) as update:
        result = prepare_launch(base, player, game, settings, original, update)
        update('launch')
        return result


def prepare_launch(base, player, game, settings, original, update):
    trial = os.environ.get(RUNNER_TEST)
    if trial:
        runner = Path(os.environ.get('PARTYDECK_BO3_WINE', ''))
        if not runner.is_relative_to(SYSTEM_WINE) or not SYSTEM_WINE.samefile(trial):
            raise RuntimeError(tr('BO3 · Isolation du runner impossible.'))
    version = original
    patch, origin = None, 'game'
    if os.environ.get(PREFIX_TEST) == '1':
        # Refuse a silent fallback to the bind mount if the runner used a
        # different directory or the archive used a different filename.
        verify_patch(local_path(game, 'BlackOps3.exe'))
        origin = 'prefix-test'
    elif original != CHECKSUM:
        patch, origin = compatible_patch(base, player, settings['native_download'], update)
    if original != CHECKSUM and not patch:
        print(tr('BO3 · Version {p0} détectée. ezz BOIII peut proposer la version compatible 06531394.',
                 p0=f'{version:08X}'), file=sys.stderr, flush=True)
    files = packages(base, fetch=False)
    paths = {name: local_path(game, name) for name in files}
    for name, data in files.items():
        dest = paths[name]
        if not dest.is_file() or dest.stat().st_size != len(data) or dest.read_bytes() != data:
            write_bytes(dest, data)
    details = session_options(base, player, game, paths[CLIENT].name, settings, patch)
    if patch:
        version = CHECKSUM
        update('prepare')
    details += f'\n[BlackOps3.exe] original={original:08X} source={origin}'
    if trial:
        details += f'\n[Wine-Proton] {os.environ.get("PARTYDECK_BO3_TEST_VERSION", "?")} · {trial}'
    print(f"BO3 · BlackOps3.exe PE={version:08X} · {MOD_LABEL}", file=sys.stderr, flush=True)
    wine = os.environ.get('PARTYDECK_BO3_WINE', '')
    if 'wine-proton' in Path(wine).parts:
        prefix = Path(os.environ.get('PARTYDECK_BO3_PREFIX', ''))
        steam = steam_registration(prefix, wine)
        api = solo_api(player, game)
        t7 = (game/'dsound.dll').is_file() and (game/'t7patchloader.dll').is_file()
        details += f'\nWine-Proton · Steam={steam} · API={api} · T7={int(t7)}'
        print('BO3 · ' + details, file=sys.stderr, flush=True)
    command = './' + paths[CLIENT].name + ' -launch -noupdate'
    # The mod's codec requires LF, four UTF-8 lines and a final newline.
    names = settings['names']
    config = local_path(game, 'boiii_players/splitscreen_names.cfg')
    last = local_path(player, 'bo3-names.last')
    if any(names) or (last.is_file() and config.is_file() and config.read_bytes() == last.read_bytes()):
        data = ('splitscreen_names_v1\n' + '\n'.join(names) + '\n').encode()
        write_bytes(config, data)
        write_bytes(last, data)
    print(tr('BO3 · Solo et écran scindé en mode hors ligne. Dans le salon, appuyez sur A avec chaque manette invitée.'),
          file=sys.stderr, flush=True)
    # Keep the solo autorun isolated. Only an explicit one-shot SSH test
    # may disable the native plugins, without changing the saved profile.
    command += ' -splitscreen_noupdate'
    if os.environ.get('PARTYDECK_BO3_NO_PLUGINS') == '1':
        command += ' -noplugins'
    start_trace(player, version, command, details)
    return game, command


def pad_selection(pads, selected):
    """Host evdev names are not Wine's XInput slot numbers."""
    lines = [f"[PartyDeck] detected={len(pads)} selected={len(selected)}"]
    for pad in pads[:16]:
        def field(name):
            try:
                return ' '.join((pad.sysfs/name).read_text(errors='replace').split())[:64]
            except OSError:
                return '?'
        mark = '+' if pad.node in selected else '-'
        lines.append(f"{mark} {pad.node.name} {field('id/vendor')}:{field('id/product')} {field('name')}")
    return '\n'.join(lines)


def input_view(directory=Path('/dev/input')):
    """Snapshot the private device view without opening or grabbing pads."""
    try:
        nodes = sorted(p.name for p in directory.iterdir() if re.fullmatch(r'(event|js)\d+', p.name))
    except OSError as error:
        nodes = [type(error).__name__]
    flags = ('WINE_ENABLE_HIDRAW', 'PROTON_SONY_HIDRAW_XINPUT', 'SDL_JOYSTICK_HIDAPI')
    settings = ' '.join(f"{key}={os.environ.get(key, '-')[:8]}" for key in flags)
    return f"[BO3 /dev/input] {' '.join(nodes[:16]) or '-'}\n{settings}"


def start_trace(player, version, command, details=''):
    from partydeck_profiles import atomic_write
    try:
        atomic_write(local_path(player, 'logs/bo3-launch.txt'),
                     f'BlackOps3.exe PE={version:08X}\n{command}\n{details}\n{input_view()}\n')
    except (OSError, ValueError) as error:
        print(f'BO3 · bo3-launch.txt · {error}', file=sys.stderr, flush=True)


class Startup:
    """Observe BOIII only on the game's private Xwayland."""

    def __init__(self, base, started, pads=(), selected=()):
        self.base, self.started = base, started
        self.pads = pad_selection(pads, selected)
        self.windows = ''
        self.captured = False
        self.deadline = None
        self.recheck_until = 0
        self.report(None, None, 'start')

    def poll(self, state, nested_env):
        if self.captured:
            return
        now = time.monotonic()
        if self.deadline is None:
            self.deadline = now + 25
        if now < self.deadline:
            return
        self.captured = True
        previous = self.windows
        updating = False
        try:
            env = nested_env(state)
            if env:
                result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '.',
                                         'getwindowname', '%@'], env=env, timeout=1,
                                        capture_output=True, text=True, errors='replace')
                titles = result.stdout[:1024].strip()
                self.windows = '[Xwayland]\n' + titles
                # The download can outlive the first snapshot. Stop monitoring
                # once the game takes over, even if a later dialog says Error.
                updating = titles in ('PartyDeck BO3', 'BOIII Patch Installer', 'BOIII Updater')
                if not self.recheck_until:
                    self.recheck_until = now + 390
                if titles == 'Error':
                    # Wine maps this small modal but Gamescope can stay black
                    # after the progress window closes. Never send a key/click.
                    subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '^Error$',
                                    'windowraise', '%1', 'windowfocus', '%1'],
                                   env=env, timeout=1, capture_output=True)
                elif (not titles or updating) and now < self.recheck_until:
                    self.deadline = now + 5
                    self.captured = False
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.windows = f'Xwayland · {type(error).__name__}'
        if self.windows != previous or self.captured or updating:
            self.report(state.parent, None, 'running')

    def report(self, player, area, stage='end'):
        from partydeck_profiles import atomic_write
        try:
            stamp = datetime.fromtimestamp(self.started / 1e9).isoformat(timespec='seconds')
            lines = [f"BO3 · {MOD_LABEL} · {stamp} · {stage}", self.pads]
            if player:
                trace = local_path(player, 'logs/bo3-launch.txt')
                if trace.is_file() and trace.stat().st_mtime_ns >= self.started:
                    with trace.open('rb') as stream:
                        lines.append(stream.read(1024).decode('utf-8', errors='replace').strip())
            if self.windows:
                lines.append(self.windows)
            if area:
                session_logs(area, self.started, lines)
            atomic_write(local_path(self.base, 'logs/bo3-last.txt'), '\n'.join(lines) + '\n')
        except (OSError, ValueError, RuntimeError) as error:
            print(f'BO3 · bo3-last.txt · {error}', file=sys.stderr, flush=True)


def session_logs(area, started, lines):
    """Read only this session's text logs after the private mounts are gone."""
    from partydeck_storage import files, mounted_paths
    newest = {}
    mounts = mounted_paths()
    for root in (area / 'content/upper', area / 'prefixes'):
        for path, stat in files(root, mounts):
            if stat.st_mtime_ns < started:
                continue
            if path.name.lower() == 'plugins.log' and path.parent.name.lower() == 'boiii_players':
                kind = 'plugins.log'
            elif (path.match('ezz-crash-*.zip') and path.parent.name.lower() == 'minidumps'
                  and path.parent.parent.name.lower() == 'boiii'):
                kind = 'info.txt'
            else:
                continue
            if kind not in newest or stat.st_mtime_ns > newest[kind][0]:
                newest[kind] = (stat.st_mtime_ns, path)
    limit = 64 * 1024
    for kind, (_, path) in sorted(newest.items()):
        lines.append(f'[{kind}]')
        try:
            if kind == 'plugins.log':
                with path.open('rb') as stream:
                    data = stream.read(limit)
            else:
                # No crash.dmp extraction or collection of memory contents.
                with ZipFile(path) as archive, archive.open('info.txt') as stream:
                    data = stream.read(limit)
            lines.append(data.decode('utf-8', errors='replace'))
        except (BadZipFile, EOFError, KeyError, OSError, RuntimeError, ValueError, zlib.error) as error:
            lines.append(type(error).__name__)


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
    source = instrument_native(binary.read_text(), hook, ADAPTER)
    source = source.replace('    partydeck_bo2_launch=$(',
                            '    export PARTYDECK_BO3_WINE="${WINE:-}" PARTYDECK_BO3_PREFIX="${WINEPOINT:-}"\n'
                            '    partydeck_bo2_launch=$(')
    # The solo game's ENV can force its local dsound/T7 loader. Apply Wine's
    # built-in dsound after ENV, without replacing DXVK or the other overrides.
    wrapper = """
partydeck_bo3_wine() {
    if [[ ${PARTYDECK_BO3_WINE:-} == */wine-proton/* && -f dsound.dll && -f t7patchloader.dll ]]; then
        export WINEDLLOVERRIDES="${WINEDLLOVERRIDES:-};dsound=b"
    fi
    "$@"
}
"""
    source = re.sub(r'(\(cd "\$\{partydeck_bo2_cwd\}" && [^\n]*?)("\$\{WINE\}" \$\{VDESKTOP\} \$\{WINE_CMD\}\))',
                    r'\1partydeck_bo3_wine \2', source)
    source = source.replace('play_wine() {', wrapper + '\nplay_wine() {', 1)
    atomic_write(launcher, source, 0o755)
    subprocess.run(['bash', '-n', str(launcher)], check=True)
    subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--progress']:
        from partydeck_couch import bo3_progress
        bo3_progress()
        raise SystemExit(0)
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
