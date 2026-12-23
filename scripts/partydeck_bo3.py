"""Black Ops III: a single private ezz BOIII session with up to four pads."""
from collections import deque
from contextlib import ExitStack, contextmanager, suppress
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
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
# Keep both LAN modules outside the game and the original Nexus archive.
TRIO_PLUGIN = 'plugins/BO3/bo3-pd-lan-experiment.dll'
TRIO_SHA256 = '9c1b67bf776d8d2191d6c68741dd2b571ecebe60490940da42fe237571a819d9'
FLEX_SHA256 = 'de88549b0377d1fa8681c9bd5e1deac146fdd03c2bf630568384f91b96b75167'
FLEX_SIZE = 453632
NATIVE_PLUGIN = 'plugins/BO3/bo3-pd-native.dll'
NATIVE_SHA256 = '70decdb1bee571006b601f2ad16671bd71aad07c0267b2b92a477fc1b85a10f8'
NATIVE_SIZE = 30720
LAN_NOTICE = 'plugins/BO3/BO3-LAN-NOTICES.txt'
LAN_NOTICE_SHA256 = 'ca22cab5350482c0e5f19ac99fedf58f1d77ed04c2ee5f000645be382143ef3f'
MP_MENU = 'boiii/ui_scripts/zz_mplan/__init__.lua'
FILES = (PLUGIN, *(f'boiii/ui_scripts/zz_{name}/__init__.lua' for name in
                   ('table_insert', 'splitscreen', 'mplan', 'splitscreen_roster', 'splitscreen_settings')))
BUNDLED = 'plugins/BO3/BO3-Local-Splitscreen-2.8.0.zip'
BUNDLED_SHA256 = 'db7fc37e564332c3e7b55bcbe23d93c2b7cb7db0c03cd501e873e45a30dd1376'
CHECKSUM = 0x06531394
# ezz 3.1.0, src/client/main.cpp. Game data stays local to the owner.
PATCH_FILE = 'bo3/BlackOps3.exe'
PATCH_SIZE = 106059256
PATCH_SHA256 = '51ca63bbc660e0826943c60da67606f6bcb4b3b519528b5e0548c68c9423a323'
PATCH_URLS = ('https://archive.org/download/black-ops-3_20260926/BlackOps3.exe',
              'https://archive.org/download/black-ops-3_20260927/BlackOps3.exe')
DISPLAY_SCRIPT = 'plugins/BO3/partydeck_display.lua'
ORIENTATIONS = {'keep': 'Réglage du jeu', 'horizontal': 'Horizontal', 'vertical': 'Vertical'}
VIEWS = {'keep': 'Réglage du jeu', 'fill': 'Plein écran', 'bars': 'Bandes noires'}
OFFLINE_SCRIPT = 'plugins/BO3/partydeck_offline/__init__.lua'
JOIN_SCRIPT = 'plugins/BO3/partydeck_join.lua'
MATCH_SCRIPT = 'plugins/BO3/partydeck_match.lua'
PARTY_SCRIPT = 'plugins/BO3/partydeck_party.lua'
LOBBY_SCRIPT = 'plugins/BO3/partydeck_lobby.lua'
GUEST_LOBBY_SCRIPT = 'plugins/BO3/partydeck_guest_lobby.lua'
JOIN_ENV = 'PARTYDECK_BO3_GUEST'
PAIR_ENV = 'PARTYDECK_BO3_NATIVE_PAIR'
PORT = 27017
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
    return dict(language='keep', offline=False, lan_offline=True, orientation='keep', view='keep',
                native_download=True, names=[''] * 4)


def offline_enabled(options, network):
    """Keep local launches independent of the two-PC startup preference."""
    return options.get('lan_offline', True) if network else options.get('offline', False)


def validate(options):
    if options is None:
        return defaults()
    if (not isinstance(options, dict)
            or options.get('language', 'keep') not in tuple(LANGUAGES)
            or options.get('orientation', 'keep') not in tuple(ORIENTATIONS)
            or options.get('view', 'keep') not in tuple(VIEWS)
            or type(options.get('native_download', True)) is not bool
            or type(options.get('lan_offline', True)) is not bool
            or type(options.get('offline', False)) is not bool):
        raise ValueError(tr('Réglages de Black Ops III invalides.'))
    names = options.get('names', [''] * 4)
    if (not isinstance(names, list) or len(names) != 4 or
            any(not isinstance(n, str) or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029";\\]', n)
                or len(n.encode()) > 31 for n in names)):
        raise ValueError(tr('BO3 · Nom invalide (31 octets UTF-8 maximum, sans guillemets, point-virgule ni barre inverse).'))
    return dict(names=names.copy(), native_download=options.get('native_download', True),
                lan_offline=options.get('lan_offline', True),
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


def install_lan_plugins(base, staging=None):
    """Stage verified LAN files at install time, or repair them before LAN isolation."""
    from partydeck_dependencies import BO3_LAN, ensure
    expected = ((TRIO_PLUGIN, FLEX_SIZE, FLEX_SHA256),
                (NATIVE_PLUGIN, NATIVE_SIZE, NATIVE_SHA256),
                (LAN_NOTICE, 6176, LAN_NOTICE_SHA256))
    missing = {}
    for relative, size, digest in expected:
        path = local_path(base, relative)
        if path.is_file() and path.stat().st_size == size and file_sha256(path) == digest:
            continue
        missing[relative] = path if staging is None else local_path(staging, relative)
    if not missing:
        return
    try:
        archive = ensure(base, BO3_LAN)
    except OSError as error:
        # A mirror outage must not block other games or remove a working plugin.
        print(tr('BO3 · Installation des modules LAN différée ({p0}).', p0=error), file=sys.stderr)
        return
    payload = {}
    with ZipFile(archive) as package:
        for relative, size, digest in expected:
            name = Path(relative).name
            if package.namelist().count(name) != 1 or package.getinfo(name).file_size != size:
                raise ValueError(tr('Archive invalide : {p0}', p0=name))
            data = package.read(name)
            if sha256(data).hexdigest() != digest:
                raise ValueError(tr('Archive invalide : {p0}', p0=name))
            payload[relative] = data
    for relative, path in missing.items():
        write_bytes(path, payload[relative])


def provision(base, *, link=None):
    try:
        packages(base, fetch=True)
        if link and link.total == 4 and (len(link.slots) == 2 or (link.host and len(link.slots) == 3)):
            install_lan_plugins(base)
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


def file_sha256(path):
    digest = sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def verify_patch(path, *, label=None):
    if (path.is_file() and path.stat().st_size == PATCH_SIZE and checksum(path) == CHECKSUM
            and file_sha256(path) == PATCH_SHA256):
        return
    raise ValueError(tr('BO3 · Copie incompatible ou incomplète de BlackOps3.exe ({p0}).', p0=label or path))


@contextmanager
def progress_screen(enabled):
    """Keep SDL and its output separate from batocera-wine's two-line protocol."""
    child = None

    def update(stage, source=0, path=None):
        nonlocal child
        # A compatible game EXE can still need the Valve component on first use.
        if child is None and (enabled or stage == 'steam_download') and os.environ.get('DISPLAY'):
            try:
                child = subprocess.Popen([sys.executable, __file__, '--progress'], stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, bufsize=0,
                                         env=dict(os.environ, SDL_VIDEODRIVER='x11', PYGAME_HIDE_SUPPORT_PROMPT='1'))
            except OSError as error:
                print(f'BO3 · UI · {error}', file=sys.stderr)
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


def curl_download(url, destination, size, seconds):
    return subprocess.run(['curl', '-q', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
                           '--connect-timeout', '10', '--max-time', str(seconds), '--max-filesize', str(size),
                           '--output', str(destination), url], capture_output=True, timeout=seconds + 5)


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
                result = curl_download(url, temp, PATCH_SIZE, 180)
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
# Thomson67/partydeck-dependencies @ 9aa0cdaf, externes/BO3-Steam-legacycompat-1792618285.json.
# Ship the manifest only. Keep the upstream-only package out of portable packs.
STEAM_MANIFEST_SHA256 = '4b5b235a67eb312035b17d750f74978ac0d339b8813df79c46caad02e21a982a'
STEAM_MEMBER = 'legacycompat/SteamService.exe'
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
    with private_game_file(player, current) as stream:
        stream.write(data)
    return 'steam_api64_o.dll (session)'


def steam_components(homes, wine, base=None):
    """Only the selected Wine build and the user's own Steam Linux files."""
    for home in homes:
        # Valve's Proton maps Steam Linux's legacycompat/SteamService.exe to steam.exe.
        if not (home/'legacycompat').is_symlink():
            yield 'legacycompat', home/STEAM_MEMBER
    binary = Path(wine)
    folder = binary.parent
    if folder.name.endswith('-unix') and folder.parent.name == 'wine':
        folder = folder.parent.parent
    if (binary.is_absolute() and binary.name in ('wine', 'wine64')
            and folder.name in ('bin', 'lib', 'lib32', 'lib64')):
        root = folder.parent.resolve()
        for lib, arch in (('lib64', 'x86_64'), ('lib', 'x86_64'), ('lib', 'i386')):
            service = root/lib/'wine'/f'{arch}-windows/steam.exe'
            # Allow lib64 -> lib within this runner, never a link into another build.
            try:
                if service.resolve().is_relative_to(root):
                    yield 'Proton', service
            except (OSError, RuntimeError):
                continue
    if base is not None:
        # Optional user-provided copy. Never search game directories or other prefixes.
        yield 'local legacycompat', local_path(base, 'bo3/' + STEAM_MEMBER)


@lru_cache(maxsize=1)
def steam_manifest():
    """Load the pinned local manifest only when the Steam fallback is needed."""
    try:
        raw = Path(__file__).with_name('partydeck-bo3-steam.json').read_bytes()
    except OSError:
        raw = b''
    if sha256(raw).hexdigest() != STEAM_MANIFEST_SHA256:
        raise RuntimeError(tr('BO3 · Manifeste Steam absent ou altéré. Réinstallez PartyDeck.'))
    return json.loads(raw)


def valve_component(player, update):
    """Keep only Valve's verified legacycompat file in the private seat."""
    manifest = steam_manifest()
    asset = manifest['package']
    service = manifest['files'][STEAM_MEMBER]
    cache = local_path(player, 'bo3/' + STEAM_MEMBER)
    if cache.is_file() and cache.stat().st_size == service['size']:
        data = cache.read_bytes()
        if sha256(data).hexdigest() == service['sha256']:
            return 'Valve cache', data
    cache.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    for index, url in enumerate(asset['urls'], 1):
        with tempfile.TemporaryDirectory(dir=cache.parent) as work:
            package = Path(work) / 'steam.zip'
            update('steam_download', index, package)
            print(f"BO3 · Valve · {asset['name']} ({index}/{len(asset['urls'])})", file=sys.stderr, flush=True)
            try:
                result = curl_download(url, package, asset['size'], 120)
                if result.returncode:
                    errors.append(f'curl {result.returncode}')
                    continue
                update('steam_verify', index)
                if (not package.is_file() or package.stat().st_size != asset['size']
                        or file_sha256(package) != asset['sha256']):
                    errors.append('ZIP / SHA-256')
                    continue
                with ZipFile(package) as archive:
                    if (archive.namelist().count(STEAM_MEMBER) != 1
                            or archive.getinfo(STEAM_MEMBER).file_size != service['size']):
                        errors.append(STEAM_MEMBER)
                        continue
                    data = archive.read(STEAM_MEMBER)
                if len(data) != service['size'] or sha256(data).hexdigest() != service['sha256']:
                    errors.append('SteamService.exe / SHA-256')
                    continue
            except (subprocess.TimeoutExpired, BadZipFile, EOFError, zlib.error) as error:
                errors.append(type(error).__name__)
                continue
            write_bytes(cache, data)
            return 'Valve', data
    raise RuntimeError(tr('BO3 · Téléchargement du composant Steam impossible ({p0}). Vérifiez la connexion et relancez le jeu.',
                          p0=', '.join(errors)))


def steam_registration(prefix, wine, homes=STEAM_HOMES, *, base=None, fallback=None):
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
            for label, service in steam_components(homes, wine, base):
                if not service.is_file() or service.is_symlink() or not 0 < service.stat().st_size < 32 << 20:
                    continue
                data = service.read_bytes()
                offset = int.from_bytes(data[60:64], 'little')
                if (not data.startswith(b'MZ') or not 64 <= offset <= len(data) - 24
                        or data[offset:offset+4] != b'PE\0\0'
                        or data[offset+4:offset+6] not in (b'\x4c\x01', b'\x64\x86')):
                    continue
                break
            else:
                if fallback is None:
                    return 'steam.exe missing'
                label, data = fallback()
            name = STEAM_DIR
            exe = local_path(prefix, 'drive_c/' + name + '/steam.exe')
            if exe.exists():
                return 'empty Steam executable'
            write_bytes(exe, data)
            origin = ' (' + label + ')'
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


def mount_folder(game, relative, source):
    target = local_path(game, relative)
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
    mount_folder(game, 'boiii/ui_scripts/partydeck_display', source)


def lan_guest():
    # BO3 runs one local j1 instance on each PC, regardless of controller count.
    return os.environ.get('PARTYDECK_TWO_PC') == '1' and os.environ.get(JOIN_ENV) == '1'


def native_pair():
    return (os.environ.get(PAIR_ENV) == '1' and os.environ.get('PARTYDECK_TWO_PC') == '1'
            and os.environ.get(JOIN_ENV) in ('host', '1'))


def native_plugin(base):
    source = local_path(base, NATIVE_PLUGIN)
    if source.is_file() and source.stat().st_size == NATIVE_SIZE:
        data = source.read_bytes()
        if sha256(data).hexdigest() == NATIVE_SHA256:
            return data
    return None


def native_pair_view(player, game, remounted, plugin=None):
    """Hide the four-seat extension from BOIII even after an earlier local session."""
    from partydeck_managed_mods import activate, private_directory
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player):
        raise ValueError(tr('BO3 · Dossier hors de la vue privée du jeu.'))
    # Keep BOIII's own split-screen join handler, the offline MP menu and
    # unrelated mods. Never remove anything from the game or its prefix.
    scripts = {Path(path).parent.name for path in FILES if path not in (PLUGIN, MP_MENU)}
    for folder, excluded in (('plugins', {Path(PLUGIN).name}), ('ui_scripts', scripts)):
        target = local_path(game, 'boiii/' + folder)
        if not target.is_dir():
            continue
        omit = {entry.name for entry in target.iterdir() if entry.name.casefold() in excluded}
        route = folder == 'plugins' and plugin is not None
        if route:
            omit.update(entry.name for entry in target.iterdir()
                        if entry.name.casefold() == Path(NATIVE_PLUGIN).name)
        if omit or route:
            view = private_directory(player, 'bo3-' + folder, target, omit)
            if route:
                with (view / Path(NATIVE_PLUGIN).name).open('xb') as output:
                    output.write(plugin)
                print('PD-BO3 native pair verified', file=sys.stderr, flush=True)
            activate(view, target)
            remounted.add(target)


