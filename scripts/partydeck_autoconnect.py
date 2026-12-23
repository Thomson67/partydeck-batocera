"""Per-session launch coordination; edits only the current player's game view."""
from pathlib import Path
import gzip
import hashlib
import ipaddress
import json
import os
import re
import shlex
import socket
import struct
import subprocess
import sys
import time

from partydeck_i18n import tr
from partydeck_umu import staged_file
from partydeck_borderlands2 import (BL2, GOTY, GOTY_FRAMERATE_MODE, TITLES, bl2_horizontal_layout, bl2_portrait_layout,
                                   child, decode, goty_split_camera, safe_path, write_bytes, PRIVATE_BINDS)

ADAPTERS = {'sm64coopdx': 'sm64coopdx', 'l4d2-goldberg': 'l4d2', BL2: BL2, GOTY: GOTY}
EXECUTABLES = {'sm64coopdx': ('sm64coopdx.exe',), 'l4d2': ('left4dead2.exe',),
               BL2: ('borderlands2.exe',), GOTY: ('borderlandsgoty.exe',)}
SDK_SHA256 = 'e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7'
SDK_URL = 'https://github.com/bl-sdk/willow2-mod-manager/releases/download/v3.8/willow2-sdk.zip'
GOTY_SDK_SHA256 = '26f67146a47e5d0f88dd9ac1d346af353a55fe94970f85482d23ff47ddcab619'
GOTY_SDK_URL = 'https://github.com/bl-sdk/willow1-mod-manager/releases/download/v2.3/bl1-enhanced-sdk.zip'
GOTY_COMPATIBILITY = Path('plugins/BorderlandsGOTY')
GOTY_COMPAT_DLLS = ('unrealsdk.dll', 'pyunrealsdk.dll')
GOTY_PREVIOUS_UNREALSDK_SHA256 = 'e14c4f39381bf4b81a225108261a49ce1a0b420e07988ff4bcbdfca8ed1cfdaa'
SDK_BINARIES = {BL2: ('Win32', 'ddraw'), GOTY: ('Win64', 'dinput8')}
SOURCE_HOST = 'partydeck_l4d2_host.cfg'


def context(player):
    token = os.environ.get('PARTYDECK_SESSION_TOKEN', '')
    count = os.environ.get('PARTYDECK_SESSION_PLAYERS', '1')
    if not re.fullmatch('[0-9a-f]{32}', token) or count not in ('2','3','4','5','6','7','8'):
        return None
    return dict(token=token, count=int(count), player=str(player))


def options(data, kind):
    out = dict(automatic=data.get('automatic', True), host_player=data.get('host_player', 1),
               port=data.get('port', 7777 if kind!='l4d2' else 27015))
    if (type(out['automatic']) is not bool or type(out['host_player']) is not int
            or out['host_player'] not in range(1,5) or type(out['port']) is not int
            or not 1024<=out['port']<=65535):
        raise ValueError(tr('Réglages de connexion automatique invalides.'))
    return out


def sdk_source(base, kind):
    root = base/'dependencies'
    if kind == GOTY:
        return root/'bl1-enhanced-sdk-v2.3.zip', GOTY_SDK_SHA256, GOTY_SDK_URL
    return root/'willow2-sdk-v3.8.zip', SDK_SHA256, SDK_URL


def prepare_sdk(base, profile, *, display_only=False):
    """Download a pinned, checksum-verified SDK once, outside the Wine sandbox."""
    kind = (profile or {}).get('adapter')
    if kind not in SDK_BINARIES or not (display_only or options(profile[kind], kind)['automatic']):
        return
    from partydeck_dependencies import package
    name = 'bl1-enhanced-sdk.zip' if kind == GOTY else 'willow2-sdk.zip'
    package(name, base)


def game_arguments(plan):
    host = plan['index']+1==plan['host_player']
    port = str(plan['port'])
    if plan['kind']=='sm64coopdx':
        return ['--server',port] if host else ['--client',plan.get('lan_host', '127.0.0.1'),port]
    if plan['kind']=='l4d2':
        result=['-port',port if host else str(0),
                '+sv_lan','1','+sv_allow_lobby_connect_only','0']
        if host:
            result+=['+lservercfgfile',SOURCE_HOST]
            campaign=plan.get('campaign','menu')
            if campaign!='menu':
                mode=plan.get('campaign_mode','coop')
                if mode in ('coop','realism') and plan.get('difficulty'):
                    result+=['+z_difficulty',plan['difficulty']]
                result+=['+map',campaign,mode]
        elif plan.get('connect_address'):
            result+=['+connect',f'{plan["connect_address"]}:{port}']
        return result
    if plan['kind'] == GOTY and host:
        return [f'-port={port}', f'-multihome={plan["host_address"]}']
    return [f'-port={port}'] if host and port!='7777' else []


