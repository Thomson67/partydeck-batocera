"""Dying Light (2015). Adapt existing settings inside a PartyDeck player only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from partydeck_borderlands2 import PRIVATE_BINDS, child, decode
from partydeck_i18n import tr
import partydeck_dying_hud as hud
import partydeck_dying_pad as pad

ADAPTER = 'dying-light'
LABEL = 'Dying Light · LAN'
GAME = 'DyingLightGame.exe'
CONFIG = 'NemirtingasEpicEmu.json'
# ExtraGameFov is relative to the game's base camera. Zero is a real override.
KEEP_FOV = -1
FOV_CHOICES = (KEEP_FOV, *range(0, 51, 5))
FOV_KEYS = ('horizontal_fov', 'vertical_fov')
DEFAULTS = {'private_lan': True, 'fit_resolution': True,
            'horizontal_fov': KEEP_FOV, 'vertical_fov': KEEP_FOV, 'dualsense': 'auto',
            'vertical_hud_scale': 140, 'vertical_text_scale': 160,
            'vertical_prompt_scale': hud.DEFAULT_PROMPTS}
HUD_CHOICES = {'vertical_hud_scale': hud.HUD_SCALES, 'vertical_text_scale': hud.TEXT_SCALES,
               'vertical_prompt_scale': hud.TEXT_SCALES}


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
    if (any(type(settings[k]) is not bool for k in ('private_lan', 'fit_resolution'))
            or settings['dualsense'] not in pad.CHOICES
            or any(type(settings[k]) is not int or settings[k] not in choices
                   for k, choices in HUD_CHOICES.items())
            or any(type(settings[k]) is not int or settings[k] not in FOV_CHOICES for k in FOV_KEYS)):
        raise ValueError(tr('Réglages de Dying Light invalides.'))
    return settings


def split_fov(options):
    # A dedicated screen and a grid have no horizontal/vertical pair.
    split = os.environ.get('PARTYDECK_SESSION_SPLIT')
    if os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2' and split in ('horizontal', 'vertical'):
        return options.get(f'{split}_fov', KEEP_FOV)
    return KEEP_FOV


def local_config(original, slot):
    """Preserve the host's account and the common app id. Never persist a guest id in the ROM."""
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


def prepare_lan(player, directory):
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
        edits.append((path, local_config(path.read_bytes(), slot)))
    for path, data in edits:
        bind_copy(player, path, data)
    role = 'host' if slot == 1 else 'guest'
    paths = ', '.join(str(path.relative_to(directory)) for path, _ in edits)
    print(f'{label} LAN: Nemirtingas {role}, enable_lan=true, private: {paths}', flush=True)


