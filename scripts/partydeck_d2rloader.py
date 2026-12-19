"""D2RLoader in PartyDeck's per-player Wine views."""
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
import tomllib
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from partydeck_borderlands2 import child, patch_ini, write_bytes
from partydeck_bottles import private_windows_paths
from partydeck_dependencies import RESOURCES, package
from partydeck_managed_mods import D2R_RUNTIME, D2R_WIDE_RUNTIME, ENV, verified
from partydeck_i18n import tr
from partydeck_lan import fullscreen_lan
from partydeck_l4d2 import safe_path


ADAPTER = 'd2rloader'
LABEL = 'Diablo II: Resurrected · D2RLoader LAN'
PORT = 4000
PLUGIN = 'd2rl-partydeck-lan.dll'
CORE_131 = '2a868d013d2e0830bd2d9e04b918b19e46a73cf726c833e70d089b948fdeb5a2'
ULTRAWIDE_PLUGIN = 'Ultrawide.dll'
ULTRAWIDE_LOADER = '93021dad48533bcfca8a95c69a0cc00cdb9008a3ce6ceba1d04c7aca71985a10'
ULTRAWIDE_PACKAGE = 'Ultrawide-1.3.5+rev.3-PyreFly.zip'
LOADER_ARCHIVE = 'D2RLoader-1.3.1-beta.zip'
LOADER_FILES = {
    'D2RLoader.exe': ULTRAWIDE_LOADER,
    'D2RCore.dll': CORE_131,
    'd2rloader.mpq': '1f02aa4e3179cb8a8417125160aa3ef18003ea81ee1a4f54e0a76fd3f22d933b',
}
CORE_141 = '2d6a9b406ebc3d10f8e7e07e248406274c2fce5a04a0118a0e97f4ed14fd3ec9'
FILES_141 = {
    'D2RLoader.exe': 'd8d59687b0a10a477764362e76f14f417bbce6d837bdbbcf51d5488c2fb98330',
    'D2RCore.dll': CORE_141,
    'd2rloader.mpq': '899d6cec1791a97d94997203b4c20afb7b94194a9dc0f2c4540914710668e882',
}
CORE_140 = 'ee2ad5b74b4c2bd2bb76b7dbcf3a6c24e7bb5bad005987995655ccd8e4517d2a'
FILES_140 = {
    'D2RLoader.exe': 'ebca4731f2a9e0115b50efe397b0c4028c40d1f0da9f4d75905c0350ce2d12a5',
    'D2RCore.dll': CORE_140,
    'd2rloader.mpq': '7051907880932fb9dd88a40ee094ed05902bb378fc472cfb785f6da59584b121',
}
ULTRAWIDE_140 = 'Ultrawide-1.4.0+rev.0-PyreFly.zip'
RESOLUTION_SCALES = {str(scale): scale for scale in range(50, 201, 5)}
TOGGLE_CHOICES = {'keep': 'Réglage du jeu', 'on': 'Activé', 'off': 'Désactivé'}
TOGGLE_VALUES = {'off': 0, 'on': 1}
LANGUAGES = {
    'keep': 'Réglage du jeu', 'default': 'Langue par défaut du lanceur',
    'frFR': 'Français', 'enUS': 'Anglais', 'deDE': 'Allemand', 'itIT': 'Italien',
    'esES': 'Espagnol', 'esMX': 'Espagnol (Amérique latine)', 'ptBR': 'Portugais brésilien',
    'plPL': 'Polonais', 'ruRU': 'Russe', 'jaJP': 'Japonais', 'koKR': 'Coréen',
    'zhCN': 'Chinois simplifié', 'zhTW': 'Chinois traditionnel',
}
LANGUAGE_FIELDS = ('text_locale', 'audio_locale')
DISPLAY_CHOICES = {
    'legacy_resolution': {'keep': 'Réglage du jeu', '640x480': '640×480', '800x600': '800×600'},
    'large_font': TOGGLE_CHOICES,
    'chat_font': {'keep': 'Réglage du jeu', 'small': 'Petite', 'medium': 'Moyenne',
                  'large': 'Grande', 'extra_large': 'Très grande'},
    'automap': {'keep': 'Réglage du jeu', 'left': 'Minicarte en haut à gauche',
                'right': 'Minicarte en haut à droite', 'full': 'Carte en plein écran'},
    'ultrawide_hud': {'keep': 'Réglage du jeu', 'centered': 'Centré', 'full': 'Pleine largeur'},
    'resolution_scale': {'keep': 'Réglage du jeu', **{key: f'{scale} %' for key, scale in RESOLUTION_SCALES.items()}},
    'anti_aliasing': {'keep': 'Réglage du jeu', 'off': 'Désactivé', 'fxaa': 'FXAA',
                      'smaa': 'SMAA', 'taa': 'TAA'},
    'graphics_preset': {'keep': 'Réglage du jeu', 'low': 'Bas', 'medium': 'Moyen',
                        'high': 'Élevé', 'very_high': 'Très élevé'},
    'dynamic_resolution': TOGGLE_CHOICES,
    'vsync': TOGGLE_CHOICES,
}
ZOOM_STEPS = tuple(range(9))
TEXT_SCALES = tuple(range(75, 136, 5))
HUD_VALUES = {
    'hudScale': (100, 110, 120, 130), 'potionScale': (100, 105, 110, 115),
    'promptScale': (100, 115, 125, 135), 'hudBottomGap': (0, 6, 10, 14),
    'panelScale': (100, 105, 108, 110), 'menuTextFit': ('original', 'adjusted', 'compact'),
    'menuLayout': ('original', 'wide'),
}
HUD_HORIZONTAL = dict(zip(HUD_VALUES, (120, 110, 125, 6, 108, 'adjusted', 'wide')))
HUD_STOCK = dict(zip(HUD_VALUES, (100, 100, 100, 0, 100, 'original', 'original')))
HUD_PRESETS = {
    'small': {'text_scale': 110, **dict(zip(HUD_VALUES, (100, 100, 100, 6, 100, 'adjusted', 'wide')))},
    'medium': {'text_scale': 115, **dict(zip(HUD_VALUES, (110, 105, 115, 6, 105, 'adjusted', 'wide')))},
    'large': {'text_scale': 125, **HUD_HORIZONTAL},
    'extra_large': {'text_scale': 135, **dict(zip(HUD_VALUES, (130, 115, 135, 10, 110, 'adjusted', 'wide')))},
}
HUD_PROFILES = ('auto', 'stock', *HUD_PRESETS, 'custom')
HUD_MANIFEST = 'partydeck-hud-options.json'
D2RMM_BACKUP = '.partydeck-default-mod.json'
DISPLAY_RESET_STAMP = '.partydeck-d2r-display-reset'
HORIZONTAL_BACKUP = '.partydeck-d2r-horizontal.json'
HORIZONTAL_DEFAULTS = {
    'legacy_resolution': '640x480', 'fine_zoom': 3, 'automap': 'right',
    'large_font': 'on', 'chat_font': 'medium',
}
HORIZONTAL_STOCK = dict.fromkeys(HORIZONTAL_DEFAULTS, 'keep') | {'fine_zoom': 0}
MUSIC_VOLUME = 'Music Volume'
MUSIC_BACKUP = '.partydeck-d2r-music.json'
TEXT_LAYOUTS = (
    '_profilehd.json', '_profilelv.json',
    'controller/_profilehd.json', 'controller/_profilelv.json',
    'mainmenupanelhd.json', 'mainmenubuttonribbonhd.json', 'characterselectpanelhd.json',
    'gameplayoptionspanelhd.json', 'pauselayouthd.json', 'chatpanelhd.json', 'hudpanelhd.json',
    'questlogspeechpanelhd.json', 'tooltipspanelhd.json',
    'controller/mainmenupanelhd.json', 'controller/mainmenubuttonribbonhd.json',
    'controller/characterselectpanelhd.json', 'controller/pauselayouthd.json',
    'controller/controlleroverlayhd.json', 'controller/tooltipspanelhd.json',
    'controller/questlogspeechpanelhd.json', 'controller/hudmonsterhealthhd.json',
    'controller/pc/hudmonsterhealthhd.json',
)
FONT_SIZE = re.compile(r'(?:^pointSize$|fontSize$|^StyleNPCDialogueSize$|'
                       r'^ChatFontSize(?:Small|Medium|Large|ExtraLarge)$)', re.IGNORECASE)
