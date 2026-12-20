"""Most Wanted 2005 LAN and Together campaign configuration.

The LAN configuration follows the Nucleus handler v10 settings.
No Nucleus code, game binaries, saves or mod binaries are redistributed.
"""
from partydeck_i18n import tr
from partydeck_lan import fullscreen_lan
from io import BytesIO
from pathlib import Path, PureWindowsPath
from partydeck_display import import_wine_registry, native_mode_registry, native_mode_sections, patch_wine_setting
from partydeck_dependencies import TOGETHER as TOGETHER_ASSETS, LOADER as ASI_LOADER, cached
from zipfile import ZipFile
import ipaddress,json,os,re,shutil,subprocess,sys,uuid,hashlib
from partydeck_borderlands2 import child,decode,patch_ini,write_bytes,PRIVATE_BINDS
from partydeck_l4d2 import safe_path, value
import partydeck_nfsu2 as nfsu2


TOGETHER_VERSION = TOGETHER_ASSETS.version
TOGETHER_PORT = 47555
TOGETHER_HOST = 'PARTYDECK_NFSMW_TOGETHER_HOST'
LEGACY_TOGETHER_PLUGIN = 'partydeck-mwtogether.asi'
STARTUP_PLUGIN = 'partydeck-nfsmw-launch.asi'
STARTUP_CONFIG = 'partydeck-nfsmw-launch.ini'
WSF_SEPTEMBER_SHA256 = 'f3a7f8c04db295154e10987303a7237a8dc70e2ba944d38a79f895ad1f570dd1'
WINE_DISPLAY_APPS = ('explorer.exe', 'speed.exe')
GAME_KEY = r'Software\EA Games\Need for Speed Most Wanted'
MODE = 'lan-together'
SESSIONS = ('lan', 'together')
# Native PC video settings. Presets never touch resolution, VSync or post-processing.
PRESETS = ('keep', 'low', 'medium', 'high', 'max')
PRESET_LEVELS = {
    #                              Low  Medium  High  Max
    'g_PerformanceLevel':           (1,     3,    4,   5),
    'g_WorldLodLevel':              (0,     1,    2,   3),
    'g_CarLodLevel':                (0,     1,    1,   1),
    'g_ShadowDetail':               (0,     1,    1,   2),
    'g_RoadReflectionEnable':       (0,     1,    2,   3),
    'g_CarEnvironmentMapEnable':    (1,     1,    3,   3),
    'g_TextureFiltering':           (0,     1,    2,   2),
}
VIDEO_SWITCHES = {'vsync': 'g_VSyncOn', 'visual_treatment': 'g_VisualTreatment'}
# Native FSAA uses positions on the game's slider. Sample counts depend on
# the D3D9 device. The fix's SMAA filter requires native FSAA to be off.
ANTI_ALIASING = {'keep': None, 'off': 0, 'smaa': 0, 'fsaa1': 1, 'fsaa2': 2, 'fsaa3': 3}
LANGUAGES = {
    'keep': ('Conserver', None),
    'french': ('Français', 'French'),
    'english_us': ('Anglais (États-Unis)', 'English US'),
    'english_uk': ('Anglais (Royaume-Uni)', 'English UK'),
    'german': ('Allemand', 'German'),
    'italian': ('Italien', 'Italian'),
    'spanish': ('Espagnol', 'Spanish'),
    'dutch': ('Néerlandais', 'Dutch'),
    'swedish': ('Suédois', 'Swedish'),
    'danish': ('Danois', 'Danish'),
    'polish': ('Polonais', 'Polish'),
    'russian': ('Russe', 'Russian'),
}
ASI_LOADER_VERSION = ASI_LOADER.version


def matches(rom):
    name=rom.stem.casefold()
    return bool(re.search(r'(?:most[ _-]*wanted|nfsmw)',name) and re.search(r'(?<!\d)2005(?!\d)',name))


def defaults():
    return dict(mode=MODE, multiplayer='ask', throttle=6, music_j1_only=True, unlock_content=False,
                private_lan=True, controller_enter=True, auto_lan=True, together_peer_stream='keep',
                preset='keep', anti_aliasing='keep', vsync='keep', visual_treatment='off',
                together_skip_prologue='keep', language='keep')