def bl2_host_address(plan):
    # In a two-PC session Wine can supply 127.12.34.56 to the LAN browser.
    # J1's private address is known even if the SDK's auto-join is disabled.
    if (plan['kind'] == BL2 and plan.get('lan_host') and plan['count'] > 1
            and plan['index'] + 1 == plan['host_player'] == 1):
        return str(ipaddress.IPv4Address(plan['lan_host']))
    return None


def bl2_window(plan):
    if plan['kind'] == BL2:
        return plan.get('horizontal_resolution') or plan.get('portrait_resolution')


def command_arguments(command, plan):
    """Preserve the original command; recognize only a real target executable."""
    locale = plan.get('bl2_locale')
    window = bl2_window(plan)
    bind_address = bl2_host_address(plan)
    if not plan['automatic'] and not (locale or window or bind_address):
        return command, False
    names='|'.join(re.escape(x) for x in EXECUTABLES[plan['kind']])
    pattern=re.compile(r'(?i)(?:^|[\\/\s\"])(?:'+names+r')(?=[\"\s]|$)')
    target = pattern.search(command)
    if not target:return command,False
    if any(char in command for char in '&|<>\r\n'):return command,False
    flags = game_arguments(plan) if plan['automatic'] else []
    # Do not let two conflicting session controllers silently compete.
    network_flags = r'--server|--client|--coopnet|\+connect|\+map|-port'
    if plan['kind'] == GOTY:
        network_flags += r'|-multihome'
    if flags and re.search(rf'(?i)(?:^|\s)(?:{network_flags})(?:[=\s]|$)',command[target.end():]):
        raise ValueError(tr('Le lanceur du jeu contient déjà des options réseau ; choisissez le mode manuel ou retirez ces options.'))
    if '+lservercfgfile' in flags and re.search(r'(?i)(?:^|\s)"?\+lservercfgfile(?:["\s=]|$)',command):
        host_cfg=flags.index('+lservercfgfile')
        del flags[host_cfg:host_cfg+2]
    if locale or window or bind_address:
        # Keep quoted arguments intact, including descriptive text that mentions a switch.
        end = target.end()
        if command[end:end + 1] == '"':
            end += 1

        def keep_argument(match):
            nonlocal bind_address
            value = match[1].replace('"', '')
            if bind_address and re.match(r'^-?multihome(?:=|$)', value, re.I):
                bind_address = None  # Respect the launcher's explicit binding.
            if window and re.fullmatch(r'-?res[xy]=\d+|-(?:portrait|fullscreen|windowed(?:fullscreen)?)', value, re.I):
                return ''
            if locale and re.fullmatch(r'-language(?:forcooking)?=\w+', value, re.I):
                return ''
            return match[0]

        args = re.sub(r'\s+((?:"[^"]*"|[^"\s]+)+)', keep_argument, command[end:])
        command = command[:end] + args
        if bind_address:
            flags.append(f'-multihome={bind_address}')
            print(tr('Borderlands 2 · J1 utilise l’adresse LAN privée {p0}.', p0=bind_address),
                  file=sys.stderr, flush=True)
        if locale:
            flags.append(f'-languageforcooking={locale}')
        if window:
            width, height = window
            flags.extend((f'-ResX={width}', f'-ResY={height}', '-WindowedFullscreen'))
    if flags:
        command = command.rstrip() + ' ' + ' '.join(flags)
    return command, True


def marker(plan):
    return Path(plan['player']).parent/f'j{plan["host_player"]}'/'autoconnect-host.json'


def lan_ipv4_address():
    # Route lookup selects a source address without sending traffic.
    commands=(['route','get','1.1.1.1'],['addr','show','scope','global'])
    for command in commands:
        try:
            rows=json.loads(subprocess.check_output(['ip','-j','-4',*command],text=True,timeout=3,
                                                    stderr=subprocess.DEVNULL))
            candidates={ipaddress.IPv4Address(value) for row in rows for value in
                        ([row.get('prefsrc') or row.get('src')] if 'get' in command else
                         [item['local'] for item in row.get('addr_info',[])]) if value}
        except (OSError,ValueError,subprocess.SubprocessError):
            continue
        candidates={address for address in candidates if not address.is_loopback and
                    not address.is_unspecified and not address.is_multicast}
        if len(candidates)==1:return str(candidates.pop())
    return None


