"""Willow engine INI edits inside a player's private Wine namespace."""
from partydeck_i18n import tr
import codecs
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from itertools import islice

PRESETS = ('keep', 'low', 'medium', 'high', 'max')
PRESET_LABELS = dict(keep='Conserver les réglages', low='Bas', medium='Moyen', high='Élevé', max='Max')
BL2 = 'borderlands2'
GOTY = 'borderlands-goty'
BL2_SPLIT_MODES = {'auto': 'Automatique', 'custom': 'Personnalisé', 'game': 'Réglages par défaut du jeu'}
# Keep recognizing the original Auto layout when migrating profiles without a mode.
BL2_INITIAL_PORTRAIT_AUTO = dict(world_fov=0, hud_scale=125, echo_scale=120, weapon_size=70,
                                 weapon_fov_offset=10, weapon_left=0, weapon_down=4)
BL2_PORTRAIT_AUTO = BL2_INITIAL_PORTRAIT_AUTO | {'weapon_fov_offset': 0}
BL2_PORTRAIT_CHOICES = {
    'world_fov': (0, *range(115, 151, 5)),
    'hud_scale': (85, 100, 110, 120, 125, 140),
    'echo_scale': (100, 110, 120, 125, 130),
    'weapon_fov_offset': (0, 5, 10, 15, 20, 25, 30),
    'weapon_size': (60, 70, 75, 80, 90, 100),
    'weapon_left': (0, 1, 2, 3, 4),
    'weapon_down': tuple(range(11)),
}
# Keep the native slider steps, then offer larger HUD sizes for short viewports.
BL2_HORIZONTAL_AUTO = dict(horizontal_fov=80, horizontal_hud_scale=120, horizontal_hud_spread=75, horizontal_menu_scale=104)
BL2_HORIZONTAL_CHOICES = {
    'horizontal_fov': (0, *range(70, 111, 2)),
    'horizontal_hud_scale': (0, *range(50, 101, 2), *range(105, 201, 5)),
    'horizontal_hud_spread': (0, 25, 50, 75, 100),
    'horizontal_menu_scale': (90, 95, 100, 102, 104),
}
GOTY_WEAPON_OFFSETS = (0, -1, 5, 10, 15, 20, 25, 30)
GOTY_HUD_SCALES = (0, 100, 110, 125, 140, 150)
GOTY_FOV = (0, -1, *range(60, 121, 5))
GOTY_FRAMERATE_MODE = 3  # "60 FPS" in the Enhanced edition's video menu.
GOTY_COOP_SETTINGS = {'SystemSettings': {'FramerateMode': GOTY_FRAMERATE_MODE},
                      'VoIP': {'bHasVoiceEnabled': 'False'}}
BL2_LANGUAGES = {'keep': 'Conserver', 'FRA': 'Français', 'INT': 'Anglais', 'DEU': 'Allemand',
                 'ITA': 'Italien', 'ESN': 'Espagnol', 'JPN': 'Japonais', 'KOR': 'Coréen', 'TWN': 'Chinois traditionnel'}
GOTY_LANGUAGES = {'keep': 'Conserver', 'french': 'Français', 'english': 'Anglais',
                  'german': 'Allemand', 'italian': 'Italien', 'spanish': 'Espagnol', 'japanese': 'Japonais'}
TITLES = {BL2: 'Borderlands 2', GOTY: 'Borderlands GOTY Enhanced'}
DOCUMENTS = {BL2: 'Borderlands 2', GOTY: 'Borderlands Game of the Year'}
PRIVATE_BINDS = (Path('/userdata/saves/windows'), Path('/userdata/system/wine-bottles/windows'),
                 Path('/var/run/wine'))


def matches(rom):
    name = rom.stem.casefold()
    return (bool(re.search(r'(?<![a-z0-9])borderlands[\s_-]*(?:2|ii)(?![a-z0-9])', name))
            and not re.search(r'borderlands[\s_-]*(?:2|ii)[\s_-]+vr(?:\W|$)',name))


def matches_goty(rom):
    name = re.sub(r'[\W_]+', ' ', rom.stem.casefold()).strip()
    return bool(re.search(r'\bborderlands\s*(?:1\s*)?(?:goty(?:\s*(?:edition|enhanced))?|game of the year|enhanced)\b', name)
                and not re.search(r'\b(?:classic|2009)\b', name))


def defaults(kind=BL2):
    settings = dict(vsync='keep', names=[''] * 4)
    if kind == GOTY:
        return settings | dict(language='keep', private_matchmaking=False, host_player=1, preset='keep', fov=0, hud_scale=0,
                               weapon_fov_offset=0)
    return settings | dict(preset='keep', physx='keep', game_language='keep', automatic=True, host_player=1, port=7777,
                           portrait_mode='auto', horizontal_mode='auto') | BL2_PORTRAIT_AUTO | BL2_HORIZONTAL_AUTO


def bl2_portrait_layout(settings):
    mode = settings['portrait_mode']
    if mode == 'game':
        return None
    if mode == 'auto':
        return BL2_PORTRAIT_AUTO.copy()
    return {key: settings[key] for key in BL2_PORTRAIT_CHOICES}