def proton_vertical(wine):
    # Use the actual runner chosen by batocera-wine, including per-ROM overrides.
    return ('wine-proton' in Path(wine).parts
            and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2'
            and os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical')


def borderless_video(data, width, height):
    """Use the nested desktop without negotiating an exclusive display mode."""
    text, codec = decode(data)
    newline = '\r\n' if '\r\n' in text or not text else '\n'
    # !-prefixed lines are declarations. Keep those, trailing comments and
    # every unrelated option, including the player's graphics quality.
    def set_option(names, value):
        nonlocal text
        option = re.compile(r'(?im)^([ \t]*)(?:' + names + r')[ \t]*\([^()\r\n]*\)(?=[ \t]*(?://|[\r\n]|\Z))')
        first = option.search(text)
        if first:
            text = option.sub(lambda m: m[1] + (value if m.start() == first.start() else ''), text)
        else:
            if text and not text.endswith(('\n', '\r')):
                text += newline
            text += value + newline

    set_option('Resolution', f'Resolution({width},{height})')
    set_option('WindowOffset', 'WindowOffset(0,0)')
    set_option('Fullscreen|Borderless', 'Borderless()')
    return text.encode(codec)


def resolution(original, width, height):
    # A previous FOV-only first run may have created an empty mount point.
    if not original:
        return f'Resolution({width},{height})\r\nFullscreen()\r\n'.encode('ascii')
    text, codec = decode(original)
    # Leave !Resolution(...) declarations, comments and other video options alone.
    text, count = re.subn(r'(?im)^([ \t]*Resolution[ \t]*\()[ \t]*\d+[ \t]*,[ \t]*\d+[ \t]*\)',
                          lambda m: f'{m[1]}{width},{height})', text)
    return text.encode(codec) if count == 1 else original


def extra_fov(original, value):
    """Update the active directive only, preserving !ExtraGameFov(f) and comments."""
    if value == KEEP_FOV:
        return original
    if type(value) is not int or value not in FOV_CHOICES:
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
    if fov != KEEP_FOV:
        label += f' ExtraGameFov={fov}'
    elif not fit:
        return
    targets = video_paths(prefix, player)
    if not targets:
        print(f'{label}, skipped (no private Documents directory)', flush=True)
    for path in targets:
        if not path.exists():
            # Keep the runner-specific mode and FOV in the temporary mount only.
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as new:
                if fit and not borderless:
                    new.write(resolution(b'', width, height))
            if fov == KEEP_FOV and not borderless:
                print(f'{label}, created private video.scr', flush=True)
                continue
        if path.is_file() and path.stat().st_size <= 256 * 1024:
            before = path.read_bytes()
            if borderless:
                after = borderless_video(before, width, height)
            else:
                after = resolution(before, width, height) if fit else before
            try:
                after = extra_fov(after, fov)
            except ValueError as error:
                print(f'{label}, FOV skipped ({error})', flush=True)
            if after != before or borderless:
                bind_copy(player, path, after)
                print(f'{label}, mounted private video.scr', flush=True)
            else:
                print(f'{label}, video.scr unchanged', flush=True)

    # Ask the supervisor to check the client on this seat’s Xwayland.
    if borderless and os.environ.get('PARTYDECK_EXIT_STATE'):
        state = Path(os.environ['PARTYDECK_EXIT_STATE'])
        if state.parent == player and re.fullmatch(r'session-[0-9a-f]{32}\.json', state.name):
            try:
                state.with_suffix('.dl-fit').open('xb').close()
            except FileExistsError:
                pass


def prepare(player, directory, prefix, fit, pc_content=None, fov=KEEP_FOV, wine='',
            hud_scale=0, text_scale=100, prompt_scale=hud.DEFAULT_PROMPTS):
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
    pad.mount_mod(player, directory)
    lan = os.environ.get('PARTYDECK_PRIVATE_LAN_IP')
    # Other splits and native resolution have no known portrait canvas.
    vertical = (fit and hud_scale and os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical'
                and os.environ.get('PARTYDECK_SESSION_PLAYERS') == '2'
                and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2')
    if lan or vertical:
        with remember_game_mounts(directory, player, exe.name) as remounted:
            if lan:
                try:
                    prepare_lan(player, directory)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    print(f'PartyDeck Dying Light {player.name.upper()} LAN: setup failed ({error})', flush=True)
            if vertical:
                target = hud.mount_hud(player, directory, hud_scale, text_scale, prompt_scale)
                if target is not None:
                    remounted.add(target)
    if fit or fov != KEEP_FOV:
        prepare_video(player, prefix, fit, fov, wine)


def join_workaround(base, player):
    """Only preload the Wine UDP fix in an isolated J2-J4 guest."""
    from partydeck_private_lan import verify_offline

    ip = os.environ.get('PARTYDECK_PRIVATE_LAN_IP')
    if player.name not in ('j2', 'j3', 'j4') or ip != '192.168.247.1' + player.name[1]:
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

    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or os.environ.get('PARTYDECK_SESSION_PLAYERS') not in ('2', '3', '4')):
        return
    fit = options['fit_resolution'] and os.environ.get('PARTYDECK_SCREEN_PLAYERS') in ('2', '3', '4')
    fov = split_fov(options)
    mode = os.environ.get(pad.MODE, '') if options.get('dualsense') != 'off' else ''
    if not mode and not fit and fov == KEEP_FOV and not os.environ.get('PARTYDECK_PRIVATE_LAN_IP'):
        return
    binary = Path(shutil.which('batocera-wine') or '/usr/bin/batocera-wine').resolve()
    launcher = player/'batocera-wine-dying-light'
    pc_content = str(rom.resolve()) if rom.suffix.lower() == '.pc' else '-'
    hook = [sys.executable, str(base/'partydeck_dying_light.py'), str(player), pc_content,
            *(str(options.get(key, DEFAULTS[key])) for key in HUD_CHOICES),
            str(fov), 'fit' if fit else 'native']
    try:
        source = binary.read_text()
        if mode:
            source = pad.configure_wine(source, mode)
        override = None
        if mode in pad.NATIVE:
            override = 'version=n,b'
        elif mode == 'virtual-x360':
            override = 'xinput1_3,xinput1_4=n,b'
        source = instrument_native(source, hook, prefix_argument=True,
                                   wine_argument=True, native_display=fit,
                                   dll_override=override,
                                   version_source=pad.loader(player, mode) if override else None,
                                   preload=join_workaround(base, player))
        atomic_write(launcher, source, 0o755)
        subprocess.run(['bash', '-n', str(launcher)], check=True)
        subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Dying Light: original launcher ({error})', flush=True)


if __name__ == '__main__':
    try:
        seat, content, hud_scale, text_scale, prompt_scale, fov, mode, game, prefix, wine = sys.argv[1:]
        prepare(Path(seat), Path(game).resolve(), Path(prefix).resolve(), mode == 'fit',
                None if content == '-' else Path(content), int(fov), wine,
                int(hud_scale), int(text_scale), int(prompt_scale))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Dying Light: launch settings unavailable ({error})', flush=True)