def bl2_lan_address():
    address=lan_ipv4_address()
    if address:return address
    raise ValueError(tr('Borderlands 2 : adresse IPv4 LAN introuvable. Utilisez le LAN manuel.'))


def bl2_owns_port(player, address, port, proc=Path('/proc'), udp_table=None):
    """Match the port in the host's network namespace to a player-owned socket."""
    table = udp_table or proc/'net/udp'
    local={f'00000000:{port:04X}',f'{socket.inet_aton(address)[::-1].hex().upper()}:{port:04X}'}
    # SM64CoopDX may bind a dual-stack socket in J1's game namespace.
    if udp_table is not None:
        local.add(f'{0:032X}:{port:04X}')
    sockets=set()
    for path in ((table, table.with_name('udp6')) if udp_table is not None else (table,)):
        try:
            rows = path.read_text().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            fields=row.split()
            if len(fields)>9 and fields[1] in local and fields[3]=='07':
                sockets.add(f'socket:[{fields[9]}]')
    if not sockets:return False
    identity=b'PARTYDECK_PRIVATE_PLAYER='+os.fsencode(player)
    for process in proc.glob('[0-9]*/environ'):
        try:
            if identity not in process.read_bytes().split(b'\0'):continue
            for fd in (process.parent/'fd').iterdir():
                try:
                    if os.readlink(fd) in sockets:return True
                except OSError:
                    continue
        except OSError:
            continue
    return False


class WillowHost:
    def __init__(self, player, port, token, address, kind=BL2, *, udp_table=None):
        self.player=player
        self.address=address
        self.port=port
        self.token=token
        self.kind=kind
        self.udp_table=udp_table
        self.path=player/'autoconnect-host.json'
        self.gameplay=player/f'autoconnect-listen-{token}'
        self.next_check=0
        self.ready=False
        self.campaign=None
        self.path.unlink(missing_ok=True)

    def poll(self):
        now=time.monotonic()
        if now<self.next_check:return
        self.next_check=now+1
        campaign=None
        if self.kind == GOTY:
            try:campaign=self.gameplay.read_text(encoding='ascii')
            except (OSError, UnicodeError):pass
        ready=(self.kind != GOTY or bool(campaign)) and bl2_owns_port(
            self.player,self.address,self.port,udp_table=self.udp_table)
        if ready==self.ready and (not ready or campaign==self.campaign):return
        if ready:
            data=dict(token=self.token,ready=True,address=self.address,port=self.port)
            if self.kind == GOTY:
                data['campaign']=campaign
            write_bytes(self.path,json.dumps(data).encode())
            print(tr('{p0} : {p1} écoute sur {p2}:{p3}.',
                     p0=TITLES.get(self.kind, 'SM64CoopDX'),p1=self.player.name.upper(),p2=self.address,p3=self.port),flush=True)
        else:
            self.path.unlink(missing_ok=True)
        self.ready=ready
        self.campaign=campaign if ready else None

    def close(self):
        self.path.unlink(missing_ok=True)
        if self.kind == GOTY:
            self.gameplay.unlink(missing_ok=True)


def udp_bound(port):
    # /proc/net belongs to the shared network namespace even in a private PID ns.
    for table in ('/proc/net/udp','/proc/net/udp6'):
        try:
            for row in Path(table).read_text().splitlines()[1:]:
                address=row.split()[1].split(':')
                if int(address[1],16)==port and int(address[0],16) in (0,0x0100007f):return True
        except (OSError,ValueError,IndexError):pass
    return False


def source_ready(port, timeout=.4, address='127.0.0.1'):
    """A2S_INFO, including the modern challenge round-trip; verify AppID 550."""
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout);sock.connect((address,port))
            request=b'\xff\xff\xff\xffTSource Engine Query\0'
            sock.send(request);data=sock.recv(4096)
            if data[:5]==b'\xff\xff\xff\xffA' and len(data)==9:
                sock.send(request+data[5:]);data=sock.recv(4096)
            if data[:5]!=b'\xff\xff\xff\xffI':return False
            offset=6;fields=[]
            for _ in range(4):
                end=data.index(b'\0',offset);fields.append(data[offset:end]);offset=end+1
            return (struct.unpack_from('<H',data,offset)[0]==550 and bool(fields[1])
                    and not fields[1].lower().startswith((b'background',b'menu',b'startup')))
    except (OSError,ValueError,struct.error):return False