def bl2_horizontal_layout(settings):
    mode = settings['horizontal_mode']
    if mode == 'game':
        return None
    values = BL2_HORIZONTAL_AUTO if mode == 'auto' else settings
    return dict(world_fov=values['horizontal_fov'], hud_scale=values['horizontal_hud_scale'],
                hud_spread=values['horizontal_hud_spread'], menu_scale=values['horizontal_menu_scale'])


def validate(options, kind=BL2):
    if not isinstance(options,dict):
        raise ValueError(tr('Réglages {p0} invalides.', p0=TITLES[kind]))
    # Discard retired toggles, custom paths and language overrides from old
    # profiles. Display policy and config discovery are mandatory.
    normalized = {key:options.get(key,value) for key,value in defaults(kind).items()}
    if kind == BL2:
        from partydeck_autoconnect import options as network_options
        normalized.update(network_options(normalized,kind))
        if 'portrait_mode' not in options and BL2_PORTRAIT_CHOICES.keys() & options.keys():
            # Some older profiles predate the FOV or weapon sliders. Reconstruct
            # their effective values before deciding whether they match Auto.
            previous = BL2_INITIAL_PORTRAIT_AUTO | dict(hud_scale=110, weapon_size=100, weapon_fov_offset=15, weapon_left=2, weapon_down=1)
            saved = {key: options.get(key, value) for key, value in previous.items()}
            normalized.update(saved, portrait_mode='auto' if saved == BL2_INITIAL_PORTRAIT_AUTO else 'custom')
        if 'horizontal_mode' not in options and BL2_HORIZONTAL_CHOICES.keys() & options.keys():
            # Keep the previous slider values for switching back to Custom.
            previous = BL2_HORIZONTAL_AUTO | dict(horizontal_hud_scale=80, horizontal_hud_spread=50)
            saved = {key: options.get(key, value) for key, value in previous.items()}
            normalized.update(saved, horizontal_mode='auto' if saved in (previous, BL2_HORIZONTAL_AUTO) else 'custom')
    if (normalized['vsync'] not in ('keep','on','off') or normalized['preset'] not in PRESETS or
            kind == GOTY and (type(normalized['private_matchmaking']) is not bool
                              or type(normalized['host_player']) is not int or normalized['host_player'] not in range(1, 5)
                              or normalized['language'] not in tuple(GOTY_LANGUAGES)
                              or type(normalized['weapon_fov_offset']) is not int or normalized['weapon_fov_offset'] not in GOTY_WEAPON_OFFSETS
                              or type(normalized['hud_scale']) is not int or normalized['hud_scale'] not in GOTY_HUD_SCALES
                              or type(normalized['fov']) is not int or normalized['fov'] not in GOTY_FOV) or
            kind == BL2 and (normalized['physx'] not in ('keep','0','1','2')
                             or normalized['portrait_mode'] not in tuple(BL2_SPLIT_MODES)
                             or normalized['horizontal_mode'] not in tuple(BL2_SPLIT_MODES)
                             or normalized['game_language'] not in tuple(BL2_LANGUAGES)
                             or any(type(normalized[key]) is not int or normalized[key] not in choices
                                    for key, choices in (BL2_PORTRAIT_CHOICES | BL2_HORIZONTAL_CHOICES).items()))):
        raise ValueError(tr('Réglages {p0} invalides.', p0=TITLES[kind]))
    names = normalized['names']
    if (not isinstance(names,list) or len(names) != 4
            or any(not isinstance(name,str) or len(name) > 64
                   or any(ord(c) < 32 or ord(c) == 127 or c in ';#=[]' for c in name)
                   or (name and not name.strip()) for name in names)):
        raise ValueError(tr('Noms {p0} : quatre noms de 64 caractères maximum, sans caractères de contrôle ni ; # = [ ].',
                            p0=TITLES[kind]))
    return normalized


def patch_ini(text, updates, *, root=None, keep_inline_comments=True):
    """UE3 INIs contain repeated array keys; ConfigParser would destroy them."""
    newline = '\r\n' if '\r\n' in text else '\n'
    output, section = [], None
    pending = {name.casefold(): dict(values) for name, values in updates.items()}
    canonical = {name.casefold(): name for name in updates}
    all_values = {name.casefold(): {k.casefold(): (k, str(v)) for k, v in values.items()}
                  for name, values in updates.items()}
    if root:
        all_values[None] = {key.casefold(): (key, str(value)) for key, value in root.items()}

    def flush():
        if section in pending:
            if output and not output[-1].endswith(('\n','\r')):
                output[-1] += newline
            output.extend(f'{key}={value}{newline}' for key, value in pending[section].items())
            pending[section].clear()

    for line in text.splitlines(keepends=True):
        header = re.match(r'^\s*\[([^\]]+)\]\s*(?:[;#].*)?$', line.strip())
        if header:
            flush()
            section = header[1].casefold()
        # Horizontal whitespace around '=' must never consume an empty value's line ending.
        key = re.fullmatch(r'([ \t]*)([^;#=\s]+)([ \t]*=[ \t]*)([^\r\n]*)(\r\n|\n|\r)?', line)
        if key and section in all_values and key[2].casefold() in all_values[section]:
            name, value = all_values[section][key[2].casefold()]
            if section in pending:
                pending[section].pop(name, None)
            # Preserve an inline comment and every unmodified line byte-for-byte.
            comment = re.search(r'([ \t]*[;#].*)$', key[4]) if keep_inline_comments else None
            line = key[1] + key[2] + key[3] + value + (comment[1] if comment else '') + (key[5] or '')
        output.append(line)
    flush()
    for name, values in pending.items():
        if values:
            if output and not output[-1].endswith(('\n','\r')):
                output[-1] += newline
            output.append(f'{newline}[{canonical[name]}]{newline}')
            output.extend(f'{key}={value}{newline}' for key, value in values.items())
    return ''.join(output)


