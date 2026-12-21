"""Underground 2's LAN and Extra Options configuration."""
from collections import Counter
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
from partydeck_l4d2 import safe_path, value


ADAPTER = 'nfsu2-lan'
PROFILE = 'nfsu2'
LABEL = 'NFS Underground 2 · LAN privé'
PORT = 9900
EXTRA_OPTIONS_INI = 'NFSU2ExtraOptionsSettings.ini'
LOBBY_PLUGIN = 'partydeck-nfsu2-lobby.asi'
LOBBY_PEERS = 'PARTYDECK_NFSU2_LOBBY_PEERS'
LAN_PORTS = 'PARTYDECK_NFSU2_LAN_PORTS'
HOST_STATUS = Path('/tmp/partydeck-nfsu2-lan')
AUTO_LAN = 8
FOV_CHOICES = (0, *range(40, 111, 5))
FOV_PLUGIN = 'partydeck-nfsu2-fov.asi'


def matches(rom):
    return bool(re.search(r'(?<![a-z0-9])(?:underground[\s_.-]*2|nfsu2)(?![a-z0-9])',
                          rom.stem.casefold()))


def defaults():
    return {'private_lan': True, 'unlock_content': False, 'music_j1_only': True,
            'horizontal_fov': 0, 'vertical_fov': 0,
            'controller_enter': True, 'all_race_types': True,
            'lobby_refresh': True, 'auto_lan': True, 'auto_join_server': True, 'auto_join_race': True}


def validate(settings):
    if not isinstance(settings, dict):
        raise ValueError(tr('Réglages Underground 2 invalides.'))
    options = {key: settings.get(key, default) for key, default in defaults().items()}
    if 'lobby_refresh' not in settings and 'lobby_assist' in settings:
        options['lobby_refresh'] = settings.get('lobby_assist') in ('refresh', 'join')
    if any((type(value) is not int or value not in FOV_CHOICES) if key.endswith('_fov')
           else type(value) is not bool for key, value in options.items()):
        raise ValueError(tr('Réglages Underground 2 invalides.'))
    return options


def lobby_flags(settings, player):
    """Match the flags understood by the LAN menu ASI module."""
    if player not in ('j1', 'j2', 'j3', 'j4', 'j5', 'j6'):
        return 0
    server = AUTO_LAN if settings['auto_lan'] else int(settings['auto_join_server']) << 1
    return server | int(settings['lobby_refresh']) | int(settings['auto_join_race']) << 2


def extra_options(settings, player):
    changes = {}
    if settings['unlock_content']:
        changes['Gameplay'] = {'UnlockAllThings': int(settings['unlock_content'])}
    if settings['music_j1_only'] and player in ('j2', 'j3', 'j4', 'j5', 'j6'):
        changes['Misc'] = {'EnableMusic': 0}
    return changes


def physical_cores(allowed, topology=Path('/sys/devices/system/cpu')):
    """Group allowed logical CPUs by physical core, including SMT siblings."""
    cores = {}
    for cpu in sorted(allowed):
        try:
            group = (topology / f'cpu{cpu}/topology/thread_siblings_list').read_text().strip()
        except OSError:
            continue
        if re.fullmatch(r'\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*', group):
            cores[cpu] = group
    return cores


def split_targets(sources, cores, reserved=()):
    """Place only collisions, retaining the assignments of earlier launches."""
    if len(set(cores.values())) < 2:
        return {}
    # Reserve existing placements and one owner per distinct source first.
    # Otherwise J2 could take a core that J3 already uses.
    logical = Counter(reserved)
    conflicts = {}
    for seat, cpu in sources.items():
        if cpu not in cores:
            continue
        if logical[cpu]:
            conflicts[seat] = cpu
        else:
            logical[cpu] += 1
    physical = Counter(cores[cpu] for cpu in logical.elements())
    targets = {}
    for seat, source in conflicts.items():
        # Use free physical cores first, then balance their load, preferring
        # unused logical CPUs. Avoid moving a thread group for a tie.
        target = min(cores, key=lambda c: (physical[cores[c]], logical[c], c != source, c))
        physical[cores[target]] += 1
        logical[target] += 1
        if target != source:
            targets[seat] = target
    return targets


def single_core_fix(proc):
    scripts = child(proc / 'cwd', 'scripts')
    ini = child(scripts, 'NFSUnderground2.WidescreenFix.ini')
    text, _ = decode(ini.read_bytes())
    setting = value(text, 'MISC', 'SingleCoreAffinity')
    if setting is None:
        setting = value(text, 'MAIN', 'SingleCoreAffinity') or ''
    return bool(re.fullmatch(r'1\s*(?:(?:;|#|//).*)?', setting))