DISPLAY_VALUES = {
    'legacy_resolution': ('Game Resolution', {'640x480': 0, '800x600': 1}),
    'large_font': ('Low Vision Mode', {'off': 0, 'on': 1}),
    'chat_font': ('Chat Font Size', {'small': 0, 'medium': 1, 'large': 2, 'extra_large': 3}),
    'automap': ('AutoMapMode', {'full': 0, 'left': 1, 'right': 2}),
    'resolution_scale': ('Resolution Scale', RESOLUTION_SCALES),
    'anti_aliasing': ('Anti Aliasing', {'off': 0, 'fxaa': 1, 'smaa': 2, 'taa': 3}),
    'graphics_preset': ('Graphic Presets', {'low': 0, 'medium': 1, 'high': 2, 'very_high': 3}),
    'dynamic_resolution': ('Dynamic Resolution Scaling', TOGGLE_VALUES),
    'vsync': ('VSync', TOGGLE_VALUES),
}
# The preset selector and its individual quality values are stored separately.
GRAPHICS_QUALITY = {
    'Texture Quality': (2, 3, 4, 4), 'Texture Anisotropy': (0, 1, 2, 4),
    'Ambient Occlusion Quality': (1, 2, 3, 4), 'Character Detail': (2, 3, 4, 5),
    'Environment Detail': (2, 3, 4, 5), 'Atmospherics Quality': (2, 3, 4, 4),
    'Transparency Quality': (3, 3, 3, 4), 'Shadow Quality': (1, 2, 3, 4),
    'Vfx Quality': (0, 1, 2, 4), 'Vfx Lighting Quality': (0, 1, 2, 2),
}
DISPLAY_RESET_KEYS = GRAPHICS_QUALITY.keys() | {key for key, _ in DISPLAY_VALUES.values()}
HORIZONTAL_SETTINGS = {DISPLAY_VALUES[key][0] for key in HORIZONTAL_DEFAULTS if key in DISPLAY_VALUES}
WINDOWS_SAVES = Path('/userdata/saves/windows')


def matches(rom):
    name = re.sub(r'[^a-z0-9]', '', rom.stem.casefold())
    return name.startswith('d2r') or 'diabloiiresurrected' in name or 'diablo2resurrected' in name


def defaults():
    return {'automatic': True, 'horizontal_ultrawide': True, 'fine_zoom': 0,
            'text_scale': 0, 'hud_mode': 'auto', 'display_reset': '',
            'music_j1_only': True, **HUD_HORIZONTAL, **dict.fromkeys(LANGUAGE_FIELDS, 'keep'),
            **{key: next(iter(choices)) for key, choices in DISPLAY_CHOICES.items()},
            'ultrawide_hud': 'full', 'horizontal': HORIZONTAL_DEFAULTS.copy()}


def restore_display_defaults(options):
    return options | dict.fromkeys(DISPLAY_CHOICES, 'keep') | {
        'horizontal_ultrawide': False, 'fine_zoom': 0, 'text_scale': 100, 'hud_mode': 'stock',
        'horizontal': HORIZONTAL_STOCK.copy(),
        **HUD_STOCK,
        'display_reset': uuid4().hex,
    }


