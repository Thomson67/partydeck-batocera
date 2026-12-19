"""Dying Light (2015). Adapt existing settings inside a PartyDeck player only."""
from hashlib import sha256
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

from partydeck_borderlands2 import PRIVATE_BINDS, child, decode, write_bytes
from partydeck_i18n import tr
from partydeck_dying_log import debug
import partydeck_dying_hud as hud
import partydeck_dying_pad as pad

ADAPTER = 'dying-light'
LABEL = 'Dying Light · LAN'
GAME = 'DyingLightGame.exe'
CONFIG = 'NemirtingasEpicEmu.json'
# ExtraGameFov is relative to the game's base camera. Zero is a real override.
KEEP_FOV = -1
FOV_CHOICES = {'horizontal_fov': (*range(-25, 0, 5), KEEP_FOV, *range(0, 51, 5)),
               'vertical_fov': (KEEP_FOV, *range(0, 61, 5))}
SPLITS = ('horizontal', 'vertical')
DISPLAY_MODES = {'auto': 'Automatique', 'game': 'Réglages par défaut du jeu', 'custom': 'Personnalisé'}
HORIZONTAL_AUTO = {'horizontal_fov': KEEP_FOV, 'horizontal_hud_scale': 140,
                   'horizontal_text_scale': 160, 'horizontal_prompt_scale': 160}
HORIZONTAL_GAME = {'horizontal_fov': KEEP_FOV, 'horizontal_hud_scale': 0,
                   'horizontal_text_scale': 100, 'horizontal_prompt_scale': 100}
VERTICAL_AUTO = {'vertical_fov': 45, 'vertical_hud_scale': 140,
                 'vertical_text_scale': 160, 'vertical_prompt_scale': 160}
VERTICAL_GAME = {'vertical_fov': KEEP_FOV, 'vertical_hud_scale': 0,
                 'vertical_text_scale': 100, 'vertical_prompt_scale': 100}
LANGUAGES = {'keep': 'Réglage du jeu', 'fr': 'Français', 'en': 'Anglais', 'de': 'Allemand',
             'it': 'Italien', 'es': 'Espagnol', 'pl': 'Polonais', 'ru': 'Russe',
             'pt': 'Portugais brésilien', 'ja': 'Japonais', 'ko': 'Coréen',
             'zh': 'Chinois simplifié', 'zht': 'Chinois traditionnel', 'cs': 'Tchèque',
             'tr': 'Turc', 'el': 'Grec', 'nl': 'Néerlandais', 'th': 'Thaï'}
# DataBr, DataJp, DataCn and DataTw use the game's own pack suffix.
PACK_CODES = {'pt': 'Br', 'ja': 'Jp', 'zh': 'Cn', 'zht': 'Tw'}
HOST_ENV = 'PARTYDECK_DYING_HOST'
JOIN_ENV = 'PARTYDECK_DYING_AUTO_JOIN'
DEFAULTS = {'private_lan': True, 'host_player': 1, 'auto_join': False, 'language': 'keep',
            'horizontal_mode': 'auto', **HORIZONTAL_AUTO, 'vertical_mode': 'auto', **VERTICAL_AUTO}
HUD_FIELDS = {'hud_scale': hud.HUD_SCALES, 'text_scale': hud.TEXT_SCALES, 'prompt_scale': hud.TEXT_SCALES}
HUD_CHOICES = {f'{split}_{name}': choices for split in SPLITS for name, choices in HUD_FIELDS.items()}


def matches(rom):
    title = re.sub(r'[^a-z0-9]+', ' ', rom.stem.casefold()).strip()
    match = re.search(r'\bdying *light(?= |1\b|$)', title)
    if not match:
        return False
    suffix = title[match.end():].strip()
    return not (re.match(r'(?:2|ii)\b', suffix)
                or re.search(r'\b(?:stay *human|(?:the *)?beast|bad *blood)\b', suffix))