def overrides(options, width, height, kind=BL2):
    options = validate(options, kind)
    if type(width) is not int or type(height) is not int or not (64 <= width <= 32768 and 64 <= height <= 32768):
        raise ValueError(tr('Dimensions de la fenêtre {p0} indisponibles.', p0=TITLES[kind]))
    # Enhanced saves the window mode from its video menu. Only BL2 needs a forced mode.
    values = dict(Fullscreen='False', WindowedFullscreen='True') if kind == BL2 else {}
    startup = dict(StartupFullscreen='False') if kind == BL2 else {}
    values.update(ResX=width, ResY=height, bAutoDetectSettings='False')
    startup.update(StartupResolutionX=width, StartupResolutionY=height)
    preset = options.get('preset','keep')
    if kind == BL2 and preset != 'keep':
        level = PRESETS.index(preset)-1
        values.update(TextureQuality=(0,1,2,2)[level], ViewDistance=level,
                      DetailMode=min(2,level), MaxAnisotropy=(2,4,8,16)[level],
                      FXAA='False' if level == 0 else 'True',
                      AmbientOcclusion='True' if level >= 2 else 'False',
                      DepthOfField='True' if level >= 2 else 'False',
                      DynamicShadows='False' if level == 0 else 'True',
                      bAllowLightShafts='True' if level >= 2 else 'False',
                      FoliageDrawRadiusMultiplier=('0.5','0.75','1.0','1.0')[level],
                      MinShadowResolution=32, MaxShadowResolution=(512,1024,2048,4096)[level],
                      MaxWholeSceneDominantShadowResolution=(512,1024,2048,4096)[level])
    if options.get('physx','keep') != 'keep':
        values['PhysXLevel'] = options['physx']
    if options['vsync'] != 'keep':
        values['UseVsync'] = 'True' if options['vsync']=='on' else 'False'
    return {'SystemSettings':values,'WinDrv.WindowsClient':startup,
            'WillowGame.WillowGameEngine':dict(bPauseLostFocusWindowed='False')}


def goty_split_camera(options, count, split):
    if count != 2 or split not in ('horizontal', 'vertical'):
        return {}
    camera = {}
    fov = options['fov']
    if fov >= 0:
        camera['world'] = fov or (75 if split == 'horizontal' else 100)
    if split == 'horizontal':
        return camera
    weapon = options['weapon_fov_offset']
    if weapon == 0:
        camera['weapon_percent'] = 20
    elif weapon > 0:
        camera['weapon_degrees'] = weapon
    return camera


def goty_overrides(options, width, height, *, shared=True, coop=True):
    if not shared:
        # A player can have an entire screen even in a four-player LAN game.
        options = dict(options, preset='keep', vsync='keep', fov=-1)
    changes = overrides(options, width, height, GOTY)
    video = changes['SystemSettings']
    if coop:
        for section, values in GOTY_COOP_SETTINGS.items():
            changes.setdefault(section, {}).update(values)
    else:
        # Keep the resolution in sync with Gamescope after leaving Split.
        del changes['WillowGame.WillowGameEngine']
        del video['bAutoDetectSettings']
    if options['fov'] > 0:
        video['FOVAngle'] = options['fov']
    if options['preset'] != 'keep':
        level = PRESETS.index(options['preset']) - 1
        ao = 'True' if level >= 2 else 'False'
        video.update(TextureQuality=(2, 1, 0, 0)[level], DetailMode=min(2, level),
                     MaxDrawDistanceScale=(0.5, 0.75, 1.0, 1.0)[level],
                     MaxAnisotropy=(2, 4, 8, 16)[level],
                     MaxShadowResolution=(512, 1024, 2048, 4096)[level],
                     DynamicShadows='True' if level else 'False',
                     bEnablePSSMShadows='True' if level >= 2 else 'False',
                     AmbientOcclusion=ao)
        changes['HBAO'] = {'Enable': ao}
    return changes