def validate(options):
    if options is None:
        return defaults()
    if not isinstance(options, dict):
        raise ValueError(tr('Réglages D2RLoader invalides.'))
    values = {key: options.get(key, default) for key, default in defaults().items()}
    if values['anti_aliasing'] == 'smaa_t2x':
        values['anti_aliasing'] = 'taa'
    if 'hud_mode' not in options and values['text_scale'] == 100:
        values['text_scale'] = 0  # Previous profiles saved the old default explicitly.
    if (any(type(values[key]) is not bool for key in ('automatic', 'horizontal_ultrawide', 'music_j1_only'))
            or type(values['fine_zoom']) is not int or values['fine_zoom'] not in ZOOM_STEPS
            or type(values['text_scale']) is not int or values['text_scale'] not in (0, *TEXT_SCALES)
            or values['hud_mode'] not in (*HUD_PROFILES, 'original')
            or not isinstance(values['display_reset'], str)
            or (values['display_reset'] and not re.fullmatch(r'[0-9a-f]{32}', values['display_reset']))
            or any(type(values[key]) is not type(choices[0]) or values[key] not in choices
                   for key, choices in HUD_VALUES.items())
            or any(not isinstance(values[key], str) or values[key] not in choices
                   for key, choices in DISPLAY_CHOICES.items())
            or any(not isinstance(values[key], str) or values[key] not in LANGUAGES for key in LANGUAGE_FIELDS)):
        raise ValueError(tr('Réglages D2RLoader invalides.'))
    if 'horizontal' not in options:
        # Older profiles stored one set of display choices for every layout.
        previous = {key: values[key] for key in HORIZONTAL_DEFAULTS}
        if previous == HORIZONTAL_STOCK and not values['display_reset'] and values['hud_mode'] == 'auto':
            if values['ultrawide_hud'] == 'keep':
                values.update(horizontal_ultrawide=True, ultrawide_hud='full')
        elif (previous in (HORIZONTAL_DEFAULTS, HORIZONTAL_DEFAULTS | {'legacy_resolution': '800x600'})
              and values['horizontal_ultrawide'] and values['ultrawide_hud'] == 'full'):
            # Keep the saved horizontal preset (including the old 800x600 one) out of other layouts.
            values.update(HORIZONTAL_STOCK, horizontal=previous)
        else:
            values['horizontal'].update({key: options[key] for key in HORIZONTAL_DEFAULTS if key in options})
    horizontal = values['horizontal']
    if (not isinstance(horizontal, dict) or horizontal.keys() != HORIZONTAL_DEFAULTS.keys()
            or type(horizontal['fine_zoom']) is not int or horizontal['fine_zoom'] not in ZOOM_STEPS
            or any(not isinstance(horizontal[key], str) or horizontal[key] not in DISPLAY_CHOICES[key]
                   for key in horizontal if key != 'fine_zoom')):
        raise ValueError(tr('Réglages D2RLoader invalides.'))
    values['horizontal'] = horizontal.copy()
    return values


def screen_options(options, players, horizontal):
    return options | options['horizontal'] if players == 2 and horizontal else options


def resolve_hud(options, players, horizontal):
    compact = players >= 3 or (players == 2 and horizontal)
    mode = options['hud_mode']
    if mode == 'auto':
        mode = 'large' if compact else 'stock'
    if mode in HUD_PRESETS:
        return options | HUD_PRESETS[mode] | {'hud_mode': 'custom'}
    if mode == 'stock':
        return options | HUD_STOCK | {'hud_mode': 'stock', 'text_scale': 100}
    return options | {'text_scale': options['text_scale'] or (125 if compact and mode == 'custom' else 100)}


def ultrawide_mode(width, height):
    if width * 9 <= height * 19:
        return None
    render_height = max(height, 720)
    render_width = min(width * render_height // height, render_height * 32 // 9)
    return render_width, render_height


def lan_runtime(wide_requested, *, hosting, peer):
    """Choose one loader for the session, independently of local display hooks."""
    if peer is None:
        # An early host cannot change its loader when a split guest arrives.
        return D2R_WIDE_RUNTIME
    if not hosting and 'd2r_runtime' in peer:
        # A returning guest follows the running game, even after a layout change.
        pinned = peer['d2r_runtime']
        if pinned in (D2R_RUNTIME, D2R_WIDE_RUNTIME):
            if wide_requested and pinned != D2R_WIDE_RUNTIME:
                print(tr('Diablo II · L’hôte joue déjà sans Ultrawide. Relancez la session sur les deux PC pour l’activer.'), flush=True)
            return pinned
    elif type(peer.get('d2r_wide')) is bool:
        return D2R_WIDE_RUNTIME if wide_requested or peer['d2r_wide'] else D2R_RUNTIME
    raise ValueError(tr('Diablo II · Mettez PartyDeck à jour sur les deux PC pour utiliser la même version de D2RLoader.'))


def ultrawide_archive(base):
    return RESOURCES[ultrawide_package()].path(base)


def ultrawide_package():
    return ULTRAWIDE_140 if os.environ.get(ENV) == D2R_WIDE_RUNTIME else ULTRAWIDE_PACKAGE


def prepare_ultrawide(base):
    package(ultrawide_package(), base)


def install_managed_loader(directory, player, archive, files=LOADER_FILES):
    # The native launcher has already mounted the player's writable game overlay.
    # A separate mount at the game directory makes Wine flag it as a reparse point.
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player):
        raise ValueError(tr('D2RLoader : espace privé du joueur requis.'))
    fs = subprocess.check_output(['findmnt', '-n', '-o', 'FSTYPE', '-T', str(directory)], text=True)
    if fs.strip() != 'overlay':
        raise ValueError(tr('D2RLoader : espace privé du joueur requis.'))
    try:
        with ZipFile(archive) as release, TemporaryDirectory(dir=directory, prefix='.partydeck-loader-') as tmp:
            updates = []
            for name, digest in files.items():
                target = child(directory, name)
                if target.is_symlink() or (target.exists() and not target.is_file()):
                    raise ValueError(f'Invalid D2RLoader file: {target}')
                if target.is_file():
                    with target.open('rb') as current:
                        if hashlib.file_digest(current, 'sha256').hexdigest() == digest:
                            continue
                member = release.getinfo(name)
                if member.file_size > 256 * 1024 * 1024:
                    raise ValueError(f'Invalid D2RLoader file size: {name}')
                staged = Path(tmp) / name
                with release.open(member) as src, staged.open('xb') as dst:
                    shutil.copyfileobj(src, dst)
                with staged.open('rb') as src:
                    if hashlib.file_digest(src, 'sha256').hexdigest() != digest:
                        raise ValueError(f'Invalid D2RLoader runtime file: {name}')
                updates.append((staged, target))
            for staged, target in updates:
                os.replace(staged, target)
    except (KeyError, BadZipFile) as error:
        raise ValueError(f'Invalid D2RLoader archive: {archive}') from error


