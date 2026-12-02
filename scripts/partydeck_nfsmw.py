"""Most Wanted 2005 LAN and Together campaign configuration.

The LAN configuration follows the Nucleus handler v10 settings.
No Nucleus code, game binaries, saves or mod binaries are redistributed.
"""
from partydeck_i18n import tr
from io import BytesIO
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile
import ipaddress,json,os,re,shutil,subprocess,sys,uuid,hashlib
from partydeck_borderlands2 import child,decode,patch_ini,write_bytes,PRIVATE_BINDS
from partydeck_l4d2 import safe_path, value
import partydeck_nfsu2 as nfsu2


TOGETHER_VERSION = '1.10.7'
TOGETHER_PORT = 47555
TOGETHER_HOST = 'PARTYDECK_NFSMW_TOGETHER_HOST'
TOGETHER_PLUGIN = 'partydeck-mwtogether.asi'
STARTUP_PLUGIN = 'partydeck-nfsmw-launch.asi'
STARTUP_CONFIG = 'partydeck-nfsmw-launch.ini'
WSF_SEPTEMBER_SHA256 = 'f3a7f8c04db295154e10987303a7237a8dc70e2ba944d38a79f895ad1f570dd1'
WINE_DISPLAY_APPS = ('explorer.exe', 'speed.exe')
MODE = 'lan-together'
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
ASI_LOADER_VERSION = '10.0.4'
TOGETHER_ASSETS = ('MWTogether.zip',
                   f'https://github.com/StCost/nfs-most-wanted-together/releases/download/v{TOGETHER_VERSION}/MWTogether.zip',
                   '59694f21b4c1611a8e49a33058e87b78fac16e707d0a5affc8443b867976a6e8', 511299)
ASI_LOADER = ('Ultimate-ASI-Loader-NoPDB.zip',
              f'https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/download/v{ASI_LOADER_VERSION}/Ultimate-ASI-Loader-NoPDB.zip',
              'b329e2b1fec9a64e051f4bac4d5530c6092327a090564db2c25488c47a4865d6', 1098902)


def matches(rom):
    name=rom.stem.casefold()
    return bool(re.search(r'(?:most[ _-]*wanted|nfsmw)',name) and re.search(r'(?<!\d)2005(?!\d)',name))


def defaults():
    return dict(mode=MODE, throttle=6, music_j1_only=True, unlock_content=False,
                private_lan=True, controller_enter=True, auto_lan=False, together_peer_stream='keep',
                together_skip_prologue='keep', language='keep')


def together_enabled(profile, count):
    return bool(profile and profile.get('adapter') == 'nfsmw-lan' and count in (2, 3, 4))


def validate(data):
    if not isinstance(data,dict):raise ValueError(tr('Réglages Most Wanted LAN invalides.'))
    out={k:data.get(k,v) for k,v in defaults().items()}
    out.update(mode=MODE, private_lan=True)
    if (out['together_peer_stream'] not in ('keep', 'on', 'off')
            or out['together_skip_prologue'] not in ('keep', 'on', 'off')
            or out['language'] not in tuple(LANGUAGES)
            or type(out['throttle']) is not int or not 1<=out['throttle']<=1000
            or any(type(out[key]) is not bool
                   for key in ('controller_enter', 'music_j1_only', 'unlock_content', 'auto_lan'))):
        raise ValueError(tr('Réglages Most Wanted LAN invalides.'))
    return out


def address(setting):
    try:
        ip = ipaddress.IPv4Address(setting)
        if not isinstance(setting, str) or ip.is_unspecified or ip.is_loopback or ip.is_multicast or int(ip) == 0xffffffff:
            raise ValueError()
        return str(ip)
    except ValueError:
        raise ValueError(tr('Adresse LAN Most Wanted invalide.')) from None


