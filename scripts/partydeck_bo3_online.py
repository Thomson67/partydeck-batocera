"""BOIII 3.1.0 public servers and opt-in PartyDeck groups."""
from dataclasses import dataclass
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import queue
import re
import secrets
import select
import socket
import struct
import tempfile
import threading
import time
import unicodedata

from partydeck_bo3 import PLAYMODES, PORT, info_response, player_count, primary_id
from partydeck_fh2 import room_name
import partydeck_fh2_online as net
from partydeck_i18n import tr

REQUEST = 'PARTYDECK_BO3_ONLINE'
# Keep the selected server's mode and occupancy with this invitation only.
# The guest socket is local. It never needs a second UPnP lease.
ZOMBIES_GUESTS = {
    'connect-zm': ('connect', False), 'locked-zm': ('locked', False),
    'connect-zm-wait': ('connect', True), 'locked-zm-wait': ('locked', True),
}
MASTERS = ('master.ezz.lol', 'm.ezz.lol')
PREFIX = b'\xff' * 4
LIST = PREFIX + b'getservers T7 8 full empty'
MODES = ('all', 'mp', 'zm', 'cp', 'other')
NATIVE = ('menu', 'mp', 'zm', 'cp', 'quick')
HOST_MODES = ('mp', 'zm', 'cp', 'menu')
ROUTE = '/v1/bo3'
GUEST_FILE = Path('/tmp/partydeck-bo3-invitation')
VOICE_MODES = ('game', 'on', 'off', 'private')
MAX_LISTINGS = 512

# The public protocol sends internal asset IDs. Keep unknown Workshop names intact.
MAPS = {
    'zm_zod': 'Shadows of Evil', 'zm_factory': 'The Giant', 'zm_castle': 'Der Eisendrache',
    'zm_island': 'Zetsubou No Shima', 'zm_stalingrad': 'Gorod Krovi', 'zm_genesis': 'Revelations',
    'zm_prototype': 'Nacht der Untoten', 'zm_asylum': 'Verrückt', 'zm_sumpf': 'Shi No Numa',
    'zm_theater': 'Kino der Toten', 'zm_cosmodrome': 'Ascension', 'zm_temple': 'Shangri-La',
    'zm_moon': 'Moon', 'zm_tomb': 'Origins', 'mp_nuketown_x': 'Nuk3town', 'mp_biodome': 'Aquarium',
    'mp_apartments': 'Evac', 'mp_ethiopia': 'Hunted', 'mp_sector': 'Breach', 'mp_veiled': 'Rift',
    'mp_crucible': 'Verge', 'mp_waterpark': 'Splash', 'mp_chinatown': 'Knockout', 'mp_kung_fu': 'Empire',
    'mp_arena': 'Gauntlet', 'mp_rome': 'Citadel', 'mp_miniature': 'Micro', 'mp_banzai': 'Berserk',
    'mp_platform': 'Cryogen', 'mp_conduit': 'Rumble', 'mp_aerospace2': 'Outlaw',
}


def map_label(name):
    if name == 'core_frontend':
        return tr('Salon BOIII')
    if name in MAPS:
        return MAPS[name]
    if re.fullmatch(r'mp_[a-z]+', name):
        return name[3:].capitalize()
    return name


def mode_label(mode):
    return {'all': tr('Tous les modes'), 'mp': tr('Multijoueur'), 'zm': tr('Zombies'),
            'cp': tr('Campagne'), 'other': tr('Autres modes'), 'menu': tr('Menu complet BOIII'),
            'quick': tr('Partie rapide en multijoueur')}[mode]


def address(value):
    """Only numeric, public endpoints may reach BOIII's native connect command."""
    if isinstance(value, str) and re.fullmatch(r'[0-9.]{7,15}:[0-9]{1,5}', value):
        host, port = value.split(':')
        try:
            ip = IPv4Address(host)
        except ValueError:
            pass
        else:
            if ip.is_global and not ip.is_multicast and not ip.is_reserved and 0 < int(port) <= 65535:
                return f'{ip}:{int(port)}'
    raise ValueError(tr('BO3 · Saisissez une adresse IPv4 publique suivie du port.'))


def friend_code(value):
    # Never round a 64-bit friend code via JSON numbers or Lua doubles.
    if (isinstance(value, str) and re.fullmatch('[1-9][0-9]{9,19}', value)
            and 2**32 <= int(value) < 0xffffffffffff0000):
        return value
    raise ValueError(tr('BO3 · Sélection Online invalide.'))


