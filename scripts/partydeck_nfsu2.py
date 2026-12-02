"""Underground 2's LAN, Undercoop and Extra Options configuration."""
from hashlib import sha256
from ipaddress import IPv4Address
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
from tempfile import mkdtemp
import time

from partydeck_borderlands2 import PRIVATE_BINDS, child, decode, patch_ini, write_bytes
from partydeck_i18n import tr
from partydeck_l4d2 import safe_path


ADAPTER = 'nfsu2-lan'
PROFILE = 'nfsu2'
LABEL = 'Underground 2 · LAN privé'
PORT = 9900
EXTRA_OPTIONS_INI = 'NFSU2ExtraOptionsSettings.ini'
LOBBY_PLUGIN = 'partydeck-nfsu2-lobby.asi'
LOBBY_PEERS = 'PARTYDECK_NFSU2_LOBBY_PEERS'
# Keep the campaign integration dormant until it can be tested again.
UNDERCOOP_AVAILABLE = False
UNDERCOOP_PEER = 'PARTYDECK_NFSU2_COOP_PEER'
UNDERCOOP_INI = 'NFSU2Coop.ini'
UNDERCOOP_61330_SHA256 = '7f74e058c500bd341418eea3c38c6b8d652919854ef5fb433841cd0864660c4b'


def matches(rom):
    return bool(re.search(r'(?<![a-z0-9])(?:underground[\s_.-]*2|nfsu2)(?![a-z0-9])',
                          rom.stem.casefold()))


def defaults():
    return {'private_lan': True, 'unlock_content': False, 'music_j1_only': True,
            'controller_enter': True, 'all_race_types': False,
            'lobby_refresh': False, 'auto_join_server': False, 'auto_join_race': False,
            'campaign_coop': False, 'undercoop_autoplay': False, 'undercoop_mute_j2': True}


def validate(settings):
    if not isinstance(settings, dict):
        raise ValueError(tr('Réglages Underground 2 invalides.'))
    options = {key: settings.get(key, default) for key, default in defaults().items()}
    if 'lobby_refresh' not in settings:
        options['lobby_refresh'] = settings.get('lobby_assist') in ('refresh', 'join')
    if any(type(value) is not bool for value in options.values()):
        raise ValueError(tr('Réglages Underground 2 invalides.'))
    return options


def undercoop_enabled(settings):
    return UNDERCOOP_AVAILABLE and settings.get('campaign_coop', False)


def lobby_flags(settings, player):
    """Match the flags understood by the LAN menu ASI module."""
    if player not in ('j1', 'j2', 'j3', 'j4'):
        return 0
    return (int(settings['lobby_refresh']) | int(settings['auto_join_server']) << 1
            | int(settings['auto_join_race']) << 2)


def extra_options(settings, player):
    changes = {}
    campaign = undercoop_enabled(settings)
    if settings['unlock_content'] or campaign:
        changes['Gameplay'] = {'UnlockAllThings': int(settings['unlock_content'])}
    # Undercoop checks that both players use identical mod files.
    if not campaign and settings['music_j1_only'] and player in ('j2', 'j3', 'j4'):
        changes['Misc'] = {'EnableMusic': 0}
    return changes


def server_settings(text):
    # Underground 2's LAN server can choose its own address inside the
    # private network, including when its host joins from the same instance.
    # Remove active address overrides, while retaining the common LAN port.
    newline = '\r\n' if '\r\n' in text else '\n'
    overrides = re.compile(r'^[ \t]*(?:ADDR|PORT|TRUST_MATCH)[ \t]*=', re.IGNORECASE)
    original = ''.join(line for line in text.splitlines(keepends=True) if not overrides.match(line))
    return f'PORT={PORT}{newline}{original}'


def connected_lan_servers(tcp):
    servers = set()
    for row in tcp.splitlines()[1:]:
        _, local, remote, state, *_ = row.split()
        address, port = remote.split(':')
        if state == '01' and int(port, 16) == PORT and int(local.split(':')[1], 16) != PORT:
            servers.add(socket.inet_ntoa(struct.pack('=I', int(address, 16))))
    return servers