def validate(data):
    if not isinstance(data,dict):raise ValueError(tr('Réglages Most Wanted LAN invalides.'))
    out={k:data.get(k,v) for k,v in defaults().items()}
    out.update(mode=MODE, private_lan=True)
    if (out['multiplayer'] not in ('ask', *SESSIONS)
            or out['together_peer_stream'] not in ('keep', 'on', 'off')
            or out['together_skip_prologue'] not in ('keep', 'on', 'off')
            or out['preset'] not in PRESETS
            or out['anti_aliasing'] not in tuple(ANTI_ALIASING)
            or any(out[key] not in ('keep', 'on', 'off') for key in VIDEO_SWITCHES)
            or out['language'] not in tuple(LANGUAGES)
            or type(out['throttle']) is not int or not 1<=out['throttle']<=1000
            or any(type(out[key]) is not bool
                   for key in ('controller_enter', 'music_j1_only', 'unlock_content', 'auto_lan'))):
        raise ValueError(tr('Réglages Most Wanted LAN invalides.'))
    return out


def video_settings(options):
    values = {}
    if options['preset'] != 'keep':
        level = PRESETS.index(options['preset']) - 1
        values.update((name, levels[level]) for name, levels in PRESET_LEVELS.items())
    for key, name in VIDEO_SWITCHES.items():
        if options[key] != 'keep':
            values[name] = int(options[key] == 'on')
    level = ANTI_ALIASING[options['anti_aliasing']]
    if level is not None:
        values['g_FSAALevel'] = level
    return values


def native_display(width, height):
    # Gamescope already exposes the tile as a display. Wine's virtual desktop
    # can hide 1920x540 just as it can hide a portrait mode. A vertical split
    # on an ultrawide monitor need not be portrait either.
    return width < height or os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2'


def address(setting):
    try:
        ip = ipaddress.IPv4Address(setting)
        if not isinstance(setting, str) or ip.is_unspecified or ip.is_loopback or ip.is_multicast or int(ip) == 0xffffffff:
            raise ValueError()
        return str(ip)
    except ValueError:
        raise ValueError(tr('Adresse LAN Most Wanted invalide.')) from None


def together_archive(base, asset, *, fetch=False):
    return ZipFile(BytesIO(cached(base, asset, fetch=fetch)))


def prepare_multiplayer(base, mode):
    # Both modes need the ASI loader for PartyDeck's own startup plugin.
    # A native race must also work without a cached copy of the campaign.
    assets = (TOGETHER_ASSETS, ASI_LOADER) if mode == 'together' else (ASI_LOADER,)
    for asset in assets:
        together_archive(base, asset, fetch=True).close()


def configure_asi_loader(directory, player, base):
    loader = safe_path(child(directory, 'dinput8.dll'), (directory,))
    with together_archive(base, ASI_LOADER) as archive:
        binary = archive.read('dinput8.dll')
    if not loader.exists():
        # This is the player's writable game view.
        write_bytes(loader, binary)
    elif loader.read_bytes() != binary:
        # Cover the game's proxy only inside this player's mount namespace.
        private = safe_path(player / 'nfsmw-dinput8.dll', (player,))
        write_bytes(private, binary)
        subprocess.run(['mount', '--bind', str(private), str(loader)], check=True)
    print(tr('Most Wanted {p0} · Ultimate ASI Loader x86 {p1}',
             p0=player.name.upper(), p1=ASI_LOADER_VERSION), flush=True)


def configure_together(directory, scripts, player, payload, base):
    index, count = payload['index'], payload['count']
    if type(count) is not int or not 2 <= count <= 8 or index >= count:
        raise ValueError(tr('La campagne Together exige de 2 à 8 joueurs.'))
    host = address(payload['host'])
    if not safe_path(child(directory, 'speed.exe'), (directory,)).is_file():
        raise ValueError(tr('Together exige speed.exe de Most Wanted 2005 sur PC (v1.3).'))

    ini = safe_path(child(scripts, 'MWTogether.ini'), (scripts,))
    with together_archive(base, TOGETHER_ASSETS) as archive:
        assets = {name: archive.read(f'scripts\\{name}') for name in
                  ('MWTogether.asi', 'MWTogether.default.ini', 'MWTogether-logo.dds')}
    original = ini.read_bytes() if ini.is_file() else assets['MWTogether.default.ini']
    text, codec = decode(original)
    network = dict(Mode='host' if index == 0 else 'client', HostIP=host, ClientIP='',
                   Port=TOGETHER_PORT, AutoConnect=1,
                   MaxPlayers=count)
    changes = {'Network': network, 'UI': {'TogetherSetupDone': 1}}
    peer_stream = payload['settings'].get('together_peer_stream', 'keep')
    if peer_stream != 'keep':
        changes['Coop'] = {'StreamAroundPeer': int(peer_stream == 'on')}
    prepared = patch_ini(text, changes).encode(codec)
    configure_asi_loader(directory, player, base)
    if not ini.is_file() or ini.read_bytes() != prepared:
        write_bytes(ini, prepared)
    print(tr('Together J{p0} · {p1} · hôte {p2}, port UDP {p3}, {p4} joueurs.',
             p0=index + 1, p1=f'v{TOGETHER_VERSION}', p2=host, p3=TOGETHER_PORT, p4=count), flush=True)
    return assets