def selection(action, endpoint):
    if action == 'owner' and re.fullmatch(r'270(?:1[7-9]|2[0-6])-[a-f0-9]{32}', endpoint):
        return action, endpoint
    if action in ('connect', 'locked') or action in ZOMBIES_GUESTS:
        return action, address(endpoint)
    if action == 'friend' and re.fullmatch('pd:[a-f0-9]{32}', endpoint):
        return action, endpoint
    if action.startswith('host-') and action[5:] in HOST_MODES and room_name(endpoint):
        return action, room_name(endpoint)
    if action in NATIVE and not endpoint:
        return action, ''
    raise ValueError(tr('BO3 · Sélection Online invalide.'))


def request(digest):
    key, _, intent = os.environ.get(REQUEST, '').partition('/')
    if key != digest:
        return None
    action, sep, endpoint = intent.partition('/')
    if sep:
        return selection(action, endpoint)
    raise ValueError(tr('BO3 · Sélection Online invalide.'))


def game_name(name):
    """Ezz 3.1.0 reads printable ASCII on startup. Keep the shared preference intact."""
    name = name.translate(str.maketrans({'œ': 'oe', 'Œ': 'OE', 'æ': 'ae', 'Æ': 'AE', 'ß': 'ss'}))
    plain = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^A-Za-z0-9._ ]', '', plain).strip()[:15].rstrip()


def voice_settings(data):
    """Keep the per-game selection separate from FH2, LAN and the game profile."""
    import partydeck_voice as voice
    if not isinstance(data, dict) or data.get('mode') not in VOICE_MODES:
        raise ValueError
    result = {'mode': data['mode']}
    if data['mode'] == 'private' or 'code' in data:
        if data.get('role') not in ('host', 'join') or data.get('online') not in ('listen', 'talk'):
            raise ValueError
        if not isinstance(data.get('code'), str) or not isinstance(data.get('address'), str):
            raise ValueError
        result.update(role=data['role'], online=data['online'], code=voice.checked_code(data['code']),
                      address=voice.checked_address(data['address']))
    return result


def read_voice(path):
    settings = path.with_suffix('.voice.json')
    try:
        if (not settings.parent.is_symlink() and not settings.is_symlink()
                and settings.is_file() and settings.stat().st_size <= 1024):
            return voice_settings(json.loads(settings.read_text(encoding='utf-8')))
    except (OSError, ValueError, RecursionError):
        pass
    return {'mode': 'game'}


def save_voice(path, data):
    from partydeck_profiles import atomic_write
    if path.parent.is_symlink():
        raise ValueError
    if data.get('mode') != 'private':
        data = dict(read_voice(path), mode=data['mode'])
    settings = voice_settings(data)
    atomic_write(path.with_suffix('.voice.json'), json.dumps(settings) + '\n', mode=0o600)
    return settings


def browser_labels():
    return {
        'empty': tr('Ezz · Aucune adresse de serveur reçue.'),
        'details': tr('Ezz · Adresses reçues, fiches indisponibles.'),
    }


def guest_labels():
    return {
        'waiting': tr('Recherche du groupe BOIII…'),
        'joining': tr('Connexion au groupe BOIII…'),
        'missing': tr('Recherche de l’hôte dans la liste d’amis…'),
        'offline': tr('Hôte indisponible sur BOIII. La recherche continue.'),
        'closed': tr('Hôte en ligne. En attente de l’ouverture du groupe…'),
        'same': tr('Les deux PC utilisent le même code ami BOIII.'),
        'menu': tr('En attente du menu en ligne de BOIII…'),
        'social': tr('En attente du service Amis de BOIII…'),
        'refused': tr('Connexion non lancée. Nouvel essai automatique…'),
    }


