"""Most Wanted 2005 LAN and Together campaign configuration.

The LAN configuration follows the Nucleus handler v10 settings.
No Nucleus code, game binaries, saves or mod binaries are redistributed.
"""
from partydeck_i18n import tr
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
import ipaddress,json,os,re,shutil,subprocess,sys,time,uuid,hashlib
from partydeck_borderlands2 import child,decode,patch_ini,write_bytes,PRIVATE_BINDS
from partydeck_l4d2 import safe_path
import partydeck_nfsu2 as nfsu2


TOGETHER_VERSION = '1.10.7'
TOGETHER_PORT = 47555
TOGETHER_HOST = 'PARTYDECK_NFSMW_TOGETHER_HOST'
TOGETHER_PLUGIN = 'partydeck-mwtogether.asi'
TOGETHER_MODES = ('together', 'lan-together')
MODES = ('lan', *TOGETHER_MODES)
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
    return dict(mode='lan', host='auto', throttle=6, music_j1_only=True, start_delay=0,
                private_lan=True, controller_enter=True, together_asi_loader='game',
                together_peer_stream='keep', together_perf='keep', together_skip_prologue='keep')


def together_enabled(profile):
    return bool(profile and profile.get('adapter') == 'nfsmw-lan'
                and profile.get('nfsmw', {}).get('mode') in TOGETHER_MODES)


def validate(data):
    if not isinstance(data,dict):raise ValueError(tr('Réglages Most Wanted LAN invalides.'))
    out={k:data.get(k,v) for k,v in defaults().items()}
    if not isinstance(out['host'],str):raise ValueError(tr('Adresse LAN Most Wanted invalide.'))
    if out['host']!='auto':
        try:
            ip=ipaddress.IPv4Address(out['host'])
            if ip.is_unspecified or ip.is_loopback or ip.is_multicast or int(ip)==0xffffffff:raise ValueError()
        except ValueError:raise ValueError(tr('Adresse LAN Most Wanted invalide.')) from None
    if (out['mode'] not in MODES
            or out['together_asi_loader'] not in ('game', 'recommended')
            or out['together_peer_stream'] not in ('keep', 'on', 'off')
            or out['together_perf'] not in ('keep', 'on', 'off')
            or out['together_skip_prologue'] not in ('keep', 'on', 'off')
            or type(out['throttle']) is not int or not 1<=out['throttle']<=1000
            or type(out['private_lan']) is not bool or type(out['controller_enter']) is not bool or type(out['music_j1_only']) is not bool or type(out['start_delay']) is not int
            or out['start_delay'] not in (0,15,30,60)):
        raise ValueError(tr('Réglages Most Wanted LAN invalides.'))
    return out


def host_ip(setting):
    if setting!='auto':return validate(dict(host=setting))['host']
    try:
        data=json.loads(subprocess.check_output(['ip','-j','-4','route','get','1.1.1.1'],text=True,timeout=3))
        if not isinstance(data,list):data=[]
        for row in data:
            if not isinstance(row,dict):continue
            value=row.get('prefsrc') or row.get('src')
            if value:return validate(dict(host=value))['host']
    except (OSError,ValueError,subprocess.SubprocessError):pass
    raise ValueError(tr('IP LAN introuvable ; renseignez l’adresse du PC dans Réseau Most Wanted.'))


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


def configure_asi_loader(directory, player, base, use_recommended):
    loader = safe_path(child(directory, 'dinput8.dll'), (directory,))
    installed = loader.is_file()
    if installed and not use_recommended:
        print(tr('Together {p0} · chargeur ASI du jeu', p0=player.name.upper()), flush=True)
        return
    with together_archive(base, ASI_LOADER) as archive:
        binary = archive.read('dinput8.dll')
    if not installed:
        write_bytes(loader, binary)
    elif loader.read_bytes() == binary:
        print(tr('Together {p0} · le jeu utilise déjà Ultimate ASI Loader x86 {p1}',
                 p0=player.name.upper(), p1=ASI_LOADER_VERSION), flush=True)
        return
    else:
        # Cover the original only inside the player's launch namespace.
        replacement = safe_path(player / 'nfsmw-together-dinput8.dll', (player,))
        write_bytes(replacement, binary)
        subprocess.run(['mount', '--bind', str(replacement), str(loader)], check=True)
    print(tr('Together {p0} · Ultimate ASI Loader x86 {p1}',
             p0=player.name.upper(), p1=ASI_LOADER_VERSION), flush=True)