def disable_together(scripts, player):
    # Only remove the ASI that PartyDeck previously installed for this player.
    # Keep the mod's private configuration, progression and diagnostic log.
    stamp = player / 'nfsmw-together.asi.sha256'
    if stamp.is_file():
        plugin = child(scripts, LEGACY_TOGETHER_PLUGIN)
        if (plugin.is_file() and not plugin.is_symlink()
                and hashlib.sha256(plugin.read_bytes()).hexdigest() == stamp.read_text()):
            plugin.unlink()


def patch_wine_game_settings(data, settings, *, user=False):
    key = GAME_KEY
    if not user and b'#arch=win32\n' not in data:
        key = key.replace('Software\\', 'Software\\Wow6432Node\\', 1)
    key = key.replace('\\', '\\\\').encode('ascii')
    for name, setting in settings.items():
        data = patch_wine_setting(data, key, name.encode('ascii'), setting.encode('ascii'))
    return data


def patch_user_settings(data, settings, native_modes):
    # Both updates target the same Wine file. Stage a single combined edit.
    data = patch_wine_game_settings(data, settings, user=True)
    return native_mode_registry(data, WINE_DISPLAY_APPS) if native_modes else data


def portable_settings_files(directory, prefix, custom, allowed):
    if custom and custom != '0':
        relative = PureWindowsPath(custom)
        if relative.anchor or '..' in relative.parts:
            return []
        folders = [directory.joinpath(*relative.parts)]
    else:
        users = child(child(prefix, 'drive_c'), 'users')
        folders = []
        if users.is_dir():
            for user in users.iterdir():
                if user.is_dir() and not user.is_symlink() and user.name.casefold() != 'public':
                    documents = child(user, 'Documents')
                    old_documents = child(user, 'My Documents')
                    folders.append(old_documents if not documents.is_dir() and old_documents.is_dir() else documents)
    targets = []
    for folder in folders:
        target = child(child(folder, 'NFS Most Wanted'), 'Settings.ini').resolve()
        if any(target.is_relative_to(root) for root in allowed) and target not in targets:
            targets.append(target)
    return targets


def import_wine_settings(wine, prefix, player, machine, user, native_modes):
    # Import through the same Wine instance that runs the game. A direct edit
    # of system.reg is invisible to a server started by prefix initialization.
    sections = ['Windows Registry Editor Version 5.00']
    for hive, settings in (('HKEY_LOCAL_MACHINE', machine), ('HKEY_CURRENT_USER', user)):
        if not settings:
            continue
        section = [f'[{hive}\\{GAME_KEY}]']
        section.extend(f'"{key}"={value}' for key, value in settings.items())
        sections.append('\r\n'.join(section))
    if native_modes:
        sections.extend(native_mode_sections(WINE_DISPLAY_APPS))
    import_wine_registry(wine, prefix, player, sections, 32)


def check_language(directory, fusion, allowed, language):
    basename = language.split()[0].lower()
    filename = f'{basename.upper()}.BIN'
    text = safe_path(child(child(directory, 'LANGUAGES'), filename), allowed)
    if not text.is_file():
        raise ValueError(tr('Most Wanted : fichier de langue manquant (LANGUAGES/{p0}).', p0=filename))

    # Recent Fusion Fix checks for a story movie in the selected region.
    # The game can use the English release of that movie as a fallback.
    movies = safe_path(child(directory, 'MOVIES'), allowed)
    if movies.is_dir() and fusion.is_file() and b'LANGUAGE.Language' in fusion.read_bytes():
        region = 'ntsc' if language == 'English US' else 'pal'
        candidates = tuple(f'blacklist_01_{name}_{region}.vp6' for name in dict.fromkeys((basename, 'english')))
        if not any(safe_path(child(movies, name), allowed).is_file() for name in candidates):
            raise ValueError(tr('Most Wanted : cinématique de langue manquante pour Fusion Fix (MOVIES/{p0}).',
                                p0=candidates[0]))