def ui_script(template, intent, voice='game', *, friend=None, public_party=None):
    action, endpoint = selection(*intent)
    action, stagger = ZOMBIES_GUESTS.get(action, (action, False))
    owner_key = ''
    if action == 'owner':
        from partydeck_bo3_dedicated import password
        token, sep, word = GUEST_FILE.read_bytes()[:128].decode('ascii').partition('\n')
        if not sep or token != endpoint:
            raise ValueError(tr('BO3 · Sélection Online invalide.'))
        owner_key = password(word)
        endpoint = '127.0.0.1:' + endpoint.split('-')[0]
    if action.startswith('host-'):
        endpoint = ''
    elif action == 'friend':
        endpoint = friend_code(friend)
    # Only canonical numeric endpoints or decimal friend codes. No display names.
    header = f'local action, endpoint, launch = "{action}", "{endpoint}", "{secrets.token_hex(12)}"\n'
    def labels(values):
        return ','.join(key+'="'+''.join('\\%03d' % b for b in text.encode('utf-8'))+'"'
                        for key, text in values.items())
    header += 'local browserText = {'+labels(browser_labels())+'}\n'
    if stagger:
        message = tr('Connexion dans 30 s')
        header += 'local startupNotice = "' + ''.join('\\%03d' % b for b in message.encode('utf-8')) + '"\n'
    if action == 'owner':
        header += 'local ownerKey = "' + ''.join('\\%03d' % b for b in owner_key.encode('ascii')) + '"\n'
    if action == 'friend':
        # BOIII's Social > Join uses hexadecimal text. Convert in Python,
        # where the 64-bit identifier never passes through a Lua number.
        header += f'local socialId = "{int(endpoint):016X}"\n'
        if public_party:
            route, mode = public_party
            header += f'local publicParty = "{party_address(route)}"\n'
            # Only known game modes can drive the native lobby navigation.
            if mode not in MODES[1:]:
                raise ValueError('BOIII mode')
            header += f'local publicMode = "{mode}"\n'
        else:
            header += 'local publicParty, publicMode = nil, nil\n'
        header += 'local guestText = {'+labels(guest_labels())+'}\n'
    value = {'game': 'nil', 'on': '1', 'off': '0', 'private': '0'}[voice]
    return (header + f'local nativeVoice = {value}\n').encode('ascii') + template.read_bytes()


def listings(packet):
    head = PREFIX + b'getServersResponse'
    if packet[:len(head)].lower() != head.lower():
        return None
    data = packet[len(head):]
    if data.startswith((b' ', b'\n')):
        data = data[1:]
    if not data.startswith(b'\\'):
        return None
    result = []
    for pos in range(1, len(data), 7):
        if data[pos:pos+3] == b'EOT' and len(data) - pos <= 6:
            break
        if data[pos+6:pos+7] != b'\\':
            return None
        host, port = struct.unpack_from('!4sH', data, pos)
        try:
            result.append(address(f'{IPv4Address(host)}:{port}'))
        except ValueError:
            continue
    return result


@dataclass(frozen=True)
class Status:
    room_name: str
    mode: str
    map_name: str
    kind: str
    mod: str
    locked: bool
    players: int
    bots: int
    capacity: int
    ms: int
    dedicated: bool = False


def join_action(info):
    action = 'locked' if info and info.locked else 'connect'
    if isinstance(info, Status) and info.dedicated and info.mode == 'zm':
        return action + ('-zm-wait' if info.players == 0 else '-zm')
    return action


def clean(text):
    text = re.sub(r'\^[0-9:;<>]', '', text)
    return ' '.join(''.join(c for c in text if unicodedata.category(c)[0] != 'C').split())[:80]


def status(packet, challenge, ms):
    # Share BOIII's LAN decoder, including its duplicate-field and challenge checks.
    raw = info_response(packet, challenge.encode('ascii'))
    if not raw or raw.get(b'protocol') != b'8' or raw.get(b'sub_protocol', b'0') not in (b'0', b'1'):
        return None
    humans = player_count(raw)
    limit = raw.get(b'sv_maxclients', b'')
    if humans is None or not re.fullmatch(rb'[1-9][0-9]?', limit) or int(raw[b'clients']) > int(limit):
        return None
    def field(key):
        return clean(raw.get(key, b'').decode('utf-8', 'replace'))
    name, kind = field(b'mapname'), field(b'gametype')
    # BOIII refuses empty maps/rules and a frontend without a joinable party.
    if not name or not kind or (name == 'core_frontend' and not raw.get(b'lobby')):
        return None
    mode = PLAYMODES.get(raw.get(b'playmode'), b'other').decode('ascii')
    mod = next((field(k) for k in (b'modName', b'modId', b'usermapId', b'workshop_id')
                if raw.get(k) not in (None, b'', b'0', b'usermaps')), '')
    if raw.get(b'hc') == b'1':
        kind += ' HC'
    return Status(field(b'hostname'), mode, name, kind, mod, raw.get(b'isPrivate') == b'1',
                  humans, int(raw[b'bots']), int(limit), ms, raw.get(b'dedicated') == b'1')


