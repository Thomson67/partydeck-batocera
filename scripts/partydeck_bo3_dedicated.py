"""Opt-in Ezz dedicated server. One child, private mounts, separate Wine prefix."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from zipfile import ZipFile

import partydeck_bo3 as bo3
import partydeck_bo3_online as ezz
from partydeck_i18n import tr

STEAMCMD = 'https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip'
STEAMCMD_HASH = '7669b170dee42db8ee2273775ed7dfb2d173bdba1b849f70d2c7b379290bce13'
STEAMCMD_LINUX = 'https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz'
STEAMCMD_LINUX_HASH = 'cebf0046bfd08cf45da6bc094ae47aa39ebf4155e5ede41373b579b8f1071e7c'
BINARY = 'BlackOps3_UnrankedDedicatedServer.exe'
# Windows build 4500243, Steam app 545990. Never load arbitrary DLLs from an import.
STEAM_FILES = {
    BINARY: '3df511d71e3690b14517379783bbfb713f6fe2ed2f2e73b445b4878216686156',
    'steam_api64.dll': '71af8666392acad2080a816b9f1196fe9ccb950e1db8a549f8312c4d231f55a8',
    'steamclient64.dll': 'febeca3044f22dede97ac296d6babb08ecce6386caed0a582ffa82159487b985',
    'tier0_s64.dll': '89f63eef54a4c3877b443258776019481e1810ebe23f17b10028fb9d1312de5d',
    'vstdlib_s64.dll': 'defb3bc905c3544ac5115a0d8e9985ca2f79b34397fc0549a8105adc02b65f62',
}
PORTS = tuple(range(27017, 27027))
MP = ('mp_biodome', 'mp_sector', 'mp_nuketown_x', 'mp_apartments', 'mp_havoc', 'mp_ethiopia',
      'mp_infection', 'mp_metro', 'mp_redwood', 'mp_stronghold', 'mp_spire', 'mp_shrine',
      'mp_chinatown', 'mp_veiled', 'mp_crucible', 'mp_kung_fu', 'mp_miniature', 'mp_conduit',
      'mp_rise', 'mp_arena', 'mp_city', 'mp_skyjacked', 'mp_waterpark', 'mp_banzai',
      'mp_rome', 'mp_cryogen', 'mp_western', 'mp_aerospace', 'mp_redwood_ice', 'mp_veiled_heyday')
ZM = tuple(k for k in ezz.MAPS if k.startswith('zm_'))
RULES = ('tdm', 'dm', 'dom', 'sd', 'conf', 'ctf', 'koth')
ROOT = Path('/userdata/system/windows-party/bo3/dedicated')
BASE = Path('/userdata/system/windows-party')


def name(text):
    if not isinstance(text, str) or not re.fullmatch(r'[A-Za-z0-9 ._()-]{1,32}', text) or not text.strip():
        raise ValueError(tr('Nom du serveur · 1 à 32 caractères sans accent.'))
    return ' '.join(text.split())


def password(value):
    if not isinstance(value, str) or (value and not re.fullmatch(r'[a-zA-Z0-9_.!@-]{4,32}', value)):
        raise ValueError(tr('Mot de passe · 4 à 32 caractères (A-Z, a-z, 0-9, _ . ! @ -)'))
    return value


@dataclass
class Settings:
    title: str = 'PartyDeck BO3'
    key: str = field(default='', repr=False)
    mode: str = 'mp'
    maps: tuple = (MP[0],)
    rule: str = 'tdm'
    players: int = 12
    bots: int = 0
    skill: int = 1
    minutes: int = 10
    score: int = 0
    port: int = 27018
    public: bool = False
    upnp: bool = False
    join: bool = True

    def validate(self):
        name(self.title)
        password(self.key)
        zm = self.mode == 'zm'
        if (self.mode not in ('mp', 'zm') or type(self.public) is not bool or type(self.join) is not bool
                or type(self.upnp) is not bool or (self.upnp and not self.public)
                or not isinstance(self.maps, (list, tuple)) or not 1 <= len(self.maps) <= 8
                or any(m not in (ZM if zm else MP) for m in self.maps)
                or len(set(self.maps)) != len(self.maps)
                or self.rule not in (('zclassic',) if zm else RULES)
                or any(type(n) is not int for n in (self.players, self.bots, self.skill, self.minutes,
                                                    self.score, self.port))
                or self.port not in PORTS or not 2 <= self.players <= (4 if zm else 18)
                or not 0 <= self.bots <= (0 if zm else self.players - 1) or self.skill not in range(4)
                or self.minutes not in (0, 5, 10, 15, 20, 30) or self.score not in (0, 25, 50, 75, 100, 150, 200)):
            raise ValueError(tr('Réglages du serveur invalides.'))
        return self

    def config(self):
        self.validate()
        free = self.rule == 'dm'
        values = dict(live_steam_server_name=name(self.title), live_steam_server_description='PartyDeck',
                      com_maxclients=self.players, lobby_min_players=1, g_password=self.key,
                      sv_lobby_mode=self.mode, sv_skip_lobby=1, sv_lanOnly=int(not self.public),
                      sv_privateClients=0, sv_floodProtect=1, sv_reconnectlimit=3)
        if self.mode == 'mp':
            # BOIII fills teams up to these totals, including the first human.
            target = self.bots + 1 if self.bots else 0
            values.update(bot_maxAllies=0 if free else target//2, bot_maxAxis=0 if free else (target+1)//2,
                          bot_maxFree=target if free else 0, bot_difficulty=self.skill, scr_teambalance=1)
        lines = [f'set {k} "{v}"' for k,v in values.items()]
        if self.mode == 'zm':
            lines += ['exec "gamedata/gamesettings/zm/gamesettings_default.cfg"',
                      'exec "gamedata/configs/common/default_xboxlive.cfg"']
        lines.append(f'exec "gamedata/gamesettings/{self.mode}/gamesettings_{self.rule}.cfg"')
        if self.mode == 'mp':
            lines.append(f'gts timelimit {self.minutes}')
            if self.score:
                lines.append(f'gts scorelimit {self.score}')
        rotation = ' '.join('map '+m for m in self.maps)
        lines.append(f'set sv_maprotation "gametype {self.rule} {rotation}"')
        return '\n'.join(lines)+'\n'


def probe(port):
    challenge = secrets.token_hex(8)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(.35)
        try:
            sock.connect(('127.0.0.1', port))
            sock.send(ezz.PREFIX+b'getInfo '+challenge.encode())
            data = sock.recv(8192)
        except OSError:
            return None
    raw = bo3.info_response(data, challenge.encode())
    if raw.get(b'dedicated') == b'1':
        return ezz.status(data, challenge, 0)


def ready(cfg, status):
    return bool(status and status.room_name == name(cfg.title) and status.mode == cfg.mode
                and status.map_name in cfg.maps and status.locked == bool(cfg.key))


def wine_binary():
    # Wine 10.20 expects ntdll.so next to the loader. On some Batocera images
    # bin/wine is a copy, while the actual loader under lib/wine works.
    env = {k:v for k,v in os.environ.items() if k not in ('WINELOADER','WINESERVER','WINEPATH','WINEARCH')}
    for runner in ('wine-tkg', 'wine-proton'):
        for exe in ('bin/wine', 'lib/wine/x86_64-unix/wine', 'lib/wine/x86_64-unix/wine64',
                    'lib64/wine/x86_64-unix/wine', 'lib64/wine/x86_64-unix/wine64', 'bin/wine64'):
            path = Path('/usr/wine') / runner / exe
            if not path.is_file():
                continue
            try:
                subprocess.run([path, '--version'], env=env, check=True, timeout=8,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                continue
            return path
    raise ValueError(tr('Wine Batocera est introuvable.'))


def wine_tools(wine):
    if wine.parent.name == 'x86_64-unix' and wine.parent.parent.name == 'wine':
        return wine.parents[3]/'bin'
    return wine.parent


def installed(folder):
    server = folder/'UnrankedServer'
    if server.is_symlink() or (server/'zone').is_symlink():
        return False
    try:
        for item in (*STEAM_FILES, 'zone/core_common.ff', 'zone/mp_common.ff'):
            path = server/item
            if path.is_symlink() or not path.is_file() or not path.stat().st_size:
                return False
        return True
    except OSError:
        return False


def steam_log(client):
    """Linux reports to stdout. Wine also provides a more frequent console log."""
    tails = []
    for path in (client/'output.txt', client/'logs/console_log.txt'):
        try:
            with path.open('rb') as stream:
                stream.seek(max(0, os.fstat(stream.fileno()).st_size - 8192))
                tails.append(stream.read(8192))
        except OSError:
            continue
    return b'\n'.join(tails)


def steam_progress(log):
    matches = re.findall(rb'(downloading|verifying update), progress:\s*(\d{1,3})(?:\.\d+)?(?:%|\s+\()', log, re.I)
    if matches:
        phase, value = matches[-1]
        return ('verify' if phase.lower().startswith(b'verify') else 'steam', min(int(value), 100))


def download_server(client, library, wine, emit, native):
    import select
    if native:
        args = [str(client/'steamcmd.sh'), '+@sSteamCmdForcePlatformType', 'windows']
        target = str(library)
    else:
        args = [wine, 'steamcmd.exe']
        target = 'Z:'+str(library).replace('/', '\\')
    args += ['+@ShutdownOnFailedCommand', '1', '+force_install_dir', target, '+login', 'anonymous',
             '+app_update', '545990', 'validate', '+quit']
    previous = None
    deadline = time.monotonic() + 3600
    env = dict(os.environ)
    env.pop('DEBUGGER', None)
    with (client/'output.txt').open('wb') as out, \
            subprocess.Popen(args, cwd=client, stdin=subprocess.DEVNULL, env=env,
                             stdout=out, stderr=subprocess.STDOUT) as proc:
        try:
            while proc.poll() is None:
                if select.select([sys.stdin], [], [], 1)[0]:
                    raise ValueError(tr('Installation Steam annulée.'))
                if time.monotonic() >= deadline:
                    raise ValueError(tr('Délai de téléchargement Steam dépassé.'))
                log = steam_log(client)
                progress = steam_progress(log)
                if not previous and not progress and (b'FAILED (' in log or b'InternalAPI_Init_Internal failed' in log):
                    return 1
                if progress and progress != previous:
                    emit(progress[0], percent=progress[1])
                    previous = progress
            return proc.returncode
        finally:
            if proc.poll() is None:
                proc.kill()


def finish_install(folder, client, library, code):
    # The self-updating Windows bootstrapper can return 7 even after the
    # anonymous Steam session reports a fully validated app. Never trust 7 alone.
    if code and (code != 7 or b"Success! App '545990' fully installed." not in steam_log(client)):
        raise ValueError(tr('SteamCMD a échoué (code {p0}). Réessayez.', p0=code))
    # A refused force_install_dir makes Steam use its own common library.
    fallback = client/'steamapps/common/Call of Duty Black Ops III'
    for root in (library, fallback):
        if not installed(root):
            continue
        server = root/'UnrankedServer'
        if server.resolve() != server or any(p.is_symlink() for p in server.rglob('*')):
            raise ValueError(tr('Fichier serveur Steam invalide.'))
        for filename, digest in STEAM_FILES.items():
            exe = server/filename
            if exe.stat().st_size > 32 << 20 or hashlib.sha256(exe.read_bytes()).hexdigest() != digest:
                raise ValueError(tr('Fichier serveur Steam invalide.'))
        target = folder/'UnrankedServer'
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ValueError(tr('Fichier serveur Steam invalide.'))
        # Same filesystem. Keep an incomplete previous import until the new
        # directory is ready and never overwrite custom files inside it.
        backup = None
        if target.exists():
            backup = folder/('UnrankedServer.incomplete-'+secrets.token_hex(6))
            target.rename(backup)
        try:
            server.rename(target)
        except OSError:
            if backup is not None and not target.exists():
                backup.rename(target)
            raise
        return 'library' if root == library else 'common'
    raise ValueError(tr('Steam n’a pas livré tous les fichiers du serveur (code {p0}).', p0=code))


def steam_client(client, native):
    url, digest = (STEAMCMD_LINUX, STEAMCMD_LINUX_HASH) if native else (STEAMCMD, STEAMCMD_HASH)
    archive = client/('steamcmd.tar.gz' if native else 'steamcmd.zip')
    subprocess.run(['curl', '--fail', '--silent', '--proto', '=https', '--max-time', '100',
                    '--max-filesize', '8388608', '-o', str(archive), url], check=True, timeout=110)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError(tr('La version de SteamCMD a changé. Vérification requise.'))
    if native:
        import tarfile
        (client/'linux32').mkdir()
        with tarfile.open(archive, 'r:gz') as package:
            for leaf in ('steamcmd.sh', 'linux32/steamcmd', 'linux32/steamerrorreporter',
                         'linux32/libstdc++.so.6', 'linux32/crashhandler.so'):
                member = package.getmember(leaf)
                if not member.isfile():
                    raise ValueError(tr('Fichier serveur Steam invalide.'))
                with package.extractfile(member) as stream:
                    (client/leaf).write_bytes(stream.read())
                (client/leaf).chmod(0o700)
    else:
        with ZipFile(archive) as package:
            (client/'steamcmd.exe').write_bytes(package.read('steamcmd.exe'))


def install(folder, wine, emit):
    if installed(folder):
        return {}
    if shutil.disk_usage(folder).free < 6 << 30:
        raise ValueError(tr('Prévoyez 6 Go libres pour Steam et le serveur.'))
    # On v43.1 the alternate Wine loader starts but Steam login may fail.
    # Prefer Valve's Linux client on these builds. Both paths fetch the Windows depot.
    linux_first = wine.parent.name == 'x86_64-unix' or 'wine-proton' in wine.parts
    for native in (linux_first, not linux_first):
        emit('steam')
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            # Steam rejects a destination containing the client itself.
            client = Path(temp)/'client'
            library = Path(temp)/'library'
            client.mkdir()
            library.mkdir()
            try:
                steam_client(client, native)
                code = download_server(client, library, wine, emit, native)
            except (OSError, subprocess.SubprocessError) as exc:
                if native == linux_first:
                    continue
                raise ValueError(tr('Impossible de lancer SteamCMD. Vérifiez la connexion et réessayez.')) from exc
            if (native == linux_first and code and not (library/'UnrankedServer').exists()
                    and b"Success! App '545990'" not in steam_log(client) and not steam_progress(steam_log(client))):
                continue
            emit('verify')
            layout = finish_install(folder, client, library, code)
            return {'steam_exit': code, 'layout': layout, 'client': 'linux' if native else 'wine'}


def game_view(root, server, game, data, cfg, client):
    """Reuse read-only zone assets. Never load DLLs or plugins from the client directory."""
    if not (data/'lobby_scripts').is_dir():
        raise ValueError(tr('Données Ezz absentes. Lancez BOIII une première fois.'))
    view = root/'game'
    zone = view/'zone'
    zone.mkdir(parents=True)
    for filename,digest in STEAM_FILES.items():
        path = server/filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 << 20:
            raise ValueError(tr('Fichier serveur Steam invalide.'))
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(tr('Fichier serveur Steam invalide.'))
        (view/filename).write_bytes(content)
    (view/'boiii.exe').write_bytes(client)
    playlist = bo3.local_path(server, 'machinecfg/playlists.info')
    if playlist.is_file():
        (view/'machinecfg').mkdir()
        shutil.copyfile(playlist, view/'machinecfg/playlists.info')
    for source in (server/'zone', game/'zone'):
        for asset in source.iterdir():
            if asset.suffix.lower() not in ('.ff', '.fd', '.xpak', '.pak') or asset.is_symlink():
                continue
            if not (zone/asset.name).exists() and asset.is_file():
                (zone/asset.name).symlink_to(asset)
    for m in cfg.maps:
        if not (zone/(m+'.ff')).is_file():
            raise ValueError(tr('Carte absente du jeu · {p0}', p0=ezz.map_label(m)))
    (view/'boiii').mkdir()
    (zone/'partydeck.cfg').write_text(cfg.config(), encoding='ascii')
    return view


@contextmanager
def source(rom, work):
    if not bo3.matches(rom) or rom.suffix.lower() not in ('.wsquashfs', '.wine'):
        raise ValueError(tr('Sélectionnez une archive BO3 .wsquashfs ou un dossier .wine.'))
    mounted = work/'source'
    if rom.is_file() and rom.suffix.lower() == '.wsquashfs':
        mounted.mkdir()
        subprocess.run(['mount', '-t', 'squashfs', '-o', 'loop,ro,nosuid,nodev', str(rom), str(mounted)],
                       check=True, timeout=30)
    elif rom.is_dir():
        mounted = rom
    else:
        raise ValueError(tr('Jeu introuvable'))
    try:
        drive = mounted/'drive_c'
        game = bo3.local_path(drive, 'game')
        if not (game/'zone').is_dir():
            raise ValueError(tr('Cartes BO3 introuvables dans drive_c/game/zone.'))
        paths = [drive/'users'/user/'AppData/Local/boiii/data' for user in ('steamuser','root')]
        paths += [game/'boiii/data', game/'boiii']
        for path in paths:
            if (path.resolve().is_relative_to(mounted.resolve()) and (path/'launcher/main.html').is_file()
                    and (path/'lobby_scripts/server_lobby_selector/__init__.lua').is_file()):
                yield game, path
                return
        raise ValueError(tr('Données Ezz absentes. Lancez BOIII une première fois.'))
    finally:
        if mounted != rom:
            subprocess.run(['umount', str(mounted)], check=True, timeout=15)


def data_target(prefix, local):
    match = re.fullmatch(r'C:\\users\\([\w .-]+)\\AppData\\Local', local, re.I)
    if not match or match[1] in ('.','..'):
        raise ValueError(tr('Dossier local de Wine introuvable.'))
    return bo3.local_path(prefix, 'drive_c/users/'+match[1]+'/AppData/Local/boiii/data')


@contextmanager
def server_data(prefix, wine, source):
    # Even a dedicated Ezz process checks LocalAppData/boiii/data/launcher/main.html.
    # Expose only its data tree. The client's user directory and friend list stay outside.
    output = subprocess.check_output([wine, 'cmd.exe', '/d', '/c', 'echo %LOCALAPPDATA%'],
                                     timeout=20, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    target = data_target(prefix, output.decode('ascii', 'replace').strip())
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    subprocess.run(['mount', '--bind', source, target], check=True, timeout=15)
    try:
        subprocess.run(['mount', '-o', 'remount,bind,ro', target], check=True, timeout=15)
        yield
    finally:
        subprocess.run(['umount', target], check=True, timeout=15)


def owner_file(token):
    ezz.selection('owner', token)
    path = Path('/tmp')/('partydeck-owner-'+token)/'join'
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 96:
        raise ValueError(tr('BO3 · Sélection Online invalide.'))
    return path


@contextmanager
def owner_ticket(cfg):
    token = str(cfg.validate().port)+'-'+secrets.token_hex(16)
    directory = Path('/tmp')/('partydeck-owner-'+token)
    directory.mkdir(mode=0o700)
    try:
        with os.fdopen(os.open(directory/'join', os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), 'wb') as out:
            out.write((token+'\n'+cfg.key).encode('ascii'))
        yield token
    finally:
        (directory/'join').unlink(missing_ok=True)
        directory.rmdir()


def report(stage, **fields):
    print(json.dumps(dict(stage=stage, **fields)), flush=True)


def isolate():
    """Run only in the single-threaded worker. Batocera can omit util-linux unshare."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    def checked(result):
        if result != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))
    # CLONE_NEWNS | CLONE_NEWPID. Never mount anything in the launcher's namespace.
    checked(libc.unshare(0x00020000 | 0x20000000))
    # MS_REC | MS_PRIVATE
    checked(libc.mount(None, b'/', None, ctypes.c_ulong(0x4000 | 0x40000), None))
    child = os.fork()
    if child:
        _, status = os.waitpid(child, 0)
        sys.exit(0 if status == 0 else 1)
    if os.getpid() != 1:
        raise RuntimeError('PID namespace')
    checked(libc.mount(b'proc', b'/proc', b'proc', ctypes.c_ulong(14), None))


