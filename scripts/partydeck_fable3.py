"""Install the verified Fable III co-op runtime into a player's private game view."""
import hashlib
from io import BytesIO
from ipaddress import IPv4Address
import os
from pathlib import Path
import re
import shlex
import stat
import struct
import shutil
import subprocess
import sys
import zlib
from urllib.request import urlopen
from zipfile import ZipFile
from zlib import crc32

from partydeck_borderlands2 import PRIVATE_BINDS, child, decode, safe_path, write_bytes
from partydeck_bottles import regular_directory
from partydeck_fable3_speech import MOVIE_ROLE
from partydeck_fable3_display import FOV, GAME_HASH, LANGUAGES, PORTRAIT_MENU_SCALE, TEXT_SCALE, mount_display, mount_game_image, portrait_scale
from partydeck_i18n import tr

ADAPTER = 'fable3-coop'
LABEL = 'Fable III · coop LAN'
PEER = 'PARTYDECK_FABLE3_PEER'
VSYNC = 'PARTYDECK_FABLE3_VSYNC'
LANGUAGE = 'PARTYDECK_FABLE3_LANGUAGE'
SKIP_INTRO = 'PARTYDECK_FABLE3_SKIP_INTRO'
SPLIT_WINDOW = 'PARTYDECK_FABLE3_SPLIT_WINDOW'
AUTOJOIN = 'PARTYDECK_FABLE3_AUTOJOIN'
MUTE_MUSIC = 'PARTYDECK_FABLE3_MUTE_MUSIC'
NEARBY_VOICE = 'PARTYDECK_FABLE3_NEARBY_VOICE'
JOIN_MODULE = 'partydeck-fable3-join.dll'
RELEASE = 'Fable3-Coop-v2.5.1'
URL = f'https://github.com/LunalFresh/Fable3-Coop/releases/download/v2.5.1/{RELEASE}.zip'
ARCHIVE_HASH = 'a22d4bab9de874ba7378c7c37e3336350d5024385f46f99f89937d5c13435eeb'
ARCHIVE_LIMIT = 4 * 1024**2
PAYLOAD = ('xlive.dll', 'XLiveLessNess/modules/xlln-fable-3.dll')
NAMES = {'j1': 'PartyDeck J1', 'j2': 'PartyDeck J2'}
DISPLAY_OPTIONS = {'fov': (-1, *FOV), 'text_scale': (0, *TEXT_SCALE), 'portrait_menu_scale': PORTRAIT_MENU_SCALE}
CHOICES = {**DISPLAY_OPTIONS, 'host_player': (1, 2), 'language': tuple(LANGUAGES)}
DEFAULTS = {'vsync': False, 'auto_join': True, 'skip_intro': False, 'music_j1_only': False, 'fov': -1, 'text_scale': 0,
            'portrait_menu_scale': 120, 'host_player': 1, 'nearby_voice': True, 'language': 'auto'}


def matches(rom):
    return bool(re.search(r'(?<![a-z0-9])fable[\s_.-]*(?:iii|3)(?![a-z0-9])', rom.stem, re.I))


def verified(contents):
    return hashlib.sha256(contents).hexdigest() == ARCHIVE_HASH


def archive_path(base):
    return base / 'dependencies' / f'{RELEASE}.zip'


def prepare_dependency(base):
    path = archive_path(base)
    regular_directory(path.parent)
    if path.is_file() and not path.is_symlink():
        with path.open('rb') as stream:
            if verified(stream.read(ARCHIVE_LIMIT + 1)):
                return
    print(tr('Fable III : téléchargement du mod coop v2.5.1.'), flush=True)
    with urlopen(URL, timeout=45) as response:
        contents = response.read(ARCHIVE_LIMIT + 1)
    if not verified(contents):
        raise ValueError(tr('Fable III : empreinte du mod coop v2.5.1 invalide.'))
    write_bytes(path, contents)