def session_masters(saved, timeout=1.0, *, local_port=''):
    """BOIII resolves the master list only once. Give Wine a per-launch
    numeric view of the stock list, without delaying startup on slow DNS."""
    hosts = saved.splitlines()
    if sorted(hosts) != sorted(host + ':20810' for host in MASTERS):
        return None
    answers = queue.Queue()

    def resolve(lookup=socket.gethostbyname):
        endpoints = []
        for item in hosts:
            try:
                ip = lookup(item.split(':')[0])
                endpoints.append(address(ip + ':20810'))
            except (OSError, ValueError):
                endpoints.append(item)
        answers.put(endpoints)

    threading.Thread(target=resolve, daemon=True).start()
    try:
        result = answers.get(timeout=timeout)
    except queue.Empty:
        result = hosts
    # Keep both direct routes: BOIII also uses them for social features.
    # The optional third entry only exists inside the private Wine view.
    if re.fullmatch('[1-9][0-9]{3,4}', local_port) and 1024 <= int(local_port) <= 65535:
        result = [*result, '127.0.0.1:' + local_port]
    if result == hosts:
        return None
    return ''.join(endpoint + '\n' for endpoint in dict.fromkeys(result)).encode('ascii')


def directory(closed, *, timeout=2.0):
    """Read the fixed game masters, including multipart replies. No background polling."""
    found, active, sockets = {}, False, []
    try:
        for host in MASTERS:
            if closed.is_set():
                break
            try:
                ip = socket.gethostbyname(host)
                address(ip + ':20810')
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sockets.append(sock)
                sock.connect((ip, 20810))
                sock.send(LIST)
            except (OSError, ValueError):
                continue
        deadline = time.monotonic() + timeout
        while sockets and not closed.is_set() and time.monotonic() < deadline:
            for sock in select.select(sockets, [], [], .08)[0]:
                try:
                    packet = sock.recv(65535)
                except OSError:
                    sockets.remove(sock)
                    sock.close()
                    continue
                page = listings(packet)
                if page is not None:
                    active = True
                    found.update(dict.fromkeys(page))
                    if len(found) >= MAX_LISTINGS:
                        return active, list(found)[:MAX_LISTINGS]
                    deadline = min(deadline, time.monotonic() + .35)
        return active, list(found)
    finally:
        for sock in sockets:
            sock.close()


def _browser_response(servers):
    """BOIII v3.1 accepts a single getServersResponse per master and refresh."""
    data = bytearray(PREFIX + b'getserversResponse \\')
    for entry in servers[:MAX_LISTINGS]:
        try:
            host, port = address(entry).split(':')
        except ValueError:
            continue
        data.extend(struct.pack('!4sH', IPv4Address(host).packed, int(port)))
        data.extend(b'\\')
    return bytes(data) + b'EOT\0\0\0'


def _browser_loop(sock, closed):
    # Only the fixed public listing request from a local BOIII client. Never
    # relay other Ezz messages, incoming payloads or client-supplied targets.
    expires, reply = 0, _browser_response([])
    while not closed.is_set():
        try:
            packet, peer = sock.recvfrom(len(LIST) + 1)
        except socket.timeout:
            continue
        except OSError as exc:
            if getattr(exc, 'winerror', None) == 10040:  # unrelated, longer datagram
                continue
            break
        if packet != LIST or peer[0] != '127.0.0.1' or not 27017 <= peer[1] <= 27028:
            continue
        if time.monotonic() >= expires:
            # BOIII waits two seconds. Use a fresh source port independent of
            # the game, and coalesce repeated refreshes without background polls.
            started = time.monotonic()
            _, servers = directory(closed, timeout=1.1)
            reply = _browser_response(servers)
            expires = time.monotonic() + (3 if servers else 1)
            if time.monotonic() - started >= 1.9:
                continue
        if not closed.is_set():
            try:
                sock.sendto(reply, peer)
            except OSError:
                pass