@contextmanager
def temporary_view():
    # Keep the generated config off disk, including on an interrupted launch.
    with tempfile.TemporaryDirectory(prefix='pd-bo3-', dir='/tmp') as tmp:
        subprocess.run(['mount', '-t', 'tmpfs', '-o', 'mode=700,size=256m,nosuid,nodev',
                        'tmpfs', tmp], check=True, timeout=15)
        try:
            yield Path(tmp)
        finally:
            subprocess.run(['umount', tmp], check=True, timeout=15)


class Gateway:
    """Small binding to Batocera's MiniUPnPc. Use only its system library, ABI 18–21."""
    def __init__(self, port):
        import ctypes as c
        from ipaddress import IPv4Address
        from urllib.parse import urlsplit

        # Public layouts from miniupnpc.h and igd_desc_parse.h, MINIUPNPC_URL_MAXSIZE=128.
        class ServiceInfo(c.Structure):
            _fields_ = [(key, c.c_char * 128) for key in ('control', 'event', 'scpd', 'kind')]

        class Description(c.Structure):
            _fields_ = [('element', c.c_char * 128), ('base', c.c_char * 128),
                        ('page', c.c_char * 128), ('level', c.c_int),
                        ('cif', ServiceInfo), ('first', ServiceInfo),
                        ('second', ServiceInfo), ('ipv6', ServiceInfo), ('tmp', ServiceInfo)]

        for version in (21, 20, 19, 18):
            try:
                lib = c.CDLL(f'libminiupnpc.so.{version}')
                break
            except OSError:
                continue
        else:
            raise OSError('miniupnpc')
        lib.upnpDiscover.restype = c.c_void_p
        lib.freeUPNPDevlist.argtypes = [c.c_void_p]
        lib.UPNP_GetValidIGD.argtypes = [c.c_void_p, c.POINTER(c.c_char_p), c.POINTER(Description),
                                        c.c_char_p, c.c_int, c.c_char_p, c.c_int]
        for func, count in ((lib.UPNP_AddPortMapping, 9), (lib.UPNP_DeletePortMapping, 5),
                            (lib.UPNP_GetSpecificPortMappingEntry, 10)):
            func.argtypes = [c.c_char_p] * count
        devices = lib.upnpDiscover(1800, None, None, 0, 0, 1, c.byref(c.c_int()))
        if not devices:
            raise OSError('UPnP')
        urls = (c.c_char_p * 5)()
        data = Description()
        lan, wan = c.create_string_buffer(64), c.create_string_buffer(64)
        try:
            result = lib.UPNP_GetValidIGD(devices, urls, c.byref(data), lan, len(lan), wan, len(wan))
            if result != 1 or not urls[0]:
                raise OSError('IGD')
            # Copy the URL before releasing MiniUPnPc's allocations.
            url, kind = urls[0], data.first.kind
        finally:
            lib.freeUPNPDevlist(devices)
            lib.FreeUPNPUrls(urls)
        dest = urlsplit(url.decode('ascii'))
        routes = [line.split() for line in Path('/proc/net/route').read_text().splitlines()[1:]]
        gateways = {socket.inet_ntoa(bytes.fromhex(r[2])[::-1]) for r in routes
                    if len(r) >= 3 and r[1] == '00000000' and re.fullmatch('[a-fA-F0-9]{8}', r[2])}
        if (dest.scheme != 'http' or dest.username is not None or dest.hostname not in gateways
                or not IPv4Address(lan.value.decode('ascii')).is_private
                or not re.fullmatch(rb'urn:schemas-upnp-org:service:WAN(IP|PPP)Connection:[12]', kind)):
            raise OSError('IGD route')
        self.lib = lib
        self.client = lan.value
        self.port = str(port).encode('ascii')
        self.args = (url, kind, self.port, b'UDP', None)

    def read(self):
        from ctypes import create_string_buffer
        fields = [create_string_buffer(256) for _ in range(5)]
        result = self.lib.UPNP_GetSpecificPortMappingEntry(*self.args, *fields)
        if result == 714:  # NoSuchEntryInArray
            return None
        if result:
            raise OSError('UPnP query')
        client, port, label, active, seconds = (f.value for f in fields)
        return (client == self.client and port == self.port, label, active == b'1',
                int(seconds) if seconds.isdigit() else 0)

    def add(self, label):
        url, kind, port, proto, remote = self.args
        return self.lib.UPNP_AddPortMapping(url, kind, port, port, self.client, label, proto, remote, b'300')

    def remove(self):
        return self.lib.UPNP_DeletePortMapping(*self.args)