def wait_host(plan, timeout=120):
    if plan['index']+1==plan['host_player']:return True
    deadline=time.monotonic()+timeout
    print(tr('J{p0} : attente de la partie de J{p1}.',p0=plan['index']+1,p1=plan['host_player']),
          file=sys.stderr,flush=True)
    while time.monotonic()<deadline:
        if plan.get('lan_host') and plan['kind'] == 'l4d2':
            if source_ready(plan['port'], address=plan['lan_host']):
                return plan['lan_host']
            time.sleep(.5)
            continue
        try:host=json.loads(marker(plan).read_text())
        except (OSError,ValueError):host=None
        if isinstance(host,dict) and host.get('token')==plan['token']:
            if plan['kind']=='l4d2':
                try:address=str(ipaddress.IPv4Address(host.get('address')))
                except ValueError:address='127.0.0.1'
                for candidate in dict.fromkeys((address,'127.0.0.1')):
                    if source_ready(plan['port'],address=candidate):
                        return candidate
            elif plan.get('lan_host'):
                if host.get('ready') is True:
                    return True
            elif udp_bound(plan['port']):
                return True
        time.sleep(.5)
    print(tr('Hôte non prêt : connexion automatique abandonnée ; utilisez les menus du jeu.'),
          file=sys.stderr,flush=True)
    return False


def source_cfg(directory, allowed):
    game=directory if directory.name.casefold()=='left4dead2' else child(directory,'left4dead2')
    return safe_path(child(game,'cfg'),allowed)


def configure_source_host(cfg, allowed):
    commands=[]
    if child(cfg,'listenserver.cfg').is_file():
        commands.append('exec listenserver.cfg')
    commands.extend(('sv_lan 1','sv_allow_lobby_connect_only 0'))
    write_bytes(safe_path(cfg/SOURCE_HOST,allowed),('\n'.join(commands)+'\n').encode())


def launch_command(command, plan):
    result,direct=command_arguments(command,plan)
    if (plan['kind']=='l4d2' and plan['automatic']
            and plan['index']+1!=plan['host_player']
            and (direct or re.search(r'(?i)\.(?:bat|cmd)(?=["\s]|$)',command))):
        # A paired LAN already has a known server address. Source can retry
        # +connect while the map loads. Split still needs host discovery.
        address=plan.get('lan_host')
        if not address or plan.get('lan_wait_map', False):
            address=wait_host(plan,timeout=120)
        else:
            address=str(ipaddress.IPv4Address(address))
        plan['connect_address']=address or None
        if address:
            print(tr('Left 4 Dead 2 J{p0} : lancement vers {p1}.',p0=plan['index']+1,
                     p1=f'{address}:{plan["port"]}'),file=sys.stderr,flush=True)
            result,direct=command_arguments(command,plan)
    plan.update(direct=direct,original_command=command)
    return result


def restore_batches(directory, player, allowed):
    manifest=player/'autoconnect-batches.json'
    if not manifest.exists():return
    for item in json.loads(manifest.read_text()):
        path=safe_path(directory/item['path'],allowed)
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==item['after']:
            write_bytes(path,bytes.fromhex(item['before']))
    write_bytes(manifest,b'[]')


