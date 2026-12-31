"""PartyDeck's optional online-only server browser for Horizon Connect 1.4.2."""
import configparser
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import http.client
import ipaddress
import json
from pathlib import Path
import queue
import re
import secrets
import socket
import threading
import time

import partydeck_fh2 as fh2
from partydeck_i18n import tr

MAX_FAVORITES = 16
MAX_ROOMS = 32
ROUTE = '/v1/fh2'


def directory_path(source):
    # Keep test deployments independent of stable clients. Never interpolate
    # arbitrary installer revisions into the directory URL.
    branch = 'main'
    try:
        with source.open(encoding='ascii') as handle:
            if handle.readline(80).strip() == 'test/fh2':
                branch = 'test/fh2'
    except (OSError, UnicodeError):
        pass
    return f'/Thomson67/partydeck-batocera/{branch}/servers/fh2/directory.json'


SHARED = directory_path(Path(__file__).with_name('install-source'))
INI = 'mods/Forza Horizon 2/Horizon Connect/plugins/HorizonConnect.ini'
LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException, RecursionError)
_retry_at = {}


class DirectoryPause(OSError):
    def __init__(self, seconds):
        super().__init__('HTTP 429')
        self.seconds = seconds


def directory(value):
    if isinstance(value, str):
        host = value.strip().lower().removeprefix('https://').rstrip('/')
        if not value.strip():
            return ''
        if re.fullmatch(fr'{LABEL}\.{LABEL}\.workers\.dev', host):
            return host
    raise ValueError(tr('FH2 · Indiquez une adresse de type nom.compte.workers.dev.'))


def validate(options):
    options['directory'] = directory(options['directory'])
    favorites = options['favorites']
    if (type(options['publish']) is not bool or not isinstance(favorites, list)
            or len(favorites) > MAX_FAVORITES):
        raise ValueError(tr('Réglages FH2 invalides.'))
    options['favorites'] = list(dict.fromkeys(filter(None, map(fh2.server_address, favorites))))
    if options['server']:
        options['publish'] = False


def tunnel(value):
    """The public feed only accepts playit tunnel names. Manual joins stay independent."""
    if not isinstance(value, str) or len(value) > 120:
        return ''
    match = re.fullmatch(fr'(?:{LABEL}\.)+ply\.gg:([1-9][0-9]{{0,4}})', value.lower())
    return value.lower() if match and int(match[1]) <= 65535 else ''


def request(host, path, body=None, method=None, token=None):
    """HTTPS with certificate checks, no redirects and bounded JSON responses."""
    method = method or ('GET' if body is None else 'POST')
    key = (host, method)
    retry = _retry_at.get(key)
    directory_call = path in (ROUTE, '/v1/bo3') or path.startswith('/v1/bo3/join/')
    if directory_call and retry is not None:
        remaining = retry - time.monotonic()
        if remaining > 0:
            raise DirectoryPause(remaining)
        _retry_at.pop(key, None)
    conn = http.client.HTTPSConnection(host, timeout=4)
    try:
        headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        conn.request(method, path, None if body is None else json.dumps(body).encode(), headers)
        response = conn.getresponse()
        if directory_call and response.status == 429:
            value = response.getheader('Retry-After') or ''
            delay = min(86400, max(1, int(value))) if re.fullmatch('[0-9]{1,5}', value) else 60
            _retry_at[key] = time.monotonic() + delay
            raise DirectoryPause(delay)
        if response.status != 200:
            raise OSError('HTTP %d' % response.status)
        raw = response.read(16385)
        if len(raw) > 16384:
            raise ValueError('size')
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError('object')
        return data
    finally:
        conn.close()


def read_servers(area):
    """Read only J1's Horizon Connect list. Do not copy the temporary LAN tile."""
    try:
        path = area / INI
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 131072:
            return '', []
        cfg = fh2.ini(path.read_bytes())
        # The original parser retains spelling, including under Wine.
        def values(section):
            return {k.lower(): v for k, v in fh2.section(cfg, section).items()}
        own = tunnel(values('online').get('hostaddress'))
        private = values('PartyDeck').get('privateserver')
        saved = []
        for key, entry in values('servers').items():
            if not re.fullmatch(r's([1-9]|[12]\d|3[0-2])', key):
                continue
            try:
                address = fh2.server_address(entry.rpartition('|')[2])
            except ValueError:
                continue
            if address and address not in (private, own, '192.168.247.11:5101', '127.0.0.1:5101'):
                saved.append(address)
        return own, saved[:12]
    except (OSError, RuntimeError, configparser.Error, ValueError):
        return '', []