class PortLease:
    """Request a finite lease only for an explicitly selected public game."""
    def __init__(self, port):
        self.port = port
        self.label = b'PartyDeck BO3 ' + secrets.token_hex(6).encode('ascii')
        self.gateway = None
        self.owned = False
        self.status = 'unavailable'
        self.next_check = 0

    def matches(self, rule):
        return rule and rule[0] and rule[1] == self.label

    def update(self):
        if time.monotonic() < self.next_check:
            return self.status
        self.next_check = float('inf')
        self.status = 'unavailable'
        try:
            if self.gateway is None:
                self.gateway = Gateway(self.port)
            rule = self.gateway.read()
            if rule is not None and not (self.owned and self.matches(rule)):
                self.owned = False
                self.status = 'existing' if rule[0] and rule[2] else 'busy'
            else:
                self.owned = True
                result = self.gateway.add(self.label)
                rule = self.gateway.read()
                if not result and self.matches(rule) and rule[2] and 10 <= rule[3] <= 300:
                    self.status = 'active'
                    self.next_check = time.monotonic() + rule[3] / 2
                else:
                    self.close()
        except (OSError, ValueError, AttributeError):
            self.close()
        return self.status

    def close(self):
        if not self.owned:
            return
        try:
            if self.matches(self.gateway.read()):
                self.gateway.remove()
            self.owned = self.matches(self.gateway.read())
        except (OSError, ValueError, AttributeError):
            # The requested lease expires without a renewal even after a power loss.
            pass