def settings_backup(player, path):
    return safe_path(player/'nfsmw-before'/(hashlib.sha256(os.fsencode(path)).hexdigest()[:16]+'.bak'), (player,))


def prepare_game_settings(directory, scripts, prefix, width, height, options, allowed, prepare, stage, *, wine, player):
    language = LANGUAGES[options['language']][1]
    wide = safe_path(child(scripts, 'NFSMostWanted.WidescreenFix.ini'), allowed)
    classic = safe_path(child(scripts, 'NFSMostWanted.WidescreenFix.asi'), allowed)
    fusion = safe_path(child(scripts, 'NFSMostWanted.FusionFix.asi'), allowed)
    using_fusion = fusion.is_file()
    using_classic = classic.is_file()
    classic_data = classic.read_bytes() if using_classic and not using_fusion else b''
    verified_wsf = bool(classic_data) and hashlib.sha256(classic_data).hexdigest() == WSF_SEPTEMBER_SHA256
    dynamic_modes = using_fusion or verified_wsf or b'OPT_VO_PC_RES_{}X{}' in classic_data
    if language:
        check_language(directory, fusion, allowed, language)
    config = safe_path(child(scripts, 'NFSMostWanted.FusionFix.cfg'), allowed) if using_fusion else wide
    original = config.read_bytes() if config.is_file() else b''
    text, codec = decode(original)
    changes = {}
    choices = video_settings(options)
    aa = options['anti_aliasing']
    if aa != 'keep':
        # Never turn off a working native setting for an unavailable filter.
        key = None
        if using_fusion:
            key = 'AntiAliasing'
        elif using_classic and (verified_wsf or b'SMAA' in classic_data or value(text, 'GRAPHICS', 'SMAA') is not None):
            key = 'SMAA'
        if key:
            changes['GRAPHICS'] = {key: int(aa == 'smaa')}
        elif aa == 'smaa':
            choices.pop('g_FSAALevel')
            print(tr('Most Wanted {p0} · SMAA indisponible. Anticrénelage du jeu conservé.',
                     p0=player.name.upper()), flush=True)
    if not dynamic_modes and (using_classic or wide.is_file()):
        changes['MAIN'] = dict(ResX=width, ResY=height)
    elif dynamic_modes and not using_fusion:
        # Undo a previous Split override only if it still matches our edit.
        if fullscreen_lan():
            backup = settings_backup(player, config)
            if backup.is_file():
                saved = decode(backup.read_bytes())[0]
                split = patch_ini(saved, {'MAIN': {'FixHUD': 1}})
                # Changing just SMAA between layouts must not pin the split HUD.
                smaa = value(text, 'GRAPHICS', 'SMAA')
                if smaa is not None:
                    flag = re.split(r'[;#]', smaa, 1)[0].strip()
                    if flag in ('0', '1'):
                        split = patch_ini(split, {'GRAPHICS': {'SMAA': flag}})
                if (re.match(r'^0\s*(?:[;#]|$)', value(saved, 'MAIN', 'FixHUD') or '')
                        and text == split):
                    changes['MAIN'] = {'FixHUD': 0}
        elif re.match(r'^0\s*(?:[;#]|$)', value(text, 'MAIN', 'FixHUD') or ''):
            changes['MAIN'] = {'FixHUD': 1}
    if language and (using_fusion or using_classic):
        changes['LANGUAGE'] = {'Language': language}
        # Older launches could prefix the next comment or section with one or
        # more language names while leaving the Language key empty.
        names = '|'.join(re.escape(name) for _, name in LANGUAGES.values() if name)
        empty_language = r'(^[ \t]*\[LANGUAGE\][ \t]*\r?\n[ \t]*Language[ \t]*=[ \t]*\r?\n)'
        text = re.sub(empty_language + '(?:' + names + r')+(?=[ \t]*(?:;|#|\[|\r?$))',
                      r'\1', text, flags=re.MULTILINE | re.IGNORECASE)
    if changes:
        stage(config, original, patch_ini(text, changes).encode(codec))

    section, portable = ('MAIN', 'PortableSettings') if using_fusion else ('MISC', 'WriteSettingsToFile')
    mode = re.split(r'[;#]', value(text, section, portable) or '', 1)[0].strip().casefold()
    portable_settings = mode in ('1', 'true')
    video = dict(choices)
    if dynamic_modes:
        # Without FirstTime=0 hardware detection can ignore the saved values.
        video['FirstTime'] = 0
        video['g_RacingResolution'] = 0x80000000 | (width << 16) | height
    # RegistryFallback in the dynamic Widescreen Fix and Fusion Fix redirects
    # the game's HKLM accesses to HKCU. Portable mode instead uses Settings.ini.
    machine, user = {}, {}
    if not portable_settings:
        target = user if dynamic_modes else machine
        target.update((key, f'dword:{val:08x}') for key, val in video.items())
    if language:
        # The fix itself still reads the installer's language from HKLM.
        machine['Language'] = f'"{language}"'
        if portable_settings:
            video['Language'] = language
    if portable_settings and video:
        custom = re.split(r'[;#]', value(text, section, 'CustomUserFilesDirectoryInGameDir') or '', 1)[0].strip().strip('"')
        for path in portable_settings_files(directory, prefix, custom, allowed):
            prepare(path, {'Need for Speed Most Wanted': video}, create=True)
    startup_video = choices if user and verified_wsf else None
    native_modes = dynamic_modes and native_display(width, height)
    if wine and (machine or user or native_modes):
        if startup_video is not None and not machine:
            # A matching prefix needs no extra Wine process. The ASI checks
            # again on the live server, even if its disk snapshot was stale.
            registry = safe_path(prefix / 'user.reg', (prefix,))
            if registry.is_file():
                saved = registry.read_bytes()
                if (saved.startswith(b'WINE REGISTRY Version 2\n') and
                        saved == patch_user_settings(saved, user, native_modes)):
                    return startup_video
        try:
            import_wine_settings(wine, prefix, player, machine, user, native_modes)
        except (OSError, subprocess.SubprocessError) as error:
            print(tr('Most Wanted {p0} · import des réglages dans Wine impossible ({p1}).',
                     p0=player.name.upper(), p1=error), flush=True)
            if startup_video is not None and isinstance(error, subprocess.TimeoutExpired):
                # The server can still be writing its registry files.
                return startup_video
        else:
            return startup_video
    if machine:
        registry = safe_path(prefix / 'system.reg', (prefix,))
        if registry.is_file():
            before = registry.read_bytes()
            stage(registry, before, patch_wine_game_settings(before, machine))
    if user or native_modes:
        registry = safe_path(prefix / 'user.reg', (prefix,))
        if registry.is_file():
            before = registry.read_bytes()
            stage(registry, before, patch_user_settings(before, user, native_modes))
    return startup_video