def together_archive(base, asset, *, fetch=False):
    name, url, digest, size = asset
    cache = base / 'dependencies' / 'nfsmw-together' / TOGETHER_VERSION / name
    try:
        with cache.open('rb') as stream:
            data = stream.read(size + 1)
    except FileNotFoundError:
        data = b''
    if hashlib.sha256(data).hexdigest() != digest:
        if not fetch:
            raise ValueError(tr('Together : archive locale manquante ou invalide ({p0}).', p0=name))
        print(tr('Together : téléchargement de {p0}.', p0=name), flush=True)
        with urlopen(url, timeout=30) as response:
            data = response.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(tr('Together : archive téléchargée invalide ({p0}).', p0=name))
        write_bytes(cache, data)
    return ZipFile(BytesIO(data))


def prepare_together(base):
    # Fetch before the player network namespaces are started.
    for asset in (TOGETHER_ASSETS, ASI_LOADER):
        together_archive(base, asset, fetch=True).close()


def configure_asi_loader(directory, player, base):
    loader = safe_path(child(directory, 'dinput8.dll'), (directory,))
    if loader.is_file():
        print(tr('Together {p0} · chargeur ASI du jeu', p0=player.name.upper()), flush=True)
        return
    with together_archive(base, ASI_LOADER) as archive:
        write_bytes(loader, archive.read('dinput8.dll'))
    print(tr('Together {p0} · Ultimate ASI Loader x86 {p1}',
             p0=player.name.upper(), p1=ASI_LOADER_VERSION), flush=True)


def configure_together(directory, scripts, player, payload, base):
    index, count = payload['index'], payload['count']
    if type(count) is not int or not 2 <= count <= 4 or index >= count:
        raise ValueError(tr('La campagne Together exige de 2 à 4 joueurs.'))
    host = address(payload['host'])
    if not safe_path(child(directory, 'speed.exe'), (directory,)).is_file():
        raise ValueError(tr('Together exige speed.exe de Most Wanted 2005 sur PC (v1.3).'))

    # Files in this game view belong to the player's bottle. Use a distinct ASI
    # name so an existing game-provided installation takes precedence.
    ini = safe_path(child(scripts, 'MWTogether.ini'), (scripts,))
    logo = safe_path(child(scripts, 'MWTogether-logo.dds'), (scripts,))
    own_plugin = safe_path(child(scripts, TOGETHER_PLUGIN), (scripts,))
    installed = safe_path(child(scripts, 'MWTogether.asi'), (scripts,))
    with together_archive(base, TOGETHER_ASSETS) as archive:
        assets = {name: archive.read(f'scripts\\{name}') for name in
                  ('MWTogether.asi', 'MWTogether.default.ini', 'MWTogether-logo.dds')}
    template = safe_path(child(scripts, 'MWTogether.default.ini'), (scripts,))
    original = next((path.read_bytes() for path in (ini, template) if path.is_file()),
                    assets['MWTogether.default.ini'])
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
    if not logo.is_file():
        write_bytes(logo, assets['MWTogether-logo.dds'])
    if not ini.is_file() or ini.read_bytes() != prepared:
        write_bytes(ini, prepared)
    if installed.is_file():
        disable_together(scripts, player)
        version = tr('mod fourni par le jeu')
    else:
        binary = assets['MWTogether.asi']
        write_bytes(player / 'nfsmw-together.asi.sha256',
                    hashlib.sha256(binary).hexdigest().encode('ascii'))
        if not own_plugin.is_file() or own_plugin.read_bytes() != binary:
            write_bytes(own_plugin, binary)
        version = f'v{TOGETHER_VERSION}'
    print(tr('Together J{p0} · {p1} · hôte {p2}, port UDP {p3}, {p4} joueurs.',
             p0=index + 1, p1=version, p2=host, p3=TOGETHER_PORT, p4=count), flush=True)


def disable_together(scripts, player):
    # Only remove the ASI that PartyDeck previously installed for this player.
    # Keep the mod's private configuration, progression and diagnostic log.
    stamp = player / 'nfsmw-together.asi.sha256'
    if stamp.is_file():
        plugin = child(scripts, TOGETHER_PLUGIN)
        if (plugin.is_file() and not plugin.is_symlink()
                and hashlib.sha256(plugin.read_bytes()).hexdigest() == stamp.read_text()):
            plugin.unlink()


