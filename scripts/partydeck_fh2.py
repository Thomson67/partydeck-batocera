"""Forza Horizon 2 on Azimuth. Every change runs in a private PartyDeck view."""
import configparser
from hashlib import sha256
import io
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import secrets
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

from partydeck_i18n import get_language, tr

ADAPTER = 'fh2'
LABEL = 'Forza Horizon 2 · Horizon Connect'
LOADER = 'Forza_XB1_Extra_Options_0.6.1-Azimuth.zip'
CONNECT = 'Horizon-Connect-1.4.2.zip'
PLUGIN = 'HorizonConnect-PartyDeck.zip'
RUNNERS = Path('/userdata/system/wine/custom')
RUNNER = 'PARTYDECK_FH2_RUNNER'
RELAY = 'PARTYDECK_FH2_RELAY'
PORT = 5101
TITLE = '1a96545b'
HOST_MODES = {'choose': 3, 'freeroam': 1, 'roadtrip': 2, 'manual': 0}
GRID_MODES = ('random', 'last')
RIVALS = ('off', 'novice', 'easy', 'average', 'above_average', 'highly_skilled', 'expert', 'pro', 'unbeatable')
# Azimuth per-title keys. "keep" never writes a value, including when a
# launcher setting is missing or the monitor uses a non-standard refresh rate.
VIDEO = {
    'graphics': ('keep', 'low', 'default', 'high', 'ultra', 'custom'),
    'frame_rate': ('keep', '30', '60', '90', '120', '144', '165', '240'),
    'vsync': ('keep', 'off', 'on'),
    'antialiasing': ('keep', 'off', 'msaax2', 'msaax4'),
}
# Azimuth reads these per-title overrides after expanding the graphics preset.
GRAPHICS_DETAILS = frozenset({
    'shadow_detail', 'shadow_distance', 'shadow_redraw', 'reflections',
    'scenery_detail', 'car_detail', 'particles', 'motion_blur', 'texture_filtering',
})
EXE = 'forza_durango_release_final.exe'
WINMM_SHA256 = '97c3eec397b355431c61f7e9cdbe603d13db4290bb69c86c55e3806519811508'
MUTED_WINMM_SHA256 = 'e446776364bc0780474fce0fcabf4b5304e12336f7de92f216ad95c3b0dc246e'
DUALSENSE20_SHA256 = '7560cd14725105186b0d80b3eefb026ed40a03f8f09e20f86e4b6c2b6a0d96d5'


def matches(rom):
    # A combined "FH2 + Fast & Furious" ROM is usable, a standalone FnF is not.
    title = re.sub('[^a-z0-9+]', '', rom.stem.lower())
    title = re.split(r'\+(?=fast|fn?f|fh2|forzahorizon2)', title, maxsplit=1)[0].replace('+', '')
    return bool(re.search(r'(?:forzahorizon|^fh)2(?!\d)', title)) and not re.search(
        r'fast(?:and|n)?furious|5a9771a4|(?:2|presents)f(?:and|n)?f', title)


def defaults():
    return dict(names=[f'J{i}' for i in range(1, 9)], server='',
                skip_launcher=True, music_j1_only=True, auto_join=True, festival_fix=True,
                single_queue=True, auto_confirm=True, map_travel=False, traffic=False, native_events=True,
                host_mode='choose', rivals='off', grid_mode=GRID_MODES[0], **dict.fromkeys(VIDEO, 'keep'))