class RaceRouting:
    """Redirect the guest's loopback race endpoint to its current LAN server."""

    def __init__(self, network, *, game='Underground 2'):
        self.network = network
        self.game = game
        self.addresses = tuple(network.address(index) for index in range(network.count))
        self.private_addresses = frozenset(self.addresses)
        self.targets = {}
        self.disabled = set()
        self.next_poll = 0

    def nat(self, index, operation, rule):
        self.network.command(index, ['iptables', '-w', '2', '-t', 'nat', operation, *rule])

    def rules(self, index, server):
        device = 'eth0' if index else 'br0'
        snat = ['POSTROUTING', '-o', device, '-s', '127.0.0.1', '-d', server,
                '-p', 'udp', '--dport', '3658', '-j', 'SNAT', '--to-source', self.addresses[index]]
        dnat = ['OUTPUT', '-s', '127.0.0.1', '-d', '127.0.0.1',
                '-p', 'udp', '--dport', '3658', '-j', 'DNAT', '--to-destination', f'{server}:3658']
        return snat, dnat

    def set_target(self, index, server):
        old = self.targets.get(index)
        if old == server:
            return
        if old:
            for rule in reversed(self.rules(index, old)):
                self.nat(index, '-D', rule)
            del self.targets[index]
        if not server:
            return

        device = 'eth0' if index else 'br0'
        self.network.command(index, ['sh', '-c', 'echo 1 > "$1"', 'partydeck',
                                     f'/proc/sys/net/ipv4/conf/{device}/route_localnet'])
        snat, dnat = self.rules(index, server)
        self.nat(index, '-I', snat)
        try:
            self.nat(index, '-I', dnat)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            self.nat(index, '-D', snat)
            raise
        self.targets[index] = server
        print(tr('{p0} {p1} : trafic UDP de course redirigé vers {p2}.',
                 p0=self.game, p1=f'J{index + 1}', p2=server), flush=True)

    def poll(self):
        now = time.monotonic()
        if now < self.next_poll:
            return
        self.next_poll = now + 0.25
        for index, holder in enumerate(self.network.holders):
            if index in self.disabled:
                continue
            try:
                tcp = Path(f'/proc/{holder.pid}/net/tcp').read_text()
                connections = connected_lan_servers(tcp)
                peers = (connections & self.private_addresses) - {self.addresses[index]}
                if len(peers) == 1:
                    self.set_target(index, peers.pop())
                elif not peers and connections & {'127.0.0.1', self.addresses[index]}:
                    self.set_target(index, None)
                # Keep the last known server across gaps between lobby connections.
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                self.disabled.add(index)
                print(tr('{p0} {p1} : redirection UDP de course indisponible ({p2}).',
                         p0=self.game, p1=f'J{index + 1}', p2=error), flush=True)


def configure_lobby(directory, allowed, flags, player, peers):
    settings = [str(flags), player.upper(), *(str(IPv4Address(peer)) for peer in peers)]
    scripts = safe_path(child(directory, 'scripts'), allowed)
    plugin = Path(__file__).resolve().parent / 'plugins' / LOBBY_PLUGIN
    config = Path(LOBBY_PLUGIN).with_suffix('.cfg').name
    # Reuse the game's loader. This also covers installations using a proxy
    # other than dinput8.dll without changing any Wine DLL overrides.
    loaders = ('dinput8.dll', 'dinput.dll', 'dsound.dll', 'd3d9.dll', 'winmm.dll', 'version.dll')
    if not scripts.is_dir() or not any(safe_path(child(directory, name), allowed).is_file() for name in loaders):
        raise ValueError(tr('Chargeur ASI ou dossier scripts introuvable.'))
    mount_private_scripts(scripts, {
        LOBBY_PLUGIN: plugin.read_bytes(), config: ('\n'.join(settings) + '\n').encode('ascii'),
    })


def mount_private_scripts(scripts, files, *, omit=()):
    if any(path.name not in omit and os.path.lexists(path)
           for path in (child(scripts, name) for name in files)):
        raise ValueError(tr('Un module PartyDeck de salons est déjà présent dans scripts.'))
    view = Path(mkdtemp(prefix='partydeck-nfs-scripts-', dir='/tmp'))
    for source in scripts.iterdir():
        if source.name in omit:
            continue
        dest = view / source.name
        if source.is_symlink():
            dest.symlink_to(os.readlink(source))
        elif source.is_dir():
            dest.mkdir()
            subprocess.run(['mount', '--rbind', str(source), str(dest)], check=True)
        elif source.is_file():
            dest.touch()
            subprocess.run(['mount', '--bind', str(source), str(dest)], check=True)
    for name, data in files.items():
        write_bytes(view / name, data)
    subprocess.run(['mount', '--rbind', str(view), str(scripts)], check=True)


def fix_undercoop_notifications(plugin):
    original = plugin.read_bytes()
    if sha256(original).hexdigest() != UNDERCOOP_61330_SHA256:
        return False
    # Undercoop 6.13.30, CoopModScanWin.h, Changed(): accept the packed UTF-16
    # records produced by Wine as well as DWORD-padded Windows records.
    # test cl, 3 -> test cl, 1. Length, bounds, paths and hashes are still checked.
    mask = 0x79BA9
    write_bytes(plugin, original[:mask] + b'\x01' + original[mask + 1:])
    return True