def lobby_return_view(data, helper):
    """Patch the trio's private ezz view. Keep the back-only fix on older layouts."""
    header = b'LobbyVM.GoBack = function(params)'
    dispatch = b'backProcessFunc(controller, currentTarget, backTarget, withParty)'
    if (b'\0' in data or b'pdBack(' in data or data.count(header) != 1
            or data.count(dispatch) != 1 or b'require("lua.Lobby.Process.LobbyProcessNavigate")' not in data):
        return None
    body = data.split(header, 1)[1].split(b'\nend', 1)[0]
    if dispatch not in body or b'Lobby.Process.GetBackFunc(currentTarget)' not in body:
        return None
    data = data.replace(dispatch, b'pdBack(backProcessFunc, controller, currentTarget, backTarget, withParty)')
    match = b'LobbyVM.OnMatchEnd = function(matchData)'
    forward = b'LobbyVM.GoForward = function(params)'
    create = b'local forwardProcess = forwardFunc(controller, currentTarget, nextTarget)'
    if (all(data.count(key) == 1 for key in (match, forward, create))
            and data.index(match) < data.index(forward) < data.index(header)
            and b'pdForward(' not in data and b'pdMatchEnd(' not in data):
        body = data.split(forward, 1)[1].split(b'\nend', 1)[0]
        before, _, after = body.partition(create)
        if (b'Lobby.Process.GetForwardFunc(currentTarget, nextTarget)' in before
                and b'local disbandParty = params.disbandParty' in before
                and b'disbandParty == true' in after):
            return data.replace(match, helper + b'\n' + match + b'\n  pdMatchEnd(matchData)').replace(
                create, create + b'\n  pdForward(forwardProcess, controller, currentTarget, nextTarget, disbandParty)')
    return data.replace(header, helper + b'\n' + header)


def campaign_lobby_view(data):
    """Choose a representable game mode before BOIII creates the LAN story lobby."""
    header = b'LobbyVM.LobbySettings = function(params)'
    setter = b'Engine.TEMPGameModeSetMode(target.eGameModes)'
    if b'\0' in data or data.count(header) != 1 or data.count(setter) != 1:
        return None
    body = data.split(header, 1)[1].split(b'\nend', 1)[0]
    before = body.partition(setter)[0]
    if (setter not in body or b'local isDevMap = params.isDevMap' not in before
            or b'local target = params.toTarget' not in before
            or b'Engine.SetLobbyMode(target.lobbyType, target.lobbyMode)' not in before):
        return None
    # In v3.1.0, GAME rejects the signed representation of MODE_GAME_INVALID
    # (low byte 0xf8). Keep the CP target, reset and UI handling unchanged.
    return data.replace(setter, b'''local pdMode = target.eGameModes
    local story = LobbyData.UITargets.UI_CPLOBBYLANGAME
    if story and target.id == story.id and not isDevMap
      and target.networkMode == Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
      and target.mainMode == Enum.LobbyMainMode.LOBBY_MAINMODE_CP
      and pdMode == Enum.eGameModes.MODE_GAME_INVALID
      and Enum.eGameModes.MODE_GAME_MATCHMAKING_MANUAL then
      pdMode = Enum.eGameModes.MODE_GAME_MATCHMAKING_MANUAL
      if print then print("PD-BO3 LobbyVM CP LAN manual") end
    end
    Engine.TEMPGameModeSetMode(pdMode)''')


def guest_lobby_view(data, helper, *, story):
    """Keep campaign setup independent of the native guest's ZM/MP exit."""
    campaign = campaign_lobby_view(data) if story else None
    header = b'LobbyVM.LobbyClientLeftEvent = function(event)'
    if (not helper or b'\0' in data or data.count(header) != 1
            or data.count(b'LobbyVM.OnComErrorCleanup = function(comErrorData)') != 1
            or b'PD native guest' in data):
        return campaign
    view = campaign or data
    # Keep BOIII's migration/recovery checks, queue, sound and notification.
    # Change only the action for a lost GAME host, never a PRIVATE host.
    lost = b'LobbyVM.LobbyHostLeftNoMigration = function(lobbyData)'
    queue = b'Lobby.ProcessQueue.AddToQueue("HostLeftNoMigrationGame", Lobby.Process.Recover(controller))'
    if view.count(lost) == view.count(queue) == 1 and queue in view.split(lost)[1].split(b'\nend', 1)[0]:
        view = view.replace(queue, queue.replace(b'Lobby.Process.Recover(controller)',
            b'pdGuestLeave(lobbyData) or Lobby.Process.Recover(controller)'))
    return b'local pdGuestLeave\n' + view + b'\n' + helper