@dataclass(frozen=True)
class Status:
    free: int
    trip: int | None
    capacity: int
    ms: int
    ipv4: str = ''
    checked_at: float = 0.0
    voice: bool = False
    salt: str = ''
    room_name: str = ''


def suggested_activity(info):
    """Prefer the populated activity. Older relays report free roam only."""
    return 'roadtrip' if info and info.trip and not info.free else 'freeroam'


def public_endpoint(address):
    host, _, port = fh2.server_address(address).rpartition(':')
    if '.' not in host:
        return None
    endpoints = socket.getaddrinfo(host, int(port), socket.AF_INET, socket.SOCK_DGRAM)
    return next(((addr[0], int(port)) for *_, addr in endpoints if public_ip(addr[0])), None)


def guest_address(address, info=None):
    """Resolve playit on Batocera for this launch only, before Wine opens Pause."""
    if not tunnel(address):
        return address
    # Reuse the IP that actually answered this room's status request. A quick
    # launch or a saved profile may have no recent answer, so resolve natively.
    if (info and info.ipv4 and 0 <= time.monotonic() - info.checked_at < 60
            and public_ip(info.ipv4)):
        return info.ipv4 + ':' + address.rpartition(':')[2]
    try:
        target = public_endpoint(address)
    except (OSError, ValueError):
        target = None
    if not target:
        raise ValueError(tr('FH2 · Impossible de trouver l’adresse du serveur playit.gg. Actualisez les salons et réessayez.'))
    return f'{target[0]}:{target[1]}'


def status(address, *, local=False):
    """Use the same availability request as the mod. Never join or send a profile."""
    try:
        if local:
            target = ('127.0.0.1', fh2.PORT)
        else:
            target = public_endpoint(address)
            if not target:
                return None
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(1.5)
            sock.connect(target)
            start = time.monotonic()
            sock.send(b'FH2O?')
            packet = sock.recv(4097)
            ms = max(1, round((time.monotonic() - start) * 1000))
        if not packet.startswith(b'FH2O!') or len(packet) > 4096:
            return None
        data = json.loads(packet[5:])
        if not isinstance(data, dict):
            return None
        free, trip, capacity = (data.get(key) for key in ('players', 'roadtrip', 'max'))
        if (type(capacity) is int and 1 <= capacity <= 64
                and type(free) is int and 0 <= free <= capacity
                and (trip is None or type(trip) is int and 0 <= trip <= 64)):
            salt = data.get('lock','')
            if not isinstance(salt, str) or (salt and not re.fullmatch('[0-9a-f]{32}',salt)):
                return None
            return Status(free, trip, capacity, ms, '' if local else target[0], time.monotonic(),
                          data.get('voice') == 2, salt, fh2.advertised_name(data))
    except NETWORK_ERRORS:
        pass
    return None


def public_ip(value):
    ip = ipaddress.IPv4Address(value)
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def endpoint(override):
    if override:
        return directory(override)
    return directory(request('raw.githubusercontent.com', SHARED).get('endpoint'))


def fetch_rooms(host):
    data = request(host, ROUTE)
    rooms = data.get('servers')
    if not isinstance(rooms, list) or len(rooms) > MAX_ROOMS:
        raise ValueError('servers')
    return list(dict.fromkeys(filter(None, map(tunnel, rooms))))


