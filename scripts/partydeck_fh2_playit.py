"""Link a self-managed playit agent from the controller, using playit's device flow."""
import json
import re
import secrets
import threading
import time

from partydeck_fh2_online import NETWORK_ERRORS, request
from partydeck_i18n import tr

AGENT_FILE = 'partydeck-playit.txt'
API = 'api.playit.gg'


def qr(url):
    """QR version 3-L, byte mode, one block, mask 0. Only for the fixed 34-byte link."""
    if not re.fullmatch(r'https://playit\.gg/claim/[0-9a-f]{10}', url):
        raise ValueError('claim URL')
    raw = url.encode('ascii')
    bits = '0100' + format(len(raw), '08b') + ''.join(format(v, '08b') for v in raw) + '0000'
    data = [int(bits[i:i+8], 2) for i in range(0, len(bits), 8)]
    data.extend([236, 17] * 10)
    data = data[:55]

    # The QR standard's 15 error correction codewords for this block size.
    def multiply(x, y):
        result = 0
        while y:
            if y & 1:
                result ^= x
            x = (x << 1) ^ (0x11d if x & 128 else 0)
            y >>= 1
        return result

    generator = [1]
    root = 1
    for _ in range(15):
        generator = [a ^ multiply(root, b) for a, b in zip(generator + [0], [0] + generator)]
        root = multiply(root, 2)
    block = data + [0] * 15
    for i in range(55):
        lead = block[i]
        for j, coefficient in enumerate(generator):
            block[i+j] ^= multiply(lead, coefficient)
    bits = iter(''.join(format(v, '08b') for v in data + block[-15:]) + '0000000')

    cells = [[None] * 29 for _ in range(29)]
    for i in range(29):
        cells[6][i] = cells[i][6] = i % 2 == 0
    for x, y, radius in ((3, 3, 4), (25, 3, 4), (3, 25, 4), (22, 22, 2)):
        for dy in range(-radius, radius+1):
            for dx in range(-radius, radius+1):
                if 0 <= x+dx < 29 and 0 <= y+dy < 29:
                    distance = max(abs(dx), abs(dy))
                    cells[y+dy][x+dx] = distance not in ((2, 4) if radius == 4 else (1,))
    first = [(8, y) for y in (0, 1, 2, 3, 4, 5, 7, 8)] + [(x, 8) for x in (7, 5, 4, 3, 2, 1, 0)]
    second = [(28-i, 8) for i in range(8)] + [(8, 22+i) for i in range(7)]
    for copy in (first, second):
        for i, (x, y) in enumerate(copy):
            cells[y][x] = bool(0x77c4 & (1 << i))
    cells[21][8] = True
    for i, right in enumerate(range(28, 0, -2)):
        if right <= 6:
            right -= 1
        for y in (range(29) if i % 2 else reversed(range(29))):
            for x in (right, right-1):
                if cells[y][x] is None:
                    cells[y][x] = (next(bits) == '1') ^ ((x+y) % 2 == 0)
    return cells


def valid_key(key):
    return isinstance(key, str) and re.fullmatch(r'[A-Za-z0-9._=-]{16,240}', key)


def save_agent(path, key):
    # No account data, agent key or device code in the profile, logs or directory.
    from partydeck_profiles import atomic_write
    if not valid_key(key) or path.resolve() != path:
        raise ValueError('agent')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic_write(path, json.dumps({'agent': key, 'id': secrets.token_hex(8)}), mode=0o600)


def agent_record(path):
    if not path.is_file() or path.resolve() != path or path.stat().st_size > 512:
        return None
    record = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(record, dict) or not valid_key(record.get('agent'))
            or not re.fullmatch('[a-f0-9]{16}', str(record.get('id', '')))):
        raise ValueError('agent')
    return record


def paired(path):
    try:
        return agent_record(path) is not None
    except (OSError, ValueError, RuntimeError):
        return False


def install_agent(path, prefix):
    """Give HC its own SecretName inside the current private J1 Wine view only."""
    from partydeck_profiles import atomic_write
    record = agent_record(path)
    if not record:
        return ''
    if not prefix.is_absolute() or prefix.resolve() != prefix:
        return ''
    for root in (prefix / 'pfx', prefix):
        users = root / 'drive_c/users'
        if not users.is_dir() or not users.resolve().is_relative_to(prefix):
            continue
        for name in ('steamuser', 'root'):
            user = users.resolve() / name
            if user.is_dir() and user.resolve() == user:
                target = user / 'AppData/Local/HorizonConnect' / AGENT_FILE
                if target.resolve() == target:
                    atomic_write(target, record['agent'], mode=0o600)
                    return record['id']
    return ''


class Pairing:
    """Network work runs off the UI thread. Only the active dialog can commit a link."""
    def __init__(self, path):
        self.path = path
        self.state = 'paired' if paired(path) else 'initial'
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.url = ''
        self.matrix = None
        self.result = None

    def start(self):
        if self.state == 'waiting':
            return
        self.state = 'waiting'
        self.code = secrets.token_hex(5)
        self.url = 'https://playit.gg/claim/' + self.code
        self.matrix = qr(self.url)
        self.ready.clear()
        threading.Thread(target=self.worker, daemon=True, name='fh2-link').start()

    def worker(self):
        try:
            self.result = self.exchange()
        except NETWORK_ERRORS:
            self.result = ('error', None)
        finally:
            self.ready.set()

    def exchange(self):
        setup = {'code': self.code, 'agent_type': 'self-managed', 'version': 'PartyDeck FH2'}
        deadline = time.monotonic() + 600
        accepted = False
        while not self.stop.is_set() and time.monotonic() < deadline:
            reply = (request(API, '/claim/exchange', {'code': self.code}) if accepted
                     else request(API, '/claim/setup', setup))
            data = reply.get('data')
            if data == 'UserRejected':
                return 'rejected', None
            if data == 'CodeExpired':
                break
            if reply.get('status') != 'success':
                return 'error', None
            if accepted:
                if isinstance(data, dict) and valid_key(data.get('secret_key')):
                    return 'linked', data['secret_key']
                return 'error', None
            if data == 'UserAccepted':
                accepted = True
                continue
            if data not in ('WaitingForUserVisit', 'WaitingForUser'):
                return 'error', None
            self.stop.wait(2)
        return 'expired', None

    def poll(self):
        if not self.ready.is_set():
            return
        self.ready.clear()
        self.url = self.code = ''
        self.matrix = None
        self.state, key = self.result
        self.result = None
        if key and not self.stop.is_set():
            try:
                save_agent(self.path, key)
            except (OSError, ValueError, RuntimeError):
                self.state = 'save-error'

    def message(self):
        return {
            'initial': tr('Associez ce PC une seule fois pour héberger. Les invités peuvent jouer sans compte.'),
            'waiting': tr('Scannez ce code, connectez-vous sur playit.gg et confirmez l’association de ce PC.'),
            'paired': tr('Association enregistrée sur ce PC. Réassociez uniquement pour changer de compte ou après révocation.'),
            'linked': tr('Association enregistrée. Vérifiez votre compte playit.gg. Sans serveur choisi, START/Options héberge par défaut.'),
            'expired': tr('Lien expiré. Générez un nouveau code.'),
            'rejected': tr('Association refusée sur playit.gg.'),
            'error': tr('Impossible de terminer l’association avec playit.gg. Réessayez.'),
            'save-error': tr('Impossible d’enregistrer l’association sur ce PC.'),
        }[self.state]