def configure_startup(scripts, base, allowed, index, auto_lan, width, height, *, private_lan=True,
                      together_assets=None, startup_video=None, disable_visual_override=False):
    widescreen = safe_path(child(scripts, 'NFSMostWanted.WidescreenFix.asi'), allowed)
    fusion = safe_path(child(scripts, 'NFSMostWanted.FusionFix.asi'), allowed)
    fix_mode = (not fusion.exists() and widescreen.is_file()
                and hashlib.sha256(widescreen.read_bytes()).hexdigest() == WSF_SEPTEMBER_SHA256)
    if not private_lan and not fix_mode:
        return
    host = private_lan and index == 0 and auto_lan
    config = f'[MostWanted]\nHostLAN={int(host)}\n'
    if fix_mode:
        config += f'Width={width}\nHeight={height}\n'
    files = {**(together_assets or {}), STARTUP_PLUGIN: (base / 'plugins' / STARTUP_PLUGIN).read_bytes(),
             STARTUP_CONFIG: config.encode('ascii')}
    omit = set()
    if fix_mode and private_lan and width * 3 < height * 4 and not fullscreen_lan():
        ini = child(scripts, 'NFSMostWanted.WidescreenFix.ini')
        original = safe_path(ini, allowed)
        text, codec = decode(original.read_bytes() if original.is_file() else b'')
        auto_fit = re.split(r'[;#]', value(text, 'MAIN', 'AutoFitFE') or '1', 1)[0].strip()
        fe_scale = re.split(r'[;#]', value(text, 'MAIN', 'FEScale') or '1', 1)[0].strip()
        try:
            default_scaling = int(auto_fit) != 0 and float(fe_scale) == 1.0
        except ValueError:
            default_scaling = False
        if default_scaling:
            files[STARTUP_CONFIG] += b'AnchorRaceHUD=1\n'
        # This Widescreen Fix accepts a raw offset above 32:9. In a narrow
        # view Auto yields a negative offset, bringing both groups inward.
        # Retain AutoFitFE so the menus still fit the player's window.
        files[ini.name] = patch_ini(text, {'MAIN': {'HudAspectRatioConstraint': 20}},
                                    keep_inline_comments=False).encode(codec)
        # Both ASIs position the same groups. Use Widescreen Fix's positions
        # in this view and keep the original scripts for other layouts.
        omit.update((ini.name, child(scripts, 'NFSMWHUDAdapter.asi').name))
    if fix_mode and startup_video is not None:
        # Check the active prefix from inside speed.exe too. An import can
        # time out or target a prefix that UMU subsequently materializes.
        entries = ''.join(f'{key}={val}\n' for key, val in startup_video.items())
        files[STARTUP_CONFIG] += ('[Video]\nApplyHKCU=1\n' + entries).encode('ascii')
    if disable_visual_override:
        # Extra Options can apply its own treatment. Mask an explicit override
        # in this session's scripts view only, preserving the user's colours.
        extra = child(scripts, 'NFSMWExtraOptionsSettings.ini')
        text, codec = decode(safe_path(extra, allowed).read_bytes())
        key = 'EnableVisualTreatmentOverride'
        if re.match(r'^1\s*(?:[;#]|$)', value(text, 'VisualTreatment', key) or ''):
            files[extra.name] = patch_ini(text, {'VisualTreatment': {key: 0}}).encode(codec)
    # Hide BOTH local aliases from the race. Together would spawn a second
    # physical copy of an opponent already present on the native LAN grid.
    # Only the campaign view adds back our version under its official name.
    replaced = {name.casefold() for name in files}
    if private_lan:
        replaced.update(('mwtogether.asi', LEGACY_TOGETHER_PLUGIN.casefold()))
    omit.update(path.name for path in scripts.iterdir() if path.name.casefold() in replaced)
    nfsu2.mount_private_scripts(scripts, files, omit=omit)