def patch_wine_setting(data, key, name, setting):
    if not data.startswith(b'WINE REGISTRY Version 2\n'):
        return data
    header = b'[' + key + b']'
    section = re.search(rb'^' + re.escape(header) + rb'[^\n]*\n(.*?)(?=^\[|\Z)', data, re.I | re.M | re.S)
    body = section[1] if section else b''
    line = b'"' + name + b'"=' + setting
    body, count = re.subn(rb'^"' + re.escape(name) + rb'"=[^\n]*', line, body, flags=re.I | re.M)
    if not count:
        body = line + b'\n' + body
    if section:
        return data[:section.start(1)] + body + data[section.end(1):]
    return data.rstrip(b'\n') + b'\n\n' + header + b'\n' + body + b'\n'


def patch_wine_game_settings(data, settings):
    wow = b'' if b'#arch=win32\n' in data else rb'Wow6432Node\\'
    key = rb'Software\\' + wow + rb'EA Games\\Need for Speed Most Wanted'
    for name, setting in settings.items():
        data = patch_wine_setting(data, key, name.encode('ascii'), setting.encode('ascii'))
    return data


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


def import_wine_settings(wine, prefix, player, settings, native_modes):
    # Import through the same Wine instance that runs the game. A direct edit
    # of system.reg is invisible to a server started by prefix initialization.
    sections = ['Windows Registry Editor Version 5.00']
    if settings:
        section = ['[HKEY_LOCAL_MACHINE\\Software\\EA Games\\Need for Speed Most Wanted]']
        section.extend(f'"{key}"={value}' for key, value in settings.items())
        sections.append('\r\n'.join(section))
    if native_modes:
        # Proton 11's emulated list transposes its native portrait mode.
        # Both Explorer and the game can initialize the shared display cache.
        # Its EmulateModelist switch uses Y to select the actual RandR list.
        sections.extend(f'[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\{app}\\X11 Driver]\r\n'
                        '"EmulateModelist"="Y"' for app in WINE_DISPLAY_APPS)
    with NamedTemporaryFile(prefix='nfsmw-settings-', suffix='.reg', dir=player) as request:
        data = '\r\n\r\n'.join(sections) + '\r\n\r\n'
        request.write(data.encode('utf-16'))
        request.flush()
        # A Batocera prefix can have its Z: mapping disabled.
        subprocess.run([wine, 'reg', 'import', '//?/unix' + request.name, '/reg:32'],
                       env=dict(os.environ, WINEPREFIX=str(prefix)), check=True, timeout=15)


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