def server_address(value):
    if isinstance(value, str):
        value = value.strip().lower()
        if not value:
            return ''
        host, _, port = value.rpartition(':')
        labels = host.split('.')
        if (len(value) <= 120 and re.fullmatch('[0-9]{1,5}', port)
                and 0 < int(port) <= 65535
                and all(re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', s) for s in labels)):
            return value
    raise ValueError(tr('FH2 · Indiquez une adresse et un port, par exemple ami.ply.gg:12345.'))


def traffic_mode(value):
    # Older profiles stored True for continuous traffic, which can stall loading.
    if value is True or value == 'road':
        return 'road'
    if value is False:
        return False
    raise ValueError(tr('Réglages FH2 invalides.'))


def validate(options):
    data = defaults()
    if options is not None:
        if not isinstance(options, dict):
            raise ValueError(tr('Réglages FH2 invalides.'))
        data.update(options)
    if not all(isinstance(data[key], bool) for key in (
            'skip_launcher', 'music_j1_only', 'auto_join', 'festival_fix', 'single_queue',
            'auto_confirm', 'map_travel', 'native_events')):
        raise ValueError(tr('Réglages FH2 invalides.'))
    data['traffic'] = traffic_mode(data['traffic'])
    if (not isinstance(data['host_mode'], str) or data['host_mode'] not in HOST_MODES
            or data['rivals'] not in RIVALS or data['grid_mode'] not in GRID_MODES
            or any(data[key] not in choices for key, choices in VIDEO.items())):
        raise ValueError(tr('Réglages FH2 invalides.'))
    data['server'] = server_address(data['server'])
    names = data['names']
    if (not isinstance(names, list) or len(names) != 8
            or any(not isinstance(n, str) or not re.fullmatch(r'[\w .]{1,15}', n)
                   or n.strip() != n for n in names)):
        raise ValueError(tr('FH2 · Choisissez des noms de 1 à 15 caractères, sans symbole spécial.'))
    return data


def online(profile):
    return profile.get('adapter') == ADAPTER and profile.get('play_mode') == 'online'


def split_display(width, height, screen_count):
    """Virtual display for Azimuth. Gamescope still outputs the exact seat rectangle."""
    if screen_count <= 1:
        return None
    if width <= 0 or height <= 0:
        raise ValueError(tr('FH2 · Dimensions de la zone de jeu invalides.'))
    # Azimuth 1.0.4 selects the render height and derives width from the
    # display. Keep the same aspect even below 720p, e.g. 1920x540 -> 2560x720.
    render_height = min(4320, max(720, height + height % 2))
    render_width = 2 * max(1, (width * render_height + height) // (2 * height))
    return render_width, render_height


def compatible(path):
    launcher = path/'bin/wine'
    return (re.fullmatch(r'GE-Proton-?\d[\w.-]*-UMU', path.name, re.I)
            and (path/'proton').is_file() and launcher.is_file() and os.access(launcher, os.X_OK)
            and b'UMU_DIRECT_GAME' in launcher.read_bytes())


def select_runner(requested, directory=RUNNERS):
    candidates = [p for p in directory.glob('*-UMU') if compatible(p)]
    if not candidates:
        raise ValueError(tr('FH2 · Installez un GE-Proton-UMU avec UMU_DIRECT_GAME via UMU Runner Toolbox.'))
    # A per-game GE choice wins. An inherited Wine or non-GE runner cannot take over.
    return max(candidates, key=lambda p: (p.name == requested,
               tuple(map(int, re.findall(r'\d+', p.name))), p.name)).name


def provision(base, rom):
    from partydeck_dependencies import package
    from partydeck_profiles import selected_party_runner
    name = select_runner(selected_party_runner(rom))
    if not Path('/userdata/system/umu/umu-run').is_file():
        raise ValueError(tr('FH2 · Installez un GE-Proton-UMU avec UMU_DIRECT_GAME via UMU Runner Toolbox.'))
    for resource in (LOADER, CONNECT, PLUGIN):
        package(resource, base)
    print(f'PartyDeck FH2 · {name} · UMU_DIRECT_GAME=1', flush=True)
    return name


def sandbox(profile, network, index, runner):
    args = ['--setenv', RUNNER, runner, '--setenv', 'UMU_DIRECT_GAME', '1']
    if online(profile):
        if network is not None or index:
            raise ValueError(tr('FH2 · Le mode en ligne est réservé à un joueur sur ce PC.'))
        host = 'online'
    else:
        if network is None:
            raise ValueError(tr('FH2 · Réseau privé absent.'))
        host = network.address(0)
    return [*args, '--setenv', RELAY, host]


def use_single_queue(profile):
    return (profile.get('adapter') == ADAPTER and profile.get('play_mode') == 'split'
            and int(os.environ.get('PARTYDECK_SESSION_PLAYERS', '1')) > 1
            and profile[ADAPTER]['single_queue'])


def instrument(source, hook, skip_launcher=True, *, single_queue=False):
    from partydeck_anchor import instrument_native
    # Keep the existing autorun environment. The last assignments win even if
    # the solo profile explicitly disabled direct mode. Never change autorun.cmd.
    source = instrument_native(source, hook, prefix_argument=True, wine_argument=True,
                               native_display=True, dll_override='winmm=n,b')
    anchor = shlex.join(hook) + ' "$PWD" "${WINEPOINT:-${GAMENAME}}" "${WINE}" && '
    if source.count(anchor) < 6:
        raise ValueError(tr('FH2 · Lanceur Wine incompatible.'))
    # Replace even a solo command explicitly targeting Fast & Furious. Azimuth
    # takes a game alias on the command line and a title ID in azimuth.ini.
    args = ' --skip-launcher --game=fh2' if skip_launcher else ''
    env = ' UMU_DIRECT_GAME=1'
    if single_queue:
        # Test the descriptor-buffer fallback alongside the existing split
        # workaround. Keep the saved opt-out for both flags.
        # Expand only at the native launcher's final WINE_ENV assignment, so
        # an autorun.cmd override takes precedence over inherited flags. Never
        # interpolate the user's config into the shell script itself.
        env += r''' VKD3D_CONFIG="$(
            cfg=${VKD3D_CONFIG:-}
            for fh2_flag in single_queue no_descriptor_heap; do
                if [[ ! $cfg =~ (^|[,\;[:space:]])"$fh2_flag"($|[,\;[:space:]]) ]]; then
                    cfg="${cfg:+$cfg,}$fh2_flag"
                fi
            done
            printf %s "$cfg"
        )"'''
    return source.replace(anchor, anchor +
        'shopt -s nocaseglob && fh2_exe=([aA]zimuth.exe) && '
        f'WINE_CMD="${{fh2_exe[0]}}{args}" && '
        f'WINE_ENV+={shlex.quote(env)} && ')


def install_hook(base, player, rom, profile):
    from partydeck_profiles import atomic_write
    binary = Path(shutil.which('batocera-wine') or '/usr/bin/batocera-wine').resolve()
    hook = [sys.executable, str(base/'partydeck_fh2.py'), str(player), str(rom)]
    launcher = player/'batocera-wine-fh2'
    source = instrument(binary.read_text(), hook, profile[ADAPTER]['skip_launcher'],
                        single_queue=use_single_queue(profile))
    atomic_write(launcher, source, 0o755)
    subprocess.run(['bash', '-n', str(launcher)], check=True)
    subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)


def ini(data):
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=('=',))
    parser.optionxform = str
    encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    parser.read_string(data.decode(encoding))
    return parser


def section(parser, name):
    key = next((s for s in parser if s.casefold() == name.casefold()), name)
    if not parser.has_section(key):
        parser.add_section(key)
    return parser[key]


def update(group, **values):
    for k, v in values.items():
        key = next((s for s in group if s.casefold() == k.casefold()), k)
        group[key] = str(v)


def render(parser, encoding='utf-16'):
    stream = io.StringIO()
    parser.write(stream, space_around_delimiters=False)
    return stream.getvalue().replace('\n', '\r\n').encode(encoding)


def write_private(path, data):
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError(tr('FH2 · Chemin privé invalide ou redirigé.'))
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def fh2_build(exe):
    """All Azimuth titles use EXE. Match the same FH2 build as Horizon Connect."""
    with exe.open('rb') as binary:
        header = binary.read(4096)
    if len(header) < 64 or header[:2] != b'MZ':
        return False
    pe, = struct.unpack_from('<I', header, 60)
    return (64 <= pe <= len(header) - 264
            and header[pe:pe+6] == b'PE\0\0\x64\x86'
            and struct.unpack_from('<I', header, pe+8)[0] == 0x565501ed
            and struct.unpack_from('<I', header, pe+80)[0] == 0x03a18000)


def title_folder(directory, prefix, saved):
    """Match a configured FH2 folder inside this game's tree, or find a unique installation."""
    from partydeck_borderlands2 import child
    drive = prefix/'drive_c'
    in_c = directory.is_relative_to(drive)
    root = drive/directory.relative_to(drive).parts[0] if in_c and directory != drive else prefix
    if directory == drive or root == root.parent:
        raise ValueError(tr('FH2 · Chemin privé invalide ou redirigé.'))

    def valid(path):
        if not path.is_relative_to(root) or path.resolve() != path:
            return False
        mount = child(path, 'Mount')
        if not mount.is_dir() or mount.is_symlink():
            return False
        exe = child(mount, EXE)
        return exe.resolve() == exe and exe.is_file() and fh2_build(exe)

    configured = PureWindowsPath(saved.strip('"'))
    if saved and '..' not in configured.parts:
        if configured.drive.upper() == 'C:':
            candidate = drive.joinpath(*configured.parts[1:])
        elif configured.drive.upper() == 'Z:':
            candidate = Path('/').joinpath(*configured.parts[1:])
        else:
            candidate = directory.joinpath(*configured.parts) if not configured.anchor else None
        if candidate and valid(candidate):
            return candidate
    matches = set()
    for parent in {directory, root, directory.parent}:
        if not parent.is_relative_to(root):
            continue
        if valid(parent):
            matches.add(parent)
        for folder in parent.iterdir():
            if folder.is_symlink() or not folder.is_dir():
                continue
            if valid(folder):
                matches.add(folder)
    if len(matches) != 1:
        raise ValueError(tr('FH2 · Sélectionnez le dossier de Forza Horizon 2 1.0.0.64 dans Azimuth et lancez-le une fois en solo.'))
    return matches.pop()


def configure_azimuth(directory, prefix, name, *, player=None, display=None, video=None):
    from partydeck_borderlands2 import child
    from partydeck_umu import private_game_file
    data = child(directory, 'data')
    path = child(data, 'azimuth.ini')
    if data.resolve() != data or path.is_symlink() or not path.is_file():
        raise ValueError(tr('FH2 · Lancez d’abord FH2 en solo dans Azimuth et vérifiez le dossier du jeu.'))
    cfg = ini(path.read_bytes())
    title = section(cfg, 'title-' + TITLE)
    saved = next((v for k, v in title.items() if k.lower() == 'folder'), '')
    folder = title_folder(directory, prefix, saved)
    drive = prefix/'drive_c'
    windows = (PureWindowsPath('C:/', *folder.relative_to(drive).parts) if directory.is_relative_to(drive)
               else PureWindowsPath('Z:/', *folder.parts[1:]))
    update(title, folder=str(windows))
    launcher = section(cfg, 'launcher')
    update(launcher, game=TITLE, player_name=name)
    overrides = {k: video[k] for k in VIDEO if video and video.get(k, 'keep') != 'keep'}
    if overrides.get('graphics') in ('low', 'default', 'high', 'ultra'):
        # Let Azimuth expand the selected preset for this build. Only the
        # temporary FH2 section changes; custom and inherited details survive.
        for key in list(title):
            if key.casefold() in GRAPHICS_DETAILS:
                del title[key]
    update(title, **overrides)
    if display is not None:
        update(launcher, display='fullscreen')
        update(title, aspect='display', resolution=display[1])
    if display is not None or overrides:
        # A temporary INI also makes "keep" reversible for full-screen LAN
        # and online sessions, without changing the saved Azimuth profile.
        with private_game_file(player, path) as stream:
            stream.write(render(cfg))
        return path, folder
    # A full screen per player keeps the regular writable overlay.
    write_private(path, render(cfg))
    return None, folder


def stateflow_override(folder, name, transform):
    """Read one member of the verified FH2 title. Preserve encoding, BOM and line endings."""
    from partydeck_borderlands2 import child
    try:
        archive = child(child(child(folder, 'Mount'), 'media'), 'stateflow.zip')
        if archive.resolve() != archive or not archive.is_file():
            return None
        with ZipFile(archive) as source:
            found = [m for m in source.infolist() if m.filename.casefold() == name]
            if len(found) != 1 or found[0].file_size > 4 * 1024 * 1024:
                return None
            data = source.read(found[0])
        encoding = ('utf-16-le' if data.startswith((b'\xff\xfe', b'<\0')) else
                    'utf-16-be' if data.startswith((b'\xfe\xff', b'\0<')) else 'utf-8')
        result = transform(data.decode(encoding))
        return result.encode(encoding) if result else None
    except (OSError, ValueError, BadZipFile, RuntimeError):
        return None


def private_switch(xml):
    """Keep the direct first join. For a live session change, use FH2's silent handoff."""
    tags = visible_tags(xml)
    if 'pd_private_matchmake' in xml:
        return None

    def one(pattern, text):
        hits = list(re.finditer(pattern, text, re.S))
        return hits[0] if len(hits) == 1 else None

    # Derive a separate state from the installed game. Public matchmaking,
    # invites, Car Meets and Storm Island must keep their original flow.
    main = one(r'<state\s+id="matchmake"[^>]*>.*?</state>', tags)
    silent = one(r'<state\s+id="wait_for_join_session_without_confirmation"[^>]*>.*?</state>', tags)
    if not main or not silent or any(len(re.findall(r'<state\s', part[0])) != 1 for part in (main, silent)):
        return None
    steps = re.findall(r'<node\s+[^>]*?\bstate="([^"]+)"', silent[0])
    if steps[:5] != ['can_join_session', 'fire_matchmaking_join_session', 'global.wait_for_next_frame',
                     'wait_for_able_to_join_session', 'network.apply_online_feature_state_for_joining_limbo']:
        return None
    branch = one(r'<node\s+id="show_join_confirmation"\s+state="global.check_bool"\s+'
                 r'argument="\{show_join_confirmation\}"\s*>.*?</node>', main[0])
    wait = one(r'<node\s+id="_wait_for_join_session_confirmation"\s+state="(wait_for_join_session_confirmation)"',
               main[0])
    join = one(r'<node\s+id="_join_and_wait_for_session_join"\s+state="join_and_wait_for_session_join"\s+'
               r'start_join_state="join_matchmaking_found_session"', main[0])
    if not (branch and wait and join and branch.end() <= wait.start() < join.start()):
        return None
    # Keep the game's own targets, including the default fall-through when
    # the "true" exit is implicit. Reject unknown branch layouts.
    links = re.findall(r'<exit\s+id="([^"]+)"\s+target="([^"]+)"\s*/>', branch[0])
    expected = {'true': '_wait_for_join_session_confirmation', 'false': '_join_and_wait_for_session_join'}
    if (len(re.findall(r'<node\s', branch[0])) != 1 or len(links) != branch[0].count('<exit')
            or dict(links).get('false') != expected['false']
            or len(links) != len(dict(links)) or any(expected.get(k) != v for k, v in links)):
        return None
    copy = xml[main.start():main.end()]
    # Edit from right to left to preserve offsets in this state, comments
    # and all other event and failure transitions.
    gate = copy[branch.start():branch.end()]
    gate = re.sub(r'state="global.check_bool"\s+argument="\{show_join_confirmation\}"',
                  'state="network.is_in_network_session"', gate, count=1)
    gate = gate.replace('id="true"', 'id="in_network_session"').replace('id="false"', 'id="not_in_network_session"')
    copy = copy[:wait.start(1)] + 'wait_for_join_session_without_confirmation' + copy[wait.end(1):]
    copy = copy[:branch.start()] + gate + copy[branch.end():]
    copy = copy.replace('id="matchmake"', 'id="pd_private_matchmake"', 1)
    newline = '\r\n' if '\r\n' in xml else '\n'
    return xml[:main.end()] + newline + copy + xml[main.end():]


def private_matchmaking(xml):
    """Select the native automatic join for the two private mainland requests."""
    switch = private_switch(xml)
    targets = {'request_private_freeroam', 'request_private_road_trip'}
    edited = []

    def change(match):
        tag = match[0]
        if not tag.startswith('<node'):
            return tag
        attrs = dict(re.findall(r'\s(\w+)\s*=\s*"([^"]*)"', tag))
        key = attrs.get('start_matchmaking_state')
        if (key in targets and attrs.get('state') == 'matchmake'
                and attrs.get('wait_matchmaking_state') == 'wait_for_private_match_request'
                and attrs.get('show_join_confirmation') == 'true'):
            edited.append(key)
            if switch:
                return re.sub(r'(\sstate\s*=\s*")matchmake"', r'\g<1>pd_private_matchmake"', tag)
            return re.sub(r'(\sshow_join_confirmation\s*=\s*")true"', r'\g<1>false"', tag)
        return tag

    result = re.sub(r'<!--.*?-->|<!\[CDATA\[.*?\]\]>|<node\s[^>]*>', change, switch or xml, flags=re.S)
    if len(edited) == len(targets) and set(edited) == targets:
        return result
    return None


def visible_tags(xml):
    """Keep offsets stable when matching around comments and CDATA."""
    return re.sub(r'<!--.*?-->|<!\[CDATA\[.*?\]\]>', lambda m: ' ' * len(m[0]), xml, flags=re.S)


def map_destination(xml):
    """Keep the original travel state for Road Trip. Give the map a separate copy."""
    tags = visible_tags(xml)
    if 'pd_travel_from_map_view' in xml or 'WaitForFastTravelStreaming' not in tags:
        return None
    states = list(re.finditer(r'<state\s+id="fast_travel_to_position"\s*>.*?</state>', tags, re.S))
    if len(states) != 1:
        return None
    state = states[0][0]
    waits = list(re.finditer(r'<node\s+state="wait_for_fast_travel"\s*/>', state))
    place = 'state="place_player_car"'
    if (len(waits) != 1 or len(re.findall(r'<state\s', state)) != 1 or state.count(place) != 2
            or not state.index(place) < waits[0].start() < state.rindex(place) < state.find('state="post_fast_travel"')):
        return None
    original = xml[states[0].start():states[0].end()]
    local = '<node state="global.wait_for_streaming_around_local_human_car" />'
    copy = original[:waits[0].start()] + local + original[waits[0].end():]
    copy = copy.replace('id="fast_travel_to_position"', 'id="pd_travel_from_map_view"', 1)
    end = states[0].end()
    return xml[:end] + '\n' + copy + xml[end:]


def map_calls(xml):
    """Only the two map actions in pause.xml may call the alternate state."""
    calls = list(re.finditer(r'<node\s+id="fast_travel"\s+state="fast_travel\.(fast_travel_to_position)"',
                             visible_tags(xml)))
    if 'pd_travel_from_map_view' in xml or len(calls) != 2:
        return None
    for call in reversed(calls):
        xml = xml[:call.start(1)] + 'pd_travel_from_map_view' + xml[call.end(1):]
    return xml


def session_media(folder, automatic, travel):
    files = dict.fromkeys(('network_matchmaking.xml', 'fast_travel.xml', 'pause.xml'))
    if automatic:
        files['network_matchmaking.xml'] = stateflow_override(folder, 'network_matchmaking.xml', private_matchmaking)
    if travel:
        destination = stateflow_override(folder, 'fast_travel.xml', map_destination)
        calls = stateflow_override(folder, 'pause.xml', map_calls)
        if destination and calls:
            files['fast_travel.xml'], files['pause.xml'] = destination, calls
    return files


def mute_music(winmm):
    """Extra Options 0.6.1, fh2/audio_volume.c. Only edit the private DLL bytes."""
    # The Music VCA is bit 0 of desired_mutes. Start muted even before the
    # first options load. On every subsequent set_audio_options, keep bit 0
    # set regardless of the saved slider, leaving the other four bits alone.
    if sha256(winmm).hexdigest() != WINMM_SHA256:
        raise ValueError(tr('FH2 · Version audio incompatible. Désactivez « Musique uniquement pour J1 » ou réinstallez Extra Options 0.6.1.'))
    private = bytearray(winmm)
    private[0x25e05] = 1  # audio_volume_prepare_hooks: desired_mutes = 1
    private[0x25f90:0x25f93] = b'\xb0\x01\x90'  # setae al -> mov al, 1; nop
    return bytes(private)


def session_fixes(winmm, *, festival, events):
    """Apply the selected changes to a verified private Extra Options 0.6.1 copy."""
    if not (festival or events):
        return winmm
    verified = sha256(winmm).hexdigest() in (WINMM_SHA256, MUTED_WINMM_SHA256)
    if events:
        # EO's offline_events.c renames every activation, but its replacement
        # gates miss the network feature updates (see FH2MP's eo_routes.inc).
        # Let FH2 use its own activation names and its own online event list.
        # Keeping the stock query also excludes EO's two synthetic solo races.
        # Each row starts with site, original_call, destination (three RVAs).
        # Set destination = original_call so EO leaves these two calls alone.
        rows = ((0x7cacea, 0x30bda0, 0x810ce1),   # offline_events_route_gate
                (0x9ee766, 0x22c300, 0x9eea74))   # offline_events_extra_routes
        for site, original, redirect in rows:
            row = struct.pack('<III', site, original, redirect)
            if not verified or winmm.count(row) != 1:
                raise ValueError(tr('FH2 · Le correctif des épreuves nécessite Extra Options 0.6.1. Réinstallez cette version.'))
            winmm = winmm.replace(row, struct.pack('<III', site, original, original), 1)
    if not festival:
        return winmm
    # Extra Options 0.6.1, fh2/garage.c: return_garage_plan inserts this
    # pair in garage.xml even for a normal drive-in at the main festival.
    # Match the entire template, including its terminator. Space padding
    # preserves the XML length, other strings and all native game waits.
    frame = b'<node state="global.wait_one_frame" />'
    wait = b'<node state="global.wait_for_streaming" />'
    pair = frame + wait + b'\0'
    if not verified or winmm.count(pair) != 1:
        raise ValueError(tr('FH2 · Le correctif du festival nécessite Extra Options 0.6.1. Réinstallez cette version.'))
    return winmm.replace(pair, frame + b' ' * len(wait) + b'\0', 1)


def private_server_tile(cfg, address):
    """Offer the same relay in View/F12 as on the Social tiles."""
    servers = section(cfg, 'servers')
    party = section(cfg, 'PartyDeck')
    previous = party.pop('PrivateServer', '')
    # Horizon Connect 1.4.2 reads S1..S32, shows up to 12 and reorders them
    # after joining. Track only our own unchanged entry, never a slot number.
    slots = {k.lower(): k for k in servers if re.fullmatch(r'[sS]([1-9]|[12]\d|3[0-2])', k)}
    if previous:
        for key in slots.values():
            if servers[key] == f'PartyDeck LAN|{previous}':
                del servers[key]
                break
        # Older lists import LastJoin on first open, including after a mode switch.
        online = section(cfg, 'online')
        if previous != address and online.get('LastJoin') == previous:
            del online['LastJoin']
    if not address:
        return
    entries = [servers[k] for k in slots.values() if servers.get(k)]
    if len(entries) >= 12 or any(value.rpartition('|')[-1] == address for value in entries):
        return
    for i in range(1, 13):
        key = slots.get(f's{i}', f'S{i}')
        if not servers.get(key):
            servers[key] = f'PartyDeck LAN|{address}'
            party['PrivateServer'] = address
            break


def dualsense20(path):
    """Only enable the optional controller bridge on the known local proxy."""
    try:
        return (not path.is_symlink() and path.is_file() and path.stat().st_size < 1024 * 1024
                and sha256(path.read_bytes()).hexdigest() == DUALSENSE20_SHA256)
    except OSError:
        return False


def setup_plugins(area, archives, name, host, leader, server='', *, music_j1_only=True, auto_join=True,
                  host_mode='choose', auto_confirm=True, dualsense=False, split=False, traffic=False,
                  rivals='off', grid_mode=GRID_MODES[0]):
    """Each seat owns its INI, logs and server state. Refresh code from verified ZIPs."""
    from partydeck_bottles import regular_directory
    loader, mod, patch = archives
    with ZipFile(loader) as eo:
        winmm = eo.read('winmm.dll')
        options = ini(eo.read('FH2_ExtraOptions.ini'))
    if music_j1_only and not leader and host != 'online':
        winmm = mute_music(winmm)
    public = host == 'online'
    split = split and host == '192.168.247.11'
    split_host = split and leader
    road_traffic = split and traffic_mode(traffic) == 'road'
    update(section(options, 'Frontend'), EnableSocial=1)
    update(section(options, 'Content'), UnlockDLC=0, OfflineVIP=0, UnlockStormIslandCars=0)
    # EnableSocial only exposes the tab. Private sessions need Extra Options'
    # stock compatibility setting for Azimuth's offline multiplayer status.
    if public:
        update(section(options, 'Compatibility'), DisableParentalLocks=0)
    base = regular_directory(area/'mods'/'Forza Horizon 2')
    plugins = regular_directory(base/'Horizon Connect'/'plugins')
    settings = plugins/'HorizonConnect.ini'
    with ZipFile(mod) as hc:
        for info in hc.infolist():
            member = PurePosixPath(info.filename)
            if info.is_dir() or not member.parts or member.parts[0] != 'Horizon Connect':
                continue
            if '..' in member.parts or '\\' in info.filename or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(tr('FH2 · Archive Horizon Connect invalide.'))
            target = base/member
            if target in (settings, plugins/'HorizonConnect.dll'):
                continue
            regular_directory(target.parent)
            write_private(target, hc.read(info))
        template = hc.read('Horizon Connect/plugins/HorizonConnect.ini')
    with ZipFile(patch) as bundle:
        write_private(plugins/'HorizonConnect.dll', bundle.read('HorizonConnect-PartyDeck.dll'))
        with_rivals = leader and host == '192.168.247.11' and rivals != 'off'
        if leader and host == '192.168.247.11':
            server_dir = regular_directory(plugins/'HorizonConnect/server')
            control = f'{rivals} {grid_mode}' if with_rivals else 'off'
            write_private(server_dir/'partydeck-rivals.txt', control.encode('ascii'))
            if with_rivals:
                for script in ('pd_rivals.py', 'pd_routes.py'):
                    write_private(server_dir/script, bundle.read(script))
        if host == '192.168.247.11' and (auto_confirm or with_rivals or (split_host and road_traffic)):
            # The offer fallback uses the local session directory. The Split
            # host needs the road-traffic flag. Rivals need the solo UserInfo profiles.
            write_private(plugins/'HorizonConnect/server/fh2srv.py', bundle.read('fh2srv.py'))
        if leader and not public:
            # Only the private host answers activity queries. Restore the
            # upstream server from the main ZIP when switching to online.
            write_private(plugins/'HorizonConnect/server/relay.py', bundle.read('relay.py'))
            if host == '192.168.247.11':
                write_private(plugins/'HorizonConnect/server/roadtrip.py', bundle.read('roadtrip.py'))
            if split_host:
                write_private(plugins/'HorizonConnect/server/traffic.py', bundle.read('traffic.py'))
    if settings.is_symlink():
        raise ValueError(tr('FH2 · Chemin privé invalide ou redirigé.'))
    cfg = ini(settings.read_bytes() if settings.is_file() else template)
    # Keep the identity even when a new Proton version regenerates MachineGuid.
    player = section(cfg, 'xbl')
    if not player.get('Xuid', '').isdigit():
        update(player, Xuid=0x9000000000000 + 0x10000 + secrets.randbelow(0xfffffff))
        update(section(cfg, 'net'), LocalAddress='auto')
    update(player, Owner='', Gamertag=name)
    update(section(cfg, 'online'), AutoServer=1, OpenToLan=int(leader and not public),
           CheckUpdates=0, LocalPort=PORT)
    update(section(cfg, 'report'), Ask=0)
    address = server_address(server) if public else f'{host}:{PORT}'
    follow = auto_join and not leader and host == '192.168.247.11'
    start = HOST_MODES[host_mode] if leader and host == '192.168.247.11' else 0
    automated = bool(follow or start)
    update(section(cfg, 'PartyDeck'), Relay=address, AutoJoin=int(follow), HostMode=start,
           AutoConfirm=int(automated and auto_confirm), DualSense20=int(automated and dualsense),
           Split=int(split), NoTraffic=int(split_host and not road_traffic), RoadTraffic=int(road_traffic),
           French=int(get_language() == 'fr'))
    private_server_tile(cfg, '' if public else address)
    write_private(settings, render(cfg))
    return winmm, render(options, 'utf-8')


def mount_mods(directory, area, overrides):
    """Keep the directories checked by Extra Options on Azimuth's filesystem."""
    from partydeck_bottles import regular_directory
    from partydeck_borderlands2 import child

    # Wine reports a directory on another device as a reparse point. Binding
    # the runtime's mods/ over the game overlay disables the loader (error 267).
    # Use a sibling in this player's game overlay to hide any solo mods, and
    # cross devices only below the package, where the plugin keeps its state.
    mods = regular_directory(child(directory, 'mods'))
    view = regular_directory(directory/'.partydeck-fh2-mods')
    package = Path('Forza Horizon 2/Horizon Connect')
    private = area/'mods'/package
    regular_directory(view/package/'plugins')
    write_private(view/package/'mod.json', (private/'mod.json').read_bytes())
    # Horizon Connect has its own manifest-defined media directory. Use a
    # separate loose-media addon, on the same filesystem as the EO loader.
    flow = view/'Forza Horizon 2/PartyDeck/media/stateflow'
    if any(overrides.values()) or flow.exists():
        regular_directory(flow)
        for name, data in overrides.items():
            if data:
                write_private(flow/name, data)
            else:
                (flow/name).unlink(missing_ok=True)
    subprocess.run(['mount', '--bind', view, mods], check=True)
    plugins = mods/package/'plugins'
    subprocess.run(['mount', '--bind', private/'plugins', plugins], check=True)
    return mods, plugins


def prepare(base, player, rom, directory, prefix, wine):
    from partydeck_bottles import regular_directory
    from partydeck_borderlands2 import child
    from partydeck_dependencies import RESOURCES, ensure
    from partydeck_profiles import read_profile
    from partydeck_umu import game_stage, private_game_file, remember_game_mounts
    profile = read_profile(base, rom)
    # play_pc() uses a separate Wine bottle. Its game files live in GAMENAME.
    if rom.suffix.lower() == '.pc':
        prefix = rom.resolve(strict=True)
    host = os.environ.get(RELAY, '')
    runner = os.environ.get(RUNNER, '')
    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or not re.fullmatch(r'j[1-8]', player.name) or player.resolve() != player
            or game_stage(player) is None or profile.get('adapter') != ADAPTER
            or not directory.is_relative_to(prefix) or directory.resolve() != directory
            or online(profile) != (host == 'online')
            or host not in ('online', '192.168.247.11', '127.0.0.1')
            or (host == 'online' and player.name != 'j1')):
        raise ValueError(tr('FH2 · Chemin privé invalide ou redirigé.'))
    if (not runner or Path(runner).name != runner
            or Path(wine) not in (RUNNERS/runner/'bin/wine', RUNNERS/runner/'bin/wine64')
            or not compatible(RUNNERS/runner)):
        raise ValueError(tr('FH2 · GE-Proton-UMU avec UMU_DIRECT_GAME est obligatoire.'))
    azimuth = child(directory, 'azimuth.exe')
    if not azimuth.is_file() or azimuth.is_symlink():
        raise ValueError(tr('FH2 · Le dossier DIR de la commande de lancement doit contenir azimuth.exe.'))
    archives = [ensure(base, RESOURCES[k], fetch=False) for k in (LOADER, CONNECT, PLUGIN)]
    area = regular_directory(player/'fh2')
    settings = profile[ADAPTER]
    name = settings['names'][int(player.name[1:])-1]
    leader = player.name == 'j1'
    festival = profile['play_mode'] == 'split' and settings['festival_fix']
    automatic = (host == '192.168.247.11' and settings['auto_confirm']
                 and (settings['host_mode'] != 'manual' if leader else settings['auto_join']))
    width = int(os.environ.get('PARTYDECK_PLAYER_WIDTH', 0))
    height = int(os.environ.get('PARTYDECK_PLAYER_HEIGHT', 0))
    display = split_display(width, height, int(os.environ.get('PARTYDECK_SCREEN_PLAYERS', 1)))
    with remember_game_mounts(directory, player, azimuth.name) as remounted:
        temporary_ini, folder = configure_azimuth(directory, prefix, name, player=player, display=display, video=settings)
        if temporary_ini is not None:
            remounted.add(temporary_ini)
        split = host == '192.168.247.11' and profile['play_mode'] == 'split'
        media = session_media(folder, automatic, split and settings['map_travel'])
        # Never schedule an X press in addition to the native confirmation.
        confirmation = 'native' if media['network_matchmaking.xml'] else 'button' if automatic else 'manual'
        handoff = b'pd_private_matchmake' in (media['network_matchmaking.xml'] or b'').replace(b'\0', b'')
        winmm, options = setup_plugins(
            area, archives, name, host, leader, settings['server'],
            music_j1_only=settings['music_j1_only'], auto_join=settings['auto_join'],
            host_mode=settings['host_mode'], auto_confirm=confirmation == 'button',
            split=split, traffic=settings['traffic'], rivals=settings['rivals'], grid_mode=settings['grid_mode'],
            dualsense=host == '192.168.247.11' and dualsense20(child(directory, 'd3d12.dll')))
        events = host != 'online' and settings['native_events']
        winmm = session_fixes(winmm, festival=festival, events=events)
        remounted.update(mount_mods(directory, area, media))
        for filename, data in [('winmm.dll', winmm), ('FH2_ExtraOptions.ini', options)]:
            target = child(directory, filename)
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise ValueError(tr('FH2 · Chemin privé invalide ou redirigé.'))
            if not target.exists():
                target.touch(exist_ok=False)
            with private_game_file(player, target) as stream:
                stream.write(data)
            remounted.add(target)
    music = 'muted' if settings['music_j1_only'] and not leader else 'original'
    video = (f'tile={width}x{height} · render={display[0]}x{display[1]} · aspect=display'
             if display else 'display=original')
    video += ''.join(f' · {key}={settings[key]}' for key in VIDEO if settings[key] != 'keep')
    split_vkd3d = int(use_single_queue(profile))
    print(f"PartyDeck FH2 · {player.name} · {runner} · UMU_DIRECT_GAME=1 · {host} · "
          f"game={TITLE} · skip_launcher={int(settings['skip_launcher'])} · music={music} · "
          f"festival_fix={int(festival)} · single_queue={split_vkd3d} · no_descriptor_heap={split_vkd3d} · "
          f"confirm={confirmation} · handoff={int(handoff)} · map_travel={int(bool(media['pause.xml']))} · "
          f"rivals={settings['rivals'] if leader and host == '192.168.247.11' else 'off'} · "
          f"native_events={int(events)} · traffic={int(not split or bool(settings['traffic']))} · "
          f"road_traffic={int(split and settings['traffic'] == 'road')} · {video}", flush=True)


if __name__ == '__main__':
    try:
        player, rom, directory, prefix, wine = sys.argv[1:]
        prepare(Path(__file__).resolve().parent, Path(player), Path(rom),
                Path(directory).resolve(strict=True), Path(prefix).resolve(strict=True), wine)
    except Exception as error:
        print(f'PartyDeck FH2 · {error}', file=sys.stderr, flush=True)
        raise SystemExit(1)