def apply_config(directory,prefix,payload,private_binds=PRIVATE_BINDS,*,base=None,wine=None):
    player=Path(payload['player']).resolve();prefix=prefix.resolve()
    allowed=tuple(p.resolve() for p in (prefix,player,*private_binds))
    directory=safe_path(directory,allowed)
    options=validate(payload['settings']);index,count=payload['index'],payload['count']
    if type(count) is not int or not 1 <= count <= 8 or type(index) is not int or not 0 <= index < count:
        raise ValueError(tr('Numéro de joueur Most Wanted invalide.'))
    multiplayer = count > 1
    campaign = multiplayer and payload['host'] is not None
    race = multiplayer and not campaign
    if race and count > 4:
        raise ValueError(tr('LAN privé : choisissez de 2 à 4 joueurs.'))
    width,height=payload['width'],payload['height']
    if any(type(v) is not int or not 64<=v<=16384 for v in (width,height)):
        raise ValueError(tr('Dimensions Most Wanted invalides.'))
    edits=[]
    def stage(path, original, after):
        edits.append((path, original, after, settings_backup(player, path)))
    def prepare(path, changes, *, create=False):
        path=safe_path(path,allowed)
        original=path.read_bytes() if path.exists() or not create else b''
        text,codec=decode(original)
        stage(path, original, patch_ini(text, changes).encode(codec))
    scripts=safe_path(child(directory,'scripts'),allowed)
    if multiplayer:
        cfg=safe_path(child(directory,'server.cfg'),allowed)
        dll=safe_path(child(directory,'server.dll'),allowed)
        if not cfg.is_file() or not dll.is_file():raise ValueError(tr('Most Wanted : server.cfg ou server.dll absent.'))
        host = address(payload['lan_host'])
        port = 9900
        original = cfg.read_bytes()
        text, codec = decode(original)
        root = None
        native_addr = value(text, None, 'ADDR') or ''
        if re.split(r'[;#]', native_addr, 1)[0].strip() == host and value(text, 'SERVER', 'ADDR') == host:
            # Restore the native address in bottles migrated by the literal-ADDR patch.
            backup = settings_backup(player, cfg)
            previous = value(decode(backup.read_bytes())[0], None, 'ADDR') if backup.is_file() else None
            restored = re.split(r'[;#]', previous or '', 1)[0].strip() or '%%bind("159.153.253.82")'
            root = {'ADDR': restored}
        server = dict(PORT=port, LAN_THROTTLE=options['throttle'], TRUST='255.255.255.255',
                      ADDR=f'%%bind("{host}:{port}")', TRUST_MATCH=f'%%bind("{host}")')
        stage(cfg, original, patch_ini(text, {'SERVER': server}, root=root).encode(codec))
    extra=safe_path(child(scripts,'NFSMWExtraOptionsSettings.ini'),allowed)
    extra_plugin = safe_path(child(scripts, 'NFSMWExtraOptions.asi'), allowed)
    misc = dict(WindowedMode=2, EnableMusic=int(not options['music_j1_only'] or index == 0))
    if multiplayer:
        misc['AllowMultipleInstances'] = 1
    skip_prologue = options['together_skip_prologue'] if campaign else 'keep'
    changes = {'Misc': misc}
    if extra.is_file() and extra_plugin.is_file():
        changes['Gameplay'] = {'UnlockAllThings': int(options['unlock_content'])}
        if skip_prologue != 'keep':
            misc['SkipCareerIntro'] = int(skip_prologue == 'on')
    else:
        if skip_prologue == 'on':
            print(tr('Together J{p0} · Le passage du prologue exige Extra Options et son fichier INI.',
                     p0=index + 1), flush=True)
        if options['unlock_content']:
            print(f'{player.name.upper()} · ' + tr('Le déblocage des contenus exige Extra Options et son fichier INI.'),
                  flush=True)
    if extra.is_file():
        prepare(extra, changes)
    startup_video = prepare_game_settings(directory, scripts, prefix, width, height, options, allowed,
                                          prepare, stage, wine=wine, player=player)
    for path,before,after,backup in edits:
        if before!=after and path.exists() and not backup.exists():write_bytes(backup,before)
    base = base or Path(__file__).resolve().parent
    together_assets = None
    if multiplayer:
        for name in ('NFSMWExtraOptions.asi','NFSMWHUDAdapter.asi'):
            if not safe_path(child(scripts,name),allowed).is_file():
                print(tr('Most Wanted : mod absent ({p0}) ; adaptation réseau seule, compatibilité non garantie.',p0=name),flush=True)
        if campaign:
            together_assets = configure_together(directory, scripts, player, payload, base)
        else:
            configure_asi_loader(directory, player, base)
            print(tr('Most Wanted J{p0} · course LAN sans Together.', p0=index + 1), flush=True)
        # Use a private copy of the LAN library with unchanged contents.
        write_bytes(dll,dll.read_bytes())
    else:
        disable_together(scripts, player)
    for path,before,after,backup in edits:
        if before!=after:write_bytes(path,after)
    configure_startup(scripts, base, allowed, index, race and options['auto_lan'], width, height,
                      private_lan=multiplayer, together_assets=together_assets, startup_video=startup_video,
                      disable_visual_override=(options['visual_treatment'] == 'off'
                                               and extra.is_file() and extra_plugin.is_file()))
    print(tr('Most Wanted J{p0} · écran joueur {p1} × {p2}.', p0=index + 1, p1=width, p2=height), flush=True)
    if multiplayer:
        print(tr('Most Wanted J{p0} : {p1}:{p2}, TRUST_MATCH sans port, LAN_THROTTLE={p3}.',p0=index+1,p1=host,p2=port,p3=options['throttle']),flush=True)