def config(name):
    lines = (
        '[XLLN-Config-Version:1.6.1.1]',
        'xlln_debug_log_level = 0x0000c73e',
        'xlive_hotkey_id_guide = 0x0024',
        'xlive_fps_limit = 60',
        'xlln_network_instance_base_port = 39000',
        'xlln_network_instance_port = 39001',
        'xlive_net_disable = 0',
        'xlive_xhv_engine_enabled = 1',
        'xlive_xhv_engine_voice_encoded_bitrate = 2400',
        'xlive_ignore_title_network_adapter = 1',
        'xlive_broadcast_address =',
        f'xlive_username_p1 = {name}',
        'xlive_user_live_enabled_p1 = 1',
        'xlive_user_online_enabled_p1 = 1',
        'xlive_user_auto_login_p1 = 1',
        'xlive_user_auto_login_p2 = 0',
        'xlive_user_auto_login_p3 = 0',
        'xlive_user_auto_login_p4 = 0',
    )
    return ('\r\n'.join(lines) + '\r\n').encode('ascii')


def check_regular(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(tr('Fable III : fichier privé invalide ({p0}).', p0=path))


def initial_video_options(width, height, vsync=False):
    # PCVideoOptionsApplet 1.0 uses this v3 schema for a new player.
    fields = [
        ('Version', 'uint', 3), ('AdapterOrdinal', 'uint', 0),
        ('ScreenResolutionX', 'int', width), ('ScreenResolutionY', 'int', height),
        ('Fullscreen', 'bool', 'True'), ('VSync', 'bool', str(vsync)),
    ]
    for name in ('TextureDetail', 'ModelDetail', 'WaterDetail', 'ShadowDetail',
                 'EffectsDetail', 'EnvironmentDetail', 'TreeDetail', 'DrawDistance'):
        fields.append((name, 'int', 2))
    fields.append(('Calibrated', 'bool', 'True'))
    values = ''.join(f'<{name} type="{kind}">{value}</{name}>' for name, kind, value in fields)
    return f'<VideoOptions>{values}</VideoOptions>'.encode('utf-8')


def wine_users(prefix, player):
    prefixes = [prefix]
    for folder in ('materialized-prefixes', 'compatdata', 'merged-prefixes'):
        root = player / 'umu-private' / folder
        if root.is_dir():
            for path in root.iterdir():
                prefixes.extend((path, path / 'pfx'))

    for candidate in prefixes:
        users = child(child(candidate, 'drive_c'), 'users')
        if not users.is_dir():
            continue
        for user in users.iterdir():
            if not user.is_dir() or user.name.casefold() in ('public', 'default', 'default user', 'all users'):
                continue
            yield user


def profile_name(config_path):
    match = re.search(r'^\s*xlive_username_p1\s*=\s*([A-Za-z0-9][A-Za-z0-9 _-]{0,14})[ \t]*$',
                      config_path.read_text(encoding='utf-8-sig', errors='replace'), re.M)
    return match[1].strip() if match else None


def configure_guest_music(player, xlln, config_path, mute):
    if player.name != 'j2':
        return
    name = profile_name(config_path)
    if not name:
        return
    directory = xlln
    for component in ('profile', 'title', '4D53090A', name):
        directory = child(directory, component)
        if directory.is_symlink() or not directory.is_dir():
            return
    settings = child(directory, '63E83FFF.dat')
    backup = directory / '.partydeck-music-volume'
    check_regular(settings)
    check_regular(backup)
    if not settings.is_file() or settings.stat().st_size != 112:
        return

    # Patch 2's title profile stores the music slider as a little-endian float
    # at byte 32. Adjacent mixer values and the rest of the profile are separate.
    contents = settings.read_bytes()
    if len(contents) != 112:
        return
    volume = contents[32:36]
    if not 0 <= struct.unpack('<f', volume)[0] <= 1:
        return
    silent = bytes(4)
    if mute:
        if volume == silent:
            return
        write_bytes(backup, volume)
        write_bytes(settings, contents[:32] + silent + contents[36:])
    elif backup.is_file():
        saved = backup.read_bytes()
        if len(saved) != 4 or not 0 <= struct.unpack('<f', saved)[0] <= 1:
            return
        if volume == silent:
            write_bytes(settings, contents[:32] + saved + contents[36:])
        backup.unlink()


def bind_saved_hero(prefix, player, bottle_prefixes, windows_saves, config_path):
    # v2.5.1 Profile-Id.ps1 derives the online save identity from the exact username.
    name = profile_name(config_path)
    if not name:
        return
    profile_id = f'{0x9000000000000 + crc32(name.encode("ascii")):X}'
    source = child(child(windows_saves, 'Fable 3'), profile_id)
    if source.resolve() != source or not any(p.is_file() and not p.is_symlink()
                                              for p in source.glob('*mainsave.bin')):
        return
    allowed = tuple(p.resolve() for p in (prefix, player, *PRIVATE_BINDS))
    if bottle_prefixes.resolve() == bottle_prefixes:
        allowed += (bottle_prefixes,)
    for user in wine_users(prefix, player):
        target = user
        for component in ('Saved Games', 'Lionhead Studios', 'Fable 3', profile_id):
            target = child(target, component)
        target = target.resolve()
        if target.is_dir() and source.samefile(target):
            continue
        if not any(target.is_relative_to(root) for root in allowed):
            continue
        target.mkdir(parents=True, exist_ok=True)
        subprocess.run(['mount', '--bind', str(source), str(target)], check=True)
        print(f'Fable III {player.name.upper()} · Saved Games · {source}', flush=True)


def split_fullscreen_setting(text, path, split_window):
    # Keep the original value alongside this player's private XML across restarts.
    saved = path.with_name('.partydeck-fullscreen')
    check_regular(saved)
    if not split_window and not saved.exists():
        return text
    pattern = r'(<Fullscreen\b[^>]*>\s*)(true|false|1|0)(\s*</Fullscreen>)'
    match = re.search(pattern, text, re.I)
    if split_window:
        if match:
            if match[2].lower() in ('false', '0'):
                return text
            if not saved.exists():
                write_bytes(saved, match[2].encode('ascii'))
            return text[:match.start(2)] + 'False' + text[match.end(2):]
        if '</VideoOptions>' in text and not re.search(r'<Fullscreen\b', text, re.I):
            if not saved.exists():
                write_bytes(saved, b'missing')
            return text.replace('</VideoOptions>', '<Fullscreen type="bool">False</Fullscreen></VideoOptions>', 1)
    elif match and match[2].lower() in ('false', '0'):
        original = saved.read_bytes()
        if original == b'missing':
            return text[:match.start()] + text[match.end():]
        if original.lower() in (b'true', b'1'):
            return text[:match.start(2)] + original.decode('ascii') + text[match.end(2):]
    return text


def apply_video_resolution(prefix, player, width, height, private_roots=(), vsync=False):
    """Update the game's own generated settings in the active player's Wine views."""
    allowed = tuple(path.resolve() for path in (prefix, player, *PRIVATE_BINDS))
    # These are the backing directories of this player's private bind mounts.
    # An absolute link in a bottle can name the backing directory directly.
    allowed += tuple(path for path in private_roots if path.is_absolute() and path.resolve() == path)
    files = set()
    for user in wine_users(prefix, player):
        roaming = child(child(user, 'AppData'), 'Roaming')
        legacy = child(user, 'Application Data')
        roots = (roaming, legacy) if roaming.is_dir() or not legacy.is_dir() else (legacy, roaming)
        targets = [child(child(child(root, 'Lionhead Studios'), 'Fable 3'), 'VideoOptions.xml')
                   for root in roots]
        existing = [path for path in targets if path.is_file()]
        for path in existing or targets[:1]:
            resolved = path.resolve()
            if any(resolved.is_relative_to(root) for root in allowed):
                files.add(resolved)
            else:
                print(tr('Fable III : chemin vidéo ignoré hors du dossier du joueur ({p0}).',
                         p0=resolved), flush=True)

    applied = 0
    split_window = os.environ.get(SPLIT_WINDOW) == '1'
    for path in sorted(files):
        before = path.read_bytes() if path.exists() else None
        text, encoding = decode(before if before is not None else initial_video_options(width, height, vsync))
        # Preserve the other graphics options, comments and XML layout.
        for axis, value in (('X', width), ('Y', height)):
            tag = f'ScreenResolution{axis}'
            pattern = rf'(<{tag}\b[^>]*>\s*)[0-9]+(\s*</{tag}>)'
            text, count = re.subn(pattern, lambda m: f'{m[1]}{value}{m[2]}', text)
            if count != 1:
                break
        else:
            text, count = re.subn(r'(<VSync\b[^>]*>\s*)(?:true|false|0|1)(\s*</VSync>)',
                                  lambda m: f'{m[1]}{vsync}{m[2]}', text, flags=re.I)
            if not count and not re.search(r'<VSync\b', text, re.I):
                text = text.replace('</VideoOptions>', f'<VSync type="bool">{vsync}</VSync></VideoOptions>', 1)
            text = split_fullscreen_setting(text, path, split_window)
            after = text.encode(encoding)
            if after != before:
                write_bytes(path, after)
            if not split_window:
                path.with_name('.partydeck-fullscreen').unlink(missing_ok=True)
            applied += 1
    return applied


SPEECH_STATE_SIZE = 2048  # Two matching records written by fable3-nearby-speech.lua.


def prepare_movie_audio(directory, player):
    if os.environ.get(MOVIE_ROLE) not in ('j1', 'j2'):
        return False
    shared = player / 'fable3-movie.state'
    check_regular(shared)
    if shared.stat().st_size != 128:
        return False
    # The game's private overlay is already mounted. Wine opens the mapping
    # beside the decoder adapter, even in a runner without a Z: drive.
    dll, state = (directory / name for name in ('pdmovie.dll', 'pdmovie.dat'))
    guild = player / 'fable3-guild.state'
    check_regular(guild)
    if guild.stat().st_size != SPEECH_STATE_SIZE:
        return False
    guild_target = directory / 'pdguild.dat'
    for path in (dll, state, guild_target):
        check_regular(path)
        if not path.exists():
            path.touch(exist_ok=False)
    bundled = Path(__file__).resolve().parent / 'plugins' / dll.name
    subprocess.run(['mount', '--bind', str(bundled), str(dll)], check=True)
    subprocess.run(['mount', '--bind', str(shared), str(state)], check=True)
    subprocess.run(['mount', '--bind', str(guild), str(guild_target)], check=True)
    return True


def prepare_game(directory, prefix, original, archive, player, peer, width, height, private_roots=(), vsync=False):
    player = regular_directory(player)
    directory = directory.resolve(strict=True)
    allowed = (prefix.resolve(), player, *(path.resolve() for path in PRIVATE_BINDS))
    if original.suffix.lower() in ('.pc', '.wine'):
        # The native launcher runs after PartyDeck has overlaid this directory.
        allowed += (original.resolve(),)
    safe_path(directory, allowed)
    executable = safe_path(child(directory, 'Fable3.exe'), allowed)
    if not executable.is_file():
        raise ValueError(tr('Fable III : Fable3.exe introuvable dans {p0}.', p0=directory))
    with executable.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != GAME_HASH:
            raise ValueError(tr('Fable III : le mod coop exige Fable3.exe 1.1.1.3 (Patch 2), empreinte {p0}.',
                                p0=GAME_HASH))
    if not safe_path(child(directory, 'FableLauncher.exe'), allowed).is_file():
        raise ValueError(tr('Fable III : FableLauncher.exe introuvable dans {p0}.', p0=directory))
    with archive.open('rb') as stream:
        contents = stream.read(ARCHIVE_LIMIT + 1)
    if not verified(contents):
        raise ValueError(tr('Fable III : empreinte du mod coop v2.5.1 invalide.'))

    # The upper is specific to co-op. The vanilla ROM and the usual player
    # overlay stay visible as the lower layer and receive no mod writes.
    area = regular_directory(player / ADAPTER)
    upper = regular_directory(area / 'upper')
    work = regular_directory(area / 'work')
    if any(re.search(r'[,\\:\n\r]', str(path)) for path in (directory, upper, work)):
        raise ValueError(tr('Fable III : chemin incompatible avec la vue privée.'))
    # Match the ROM's path spelling while writing only to the co-op upper.
    xlln = child(directory, 'XLiveLessNess')
    modules = child(xlln, 'modules')
    private_xlln = regular_directory(upper / xlln.name)
    private_modules = regular_directory(private_xlln / modules.name)
    destinations = (upper / child(directory, 'xlive.dll').name,
                    private_modules / child(modules, 'xlln-fable-3.dll').name)
    with ZipFile(BytesIO(contents)) as package:
        for relative, destination in zip(PAYLOAD, destinations):
            data = package.read(f'{RELEASE}/payload/{relative}')
            check_regular(destination)
            if not destination.is_file() or destination.read_bytes() != data:
                write_bytes(destination, data)

    bundled = Path(__file__).resolve().parent / 'plugins'
    adapter = upper / child(directory, 'pdnet.dll').name
    check_regular(adapter)
    content = (bundled / 'pdnet.dll').read_bytes()
    if not adapter.is_file() or adapter.read_bytes() != content:
        write_bytes(adapter, content)

    join_module = private_modules / JOIN_MODULE
    check_regular(join_module)
    if os.environ.get(AUTOJOIN) in ('j1', 'j2'):
        content = (bundled / JOIN_MODULE).read_bytes()
        if not join_module.is_file() or join_module.read_bytes() != content:
            write_bytes(join_module, content)
    elif join_module.exists():
        join_module.unlink()

    config_path = child(private_xlln, child(xlln, 'xlln-config-1.ini').name)
    check_regular(config_path)
    if not config_path.is_file():
        write_bytes(config_path, config(NAMES[player.name]))
    try:
        configure_guest_music(player, private_xlln, config_path, os.environ.get(MUTE_MUSIC) == '1')
    except (OSError, ValueError) as error:
        print(tr('Fable III : réglage de la musique de J2 ignoré ({p0}).', p0=error), flush=True)
    friends_path = child(private_xlln, child(xlln, 'friends.ini').name)
    check_regular(friends_path)
    if not friends_path.is_file():
        name = NAMES['j2' if player.name == 'j1' else 'j1']
        friends = f'[Friends]\r\nCount=1\r\n[Friend0]\r\nIP={peer}\r\nName={name}\r\nRelationship=0\r\n'
        write_bytes(friends_path, friends.encode('ascii'))

    subprocess.run(['mount', '-t', 'overlay', '-o',
                    f'lowerdir={directory},upperdir={upper},workdir={work}',
                    'overlay', str(directory)], check=True)
    if private_roots:
        bind_saved_hero(prefix, player, *private_roots, config_path)
    configure_video(prefix, player, width, height, private_roots, vsync)
    print(tr('Fable III {p0} : mod coop v2.5.1 prêt, partenaire LAN {p1}.',
             p0=player.name.upper(), p1=peer), flush=True)


def configure_video(prefix, player, width, height, private_roots, vsync):
    try:
        applied = apply_video_resolution(prefix, player, width, height, private_roots, vsync)
    except (OSError, ValueError, RuntimeError) as error:
        # Video settings are optional. A read-only or broken profile must not
        # prevent the verified co-op installation above from starting the game.
        print(tr('Fable III : réglage vidéo ignoré ({p0}).', p0=error), flush=True)
        applied = 0
    if applied:
        print(f'Fable III {player.name.upper()} · VideoOptions.xml · {width}x{height}', flush=True)
    else:
        print(tr('Fable III : lancement avec les options vidéo du jeu.'), flush=True)


def clear_requested_exit_markers(bottle, player, started_ns):
    clear_shutdown_markers(bottle / 'prefixes', player, started_ns=started_ns)


def clear_shutdown_markers(bottle_prefixes, player, *, active_prefix=None, started_ns=None):
    """Check the private backing stores and, before Wine starts, its actual game view."""
    suffix = 'drive_c/users/*/AppData/Roaming/Lionhead Studios/Fable 3/abnormal_shutdown.tmp'
    roots = [(bottle_prefixes, '*/*/'),
             (player / 'umu-private/materialized-prefixes', '*/'),
             (player / 'umu-private/merged-prefixes', '*/'),
             (player / 'umu-private/compatdata', '*/pfx/')]
    if active_prefix is not None:
        # Batocera also mounts the prefix below /var/run, a link to /run.
        roots.append((active_prefix.resolve(), ''))
    for root, pattern in roots:
        if root.resolve() != root:
            continue
        for path in root.glob(pattern + suffix):
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                continue
            try:
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_size:
                    continue
                if started_ns is not None and info.st_mtime_ns < started_ns:
                    continue
                path.unlink(missing_ok=True)
            except OSError as error:
                print(tr('Fable III : nettoyage du témoin d’arrêt impossible ({p0}).',
                         p0=error), flush=True)


def install_hook(base, original, player, bottle_prefixes, windows_saves):
    from partydeck_anchor import instrument_native
    from partydeck_profiles import atomic_write

    binary = shutil.which('batocera-wine')
    if not binary:
        raise RuntimeError(tr('batocera-wine introuvable.'))
    binary = Path(binary).resolve()
    hook = [sys.executable, str(base / 'partydeck_fable3.py'), str(original), str(archive_path(base)),
            str(bottle_prefixes), str(windows_saves)]
    replacement = player / 'batocera-wine-fable3'
    # A mount does not update the calling shell's current directory handle.
    # Re-enter the game directory before the native launcher starts Wine.
    # Batocera waits for wineserver after this game subshell. Its final status
    # can be zero even when the Wine command that started Fable failed.
    function = ('partydeck_fable3_prepare() {\n'
                f'    {shlex.join(hook)} "$@" && cd -- "$1" || return $?\n'
                '    if [[ -n ${PARTYDECK_FABLE3_PEER:-} ]]; then\n'
                '        if [[ ${WINEDEBUG:-} == -all ]]; then export WINEDEBUG="-all,err+seh,err+virtual"; fi\n'
                '        trap \'printf "Fable III [%s] Wine command exit=%d\\n" "${PARTYDECK_PRIVATE_PLAYER##*/}" "$?" >&2\' EXIT\n'
                '    fi\n'
                '}\n')
    lines = binary.read_text().splitlines(keepends=True)
    source = lines[0] + function + ''.join(lines[1:])
    source = instrument_native(source, ['partydeck_fable3_prepare'],
                               prefix_argument=True, dll_override='xlive=n,b' if os.environ.get(PEER) else None,
                               native_display=os.environ.get(SPLIT_WINDOW) == '1')
    atomic_write(replacement, source, 0o755)
    subprocess.run(['bash', '-n', str(replacement)], check=True)
    subprocess.run(['mount', '--bind', str(replacement), str(binary)], check=True)


if __name__ == '__main__':
    try:
        original, archive, bottles, saves, directory, prefix = map(Path, sys.argv[1:])
        player = Path(os.environ['PARTYDECK_PRIVATE_PLAYER'])
        peer = os.environ.get(PEER)
        vsync = os.environ.get(VSYNC) == '1'
        width = int(os.environ['PARTYDECK_PLAYER_WIDTH'])
        height = int(os.environ['PARTYDECK_PLAYER_HEIGHT'])
        clear_shutdown_markers(bottles, player, active_prefix=prefix)
        movie_audio = False
        if peer:
            prepare_game(directory, prefix, original, archive, player, IPv4Address(peer),
                         width, height, (bottles, saves), vsync)
            try:
                movie_audio = prepare_movie_audio(directory, player)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(tr('Fable III : son des vidéos indépendant ({p0}).', p0=error), flush=True)
        else:
            configure_video(prefix, player, width, height, (bottles, saves), vsync)
        split_window = os.environ.get(SPLIT_WINDOW) == '1'
        vertical = split_window and os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical'
        scale = portrait_scale(width, height, vertical)
        nearby_voice = bool(peer and os.environ.get(NEARBY_VOICE) == '1')
        guild_publisher = movie_audio and os.environ.get(MOVIE_ROLE) == 'j1'
        menu_scale = 0
        fallback_hud_scale = 100
        try:
            text_scale = int(os.environ.get('PARTYDECK_FABLE3_TEXT_SCALE', '100'))
            desired_menu = int(os.environ.get('PARTYDECK_FABLE3_PORTRAIT_MENU_SCALE', '120')) if scale != 1 else 100
            fallback_hud_scale = text_scale if text_scale in TEXT_SCALE else 100
            mount_game_image(directory, player, scale, os.environ.get(SKIP_INTRO) == '1',
                             text_scale, desired_menu, nearby_voice, split_movies=split_window, coop=bool(peer),
                             movie_audio=movie_audio, language=os.environ.get(LANGUAGE, 'auto'))
            fallback_hud_scale = 100
            if scale != 1:
                menu_scale = desired_menu
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            nearby_voice = guild_publisher = False
            print(tr('Fable III : réglage vidéo ignoré ({p0}).', p0=error), flush=True)
        try:
            mount_display(directory, int(os.environ.get('PARTYDECK_FABLE3_FOV', '0')),
                          fallback_hud_scale, menu_scale, nearby_voice or guild_publisher)
        except (OSError, ValueError, subprocess.SubprocessError, zlib.error) as error:
            print(tr('Fable III : réglages de caméra et de texte ignorés ({p0}).', p0=error), flush=True)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr, flush=True)
        sys.exit(1)
