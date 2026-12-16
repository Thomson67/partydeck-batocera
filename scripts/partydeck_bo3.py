"""Black Ops III: a single private ezz BOIII session with up to four pads."""
from datetime import datetime
from hashlib import sha256
from http.client import HTTPException
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zlib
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
BUNDLED = 'plugins/BO3/BO3-Local-Splitscreen-2.8.0.zip'
BUNDLED_SHA256 = 'db7fc37e564332c3e7b55bcbe23d93c2b7cb7db0c03cd501e873e45a30dd1376'
MOD = 'BO3-Local-Splitscreen-2.7.0.zip'
# Keep the original 'github' key for profiles saved in automatic mode.
SOURCES = {'github': 'Automatique · 2.8.0', 'client': 'Diagnostic · ezz seul',
           'legacy': 'Version précédente · 2.7.0', 'nexus': 'ZIP Nexus · 2.8.0',
           'game': 'Déjà installé dans le jeu · 2.8.0'}
CHECKSUM = 0x06531394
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
    return dict(source='github', language='keep', offline=False, names=[''] * 4)


def validate(options):
    if options is None:
        return defaults()
    if (not isinstance(options, dict) or options.get('source', 'github') not in tuple(SOURCES)
            or options.get('language', 'keep') not in tuple(LANGUAGES)
            or type(options.get('offline', False)) is not bool):
        raise ValueError(tr('Réglages de Black Ops III invalides.'))
    names = options.get('names', [''] * 4)
    if (not isinstance(names, list) or len(names) != 4 or
            any(not isinstance(n, str) or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029";\\]', n)
                or len(n.encode()) > 31 for n in names)):
        raise ValueError(tr('BO3 · Nom invalide (31 octets UTF-8 maximum, sans guillemets, point-virgule ni barre inverse).'))
    return dict(source=options.get('source', 'github'), names=names.copy(),
                language=options.get('language', 'keep'), offline=options.get('offline', False))


def local_path(root, relative):
    path = root
    for part in relative.split('/'):
        path = child(path, part)
        if path.is_symlink():
            raise ValueError(tr('BO3 · Lien symbolique interdit pour {p0}.', p0=path))
    return path


def mod_files(path, source):
    """Only take the plugin and its UI entry points, never unpack arbitrary paths."""
    expected = CORE if source == "legacy" else FILES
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
    if source == 'client':
        return {CLIENT: ensure(base, RESOURCES[CLIENT], fetch=fetch).read_bytes()}
    if source == 'github':
        archive = local_path(base, BUNDLED)
        if (not archive.is_file() or archive.stat().st_size != 188804
                or sha256(archive.read_bytes()).hexdigest() != BUNDLED_SHA256):
            raise ValueError(tr('BO3 · Archive 2.8.0 absente ou altérée. Réinstallez PartyDeck.'))
    elif source == 'nexus':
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


def session_options(base, player, game, executable, settings):
    from partydeck_umu import remember_game_mounts
    language = settings['language']
    # Diagnostic mode explicitly disables every custom UI script.
    offline = settings['offline'] and settings['source'] != 'client'
    if offline or language != 'keep':
        with remember_game_mounts(game, player, executable):
            if language != 'keep':
                apply_language(player, game, language)
            if offline:
                script = local_path(base, OFFLINE_SCRIPT)
                target = local_path(game, 'boiii/ui_scripts/partydeck_offline')
                if not script.is_file() or not script.stat().st_size:
                    raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=script))
                target.mkdir(parents=True, exist_ok=True)
                if any(target.iterdir()):
                    raise ValueError(tr('BO3 · Dossier déjà utilisé : {p0}.', p0=target))
                subprocess.run(['mount', '--bind', str(script.parent), str(target)], check=True)
    return f'language={language} · offline_ui={int(offline)}'