def start_browser_directory(cleanup):
    """Extra, session-scoped listing source for the in-game Internet browser."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return None
    closed = threading.Event()
    thread = threading.Thread(target=_browser_loop, args=(sock, closed), daemon=True)
    try:
        sock.bind(('127.0.0.1', 0))
        sock.settimeout(.2)
        port = sock.getsockname()[1]
        thread.start()
    except (OSError, RuntimeError):
        sock.close()
        return None

    def stop():
        closed.set()
        sock.close()
        thread.join(timeout=.5)
    cleanup.callback(stop)
    return port


def browse(pending, closed):
    """One Ezz getInfo per advertised game, limited to 16 in flight and 50/s."""
    active, servers = directory(closed)
    if not active or not servers:
        return active
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setblocking(False)
        outstanding = {}
        next_send = 0
        while (servers or outstanding) and not closed.is_set():
            now = time.monotonic()
            outstanding = {k: v for k, v in outstanding.items() if now - v[1] < 1}
            if servers and len(outstanding) < 16 and now >= next_send:
                host, port = servers.pop(0).split(':')
                target = (host, int(port))
                nonce = secrets.token_hex(12)
                next_send = now + .02
                try:
                    sock.sendto(PREFIX + b'getInfo ' + nonce.encode('ascii'), target)
                except OSError:
                    continue
                outstanding[target] = nonce, now
            if outstanding and select.select([sock], [], [], .02)[0]:
                try:
                    packet, source = sock.recvfrom(8192)
                except OSError:
                    continue
                if source in outstanding:
                    nonce, sent = outstanding[source]
                    info = status(packet, nonce, round(1000 * (time.monotonic()-sent)))
                    if info:
                        del outstanding[source]
                        pending.put((f'{source[0]}:{source[1]}', info))
        return active


@dataclass(frozen=True)
class Party:
    room_name: str
    mode: str
    mod: bool
    locked = False


def parties():
    host = net.endpoint('')
    if not host:
        raise ValueError('directory')
    rows = net.request(host, ROUTE).get('parties')
    if not isinstance(rows, list) or len(rows) > net.MAX_ROOMS:
        raise ValueError('parties')
    result = {}
    for row in rows:
        if (not isinstance(row, dict) or row.get('mode') not in MODES[1:] or type(row.get('modded')) is not bool
                or not isinstance(row.get('id'), str) or not re.fullmatch('[a-f0-9]{32}', row['id'])):
            continue
        try:
            name = room_name(row.get('name'))
        except ValueError:
            continue
        if name:
            result['pd:'+row['id']] = Party(name, row['mode'], row['modded'])
    return result


def resolve_party(key):
    selection('friend', key)
    host = ''
    for attempt in range(2):
        try:
            host = host or net.endpoint('')
            if not host:
                break
            data = net.request(host, ROUTE+'/join/'+key[3:])
        except net.DirectoryPause:
            raise ValueError(tr('BO3 · Limite de l’annuaire atteinte. Réessayez plus tard.')) from None
        except net.NETWORK_ERRORS as error:
            if host and str(error) == 'HTTP 404':
                raise ValueError(tr('BO3 · Salon indisponible. Actualisez la liste et réessayez.')) from None
            if not attempt:
                time.sleep(.4)
        else:
            try:
                return friend_code(data.get('code'))
            except ValueError:
                raise ValueError(tr('BO3 · L’annuaire a renvoyé une invitation invalide.')) from None
    raise ValueError(tr('Annuaire PartyDeck indisponible · Réessayez avec Actualiser.'))


def party_address(value):
    endpoint = address(value)
    if int(endpoint.rsplit(':', 1)[1]) < 1024:
        raise ValueError('BOIII port')
    return endpoint


def public_route(code):
    """Resolve only a selected group through Ezz, before starting Wine.

    The native Social list can stay offline even when the master knows the
    party. Never use a LAN hint, a master join token or an unverified endpoint.
    A non-public or unreachable party still gets BOIII's native NAT traversal.
    """
    identity = friend_code(code).encode('ascii')
    seen = set()
    for master in MASTERS:
        try:
            ip = socket.gethostbyname(master)
            address(ip + ':20810')
            if ip in seen:
                continue
            seen.add(ip)
            request_id = secrets.token_hex(8).encode('ascii')
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(1)
                sock.connect((ip, 20810))
                sock.send(PREFIX + b'friendLookup 1 ' + request_id + b' ' + identity)
                fields = sock.recv(1024).rstrip(b'\0').split()
            if (len(fields) != 6 or fields[:4] != [PREFIX + b'friendPresence', b'1', request_id, identity]
                    or not re.fullmatch(rb'[A-Za-z0-9_-]{8,64}', fields[4])):
                continue
            endpoint = party_address(fields[5].decode('ascii'))
            host, port = endpoint.split(':')
            info = party_info((host, int(port)))
            if (info and str(primary_id(info)) == code and info.get(b'gametype')
                    and info.get(b'sub_protocol', b'0') in (b'0', b'1')):
                return endpoint, PLAYMODES.get(info.get(b'playmode'), b'other').decode('ascii')
        except (OSError, ValueError):
            continue
    return None


def prepare_guest(cleanup, digest):
    """Resolve the selected party in the launcher before entering the Wine environment."""
    intent = request(digest)
    if intent and intent[0] == 'owner':
        from partydeck_bo3_dedicated import owner_file
        return owner_file(intent[1])
    if not intent or intent[0] != 'friend':
        return None
    key = intent[1]
    code = resolve_party(key)
    route = public_route(code)
    # A 0600 file in the launcher's temporary filesystem, exposed read-only
    # under a fixed path inside this seat's private /tmp. No code in argv/env.
    folder = cleanup.enter_context(tempfile.TemporaryDirectory(
        prefix='partydeck-bo3-', dir='/tmp' if os.name == 'posix' else None))
    fd, path = tempfile.mkstemp(dir=folder)
    with os.fdopen(fd, 'wb') as handle:
        handle.write('\n'.join((key, code, *(route or ()))).encode('ascii'))
    return Path(path)


def guest_invitation(key):
    """Only accept the handoff for this exact lobby. Never call HTTPS from Wine."""
    selection('friend', key)
    try:
        if GUEST_FILE.is_file() and not GUEST_FILE.is_symlink():
            with GUEST_FILE.open('rb') as handle:
                target, sep, data = handle.read(96).decode('ascii').partition('\n')
            if sep and target == key:
                code, *route = data.split('\n')
                if not route:
                    return friend_code(code), None
                if len(route) == 2 and route[1] in MODES[1:]:
                    return friend_code(code), (party_address(route[0]), route[1])
    except (OSError, ValueError):
        pass
    raise ValueError(tr('BO3 · Invitation absente du lancement. Sélectionnez à nouveau le salon.'))


def party_info(target):
    """Require the same open, unprotected BOIII frontend for both peers."""
    nonce = secrets.token_hex(12).encode('ascii')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(.75)
        sock.connect(target)
        sock.send(PREFIX + b'getInfo ' + nonce)
        packet = sock.recv(8192)
    info = info_response(packet, nonce)
    if (not info or info.get(b'protocol') != b'8' or info.get(b'dedicated') != b'0'
            or info.get(b'lobby') != b'party' or info.get(b'mapname') != b'core_frontend'
            or info.get(b'isPrivate') == b'1'
            or info.get(b'net_password_hash') not in (None, b'', b'0')):
        return None
    return info


def local_party(name):
    """Only our local BOIII instance supplies the Friend Code after opt-in."""
    info = party_info(('127.0.0.1', PORT))
    if not info:
        return None
    mode = PLAYMODES.get(info.get(b'playmode'), b'other').decode('ascii')
    modded = any(info.get(k) not in (None, b'', b'0', b'usermaps')
                 for k in (b'modName', b'modId', b'usermapId', b'workshop_id'))
    return dict(code=friend_code(str(primary_id(info))), mode=mode, name=name, modded=modded, shareOnJoin=True)


class Publisher:
    def __init__(self, name):
        self.name = name
        self.host = self.identity = ''
        self.current = None
        self.renew = self.next_put = 0
        self.missed = 0
        self.token = secrets.token_hex(32)
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.run, name='bo3-publish', daemon=True)

    def withdraw(self):
        if self.current:
            net.request(self.host, ROUTE, {'code':self.current['code']}, 'DELETE', self.token)
            self.current = None

    def tick(self):
        try:
            row = local_party(self.name)
        except (OSError, ValueError):
            self.missed += 1
            if self.missed < 3:
                return
            row = None
        else:
            self.missed = 0
        if not row or (self.identity and row['code'] != self.identity):
            self.withdraw()
            return
        self.identity = row['code']
        now = time.monotonic()
        if now < self.next_put or (row == self.current and now < self.renew):
            return
        try:
            self.host = self.host or net.endpoint('')
            if self.host and not self.stopped.is_set():
                net.request(self.host, ROUTE, row, 'PUT', self.token)
                self.current = row
                self.renew = now + 120
                self.next_put = now + 15
        except net.DirectoryPause as pause:
            self.next_put = now + pause.seconds
        except net.NETWORK_ERRORS:
            self.next_put = now + 60

    def run(self):
        try:
            while not self.stopped.is_set():
                try:
                    self.tick()
                except net.NETWORK_ERRORS:
                    self.stopped.wait(12)
                self.stopped.wait(4)
        finally:
            try:
                self.withdraw()
            except net.NETWORK_ERRORS:
                pass  # The entry expires even if the network was disconnected.

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=2)


def advertise(cleanup, digest):
    intent = request(digest)
    if not intent or not intent[0].startswith('host-'):
        return
    # BOIII uses the next free port if another game is already running.
    # Never publish a pre-existing game on the default port.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(('127.0.0.1', PORT))
    except OSError:
        raise ValueError(tr('BO3 · Fermez la partie en cours avant de publier un salon.'))
    publisher = Publisher(intent[1])
    publisher.thread.start()
    cleanup.callback(publisher.close)


class Browser:
    def __init__(self, path, names):
        self.path = path
        self.options = {'names': names, 'server': ''}
        self.favorites = self.saved()
        self.pending = queue.SimpleQueue()
        self.closed = threading.Event()
        self.active = self.busy = False
        self.available = False
        self.public = set()
        self.stats = {}
        self.last = float('-inf')
        self.rebuild()
        self.refresh()

    def saved(self):
        try:
            if not self.path.parent.is_symlink() and not self.path.is_symlink() and self.path.stat().st_size <= 1024:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if isinstance(data, list):
                    return list(dict.fromkeys(address(v) for v in data[:16]))
        except (OSError, ValueError, RecursionError):
            pass
        return []

    def toggle(self, endpoint):
        from partydeck_profiles import atomic_write
        endpoint = address(endpoint)
        values = self.saved()
        if self.path.parent.is_symlink() or values != self.favorites:
            raise ValueError(tr('Le profil a changé. Rouvrez PartyDeck Online.'))
        if endpoint in values:
            values.remove(endpoint)
        elif len(values) >= 16:
            raise ValueError(tr('BO3 · Vous pouvez garder 16 favoris.'))
        else:
            values.append(endpoint)
        atomic_write(self.path, json.dumps(values) + '\n')
        return values

    def rebuild(self):
        manual = self.options['server']
        groups = sorted(self.public, key=lambda k: (self.stats[k].room_name.casefold(), k))
        public = sorted(self.stats.keys() - self.public, key=lambda a: (-self.stats[a].players, self.stats[a].ms, a))
        self.addresses = list(dict.fromkeys(groups + self.favorites + ([manual] if manual else []) + public))

    def refresh(self):
        if self.closed.is_set() or self.busy or time.monotonic() - self.last < 5:
            return
        self.last = time.monotonic()
        self.busy = True
        self.updated = set()

        def groups():
            try:
                self.pending.put(('parties', parties()))
            except net.NETWORK_ERRORS:
                self.pending.put(('parties', None))

        def run():
            worker = threading.Thread(target=groups, daemon=True)
            worker.start()
            active = False
            try:
                active = browse(self.pending, self.closed)
            except OSError:
                pass
            finally:
                worker.join()
                self.pending.put((None, active))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        while not self.pending.empty():
            endpoint, result = self.pending.get()
            if endpoint == 'parties':
                self.available = result is not None
                for key in self.public:
                    self.stats.pop(key, None)
                self.public = set(result or {})
                self.stats.update(result or {})
                self.updated.update(self.public)
            elif endpoint is None:
                self.busy, self.active = False, result
                self.stats = {k: v for k, v in self.stats.items() if k in self.updated}
            else:
                self.stats[endpoint] = result
                self.updated.add(endpoint)
        self.rebuild()

    def message(self):
        if self.busy:
            return tr('Actualisation des serveurs…')
        if not self.available:
            return tr('Annuaire PartyDeck indisponible · Réessayez avec Actualiser.')
        if not self.active:
            return tr('Ezz indisponible · Le menu BOIII et les adresses enregistrées restent accessibles.')
        return tr('Ezz · Les joueurs affichés excluent les bots. BOIII gère les mods et les mots de passe.')