class Browser:
    def __init__(self, area, options):
        self.area, self.options = area, options
        self.favorites = options['favorites']
        self.index = 0
        self.addresses = []
        self.pending = queue.Queue()
        self.closed = threading.Event()
        self.again = False
        self.refresh()

    def refresh(self):
        if getattr(self, 'busy', False):
            self.again = True
            return
        self.busy = True
        self.stats = {}
        self.public = []
        self.problem = False
        self.limited = False
        self.active = False
        self.own, self.saved = read_servers(self.area)
        self.rebuild()
        threading.Thread(target=self.load, args=(self.addresses.copy(),),
                         daemon=True, name='fh2-rooms').start()

    def rebuild(self):
        current = self.selected() or self.options['server']
        self.addresses = list(dict.fromkeys(filter(None, [
            *self.favorites, self.options['server'], *self.saved, *self.public])))
        self.index = self.addresses.index(current) if current in self.addresses else 0

    def selected(self):
        return self.addresses[self.index] if self.addresses else ''

    def load(self, addresses):
        # Only the UI thread mutates the selected row or the profile.
        try:
            try:
                host = endpoint(self.options['directory'])
                if host:
                    rooms = fetch_rooms(host)
                    self.pending.put(('rooms', rooms))
                    addresses.extend(rooms)
            except DirectoryPause:
                self.pending.put(('limited', None))
            except NETWORK_ERRORS:
                self.pending.put(('error', None))
            if self.closed.is_set():
                return
            with ThreadPoolExecutor(max_workers=6, thread_name_prefix='fh2-status') as pool:
                tasks = {pool.submit(status, addr): addr for addr in dict.fromkeys(addresses)}
                for task in as_completed(tasks):
                    if self.closed.is_set():
                        for other in tasks:
                            other.cancel()
                        return
                    self.pending.put((tasks[task], task.result()))
        finally:
            self.pending.put(('done', None))

    def poll(self):
        while not self.pending.empty():
            key, value = self.pending.get_nowait()
            if key == 'done':
                self.busy = False
                if self.again:
                    self.again = False
                    self.refresh()
            elif key == 'rooms':
                self.active = True
                self.public = value
                self.rebuild()
            elif key == 'error':
                self.problem = True
            elif key == 'limited':
                self.limited = True
            else:
                self.stats[key] = value

    def favorite(self):
        address = self.selected()
        if not address:
            return
        if address in self.favorites:
            self.favorites.remove(address)
        elif len(self.favorites) >= MAX_FAVORITES:
            raise ValueError(tr('FH2 · Vous pouvez garder 16 favoris.'))
        else:
            self.favorites.append(address)
        self.rebuild()

    def message(self):
        if self.busy:
            return tr('Actualisation des serveurs…')
        if self.limited:
            return tr('Limite de l’annuaire atteinte. Les favoris et la saisie manuelle restent disponibles.')
        if self.problem:
            return tr('Annuaire indisponible. Les favoris et la saisie manuelle restent accessibles.')
        if not self.active:
            return tr('Annuaire PartyDeck en attente d’activation. Les favoris et la saisie manuelle restent accessibles.')
        return tr('Salons annoncés et serveurs enregistrés') if self.public else tr('Aucun salon public annoncé pour le moment.')


class Publisher:
    """One lease per running game, renewed only while the host actually answers."""
    def __init__(self, area, host):
        self.area = area
        self.override = directory(host)
        self.host = ''
        self.token = secrets.token_hex(32)
        self.stopped = threading.Event()
        self.current = ''
        self.thread = threading.Thread(target=self.run, name='fh2-publish', daemon=True)

    def send(self, method, address):
        return request(self.host, ROUTE, {'address': address}, method, self.token)

    def withdraw(self):
        if self.current:
            self.send('DELETE', self.current)
            self.current = ''

    def tick(self):
        own, _ = read_servers(self.area)
        if self.current and self.current != own:
            self.withdraw()
        local_info = status('', local=True) if own else None
        external = status(own) if local_info else None
        if (external and getattr(local_info,'salt','') == getattr(external,'salt','')
                and not self.stopped.is_set()):
            lease = self.send('PUT', own)
            self.current = own
            # Older directories grant 150 s leases and expect one renewal per minute.
            if isinstance(lease, dict) and lease.get('renew') == 120 and lease.get('ttl') == 270:
                return 120
            return 60
        self.withdraw()
        return 12

    def run(self):
        while not self.stopped.is_set():
            try:
                if not self.host:
                    self.host = endpoint(self.override)
                    if not self.host:
                        return
                delay = self.tick()
            except DirectoryPause as pause:
                delay = pause.seconds
            except NETWORK_ERRORS:
                delay = 60
            self.stopped.wait(delay)
        try:
            self.withdraw()
        except NETWORK_ERRORS:
            pass  # The entry expires even if the network was disconnected.

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=1)


def advertise(cleanup, player, profile):
    if fh2.online(profile):
        options = profile['fh2']
        if options.get('publish') and not options['server']:
            publisher = Publisher(player / 'fh2', options['directory'])
            publisher.thread.start()
            cleanup.callback(publisher.close)