def prepare(base, player, directory, root, options):
    """Runs after Batocera has mounted its private Wine, PC or squashfs view."""
    settings = validate(options)
    game = game_directory(player, directory, root)
    version = checksum(local_path(game, 'BlackOps3.exe'))
    if version != CHECKSUM:
        print(tr('BO3 · Version {p0} détectée. ezz BOIII peut proposer la version compatible 06531394.',
                 p0=f'{version:08X}'), file=sys.stderr, flush=True)
    source = settings['source']
    print(f"BO3 · BlackOps3.exe PE={version:08X} · {tr(SOURCES[source])}", file=sys.stderr, flush=True)
    targets = (CLIENT,) if source == 'client' else (CLIENT, *FILES)
    paths = {name: local_path(game, name) for name in targets}
    if source == 'game':
        for path in paths.values():
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(tr('BO3 · Fichier manquant dans le jeu ({p0}).', p0=path))
    else:
        files = packages(base, source, fetch=False)
        # A previous Nexus session can have left 2.8-only scripts in the
        # persistent overlay. Hide these for 2.7 without deleting user files.
        if source == 'legacy':
            for name in EXTRA:
                if paths[name].is_file():
                    empty = local_path(player, 'bo3-empty')
                    empty.mkdir(exist_ok=True)
                    subprocess.run(['mount', '--bind', str(empty), str(paths[name].parent)], check=True)
        for name, data in files.items():
            dest = paths[name]
            if not dest.is_file() or dest.stat().st_size != len(data) or dest.read_bytes() != data:
                write_bytes(dest, data)
    details = session_options(base, player, game, paths[CLIENT].name, settings)
    wine = os.environ.get('PARTYDECK_BO3_WINE', '')
    if 'wine-proton' in Path(wine).parts:
        prefix = Path(os.environ.get('PARTYDECK_BO3_PREFIX', ''))
        steam = steam_registration(prefix, wine)
        api = solo_api(player, game)
        t7 = (game/'dsound.dll').is_file() and (game/'t7patchloader.dll').is_file()
        details += f'\nWine-Proton · Steam={steam} · API={api} · T7={int(t7)}'
        print('BO3 · ' + details, file=sys.stderr, flush=True)
    command = './' + paths[CLIENT].name + ' -launch -noupdate'
    if source == 'client':
        # The previous plugin and Lua files can still exist in the persistent
        # overlay. Disable both ezz loaders without moving any user files.
        command += ' -noplugins -nouiscripts'
        start_trace(player, version, command, details)
        return game, command
    # The mod's codec requires LF, four UTF-8 lines and a final newline.
    names = settings['names']
    if source != 'legacy':
        config = local_path(game, 'boiii_players/splitscreen_names.cfg')
        last = local_path(player, 'bo3-names.last')
        if any(names) or (last.is_file() and config.is_file() and config.read_bytes() == last.read_bytes()):
            data = ('splitscreen_names_v1\n' + '\n'.join(names) + '\n').encode()
            write_bytes(config, data)
            write_bytes(last, data)
    print(tr('BO3 · Solo et écran scindé en mode hors ligne. Dans le salon, appuyez sur A avec chaque manette invitée.'),
          file=sys.stderr, flush=True)
    # The command is evaluated by batocera-wine. Do not copy arguments from
    # the solo autorun (in particular splitscreen_playerCount 2 or -noplugins).
    command += ' -splitscreen_noupdate'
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
    """One read-only snapshot on the game's own Xwayland, even if Wine hangs."""

    def __init__(self, base, source, started, pads=(), selected=()):
        self.base, self.source, self.started = base, source, started
        self.pads = pad_selection(pads, selected)
        self.windows = ''
        self.captured = False
        self.deadline = None
        self.report(None, None, 'start')

    def poll(self, state, nested_env):
        if self.deadline is None:
            self.deadline = time.monotonic() + 25
        if self.captured or time.monotonic() < self.deadline:
            return
        self.captured = True
        try:
            env = nested_env(state)
            if env:
                result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '.',
                                         'getwindowname', '%@'], env=env, timeout=1,
                                        capture_output=True, text=True, errors='replace')
                self.windows = '[Xwayland]\n' + result.stdout[:1024].strip()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.windows = f'Xwayland · {type(error).__name__}'
        self.report(state.parent, None, 'running')

    def report(self, player, area, stage='end'):
        from partydeck_profiles import atomic_write
        try:
            stamp = datetime.fromtimestamp(self.started / 1e9).isoformat(timespec='seconds')
            lines = [f"BO3 · {tr(SOURCES[self.source])} · {stamp} · {stage}", self.pads]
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