def mount_lobby_views(player, game, transform):
    """ezz resolves LocalAppData/data before game/boiii. Never edit either copy."""
    from partydeck_umu import private_game_file
    roots = [(game, 'boiii')]
    prefix = Path(os.environ.get('PARTYDECK_BO3_PREFIX', ''))
    if prefix.is_absolute():
        with suppress(OSError, ValueError):
            users = local_path(prefix, 'drive_c/users')
            for user in users.iterdir():
                if not user.is_symlink() and user.is_dir():
                    roots.append((user, 'AppData/Local/boiii/data'))
    mounted = 0
    for root, relative in roots:
        try:
            path = local_path(root, relative + '/lua/lobby/lobby.lua')
            if not path.is_file() or path.stat().st_size > 1024 * 1024:
                continue
            view = transform(path.read_bytes())
            if view is None:
                continue
            with private_game_file(player, path) as output:
                output.write(view)
            mounted += 1
        except (OSError, ValueError, subprocess.CalledProcessError):
            continue
    print(f'PD-BO3 LobbyVM private views={mounted}', file=sys.stderr, flush=True)


def mount_trio_lobby(base, player, game, *, park=False, pair=False, both=False):
    def transform(data):
        helper = local_path(base, LOBBY_SCRIPT).read_bytes()
        if park:
            helper = b'local pdParkTrial = true\n' + helper
        if both:
            helper = b'local pdBothTrial = true\n' + helper
        elif pair:
            helper = b'local pdPairTrial = true\n' + helper
        return lobby_return_view(data, helper)
    mount_lobby_views(player, game, transform)


def trio_plugin(base):
    source = local_path(base, TRIO_PLUGIN)
    if not source.is_file() or source.stat().st_size not in (450048, FLEX_SIZE):
        return None
    data = source.read_bytes()
    if (len(data), sha256(data).hexdigest()) in ((450048, TRIO_SHA256), (FLEX_SIZE, FLEX_SHA256)):
        return data
    return None


def session_options(base, player, game, executable, settings, patch=None):
    from partydeck_umu import private_game_file, remember_game_mounts
    network = os.environ.get('PARTYDECK_TWO_PC') == '1'
    language, offline = settings['language'], offline_enabled(settings, network)
    orientation, view = settings['orientation'], settings['view']
    display = orientation != 'keep' or view != 'keep'
    guest = lan_guest()
    host = network and os.environ.get(JOIN_ENV) == 'host'
    if patch or offline or language != 'keep' or display or guest or host:
        with remember_game_mounts(game, player, executable) as remounted:
            if native_pair():
                source = join_directory(player, os.environ.get('PARTYDECK_SESSION_TOKEN', ''))
                plugin = native_plugin(base) if (source/'native-pair').is_file() else None
                native_pair_view(player, game, remounted, plugin)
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
                mount_folder(game, 'boiii/ui_scripts/partydeck_offline', script.parent)
            if display:
                apply_display(base, player, game, orientation, view)
            if guest or host:
                source = join_directory(player, os.environ.get('PARTYDECK_SESSION_TOKEN', ''))
                script = local_path(source, 'ui/__init__.lua')
                if not script.is_file():
                    raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=script))
                folder = 'partydeck_join' if guest else 'partydeck_match'
                mount_folder(game, 'boiii/ui_scripts/' + folder, source/'ui')
                story = (source/'campaign-pair').is_file()
                if native_pair() and guest and (story or (source/'native-pair').is_file()):
                    path = local_path(base, GUEST_LOBBY_SCRIPT)
                    helper = path.read_bytes() if path.is_file() else None
                    mount_lobby_views(player, game, lambda data: guest_lobby_view(data, helper, story=story))
                elif native_pair() and story:
                    mount_lobby_views(player, game, campaign_lobby_view)
                if host and (source/'trio-host').is_file():
                    trial = (source/'trio-host').read_bytes()
                    both = trial == b'lan23\n'
                    if both or trial == b'lan3\n':
                        plugin = trio_plugin(base)
                        expected = FLEX_SHA256 if both else TRIO_SHA256
                        if not plugin or native_pair() or sha256(plugin).hexdigest() != expected:
                            raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=TRIO_PLUGIN))
                        target = local_path(game, PLUGIN)
                        with private_game_file(player, target) as output:
                            output.write(plugin)
                            output.flush()
                        remounted.add(target)
                        print('PD-BO3 LAN trio DLL ' + expected, file=sys.stderr, flush=True)
                    mount_trio_lobby(base, player, game, park=both or trial in (b'park\n', b'lan3\n'),
                                     pair=trial == b'pair\n', both=both)


def prepare(base, player, directory, root, options):
    """Runs after Batocera has mounted its private Wine, PC or squashfs view."""
    settings = validate(options)
    game = game_directory(player, directory, root)
    original = checksum(local_path(game, 'BlackOps3.exe'))
    with progress_screen(original != CHECKSUM and settings['native_download']) as update:
        return prepare_launch(base, player, game, settings, original, update)


def prepare_launch(base, player, game, settings, original, update):
    version = original
    patch = None
    if original != CHECKSUM:
        patch, _ = compatible_patch(base, player, settings['native_download'], update)
    if original != CHECKSUM and not patch:
        print(tr('BO3 · Version {p0} détectée. ezz BOIII peut proposer la version compatible 06531394.',
                 p0=f'{version:08X}'), file=sys.stderr, flush=True)
    files = packages(base, fetch=False)
    native = native_pair()
    if native:
        files = {name: files[name] for name in (CLIENT, MP_MENU)}
    paths = {name: local_path(game, name) for name in files}
    for name, data in files.items():
        dest = paths[name]
        if not dest.is_file() or dest.stat().st_size != len(data) or dest.read_bytes() != data:
            write_bytes(dest, data)
    session_options(base, player, game, paths[CLIENT].name, settings, patch)
    if patch:
        version = CHECKSUM
        update('prepare')
    wine = os.environ.get('PARTYDECK_BO3_WINE', '')
    if wine:
        prefix = Path(os.environ.get('PARTYDECK_BO3_PREFIX', ''))
        steam = steam_registration(prefix, wine, base=base, fallback=lambda: valve_component(player, update))
        # Keep the existing behaviour when Wine owns an unfamiliar prefix or path.
        if not steam.startswith('registered') and steam not in ('custom InstallPath', 'unknown InstallPath', 'not probed'):
            raise RuntimeError(tr('BO3 · Préparation du composant Steam impossible dans la bottle de J1 ({p0}).',
                                  p0=steam))
        solo_api(player, game)
    command = './' + paths[CLIENT].name + ' -launch -noupdate'
    if native:
        print(tr('BO3 · LAN · Mode natif de BOIII sur ce PC (une ou deux manettes).'),
              file=sys.stderr, flush=True)
    else:
        command += ' -splitscreen_noupdate'
        apply_names(player, game, settings['names'])
    if lan_guest():
        # Two copies of the same Wine prefix can carry the same player identity.
        # Let BOIII manage its own alternate identities for the guest controllers.
        command += ' -alias'
    print(tr('BO3 · Solo et écran scindé en mode hors ligne. Dans le salon, appuyez sur A avec chaque manette invitée.'),
          file=sys.stderr, flush=True)
    if version == CHECKSUM:
        update('launch')
    return game, command


def apply_names(player, game, names):
    # The mod's codec requires LF, four UTF-8 lines and a final newline.
    config = local_path(game, 'boiii_players/splitscreen_names.cfg')
    last = local_path(player, 'bo3-names.last')
    if any(names) or (last.is_file() and config.is_file() and config.read_bytes() == last.read_bytes()):
        data = ('splitscreen_names_v1\n' + '\n'.join(names) + '\n').encode()
        write_bytes(config, data)
        write_bytes(last, data)


def join_directory(player, token):
    if not re.fullmatch('[a-f0-9]{32}', token):
        raise ValueError(tr('Réglages LAN invalides.'))
    # Outside the writable j1 bind. Only the launcher prepares this UI.
    return local_path(player.parent, 'bo3-join-' + token)


def info_response(packet, challenge):
    header = b'\xff\xff\xff\xffinfoResponse\n\\'
    if not challenge or not packet.startswith(header):
        return None
    fields = packet[len(header):].rstrip(b'\0').split(b'\\')
    if len(fields) % 2:
        return None
    info = dict(zip(fields[::2], fields[1::2]))
    if (len(info) * 2 != len(fields) or info.get(b'challenge') != challenge
            or info.get(b'gamename') != b'T7'):
        return None
    return info


def primary_id(info):
    value = info.get(b'xuid', b'')
    return int(value, 16) if re.fullmatch(rb'[0-9a-fA-F]{1,16}', value) else 0


PLAYMODES = {b'0': b'zm', b'1': b'mp', b'2': b'cp'}
LOCAL_MODES = {'zombies': b'zm', 'multiplayer': b'mp'}
MENU_PHASES = ('menu', 'group', 'partial', 'local', *LOCAL_MODES)


def player_count(info):
    clients, bots = info.get(b'clients', b''), info.get(b'bots', b'')
    if not all(n.isdigit() and len(n) <= 2 for n in (clients, bots)):
        return None
    humans = int(clients) - int(bots)
    return humans if humans >= 0 else None


def human_players(info):
    return player_count(info) or 0