def configure_undercoop(directory, player, peer, changes):
    if player.name not in ('j1', 'j2'):
        raise ValueError(tr('Undercoop exige exactement deux joueurs.'))
    peer = str(IPv4Address(peer))
    scripts = child(directory, 'scripts')
    if scripts.is_symlink():
        raise ValueError(tr('Undercoop exige un dossier scripts ordinaire dans le dossier du jeu.'))
    ini = safe_path(child(scripts, UNDERCOOP_INI), (scripts,))
    plugin = safe_path(child(scripts, 'NFSU2Coop.asi'), (scripts,))
    if not (ini.is_file() and plugin.is_file()
            and safe_path(child(directory, 'dinput8.dll'), (directory,)).is_file()):
        raise ValueError(tr('Undercoop exige NFSU2Coop.asi et NFSU2Coop.ini dans scripts, et dinput8.dll à côté de SPEED2.EXE.'))

    role = int(player.name[1])
    port, peer_port = (48930, 48931) if role == 1 else (48931, 48930)
    settings = {'Network': dict(Instance=role, PeerAddress=peer, Port=port, PeerPort=peer_port)}
    # Wine exposes a nested OverlayFS mount as a reparse point. Undercoop's
    # inventory rejects those, so use the existing per-player game layer.
    edits = [(ini, settings)]
    if changes:
        extra = safe_path(child(scripts, EXTRA_OPTIONS_INI), (scripts,))
        if extra.is_file():
            edits.append((extra, changes))
        else:
            print(tr('Underground 2 {p0} : Extra Options introuvable ({p1}).',
                     p0=player.name.upper(), p1=EXTRA_OPTIONS_INI), flush=True)

    loader_ini = child(directory, 'global.ini')
    if loader_ini.is_symlink() or (loader_ini.exists() and not loader_ini.is_file()):
        raise ValueError(tr('Undercoop exige un fichier global.ini ordinaire dans le dossier du jeu.'))
    if not loader_ini.exists():
        write_bytes(loader_ini, b'[GlobalSets]\r\nDontLoadFromDllMain=1\r\n')
    for path, updates in edits:
        original = path.read_bytes()
        text, codec = decode(original)
        edited = patch_ini(text, updates).encode(codec)
        if edited != original:
            write_bytes(path, edited)
    if fix_undercoop_notifications(plugin):
        print(tr('Undercoop {p0} : compatibilité des notifications de fichiers Wine appliquée.',
                 p0=player.name.upper()), flush=True)
    print(tr('Undercoop {p0} : port {p1}, partenaire {p2}:{p3}.',
             p0=player.name.upper(), p1=port, p2=peer, p3=peer_port), flush=True)


def apply_config(directory, prefix, payload, private_binds=PRIVATE_BINDS):
    player = Path(payload['player']).resolve()
    allowed = tuple(path.resolve() for path in (prefix, player, *private_binds))
    directory = safe_path(directory, allowed)
    if not safe_path(child(directory, 'speed2.exe'), allowed).is_file():
        raise ValueError(tr('Underground 2 : speed2.exe absent du dossier du jeu.'))

    changes = payload.get('extra_options')
    if UNDERCOOP_AVAILABLE and payload.get('undercoop_peer'):
        configure_undercoop(directory, player, payload['undercoop_peer'], changes)
        return
    if changes:
        scripts = safe_path(child(directory, 'scripts'), allowed)
        ini = safe_path(child(scripts, EXTRA_OPTIONS_INI), allowed)
        if ini.is_file():
            text, codec = decode(ini.read_bytes())
            private_ini = safe_path(player / EXTRA_OPTIONS_INI, (player,))
            write_bytes(private_ini, patch_ini(text, changes).encode(codec))
            subprocess.run(['mount', '--bind', str(private_ini), str(ini)], check=True)
        else:
            print(tr('Underground 2 {p0} : Extra Options introuvable ({p1}).',
                     p0=player.name.upper(), p1=EXTRA_OPTIONS_INI), flush=True)

    if not payload.get('host'):
        return
    cfg = safe_path(child(directory, 'server.cfg'), allowed)
    dll = safe_path(child(directory, 'server.dll'), allowed)
    if not cfg.is_file() or not dll.is_file():
        raise ValueError(tr('Underground 2 : server.cfg ou server.dll absent du dossier du jeu.'))

    text, codec = decode(cfg.read_bytes())
    private_cfg = safe_path(player / 'nfsu2-server.cfg', (player,))
    write_bytes(private_cfg, server_settings(text).encode(codec))
    # The bind lives only in the player's mount namespace. On exit the
    # original configuration is visible again, including in that prefix.
    subprocess.run(['mount', '--bind', str(private_cfg), str(cfg)], check=True)
    print(tr('Underground 2 {p0} : IP privée {p1}, serveur LAN en détection automatique sur le port {p2}.',
             p0=player.name.upper(), p1=payload['host'], p2=PORT), flush=True)

    if payload.get('lobby_flags') and payload.get('lobby_peers'):
        try:
            configure_lobby(directory, allowed, payload['lobby_flags'], player.name, payload['lobby_peers'])
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(tr('Underground 2 {p0} : assistance LAN indisponible ({p1}).',
                     p0=player.name.upper(), p1=error), flush=True)
