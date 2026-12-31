"""BOIII 3.1.0 browser. Only Ezz's public T7 listings supply server metadata."""
from dataclasses import dataclass
from ipaddress import IPv4Address
import json
import os
import queue
import re
import secrets
import select
import socket
import struct
import threading
import time
import unicodedata

from partydeck_i18n import tr

REQUEST = 'PARTYDECK_BO3_ONLINE'
MASTERS = ('master.ezz.lol', 'm.ezz.lol')
PREFIX = b'\xff' * 4
LIST = PREFIX + b'getservers T7 8 full empty'
MODES = ('all', 'mp', 'zm', 'cp', 'other')
NATIVE = ('menu', 'mp', 'zm', 'cp', 'quick')
MAX_LISTINGS = 512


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


def request(digest):
    key, _, intent = os.environ.get(REQUEST, '').partition('/')
    if key != digest:
        return None
    action, sep, endpoint = intent.partition('/')
    if sep and action in ('connect', 'locked'):
        return action, address(endpoint)
    if sep and action in NATIVE and not endpoint:
        return action, ''
    raise ValueError(tr('BO3 · Sélection Online invalide.'))


def ui_script(template, intent):
    action, endpoint = intent
    if action in ('connect', 'locked'):
        endpoint = address(endpoint)
    elif action not in NATIVE or endpoint:
        raise ValueError(tr('BO3 · Sélection Online invalide.'))
    # No server-provided strings, names or passwords in the Lua source.
    header = f'local action, endpoint, launch = "{action}", "{endpoint}", "{secrets.token_hex(12)}"\n'
    return header.encode('ascii') + template.read_bytes()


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


def clean(text):
    text = re.sub(r'\^[0-9:;<>]', '', text)
    return ' '.join(''.join(c for c in text if unicodedata.category(c)[0] != 'C').split())[:80]


def status(packet, challenge, ms):
    head = PREFIX + b'infoResponse'
    if packet[:len(head)].lower() != head.lower() or packet[len(head):len(head)+1] not in (b'\n', b' '):
        return None
    words = packet[len(head)+1:].rstrip(b'\0\n').decode('utf-8', 'replace').removeprefix('\\').split('\\')
    info = dict(zip(words[::2], words[1::2]))
    if (info.get('challenge') != challenge or info.get('gamename') != 'T7'
            or info.get('protocol') != '8' or info.get('sub_protocol', '0') not in ('0', '1')):
        return None
    try:
        clients, bots, limit = int(info['clients']), int(info.get('bots', '0')), int(info['sv_maxclients'])
    except (ValueError, KeyError):
        return None
    if not (0 <= bots <= clients <= limit <= 255 and limit):
        return None
    mode = {'0': 'zm', '1': 'mp', '2': 'cp'}.get(info.get('playmode'), 'other')
    mod = next((clean(info[k]) for k in ('modName', 'modId', 'usermapId', 'workshop_id')
                if info.get(k) not in (None, '', '0')), '')
    kind = clean(info.get('gametype', ''))
    if info.get('hc') == '1':
        kind += ' HC'
    return Status(clean(info.get('hostname', '')), mode, clean(info.get('mapname', '')),
                  kind, mod, info.get('isPrivate') == '1', clients-bots, bots, limit, ms)


def directory(closed):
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
        deadline = time.monotonic() + 2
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


class Browser:
    def __init__(self, path, names):
        self.path = path
        self.options = {'names': names, 'server': ''}
        self.favorites = self.saved()
        self.pending = queue.SimpleQueue()
        self.closed = threading.Event()
        self.active = self.busy = False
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
        public = sorted(self.stats, key=lambda a: (-self.stats[a].players, self.stats[a].ms, a))
        self.addresses = list(dict.fromkeys(self.favorites + ([manual] if manual else []) + public))

    def refresh(self):
        if self.closed.is_set() or self.busy or time.monotonic() - self.last < 5:
            return
        self.last = time.monotonic()
        self.busy = True
        self.updated = set()

        def run():
            active = False
            try:
                active = browse(self.pending, self.closed)
            except OSError:
                pass
            finally:
                self.pending.put((None, active))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        while not self.pending.empty():
            endpoint, result = self.pending.get()
            if endpoint is None:
                self.busy, self.active = False, result
                self.stats = {k: v for k, v in self.stats.items() if k in self.updated}
            else:
                self.stats[endpoint] = result
                self.updated.add(endpoint)
        self.rebuild()

    def message(self):
        if self.busy:
            return tr('Actualisation des serveurs…')
        if not self.active:
            return tr('Ezz indisponible · Le menu BOIII et les adresses enregistrées restent accessibles.')
        return tr('Ezz · Les joueurs affichés excluent les bots. BOIII gère les mods et les mots de passe.')