def prepare_game(directory, prefix, plan):
    player=Path(plan['player']).resolve();directory=directory.resolve()
    allowed=tuple(p.resolve() for p in (prefix,player,*PRIVATE_BINDS))
    if plan.get('pc_content'):
        allowed += (Path(plan['pc_content']).resolve(),)
    safe_path(directory,allowed)
    (player/'autoconnect-sdk-ready').unlink(missing_ok=True)
    restore_batches(directory,player,allowed)
    kind=plan['kind']
    willow=kind in SDK_BINARIES
    host=plan['index']+1==plan['host_player']
    bl2_overrides = kind == BL2 and (plan.get('bl2_locale') or bl2_window(plan)
                                     or bl2_host_address(plan))
    if willow:
        if configure_sdk(directory,player,plan,allowed):
            write_bytes(player/'autoconnect-sdk-ready',b'1')
        elif kind == GOTY and plan.get('private_matchmaking'):
            raise RuntimeError(tr('Le SDK de Borderlands GOTY Enhanced est requis pour la connexion LAN automatique.'))
        if not bl2_overrides and (not host or kind == BL2 and plan['port']==7777):
            return
    if not plan['automatic'] and not bl2_overrides:
        return
    direct=plan.get('direct',False)
    edits=[]
    # Entry batches commonly wrap the actual EXE. Change only recognized game
    # invocations, never helper processes or the source archive/autorun settings.
    if not direct:
        batches=[]
        for token in re.findall(r'"[^"\r\n]*"|[^\s]+',plan.get('original_command','')):
            value=token.strip('"').replace('\\','/')
            if Path(value).suffix.casefold() in ('.bat','.cmd'):
                parts=Path(value).parts
                path=prefix/'drive_c' if parts and parts[0].casefold()=='c:' else directory
                if parts and parts[0].casefold()=='c:':parts=parts[1:]
                for part in parts:path=child(path,part)
                batches.append(path)
        for path in dict.fromkeys(batches):
            if not path.is_file():continue
            safe_path(path,allowed)
            before=path.read_bytes();text,codec=decode(before);lines=[];changed=False
            for line in text.splitlines(keepends=True):
                if re.match(r'\s*(?:@?(?:rem|echo|if|set)\b|::)',line,re.I):lines.append(line);continue
                ending='\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else ''
                modified,found=command_arguments(line.rstrip('\r\n'),plan)
                changed|=found;lines.append(modified+ending)
            if changed:edits.append((path,before,''.join(lines).encode(codec)))
    if not direct and not edits:
        if plan.get('bl2_locale'):
            print(tr('Borderlands 2 : exécutable introuvable dans la commande de lancement. La langue du profil n’a pas pu être appliquée.'), flush=True)
        else:
            print(tr('Lanceur non reconnu : connexion automatique non appliquée ; utilisez les menus du jeu.'),flush=True)
        return
    if not willow and host:
        if udp_bound(plan['port']):raise ValueError(tr('Le port de la partie est déjà occupé. Changez le port dans le profil.'))
        host_data=dict(token=plan['token'])
        if plan['kind']=='l4d2':
            configure_source_host(source_cfg(directory,allowed),allowed)
            host_data['address']=lan_ipv4_address() or '127.0.0.1'
        if not plan.get('lan_host'):
            write_bytes(marker(plan),json.dumps(host_data).encode())
    elif not willow and plan['kind']!='l4d2' and not wait_host(plan):
        # A batch can fall back cleanly; direct EXE arguments already include
        # connect, which the game can cancel back to its main menu.
        if not direct:return
    # Record the originals before editing so an interrupted launch can be retried.
    saved=[]
    for path,before,after in edits:
        location = path.relative_to(directory) if path.is_relative_to(directory) else path
        saved.append(dict(path=str(location),before=before.hex(),after=hashlib.sha256(after).hexdigest()))
    write_bytes(player/'autoconnect-batches.json',json.dumps(saved).encode())
    for path,_,after in edits:
        write_bytes(path,after)


# Only the verified WSGF build needs this private portrait viewport edit.
GOTY_WSGF_SHA256 = 'cc52b027ad895286073f1552aae303580fede48e268bd8eb35a81121d33e2598'
GOTY_PORTRAIT_EXE_SHA256 = '10e841689f1a3a2d44710e34760c1ec40ce83f0b2f5ffd2d2b3657ff3d451118'


def bind_goty_portrait_executable(exe, player):
    if exe.stat().st_size != 41992192:
        return False
    image = bytearray(exe.read_bytes())
    digest = hashlib.sha256(image).hexdigest()
    if digest == GOTY_PORTRAIT_EXE_SHA256:
        return True
    if digest != GOTY_WSGF_SHA256:
        return False
    # In the Win32 viewport resize routine, a desktop ratio < 1 forces
    # windowed mode and overwrites height with width * (desktop W / H).
    # Clear that predicate so the normal mode/size path receives both axes.
    offset = 0x1242B9D
    if image[offset:offset + 3] != bytes.fromhex('0f 92 c0'):
        return False
    image[offset:offset + 3] = bytes.fromhex('30 c0 90')
    with staged_file('goty-portrait-', player) as private:
        private.write(image)
        private.flush()
        os.fchmod(private.fileno(), 0o700)
        subprocess.run(['mount', '--bind', private.name, str(exe)], check=True)
    return True


def needs_willow_sdk(plan):
    # BL2 still needs the window size with the game's own HUD and manual LAN.
    horizontal_ui = plan.get('horizontal_resolution') and (plan['kind'] == GOTY or plan.get('horizontal_layout'))
    return bool(plan['automatic'] or plan.get('portrait_resolution') or plan.get('camera') or horizontal_ui)