def prepare_game_settings(directory, scripts, prefix, width, height, language, allowed, prepare, stage, *, wine, player):
    wide = safe_path(child(scripts, 'NFSMostWanted.WidescreenFix.ini'), allowed)
    classic = safe_path(child(scripts, 'NFSMostWanted.WidescreenFix.asi'), allowed)
    fusion = safe_path(child(scripts, 'NFSMostWanted.FusionFix.asi'), allowed)
    using_fusion = fusion.is_file()
    using_classic = classic.is_file()
    dynamic_modes = using_fusion or (using_classic and b'OPT_VO_PC_RES_{}X{}' in classic.read_bytes())
    if language:
        check_language(directory, fusion, allowed, language)
    config = safe_path(child(scripts, 'NFSMostWanted.FusionFix.cfg'), allowed) if using_fusion else wide
    text = decode(config.read_bytes())[0] if config.is_file() else ''
    changes = {}
    if not dynamic_modes and (using_classic or wide.is_file()):
        changes['MAIN'] = dict(ResX=width, ResY=height)
    elif dynamic_modes and not using_fusion and re.match(r'^0\s*(?:[;#]|$)', value(text, 'MAIN', 'FixHUD') or ''):
        changes['MAIN'] = {'FixHUD': 1}
    if language and (using_fusion or using_classic):
        changes['LANGUAGE'] = {'Language': language}
    if changes:
        prepare(config, changes, create=True)

    section, portable = ('MAIN', 'PortableSettings') if using_fusion else ('MISC', 'WriteSettingsToFile')
    mode = re.split(r'[;#]', value(text, section, portable) or '', 1)[0].strip().casefold()
    # Match the saved video option and let the game run its graphics initialization.
    portable_settings = mode in ('1', 'true')
    portable_values, registry_values = {}, {}
    if dynamic_modes:
        resolution = 0x80000000 | (width << 16) | height
        if portable_settings:
            portable_values['g_RacingResolution'] = resolution
        else:
            registry_values['g_RacingResolution'] = f'dword:{resolution:08x}'
    if language:
        registry_values['Language'] = f'"{language}"'
        if portable_settings:
            portable_values['Language'] = language
    if portable_values:
        custom = re.split(r'[;#]', value(text, section, 'CustomUserFilesDirectoryInGameDir') or '', 1)[0].strip().strip('"')
        for path in portable_settings_files(directory, prefix, custom, allowed):
            prepare(path, {'Need for Speed Most Wanted': portable_values}, create=True)
    native_modes = dynamic_modes and width < height
    if wine and (registry_values or native_modes):
        try:
            import_wine_settings(wine, prefix, player, registry_values, native_modes)
        except (OSError, subprocess.SubprocessError) as error:
            print(tr('Most Wanted {p0} · import des réglages dans Wine impossible ({p1}).',
                     p0=player.name.upper(), p1=error), flush=True)
        else:
            return
    if registry_values:
        registry = safe_path(prefix / 'system.reg', (prefix,))
        if registry.is_file():
            before = registry.read_bytes()
            stage(registry, before, patch_wine_game_settings(before, registry_values))
    if native_modes:
        registry = safe_path(prefix / 'user.reg', (prefix,))
        if registry.is_file():
            before = registry.read_bytes()
            after = before
            for app in WINE_DISPLAY_APPS:
                key = fr'Software\\Wine\\AppDefaults\\{app}\\X11 Driver'.encode('ascii')
                after = patch_wine_setting(after, key, b'EmulateModelist', b'"Y"')
            stage(registry, before, after)


def configure_startup(scripts, base, allowed, index, auto_lan, width, height, *, private_lan=True):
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
    files = {STARTUP_PLUGIN: (base / 'plugins' / STARTUP_PLUGIN).read_bytes(),
             STARTUP_CONFIG: config.encode('ascii')}
    omit = set()
    if fix_mode and private_lan and width * 3 < height * 4:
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
    nfsu2.mount_private_scripts(scripts, files, omit=omit)