def server_command(wine, cfg):
    args = [wine, './boiii.exe', '-dedicated', '-noupdate', '-no-mod-update', '-nosnd',
            '-headless', '-quiet-crash']
    if cfg.mode == 'zm':
        # BOIII can coalesce repeated HUD notifications while a client loads.
        # Keep the native command stream unchanged for Multiplayer.
        args.append('-mitigatepacketspam')
    return args + ['+set', 'net_port', str(cfg.port), '+set', 'sv_lanOnly', '1',
                   '+exec', 'partydeck.cfg']


def worker(folder, rom, cfg, setup=False):
    import fcntl
    import select
    os.umask(0o077)
    cfg.validate()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder/'server.lock').open('a') as lock, ExitStack() as cleanup:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(tr('Un autre serveur BO3 est déjà actif.')) from None
        wine = wine_binary()
        tools = wine_tools(wine)
        prefix = folder/'wine'
        home = folder/'home'
        home.mkdir(exist_ok=True)
        for key in ('WINELOADER', 'WINESERVER', 'WINEARCH', 'WINEPATH', 'STEAM_COMPAT_DATA_PATH'):
            os.environ.pop(key, None)
        os.environ.update(WINEPREFIX=str(prefix), HOME=str(home), WINEDEBUG='-all',
                          WINEDLLOVERRIDES='mscoree,mshtml=',
                          PATH=os.pathsep.join(dict.fromkeys((str(wine.parent), str(tools), os.environ['PATH']))))
        if shutil.which('Xvfb'):
            display = subprocess.Popen(['Xvfb', '-displayfd', '1', '-screen', '0', '800x600x24',
                                        '-nolisten', 'tcp'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       stdin=subprocess.DEVNULL)
            cleanup.callback(display.terminate)
            if select.select([display.stdout], [], [], 5)[0]:
                number = display.stdout.readline(8).strip()
                if number.isdigit():
                    os.environ['DISPLAY'] = ':'+number.decode()
        report('wine')
        quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not (prefix/'system.reg').is_file():
            subprocess.run([wine, 'wineboot', '-i'], timeout=90, check=True, **quiet)
        if setup:
            report('installed', **install(folder, wine, report))
            return
        if not installed(folder):
            raise ValueError(tr('Installez le serveur Steam avant de démarrer.'))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as check:
            try:
                check.bind(('', cfg.port))
            except OSError:
                raise ValueError(tr('Ce port UDP est déjà utilisé.')) from None
        def steam_component():
            return bo3.valve_component(folder, lambda stage, *_: report(stage))

        report('files')
        client = bo3.packages(BASE, fetch=False)[bo3.CLIENT]
        result = bo3.steam_registration(prefix, str(wine), base=BASE,
                                         fallback=steam_component)
        if not (result.startswith('registered') or result == 'custom InstallPath'):
            raise ValueError(tr('Steam est indisponible dans le préfixe du serveur.'))
        report('files')
        work = cleanup.enter_context(temporary_view())
        game, data = cleanup.enter_context(source(rom, work))
        cleanup.enter_context(server_data(prefix, wine, data))
        view = game_view(work, folder/'UnrankedServer', game, data, cfg, client)
        report('boot')
        args = server_command(wine, cfg)
        proc = subprocess.Popen(args, cwd=view, **quiet)
        def stop():
            if proc.poll() is None:
                proc.terminate()
            subprocess.run([tools/'wineserver', '-k'], timeout=8, **quiet)
            proc.wait(timeout=8)
        cleanup.callback(stop)
        lease = PortLease(cfg.port) if cfg.public and cfg.upnp else None
        if lease:
            cleanup.callback(lease.close)
        deadline = time.monotonic()+120
        live = False
        while not select.select([sys.stdin], [], [], 1)[0]:
            if proc.poll() is not None:
                raise ValueError(tr('Le serveur BOIII s’est arrêté avant la fermeture demandée.'))
            info = probe(cfg.port)
            if info and info.room_name == name(cfg.title) and info.locked != bool(cfg.key):
                raise ValueError(tr('Protection du serveur non confirmée.'))
            if ready(cfg, info):
                mapping = lease.update() if lease else 'off'
                report('ready', players=info.players, bots=info.bots, capacity=info.capacity,
                       map=info.map_name, mapping=mapping)
                deadline = time.monotonic()+120
                live = True
            elif time.monotonic() >= deadline:
                raise ValueError(tr('BOIII ne confirme pas le chargement de la carte.'))
            elif live:
                report('boot')
                live = False


class Service:
    """The launcher owns the worker pipe, including during local play."""
    def __init__(self, rom, cfg, *, setup=False, folder=ROOT):
        from dataclasses import asdict
        cfg.validate()
        self.events = queue.SimpleQueue()
        self.state = {'stage':'wine'}
        self.proc = subprocess.Popen(
            [sys.executable, '-B', str(Path(__file__).resolve()), str(rom), str(folder),
             'install' if setup else 'serve'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        self.proc.stdin.write(json.dumps(asdict(cfg)).encode()+b'\n')
        self.proc.stdin.flush()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        previous = None
        try:
            with self.proc.stdout as stream:
                for line in stream:
                    if line != previous:
                        self.events.put(json.loads(line))
                        previous = line
        finally:
            self.events.put(None)

    def poll(self):
        before = self.state
        while not self.events.empty():
            item = self.events.get()
            if item is not None:
                self.state = item
            elif self.state['stage'] not in ('error','installed'):
                self.state = {'stage':'error', 'message':tr('Le serveur dédié a quitté.')}
        return self.state != before

    def close(self):
        if not self.proc.stdin.closed:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=9)
        except subprocess.TimeoutExpired:
            # Only signal this worker's new session.
            if self.proc.poll() is None:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.proc.wait(timeout=4)


if __name__ == '__main__':
    try:
        isolate()
        worker(Path(sys.argv[2]), Path(sys.argv[1]), Settings(**json.loads(sys.stdin.buffer.readline(4096))),
               setup=sys.argv[3] == 'install')
    except ValueError as exc:
        report('error', message=str(exc))
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        import traceback
        location = next((f.lineno for f in reversed(traceback.extract_tb(exc.__traceback__))
                         if f.filename == __file__), 0)
        code = getattr(exc, 'errno', None) or getattr(exc, 'returncode', None) or 0
        report('error', message=tr('Démarrage du serveur impossible · {p0}',
                                   p0=f'{type(exc).__name__} ({code}, L{location})'))