def configure_together(directory, scripts, player, payload, base):
    index, count = payload['index'], payload['count']
    if type(count) is not int or not 2 <= count <= 4 or index >= count:
        raise ValueError(tr('La campagne Together exige de 2 à 4 joueurs.'))
    if not payload.get('private_lan'):
        raise ValueError(tr('Together exige le réseau privé de PartyDeck.'))
    host = validate({'host': payload['host']})['host']
    if host == 'auto':
        raise ValueError(tr('Together exige le réseau privé de PartyDeck.'))
    if not safe_path(child(directory, 'speed.exe'), (directory,)).is_file():
        raise ValueError(tr('Together exige speed.exe de Most Wanted 2005 sur PC (v1.3).'))

    # Files in this game view belong to the player's bottle. Use a distinct ASI
    # name so switching back to LAN can remove our own plugin unambiguously.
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
                   Port=TOGETHER_PORT, AutoConnect=int(payload['settings']['mode'] == 'together'),
                   MaxPlayers=count)
    changes = {'Network': network, 'UI': {'TogetherSetupDone': 1}}
    for option, section, key in (('together_peer_stream', 'Coop', 'StreamAroundPeer'),
                                 ('together_perf', 'Debug', 'Perf')):
        value = payload['settings'].get(option, 'keep')
        if value != 'keep':
            changes[section] = {key: int(value == 'on')}
    prepared = patch_ini(text, changes).encode(codec)
    configure_asi_loader(directory, player, base,
                         payload['settings'].get('together_asi_loader') == 'recommended')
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