def configure_sdk(directory,player,plan,allowed):
    """Install the pinned SDK in the private overlay, preserving other loaders."""
    import zipfile
    kind = plan['kind']
    bin_name, loader_name = SDK_BINARIES[kind]
    loader_name += '.dll'
    title = TITLES[kind]
    root=directory
    if directory.name.casefold()==bin_name.casefold() and directory.parent.name.casefold()=='binaries':
        root=directory.parent.parent
    binary=safe_path(child(child(root,'Binaries'),bin_name),allowed)
    if kind == GOTY and not child(binary, EXECUTABLES[kind][0]).is_file():
        if plan['automatic']:
            print(tr('BorderlandsGOTY.exe introuvable dans Binaries/Win64. Le LAN automatique exige l’édition Enhanced.'),flush=True)
        return False
    cfg=safe_path(child(root,'sdk_mods')/'partydeck_session.json',allowed)
    if cfg.exists():write_bytes(cfg,b'{"automatic":false}')
    if kind == GOTY and plan.get('private_matchmaking'):
        from partydeck_goty_lobby import prepare_view
        prepare_view(binary, player, plan)
    elif kind == GOTY and plan.get('language', 'keep') != 'keep':
        from partydeck_goty_lobby import bind_original_language
        bind_original_language(binary, player, plan['language'])
    if not needs_willow_sdk(plan):
        return False
    archive, digest, _ = sdk_source(Path(plan['base']), kind)
    if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest()!=digest:
        raise ValueError(tr('Archive SDK {p0} invalide.', p0=title))
    with zipfile.ZipFile(archive) as sdk:
        loader=safe_path(child(binary,loader_name),allowed)
        expected=sdk.read(f'Binaries/{bin_name}/{loader_name}')
        if loader.exists() and loader.read_bytes()!=expected:
            print(tr('{p0} : {p1} existant conservé. Connexion automatique indisponible.', p0=title,p1=loader_name),flush=True)
            return False
        entries=[]
        for name in sdk.namelist():
            if name.endswith('/') or '/.stubs/' in name:continue
            relative=Path(name)
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError(tr('Archive SDK {p0} invalide.', p0=title))
            if not (name.startswith(f'Binaries/{bin_name}/') or name.startswith('sdk_mods/')):continue
            target=root
            for part in relative.parts:target=child(target,part)
            target = safe_path(target, allowed)
            original = sdk.read(name)
            data = original
            goty_replacement = (kind == GOTY and relative.parent == Path('Binaries/Win64/Plugins')
                                and relative.name in GOTY_COMPAT_DLLS)
            if goty_replacement:
                bundled = Path(plan['base']) / GOTY_COMPATIBILITY / (relative.name + '.gz')
                data = gzip.decompress(bundled.read_bytes())
            before = target.read_bytes() if target.exists() else None
            if before is not None and before not in (original, data):
                previous = (goty_replacement and relative.name == 'unrealsdk.dll'
                            and hashlib.sha256(before).hexdigest() == GOTY_PREVIOUS_UNREALSDK_SHA256)
                if not previous:
                    print(tr('{p0} : SDK existant conservé. Connexion automatique indisponible.', p0=title),flush=True)
                    return False
            if before != data:
                entries.append((target,data))
        for target,data in entries:
            write_bytes(target,data)
    mod=safe_path(child(root,'sdk_mods')/'partydeck_session'/'__init__.py',allowed)
    write_bytes(mod,(Path(plan['base'])/'partydeck_bl2_session.py').read_bytes())
    data=dict(plan)
    if kind == BL2 and not plan.get('horizontal_layout'):
        data.pop('horizontal_resolution', None)
    if kind == GOTY and plan.get('two_player_portrait'):
        exe = safe_path(child(binary, EXECUTABLES[GOTY][0]), allowed)
        if bind_goty_portrait_executable(exe, player):
            data['native_portrait'] = True
            print(tr('Borderlands GOTY Enhanced utilise la résolution verticale native et la visée du jeu.'), flush=True)
    if kind == GOTY and plan['automatic']:
        data['framerate_mode'] = GOTY_FRAMERATE_MODE
    data['host_marker']='Z:'+str(marker(plan)).replace('/','\\')
    write_bytes(cfg,json.dumps(data).encode())
    if kind == GOTY and not plan['automatic']:
        return True
    if kind == GOTY:
        print(tr('Borderlands GOTY Enhanced : chaque joueur charge son personnage en campagne hors ligne avant la connexion.'),flush=True)
    else:
        print(tr('Borderlands 2 : mode LAN natif prêt. Continuez la partie sur l’hôte.'),flush=True)
    return True