def validate(options):
    if options is None:
        return DEFAULTS.copy()
    if not isinstance(options, dict):
        raise ValueError(tr('Réglages de Dying Light invalides.'))
    settings = {**DEFAULTS, **options}
    settings.pop('dualsense', None)  # Legacy profiles now use the same per-player XInput bridge.
    legacy_fit = settings.pop('fit_resolution', True)
    if 'vertical_mode' not in options and VERTICAL_AUTO.keys() & options.keys():
        # Existing saves have no preset. Keep manual values and recognise
        # both the previous defaults and the tested 45° vertical layout.
        old = {key: settings[key] for key in VERTICAL_AUTO}
        if old not in (VERTICAL_AUTO, dict(VERTICAL_AUTO, vertical_fov=KEEP_FOV)):
            settings['vertical_mode'] = ('game' if not old['vertical_hud_scale']
                                         and old['vertical_fov'] == KEEP_FOV else 'custom')
    if 'horizontal_mode' not in options:
        # Older profiles shared the vertical preset, except for an always-active
        # horizontal FOV. Preserve both the last layout and any explicit offset,
        # including zero. Once saved, the two presets never inherit again.
        mode = settings['vertical_mode']
        source = settings
        if settings['horizontal_fov'] != KEEP_FOV:
            if mode != 'custom':
                source = VERTICAL_AUTO if mode == 'auto' else VERTICAL_GAME
            mode = 'custom'
        settings['horizontal_mode'] = mode
        for field in HUD_FIELDS:
            if f'horizontal_{field}' not in options:
                settings[f'horizontal_{field}'] = source[f'vertical_{field}']
    if (type(legacy_fit) is not bool or type(settings['private_lan']) is not bool
            or type(settings['host_player']) is not int or settings['host_player'] not in range(1, 5)
            or type(settings['auto_join']) is not bool
            or not isinstance(settings['language'], str) or settings['language'] not in LANGUAGES
            or any(not isinstance(settings[k], str) or settings[k] not in DISPLAY_MODES
                   for k in ('horizontal_mode', 'vertical_mode'))
            or any(type(settings[k]) is not int or settings[k] not in choices
                   for k, choices in (HUD_CHOICES | FOV_CHOICES).items())):
        raise ValueError(tr('Réglages de Dying Light invalides.'))
    return settings


def display_settings(options):
    settings = validate(options)
    for key, auto, game in (('horizontal_mode', HORIZONTAL_AUTO, HORIZONTAL_GAME),
                            ('vertical_mode', VERTICAL_AUTO, VERTICAL_GAME)):
        if settings[key] != 'custom':
            settings.update(auto if settings[key] == 'auto' else game)
    return settings