def safe_path(path, allowed):
    resolved = path.resolve()
    if not any(resolved.is_relative_to(root) for root in allowed):
        raise ValueError(tr('INI Borderlands 2 hors de la vue privée : {p0}', p0=path))
    return resolved


def child(directory, name):
    """Reuse existing spelling: Wine is case-insensitive, Linux paths are not."""
    if directory.is_dir():
        entries = [p for p in directory.iterdir() if p.name.casefold() == name.casefold()]
        if len(entries) > 1:
            raise ValueError(tr('Chemin INI ambigu : {p0}/{p1}', p0=directory, p1=name))
        if entries:
            return entries[0]
    return directory / name


def willow_root(directory, kind):
    binaries = 'win64' if kind == GOTY else 'win32'
    if directory.name.casefold() == binaries and directory.parent.name.casefold() == 'binaries':
        return directory.parent.parent
    return directory


def goty_mounts(directory, plan):
    from contextlib import nullcontext
    from partydeck_umu import remember_game_mounts
    if plan.get('kind') != GOTY:
        return nullcontext()
    return remember_game_mounts(willow_root(directory, GOTY), Path(plan['player']), 'BorderlandsGOTY.exe')


def targets(prefix, allowed, kind=BL2):
    users = safe_path(child(child(prefix, 'drive_c'), 'users'), allowed)
    excluded = {'public', 'default', 'default user', 'all users'}
    candidates = [p for p in users.iterdir() if p.name.casefold() not in excluded
                  and p.is_dir()] if users.is_dir() else []
    existing, fallbacks = [], []
    for user in sorted(candidates):
        safe_path(user, allowed)
        documents = [p for p in user.iterdir() if p.name.casefold() in ('documents', 'my documents')]
        if not documents:
            documents = [user/'Documents']
        for document in documents:
            target = safe_path(document, allowed)
            for name in ('My Games',DOCUMENTS[kind],'WillowGame','Config','WillowEngine.ini'):
                target = child(target, name)
                safe_path(target, allowed)
            target = safe_path(target, allowed)
            (existing if target.is_file() else fallbacks).append(target)
    # Patch existing configs only if found; otherwise initialize each actual user
    # so that a subsequent UMU root -> steamuser conversion carries the settings.
    return list(dict.fromkeys(existing or fallbacks))


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd, temporary = tempfile.mkstemp(prefix='.partydeck-bl2-', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def decode(data):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode('utf-16'), 'utf-16'
    if data.startswith(codecs.BOM_UTF8):
        return data.decode('utf-8-sig'), 'utf-8-sig'
    try:
        return data.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        return data.decode('cp1252'), 'cp1252'


def original_language(text):
    section, value = None, None
    for line in text.splitlines():
        header = re.match(r'^\s*\[([^\]]+)\]',line)
        if header:
            section = header[1].casefold()
        match = re.match(r'^\s*Language\s*=\s*([a-zA-Z_-]+)\s*(?:[;#].*)?$',line,re.I)
        if section == 'settings' and match:
            value = match[1]
    return value


def backup_path(player, path, kind=BL2):
    return player/f'{kind}-before'/(path.stem+'-'+hashlib.sha256(os.fsencode(path)).hexdigest()[:16]+'.ini')


def is_partial_goty_engine(text, width, height):
    # Older builds could create WillowEngine.ini with only our display overrides.
    # Normalize those values so a previous layout or VSync setting still matches.
    # These stubs used the same forced borderless settings that BL2 still uses.
    display = overrides({'vsync': 'on'}, width, height, BL2)
    return patch_ini(text.replace('\r\n', '\n'), display) == patch_ini('', display)


def retire_goty_monitor_override(prefix, player, wine, allowed, old_aspects):
    # The helper identifies recent builds. The earlier test set only two AppDefaults
    # entries and left a private template containing the injected aspect ratio.
    registry = safe_path(prefix/'user.reg', allowed)
    if not registry.is_file():
        return
    data = registry.read_bytes()
    helper = 'partydeck-goty-display.exe'
    if helper.encode() in data:
        marker = helper
        candidates = (helper, 'BorderlandsGOTY.exe', 'wineboot.exe', 'explorer.exe')
    elif old_aspects:
        marker = 'BorderlandsGOTY.exe'
        candidates = (marker, 'explorer.exe')
    else:
        return
    apps = []
    for app in candidates:
        section = fr'[Software\\Wine\\AppDefaults\\{app}\\X11 Driver]'.encode()
        found = re.search(rb'^' + re.escape(section) + rb'[^\n]*\n(.*?)(?=^\[|\Z)', data, re.I | re.S | re.M)
        if found and re.search(rb'^"EmulateModelist"="Y"\r?$', found[1], re.M):
            apps.append(app)
    if marker in apps:
        from partydeck_display import import_wine_registry
        sections = [fr'[HKEY_CURRENT_USER\Software\Wine\AppDefaults\{app}\X11 Driver]' + '\r\n"EmulateModelist"=-'
                    for app in apps]
        try:
            import_wine_registry(wine, prefix, player, ['Windows Registry Editor Version 5.00', *sections], 64)
        except (OSError, subprocess.SubprocessError) as error:
            print(tr('Borderlands GOTY Enhanced : nettoyage des anciens réglages Wine différé ({p0}).',
                     p0=error), file=sys.stderr, flush=True)


def goty_aspect_slots(text):
    """Locate just the two slots written by the old private display template."""
    slots = {}
    in_section = False
    for i, line in enumerate(text.splitlines(keepends=True)):
        if line.lstrip().startswith('['):
            in_section = line.strip().lower() == '[systemsettings.supportedaspectratios]'
        if in_section:
            match = re.match(r'^\s*SupportedAspectRatio\(([03])\)\s*=\s*([0-9.]+)', line, re.I)
            if match:
                slots[match[1]] = (i, match[2])
    return slots


def retired_goty_aspects(private, default_ini):
    if not private.is_file() or not default_ini.is_file():
        return {}
    previous = decode(private.read_bytes())[0]
    video = re.search(r'^\[SystemSettings\]\s*$(.*?)(?=^\[|\Z)', previous, re.I | re.S | re.M)
    if not video:
        return {}
    dimensions = dict(re.findall(r'^Res([XY])=(\d+)\s*$', video[1], re.M))
    if not dimensions.get('X') or not int(dimensions.get('Y', 0)):
        return {}
    old_slots = goty_aspect_slots(previous)
    tile_ratio = f'{int(dimensions["X"]) / int(dimensions["Y"]):.6f}'
    if '0' not in old_slots or old_slots['0'][1] != tile_ratio:
        return {}
    stock_slots = goty_aspect_slots(decode(default_ini.read_bytes())[0])
    changes = {}
    for slot, (_, old) in old_slots.items():
        stock = stock_slots[slot][1] if slot in stock_slots else None
        if old != stock and (slot == '0' or old == '1.777778'):
            changes[slot] = (old, stock)
    return changes


def restore_goty_aspects(text, changes):
    if not changes:
        return text
    lines = text.splitlines(keepends=True)
    for slot, (i, value) in goty_aspect_slots(text).items():
        if slot not in changes or value != changes[slot][0]:
            continue
        stock = changes[slot][1]
        if stock is None:
            lines[i] = ''
        else:
            lines[i] = re.sub(r'(=\s*)[0-9.]+', lambda m: m[1] + stock, lines[i], count=1)
    return ''.join(lines)


def goty_optional_values(changes):
    # Resolution follows the current viewport on every launch. Other overrides
    # are temporary and can disappear as the player moves to another layout.
    return {(section + '/' + key).casefold(): str(value)
            for section, entries in changes.items() for key, value in entries.items()
            if key not in ('ResX', 'ResY', 'StartupResolutionX', 'StartupResolutionY')}


def goty_scalars(text, keys):
    """Locate only PartyDeck's scalar settings, never UE3's repeated array keys."""
    section = ''
    for i, line in enumerate(text.splitlines(keepends=True)):
        header = re.match(r'^\s*\[([^\]]+)\]', line)
        if header:
            section = header[1].casefold()
            continue
        entry = re.match(r'^[ \t]*([^;#=\s]+)[ \t]*=[ \t]*([^;#\s]+)', line)
        if entry:
            key = section + '/' + entry[1].casefold()
            if key in keys:
                yield key, i, entry


def goty_previous_template(private, original, options, width, height):
    """Recover overrides from older launches and first runs without a player INI."""
    if not private.is_file() or not original.is_file():
        return {}, {}
    keys = goty_optional_values(goty_overrides(options, width, height))

    def values(path):
        return {k: m[2] for k, _, m in goty_scalars(decode(path.read_bytes())[0], keys)}

    stock, prior = values(original), values(private)
    return {k: v for k, v in prior.items() if v == keys[k] and v != stock.get(k)}, stock


def goty_display_record(record, width, height):
    """Only accept scalar pairs for keys this version can actually override."""
    try:
        data = json.loads(record.read_text())
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    # A non-default preset, FOV and VSync include all optional graphics keys.
    custom = dict(defaults(GOTY), preset='high', fov=90, vsync='on')
    allowed = goty_optional_values(goty_overrides(custom, width, height))
    return {k: pair for k, pair in data.items()
            if k in allowed and isinstance(pair, list) and len(pair) == 2
            and all(v is None or isinstance(v, str) and re.fullmatch(r'[-+.\w]+', v) for v in pair)}


def goty_restore_display(player, path, text, changes, template, records):
    """Undo just the settings still equal to what PartyDeck applied last time."""
    backup = safe_path(backup_path(player, path, GOTY), (player,))
    record = safe_path(backup.with_suffix('.display.json'), (player,))
    applied = goty_optional_values(changes)
    prior, stock = template
    video = changes['SystemSettings']
    if record.is_file():
        previous = goty_display_record(record, video['ResX'], video['ResY'])
    else:
        original = stock
        if prior and backup.is_file():
            saved = decode(backup.read_bytes())[0]
            if not is_partial_goty_engine(saved, video['ResX'], video['ResY']):
                original = {k: m[2] for k, _, m in goty_scalars(saved, prior)}
        previous = {k: [v, original.get(k)] for k, v in prior.items()}
    lines = text.splitlines(keepends=True)
    current = {}
    for key, i, entry in goty_scalars(text, applied.keys() | previous.keys()):
        value = entry[2]
        if key in previous and value == previous[key][0]:
            value = previous[key][1]
            if key not in applied:
                line = lines[i]
                lines[i] = '' if value is None else line[:entry.start(2)] + value + line[entry.end(2):]
        current[key] = value
    updated = {key: [value, current.get(key)] for key, value in applied.items()}
    if previous != updated or not record.exists():
        records.append((record, json.dumps(updated).encode()))
    return ''.join(lines)


def bind_willow_defaults(target, private, changes):
    """Let the game generate a complete first-run INI at the split resolution."""
    info = target.stat()
    before = target.read_bytes()
    text, encoding = decode(before)
    patched = patch_ini(text, changes).encode(encoding)
    if patched == before:
        return
    write_bytes(private, patched)
    # UE3 checks the default INI's timestamp to decide whether to regenerate user settings.
    os.utime(private, ns=(info.st_atime_ns, info.st_mtime_ns))
    subprocess.run(['mount', '--bind', str(private), str(target)], check=True)


def game_config_edits(directory, options, index, allowed, player):
    """Set only the persona; retire old language overrides once using our backup."""
    if not options['names'][index] and not (player/'borderlands2-before').is_dir():
        return [], []
    directory = safe_path(directory, allowed)
    candidates = []
    for parts in (('steam_emu.ini',), ('Binaries','Win32','steam_emu.ini')):
        path = directory
        for part in parts:
            path = child(path,part)
            safe_path(path,allowed)
        if path.is_file():
            if path.is_symlink():
                raise ValueError(tr('Configuration Borderlands 2 liée à un autre emplacement : {p0}',p0=path))
            candidates.append(path)
    if not candidates and options['names'][index]:
        raise ValueError(tr('Nom Borderlands 2 : steam_emu.ini introuvable dans la vue privée du jeu. Laissez les noms vides pour utiliser cette installation.'))
    changes = {}
    if options['names'][index]:
        changes['UserName'] = options['names'][index]
    edits, retired = [], []
    for path in dict.fromkeys(candidates):
        before = path.read_bytes()
        # Preserve the legacy non-UTF-8 ASCII-art header exactly; Steam names
        # supplied by the user are encoded as UTF-8 without touching other bytes.
        text = before.decode('utf-8-sig',errors='surrogateescape')
        section, appid = None, None
        for line in text.splitlines():
            header = re.match(r'^\s*\[([^\]]+)\]',line)
            if header:
                section = header[1].casefold()
            value = re.match(r'^\s*AppId\s*=\s*(\d+)\s*(?:[;#].*)?$',line,re.I)
            if section == 'settings' and value:
                appid = value[1]
        if appid != '49520':
            if options['names'][index]:
                raise ValueError(tr('Configuration steam_emu.ini non reconnue pour Borderlands 2 : {p0}',p0=path))
            continue
        values = dict(changes)
        backup = backup_path(player,path)
        stamp = player/'borderlands2-language-retired'/backup.name
        safe_path(stamp,(player,))
        if not stamp.exists():
            if backup.is_file():
                safe_path(backup,(player,))
                previous = original_language(backup.read_bytes().decode('utf-8-sig',errors='surrogateescape'))
                if previous is not None:
                    values['Language'] = previous
            retired.append(stamp)
        after = patch_ini(text,{'Settings':values}).encode('utf-8',errors='surrogateescape')
        if before.startswith(codecs.BOM_UTF8):
            after = codecs.BOM_UTF8 + after
        edits.append((path,before,after))
    return edits, retired


def apply_config(prefix, payload, private_binds=PRIVATE_BINDS, directory=None, wine=None):
    player = Path(payload['player']).resolve()
    prefix = prefix.resolve()
    kind = payload.get('kind', BL2)
    options = validate(payload['settings'], kind)
    index = payload.get('index',0)
    if type(index) is not int or index not in range(4):
        raise ValueError(tr('Numéro de joueur {p0} invalide.', p0=TITLES[kind]))
    width, height = payload['width'], payload['height']
    allowed = tuple(p.resolve() for p in (prefix, player, *private_binds))
    game_roots = (*allowed, Path(payload['pc_content']).resolve()) if payload.get('pc_content') else allowed
    default_ini = None
    old_aspects = {}
    template = ({}, {})
    records = []
    if kind == GOTY:
        screen_players = payload.get('screen_players', 2)
        shared = screen_players > 1
        coop = payload.get('session_players', screen_players) > 1
        changes = goty_overrides(options, width, height, shared=shared, coop=coop)
        if directory is not None:
            game = willow_root(directory, kind)
            # .pc keeps its mounted game content outside the separate Wine prefix.
            default_ini = safe_path(child(child(child(game, 'WillowGame'), 'Config'), 'DefaultEngine.ini'), game_roots)
            private = safe_path(player/'goty-coop-DefaultEngine.ini', (player,))
            old_aspects = retired_goty_aspects(private, default_ini)
            template = goty_previous_template(private, default_ini, options, width, height)
            scale = options['hud_scale'] or (125 if width < height else 100)
            if shared and (width < height or scale != 100):
                from partydeck_goty_hud import bind_gameplay_hud
                bind_gameplay_hud(game, player, game_roots, width, height, scale)
        if wine:
            retire_goty_monitor_override(prefix, player, wine, allowed, old_aspects)
    else:
        changes = overrides(options, width, height, kind)
    prefixes = [prefix]
    for name in ('materialized-prefixes', 'compatdata', 'merged-prefixes'):
        root = player/'umu-private'/name
        if root.is_dir():
            for path in root.iterdir():
                for candidate in (path, path/'pfx'):
                    if (candidate/'drive_c'/'users').is_dir():
                        safe_path(candidate, (player,))
                        prefixes.append(candidate)
    paths = []
    for candidate in dict.fromkeys(prefixes):
        paths.extend(targets(candidate, allowed, kind))
    if kind == BL2 and payload.get('horizontal_pair') and directory is not None:
        # UE3 may regenerate a partial user INI from 1280x720 defaults on first
        # boot. Give it a complete private template before Wine creates the user.
        if not paths or any(not path.is_file() for path in paths):
            game = safe_path(willow_root(directory, kind), game_roots)
            candidate = child(child(child(game, 'WillowGame'), 'Config'), 'DefaultEngine.ini')
            template_ini = safe_path(candidate, game_roots)
            if template_ini.is_file():
                default_ini = template_ini
                private = safe_path(player/'bl2-coop-DefaultEngine.ini', (player,))
    if kind == BL2 and not paths and not payload.get('horizontal_pair'):
        raise ValueError(tr('Préfixe {p0} sans utilisateur Wine. Lancez d’abord le jeu une fois en solo.', p0=TITLES[kind]))
    # Validate and prepare every path before touching any player configuration.
    edits, retired = (game_config_edits(directory or prefix/'drive_c/game',options,index,game_roots,player)
                      if kind == BL2 else ([], []))
    incomplete = []
    for path in dict.fromkeys(paths):
        if (kind == GOTY or default_ini is not None) and not path.is_file():
            # The engine needs to generate its complete configuration on first boot.
            continue
        before = path.read_bytes() if path.exists() else b''
        text, encoding = decode(before)
        if kind == GOTY and is_partial_goty_engine(text, payload['width'], payload['height']):
            incomplete.append((path, before))
            continue
        if kind == GOTY:
            text = goty_restore_display(player, path, text, changes, template, records)
        after = patch_ini(restore_goty_aspects(text, old_aspects), changes).encode(encoding)
        edits.append((path,before,after))
    for path, before in incomplete:
        backup = safe_path(backup_path(player, path, kind), (player,))
        if backup.exists():
            original = backup.read_bytes()
            text, encoding = decode(original)
            if not is_partial_goty_engine(text, payload['width'], payload['height']):
                text = goty_restore_display(player, path, text, changes, ({}, {}), records)
                write_bytes(path, patch_ini(restore_goty_aspects(text, old_aspects), changes).encode(encoding))
                continue
        elif before:
            write_bytes(backup, before)
        path.unlink()
        print(tr('Borderlands GOTY Enhanced : configuration privée incomplète retirée pour régénération : {p0}',
                 p0=path), flush=True)
    for path,before,after in edits:
        if before == after:
            continue
        backup = backup_path(player,path,kind)
        if before and not backup.exists():
            write_bytes(backup,before)
        write_bytes(path,after)
    for record, content in records:
        write_bytes(record, content)
    if default_ini is not None and default_ini.is_file():
        # Keep the previous template until all existing player INIs have been migrated.
        if kind == BL2:
            from partydeck_umu import remember_game_mounts
            with remember_game_mounts(game, player, 'Borderlands2.exe'):
                bind_willow_defaults(default_ini, private, changes)
        else:
            bind_willow_defaults(default_ini, private, changes)
    for stamp in retired:
        safe_path(stamp,(player,))
        write_bytes(stamp,b'Language override retired\n')


def prefetch_dlc(game, *, max_bytes=16 * 1024 * 1024, seconds=6):
    """Prime the filesystem cache during Wine startup, leaving enumeration to BL2."""
    dlc = game / 'DLC'
    if dlc.is_symlink() or not dlc.is_dir():
        return 0, 0
    deadline = time.monotonic() + seconds
    total = files = 0
    packs = [p for p in islice(dlc.iterdir(), 64) if not p.is_symlink() and p.is_dir()]
    # Read the small descriptors first. Maps, movies, textures and character
    # data do not belong in this pass. Never follow links outside the game.
    for relative in ('Compat/contver.bin', 'Compat/Config/WillowDlc.ini',
                     'Lic/contver.bin', 'Lic/Config/ConfigInstall/WillowDlc.ini', 'Lic/WillowDLC.ini',
                     'Compat/Content/{name}_Startup_SF.upk'):
        for pack in packs:
            if total >= max_bytes or time.monotonic() >= deadline:
                return files, total
            path = pack / relative.format(name=pack.name)
            try:
                if path.resolve(strict=True) != path or not path.is_file():
                    continue
                with path.open('rb') as stream:
                    files += 1
                    while total < max_bytes and time.monotonic() < deadline:
                        chunk = stream.read(min(max_bytes - total, 256 * 1024))
                        if not chunk:
                            break
                        total += len(chunk)
            except (OSError, RuntimeError):
                continue
    return files, total


def warm_game_cache(directory, prefix, payload):
    player = Path(payload['player']).resolve()
    roots = [p.resolve() for p in (prefix, player, *PRIVATE_BINDS)]
    if payload.get('pc_content'):
        roots.append(Path(payload['pc_content']).resolve())
    game = safe_path(willow_root(directory, BL2), roots)
    started = time.monotonic()
    files, size = prefetch_dlc(game)
    elapsed = round(1000 * (time.monotonic() - started))
    out = safe_path(player/'logs/bl2-dlc.log', (player,))
    write_bytes(out, f"prefetch files={files} bytes={size} ms={elapsed}\n".encode())


def install_hook(base, rom, player):
    from partydeck_anchor import instrument_native
    from partydeck_profiles import profile_path, read_profile, atomic_write
    if not profile_path(base,rom).exists():
        return
    profile = read_profile(base,rom)
    kind = profile.get('adapter')
    if kind not in TITLES:
        return
    options = validate(profile[kind], kind)
    width = int(os.environ.get('PARTYDECK_PLAYER_WIDTH','0'))
    height = int(os.environ.get('PARTYDECK_PLAYER_HEIGHT','0'))
    overrides(options,width,height,kind)  # Refuse unavailable dimensions before starting Wine.
    payload = player/f'{kind}-launch.json'
    index = int(player.name.removeprefix('j')) - 1
    if index not in range(4):
        raise ValueError(tr('Numéro de joueur {p0} invalide.', p0=TITLES[kind]))
    launch = dict(kind=kind, settings=options, player=str(player), index=index, width=width, height=height)
    launch['session_players'] = int(os.environ.get('PARTYDECK_SESSION_PLAYERS', '1'))
    launch['screen_players'] = int(os.environ.get('PARTYDECK_SCREEN_PLAYERS', launch['session_players']))
    if kind == BL2:
        launch['horizontal_pair'] = (os.environ.get('PARTYDECK_SESSION_SPLIT') == 'horizontal'
                                     and launch['screen_players'] == 2)
        guest = profile.get('play_mode') == 'lan' and profile.get('lan_role') == 'guest'
        first = launch['session_players'] - launch['screen_players'] if guest else 0
        launch['prefetch_dlc'] = launch['session_players'] > 1 and index == first
    if rom.suffix.lower() == '.pc':
        launch['pc_content'] = str(rom.resolve())
    atomic_write(payload, json.dumps(launch))
    binary = shutil.which('batocera-wine')
    if not binary:
        raise RuntimeError(tr('batocera-wine introuvable.'))
    binary = Path(binary).resolve()
    hook = [sys.executable,str(base/'partydeck_borderlands2.py'),str(payload)]
    replacement = player/f'batocera-wine-{kind}'
    atomic_write(replacement,instrument_native(binary.read_text(), hook, prefix_argument=True,
                                               wine_argument=kind == GOTY),0o755)
    subprocess.run(['bash','-n',str(replacement)],check=True)
    subprocess.run(['mount','--bind',str(replacement),str(binary)],check=True)


if __name__ == '__main__':
    title = TITLES[BL2]
    try:
        payload = json.loads(Path(sys.argv[1]).read_text())
        title = TITLES[payload.get('kind', BL2)]
        if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != payload['player']:
            raise ValueError(tr('Le profil {p0} doit être appliqué dans la session Wine privée du joueur.', p0=title))
        # Arguments: payload, current game directory, native Wine prefix.
        directory = Path(sys.argv[2])
        warm = payload.get('kind') == BL2 and payload.get('prefetch_dlc')
        if sys.argv[4:] == ['--prefetch-dlc']:
            if warm:
                warm_game_cache(directory, Path(sys.argv[3]), payload)
            raise SystemExit(0)
        with goty_mounts(directory, payload):
            apply_config(Path(sys.argv[3]), payload, directory=directory,
                         wine=sys.argv[4] if len(sys.argv) > 4 else None)
        if warm:
            # Do not keep the launcher's pipes open or delay the game on a slow NAS.
            try:
                subprocess.Popen([sys.executable, '-B', __file__, *sys.argv[1:4], '--prefetch-dlc'],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass
    except (OSError,ValueError,KeyError,TypeError) as error:
        print(f'Windows Party / {title} : {error}',file=sys.stderr)
        raise SystemExit(1)