def configure_ultrawide(loader_dir, path, hud, *, install=False):
    settings = path(path(loader_dir, 'config'), 'ultrawide.toml')
    if hud == 'keep' and (not install or settings.is_file()):
        return
    if settings.is_file():
        source = settings.read_text(encoding='utf-8-sig')
    else:
        source = '[ultrawide]\nenable_monster_pop_in_fix = false\nenable_monster_ai_range = false\n'
        write_bytes(settings, source.encode('utf-8'))
    if hud == 'keep':
        return
    existing = tomllib.loads(source).get('ultrawide', {})
    values = {'hud_mode': json.dumps(hud)} if 'hud_mode' in existing else {}
    if 'enable_full_length_hud' in existing or not values:
        values['enable_full_length_hud'] = 'true' if hud == 'full' else 'false'
    updated = patch_ini(source, {'ultrawide': values})
    if updated != source:
        view = Path(mkdtemp(prefix='partydeck-ultrawide-hud-', dir='/tmp')) / settings.name
        write_bytes(view, updated.encode('utf-8'))
        subprocess.run(['mount', '--bind', str(view), str(settings)], check=True)


def install_ultrawide(loader_dir, path, plugins, archive, hud='keep'):
    configure_ultrawide(loader_dir, path, hud, install=True)
    with ZipFile(archive) as release:
        shaders = path(path(path(loader_dir, 'data'), 'hd'), 'tc22sh')
        for name in release.namelist():
            if Path(name).parent.as_posix() == 'd2rloader/data/hd/tc22sh' and name.endswith('.bin'):
                shader = path(shaders, Path(name).name)
                payload = release.read(name)
                if not shader.exists():
                    write_bytes(shader, payload)
                elif archive.name == ULTRAWIDE_140 and shader.read_bytes() != payload:
                    replacement = Path(mkdtemp(prefix='partydeck-d2r-shader-', dir='/tmp')) / shader.name
                    write_bytes(replacement, payload)
                    subprocess.run(['mount', '--bind', str(replacement), str(shader)], check=True)
        binary = release.read(f'd2rloader/plugins/{ULTRAWIDE_PLUGIN}')
    # /tmp is private to this Wine instance. The mount disappears with the session.
    view = Path(mkdtemp(prefix='partydeck-ultrawide-', dir='/tmp'))
    plugins.mkdir(parents=True, exist_ok=True)
    for installed in plugins.iterdir():
        if installed.name.casefold() == ULTRAWIDE_PLUGIN.casefold():
            continue
        entry = view / installed.name
        if installed.is_symlink():
            entry.symlink_to(os.readlink(installed))
        elif installed.is_dir():
            entry.mkdir()
            subprocess.run(['mount', '--rbind', str(installed), str(entry)], check=True)
        elif installed.is_file():
            entry.touch()
            subprocess.run(['mount', '--bind', str(installed), str(entry)], check=True)
    write_bytes(view / ULTRAWIDE_PLUGIN, binary)
    subprocess.run(['mount', '--rbind', str(view), str(plugins)], check=True)


def readiness_dir(player, token):
    if not re.fullmatch(r'[0-9a-f]{32}', token or ''):
        raise ValueError('Invalid D2RLoader session token')
    return player.parent / f'd2r-lan-{token}'


def sync_readiness(marker, namespace_pid, proc=Path('/proc')):
    """Check the host namespace's listening sockets without opening a game connection."""
    listening = False
    for table in ('tcp', 'tcp6'):
        try:
            with (proc / str(namespace_pid) / 'net' / table).open() as stream:
                next(stream, None)
                listening = any(
                    address.rsplit(':', 1)[-1] == f'{PORT:04X}' and state == '0A'
                    for _, address, _, state, *_ in (line.split() for line in stream)
                )
        except FileNotFoundError:
            continue
        if listening:
            marker.touch(exist_ok=True)
            return
    marker.unlink(missing_ok=True)


def restore_horizontal(settings, backup):
    """Undo only values that the last horizontal session actually supplied."""
    data = json.loads(backup.read_bytes())
    if (not isinstance(data, dict) or not isinstance(data.get('before'), dict)
            or not isinstance(data.get('applied'), dict)
            or (data['before'].keys() | data['applied'].keys()) - HORIZONTAL_SETTINGS):
        raise ValueError(tr('Settings.json invalide.'))
    for key, value in data['applied'].items():
        if settings.get(key) == value:
            if key in data['before']:
                settings[key] = data['before'][key]
            else:
                settings.pop(key, None)