def install_hook(base, rom, player):
    from partydeck_profiles import read_profile,profile_path,atomic_write
    from partydeck_anchor import instrument_native
    if not profile_path(base,rom).exists():return
    from partydeck_lan import settings as session_settings
    profile=session_settings(read_profile(base,rom));kind=ADAPTERS.get(profile.get('adapter'))
    session=context(player)
    if kind is None:
        # Switching back to the default profile also restores our private edits.
        previous=player/'autoconnect-launch.json'
        if not previous.exists():return
        prior=json.loads(previous.read_text());kind=prior.get('kind')
        if kind not in EXECUTABLES:return
        settings=dict(automatic=False)
        session=dict(token='0'*32,count=1,player=str(player))
    else:settings=profile[kind]
    private_matchmaking = kind == GOTY and session is not None and settings.get('private_matchmaking', False)
    language = settings.get('language', 'keep') if kind == GOTY else 'keep'
    bl2_locale = settings.get('game_language', 'keep') if kind == BL2 else 'keep'
    if session is None:
        if language == bl2_locale == 'keep' and not (player/'autoconnect-launch.json').exists():return
        session=dict(token='0'*32,count=1,player=str(player))
    plan=dict(session,**options(settings,kind),kind=kind,base=str(base),
        index=int(player.name.removeprefix('j'))-1,campaign=settings.get('campaign','menu'))
    if profile.get('play_mode') == 'lan':
        plan['lan_host'] = '192.168.247.11'
    if kind == BL2 and profile.get('adapter') == BL2:
        plan['host_name'] = settings['names'][plan['host_player'] - 1].strip()
    screen_count = int(os.environ.get('PARTYDECK_SCREEN_PLAYERS', session['count']))
    if kind == BL2 and screen_count == 2 and profile.get('adapter') == BL2:
        split = os.environ.get('PARTYDECK_SESSION_SPLIT')
        width = int(os.environ.get('PARTYDECK_PLAYER_WIDTH', 0))
        height = int(os.environ.get('PARTYDECK_PLAYER_HEIGHT', 0))
        if split == 'horizontal' and 64 <= min(width, height) and max(width, height) <= 32768:
            plan['horizontal_resolution'] = [width, height]
            layout = bl2_horizontal_layout(settings)
            if layout is not None:
                plan['horizontal_layout'] = layout
        elif split == 'vertical' and 64 <= width < height <= 32768:
            plan['portrait_resolution'] = [width, height]
            plan['portrait_layout'] = bl2_portrait_layout(settings)
    if kind == BL2 and bl2_locale != 'keep':
        plan['bl2_locale'] = bl2_locale
    if kind in SDK_BINARIES and rom.suffix.lower() == '.pc':
        plan['pc_content'] = str(rom.resolve())
    if kind == GOTY:
        plan.update(automatic=private_matchmaking, private_matchmaking=private_matchmaking, language=language)
        if screen_count > 1 and profile.get('adapter') == GOTY:
            width = int(os.environ.get('PARTYDECK_PLAYER_WIDTH', 0))
            height = int(os.environ.get('PARTYDECK_PLAYER_HEIGHT', 0))
            split = os.environ.get('PARTYDECK_SESSION_SPLIT')
            camera = goty_split_camera(settings, screen_count, split)
            if (screen_count == 2 and split == 'horizontal'
                    and 64 <= min(width, height) and max(width, height) <= 32768):
                plan['horizontal_resolution'] = [width, height]
            elif 64 <= width < height <= 32768:
                plan['portrait_resolution'] = [width, height]
                if screen_count == 2 and split == 'vertical':
                    plan['two_player_portrait'] = True
                if private_matchmaking and settings['weapon_fov_offset'] > 0:
                    camera['weapon_degrees'] = settings['weapon_fov_offset']
            if camera:
                plan['camera'] = camera
                if 'world' in camera and settings['fov'] == 0:
                    plan['auto_world_fov'] = True
        if private_matchmaking:
            from partydeck_goty_lobby import HOST
            plan['host_address'] = str(ipaddress.IPv4Address(os.environ.get(HOST, '')))
            plan['names'] = settings['names']
    if kind=='l4d2':
        from partydeck_l4d2 import launch_options
        startup=os.environ.get('PARTYDECK_L4D2_LAUNCH')
        plan.update(launch_options(json.loads(startup) if startup and plan['automatic'] else settings))
        plan['lan_wait_map']=settings.get('lan_wait_map',False)
    if session['count']==1:plan['automatic']=False
    if plan['automatic'] and plan['host_player']>plan['count']:raise ValueError(tr('Le joueur hôte choisi ne participe pas à cette session.'))
    payload=player/'autoconnect-launch.json';atomic_write(payload,json.dumps(plan))
    binary=__import__('shutil').which('batocera-wine')
    if not binary:raise RuntimeError(tr('batocera-wine introuvable.'))
    binary=Path(binary).resolve()
    source=binary.read_text();parts=re.split(r'(?m)^(?=\w+\(\) \{)',source)
    pattern=re.compile(r'(?m)^([ \t]*)WINE_CMD=\$\(getWine_var [^\r\n]+\)[ \t]*$')
    helper=shlex.join([sys.executable,str(base/'partydeck_autoconnect.py'),'_args',str(payload)])
    for name in ('play_wine','play_pc','play_squashfs'):
        positions=[i for i,part in enumerate(parts) if part.startswith(name+'() {')]
        if len(positions)!=1 or len(pattern.findall(parts[positions[0]]))!=1:
            raise RuntimeError(tr('Lanceur natif non reconnu : connexion automatique non appliquée.'))
        i=positions[0];parts[i]=pattern.sub(lambda m:m[0]+'\n'+m[1]+'WINE_CMD=$('+helper+' "${WINE_CMD}") || return 1',parts[i])
    hook=[sys.executable,str(base/'partydeck_autoconnect.py'),'_prepare',str(payload)]
    source=''.join(parts)
    if kind in SDK_BINARIES and not private_matchmaking:
        # The loader override is enabled only after the private install succeeds,
        # in the same shell as Wine. A conflicting DLL keeps its prior behavior.
        loader = SDK_BINARIES[kind][1]
        function=('partydeck_session_prepare() {\n '
            +shlex.join(hook)+' "$@" || return $?\n '
            +'if [[ -f '+shlex.quote(str(player/'autoconnect-sdk-ready'))+' ]]; then\n '
            +f' case ";${{WINEDLLOVERRIDES:-}};" in *";{loader}="*) ;; *) '
            +f'export WINEDLLOVERRIDES="${{WINEDLLOVERRIDES:+${{WINEDLLOVERRIDES}};}}{loader}=n,b" ;; esac\n '
            +'fi\n}\n')
        lines=source.splitlines(keepends=True)
        source=lines[0]+function+''.join(lines[1:])
        hook=['partydeck_session_prepare']
    replacement=player/'batocera-wine-autoconnect'
    atomic_write(replacement,instrument_native(source,hook,prefix_argument=True,
                                               dll_override='dinput8=n,b' if private_matchmaking else None),0o755)
    subprocess.run(['bash','-n',str(replacement)],check=True)
    subprocess.run(['mount','--bind',str(replacement),str(binary)],check=True)
    if kind in SDK_BINARIES and needs_willow_sdk(plan):
        own=os.environ.get('PRESSURE_VESSEL_FILESYSTEMS_RW','')
        os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW']=own+(':' if own else '')+str(player)
        if plan['automatic'] and plan['index']+1!=plan['host_player']:
            shared=os.environ.get('PRESSURE_VESSEL_FILESYSTEMS_RO','')
            os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO']=shared+(':' if shared else '')+str(marker(plan).parent)


if __name__=='__main__':
    try:
        action,path,*args=sys.argv[1:];path=Path(path);plan=json.loads(path.read_text())
        if os.environ.get('PARTYDECK_PRIVATE_PLAYER')!=plan['player']:
            raise ValueError(tr('Contexte de connexion automatique invalide.'))
        if action=='_args':
            result=launch_command(args[0],plan)
            write_bytes(path,json.dumps(plan).encode());print(result)
        elif action=='_prepare':
            from partydeck_borderlands2 import goty_mounts
            with goty_mounts(Path(args[0]), plan):
                prepare_game(Path(args[0]), Path(args[1]), plan)
        else:raise ValueError('unknown action')
    except (OSError,ValueError,KeyError,TypeError) as error:
        print(str(error),file=sys.stderr);raise SystemExit(1)
