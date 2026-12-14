"""Dying Light (2015). Adapt existing settings inside a PartyDeck player only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from partydeck_borderlands2 import PRIVATE_BINDS, child, decode
from partydeck_i18n import tr

ADAPTER = 'dying-light'
LABEL = 'Dying Light · LAN'
GAME = 'DyingLightGame.exe'
CONFIG = 'NemirtingasEpicEmu.json'
DEFAULTS = {'private_lan': True, 'fit_resolution': True}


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
    if not isinstance(options, dict) or any(type(options.get(k, True)) is not bool for k in DEFAULTS):
        raise ValueError(tr('Réglages de Dying Light invalides.'))
    return {**DEFAULTS, **options}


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
    # Wine can update the private copy. The mounted inode survives unlinking.
    with tempfile.NamedTemporaryFile(dir=player, prefix='.dying-light-') as tmp:
        tmp.write(data)
        tmp.flush()
        subprocess.run(['mount', '--bind', tmp.name, str(path)], check=True)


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


def resolution(original, width, height):
    text, codec = decode(original)
    # Leave !Resolution(...) declarations, comments and other video options alone.
    text, count = re.subn(r'(?im)^([ \t]*Resolution[ \t]*\()[ \t]*\d+[ \t]*,[ \t]*\d+[ \t]*\)',
                          lambda m: f'{m[1]}{width},{height})', text)
    return text.encode(codec) if count == 1 else original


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


def prepare_video(player, prefix):
    width, height = (int(os.environ.get('PARTYDECK_PLAYER_' + axis, '0')) for axis in ('WIDTH', 'HEIGHT'))
    if not (0 < width <= 16384 and 0 < height <= 16384):
        return
    label = f'PartyDeck Dying Light {player.name.upper()} video: {width}x{height}'
    targets = video_paths(prefix, player)
    if not targets:
        print(f'{label}, Gamescope only (no private Documents directory)', flush=True)
    for path in targets:
        if not path.exists():
            # Only seed a missing file in this player's private Wine view.
            # Exclusive creation protects any file created by Wine in the meantime.
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as new:
                new.write(f'Resolution({width},{height})\r\nFullscreen()\r\n'.encode('ascii'))
            print(f'{label}, created private video.scr', flush=True)
        elif path.is_file() and path.stat().st_size <= 256 * 1024:
            before = path.read_bytes()
            after = resolution(before, width, height)
            if after != before:
                bind_copy(player, path, after)
                print(f'{label}, mounted private video.scr', flush=True)
            else:
                print(f'{label}, video.scr unchanged', flush=True)


def prepare(player, directory, prefix, fit, pc_content=None):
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
    if os.environ.get('PARTYDECK_PRIVATE_LAN_IP'):
        with remember_game_mounts(directory, player, exe.name):
            try:
                prepare_lan(player, directory)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                print(f'PartyDeck Dying Light {player.name.upper()} LAN: setup failed ({error})', flush=True)
    if fit:
        prepare_video(player, prefix)


def install_hook(base, player, options, rom):
    from partydeck_anchor import instrument_native
    from partydeck_profiles import atomic_write

    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or os.environ.get('PARTYDECK_SESSION_PLAYERS') not in ('2', '3', '4')):
        return
    fit = options['fit_resolution'] and os.environ.get('PARTYDECK_SCREEN_PLAYERS') in ('2', '3', '4')
    if not fit and not os.environ.get('PARTYDECK_PRIVATE_LAN_IP'):
        return
    binary = Path(shutil.which('batocera-wine') or '/usr/bin/batocera-wine').resolve()
    launcher = player/'batocera-wine-dying-light'
    pc_content = str(rom.resolve()) if rom.suffix.lower() == '.pc' else '-'
    hook = [sys.executable, str(base/'partydeck_dying_light.py'), str(player), pc_content, 'fit' if fit else 'native']
    try:
        source = instrument_native(binary.read_text(), hook, prefix_argument=True, native_display=fit)
        atomic_write(launcher, source, 0o755)
        subprocess.run(['bash', '-n', str(launcher)], check=True)
        subprocess.run(['mount', '--bind', str(launcher), str(binary)], check=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Dying Light: original launcher ({error})', flush=True)


if __name__ == '__main__':
    try:
        seat, content, mode, game, wine = sys.argv[1:]
        prepare(Path(seat), Path(game).resolve(), Path(wine).resolve(), mode == 'fit',
                None if content == '-' else Path(content))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'PartyDeck Dying Light: launch settings unavailable ({error})', flush=True)