def apply_config(directory,prefix,payload,private_binds=PRIVATE_BINDS,*,base=None,wine=None):
    player=Path(payload['player']).resolve();prefix=prefix.resolve()
    allowed=tuple(p.resolve() for p in (prefix,player,*private_binds))
    directory=safe_path(directory,allowed)
    options=validate(payload['settings']);index,count=payload['index'],payload['count']
    if type(count) is not int or not 1 <= count <= 4 or type(index) is not int or not 0 <= index < count:
        raise ValueError(tr('Numéro de joueur Most Wanted invalide.'))
    multiplayer = count > 1
    width,height=payload['width'],payload['height']
    if any(type(v) is not int or not 64<=v<=16384 for v in (width,height)):
        raise ValueError(tr('Dimensions Most Wanted invalides.'))
    edits=[]
    def backup_path(path):
        return safe_path(player/'nfsmw-before'/(hashlib.sha256(os.fsencode(path)).hexdigest()[:16]+'.bak'),(player,))
    def stage(path, original, after):
        edits.append((path, original, after, backup_path(path)))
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
            backup = backup_path(cfg)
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
    skip_prologue = options['together_skip_prologue'] if multiplayer else 'keep'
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
    language = LANGUAGES[options['language']][1]
    prepare_game_settings(directory, scripts, prefix, width, height, language, allowed, prepare, stage,
                          wine=wine, player=player)
    for path,before,after,backup in edits:
        if before!=after and path.exists() and not backup.exists():write_bytes(backup,before)
    base = base or Path(__file__).resolve().parent
    if multiplayer:
        for name in ('NFSMWExtraOptions.asi','NFSMWHUDAdapter.asi'):
            if not safe_path(child(scripts,name),allowed).is_file():
                print(tr('Most Wanted : mod absent ({p0}) ; adaptation réseau seule, compatibilité non garantie.',p0=name),flush=True)
        configure_together(directory, scripts, player, payload, base)
        # Use a private copy of the LAN library with unchanged contents.
        write_bytes(dll,dll.read_bytes())
    else:
        disable_together(scripts, player)
    for path,before,after,backup in edits:
        if before!=after:write_bytes(path,after)
    configure_startup(scripts, base, allowed, index, options['auto_lan'], width, height,
                      private_lan=multiplayer)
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
        campaign=nfsu2.undercoop_enabled(settings)
        peer=os.environ.get(nfsu2.UNDERCOOP_PEER) if campaign else None
        if campaign and (not private_ip or not peer):
            raise ValueError(tr('Undercoop exige le réseau privé de PartyDeck.'))
        if peer:
            dll_overrides.append('dinput8=n,b')
            if player.name == 'j2' and settings['undercoop_mute_j2']:
                # Disable Wine's audio backends only in this game process.
                # A different Extra Options INI would fail Undercoop's inventory.
                dll_overrides.append('winepulse.drv,winealsa.drv,wineoss.drv,winecoreaudio.drv=')
        if not private_ip and not changes:return
        game=nfsu2.PROFILE
        lobby_flags=nfsu2.lobby_flags(settings, player.name) if private_ip and not peer else 0
        lobby_peers=os.environ.get(nfsu2.LOBBY_PEERS) if lobby_flags else None
        config=dict(host=private_ip, extra_options=changes, lobby_peers=lobby_peers.split(',') if lobby_peers else [],
                    lobby_flags=lobby_flags, undercoop_peer=peer)
    elif adapter == 'nfsmw-lan':
        game='nfsmw'
        settings=profile['nfsmw'];index=int(player.name.removeprefix('j'))-1
        count=int(os.environ.get('PARTYDECK_SESSION_PLAYERS','1'))
        if not 1 <= count <= 4 or not 0 <= index < count:
            raise ValueError(tr('Numéro de joueur Most Wanted invalide.'))
        host = os.environ.get(TOGETHER_HOST) or None
        if count > 1 and not (private_ip and host):
            raise ValueError(tr('Together exige le réseau privé de PartyDeck.'))
        dll_overrides.append('dinput8=n,b')
        config=dict(settings=settings,index=index,host=host,lan_host=private_ip,count=count,
                    width=int(os.environ.get('PARTYDECK_PLAYER_WIDTH','0')),
                    height=int(os.environ.get('PARTYDECK_PLAYER_HEIGHT','0')))
    else:
        return
    result=player/f'{game}-result-{uuid.uuid4().hex}.json'
    payload=player/f'{game}-launch.json'
    atomic_write(payload,json.dumps(dict(game=game,player=str(player),result=str(result),**config)))
    binary=shutil.which('batocera-wine')
    if not binary:raise RuntimeError(tr('batocera-wine introuvable.'))
    binary=Path(binary).resolve();replacement=player/f'batocera-wine-{game}'
    hook=[sys.executable,str(base/'partydeck_nfsmw.py'),str(payload)]
    native_display = game == 'nfsmw' and config['width'] < config['height']
    atomic_write(replacement,instrument_native(binary.read_text(),hook,prefix_argument=True,
                                               dll_override=';'.join(dll_overrides), wine_argument=game == 'nfsmw',
                                               native_display=native_display),0o755)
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
                or (underground and (private_ip!=data['host']
                                     or (os.environ.get(nfsu2.UNDERCOOP_PEER) or None)!=data.get('undercoop_peer')))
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