def apply_config(directory,prefix,payload,private_binds=PRIVATE_BINDS,*,base=None):
    player=Path(payload['player']).resolve();prefix=prefix.resolve()
    allowed=tuple(p.resolve() for p in (prefix,player,*private_binds))
    directory=safe_path(directory,allowed)
    options=validate(payload['settings']);index=payload['index']
    if type(index) is not int or index not in range(4):raise ValueError(tr('Numéro de joueur Most Wanted invalide.'))
    width,height=payload['width'],payload['height']
    if any(type(v) is not int or not 64<=v<=16384 for v in (width,height)):
        raise ValueError(tr('Dimensions Most Wanted invalides.'))
    edits=[]
    def prepare(path,changes):
        path=safe_path(path,allowed)
        original=path.read_bytes();text,codec=decode(original)
        after=patch_ini(text,changes).encode(codec)
        backup=safe_path(player/'nfsmw-before'/(hashlib.sha256(os.fsencode(path)).hexdigest()[:16]+'.bak'),(player,))
        edits.append((path,original,after,backup))
    scripts=safe_path(child(directory,'scripts'),allowed)
    mode = options['mode']
    together = mode in TOGETHER_MODES
    lan = mode != 'together'
    if lan:
        cfg=safe_path(child(directory,'server.cfg'),allowed)
        dll=safe_path(child(directory,'server.dll'),allowed)
        if not cfg.is_file() or not dll.is_file():raise ValueError(tr('Most Wanted : server.cfg ou server.dll absent.'))
        host=payload['lan_host'] if together else payload['host'];validate(dict(host=host))
        if host=='auto':raise ValueError(tr('Adresse LAN Most Wanted invalide.'))
        port=9900 if payload.get('private_lan') else 9900+index
        # Retain Nucleus's SERVER section and original unsectioned defaults.
        prepare(cfg,{'SERVER':dict(PORT=port,LAN_THROTTLE=options['throttle'],TRUST='255.255.255.255',
            ADDR=f'%%bind("{host}:{port}")',TRUST_MATCH=f'%%bind("{host}")')})
    extra=safe_path(child(scripts,'NFSMWExtraOptionsSettings.ini'),allowed)
    wide=safe_path(child(scripts,'NFSMostWanted.WidescreenFix.ini'),allowed)
    misc = dict(AllowMultipleInstances=1, WindowedMode=2,
                EnableMusic=int(not options['music_j1_only'] or index == 0))
    skip_prologue = options['together_skip_prologue']
    if together and skip_prologue != 'keep':
        extra_plugin = safe_path(child(scripts, 'NFSMWExtraOptions.asi'), allowed)
        if extra.is_file() and extra_plugin.is_file():
            misc['SkipCareerIntro'] = int(skip_prologue == 'on')
        elif skip_prologue == 'on':
            print(tr('Together J{p0} · Le passage du prologue exige Extra Options et son fichier INI.',
                     p0=index + 1), flush=True)
    if extra.is_file():
        prepare(extra,{'Misc':misc})
    if wide.is_file():prepare(wide,{'MAIN':dict(ResX=width,ResY=height)})
    if lan:
        for name in ('NFSMWExtraOptions.asi','NFSMostWanted.WidescreenFix.asi','NFSMWHUDAdapter.asi'):
            if not safe_path(child(scripts,name),allowed).is_file():
                print(tr('Most Wanted : mod absent ({p0}) ; adaptation réseau seule, compatibilité non garantie.',p0=name),flush=True)
    for path,before,after,backup in edits:
        if before!=after and not backup.exists():write_bytes(backup,before)
    if together:
        configure_together(directory, scripts, player, payload, base or Path(__file__).resolve().parent)
    else:
        disable_together(scripts, player)
    if lan:
        # Use a private copy of the LAN library with unchanged contents.
        write_bytes(dll,dll.read_bytes())
    for path,before,after,backup in edits:
        if before!=after:write_bytes(path,after)
    if lan:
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
        if index not in range(4):raise ValueError(tr('Numéro de joueur Most Wanted invalide.'))
        if together_enabled(profile):
            host = os.environ.get(TOGETHER_HOST)
            if not (private_ip and host):
                raise ValueError(tr('Together exige le réseau privé de PartyDeck.'))
            dll_overrides.append('dinput8=n,b')
        else:
            host=host_ip(private_ip or settings['host'])
        if settings['mode'] == 'lan' and index and settings['start_delay']:
            print(tr('Most Wanted J{p0} : attente de {p1} s pour préparer le salon J1.',p0=index+1,p1=index*settings['start_delay']),flush=True)
            time.sleep(index*settings['start_delay'])
        config=dict(settings=settings,index=index,host=host,private_lan=bool(private_ip),
                    count=int(os.environ.get('PARTYDECK_SESSION_PLAYERS','1')),
                    width=int(os.environ.get('PARTYDECK_PLAYER_WIDTH','0')),
                    height=int(os.environ.get('PARTYDECK_PLAYER_HEIGHT','0')))
        if settings['mode'] == 'lan-together':
            config['lan_host'] = private_ip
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
                                               dll_override=';'.join(dll_overrides)),0o755)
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
        mode = None if underground else data['settings'].get('mode')
        private_ip = os.environ.get('PARTYDECK_PRIVATE_LAN_IP') or None
        if (os.environ.get('PARTYDECK_PRIVATE_PLAYER')!=str(player) or result.parent.resolve()!=player
                or not re.fullmatch(rf'{game}-result-[0-9a-f]{{32}}\.json',result.name)
                or (underground and (private_ip!=data['host']
                                     or (os.environ.get(nfsu2.UNDERCOOP_PEER) or None)!=data.get('undercoop_peer')))
                or (mode in TOGETHER_MODES and os.environ.get(TOGETHER_HOST) != data['host'])
                or (mode == 'lan-together' and (not private_ip or private_ip != data.get('lan_host')))):
            raise ValueError(tr('Contexte privé Underground 2 invalide.' if underground else 'Contexte privé Most Wanted invalide.'))
        write_bytes(result,b'{"version":1,"code":1}\n')
        directory, prefix = map(Path, sys.argv[2:4])
        if underground:
            from partydeck_umu import remember_game_mounts
            with remember_game_mounts(directory, player, child(directory, 'speed2.exe').name):
                nfsu2.apply_config(directory, prefix, data)
        elif mode in TOGETHER_MODES:
            from partydeck_umu import remember_game_mounts
            with remember_game_mounts(directory, player, child(directory, 'speed.exe').name):
                apply_config(directory, prefix, data)
        else:
            apply_config(directory, prefix, data)
        write_bytes(result,b'{"version":1,"code":0}\n')
    except (OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as error:
        print(f'Windows Party / {title} : {error}',file=sys.stderr);raise SystemExit(1)