def split_display(settings):
    """Return the three HUD arguments and FOV for this player's actual viewport."""
    split = os.environ.get('PARTYDECK_SESSION_SPLIT')
    if (os.environ.get('PARTYDECK_SESSION_PLAYERS') != '1'
            and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2' and split in SPLITS):
        return (settings[f'{split}_hud_scale'], settings[f'{split}_text_scale'],
                settings[f'{split}_prompt_scale'], settings[f'{split}_fov'])
    return 0, 100, 100, KEEP_FOV


def language_command(command, language):
    """Preserve the launcher's quoting. Never append arguments to a shell pipeline."""
    if (language == 'keep' or language not in LANGUAGES or re.search(r'[\r\n|&;<>]', command)
            or not re.search(r"""(?i)(?:^|[\\/"' \t])DyingLightGame\.exe(?=["' \t]|$)""", command)):
        return command
    arg = '-forcelang=' + PACK_CODES.get(language, language.capitalize())
    existing = re.compile(r"""(?i)(?<!\S)(["']?)-forcelang(?:=|[ \t]+)["']?[\w-]+["']?(?=\s|$)""")
    if existing.search(command):
        return existing.sub(arg, command)
    return command.rstrip() + ' ' + arg


def auto_join_enabled(settings, count):
    return (2 <= count <= 4 and 1 <= settings['host_player'] <= count
            and settings['private_lan'] and settings['auto_join'])


def host_slot():
    value = os.environ.get(HOST_ENV, '1')
    return int(value) if value in ('1', '2', '3', '4') else None


def local_config(original, slot, language='keep'):
    """Preserve J1's account and the common app id. Never persist a guest id in the ROM."""
    if type(slot) is not int or slot not in range(1, 5):
        raise ValueError('invalid player')
    data = json.loads(original)
    if not isinstance(data, dict) or not any(k in data for k in ('epicid', 'productuserid', 'username')):
        raise ValueError('unknown Nemirtingas settings')
    def valid_id(key):
        value = data.get(key)
        pattern = r'(?:0x)?[0-9a-f]+' if key == 'epicid' else r'[0-9a-f]+'
        return isinstance(value, str) and re.fullmatch(pattern, value, re.I | re.ASCII)

    base = data['epicid'].lower() if valid_id('epicid') else 'local'
    # IDs must survive changing the number of seats, runner or screen order.
    # AppData saves may be keyed by account. Do not rotate IDs at each launch.
    if slot != 1 or not data.get('username'):
        data['username'] = f'PartyDeck J{slot}'
    for key in ('epicid', 'productuserid'):
        if slot == 1 and valid_id(key):
            continue
        source = base if key == 'epicid' else f"{data.get('appid', '')}/{data['epicid']}"
        seed = f'partydeck/dying-light/{source}/{slot}/{key}'
        data[key] = sha256(seed.encode('utf-8')).hexdigest()[:32]
    if language in LANGUAGES and language != 'keep':
        data['language'] = {'pt': 'pt-BR', 'zht': 'zh-TW', 'zh': 'zh-CN'}.get(language, language)
    data['enable_lan'] = True
    return (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def bind_copy(player, path, data):
    from partydeck_umu import private_game_file

    with private_game_file(player, path) as tmp:
        tmp.write(data)


def config_paths(directory):
    # Do not scan unrelated games, backup directories or the whole Wine prefix.
    folders = ((), ('DW',), ('bin',), ('x64',), ('bin', 'x64'), ('bin', 'Win64'))
    for parts in folders:
        folder = directory
        for part in parts:
            folder = child(folder, part)
            if folder.is_symlink() or not folder.is_dir():
                break
        else:
            for root in (folder, child(folder, 'nepice_settings')):
                if root.is_symlink() or not root.is_dir():
                    continue
                path = child(root, CONFIG)
                if not path.is_symlink() and path.is_file():
                    yield path


def prepare_lan(player, directory, language='keep'):
    from partydeck_private_lan import verify_offline

    verify_offline()
    slot = int(player.name[1:])
    paths = list(config_paths(directory))
    label = f'PartyDeck Dying Light {player.name.upper()}'
    if not paths:
        print(f'{label} LAN: {CONFIG} not found, using original network settings', flush=True)
        return
    edits = []
    for path in paths:
        if path.stat().st_size > 1024 * 1024:
            raise ValueError('oversized Nemirtingas settings')
        edits.append((path, local_config(path.read_bytes(), slot, language)))
    for path, data in edits:
        bind_copy(player, path, data)
    role = 'host' if slot == host_slot() else 'guest'
    paths = ', '.join(str(path.relative_to(directory)) for path, _ in edits)
    debug(f'{label} LAN: Nemirtingas {role}, enable_lan=true, private: {paths}')


def proton_vertical(wine):
    # Use the actual runner chosen by batocera-wine, including per-ROM overrides.
    return ('wine-proton' in Path(wine).parts
            and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2'
            and os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical')


def video_option(names):
    # Match the active command, never !declarations or commented examples.
    return re.compile(r'(?im)^([ \t]*)((?:' + names + r')[ \t]*\([^()\r\n]*\))'
                      r'([ \t]*(?:\r?\n|\Z)|(?=[ \t]*//))')


VIDEO_OPTIONS = {
    'resolution': video_option('Resolution'),
    'offset': video_option('WindowOffset'),
    'mode': video_option('Fullscreen|Borderless'),
    'fov': video_option('ExtraGameFov'),
}


def set_commands(text, pattern, commands):
    """Replace active directives in place, keeping comments and line endings."""
    remaining = iter(commands)
    newline = '\r\n' if '\r\n' in text or not text else '\n'

    def replace(match):
        item = next(remaining, None)
        if item is None:
            return match[1] if not match[3] else ''
        return match[1] + item + match[3]

    text = pattern.sub(replace, text)
    for item in remaining:
        if text and not text.endswith(('\n', '\r')):
            text += newline
        text += item + newline
    return text


def borderless_video(data, width, height):
    """Use the nested desktop without negotiating an exclusive display mode."""
    text, codec = decode(data)
    text = set_commands(text, VIDEO_OPTIONS['resolution'], [f'Resolution({width},{height})'])
    text = set_commands(text, VIDEO_OPTIONS['offset'], ['WindowOffset(0,0)'])
    text = set_commands(text, VIDEO_OPTIONS['mode'], ['Borderless()'])
    return text.encode(codec)


def resolution(original, width, height):
    if not original.strip():
        return f'Resolution({width},{height})\r\nFullscreen()\r\n'.encode('ascii')
    text, codec = decode(original)
    # Leave !Resolution(...) declarations, comments and other video options alone.
    text, count = re.subn(r'(?im)^([ \t]*Resolution[ \t]*\()[ \t]*\d+[ \t]*,[ \t]*\d+[ \t]*\)',
                          lambda m: f'{m[1]}{width},{height})', text)
    if (not count and not re.search(r'(?im)^[ \t]*Resolution\b', text)
            and re.search(r'(?im)^[ \t]*[a-z]\w*[ \t]*\(', text)):
        # A first launch with only a FOV override may not yet have a resolution.
        return set_commands(text, VIDEO_OPTIONS['resolution'], [f'Resolution({width},{height})']).encode(codec)
    return text.encode(codec) if count == 1 else original


def extra_fov(original, value):
    """Update the active directive only, preserving !ExtraGameFov(f) and comments."""
    if value == KEEP_FOV:
        return original
    if type(value) is not int or not any(value in choices for choices in FOV_CHOICES.values()):
        raise ValueError(tr('Réglages de Dying Light invalides.'))
    text, codec = decode(original)
    number = f'{value:.2f}'
    pattern = r'(?im)^([ \t]*ExtraGameFov[ \t]*\([ \t]*)[+-]?(?:\d+(?:\.\d*)?|\.\d+)([ \t]*\))'
    text, count = re.subn(pattern, lambda m: m[1] + number + m[2], text)
    if not count:
        if re.search(r'(?im)^[ \t]*ExtraGameFov\b', text):
            raise ValueError('unrecognized ExtraGameFov in video.scr')
        newline = '\r\n' if '\r\n' in text or not text else '\n'
        if text and not text.endswith(('\n', '\r')):
            text += newline
        text += f'ExtraGameFov({number}){newline}'
    return text.encode(codec)


def video_paths(prefix, player):
    from partydeck_fable3 import wine_users

    roots = (prefix, player, *(root.resolve() for root in PRIVATE_BINDS))
    existing, missing = [], []
    for user in wine_users(prefix, player):
        docs = [child(user, name) for name in ('Documents', 'My Documents')]
        for path in [p for p in docs if p.is_dir()] or [docs[0]]:
            path = path.resolve()
            for part in ('DyingLight', 'out', 'settings', 'video.scr'):
                if not any(path.is_relative_to(root) for root in roots):
                    break
                path = child(path, part)
                if path.is_symlink() and not path.exists():
                    break
                path = path.resolve()
            else:
                if any(path.is_relative_to(root) for root in roots):
                    (existing if path.exists() else missing).append(path)
    return list(dict.fromkeys(existing or missing))


def saved_video(snapshot, data, managed):
    """Keep only the pre-split display directives until their overrides end."""
    if snapshot.is_symlink():
        raise ValueError('redirected video settings snapshot')
    previous = {}
    if snapshot.exists():
        if not snapshot.is_file() or snapshot.stat().st_size > 256 * 1024:
            raise ValueError('invalid video settings snapshot')
        previous = json.loads(snapshot.read_bytes()) if data else {}
        if not isinstance(previous, dict) or previous.keys() - VIDEO_OPTIONS.keys():
            raise ValueError('unknown video settings snapshot')
    text, codec = decode(data)
    saved = {}
    for key, pattern in VIDEO_OPTIONS.items():
        if key in previous:
            original = previous[key]
            if not isinstance(original, list) or not all(
                    isinstance(item, str) and '\n' not in item and pattern.fullmatch(item) for item in original):
                raise ValueError('invalid saved video directive')
        else:
            original = [m[2] for m in pattern.finditer(text)]
        if key in managed:
            saved[key] = original
        elif key in previous:
            text = set_commands(text, pattern, original)
    restored = text.encode(codec) if previous.keys() - managed else data
    return restored, saved, previous


def prepare_video(player, prefix, fit, fov, wine=''):
    label = f'PartyDeck Dying Light {player.name.upper()} video:'
    if fit:
        width, height = (int(os.environ.get('PARTYDECK_PLAYER_' + axis, '0')) for axis in ('WIDTH', 'HEIGHT'))
        fit = 0 < width <= 16384 and 0 < height <= 16384
        if fit:
            label += f' {width}x{height}'
    borderless = fit and proton_vertical(wine)
    if borderless:
        label += ' wine-proton borderless'
    managed = set()
    if fit:
        managed.add('resolution')
    if borderless:
        managed.update(('offset', 'mode'))
    if fov != KEEP_FOV:
        label += f' ExtraGameFov={fov}'
        managed.add('fov')
    targets = video_paths(prefix, player)
    if not targets:
        print(f'{label}, skipped (no private Documents directory)', flush=True)
    for path in targets:
        if path.exists() and (not path.is_file() or path.stat().st_size > 256 * 1024):
            continue
        snapshot = path.with_name('.partydeck-video.json')
        if not managed and not snapshot.exists():
            continue
        before = path.read_bytes() if path.exists() else b''
        base, saved, previous = saved_video(snapshot, before, managed)
        if borderless:
            after = borderless_video(base, width, height)
        else:
            after = resolution(base, width, height) if fit else base
        try:
            after = extra_fov(after, fov)
        except ValueError as error:
            print(f'{label}, FOV skipped ({error})', flush=True)
        # Documents is already private and persistent. A file bind to /tmp
        # loses writes on exit and prevents the game replacing video.scr.
        # Only retire old overrides after the new file is safely in place.
        pending = previous | saved
        if pending != previous:
            write_bytes(snapshot, json.dumps(pending).encode('ascii'))
        if after != before:
            write_bytes(path, after)
        if not saved:
            snapshot.unlink(missing_ok=True)
        elif pending != saved:
            write_bytes(snapshot, json.dumps(saved).encode('ascii'))
        debug(f'{label} persistent private video.scr')

    # Ask the supervisor to check the client on this seat’s Xwayland.
    if borderless and os.environ.get('PARTYDECK_EXIT_STATE'):
        state = Path(os.environ['PARTYDECK_EXIT_STATE'])
        if state.parent == player and re.fullmatch(r'session-[0-9a-f]{32}\.json', state.name):
            try:
                state.with_suffix('.dl-fit').open('xb').close()
            except FileExistsError:
                pass


def prepare(player, directory, prefix, fit, pc_content=None, fov=KEEP_FOV, wine='',
            hud_scale=0, text_scale=100, prompt_scale=hud.DEFAULT_PROMPTS, language='keep'):
    from partydeck_umu import remember_game_mounts

    # Batocera mounts .pc game data outside its Wine prefix.
    allowed_game = directory.is_relative_to(prefix) or (
        pc_content is not None and pc_content.suffix.lower() == '.pc' and directory.is_relative_to(pc_content))
    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or not re.fullmatch('j[1-4]', player.name) or player.resolve() != player
            or not allowed_game or directory.resolve() != directory):
        raise ValueError('invalid Dying Light player context')
    exe = child(directory, GAME)
    if not exe.is_file() or exe.is_symlink():
        raise ValueError('DyingLightGame.exe not found in launch directory')
    if os.environ.get('PARTYDECK_SESSION_PLAYERS') == '1':
        # A single PartyDeck player can reuse J1's split-screen Documents.
        # Only undo outstanding display overrides, without any co-op mods.
        prepare_video(player, prefix, False, KEEP_FOV)
        return
    lan = os.environ.get('PARTYDECK_PRIVATE_LAN_IP')
    split_hud = (fit and hud_scale and os.environ.get('PARTYDECK_SESSION_SPLIT') in ('vertical', 'horizontal')
                 and (os.environ.get('PARTYDECK_SESSION_PLAYERS') == '2' or os.environ.get('PARTYDECK_TWO_PC') == '1')
                 and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2')
    if lan or split_hud or os.environ.get(pad.MODE) == 'virtual-x360':
        with remember_game_mounts(directory, player, exe.name) as remounted:
            pad.mount_mod(player, directory)
            if lan:
                try:
                    prepare_lan(player, directory, language)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    print(f'PartyDeck Dying Light {player.name.upper()} LAN: setup failed ({error})', flush=True)
            join = None
            count = os.environ.get('PARTYDECK_SESSION_PLAYERS')
            host = host_slot()
            if (lan and os.environ.get(JOIN_ENV) == '1' and count in ('2', '3', '4')
                    and host is not None and max(host, int(player.name[1])) <= int(count)
                    and lan == '192.168.247.1' + player.name[1]):
                join = 'host' if player.name == f'j{host}' else 'guest'
            if split_hud or join:
                target = hud.mount_hud(player, directory, hud_scale if split_hud else 0,
                                       text_scale, prompt_scale, join=join)
                if target is not None:
                    remounted.add(target)
    # Native display sessions may need to release previous split overrides.
    prepare_video(player, prefix, fit, fov, wine)


def join_workaround(base, player):
    """Only preload the Wine UDP fix in an isolated guest."""
    from partydeck_private_lan import verify_offline

    ip = os.environ.get('PARTYDECK_PRIVATE_LAN_IP')
    host = host_slot()
    if (host is None or not re.fullmatch('j[1-4]', player.name) or player.name == f'j{host}'
            or ip != '192.168.247.1' + player.name[1]):
        return None
    plugin = base/'plugins/DyingLight/lan-join.so'
    try:
        verify_offline()
        if not plugin.is_file():
            raise FileNotFoundError(plugin)
    except (OSError, RuntimeError) as error:
        print(f'PartyDeck Dying Light {player.name.upper()} LAN: join fix skipped ({error})', flush=True)
        return None
    return plugin


def install_hook(base, player, options, rom):
    from partydeck_anchor import instrument_native
    from partydeck_profiles import atomic_write

    count = os.environ.get('PARTYDECK_SESSION_PLAYERS')
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player) or count not in ('1', '2', '3', '4'):
        return
    # Even native launches must check for an earlier override after the
    # launcher has mounted the selected prefix and this seat's saves.
    multi = count != '1'
    options = display_settings(options)
    fit = multi and os.environ.get('PARTYDECK_SCREEN_PLAYERS') in ('2', '3', '4')
    display = split_display(options)
    mode = os.environ.get(pad.MODE, '') if multi else ''
    if mode not in ('virtual-x360', 'xinput'):
        mode = ''
    binary = Path(shutil.which('batocera-wine') or '/usr/bin/batocera-wine').resolve()
    launcher = player/'batocera-wine-dying-light'
    pc_content = str(rom.resolve()) if rom.suffix.lower() == '.pc' else '-'
    hook = [sys.executable, str(base/'partydeck_dying_light.py'), str(player), pc_content, options['language'],
            *map(str, display), 'fit' if fit else 'native']
    try:
        source = binary.read_text()
        if mode:
            source = pad.configure_wine(source, mode)
        override = 'xinput1_3,xinput1_4=n,b' if mode == 'virtual-x360' else None
        source = instrument_native(source, hook, prefix_argument=True,
                                   wine_argument=True, native_display=fit,
                                   dll_override=override,
                                   version_source=pad.loader(player) if override else None,
                                   preload=join_workaround(base, player) if multi else None)
        if options['language'] != 'keep':
            # Update only Batocera's game command, after parsing autorun.cmd.
            # The hook keeps all diagnostics on stderr in command mode.
            prefix = shlex.join(hook) + ' "$PWD" "${WINEPOINT:-${GAMENAME}}" "${WINE}"'
            if source.count(prefix + ' && ') != 6:
                raise RuntimeError('unrecognized game command')
            source = source.replace(prefix + ' && ', 'WINE_CMD=$(' + prefix + ' "$WINE_CMD") && ')
        atomic_write(launcher, source, 0o755)
        subprocess.run(['bash', '-n', str(launcher)], check=True)
        subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Dying Light: original launcher ({error})', flush=True)


if __name__ == '__main__':
    seat, content, language, hud_scale, text_scale, prompt_scale, fov, mode, game, prefix, wine, *command = sys.argv[1:]
    with redirect_stdout(sys.stderr if command else sys.stdout):
        try:
            prepare(Path(seat), Path(game).resolve(), Path(prefix).resolve(), mode == 'fit',
                    None if content == '-' else Path(content), int(fov), wine,
                    int(hud_scale), int(text_scale), int(prompt_scale), language)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f'PartyDeck Dying Light: launch settings unavailable ({error})', flush=True)
    if command:
        print(language_command(command[0], language), end='')