def configure_display(prefix, player, options, allowed, *, mute_music=None, active_mod='', horizontal=False):
    overrides = {setting: lookup[options[key]] for key, (setting, lookup) in DISPLAY_VALUES.items()
                 if options[key] in lookup}
    preset = overrides.get('Graphic Presets')
    if preset is not None:
        overrides.update({key: values[preset] for key, values in GRAPHICS_QUALITY.items()})
    reset_token = options['display_reset'].encode('ascii')
    applied = {key: overrides[key] for key in HORIZONTAL_SETTINGS if horizontal and key in overrides}
    restore_only = not overrides and mute_music is None and not reset_token
    # Batocera's SAVEDIR may point into this player's private /userdata/saves/windows mount.
    settings_roots = (*allowed, WINDOWS_SAVES.resolve())
    users = safe_path(child(child(prefix, 'drive_c'), 'users'), settings_roots)
    excluded = {'public', 'default', 'default user', 'all users'}
    candidates = [child(user, 'Saved Games') for user in sorted(users.iterdir())
                  if user.is_dir() and user.name.casefold() not in excluded] if users.is_dir() else []
    if child(WINDOWS_SAVES, 'Diablo II Resurrected').is_dir():
        candidates.append(WINDOWS_SAVES)
    if not candidates:
        if restore_only:
            return
        raise ValueError(tr('Dossier Saved Games introuvable.'))
    checked = set()
    for saved_games in candidates:
        try:
            game = safe_path(child(saved_games, 'Diablo II Resurrected'), settings_roots)
            folders = [game]
            mods = safe_path(child(game, 'mods'), settings_roots)
            if mods.is_dir():
                folders.extend(p for p in mods.iterdir() if p.is_dir())
            active = safe_path(child(mods, active_mod), settings_roots) if active_mod else None
            if active is not None and active not in folders:
                folders.append(active)
            for folder in folders:
                target = safe_path(child(folder, 'Settings.json'), settings_roots)
                if target in checked or (folder not in (game, active) and not target.is_file() and not reset_token):
                    continue
                checked.add(target)
                previous = target.with_name(HORIZONTAL_BACKUP)
                if previous.is_symlink():
                    raise ValueError(tr('Settings.json invalide.'))
                if restore_only and not previous.is_file():
                    continue
                current = json.loads(target.read_text(encoding='utf-8-sig')) if target.is_file() else {}
                if not isinstance(current, dict):
                    raise ValueError(tr('Settings.json invalide.'))
                stamp = None
                if reset_token:
                    marker = safe_path(target.with_name(DISPLAY_RESET_STAMP), settings_roots)
                    if not marker.is_file() or marker.read_bytes() != reset_token:
                        stamp = marker
                updated = current.copy()
                if previous.is_file():
                    restore_horizontal(updated, previous)
                if stamp is not None:
                    for setting in DISPLAY_RESET_KEYS:
                        updated.pop(setting, None)
                if applied:
                    before = {key: updated[key] for key in applied if key in updated}
                    write_bytes(previous, json.dumps({'before': before, 'applied': applied}).encode())
                updated.update(overrides)
                backup = None
                if mute_music is not None:
                    backup = safe_path(target.with_name(MUSIC_BACKUP), settings_roots)
                    if mute_music and current.get(MUSIC_VOLUME) != 0:
                        write_bytes(backup, json.dumps({k: current[k] for k in (MUSIC_VOLUME,) if k in current}).encode())
                        updated[MUSIC_VOLUME] = 0
                    elif not mute_music and backup.is_file() and current.get(MUSIC_VOLUME) == 0:
                        original = json.loads(backup.read_text(encoding='utf-8'))
                        if not isinstance(original, dict) or original.keys() - {MUSIC_VOLUME}:
                            raise ValueError(tr('Settings.json invalide.'))
                        updated.pop(MUSIC_VOLUME, None)
                        updated.update(original)
                if updated != current:
                    write_bytes(target, (json.dumps(updated, indent=4, ensure_ascii=False) + '\n').encode())
                if not applied:
                    previous.unlink(missing_ok=True)
                if stamp is not None:
                    write_bytes(stamp, reset_token)
                if backup is not None and not mute_music:
                    backup.unlink(missing_ok=True)
        except (OSError, ValueError) as error:
            print(tr('Diablo II {p0} : réglages d’affichage non appliqués ({p1}).',
                     p0=player.name.upper(), p1=error), file=sys.stderr, flush=True)


def scale_fonts(node, scale):
    changed = False
    if isinstance(node, dict):
        for key, value in node.items():
            if FONT_SIZE.search(key) and type(value) in (int, float) and math.isfinite(value) and value > 0:
                size = max(1, math.floor(value * scale / 100 + .5))
                node[key] = size
                changed |= size != value
            else:
                changed |= scale_fonts(value, scale)
    elif isinstance(node, list):
        for value in node:
            changed |= scale_fonts(value, scale)
    return changed


def mount_text_layouts(package, path, scale):
    layouts = path(path(path(path(package, 'data'), 'global'), 'ui'), 'layouts')
    prepared = []
    for relative in TEXT_LAYOUTS:
        source = layouts
        for part in relative.split('/'):
            source = path(source, part)
        if source.is_file():
            updated = json.loads(source.read_bytes())
            if scale_fonts(updated, scale):
                prepared.append((relative, source, json.dumps(updated, ensure_ascii=False, indent=2) + '\n'))
    if not prepared:
        raise ValueError(tr('Aucun fichier de police D2RMM modifiable trouvé.'))

    # Mount only inside this player's namespace, including for a .wsquashfs.
    view = Path(mkdtemp(prefix='partydeck-d2r-text-', dir='/tmp'))
    mounted = []
    try:
        for relative, source, data in prepared:
            target = view / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(data, encoding='utf-8')
            subprocess.run(['mount', '--bind', str(target), str(source)], check=True)
            mounted.append(source)
    except (OSError, subprocess.SubprocessError):
        for source in reversed(mounted):
            subprocess.run(['umount', '-l', str(source)], check=True)
        shutil.rmtree(view)
        raise
    return len(prepared)


