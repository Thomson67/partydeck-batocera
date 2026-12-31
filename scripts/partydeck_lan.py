"""One PartyDeck session on two PCs. Only the game namespaces share Ethernet."""
from contextlib import contextmanager
import hashlib
import hmac
from ipaddress import IPv4Address, IPv4Network
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import struct
import threading
import time

from partydeck_i18n import tr

PORT = 39754
MAGIC = b'PDL1'
DISCOVERY = b'PDA1'
OFFER = struct.Struct('!33sB32s')  # echoed guest hello, host seat count, temporary key
PRIVATE = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16')))
DEFAULTS = dict(play_mode='split', lan_role='host', lan_players='auto', lan_pairing='auto',
                lan_code='', lan_address='', lan_start='together')
ALPHABET = 'abcdefghijkmnpqrstuvwxyz23456789'
CODE = re.compile('[a-z0-9]{10,24}')
CLOSED = 'LAN interrompu. Vérifiez la connexion et relancez le jeu sur les deux PC.'


LOCAL_MAX = 4
ONLINE_ADAPTERS = frozenset({'fh2'})
# Maximum across both PCs. A game mode can lower this at launch.
CAPACITIES = {
    'standard': 8, 'fh2': 8, 'sm64coopdx': 8, 'celestenet': 8, 'ocarina-story-coop': 8,
    'd2rloader': 8, 'element-td2': 8, 'nfsmw-lan': 8, 'l4d2-goldberg': 8,
    'black-ops-1': 8, 'black-ops-2': 8, 'black-ops-3': 8,
    'dont-starve-together': 6, 'nfsu2-lan': 6,
    'borderlands2': 4, 'borderlands-goty': 4, 'hollowknight-hkmultiplayer': 4,
    'dying-light': 4, 'fable3-coop': 2, 'diagnostic': 8,
}


# These adapters can start their server or listen for a campaign without
# knowing the exact remote roster. Other games need the normal lobby handshake.
OPEN_HOSTS = frozenset({'fh2', 'sm64coopdx', 'borderlands2', 'borderlands-goty', 'dont-starve-together',
                       'd2rloader', 'celestenet', 'ocarina-story-coop'})


def host_starts_first(profile):
    return (profile.get('play_mode') == 'lan' and profile.get('lan_role') == 'host'
            and profile.get('lan_start') == 'early' and profile.get('adapter') in OPEN_HOSTS)


def capacity(adapter, mode=None):
    if adapter == 'nfsmw-lan' and mode == 'lan':
        return 4
    if adapter == 'black-ops-1' and mode == 't5sp':
        return 4
    if adapter == 'l4d2-goldberg' and mode is not None:
        from partydeck_l4d2 import mode_capacity
        return mode_capacity(mode)
    return CAPACITIES.get(adapter, LOCAL_MAX)


def local_counts(adapter):
    # The other PC must have at least one player.
    return [str(n) for n in range(1, min(LOCAL_MAX, capacity(adapter) - 1) + 1)]


def check_capacity(adapter, total, mode=None):
    limit = capacity(adapter, mode)
    if total > limit:
        raise ValueError(tr('Ce jeu ou ce mode accepte {limit} joueurs au total. Vous en avez sélectionné {total}.',
                            limit=limit, total=total))


# The hello and discovery offer carry the same one-byte seat request. Keep
# numeric requests unchanged. Only a game with fewer than eight slots needs
# to distinguish a flexible request from a fixed one.
FLEXIBLE = 0x80
# Split can add a keyboard/mouse seat to a single pad. This second seat
# yields to a real pad on the other PC when the lobby is full.
EXTRA_SECOND = FLEXIBLE | 0x40 | 2


def seat_request(profile, detected, extra_second):
    choice = profile['lan_players']
    if choice != 'auto':
        if choice not in local_counts(profile.get('adapter', 'standard')):
            raise ValueError(tr('Réglages LAN invalides.'))
        return int(choice)
    if type(detected) is not int or not 1 <= detected <= LOCAL_MAX:
        raise ValueError(tr('Réglages LAN invalides.'))
    limit = capacity(profile.get('adapter', 'standard'))
    seats = min(detected, limit - 1)
    if seats == 1 or limit >= 2 * LOCAL_MAX:
        return seats
    return EXTRA_SECOND if extra_second and seats == 2 else FLEXIBLE | seats


def valid_request(value):
    return (1 <= value <= LOCAL_MAX or FLEXIBLE + 2 <= value <= FLEXIBLE + LOCAL_MAX
            or value == EXTRA_SECOND)