def install_hook(base,rom,player):
    from partydeck_profiles import profile_path,read_profile,atomic_write
    from partydeck_anchor import instrument_native
    if not profile_path(base,rom).exists():return
    profile=read_profile(base,rom)
    private_ip=os.environ.get('PARTYDECK_PRIVATE_LAN_IP') or None
    adapter=profile.get('adapter')
    dll_overrides=[]
    if adapter == nfsu2.ADAPTER:
        settings=profile[nfsu2.PROFILE]
        changes=nfsu2.extra_options(settings, player.name)
        width = int(os.environ.get('PARTYDECK_PLAYER_WIDTH', '0'))
        height = int(os.environ.get('PARTYDECK_PLAYER_HEIGHT', '0'))
        split = os.environ.get('PARTYDECK_SESSION_SPLIT')
        two_views = split in ('horizontal', 'vertical') and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2'
        fov = settings[f'{split}_fov'] if two_views else 0
        use_native = two_views and width > 0 and height > 0
        portrait_ui = use_native and split == 'vertical' and width * 3 < height * 4
        if not private_ip and not changes and not use_native and not fov:
            return
        game=nfsu2.PROFILE
        lobby_flags=nfsu2.lobby_flags(settings, player.name) if private_ip else 0
        ports = os.environ.get(nfsu2.LAN_PORTS) if private_ip else None
        lobby_peers = os.environ.get(nfsu2.LOBBY_PEERS) if lobby_flags or ports is not None else None
        config=dict(host=private_ip, extra_options=changes, lobby_peers=lobby_peers.split(',') if lobby_peers else [],
                    width=width if use_native else 0, height=height if use_native else 0,
                    lan_ports=None if ports is None else [int(p) for p in ports.split(',') if p],
                    lobby_flags=lobby_flags, driving_fov=fov, ui_scale=3 * width / (4 * height) if portrait_ui else None)
    elif adapter == 'nfsmw-lan':
        game='nfsmw'
        settings=profile['nfsmw'];index=int(player.name.removeprefix('j'))-1
        count=int(os.environ.get('PARTYDECK_SESSION_PLAYERS','1'))
        if not 1 <= count <= 8 or not 0 <= index < count:
            raise ValueError(tr('Numéro de joueur Most Wanted invalide.'))
        host = os.environ.get(TOGETHER_HOST) or None
        if count > 1 and not private_ip:
            raise ValueError(tr('Most Wanted exige le réseau privé de PartyDeck.'))
        dll_overrides.append('dinput8=n,b')
        config=dict(settings=settings,index=index,host=host,lan_host=private_ip,count=count,
                    width=int(os.environ.get('PARTYDECK_PLAYER_WIDTH','0')),
                    height=int(os.environ.get('PARTYDECK_PLAYER_HEIGHT','0')))
        use_native = native_display(config['width'], config['height'])
    else:
        return
    result=player/f'{game}-result-{uuid.uuid4().hex}.json'
    payload=player/f'{game}-launch.json'
    atomic_write(payload,json.dumps(dict(game=game,player=str(player),result=str(result),**config)))
    binary=shutil.which('batocera-wine')
    if not binary:raise RuntimeError(tr('batocera-wine introuvable.'))
    binary=Path(binary).resolve();replacement=player/f'batocera-wine-{game}'
    hook=[sys.executable,str(base/'partydeck_nfsmw.py'),str(payload)]
    atomic_write(replacement,instrument_native(binary.read_text(),hook,prefix_argument=True,
                                               dll_override=';'.join(dll_overrides), wine_argument=game == 'nfsmw',
                                               native_display=use_native),0o755)
    subprocess.run(['bash','-n',str(replacement)],check=True)
    atomic_write(result,'{"version":1,"code":1}\n')
    try:subprocess.run(['mount','--bind',str(replacement),str(binary)],check=True)
    except Exception:result.unlink(missing_ok=True);raise
    return result