def hud_layouts(manifest, display):
    try:
        if manifest['version'] != 1:
            raise ValueError
        indexes = dict(manifest['original'])
        if display['hud_mode'] != 'stock':
            groups = manifest['sections']
            for group, keys in (('hud', tuple(HUD_VALUES)[:4]), ('menus', tuple(HUD_VALUES)[4:])):
                selection = ','.join(str(display[key]) for key in keys)
                indexes.update(groups[group][selection])
        payloads = manifest['payloads']
        files = {}
        for name, index in indexes.items():
            if not re.fullmatch(r'(?:[a-z0-9_-]+/)*[a-z0-9_-]+\.json', name):
                raise ValueError
            if index is None:
                files[name] = None
            elif type(index) is int and 0 <= index < len(payloads) and isinstance(payloads[index], dict):
                files[name] = payloads[index]
            else:
                raise ValueError
        return files
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(tr('Données HUD D2RMM invalides. Réinstallez le mod PartyDeckLargerUI.')) from error


def mount_hud_layouts(ui, path, manifest, display):
    if manifest.stat().st_size > 64 * 1024 * 1024:
        raise ValueError(tr('Données HUD D2RMM invalides. Réinstallez le mod PartyDeckLargerUI.'))
    files = hud_layouts(json.loads(manifest.read_bytes()), display)
    if not files:
        return
    layouts = path(ui, 'layouts')
    view = Path(mkdtemp(prefix='partydeck-d2r-hud-', dir='/tmp'))
    try:
        if layouts.is_dir():
            shutil.copytree(layouts, view, symlinks=True, dirs_exist_ok=True)
        else:
            raise ValueError(tr('Données HUD D2RMM invalides. Réinstallez le mod PartyDeckLargerUI.'))
        for relative, layout in files.items():
            target = view
            for part in relative.split('/'):
                target = safe_path(child(target, part), (view,))
            if layout is None:
                target.unlink(missing_ok=True)
            else:
                write_bytes(target, (json.dumps(layout, ensure_ascii=False) + '\n').encode())
        subprocess.run(['mount', '--bind', str(view), str(layouts)], check=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        shutil.rmtree(view)
        raise


def configure_d2rmm(path, player, display, game_files, settings, command):
    original = command
    try:
        args = shlex.split(command)
        mod_index = next((index + 1 for index, arg in enumerate(args[:-1])
                          if arg.casefold() == '-mod'), None)
        use_loader = 'd2rloader.exe' in command.casefold()
        scale = display['text_scale']
        apply_hud = display['hud_mode'] == 'custom'
        loader = game_files[0]
        mods = path(loader.parent, 'mods')
        mod = path(mods, 'D2RMM')
        package = path(mod, f'{mod.name}.mpq')
        ui = path(path(path(package, 'data'), 'global'), 'ui')
        manifest = path(ui, HUD_MANIFEST)
        backup = path(settings.parent, D2RMM_BACKUP)
        source = settings.read_text(encoding='utf-8-sig') if settings.is_file() else ''
        current = tomllib.loads(source).get('d2rloader', {}).get('default_mod', '')
        if not isinstance(current, str):
            raise ValueError(tr('Réglages D2RLoader invalides.'))
        configured = current
        if current.casefold() == 'd2rmm' and backup.is_file():
            configured = json.loads(backup.read_bytes())
            if not isinstance(configured, str):
                raise ValueError(tr('Réglages D2RLoader invalides.'))
        available = all(file.is_file() for file in game_files) and (package.is_dir() or package.is_file())
        selected = mod.name if available else configured
        if selected != current:
            if available:
                write_bytes(backup, json.dumps(configured, ensure_ascii=False).encode('utf-8'))
            patched = patch_ini(source, {'d2rloader': {'default_mod': json.dumps(selected, ensure_ascii=False)}})
            write_bytes(settings, patched.encode('utf-8'))
        if not available:
            backup.unlink(missing_ok=True)
            if apply_hud or scale != 100:
                raise ValueError(tr('D2RLoader ou le mod compilé D2RMM est introuvable.'))
            return None

        if not use_loader:
            if args and re.search(r'(?:^|[\\/])d2r\.exe$', args[0], re.IGNORECASE):
                args[0] = loader.name
            else:
                args, mod_index = [loader.name], None
            command = shlex.join(args)
        if mod_index is None:
            command += f' -mod {shlex.quote(mod.name)}'
        elif args[mod_index].casefold() != 'd2rmm':
            args[mod_index] = mod.name
            command = shlex.join(args)
        if command != original:
            print(tr('Diablo II {p0} : lancement avec le mod D2RMM.', p0=player.name.upper()),
                  file=sys.stderr, flush=True)
        if apply_hud or (display['hud_mode'] == 'stock' and manifest.is_file()):
            if not manifest.is_file():
                print(tr('Diablo II : le HUD réglable nécessite PartyDeckLargerUI 0.5 dans D2RMM.'),
                      file=sys.stderr, flush=True)
            else:
                try:
                    mount_hud_layouts(ui, path, manifest, display)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    print(tr('Diablo II {p0} : réglages D2RMM non appliqués ({p1}).',
                             p0=player.name.upper(), p1=error), file=sys.stderr, flush=True)
        if scale != 100:
            if not package.is_dir():
                raise ValueError(tr('Le mod D2RMM doit être installé sous forme de dossier .mpq pour régler les textes.'))
            count = mount_text_layouts(package, path, scale)
            print(tr('Diablo II {p0} : textes D2RMM à {p1} % ({p2} fichiers).',
                     p0=player.name.upper(), p1=scale, p2=count), file=sys.stderr, flush=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(tr('Diablo II {p0} : réglages D2RMM non appliqués ({p1}).',
                 p0=player.name.upper(), p1=error), file=sys.stderr, flush=True)
    return command if command != original else None


def prepare(directory, prefix, player, plugin_source, automatic, rom, *, ultrawide=None, display=None,
            lan=True, wine_command='', players=1, horizontal=False):
    mounted_content = (rom,) if rom.suffix.casefold() == '.pc' else ()
    allowed = tuple(root.resolve() for root in (prefix, player, *mounted_content, *private_windows_paths(player)))
    directory = safe_path(directory, allowed)
    wheel = os.environ.get('PARTYDECK_D2R_BLOCK_WHEEL')
    if wheel and rom.suffix.lower() == '.wsquashfs':
        from partydeck_d2r_blocks import mount_segments
        mount_segments(directory, player, rom, Path(wheel))

    def path(parent, name):
        return safe_path(child(parent, name), allowed)

    split_pair = players == 2 and horizontal and not fullscreen_lan()
    display = screen_options(validate(display), players, split_pair)
    if fullscreen_lan():
        # Keep the loader and the stock layout restore path active after Split.
        display.update(hud_mode='stock', fine_zoom=0, horizontal_ultrawide=False, ultrawide_hud='keep')
        ultrawide = None
    display = resolve_hud(display, players, horizontal)
    ultrawide_hud = display['ultrawide_hud'] if split_pair else 'keep'
    mute_music = display['music_j1_only'] if lan and player.name != 'j1' else None
    loader_dir = path(directory, 'd2rloader')
    settings = path(path(loader_dir, 'config'), 'd2rloader.toml')
    launches_loader = 'd2rloader.exe' in wine_command.casefold()

    managed = plugin_source.parent.parent / 'dependencies' / LOADER_ARCHIVE
    if lan and path(directory, 'D2R.exe').is_file():
        wide_runtime = os.environ.get(ENV) == D2R_WIDE_RUNTIME
        current = verified(player, D2R_WIDE_RUNTIME if wide_runtime else D2R_RUNTIME)
        if current is not None:
            install_managed_loader(directory, player, current, FILES_140 if wide_runtime else FILES_141)
            if not settings.exists():
                with ZipFile(current) as release:
                    write_bytes(settings, release.read('d2rloader/config/d2rloader.toml'))
            version = '1.4.0-beta' if wide_runtime else '1.4.1-beta'
            print(f'PartyDeck: D2RLoader {version}', file=sys.stderr, flush=True)
        elif managed.is_file():
            install_managed_loader(directory, player, managed)

    loader = path(directory, 'D2RLoader.exe')
    core = path(directory, 'D2RCore.dll')
    executable = path(directory, 'D2R.exe')
    game_files = (loader, core, executable)
    if lan and not all(file.is_file() for file in game_files):
        raise ValueError(tr('D2RLoader absent du dossier du jeu indiqué par DIR dans autorun.cmd.'))

    command = loader.name if lan and not launches_loader else wine_command
    command = configure_d2rmm(path, player, display, game_files, settings, command) or command
    locales = {key: json.dumps('' if display[key] == 'default' else display[key])
               for key in LANGUAGE_FIELDS if display[key] != 'keep'}
    if locales and not lan and 'd2rloader.exe' not in command.casefold() and all(file.is_file() for file in game_files):
        args = shlex.split(command)
        if args and re.search(r'(?:^|[\\/])d2r\.exe$', args[0], re.IGNORECASE):
            command = shlex.join([loader.name, *args[1:]])
    launches_loader = lan or 'd2rloader.exe' in command.casefold()
    try:
        active_mod = ''
        if mute_music is not None or display['display_reset'] or any(display[key] != 'keep' for key in DISPLAY_VALUES):
            args = shlex.split(command)
            active_mod = next((value for flag, value in zip(args, args[1:]) if flag.lower() == '-mod'), '')
            if not active_mod and launches_loader and settings.is_file():
                active_mod = tomllib.loads(settings.read_text(encoding='utf-8-sig')).get('d2rloader', {}).get('default_mod', '')
            if not isinstance(active_mod, str) or active_mod in ('.', '..') or re.search(r'[\\/:\x00-\x1f]', active_mod):
                active_mod = ''
        configure_display(prefix, player, display, allowed, mute_music=mute_music, active_mod=active_mod,
                          horizontal=split_pair)
    except (OSError, ValueError) as error:
        print(tr('Diablo II {p0} : réglages d’affichage non appliqués ({p1}).',
                 p0=player.name.upper(), p1=error), file=sys.stderr, flush=True)
    if not launches_loader:
        if locales:
            print(tr('Diablo II {p0} : les réglages de langue nécessitent D2RLoader.', p0=player.name.upper()),
                  file=sys.stderr, flush=True)
        return None

    # The character-selection shortcut belongs to every launch of D2RLoader.
    # Only the TCP/IP and network defaults are specific to PartyDeck LAN.
    overrides = {'d2rloader': {'skip_title_screen': 'true', **locales}}
    if lan:
        overrides['d2rloader'].update(show_tcpip_button='true', check_for_updates='false')
        overrides['d2rloader.advanced'] = {'game_port': str(PORT), 'automatic_port_mapping': 'false',
                                           'hosting_check': 'false'}
    text = settings.read_text(encoding='utf-8-sig') if settings.is_file() else ''
    updated = patch_ini(text, overrides)
    if not lan:
        if updated != text:
            write_bytes(settings, updated.encode('utf-8'))
        return command if command != wine_command else None

    plugins = path(loader_dir, 'plugins')
    plugin = path(plugins, PLUGIN)
    core_digest = None
    supported_core = False
    fine_zoom = display['fine_zoom']
    if automatic or fine_zoom or ultrawide is not None:
        with core.open('rb') as source:
            core_digest = hashlib.file_digest(source, 'sha256').hexdigest()
            supported_core = core_digest in (CORE_131, CORE_140, CORE_141)
    if automatic and not supported_core:
        print(tr('D2RLoader : automatisation disponible avec la version 1.3.1-beta, 1.4.0-beta ou 1.4.1-beta. Utilisez le menu LAN.'),
              file=sys.stderr, flush=True)
    if fine_zoom and not supported_core:
        print(tr('Diablo II : le zoom fin requiert D2RLoader 1.3.1-beta, 1.4.0-beta ou 1.4.1-beta.'), file=sys.stderr, flush=True)

    if automatic and supported_core:
        address = str(ipaddress.IPv4Address(os.environ['PARTYDECK_D2R_HOST']))
        count = int(os.environ['PARTYDECK_SESSION_PLAYERS'])
        if not 2 <= count <= 8:
            raise ValueError(tr('Réglages D2RLoader invalides.'))
        state_path = path(path(loader_dir, 'data'), 'state.json')
        state = json.loads(state_path.read_text(encoding='utf-8-sig')) if state_path.is_file() else {'version': 1}
        if not isinstance(state, dict) or not isinstance(state.get('multiplayer', {}), dict):
            raise ValueError(tr('Réglages D2RLoader invalides.'))
        multiplayer = state.setdefault('multiplayer', {})
        capacity = multiplayer.get('maxPlayers', 8)
        if type(capacity) is not int or not count <= capacity <= 8:
            capacity = max(4, count)
        multiplayer.update(lanOnly=True, unlisted=False, password='', directJoinAddress=address, maxPlayers=capacity)
        write_bytes(state_path, (json.dumps(state, ensure_ascii=False, indent=2) + '\n').encode())
    if (automatic or fine_zoom) and supported_core:
        write_bytes(plugin, plugin_source.read_bytes())
    else:
        plugin.unlink(missing_ok=True)
    write_bytes(settings, updated.encode('utf-8'))
    if path(plugins, ULTRAWIDE_PLUGIN).is_file() and not (ultrawide and core_digest == CORE_140):
        try:
            configure_ultrawide(loader_dir, path, ultrawide_hud)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(tr('Diablo II {p0} : réglages d’affichage non appliqués ({p1}).',
                     p0=player.name.upper(), p1=error), file=sys.stderr, flush=True)
    elif ultrawide is not None:
        # The native host fingerprint belongs to the executable shipped by D2RLoader.
        with loader.open('rb') as source:
            supported_loader = hashlib.file_digest(source, 'sha256').hexdigest() == (FILES_140['D2RLoader.exe'] if core_digest == CORE_140 else ULTRAWIDE_LOADER)
        if core_digest not in (CORE_131, CORE_140) or not supported_loader or ((core_digest == CORE_140) != (ultrawide.name == ULTRAWIDE_140)):
            print(tr('Diablo II : plugin Ultrawide incompatible avec ce D2RLoader.exe ou D2RCore.dll.'),
                  file=sys.stderr, flush=True)
        else:
            try:
                install_ultrawide(loader_dir, path, plugins, ultrawide, ultrawide_hud)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(tr('Diablo II : plugin Ultrawide indisponible ({p0}). Affichage standard.',
                         p0=error), file=sys.stderr, flush=True)
            else:
                print(tr('Diablo II {p0} : plugin Ultrawide prêt pour D2RLoader.', p0=player.name.upper()),
                      file=sys.stderr, flush=True)
    return command if command != wine_command else None


def instrument_native(source, hook):
    from partydeck_anchor import instrument_native as before_wine

    rewritten = before_wine(source, hook, prefix_argument=True)
    # The hook prints a replacement only when the command needs to change.
    command = shlex.join(hook)
    prefix = command + ' "$PWD" "${WINEPOINT:-${GAMENAME}}" && '
    launcher = ('partydeck_d2r=$(' + prefix.removesuffix(' && ') + ' "$WINE_CMD") && '
                'cd -- "$PWD" && if [[ -n "$partydeck_d2r" ]]; then WINE_CMD="$partydeck_d2r"; fi && ')
    return ''.join(line.replace(prefix, launcher).rstrip('\n') + ' || return $?\n'
                   if prefix in line else line for line in rewritten.splitlines(keepends=True))


def install_hook(base, original, player):
    from partydeck_profiles import atomic_write, profile_path, read_profile

    mode = os.environ.get('PARTYDECK_D2R')
    lan = mode in ('automatic', 'manual')
    if not lan:
        if not profile_path(base, original).exists():
            return
        profile = read_profile(base, original)
        if profile['adapter'] != ADAPTER:
            return
        mode = 'display'
    binary = shutil.which('batocera-wine')
    if not binary:
        raise RuntimeError(tr('batocera-wine introuvable.'))
    binary = Path(binary).resolve()
    plugin = base / 'plugins' / PLUGIN
    replacement = player / 'batocera-wine-d2rloader'
    hook = [sys.executable, str(base / 'partydeck_d2rloader.py'), str(player), str(plugin), mode, str(original)]
    source = instrument_native(binary.read_text(), hook)
    atomic_write(replacement, source, 0o755)
    subprocess.run(['bash', '-n', str(replacement)], check=True)
    subprocess.run(['mount', '--bind', str(replacement), str(binary)], check=True)


if __name__ == '__main__':
    from partydeck_profiles import read_profile

    try:
        player, plugin, mode, rom, directory, prefix, wine_command = sys.argv[1:]
        if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != player:
            raise ValueError(tr('D2RLoader : espace privé du joueur requis.'))
        base = Path(__file__).resolve().parent
        display = read_profile(base, Path(rom))[ADAPTER]
        ultrawide = (ultrawide_archive(base)
                     if os.environ.get('PARTYDECK_D2R_ULTRAWIDE') == '1' else None)
        from partydeck_umu import remember_game_mounts
        directory = Path(directory)
        with remember_game_mounts(directory, Path(player), child(directory, 'D2R.exe').name):
            executable = prepare(directory, Path(prefix), Path(player), Path(plugin), mode == 'automatic',
                                 Path(rom), ultrawide=ultrawide, display=display, lan=mode != 'display',
                                 wine_command=wine_command,
                                 players=int(os.environ.get('PARTYDECK_SCREEN_PLAYERS',
                                                            os.environ.get('PARTYDECK_SESSION_PLAYERS', '1'))),
                                 horizontal=os.environ.get('PARTYDECK_D2R_HORIZONTAL') == '1')
        if executable:
            print(executable)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f'D2RLoader: {error}', file=sys.stderr, flush=True)
        raise SystemExit(1)