def allocate(host, guest, limit):
    """Both PCs compute the same layout from the two authenticated requests."""
    left, right = host & 0x0f, guest & 0x0f
    if left + right <= limit or not (host | guest) & FLEXIBLE:
        # Keep incompatible fixed requests intact for check_capacity().
        return left, right
    if not host & FLEXIBLE:
        return left, max(1, limit - left)
    if not guest & FLEXIBLE:
        return max(1, limit - right), right
    if host == EXTRA_SECOND:
        left = 1
    if guest == EXTRA_SECOND:
        right = 1
    if left + right > limit:
        left = max(limit - right, min(left, (limit + 1) // 2))
        right = limit - left
    return left, right


def expand_roster(profile):
    """Keep global save numbers and the existing J1–J4 customizations."""
    if profile.get('play_mode') != 'lan':
        return
    adapter = profile.get('adapter')
    if adapter not in ('sm64coopdx', 'l4d2-goldberg', 'celestenet', 'ocarina-story-coop'):
        return
    options = profile['l4d2' if adapter == 'l4d2-goldberg' else adapter]
    names = list(options['names'])
    for number in range(len(names) + 1, capacity(adapter) + 1):
        name = tr('Joueur{p0}', p0=number) if adapter in ('sm64coopdx','l4d2-goldberg') else f'J{number}'
        while name in names:
            name += '_'
        names.append(name)
    options['names'] = names
    for key, default in (('skins',''), ('characters','auto')):
        if key in options:
            options[key] = list(options[key]) + [default] * (len(names) - len(options[key]))


def new_code():
    return ''.join(secrets.choice(ALPHABET) for _ in range(12))


def global_code(base):
    """Keep the reusable code on this PC, separate from ES and game profiles."""
    path = Path(base) / 'lan-code'
    if path.is_symlink():
        raise ValueError(tr('Le fichier est un lien symbolique : {p0}', p0=path))
    try:
        return path.read_text(encoding='utf-8').strip().lower()
    except FileNotFoundError:
        return ''


def save_global_code(base, text):
    from partydeck_profiles import atomic_write
    code = text.strip().lower()
    validate({'lan_code': code})
    atomic_write(Path(base) / 'lan-code', code, mode=0o600)
    return code


def with_global_code(profile, code):
    """Only materialize the shared code for a manual LAN launch."""
    if code and profile['play_mode'] == 'lan' and profile['lan_pairing'] == 'code':
        return profile | {'lan_code': code, '_global_pairing': True}
    return profile


def local_address(address):
    return any(IPv4Address(address) in subnet for subnet in PRIVATE)


def online_error():
    return tr('Ce jeu ne prend pas en charge le mode Online de PartyDeck. Dans les options du jeu, choisissez Session → Mode de jeu → Split ou LAN.')


def validate(data, *, launching=False, editing=False):
    for key, default in DEFAULTS.items():
        data.setdefault(key, default)
        if not isinstance(data[key], str):
            raise ValueError(tr('Réglages LAN invalides.'))
    # A global ES choice must not prevent opening the editor to override it.
    if data['play_mode'] == 'online' and data.get('adapter') not in ONLINE_ADAPTERS and not editing:
        raise ValueError(online_error())
    if (data['play_mode'] not in ('split', 'lan', 'online') or data['lan_role'] not in ('host', 'guest')
            or data['lan_start'] not in ('together', 'early')
            or data['lan_pairing'] not in ('auto', 'code') or data['lan_players'] not in ('auto', '1', '2', '3', '4')):
        raise ValueError(tr('Réglages LAN invalides.'))
    if data['lan_address']:
        try:
            if not local_address(data['lan_address']):
                raise ValueError
        except ValueError:
            raise ValueError(tr('Saisissez une adresse IPv4 locale ou laissez le champ vide.')) from None
    if data['lan_code'] or (launching and data['lan_pairing'] == 'code'):
        if not CODE.fullmatch(data['lan_code']):
            raise ValueError(tr('Utilisez le même code LAN sur les deux PC (10 à 24 lettres ou chiffres).'))
    if launching and data['lan_players'] != 'auto':
        check_capacity(data.get('adapter', 'standard'), int(data['lan_players']) + 1)


def fullscreen_lan():
    """A Wine hook sees one display, even on a PC with several monitors."""
    return os.environ.get('PARTYDECK_TWO_PC') == '1' and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '1'


def settings(profile):
    """Override Split-only choices in memory, including in the Wine hooks."""
    if profile.get('play_mode') == 'lan':
        # The launcher, Wine hooks and guide must not overwrite saved Split choices.
        profile = {k: v.copy() if isinstance(v, dict) else v for k, v in profile.items()}
        if profile.get('adapter') == 'borderlands-goty':
            # Enhanced needs the same private lobby and SDK on both PCs. A
            # standard Split launch cannot serve or join this LAN campaign.
            profile.setdefault('borderlands-goty', {})['private_matchmaking'] = True
        for section in profile.values():
            if isinstance(section, dict):
                if 'host_player' in section:
                    section['host_player'] = 1
                if 'private_lan' in section:
                    section['private_lan'] = True
    return profile


def game_signature(profile):
    adapter = profile.get('adapter', 'standard')
    # Never send a ROM path, a player name, or the user's profile.
    section = {'l4d2-goldberg': 'l4d2', 'hollowknight-hkmultiplayer': 'hkmultiplayer',
               'black-ops-1': 'bo1', 'black-ops-2': 'bo2', 'nfsmw-lan': 'nfsmw',
               'nfsu2-lan': 'nfsu2'}.get(adapter, adapter)
    options = settings(profile).get(section, {})
    keys = ('port', 'automatic', 'automatic_join', 'private_matchmaking', 'auto_lan')
    # Check Dying Light quick join after pairing so a mismatch can explain which setting to change.
    if adapter != 'dying-light':
        keys += ('auto_join',)
    fields = [adapter, *(options.get(k) for k in keys)]
    if profile.get('lan_pairing') == 'auto':
        if adapter == 'standard':
            # A generic adapter by itself cannot distinguish two different games.
            fields.append(Path(profile.get('rom', '')).stem.casefold().strip())
        if adapter == 'nfsu2-lan':
            fields.append(options.get('all_race_types'))
    return hashlib.sha256(json.dumps(fields).encode()).digest()[:16]


def tagged(key, body):
    return body + hmac.digest(key, body, 'sha256')[:16]


def valid(key, packet):
    return len(packet) >= 17 and hmac.compare_digest(packet[-16:], hmac.digest(key, packet[:-16], 'sha256')[:16])


class Cancelled(Exception):
    pass


class GameUDP:
    """Track per-player game traffic on the private bridge, without storing payloads."""

    def __init__(self, address, port, players, *, probe_port=None):
        self.address = IPv4Address(address).packed
        self.port = struct.pack('!H', port)
        self.probe_port = struct.pack('!H', probe_port) if probe_port is not None else None
        self.players = {IPv4Address(ip).packed: name for ip, name in players.items()}
        self.reset()

    def reset(self):
        self.sent, self.replied = set(), set()
        self.activity = {}

    def observe(self, frame, to_host):
        if (len(frame) < 42 or frame[12:14] != b'\x08\x00' or frame[14] >> 4 != 4
                or frame[23] != 17 or frame[20] & 31 or frame[21]):
            return
        header = (frame[14] & 15) * 4
        if header < 20 or len(frame) < 22 + header:
            return
        guest, host, port = (26, 30, 16 + header) if to_host else (30, 26, 14 + header)
        if frame[host:host+4] != self.address or frame[port:port+2] != self.port:
            return
        if self.probe_port is not None:
            other = (14 if to_host else 16) + header
            if frame[other:other+2] == self.probe_port:
                return
        name = self.players.get(frame[guest:guest+4])
        if name:
            (self.sent if to_host else self.replied).add(name)
            self.activity[name] = self.activity.get(name, 0) + 1


class Link:
    """Authenticated, sequenced datagrams. A fresh challenge binds both directions."""
    def __init__(self, sock, host, seats, peer_seats, key):
        self.sock, self.host = sock, host
        self.total = seats + peer_seats
        self.offset = 0 if host else peer_seats
        self.slots = range(self.offset, self.offset + seats)
        self.token = hmac.digest(key, b'session', 'sha256')[:16].hex()
        self.voice_key = hmac.digest(key, b'partydeck-voice-v1', 'sha256')
        directions = [hmac.digest(key, name, 'sha256') for name in (b'host', b'guest')]
        self.tx, self.rx = directions if host else directions[::-1]
        self.serial = self.high = self.seen = self.last_status = 0
        self.local, self.remote = {}, {}
        self.updated = time.monotonic()
        self.stopped = threading.Event()
        self.error = None
        self.tap = None
        self.game_udp = None
        self.worker = threading.Thread(target=self.run, name='PartyDeck LAN', daemon=True)

    def publish(self, **fields):
        self.local.update(fields)

    def send(self, kind, data=b''):
        self.serial += 1
        body = MAGIC + kind + struct.pack('!Q', self.serial) + data
        try:
            self.sock.send(tagged(self.tx, body))
        except (BlockingIOError, ConnectionRefusedError):
            pass

    def receive(self, packet):
        if not (29 <= len(packet) <= 1570 and packet.startswith(MAGIC) and valid(self.rx, packet)):
            return
        seq = int.from_bytes(packet[5:13], 'big')
        if seq > self.high:
            self.seen = (self.seen << min(64, seq - self.high)) & ((1 << 64) - 1)
            self.high = seq
        age = self.high - seq
        if age >= 64 or self.seen & (1 << age):
            return
        self.seen |= 1 << age
        kind, payload = packet[4:5], packet[13:-16]
        if kind == b'S' and seq > self.last_status:
            try:
                status = json.loads(payload)
            except (ValueError, RecursionError):
                return
            if isinstance(status, dict):
                self.remote = status
                self.updated = time.monotonic()
                self.last_status = seq
        elif kind == b'E' and self.tap is not None and 14 <= len(payload) <= 1514:
            # Only IPv4 and ARP enter the isolated bridge. No host routing.
            if payload[12:14] in (b'\x08\x00', b'\x08\x06'):
                os.write(self.tap, payload)
                if (observer := self.game_udp) is not None:
                    observer.observe(payload, to_host=self.host)
        elif kind == b'X':
            self.error = tr(CLOSED)
            self.stopped.set()

    def run(self):
        try:
            deadline = 0
            while not self.stopped.is_set():
                now = time.monotonic()
                if now >= deadline:
                    self.send(b'S', json.dumps(self.local.copy(), separators=(',', ':')).encode())
                    deadline = now + .25
                if now - self.updated > 20:
                    self.error = tr(CLOSED)
                    break
                inputs = [self.sock] if self.tap is None else [self.sock, self.tap]
                for stream in select.select(inputs, [], [], .05)[0]:
                    try:
                        if stream is self.sock:
                            self.receive(self.sock.recv(2048))
                        else:
                            frame = os.read(stream, 2048)
                            if frame[12:14] in (b'\x08\x00', b'\x08\x06'):
                                self.send(b'E', frame)
                                if (observer := self.game_udp) is not None:
                                    observer.observe(frame, to_host=not self.host)
                    except (BlockingIOError, ConnectionRefusedError):
                        continue
        except OSError as error:
            self.error = str(error)
        finally:
            self.stopped.set()

    def check(self):
        if self.stopped.is_set():
            raise RuntimeError(self.error or tr(CLOSED))

    def wait(self, key, pump, timeout=300):
        until = time.monotonic() + timeout
        self.check()
        while key not in self.remote:
            self.check()
            if time.monotonic() > until:
                raise RuntimeError(tr(CLOSED))
            pump()
            time.sleep(.05)
        return self.remote[key]

    def close(self):
        # A synchronized host releases its first socket as soon as the
        # guest leaves. The connected() context can outlive that socket.
        if self.sock.fileno() == -1:
            return
        self.stopped.set()
        if self.worker.ident is not None:
            self.worker.join()
        try:
            self.send(b'X')
        except OSError:
            pass
        self.sock.close()
        if self.tap is not None:
            os.close(self.tap)
            self.tap = None


def waiting_message(profile):
    if profile['lan_pairing'] == 'code':
        return tr('En attente du second PC avec le même code LAN…')
    if profile['lan_role'] == 'host':
        return tr('En attente d’un invité sur le réseau local…')
    return tr('Recherche d’une partie compatible sur le réseau local…')


def choose_host(offers, pump):
    addresses = sorted(offers, key=lambda a: IPv4Address(a[0]))
    if len(addresses) == 1:
        return addresses[0]
    chooser = getattr(pump, 'choose_host', None)
    if chooser is None:
        raise RuntimeError(tr('Plusieurs hôtes détectés. Précisez l’IPv4 de l’hôte parmi {ips}.',
                              ips=', '.join(ip for ip, _ in addresses)))
    return addresses[chooser([ip for ip, _ in addresses])]


def offer_key(secret, address, guest):
    # Trusted LAN only. A unicast offer is valid for one guest socket, nonce
    # and host launch. Neither the saved code nor the host secret is sent.
    peer = socket.inet_aton(address[0]) + struct.pack('!H', address[1])
    return hmac.digest(secret, DISCOVERY + peer + guest, 'sha256')


def pair(sock, profile, pump, timeout=150, *, destination=None, detected=None, extra_second=False,
         guest_ip=None):
    """Challenge, response and confirmation. Retries tolerate either launch order."""
    host = profile['lan_role'] == 'host'
    request = seat_request(profile, detected, extra_second)
    adapter = profile.get('adapter', 'standard')
    limit = capacity(adapter)
    signature = game_signature(profile)
    automatic = profile['lan_pairing'] == 'auto'
    secret = secrets.token_bytes(32) if automatic and host else None
    key = None if automatic else hashlib.pbkdf2_hmac('sha256', profile['lan_code'].encode(), MAGIC, 120000)
    hello = secrets.token_bytes(16) + bytes([request]) + signature
    deadline = time.monotonic() + timeout
    retry = 0
    target = destination or (profile['lan_address'] or '255.255.255.255', PORT)
    offers = {}
    choose_at = None
    renew_at = None
    too_many = None
    while time.monotonic() < deadline:
        pump()
        if renew_at is not None and time.monotonic() >= renew_at:
            # The selected host may have relaunched while the picker was open.
            # Refresh its offer without switching to another PC.
            offers.clear()
            key = renew_at = None
            too_many = None
            retry = 0
        if choose_at is not None and time.monotonic() >= choose_at:
            if not offers:
                break
            target = choose_host(offers, pump)
            key = offers[target]
            renew_at = time.monotonic() + 3
            choose_at = None
            retry = 0
        if not host and time.monotonic() >= retry:
            if key is None:
                sock.sendto(DISCOVERY + b'?' + hello, target)
                retry = time.monotonic() + .35
            else:
                sock.sendto(tagged(key, MAGIC + b'?' + hello), target)
                retry = time.monotonic() + .6
        if not select.select([sock], [], [], .08)[0]:
            continue
        data, address = sock.recvfrom(256)
        if host and guest_ip is not None and address[0] != guest_ip:
            continue
        if destination is None and not local_address(address[0]):
            continue
        if not host and (target[1] != address[1] or target[0] not in ('255.255.255.255', address[0])):
            continue
        if automatic and host:
            guest = data[5:5+len(hello)]
            if len(guest) != len(hello) or guest[17:] != signature or not valid_request(guest[16]):
                continue
            key = offer_key(secret, address, guest)
            if data == DISCOVERY + b'?' + guest:
                sock.sendto(DISCOVERY + b'!' + OFFER.pack(guest, request, key), address)
                continue
            if sum(allocate(request, guest[16], limit)) > limit:
                continue
        elif automatic and key is None:
            if len(data) != 5 + OFFER.size or not data.startswith(DISCOVERY + b'!'):
                continue
            echoed, owner_request, proposed = OFFER.unpack_from(data, 5)
            if echoed != hello or not valid_request(owner_request):
                continue
            total = sum(allocate(owner_request, request, limit))
            if total > limit:
                too_many = total
            elif len(offers) < 32 or address in offers:
                offers[address] = proposed
            # Collect replies across more than one broadcast before choosing.
            if choose_at is None:
                choose_at = time.monotonic() + (.85 if target[0] == '255.255.255.255' else 0)
            continue
        if not data.startswith(MAGIC) or not valid(key, data):
            continue
        kind, body = data[4:5], data[5:-16]
        if host and kind == b'?' and len(body) == 33:
            sock.sendto(tagged(key, MAGIC + b'!' + body + hello), address)
            continue
        if len(body) != 66:
            continue
        guest, owner = body[:33], body[33:]
        if host and kind == b'+' and owner == hello:
            peer = guest
        elif not host and kind == b'!' and guest == hello:
            peer = owner
            confirmation = tagged(key, MAGIC + b'+' + body)
            for _ in range(3):
                sock.sendto(confirmation, address)
        else:
            continue
        if peer[17:] != signature:
            raise ValueError(tr('Choisissez le même profil et les mêmes options réseau sur les deux PC.'))
        if not valid_request(peer[16]):
            raise ValueError(tr('Réglages LAN invalides.'))
        first, second = allocate(owner[16], guest[16], limit)
        check_capacity(adapter, first + second)
        seats, remote = (first, second) if host else (second, first)
        sock.connect(address)
        sock.setblocking(False)
        link = Link(sock, host, seats, remote, hmac.digest(key, body, 'sha256'))
        print(tr('LAN · PC distant {ip} · {total} joueurs · premier joueur local J{first}',
                 ip=address[0], total=link.total, first=link.offset + 1), flush=True)
        return link
    if too_many and not offers:
        check_capacity(adapter, too_many)
    if automatic:
        raise RuntimeError(tr('Aucune partie compatible. Vérifiez le jeu, les options réseau, les rôles et l’association automatique sur les deux PC.'))
    raise RuntimeError(tr('Second PC introuvable. Vérifiez le code, les rôles et le port UDP 39754.'))


def session_socket(host):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
        sock.bind(('', PORT if host else 0))
        return sock
    except OSError:
        sock.close()
        raise


@contextmanager
def connected(profile, pump, *, detected=None, extra_second=False):
    validate(profile, launching=True)
    with session_socket(profile['lan_role'] == 'host') as sock:
        link = pair(sock, profile, pump, detected=detected, extra_second=extra_second)
        try:
            link.worker.start()
            yield link
        finally:
            link.close()


def check_return_seats(link):
    """Keep the original player numbers and game-specific lobby size."""
    expected = link.remote.get('return_seats')
    if not link.host and expected is not None:
        if type(expected) is not int or not 1 <= expected <= LOCAL_MAX:
            raise ValueError(tr('Réglages LAN invalides.'))
        if len(link.slots) != expected:
            raise ValueError(tr('Pour revenir dans cette partie, réglez « Joueurs sur ce PC » sur {count}.',
                                count=expected))


class OpenHost:
    """Keep local seats and the game bridge alive across guest connections."""
    host = True
    offset = 0

    def __init__(self, profile, detected, *, initial=None):
        validate(profile, launching=True)
        self.setup = {}
        self.guest_ip = None
        self.generation = 0
        self.game_udp = None
        if initial is None:
            if not host_starts_first(profile):
                raise ValueError(tr('Réglages LAN invalides.'))
            seats = seat_request(profile, detected, extra_second=False) & 0x0f
            self.total = min(seats + LOCAL_MAX, capacity(profile['adapter']))
            self.token = secrets.token_hex(16)
        else:
            if not initial.host or profile['lan_role'] != 'host' or profile['play_mode'] != 'lan':
                raise ValueError(tr('Réglages LAN invalides.'))
            seats = len(initial.slots)
            self.total, self.token = initial.total, initial.token
            self.game_udp = initial.game_udp
            # Only these launch choices survive a guest process. Pairing,
            # route verification and game acknowledgements must all be fresh.
            self.setup = {k: initial.local[k] for k in ('mode', 'quick_join', 'hk_room') if k in initial.local}
            self.setup['return_seats'] = self.total - seats
        # Once the game starts, no guest may displace a local player. Reserve
        # only addresses, never additional local players, controllers or saves.
        self.profile = profile | {'lan_players': str(seats)}
        self.slots = range(seats)
        # Local readiness files outlive an individual negotiated connection.
        # Signals translates them for each guest using its own session token.
        self.peer = initial
        self.tap = self.worker = None
        self.stopped = threading.Event()

    def publish(self, **fields):
        peer = self.peer
        if peer is not None:
            peer.publish(**fields)

    def check(self):
        if self.stopped.is_set():
            raise Cancelled()

    def start(self, network):
        if self.peer is None:
            # Report a busy port to the launcher before starting Wine.
            sock = session_socket(True)
        else:
            # The first link still owns the port. Keep the same kernel
            # bridge when its worker exits and closes its own descriptor.
            sock = None
            if self.profile['lan_pairing'] == 'auto':
                self.guest_ip = self.peer.sock.getpeername()[0]
            self.tap = os.dup(self.peer.tap)
        self.worker = threading.Thread(target=self.listen, args=(network, sock),
                                       name='PartyDeck LAN host', daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            if sock is not None:
                sock.close()
            raise

    def listen(self, network, sock):
        if self.peer is not None:
            first = self.peer
            try:
                self.wait_for_departure(first)
            except Cancelled:
                return
            finally:
                self.peer = None
                first.close()
        while True:
            try:
                if sock is None:
                    sock = session_socket(True)
                with sock:
                    print(tr('En attente d’un invité sur le réseau local…'), flush=True)
                    peer = pair(sock, self.profile, self.check, timeout=float('inf'), guest_ip=self.guest_ip)
                    try:
                        self.serve(network, peer)
                    finally:
                        self.peer = None
                        peer.close()
            except Cancelled:
                return
            except (OSError, ValueError, RuntimeError) as error:
                print(f'PartyDeck LAN · {error}', flush=True)
            sock = None
            if self.stopped.wait(.25):
                return

    def serve(self, network, peer):
        if 'return_seats' in self.setup and peer.total != self.total:
            # Deliver the required seat count before the guest starts Wine.
            peer.publish(paired=True, return_seats=self.setup['return_seats'])
            peer.worker.start()
            for _ in range(20):
                if peer.stopped.wait(.1):
                    break
                self.check()
            return
        # Drop frames queued before this guest paired. The TAP is nonblocking.
        for _ in range(1024):
            try:
                if not os.read(self.tap, 2048):
                    return
            except BlockingIOError:
                break
        peer.tap = os.dup(self.tap)
        if self.game_udp is not None:
            self.game_udp.reset()
            peer.game_udp = self.game_udp
        peer.publish(paired=True, **self.setup)
        peer.worker.start()
        peer.wait('paired', self.check, timeout=20)
        network.check_routes({0: network.probe}, (0, len(self.slots)), self.check, link=peer)
        self.generation += 1
        self.peer = peer
        peer.publish(launch=True)
        self.wait_for_departure(peer)

    def wait_for_departure(self, peer):
        while not peer.stopped.wait(.1):
            self.check()
        self.check()
        print(tr('PC invité déconnecté. La partie reste ouverte sur ce PC.'), flush=True)

    def close(self):
        self.stopped.set()
        if self.worker is not None and self.worker.ident is not None:
            self.worker.join()
        if self.tap is not None:
            os.close(self.tap)
            self.tap = None


@contextmanager
def waiting(profile, message, summary=''):
    """Cancellable pairing on the same display used by the game selectors."""
    print(message, flush=True)
    if summary:
        print(summary, flush=True)
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        yield lambda: None
        return
    try:
        import pygame as pg
        from partydeck_couch import Pads, control_label
    except ImportError:
        yield lambda: None
        return
    try:
        pg.display.init()
        pg.font.init()
        pg.joystick.init()
        screen = pg.display.set_mode((0, 0), pg.FULLSCREEN)
        pads = Pads(pg)
        pads.poll()
        pg.mouse.set_visible(False)
        canvas = pg.Surface((1080, 660))
        family = pads.family if pads.devices else 'keyboard'
        role = tr('Héberger la partie') if profile['lan_role'] == 'host' else tr('Rejoindre la partie')
        pairing = (tr('Association automatique') if profile['lan_pairing'] == 'auto'
                   else tr('Code LAN global') if profile.get('_global_pairing') else profile['lan_code'])
        cancel = control_label('back', family) + '   ' + tr('Annuler')

        def draw(title=role, value=pairing, detail=message, hint=cancel):
            canvas.fill((15, 22, 32))
            pg.draw.rect(canvas, (27,39,53), (36,26,1008,608), border_radius=26)
            lines = [(128, 42, 'PartyDeck   /   LAN', (144,223,234)),
                     (223, 28, title, (228,234,247)),
                     (285, 42, value, (255,177,97)),
                     (389, 24, detail, (228,234,247)),
                     (443, 23, summary, (144,223,234)),
                     (525, 22, hint, (179,194,206))]
            for y, size, text, color in lines:
                if not text:
                    continue
                surface = pg.font.SysFont('DejaVu Sans', size, bold=size > 30).render(text, True, color)
                canvas.blit(surface, surface.get_rect(center=(540, y)))
            area = canvas.get_rect().fit(screen.get_rect())
            screen.blit(pg.transform.smoothscale(canvas, area.size), area)
            pg.display.flip()

        draw()
    except pg.error:
        pg.quit()
        yield lambda: None
        return

    def pump():
        actions = []
        for event in pg.event.get():
            if event.type == pg.QUIT or event.type == pg.KEYDOWN and event.key == pg.K_ESCAPE:
                raise Cancelled
            if event.type == pg.KEYDOWN:
                actions.append({pg.K_LEFT:'left', pg.K_RIGHT:'right', pg.K_UP:'up', pg.K_DOWN:'down',
                                pg.K_RETURN:'ok', pg.K_KP_ENTER:'ok'}.get(event.key))
            if event.type in (pg.JOYDEVICEADDED, pg.JOYDEVICEREMOVED):
                pads.refresh()
        actions.extend(pads.poll())
        if 'back' in actions or 'quit' in actions:
            raise Cancelled
        return actions

    def select_address(addresses):
        index = 0
        shown = None
        hint = control_label('ok', family) + '   ' + tr('Choisir') + '       ' + cancel
        while True:
            if shown != index:
                draw(tr('Choisissez le PC hôte'), '‹   ' + addresses[index] + '   ›',
                     f'{index + 1} / {len(addresses)}', hint)
                shown = index
            for action in pump():
                if action == 'ok':
                    draw()
                    return index
                if action in ('left','up','right','down'):
                    index = (index + (-1 if action in ('left','up') else 1)) % len(addresses)
            time.sleep(.025)

    pump.choose_host = select_address
    try:
        yield pump
    finally:
        pg.quit()


class Signals:
    """Regenerate only session-owned readiness markers, never remote paths or logs."""
    def __init__(self, link, directory, adapter, port=None, marker=None):
        self.link, self.adapter = link, adapter
        self.port, self.marker = port, marker
        self.address = '192.168.247.11'
        self.path = directory / 'j1' / 'autoconnect-host.json'
        self.previous = None
        self.next_check = 0
        self.disconnected = False
        if port and not link.host:
            from partydeck_bottles import regular_directory
            regular_directory(self.path.parent)
            self.path.unlink(missing_ok=True)

    def poll(self):
        if time.monotonic() < self.next_check:
            return
        self.next_check = time.monotonic() + .2
        link = self.link
        if link.stopped.is_set() and not self.disconnected:
            self.disconnected = True
            print(tr(CLOSED) if link.host else tr('LAN interrompu. Si J1 est toujours en jeu, relancez le jeu sur ce PC pour le rejoindre.'),
                  flush=True)
            link.remote = {}
        if self.marker:
            if link.host:
                link.publish(ready=self.marker.is_file())
            elif link.remote.get('ready') is True:
                if not self.marker.exists():
                    self.marker.touch()
            else:
                self.marker.unlink(missing_ok=True)
        if not self.port:
            return
        if link.host:
            try:
                entry = json.loads(self.path.read_text())
                active = isinstance(entry, dict) and entry.get('token') == link.token and entry.get('ready') is True
                campaign = entry.get('campaign', '') if active else ''
            except (OSError, ValueError):
                active, campaign = False, ''
            link.publish(ready=active, campaign=campaign if isinstance(campaign, str) and
                         re.fullmatch('[a-f0-9]{32}', campaign) else '')
        else:
            from partydeck_profiles import atomic_write
            entry = None
            if link.remote.get('ready') is True:
                entry = dict(token=link.token, port=self.port, address=self.address, ready=True)
                if self.adapter == 'borderlands-goty':
                    campaign = link.remote.get('campaign')
                    if not isinstance(campaign, str) or not re.fullmatch('[a-f0-9]{32}', campaign):
                        return
                    entry['campaign'] = campaign
            if entry != self.previous:
                if entry:
                    atomic_write(self.path, json.dumps(entry))
                else:
                    self.path.unlink(missing_ok=True)
                self.previous = entry

    def close(self):
        if self.port and not self.link.host:
            self.path.unlink(missing_ok=True)


def diagnose(role, address='', *, manual=False, players='1', pads_only=False):
    """Exercise the same namespaces and data path without a ROM, pad or Wine."""
    from partydeck_private_lan import PrivateLAN
    detected = None
    if players == 'auto':
        from importlib import import_module
        coop = import_module('partydeck-batocera-coop')
        assigned = coop.assign_players(coop.read_input_devices(), 'auto', 'auto', not pads_only)
        print(coop.lan_inputs(assigned, 'auto')[0], flush=True)
        detected = len(assigned)
    code = ''
    if manual and role == 'host':
        code = new_code()
        print(tr('Code à saisir sur le second PC · {code}', code=code), flush=True)
    elif manual:
        code = input(tr('Code LAN commun') + ' > ').strip().lower()
    profile = DEFAULTS | dict(adapter='diagnostic', lan_players=players, lan_role=role, lan_address=address,
                              lan_pairing='code' if manual else 'auto', lan_code=code, play_mode='lan')
    print(waiting_message(profile), flush=True)
    with connected(profile, lambda: None, detected=detected) as link:
        network = PrivateLAN(link.total, subnet_broadcast=True, link=link)
        try:
            network.start()
            network.verify_link(lambda: None, all_players=True)
            link.publish(done=True)
            link.wait('done', lambda: None, timeout=10)
            time.sleep(.8)
        finally:
            network.close()


if __name__ == '__main__':
    import argparse
    import subprocess
    parser = argparse.ArgumentParser()
    parser.add_argument('role', choices=('host', 'guest'))
    parser.add_argument('address', nargs='?', default='')
    parser.add_argument('--players', choices=['auto', *local_counts('diagnostic')], default='1',
                        help=tr('Joueurs sur ce PC'))
    parser.add_argument('--pads-only', action='store_true', help=tr('Manettes uniquement'))
    parser.add_argument('--manual', action='store_true', help=tr('Code manuel'))
    args = parser.parse_args()
    if args.pads_only and args.players != 'auto':
        parser.error(tr('Utilisez --pads-only avec --players auto.'))
    try:
        diagnose(args.role, args.address, manual=args.manual, players=args.players, pads_only=args.pads_only)
    except (OSError, EOFError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'PartyDeck LAN · {error}\n')