def split_processes(states, root=Path('/proc')):
    # Wine can rename the main thread to "write". Match the local private
    # directories and the mapped game, never the first speed2.exe on the PC.
    players = {b'PARTYDECK_PRIVATE_PLAYER=' + os.fsencode(s.parent): s for s in states}
    found = {}
    for proc in root.glob('[0-9]*'):
        try:
            env = (proc / 'environ').read_bytes().split(b'\0')
            state = next((players[e] for e in env if e in players), None)
            if not state or any(e.startswith(b'PARTYDECK_EXIT_STATE=') and
                                e != b'PARTYDECK_EXIT_STATE=' + os.fsencode(state) for e in env):
                continue
            maps = (proc / 'maps').read_text(errors='replace').lower().replace(' (deleted)\n', '\n')
            if '/speed2.exe\n' not in maps or '/nfsunderground2.widescreenfix.asi\n' not in maps:
                continue
            # A duplicate in one seat must not block other identifiable copies.
            found[state] = proc if state not in found else None
        except OSError:
            continue
    return {state: proc for state, proc in found.items() if proc is not None}


def move_pinned(proc, source, target):
    # Widescreen Fix also pins newly created game threads. Leave Wine,
    # DXVK and any other masks untouched, even when they include source.
    moved = []
    try:
        for task in (proc / 'task').iterdir():
            tid = int(task.name)
            try:
                if os.sched_getaffinity(tid) == {source} and task.is_dir():
                    os.sched_setaffinity(tid, {target})
                    moved.append(task)
            except ProcessLookupError:
                continue  # Short-lived loading thread.
    except OSError:
        # Keep the single-core group together if a kernel restriction
        # prevents completing the handoff.
        for task in moved:
            try:
                tid = int(task.name)
                if task.is_dir() and os.sched_getaffinity(tid) == {target}:
                    os.sched_setaffinity(tid, {source})
            except OSError:
                pass
        raise
    return len(moved)


class SplitAffinity:
    """Distribute local Widescreen Fix single-core groups independently per PC."""

    def __init__(self, states):
        self.states = tuple(states)
        self.processes = {}
        self.moves = {}
        self.disabled = set()
        self.cores = None
        self.next_poll = 0
        self.deadline = time.monotonic() + 120

    def forget(self, state):
        self.processes.pop(state, None)
        self.moves.pop(state, None)

    def disable(self, state, error=None):
        self.forget(state)
        self.disabled.add(state)
        if error is not None:
            print(tr('Underground 2 · Répartition CPU indisponible ({p0}).',
                     p0=f'{state.parent.name.upper()} · {error}'), flush=True)

    def discover(self):
        missing = [s for s in self.states if s not in self.processes and s not in self.disabled]
        if not missing:
            return
        for state, proc in split_processes(missing).items():
            try:
                inode = proc.stat().st_ino
                if single_core_fix(proc):
                    self.processes[state] = (proc, inode)
                else:
                    self.disable(state)
            except (FileNotFoundError, ProcessLookupError):
                continue
            except (OSError, ValueError) as error:
                self.disable(state, error)

    def pinned_sources(self):
        # Use session order even if Wine starts J4 before J2. Processes with
        # an unrestricted main thread have not yet applied the mod's setting.
        sources = {}
        for state in self.states:
            if state not in self.processes:
                continue
            proc, inode = self.processes[state]
            try:
                if proc.stat().st_ino != inode:
                    self.forget(state)
                    continue
                mask = os.sched_getaffinity(int(proc.name))
                if len(mask) != 1:
                    continue
                cpu, = mask
                if state in self.moves:
                    source, target = self.moves[state]
                    if cpu not in (source, target):
                        continue
                sources[state] = cpu
            except (FileNotFoundError, ProcessLookupError):
                self.forget(state)
            except OSError as error:
                self.disable(state, error)

        return sources

    def poll(self):
        now = time.monotonic()
        if now < self.next_poll:
            return
        if self.cores is None:
            try:
                self.cores = physical_cores(os.sched_getaffinity(0))
            except (OSError, AttributeError) as error:
                print(tr('Underground 2 · Répartition CPU indisponible ({p0}).', p0=error), flush=True)
                self.next_poll = float('inf')
                return
            if len(set(self.cores.values())) < 2:
                self.next_poll = float('inf')
                return

        starting = now < self.deadline
        self.next_poll = now + (.5 if starting and not self.moves else 1)
        if starting:
            self.discover()
        sources = self.pinned_sources()
        if starting:
            pending = {s: cpu for s, cpu in sources.items() if s not in self.moves}
            reserved = [target for _, target in self.moves.values()]
            for state, target in split_targets(pending, self.cores, reserved).items():
                self.moves[state] = (pending[state], target)

        for state in sources:
            if state not in self.moves:
                continue
            source, target = self.moves[state]
            try:
                count = move_pinned(self.processes[state][0], source, target)
                if count:
                    print(tr('Underground 2 {p0} · CPU {p2} → CPU {p3} · Nombre de threads déplacés = {p1}',
                             p0=state.parent.name.upper(), p1=count, p2=source, p3=target), flush=True)
            except (FileNotFoundError, ProcessLookupError):
                self.forget(state)
            except OSError as error:
                self.disable(state, error)
        if not self.moves and (not starting or len(self.states) - len(self.disabled) < 2):
            self.next_poll = float('inf')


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