def finish_launch(path,status):
    try:
        try:data=json.loads(path.read_text())
        except (OSError,ValueError):return 1
        if not isinstance(data,dict):return 1
        if data.get('version')!=1 or type(data.get('code')) is not int or data['code'] not in (0,1):return 1
        return 1 if data['code'] else status
    finally:path.unlink(missing_ok=True)


if __name__=='__main__':
    title='Most Wanted'
    try:
        data=json.loads(Path(sys.argv[1]).read_text());player=Path(data['player']).resolve();result=Path(data['result'])
        underground=data.get('game')==nfsu2.PROFILE
        game=nfsu2.PROFILE if underground else 'nfsmw'
        title='Underground 2' if underground else title
        private_ip = os.environ.get('PARTYDECK_PRIVATE_LAN_IP') or None
        if (os.environ.get('PARTYDECK_PRIVATE_PLAYER')!=str(player) or result.parent.resolve()!=player
                or not re.fullmatch(rf'{game}-result-[0-9a-f]{{32}}\.json',result.name)
                or (underground and private_ip != data['host'])
                or (not underground and (
                    os.environ.get('PARTYDECK_SESSION_PLAYERS', '1') != str(data['count'])
                    or private_ip != data['lan_host']
                    or (os.environ.get(TOGETHER_HOST) or None) != data['host']))):
            raise ValueError(tr('Contexte privé Underground 2 invalide.' if underground else 'Contexte privé Most Wanted invalide.'))
        write_bytes(result,b'{"version":1,"code":1}\n')
        directory, prefix = map(Path, sys.argv[2:4])
        if underground:
            from partydeck_umu import remember_game_mounts
            with remember_game_mounts(directory, player, child(directory, 'speed2.exe').name):
                nfsu2.apply_config(directory, prefix, data)
        else:
            from partydeck_umu import remember_game_mounts
            with remember_game_mounts(directory, player, child(directory, 'speed.exe').name):
                apply_config(directory, prefix, data, wine=sys.argv[4] if len(sys.argv) > 4 else None)
        write_bytes(result,b'{"version":1,"code":0}\n')
    except (OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as error:
        print(f'Windows Party / {title} : {error}',file=sys.stderr);raise SystemExit(1)