def lobby_mode(info):
    # ezz 3.1 advertises "party" before a match, even for the Zombies
    # game lobby. A frontend without this flag rejects direct connections.
    if (info.get(b'mapname') == b'core_frontend' and info.get(b'lobby') == b'party'
            and info.get(b'gametype') and info.get(b'dedicated', b'0') == b'0'):
        return PLAYMODES.get(info.get(b'playmode'), b'')
    return b''


def match_map(info, host_seats):
    """Return a playable map name, empty bytes for a confirmed stop, or None if inconclusive."""
    if not info:
        return None
    # Only a positive report that the host left the map ends a match. Missing
    # packets, incomplete rosters and loading screens suspend the offer instead.
    name = info.get(b'mapname', b'')
    if info.get(b'sv_running') == b'0' or name == b'core_frontend':
        return b''
    gametype = info.get(b'gametype', b'').strip().lower()
    if info.get(b'sv_running') != b'1' or not gametype:
        return None
    # During a mode transition the map can change before the mode.
    # A client following that combination asks for gametypes/frontend.gsc.
    if name.startswith((b'zm_', b'mp_')) and gametype in (b'frontend', b'core_frontend'):
        return None
    if human_players(info) < host_seats:
        return None
    return name if re.fullmatch(rb'(mp|zm|cp)_[a-zA-Z0-9_]+', name) else None