def has_nat(network):
    """Probe the private namespace, never the Batocera host firewall."""
    try:
        network.command(network.indices.start, ['iptables', '-w', '2', '-t', 'nat', '-S', 'OUTPUT'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False
    return True


class RaceRouting:
    """Redirect the guest's loopback race endpoint to its current LAN server."""

    def __init__(self, network, *, game='Underground 2', host_marker=None, use_plugin=False):
        self.network = network
        self.game = game
        self.host_marker = host_marker
        self.use_plugin = use_plugin
        self.addresses = tuple(network.address(index) for index in range(network.count))
        self.private_addresses = frozenset(self.addresses)
        self.targets = {}
        self.disabled = set()
        self.next_poll = 0

    def nat(self, index, operation, rule):
        self.network.command(index, ['iptables', '-w', '2', '-t', 'nat', operation, *rule])

    def rules(self, index, server):
        device = 'br0' if index == getattr(self.network, 'indices', range(1)).start else 'eth0'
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

        device = 'br0' if index == getattr(self.network, 'indices', range(1)).start else 'eth0'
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
            if self.use_plugin and (index != 0 or self.host_marker is None):
                continue
            if holder is None or index in self.disabled:
                continue
            try:
                tcp = Path(f'/proc/{holder.pid}/net/tcp').read_text()
                connections = connected_lan_servers(tcp)
                if index == 0 and self.host_marker is not None:
                    # Arm only once J1 is a client of its own running server. Keep
                    # the same marker across lobby reconnects while it listens.
                    listening = any(row[1].endswith(f':{PORT:04X}') and row[3] == '0A'
                                    for row in (line.split() for line in tcp.splitlines()[1:]))
                    if not listening:
                        self.host_marker.unlink(missing_ok=True)
                    elif connections & {'127.0.0.1', self.addresses[0]} and not self.host_marker.exists():
                        self.host_marker.touch()
                if self.use_plugin:
                    continue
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


def configure_plugins(directory, allowed, flags, player, peers, fov=0, portrait=False, ports=None):
    settings = [format(flags, 'X'), player.upper(), *(str(IPv4Address(peer)) for peer in peers)]
    scripts = safe_path(child(directory, 'scripts'), allowed)
    plugin = Path(__file__).resolve().parent / 'plugins' / LOBBY_PLUGIN
    config = Path(LOBBY_PLUGIN).with_suffix('.cfg').name
    # Reuse the game's loader. This also covers installations using a proxy
    # other than dinput8.dll without changing any Wine DLL overrides.
    loaders = ('dinput8.dll', 'dinput.dll', 'dsound.dll', 'd3d9.dll', 'winmm.dll', 'version.dll')
    if not scripts.is_dir() or not any(safe_path(child(directory, name), allowed).is_file() for name in loaders):
        raise ValueError(tr('Chargeur ASI ou dossier scripts introuvable.'))
    files = {}
    multiplayer = peers and (flags or ports is not None)
    if portrait or multiplayer:
        files[LOBBY_PLUGIN] = plugin.read_bytes()
    if portrait:
        files[plugin.with_suffix('.hud').name] = b'1\n'
    if multiplayer and ports is not None:
        # Six slots in global player order. All zeros means race routing
        # only, with normal game searches (no relay).
        if (not 1 <= len(peers) <= 5 or (ports and len(ports) != len(peers) + 1)
                or any(type(port) is not int or not 1024 <= port <= 65535 or port == PORT for port in ports)
                or len(set(ports)) != len(ports)):
            raise ValueError(tr('Réglages Underground 2 invalides.'))
        files[plugin.with_suffix('.net').name] = struct.pack('<6H', *ports, *([0] * (6 - len(ports))))
    if multiplayer:
        files[config] = ('\n'.join(settings) + '\n').encode('ascii')
    if fov:
        if type(fov) is not int or fov not in FOV_CHOICES:
            raise ValueError(tr('Réglages Underground 2 invalides.'))
        files[FOV_PLUGIN] = (plugin.parent / FOV_PLUGIN).read_bytes()
        files[Path(FOV_PLUGIN).with_suffix('.ini').name] = f'[Camera]\r\nDegrees={fov}\r\n'.encode('ascii')
    mount_private_scripts(scripts, files)


def mount_private_scripts(scripts, files, *, omit=()):
    names = {name.casefold() for name in files}
    if any(path.name not in omit and path.name.casefold() in names for path in scripts.iterdir()):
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


def portrait_layout(text):
    # The first coordinate pair identifies the widget; the last pair moves it.
    row = re.compile(r'^([ \t]*)(\S+)((?:[ \t]+[-+\d.]+){3}[ \t]+)([-+]?\d+(?:\.\d*)?)(?=[ \t\r\n#;]|$)', re.M)

    def move(match):
        name = match[2].casefold()
        if name.startswith(('tachometer_pos_', 'n2o_pos_', 'minimap_')):
            dy = 105
        elif name.startswith('leaderboard_pos_'):
            dy = -105
        else:
            return match[0]
        return f'{match[1]}{match[2]}{match[3]}{float(match[4]) + dy:.2f}'

    return row.sub(move, text)


def bind_ui_file(source, player, text, codec):
    private = safe_path(player / source.name, (player,))
    write_bytes(private, text.encode(codec))
    subprocess.run(['mount', '--bind', str(private), str(source)], check=True)


def apply_config(directory, prefix, payload, private_binds=PRIVATE_BINDS):
    player = Path(payload['player']).resolve()
    allowed = tuple(path.resolve() for path in (prefix, player, *private_binds))
    directory = safe_path(directory, allowed)
    if not safe_path(child(directory, 'speed2.exe'), allowed).is_file():
        raise ValueError(tr('Underground 2 : speed2.exe absent du dossier du jeu.'))

    width, height = payload.get('width', 0), payload.get('height', 0)
    if payload.get('ui_scale') or (width and height):
        scripts = safe_path(child(directory, 'scripts'), allowed)
        wide = safe_path(child(scripts, 'NFSUnderground2.WidescreenFix.ini'), allowed)
        updates = {}
        if payload.get('ui_scale'):
            resizer = safe_path(child(scripts, 'NFSU2HUDResizer.asi'), allowed)
            ini = safe_path(child(scripts, 'NFSU2HUDResizer.ini'), allowed)
            if resizer.is_file() and ini.is_file():
                scale = format(payload['ui_scale'] * 0.9, '.6f')
                text, codec = decode(ini.read_bytes())
                bind_ui_file(ini, player, patch_ini(text, {'GENERAL': {'HUDScale': scale}}), codec)
                layout = safe_path(child(scripts, 'NFSUnderground2.WidescreenFix.dat'), allowed)
                if layout.is_file():
                    text, codec = decode(layout.read_bytes())
                    adjusted = portrait_layout(text)
                    if adjusted != text:
                        bind_ui_file(layout, player, adjusted, codec)
                        updates['HUDWidescreenMode'] = 1
            else:
                updates.update(FEScale=format(payload['ui_scale'], '.6f'), AutoFitFE=0)
        if wide.is_file():
            text, codec = decode(wide.read_bytes())
            # Older versions take explicit dimensions. Newer versions use
            # Gamescope's display modes. Preserve unknown INIs and the HUD.
            if width and height and all(value(text, 'MAIN', key) is not None for key in ('ResX', 'ResY')):
                updates.update(ResX=width, ResY=height)
            if updates:
                bind_ui_file(wide, player, patch_ini(text, {'MAIN': updates}), codec)
                print(f'Underground 2 {player.name.upper()} · {wide.name} · {updates}', flush=True)

    changes = payload.get('extra_options')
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

    flags = payload.get('lobby_flags', 0)
    peers = payload.get('lobby_peers', [])
    fov = payload.get('driving_fov', 0)
    portrait = bool(payload.get('ui_scale'))
    ports = payload.get('lan_ports') if payload.get('host') else None
    if (peers and (flags or ports is not None)) or fov or portrait:
        try:
            configure_plugins(directory, allowed, flags, player.name, peers, fov, portrait, ports)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(tr('Underground 2 {p0} : modules PartyDeck indisponibles ({p1}).',
                     p0=player.name.upper(), p1=error), flush=True)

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