def watch_command(paths, *, once=True):
    """Watch reads of a single attempt or a session's private UI directory."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        raise OSError(ctypes.get_errno(), 'inotify_init1')
    mask = ctypes.c_uint32(0x80000001 if once else 1)  # IN_ACCESS, optional IN_ONESHOT
    for path in paths:
        if libc.inotify_add_watch(fd, os.fsencode(path), mask) < 0:
            error = ctypes.get_errno()
            os.close(fd)
            raise OSError(error, 'inotify_add_watch')
    return fd


class PadTrace:
    """Observe A/B on the assigned gamepads, never a keyboard or gameplay."""

    event = struct.Struct('@llHHi')

    def __init__(self, offset):
        self.offset = offset
        self.direct = {}
        self.events = deque(maxlen=64)
        self.start = time.monotonic()
        self.menu = False

    def button(self, index):
        # Called from the relay thread, after writing to uinput. No printing,
        # device operations or waiting on the input path.
        def record(code, value):
            if value not in (0, 1):
                return
            if code is None:
                action = 'reconnected' if value else 'disconnected'
            elif self.menu and code in (304, 305):  # BTN_SOUTH / BTN_EAST
                action = ('A' if code == 304 else 'B') + (' down' if value else ' up')
            else:
                return
            self.events.append((int((time.monotonic()-self.start)*1000), index, action))
        return record

    def route(self, index, node, relayed, cleanup):
        route = 'relay' if relayed else 'direct'
        if not relayed:
            # A second, read-only evdev descriptor. Never grab the device.
            try:
                fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                cleanup.callback(os.close, fd)
                self.direct[fd] = self.button(index)
            except OSError:
                route = 'unavailable'
        print(f'PD-BO3 input J{self.offset+index+1} slot={index} route={route}', flush=True)

    def drain(self, phase):
        in_menu = phase in MENU_PHASES
        for fd, record in tuple(self.direct.items()):
            try:
                for _ in range(4):
                    data = os.read(fd, self.event.size * 128)
                    if not data or len(data) % self.event.size:
                        raise OSError('incomplete input stream')
                    if self.menu and in_menu:
                        for _, _, kind, code, value in self.event.iter_unpack(data):
                            if kind == 1 and code in (304, 305):
                                record(code, value)
            except BlockingIOError:
                pass
            except OSError:
                record(None, 0)
                del self.direct[fd]
        self.menu = in_menu
        for _ in range(len(self.events)):
            ms, index, action = self.events.popleft()
            print(f'PD-BO3 input +{ms}ms J{self.offset+index+1} slot={index} {action}', flush=True)


# Only stock story intros. The local UI and the host must name the same
# movie. Never pass a path, URL or option received from the LAN to a player.
CAMPAIGN_MOVIES = (
    'aquifiers', 'biodome', 'blackstation', 'infection', 'lotus3', 'lotustowers',
    'newworld', 'prologue', 'ramsesstation', 'sgen', 'vengeance', 'zurich',
)


def prologue_tracks(game):
    """Match the named, unmodified streams in the local BO3 v15 banks."""
    with local_path(game, 'localization.txt').open('rb') as f:
        token = re.match(rb'\A(?:\xef\xbb\xbf)?[ \t]*(?:language[ \t]*=[ \t]*)?([a-z]+)[ \t]*\r?\n',
                         f.read(128), re.I)
    if not token:
        return
    lang = PACKS.get(token[1].decode('ascii').lower(), ('',))[0]
    if not lang:
        return
    tracks = []
    for zone, stems, channels in (
        ('all', (r'bik\cp_prologue\prologue_load_lr', r'bik\cp_prologue\prologue_load_sur'), 2),
        (lang, (rf'{lang}\load\cp\prologue\prologue_load_c_all',), 1),
    ):
        bank = local_path(game, f'zone/snd/{zone}/core_post_gfx.{zone}.sabs')
        with bank.open('rb') as f:
            length = os.fstat(f.fileno()).st_size
            header = f.read(48)
            if len(header) != 48 or not header.startswith(b'2UX#'):
                return
            version, stride, count, size, index = struct.unpack_from('<II8xI8xQQ', header, 4)
            names = length - count * 128
            if (version != 15 or stride != 36 or not 1 <= count <= 4096 or length != size
                    or not 2048 <= index <= names - count * stride):
                return
            f.seek(names)
            table = f.read(count * 128)
            for stem in stems:
                pattern = re.escape(stem.encode()) + rb'\.SN\d{1,3}\.pc\.snd'
                matches = [i for i in range(count) if re.fullmatch(
                    pattern, table[128*i:128*i+128].split(b'\0', 1)[0], re.I)]
                if len(matches) != 1:
                    return
                f.seek(index + matches[0] * stride)
                entry = f.read(stride)
                if len(entry) != stride:
                    return
                size, samples, offset = struct.unpack_from('<II4xQ', entry, 4)
                if not (42 <= size <= 16*1024*1024 and 2048 <= offset <= index - size
                        and 89*48000 <= samples <= 95*48000):
                    return
                f.seek(offset)
                info = f.read(42)
                if len(info) != 42 or not info.startswith(b'fLaC') or info[4] & 127:
                    return
                audio = int.from_bytes(info[18:26], 'big')
                if (audio >> 44 != 48000 or (audio >> 41 & 7) + 1 != channels
                        or audio & ((1 << 36) - 1) != samples):
                    return
                tracks.append((bank, offset, size))
    return tracks


def prologue_files(tracks, stack):
    fds = []
    for path, offset, size in tracks:
        fd = os.memfd_create('bo3-intro')
        stack.callback(os.close, fd)
        with path.open('rb') as f:
            while size:
                copied = os.sendfile(fd, f.fileno(), offset, size)
                if not copied:
                    raise OSError('short intro')
                offset += copied
                size -= copied
        os.lseek(fd, 0, os.SEEK_SET)
        fds.append(fd)
    return fds


class CampaignMovie:
    """Keep the original picture on the guest when BO3 drops its loading UI."""

    def __init__(self, ui, cleanup):
        self.ui = ui
        self.process = None
        self.sound = None
        self.tracks = ()
        self.files = ExitStack()
        self.started = None
        self.attempted = False
        cleanup.callback(self.close)

    def source(self, movie):
        # The game mount belongs to the Wine session. Match the private
        # UI file by inode, even if Wine renames the main thread.
        script = self.ui/'__init__.lua'
        for pid in Path('/proc').glob('[0-9]*'):
            with suppress(OSError, ValueError):
                game = pid/'cwd'
                if not (game/'boiii/ui_scripts/partydeck_join/__init__.lua').samefile(script):
                    continue
                video = local_path(game, f'video/cp_{movie}_load_loadingmovie.mkv')
                if video.is_file():
                    return video

    def prepare_sound(self, video):
        # Load the three bounded streams into anonymous RAM while BO3
        # still plays the intro. Never write media into the game or saves.
        if not hasattr(os, 'memfd_create') or not hasattr(os, 'sendfile'):
            return
        try:
            tracks = prologue_tracks(video.parent.parent)
            if tracks:
                self.tracks = prologue_files(tracks, self.files)
        except (OSError, ValueError):
            self.files.close()
            print('PD-BO3 cp sound unavailable', flush=True)

    def play_sound(self):
        # The guest loses BO3's own sound at its first mission snapshot.
        fds, self.tracks = self.tracks, ()
        with self.files:
            position = time.monotonic() - self.video_start
            if position >= 89 or self.process.poll() is not None:
                return
            mix = ('[aid1]aformat=channel_layouts=stereo[l];[aid2]aformat=channel_layouts=stereo[s];'
                   '[aid3]pan=stereo|c0=c0|c1=c0[c];'
                   "[l][s][c]amix=inputs=3:weights='1 0.5 0.85':normalize=0,volume=0.08[ao]")
            args = ['mpv', '--no-config', '--load-scripts=no', '--no-resume-playback',
                    '--no-input-default-bindings', '--no-input-gamepad', '--no-input-media-keys',
                    '--no-input-terminal', '--no-video', '--audio-display=no', '--quiet',
                    '--no-msg-color', '--audio-client-name=PartyDeck-BO3', '--sub-auto=no',
                    f'--start={position:.3f}', '--lavfi-complex=' + mix,
                    *[f'--audio-file=fd://{fd}' for fd in fds[1:]], '--', f'fd://{fds[0]}']
            self.sound = subprocess.Popen(args, pass_fds=fds, stdin=subprocess.DEVNULL)
            print(f'PD-BO3 cp sound start={position:.3f}', flush=True)

    @staticmethod
    def stop_player(player, kind):
        if player is None:
            return
        if player.poll() is None:
            player.terminate()
            try:
                player.wait(timeout=0.4)
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait()
        print(f'PD-BO3 cp {kind} exit={player.returncode}', flush=True)

    def close(self):
        self.tracks = ()
        self.files.close()
        self.stop_player(self.sound, 'sound')
        self.sound = None
        self.stop_player(self.process, 'movie')
        self.process = None

    def poll(self, local, movie, remote, origin, advertised, now):
        if local not in ('loading', 'live'):
            self.close()
            self.started = None
            self.attempted = False
            return
        if self.started is None and local == 'loading':
            self.started = now
        together = remote == 'loading' and origin == 'group'
        if self.process is not None:
            if not together or self.process.poll() is not None or now - self.started > 240:
                self.close()
            elif self.tracks and local == 'live':
                try:
                    self.play_sound()
                except (OSError, ValueError):
                    print('PD-BO3 cp sound unavailable', flush=True)
            return
        if (self.attempted or local != 'loading' or not together
                or movie not in CAMPAIGN_MOVIES or advertised != movie or now - self.started > 5):
            return
        self.attempted = True
        if not re.fullmatch(r':[0-9]+(?:\.0)?', os.environ.get('DISPLAY', '')):
            return
        video = self.source(movie)
        if video is None:
            return
        # mpv runs alongside the game, only for the unvoiced MKV. Keep
        # BO3 in control of sound, controllers and skipping the intro.
        args = ['mpv', '--no-config', '--load-scripts=no', '--no-resume-playback',
                '--no-input-default-bindings', '--no-input-vo-keyboard', '--no-input-gamepad',
                '--no-input-media-keys', '--input-cursor-passthrough=yes', '--no-input-cursor',
                '--no-input-terminal', '--focus-on=never', '--no-stop-screensaver',
                '--osd-level=0', '--no-audio', '--sub-auto=no', '--no-border',
                '--quiet', '--no-msg-color', '--ontop', '--fullscreen', '--vo=x11', '--', str(video)]
        self.process = subprocess.Popen(args, stdin=subprocess.DEVNULL)
        if movie == 'prologue':
            self.video_start = time.monotonic()
            self.prepare_sound(video)
        print(f'PD-BO3 cp movie start={movie} elapsed={now-self.started:.3f}', flush=True)


class MatchState:
    """ezz reads a fixed empty module at each local loading milestone."""
    phases = (*MENU_PHASES, 'loading', 'live')
    names = {f'pd_phase_{s}.lua'.encode(): s for s in phases}

    marker = 'rawset(_G, "__pd_phase_read", true)\nreturn false\n'

    def __init__(self, base, directory, cleanup, *, host=False, offset=0, trio=False):
        from partydeck_profiles import atomic_write
        ui = directory/'ui'
        # BOIII reads these UTF-8 labels in both the host and guest UI.
        labels = (tr('Reformer le groupe'), tr('Création du groupe'), tr('Attente de J1'),
                  tr('Ajouter la manette'), tr('Nouvel essai'))
        header = 'local rebuildLabel, busyLabel, waitLabel, addLabel, retryLabel = ' + ', '.join(
            json.dumps(text.upper(), ensure_ascii=False) for text in labels) + '\n'
        self.script = header + '\n'.join(local_path(base, path).read_text(encoding='utf-8')
                                         for path in (MATCH_SCRIPT, PARTY_SCRIPT))
        self.movie = None
        self.movie_markers = {}
        self.phase = 'boot'
        self.pads = PadTrace(offset)
        self.loading_from = ''
        self.pair = False
        self.parked = False
        self.rejoin = False
        self.ui = ui
        self.names = self.names.copy()
        if host and trio:
            self.names.update({b'pd_phase_parked.lua': 'parked',
                               b'pd_phase_pair.lua': 'pair', b'pd_phase_pairlive.lua': 'pairlive',
                               b'pd_phase_pairmp.lua': 'pairmp', b'pd_phase_pairgroup.lua': 'pairgroup'})
        self.next_marker = {}
        for name, phase in list(self.names.items()):
            atomic_write(ui/name.decode(), self.marker)
            if host:
                self.prepare_repeat(phase, 1)
        try:
            self.fd = watch_command([ui], once=False)
        except OSError:
            self.fd = None
            self.phase = 'unavailable'
        else:
            cleanup.callback(os.close, self.fd)

    def enable_movies(self):
        from partydeck_profiles import atomic_write
        entries = []
        for movie in CAMPAIGN_MOVIES:
            key = 'movie_' + movie
            name = f'pd_phase_{key}.lua'
            self.movie_markers[name.encode()] = movie
            atomic_write(self.ui/name, self.marker)
            entries.append(f'cp_{movie}_load_loadingmovie="{key}"')
        self.script = 'local pdMovies = {' + ','.join(entries) + '}\n' + self.script

    def prepare_repeat(self, phase, index):
        # ezz displays a notification for every lua_exec. Keep a fresh
        # require name ready for cached host markers instead. Names come
        # only from this session's fixed phase table, never from the LAN.
        path = self.ui/f'pd_phase_{phase}_{index}.lua'
        try:
            path.hardlink_to(self.ui/f'pd_phase_{phase}.lua')
        except OSError:
            # Some Batocera filesystems do not support hard links.
            try:
                with path.open('x', encoding='ascii') as stream:
                    stream.write(self.marker)
            except OSError:
                return
        name = path.name.encode()
        self.names[name] = phase
        self.next_marker[phase] = name, index

    def read(self):
        if self.fd is None:
            return self.phase
        with suppress(BlockingIOError):
            for _ in range(4):
                data = os.read(self.fd, 8192)
                pos = 0
                while pos < len(data):
                    _, _, _, size = struct.unpack_from('=iIII', data, pos)
                    pos += 16
                    name = data[pos:pos+size].rstrip(b'\0')
                    pos += size
                    if name in self.movie_markers:
                        if self.phase == 'loading':
                            self.movie = self.movie_markers[name]
                    elif name == b'pd_rejoin.lua':
                        self.rejoin = True
                    elif phase := self.names.get(name):
                        pending = self.next_marker.get(phase)
                        if pending and name == pending[0]:
                            self.prepare_repeat(phase, pending[1] + 1)
                        if phase == 'parked':
                            if self.phase == 'partial':
                                self.parked = True
                                print('PD-BO3 host confirmed parked pair', flush=True)
                            continue
                        # The same two clients may also be a transient trio.
                        # Only a confirmed pair can declare a two-local map.
                        if phase == 'pairlive':
                            if not self.pair or self.phase != 'loading':
                                continue
                            phase = 'live'
                        elif phase != 'loading':
                            self.pair = phase in ('pair', 'pairmp', 'pairgroup')
                            if self.pair:
                                phase = {'pair': 'zombies', 'pairmp': 'multiplayer', 'pairgroup': 'group'}[phase]
                        if phase == self.phase:
                            continue
                        self.movie = None
                        self.parked = False
                        # Several UI markers can arrive in a single read. Preserve
                        # the phase immediately before loading for this map only.
                        self.loading_from = self.phase if phase == 'loading' else ''
                        self.phase = phase
        self.pads.drain(self.phase)
        return self.phase


class HostMatch:
    """Advertise local gameplay via the existing LAN link, including to late guests."""

    def __init__(self, base, player, token, network, cleanup, *, test_pair=False, test_park=False):
        from partydeck_private_lan import PrivateLAN
        from partydeck_profiles import atomic_write
        self.network = network
        directory = join_directory(player, token)
        directory.mkdir(mode=0o700)
        cleanup.callback(shutil.rmtree, directory, ignore_errors=True)
        link = network.link
        self.pair_trial = False
        header = f'local hostPC, seats = true, {len(link.slots)}\n'
        # ezz also tries UPnP when opening a lobby. Only ever do this in
        # PartyDeck's isolated namespace, which has no default route.
        if isinstance(network, PrivateLAN) and not network.shared and link.host:
            network.prefix(0)  # refuses a host namespace or a dead holder
            header += f'local lanSeats = {link.total}\n'
            if len(link.slots) == 1 and link.total == 2:
                atomic_write(directory/'campaign-pair', '1\n')
            if len(link.slots) == 2 and link.total == 4 and native_plugin(base):
                atomic_write(directory/'native-pair', '1\n')
                header += 'local pdNativePair = true\n'
            if len(link.slots) == 3 and link.total == 4:
                # Only the current trio build supports either secondary controller.
                plugin = None if test_pair or test_park or native_pair() else trio_plugin(base)
                if plugin:
                    test_park = True
                self.pair_trial = test_pair is True or test_park is True
                if self.pair_trial:
                    header += 'local pdPairTrial = true\n'
                if test_park is True:
                    header += 'local pdParkTrial = true\n'
                marker = 'park' if test_park is True else 'pair' if self.pair_trial else '1'
                if plugin:
                    marker = 'lan3'
                    if sha256(plugin).hexdigest() == FLEX_SHA256:
                        marker = 'lan23'
                        header += 'local pdBothTrial = true\n'
                atomic_write(directory/'trio-host', marker + '\n')
        self.state = MatchState(base, directory, cleanup, host=True, trio=self.pair_trial)
        if (directory/'campaign-pair').is_file():
            self.state.enable_movies()
        atomic_write(directory/'ui'/'__init__.lua', header + self.state.script)
        self.poll()

    def poll(self):
        phase = self.state.read()
        extra = {}
        if self.state.movie_markers:
            extra['bo3_movie'] = self.state.movie or ''
        if self.pair_trial:
            extra['bo3_locals'] = 2 if self.state.pair or self.state.parked else 3
        self.network.link.publish(bo3_phase=phase, bo3_loading_from=self.state.loading_from, **extra)


class GuestJoin:
    """Watch J1 in the background for the entire lifetime of the guest game."""

    def __init__(self, base, player, token, network, cleanup, *, test_pair=True):
        from partydeck_profiles import atomic_write
        self.network = network
        self.endpoint = (str(IPv4Address(network.address(0))), PORT)
        self.local_endpoint = (str(IPv4Address(network.address(network.link.offset))), PORT)
        self.guest_probe = None
        self.next_identity_check = 0
        self.identity_checked = False
        self.directory = join_directory(player, token)
        self.directory.mkdir(mode=0o700)
        cleanup.callback(shutil.rmtree, self.directory, ignore_errors=True)
        cleanup.callback(self.stop_watch)
        self.watch = None
        # SCREEN_PLAYERS counts windows and is always 1 for BO3, even in 2+2.
        title = json.dumps(tr('Rejoindre J1').upper())
        seats = self.seats = len(network.link.slots)
        self.host = f'{self.endpoint[0]}:{PORT}'
        header = f'local host, seats, label = "{self.host}", {seats}, {title}\n'
        self.native_duo = seats == network.link.offset == 2 and native_plugin(base) is not None
        if self.native_duo:
            atomic_write(self.directory/'native-pair', '1\n')
            header += 'local pdNativePair = true\n'
        self.pair_trial = test_pair is True and seats == 1 and network.link.offset == 3
        if self.pair_trial:
            self.pair_played = self.detach = False
            atomic_write(self.directory/'ui'/'pd_detach.lua', 'return false\n')
            header += 'local pdPairTrial = true\n'
        self.state = MatchState(base, self.directory, cleanup, offset=network.link.offset)
        self.movie = None
        if network.link.offset == seats == 1:
            self.state.enable_movies()
            self.movie = CampaignMovie(self.state.ui, cleanup)
        header += f'local hostPC, totalSeats = false, {network.link.offset + seats}\n' + self.state.script + '\n'
        atomic_write(self.directory/'ui'/'__init__.lua', header + local_path(base, JOIN_SCRIPT).read_text(encoding='utf-8'))
        # These private modules carry only a fixed lobby key and a locally
        # generated counter. No host-provided string is sent to the Lua VM.
        keys = ('zm', 'mp', 'cp', 'resume')
        if seats >= 3:
            # The mod can require the mode lobby before it accepts pads 3/4.
            # A partial roster may read this key but never a real invitation.
            keys += ('prepare',)
        self.files = {m: self.directory/'ui'/f'partydeck_{m}.lua' for m in keys}
        self.ready = {m: self.directory/'ui'/f'ready_{m}.lua' for m in self.files}
        for key, path in self.files.items():
            atomic_write(path, self.signal(key, 0))
        self.host_seats = network.link.offset
        self.expected = self.host_seats + seats
        # In a 1+1 story session, prepare CP first and only connect from
        # its settled menu. Keep the ZM/MP loading path separate.
        self.preparation_modes = dict(LOCAL_MODES)
        if self.host_seats == seats == 1:
            atomic_write(self.directory/'campaign-pair', '1\n')
            self.preparation_modes['local'] = b'cp'
        self.partial = 0
        self.reported_phase = None
        self.packet_attempt = 0
        self.traffic = self.challenge = None
        self.current = self.candidate = b''
        self.offer = ''
        self.active_keys = ()
        self.command_id = 0
        self.lobby_sent = False
        self.lobby_status = None
        self.loading_mode = b''
        self.loading_candidate = None
        self.loading_since = 0
        self.early_attempt = None
        self.trio_until = 0
        self.joined = False
        self.attempts = self.retry_at = 0
        self.generation = self.streak = self.next_probe = 0
        try:
            self.probe = cleanup.enter_context(network.open_probe(network.link.offset))
            self.probe.setblocking(False)
            self.probe_port = self.probe.getsockname()[1]
            if self.state.fd is not None:
                atomic_write(self.directory/'ui'/'pd_rejoin.lua', 'return false\n')
        except (OSError, RuntimeError) as error:
            self.disabled(error)

    def stop_watch(self):
        if self.watch is not None:
            os.close(self.watch)
            self.watch = None

    def disabled(self, error):
        if self.movie:
            self.movie.close()
        self.probe = None
        with suppress(OSError):
            (self.directory/'ui'/'pd_rejoin.lua').unlink(missing_ok=True)
        self.stop_watch()
        self.network.link.game_udp = self.traffic = None
        if self.offer:
            try:
                self.publish(b'')
            except OSError:
                for key in self.active_keys:
                    for target in (self.files[key], self.ready[key]):
                        with suppress(OSError):
                            target.unlink(missing_ok=True)
                self.offer = ''
                self.active_keys = ()
        print(tr('BO3 · Détection de la partie indisponible ({p0}). Utilisez « Rejoindre J1 ».', p0=error), flush=True)

    @staticmethod
    def signal(key, attempt, *, prepare=''):
        # A regular Lua require retries modules returning false. The callback
        # also works when the VM discards the module's return value.
        action = 'notify'
        extra = ''
        if prepare in ('zm', 'mp', 'cp'):
            action, extra = 'prepareMode', f', "{prepare}"'
        return ('local p = rawget(_G, "__partydeck_join")\n'
                f'if p then p.{action}("{key}", {attempt}{extra}) end\nreturn false\n')

    def publish(self, mode, *, loading=False, lobby=False):
        from partydeck_profiles import atomic_write
        tag = {b'zm': 'zm', b'mp': 'mp', b'cp': 'cp'}.get(mode, '')
        # BOIII can carry frontend.gsc into the next map on an early merge.
        prepare_only = mode in self.preparation_modes.values() and not self.current and not loading
        # A returning native pair can join from the mode picker. Creating
        # an intermediate GAME there can time out and discard PRIVATE.
        # Do not keep triggering BOIII's "Executed ready_resume" toast.
        returning_pair = (self.native_duo or self.host_seats == self.seats == 1) and (
            self.generation and tag in ('zm', 'mp'))
        if returning_pair and prepare_only:
            tag = ''
        prepare_keys = ()
        if lobby and mode == b'cp' and prepare_only:
            # From the mode selector, only open CP. The CP menu itself
            # consumes the join once GAME is ready on the guest.
            suffix, keys = '-lobby', ('resume', 'cp')
            prepare_keys = ('resume',)
        elif loading:
            # A restored 2+2 pair waits in PRIVATE at mode selection. Waiting
            # until J1 is live makes both guests spectators for round one.
            suffix, keys = '-loading', (tag,)
            if returning_pair:
                keys += ('resume',)
        elif prepare_only:
            suffix, keys = '-prepare', ('resume',)
            # The solo guest may have returned to the other mode after a
            # map. This key is for preparation only, never a connection.
            if self.pair_trial:
                keys += ('mp' if tag == 'zm' else 'zm',)
            prepare_keys = keys
        else:
            suffix = str(self.generation) if self.current else '-lobby'
            # The CP lobby has its own preparation signal. Do not reopen
            # Campaign when the guest explicitly backs out during a mission.
            keys = (tag,) if tag == 'cp' and 'local' in self.preparation_modes else (tag, 'resume')
        # A late 3/4-pad guest may still need the local mode menu in
        # order to seat everyone, even when J1 is already on the map.
        if self.seats >= 3 and tag in ('zm', 'mp'):
            keys += ('prepare',)
        offer = tag + suffix if tag else ''
        if self.offer == offer:
            return
        self.stop_watch()
        if self.offer:
            for key in self.active_keys:
                self.ready[key].unlink(missing_ok=True)
                atomic_write(self.files[key], self.signal(key, 0))
            self.offer = ''
            self.active_keys = ()
        if tag:
            # Only reading an actual join consumes an attempt.
            self.command_id += 1
            pending = {}
            watched = []
            for key in keys:
                prepare = tag if key in prepare_keys or key == 'prepare' else ''
                for target in (self.files[key], self.ready[key]):
                    pending[target] = self.directory/target.name
                    atomic_write(pending[target], self.signal(key, self.command_id, prepare=prepare))
                    if not prepare:
                        watched.append(pending[target])
            if watched:
                self.watch = watch_command(watched)
            self.active_keys = keys
            self.offer = offer
            for target, path in pending.items():
                path.replace(target)
            return True

    def check_command(self, now):
        if self.watch is not None:
            with suppress(BlockingIOError):
                if os.read(self.watch, 256):
                    if self.offer.endswith('-loading'):
                        self.early_attempt = self.loading_candidate[0], now
                        self.loading_mode = b''
                    elif not self.current:
                        # The single lobby request never consumes a map retry.
                        self.lobby_sent = True
                    else:
                        self.attempts += 1
                        self.retry_at = now + 6
                    self.publish(b'')
                    print(tr('BO3 · Commande de jonction lue dans le salon invité.'), flush=True)
            if self.offer and now >= self.unread_at:
                self.unread_at = float('inf')
                print(tr('BO3 · Commande automatique en attente de lecture dans le salon invité.'), flush=True)
        if self.traffic is not None and self.traffic.sent:
            # Discovery traffic (or a manual join) must never consume the
            # pending signal. Only a read counts against the two automatic tries.
            if self.offer or self.attempts <= self.packet_attempt:
                self.traffic.reset()
                return
            self.packet_attempt = self.attempts
            self.network.link.game_udp = self.traffic = None
            self.retry_at = now + 30
            print(tr('BO3 · Premier paquet du jeu invité envoyé à J1.'), flush=True)

    def host_status(self):
        remote = self.network.link.remote
        if not isinstance(remote, dict):
            return None, ''
        phase = remote.get('bo3_phase')
        origin = remote.get('bo3_loading_from', '')
        return (phase if phase is None or isinstance(phase, str) else '?',
                origin if isinstance(origin, str) else '?')

    def map_ready(self, name, phase):
        # Both loading and live joins in ZM/MP need a positive host signal.
        return phase == 'live' or (phase is None and name.startswith(b'cp_'))

    def observe_lobby(self, info, now, phase):
        advertised = lobby_mode(info)
        mode = self.preparation_modes.get(phase)
        if mode and not (mode == advertised == b'cp'):
            if (info.get(b'mapname') == b'core_frontend' and info.get(b'dedicated', b'0') == b'0'
                    and PLAYMODES.get(info.get(b'playmode')) == mode):
                if self.publish(mode):
                    print(tr('BO3 · Préparation du salon local ({p0}). En attente de la carte de J1.',
                             p0=mode.decode().upper()), flush=True)
            else:
                self.publish(b'')
            return
        mode = advertised
        status = (info.get(b'lobby') == b'party', bool(info.get(b'gametype')), mode, phase)
        if status != self.lobby_status:
            self.lobby_status = status
            print(f'PD-BO3 lobby open={int(status[0])} gametype={int(status[1])} '
                  f'mode={mode.decode() or "-"} phase={phase}', flush=True)
        # A campaign invitation requires an advertised LAN party.
        if mode != b'cp':
            mode = b''
        if self.publish(mode, lobby=True):
            self.unread_at = now + 10
            print(tr('BO3 · Salon de J1 ouvert ({p0}). Jonction avant le lancement de la carte.',
                     p0=mode.decode().upper()), flush=True)

    def observe_loading(self, info, now, trio_zm):
        # ezz advertises "game" when the game lobby can accept a join.
        # The host's local seats may not yet be counted during loading.
        name = match_map(info, 0)
        humans = player_count(info)
        mode = self.loading_mode
        if not (mode and name and name.startswith(mode + b'_') and info.get(b'lobby') == b'game'
                and PLAYMODES.get(info.get(b'playmode')) == mode and info.get(b'dedicated', b'0') == b'0'
                and humans is not None and humans <= self.host_seats
                and (not trio_zm or humans == 0 or self.offer == 'zm-loading')
                and (mode == b'mp' or info.get(b'bots') == b'0')):
            self.observe(None)
            return
        # Require two separate, matching replies. Keep live confirmation
        # independent so a cancelled load cannot count as a played match.
        candidate = name, info[b'gametype']
        if self.loading_candidate != candidate:
            self.observe(None)
            self.loading_candidate = candidate
            self.loading_since = now
            return
        # With Local Splitscreen, connecting at GAME creation can stall
        # both PCs. On Shangri-La the local clients appear ~3.5 s later,
        # when J4 would already spectate. Aim inside that window.
        if trio_zm and now - self.loading_since < 1.8:
            return
        if self.publish(mode, loading=True):
            self.unread_at = float('inf')
            if trio_zm:
                stable_ms = round((now - self.loading_since) * 1000)
                print(f'PD-BO3 3+1 ZM early join stable_ms={stable_ms}', flush=True)
            print(tr('BO3 · Jonction pendant le chargement de J1 ({p0}).', p0=name[:64].decode('ascii')), flush=True)

    def observe(self, name, now=0, info=None):
        from partydeck_lan import GameUDP
        link = self.network.link
        self.loading_candidate = None
        # A local map report is only meaningful alongside the host report
        # that prompted it, including on a replay of the same map.
        self.guest_probe = None
        phase, _ = self.host_status()
        if not name:
            self.candidate, self.streak = b'', 0
            if name == b'':
                if self.current:
                    print(tr('BO3 · J1 a quitté la carte. Attente de la prochaine partie.'), flush=True)
                    self.current = b''
                    self.lobby_sent = False
                    self.lobby_status = None
                link.game_udp = self.traffic = None
                if (self.state.phase == 'menu' and info
                        and (phase in LOCAL_MODES or (phase == 'local' and not self.lobby_sent))):
                    self.observe_lobby(info, now, phase)
                    return
            self.publish(b'')
            return
        if not self.current:
            self.publish(b'')
        # A listening server already counts connecting clients during load.
        if not self.map_ready(name, phase):
            self.candidate, self.streak = b'', 0
            self.publish(b'')
            return
        if self.candidate != name:
            self.candidate, self.streak = name, 0
            self.publish(b'')
        self.streak += 1
        if self.streak < 3:
            return
        if self.current != name:
            self.current = name
            self.generation += 1
            self.attempts = self.retry_at = self.packet_attempt = 0
            if self.early_attempt and self.early_attempt[0] == name:
                # Leave a single fallback once live. Allow the first connect
                # time to enter loading before considering a retry.
                self.attempts = self.packet_attempt = 1
                self.retry_at = self.early_attempt[1] + 6
            self.early_attempt = None
            self.joined = False
            self.menu_reported = False
            self.partial = 0
            link.game_udp = self.traffic = None
            print(tr('BO3 · Partie de J1 détectée ({p0}).', p0=name[:64].decode('ascii')), flush=True)
        if self.state.phase in ('loading', 'live'):
            self.publish(b'')
            return
        if self.joined or self.partial or self.offer or self.attempts >= 2 or now < self.retry_at:
            return
        if self.traffic is None:
            guest = self.network.address(link.offset)
            self.traffic = link.game_udp = GameUDP(*self.endpoint, {guest: 'bo3'}, probe_port=self.probe_port)
        if self.attempts:
            print(tr('BO3 · Jonction non confirmée. Dernier essai automatique.'), flush=True)
        self.unread_at = now + 10
        self.publish(name[:2])

    def request_guest(self, info, now):
        # BOIII can count connecting players while the guest is still at the
        # menu. Ask the local instance for its own map before disarming joins.
        players = human_players(info)
        check_map = (not self.joined and self.streak >= 3 and self.current == self.candidate
                     and players > self.host_seats)
        host_id = 0 if self.identity_checked else primary_id(info)
        if not check_map and (not host_id or now < self.next_identity_check):
            return
        self.next_identity_check = now + 3
        challenge = secrets.token_hex(12).encode('ascii')
        with suppress(OSError):
            self.probe.sendto(b'\xff\xff\xff\xffgetInfo ' + challenge, self.local_endpoint)
            self.guest_probe = challenge, host_id, players if check_map else 0

    def check_guest(self, packet):
        if self.guest_probe is None:
            return
        challenge, host_id, players = self.guest_probe
        info = info_response(packet, challenge)
        if not info:
            return
        self.guest_probe = None
        if host_id and (guest_id := primary_id(info)):
            self.identity_checked = True
            if guest_id == host_id:
                print(tr('BO3 · Les deux joueurs principaux utilisent la même identité LAN malgré -alias.'), flush=True)
            else:
                print(tr('BO3 · Identités LAN distinctes pour les deux joueurs principaux.'), flush=True)
        if not players:
            return
        # The guest is not a server. Its sv_running may legitimately be 0.
        if info.get(b'mapname') == self.current:
            self.publish(b'')
            self.network.link.game_udp = self.traffic = None
            if self.state.phase != 'live':
                return
            if players < self.expected:
                if players != self.partial:
                    print(tr('BO3 · Même carte, groupe incomplet chez J1 ({p0}/{p1}).',
                             p0=players, p1=self.expected), flush=True)
                self.partial = players
                return
            self.joined = True
            self.partial = 0
            print(tr('BO3 · Même carte sur les deux PC, J1 voit les {p0} joueurs.', p0=self.expected), flush=True)
        elif info.get(b'mapname') == b'core_frontend' and not self.menu_reported:
            self.menu_reported = True
            print(tr('BO3 · J1 voit des invités, mais le PC invité est encore au menu.'), flush=True)

    def poll(self):
        if self.probe is None:
            return
        try:
            now = time.monotonic()
            self.check_command(now)
            local = self.state.read()
            remote, origin = self.host_status()
            if remote not in (None, 'boot', 'unavailable', *MatchState.phases):
                remote = '?'
            if self.movie:
                status = self.network.link.remote
                advertised = status.get('bo3_movie') if isinstance(status, dict) else None
                try:
                    self.movie.poll(local, self.state.movie, remote, origin, advertised, now)
                except OSError as error:
                    print(f'PD-BO3 cp movie unavailable errno={error.errno}', flush=True)
            changed = (remote, local) != self.reported_phase
            if changed:
                self.reported_phase = remote, local
                detail = f' from={origin}' if remote == 'loading' and origin in MatchState.phases else ''
                print(f'PD-BO3 host={remote or "legacy"} guest={local}{detail}', flush=True)
            if self.state.rejoin:
                self.state.rejoin = False
                # A voluntary exit must not pull the guest back into the same
                # map. Only an explicit controller request resets this budget.
                if local == 'menu':
                    self.publish(b'')
                    self.joined = self.lobby_sent = False
                    self.partial = self.attempts = self.retry_at = self.packet_attempt = 0
                    self.network.link.game_udp = self.traffic = self.guest_probe = None
                    self.early_attempt = None
                    self.challenge = None
                    self.streak = self.next_probe = 0
                    print('PD-BO3 rejoin requested', flush=True)
            # Keep the three-seat snapshot as a fallback. Never count
            # loading replies towards live confirmation, even on a replay.
            trio = self.seats == 1 and self.network.link.offset == 3
            if trio and self.pair_trial:
                # J4 keeps its address, port and relay for the entire session.
                # Only the required local roster changes for this map.
                status = self.network.link.remote
                count = status.get('bo3_locals') if isinstance(status, dict) else None
                pair = type(count) is int and count == 2 and (
                    remote in (*LOCAL_MODES, 'group', 'live') or (remote == 'loading' and origin in (*LOCAL_MODES, 'group')))
                wanted = 2 if pair else 3
                if local == 'loading':
                    self.pair_played = False
                elif local == remote == 'live':
                    self.pair_played = pair
                # Only a verified post-match pair can publish partial/2.
                # Never place LAN data or a supplied command in a UI file.
                detach = (self.pair_played and local == 'menu' and remote == 'partial'
                          and type(count) is int and count == 2)
                if detach != self.detach:
                    from partydeck_profiles import atomic_write
                    marker = ('local p = rawget(_G, "__partydeck_join")\n'
                              'if p and p.finishPair then p.finishPair() end\n') if detach else ''
                    atomic_write(self.directory/'ui'/'pd_detach.lua', marker + 'return false\n')
                    self.detach = detach
                    print(f'PD-BO3 J4 pair return={detach}', flush=True)
                if wanted != self.host_seats:
                    self.host_seats = wanted
                    self.expected = wanted + 1
                    self.guest_probe = self.challenge = None
                    self.loading_candidate = None
                    self.candidate, self.streak, self.next_probe = b'', 0, now
                    self.publish(b'')
                    print(f'PD-BO3 host locals={wanted} guest=J4', flush=True)
            if remote != 'live' or local != 'menu' or self.current:
                self.trio_until = 0
            elif trio and changed and (self.loading_mode == b'zm'
                                        or (self.early_attempt and self.early_attempt[0].startswith(b'zm_'))):
                self.trio_until = now + 2
                self.challenge = None
                self.next_probe = now
                self.candidate, self.streak = b'', 0
                print('PD-BO3 3+1 ZM host snapshot, checking map', flush=True)
            # Arm from a stable, strictly local lobby, never a partial group.
            if remote in LOCAL_MODES:
                self.loading_mode = LOCAL_MODES[remote] if local == 'menu' else b''
                self.early_attempt = None
            elif remote == 'loading' and local == 'menu' and not self.current:
                # The last LAN update may still say partial when all local
                # players returned just before the map started. Only the
                # host's confirmed ZM/MP lobby can arm an early join.
                if origin and origin != 'menu':
                    self.loading_mode = LOCAL_MODES.get(origin, b'') if self.early_attempt is None else b''
                if changed and self.loading_mode:
                    self.next_probe = now
            elif remote not in ('loading', 'menu') or local != 'menu':
                self.loading_mode = b''
            early = remote == 'loading' and bool(self.loading_mode) and not self.current
            # After switching to MP, the server can answer getInfo and
            # still disconnect J4 before the host's first snapshot.
            if trio and self.loading_mode == b'mp':
                early = False
            # Only a confirmed trio at launch can explain the temporary
            # zero in getInfo. A previous menu observation is insufficient.
            trio_loading = early and trio and self.loading_mode == b'zm'
            if trio_loading:
                early = origin == 'zombies'
                # The detach marker gives Lua permission to leave a stale
                # GAME. J4 can already be alone in Zombies and ignore it.
                # Early offers only target "zm". A guest at mode selection
                # ("resume") still waits for the live invitation.
                if early and changed:
                    self.challenge = None
                    print('PD-BO3 3+1 ZM checking map during loading', flush=True)
            if not early:
                self.loading_candidate = None
            if remote in ('local', *LOCAL_MODES, 'partial', 'group') and self.current:
                # The host can briefly stop answering getInfo during teardown.
                # A verified host lobby is also a positive stop, even if the
                # next match uses the same map.
                self.observe(b'')
            if self.offer:
                # Withdraw an unread offer on either transition. A lobby
                # invitation must never fire after the host starts loading.
                if self.offer.endswith('-loading'):
                    valid = early and self.offer == self.loading_mode.decode() + '-loading'
                elif self.offer.endswith('-prepare'):
                    valid = local == 'menu' and self.preparation_modes.get(remote) == self.offer[:2].encode()
                elif self.current:
                    valid = self.map_ready(self.current, remote) and local not in ('loading', 'live')
                else:
                    valid = remote == 'local' and local == 'menu'
                if not valid:
                    self.publish(b'')
            if now >= self.next_probe:
                if self.challenge is not None or now - self.next_probe > 1:
                    self.observe(None)
                # Confirm the map over three samples without delaying either game launch.
                confirm_map = self.candidate.startswith((b'zm_', b'mp_')) and not self.current
                if early and trio_loading:
                    self.next_probe = now + 0.2
                elif now < self.trio_until and self.challenge is None:
                    self.next_probe = now + 0.15
                else:
                    self.next_probe = now + (0.5 if early or (confirm_map and remote == 'live') else 1)
                self.challenge = secrets.token_hex(12).encode('ascii')
                try:
                    self.probe.sendto(b'\xff\xff\xff\xffgetInfo ' + self.challenge, self.endpoint)
                except (BlockingIOError, ConnectionRefusedError):
                    return
            if self.challenge is None and self.guest_probe is None:
                return
            # Limit work in the launcher loop, including for unexpected traffic.
            for _ in range(8):
                try:
                    packet, peer = self.probe.recvfrom(8192)
                except (BlockingIOError, ConnectionRefusedError):
                    break
                if peer == self.local_endpoint:
                    self.check_guest(packet)
                    continue
                if peer != self.endpoint:
                    continue
                info = info_response(packet, self.challenge)
                if not info:
                    continue
                if early:
                    self.challenge = None
                    self.observe_loading(info, now, trio_loading)
                    break
                name = match_map(info, self.host_seats)
                if now < self.trio_until and name is None:
                    self.challenge = None
                    self.observe(None)
                    break
                if name is not None:
                    self.challenge = None
                    self.observe(name, now, info)
                    self.request_guest(info, now)
                    break
        except OSError as error:
            self.disabled(error)


class Startup:
    """Observe BOIII only on the game's private Xwayland."""

    def __init__(self):
        self.join = None
        self.captured = False
        self.deadline = None
        self.recheck_until = 0

    def poll(self, state, nested_env):
        if self.join is not None:
            self.join.poll()
        if self.captured:
            return
        now = time.monotonic()
        if self.deadline is None:
            self.deadline = now + 25
        if now < self.deadline:
            return
        self.captured = True
        try:
            env = nested_env(state)
            if env:
                result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '.',
                                         'getwindowname', '%@'], env=env, timeout=1,
                                        capture_output=True, text=True, errors='replace')
                titles = result.stdout[:1024].strip()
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
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # The private X server may already have shut down.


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
                            '    partydeck_bo3_environment "${WINE:-}" "${WINEPOINT:-}"\n'
                            '    partydeck_bo2_launch=$(')
    # Batocera selects the runner. Use the same native Wine-Proton check for
    # the Python setup and the T7 override, including toolbox directory names.
    # The solo game's ENV can force its local dsound/T7 loader. Apply Wine's
    # built-in dsound after ENV, without replacing DXVK or the other overrides.
    wrapper = """
partydeck_bo3_environment() {
    local root name
    export PARTYDECK_BO3_WINE= PARTYDECK_BO3_PREFIX="$2"
    case "$1" in
        /*/bin/wine|/*/bin/wine64) root=${1%/bin/*} ;;
        /*/lib*/wine/*-unix/wine|/*/lib*/wine/*-unix/wine64) root=${1%/lib*/wine/*-unix/*} ;;
        *) return 0 ;;
    esac
    name=${root##*/}
    case "${name,,}" in
        *-umu) return 0 ;;
        wine-proton|wine-proton-*|vanilla-proton-*|proton-[0-9]*) PARTYDECK_BO3_WINE="$1" ;;
    esac
}

partydeck_bo3_wine() {
    if [[ -n ${PARTYDECK_BO3_WINE:-} && -f dsound.dll && -f t7patchloader.dll ]]; then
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


def show_trace(base):
    """Read the last BO3 log without taking the running game's lock."""
    for path in sorted((base/'logs').glob('partydeck-20*'), reverse=True):
        if path.is_symlink() or not path.is_file():
            continue
        # A burst of B events can push the departure, first snapshot and
        # recovery attempt out of the report. Reserve room for both streams.
        lines, buttons, routes = deque(maxlen=90), deque(maxlen=90), []
        found, context, crash_until = False, 0, -1
        try:
            with path.open(errors='replace') as stream:
                for number, line in enumerate(stream):
                    if 'PD-BO3' in line:
                        found = True
                    if re.search(r'(LUI|LobbyVM) script (execution )?error|GSC LOAD ERROR', line, re.I):
                        context = 8
                    if 'CRASH DETECTED' in line:
                        crash_until = number + 10
                    crash = number <= crash_until and re.search(
                        r'CRASH DETECTED|^\s*(?:Exception|Module|Function|Thread|Details):', line)
                    if crash or context or any(k in line for k in ('PD-BO3', 'BO3 ·', '[Com][Error]', '[Freeze]')):
                        line = re.sub(r'[\x00-\x1f\x7f]', '', line)[:240]
                        if 'PD-BO3 input J' in line and len(routes) < 4:
                            routes.append(line)
                        elif ('PD-BO3 input +' in line or 'PD-BO3 UI ms=' in line) and re.search(
                                r' [AB] (?:up|down|clear)\b', line):
                            buttons.append((number, line))
                        else:
                            lines.append((number, line))
                        context = max(0, context - 1)
        except OSError:
            continue
        if found:
            print(os.uname().nodename, path.name)
            keep = min(len(buttons), max(30, 90 - len(lines)))
            while len(buttons) > keep:
                buttons.popleft()
            while len(lines) + keep > 90:
                lines.popleft()
            print(*routes, *(line for _, line in sorted((*lines, *buttons))), sep='\n')
            return
    print(tr('BO3 · Aucun journal de session LAN trouvé.'))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--stage-lan':
        install_lan_plugins(Path(sys.argv[2]), Path(__file__).resolve().parent)
        raise SystemExit(0)
    if sys.argv[1:] == ['--trace']:
        show_trace(Path(__file__).resolve().parent)
        raise SystemExit(0)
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
