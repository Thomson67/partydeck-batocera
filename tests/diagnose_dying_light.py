"""Manual PartyDeck Dying Light test. Run on Batocera while both games are open."""
from collections import Counter
import ctypes
import fcntl
import os
from pathlib import Path
import re
import socket
import struct
import time

BASE = Path('/userdata/system/windows-party')
PROC = Path('/proc')
PADS = Path('/sys/class/input')
J1, J2 = '192.168.247.11', '192.168.247.12'


def log_positions(active):
    """Mark current offsets. An old correction line says nothing about a new attempt."""
    candidates = {}
    files = list((BASE/'logs').glob('partydeck-*'))
    for path in files:
        if path.is_file():
            candidates[path] = 'PartyDeck'
    for ip, p in active.items():
        if ip not in (J1, J2):
            continue
        seat = 'J' + ip[-1]
        try:
            private = p/'root'
            env = (p/'environ').read_bytes().split(b'\0')
            for entry in env:
                if entry.startswith(b'PARTYDECK_PRIVATE_PLAYER=/'):
                    folder = Path(os.fsdecode(entry.split(b'=', 1)[1]))
                    if folder.parent.parent == BASE/'runtime' and folder.name == seat.lower():
                        candidates[folder/'logs/gamescope.log'] = 'PartyDeck'
            # Look only for this game's current log, including a Wine mount
            # that exists solely in the corresponding player's namespace.
            paths = list((private/'userdata/saves/windows').glob('*[Dd]ying*/out/logs/crash*.log'))
            for folder in ('Documents', 'My Documents'):
                paths.extend((private/'run/wine').glob(
                    '*/drive_c/users/*/'+folder+'/DyingLight/out/logs/crash*.log'))
            if paths:
                candidates[max(paths, key=lambda x: x.stat().st_mtime)] = seat
        except OSError:
            continue
    for path, label in candidates.items():
        try:
            stat = path.stat()
            yield path, label, stat.st_ino, stat.st_size
        except OSError:
            continue


def fresh_logs(positions):
    # Never print arbitrary client strings, user names or account IDs.
    for path, label, inode, offset in positions:
        try:
            with path.open('rb') as stream:
                stat = os.fstat(stream.fileno())
                if stat.st_ino != inode or stat.st_size <= offset:
                    continue
                stream.seek(max(offset, stat.st_size - 524288))
                data = stream.read(524288).replace(b'\0', b'').decode(errors='ignore')
        except OSError:
            continue
        if label == 'PartyDeck':
            for line in data.splitlines():
                match = re.search(r'PartyDeck Dying Light J[12] LAN: UDP \d+ '
                                  r'(?:discovery|direct to J1|(?:direct|received from host|-> 20101) '
                                  r'\(J[12]\)|-> 0 \(J[12] reply\))', line)
                if match:
                    print('Nouveau', match[0])
        else:
            codes = []
            for line in data.splitlines():
                if re.search('connect|network|join|session|matchmak|xinput|gamepad', line, re.I):
                    status = re.findall(r'\b(?:join|connect|disconnect|session|network|gamepad|xinput|'
                                        r'fail(?:ure|ed)?|timed? ?out|refused|denied|invalid|unreachable|'
                                        r'success|reject(?:ed)?|error|unavailable|0x[0-9a-f]{1,8})\b', line, re.I)
                    if status:
                        codes.append(' '.join(status[:6]))
            if codes:
                print(label, 'jeu', codes[-6:])


def udp_counts(p):
    rows = (p/'net/snmp').read_text().splitlines()
    result = Counter()
    for kind, keep in [('Udp:', ('InDatagrams', 'OutDatagrams', 'NoPorts', 'InErrors')),
                       ('Icmp:', ('InDestUnreachs', 'OutDestUnreachs'))]:
        pair = [s.split() for s in rows if s.startswith(kind)]
        if len(pair) == 2:
            result.update({k: int(v) for k, v in zip(*pair) if k in keep})
    return result


def endpoints(p):
    # A bound port alone cannot distinguish a loopback listener or a
    # connected UDP socket that only accepts replies from port 9.
    labels = {'0.0.0.0': '*', '127.0.0.1': 'lo', J1: 'J1', J2: 'J2'}
    def address(raw):
        host, port = raw.split(':')
        ip = socket.inet_ntoa(struct.pack('=I', int(host, 16)))
        return labels.get(ip, 'autre'), int(port, 16)
    result = []
    try:
        for row in (p/'net/udp').read_text().splitlines()[1:]:
            local, remote = row.split()[1:3]
            here, port = address(local)
            peer, target = address(remote)
            if port in (20101, 20111) or (peer in ('J1', 'J2') and target in (9, 20101, 20111)):
                result.append(f'{here}:{port}' + (f' -> {peer}:{target}' if target else ''))
    except OSError:
        return
    return tuple(sorted(result))


def games():
    for p in PROC.glob('[0-9]*'):
        try:
            if not (p/'comm').read_text().casefold().startswith('dyinglight'):
                continue
            maps = (p/'maps').read_text(errors='replace').lower()
            if not maps:
                continue
            ip = re.search(r'\b192\.168\.247\.1[12]\b', (p/'net/fib_trie').read_text())
            ip = ip[0] if ip else '?'
            ports = {int(l.split()[1][-4:], 16) for kind in ('udp', 'udp6')
                     for l in (p/'net'/kind).read_text().splitlines()[1:]}
            nodes = sorted(f.name for f in (p/'root/dev/input').glob('event*'))
            modules = sorted(set(re.findall(r'/(lan-join\.so|xinput\w*\.dll|dyinglightscepad\.asi)\b', maps)))
            print('PID', p.name, ip, 'UDP', sorted(ports), 'pads', nodes, 'modules', modules)
            yield ip, p
        except OSError:
            continue


def readers():
    for p in PROC.glob('[0-9]*'):
        try:
            name = (p/'comm').read_text().strip()
            if not name.lower().startswith(('wine', 'dyinglight', 'services', 'python', 'gamescope')):
                continue
            found = set()
            for fd in (p/'fd').iterdir():
                try:
                    node = os.readlink(fd)
                except OSError:
                    continue
                if re.fullmatch(r'/dev/input/(event|js)[0-9]+', node):
                    found.add(Path(node).name)
            if found:
                print(name, p.name, sorted(found))
        except OSError:
            continue


def pads():
    for path in PADS.glob('event[0-9]*'):
        try:
            d = path/'device'
            ids = [(d/'id'/k).read_text().strip() for k in ('vendor', 'product')]
            if ids not in (['054c', '0ce6'], ['054c', '0df2'], ['045e', '028e']):
                continue
            name = (d/'name').read_text().strip()
            if 'motion' in name.lower() or 'touch' in name.lower():
                continue
            f = open('/dev/input/'+path.name, 'rb', buffering=0)
            print(path.name, name)
            yield path.name, f
        except OSError:
            continue


def state(f):
    buttons = fcntl.ioctl(f, 0x80604518, bytes(96))
    y = struct.unpack_from('=i', fcntl.ioctl(f, 0x80184551, bytes(24)))[0]
    return (bool(buttons[38] & 1), y < 0, y > 0)  # South, D-pad up, down


def game_socket(p, ip):
    interface = {J1: 'br0', J2: 'eth0'}[ip]
    # Only this game's separate, offline network namespace. The socket remains
    # bound there when the diagnostic returns to its initial namespace.
    libc = ctypes.CDLL(None, use_errno=True)
    def enter(f):
        if libc.setns(f.fileno(), 0x40000000):
            raise OSError(ctypes.get_errno(), 'setns')
    with open(PROC/'self/ns/net', 'rb') as home, open(p/'ns/net', 'rb') as guest:
        if os.path.sameopenfile(home.fileno(), guest.fileno()):
            raise OSError('réseau principal exclu')
        enter(guest)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                addr = fcntl.ioctl(probe, 0x8915, struct.pack('256s', interface.encode()))[20:24]
                routes = (PROC/'self/net/route').read_text().splitlines()[1:]
                if socket.inet_ntoa(addr) != ip or any(r.split()[1] == '00000000' for r in routes):
                    raise OSError('LAN privé non confirmé')
            s = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0)
            # Linux delivers PACKET_OUTGOING to ETH_P_ALL taps only. Bind
            # to this one private interface and accept just peer IPv4/UDP.
            s.bind((interface, 0x0003))
            s.setblocking(False)
            return s
        finally:
            enter(home)


def route(header):
    # 20 bytes of IPv4 header + 4 bytes for UDP source/destination ports.
    if len(header) != 24 or header[0] != 0x45 or header[9] != 17 or header[6] & 31 or header[7]:
        return
    src, dst = socket.inet_ntoa(header[12:16]), socket.inet_ntoa(header[16:20])
    a, b = struct.unpack_from('!HH', header, 20)
    if src in (J1, J2) and dst in ('255.255.255.255', '192.168.247.255') and b == 20111:
        return f'J{src[-1]} découverte', False
    if {src, dst} != {J1, J2}:
        return
    return f'J{src[-1]}:{a} -> J{dst[-1]}:{b}', src == J2 and b in (0, 9, 20101) and a != 20111


def observe(links, devices, active):
    changes = {key: Counter() for key in devices}
    prev = {}
    sockets = {}
    next_check = 0
    packets = {ip: Counter() for ip in links}
    first = {}
    print("Prêt • J2 : actualiser la liste et rejoindre J1 maintenant (60 s maximum).", flush=True)
    start = time.monotonic()
    end = start + 60
    joining = False
    while time.monotonic() < end:
        stamp = time.monotonic()
        if stamp >= next_check:
            next_check = stamp + .2
            for ip in (J1, J2):
                info = endpoints(active[ip])
                if info is not None and sockets.get(ip) != info:
                    sockets[ip] = info
                    print(f'+{stamp-start:.2f}s J{ip[-1]} UDP IPv4', list(info), flush=True)
        for key, f in list(devices.items()):
            try:
                now = state(f)
            except OSError as error:
                print(key, error)
                devices.pop(key).close()
                continue
            for label, down, held in zip(('Croix', 'haut', 'bas'), now, prev.get(key, now)):
                if down and not held:
                    changes[key][label] += 1
            prev[key] = now
        for ip, link in links.items():
            for _ in range(128):
                try:
                    header, meta = link.recvfrom(24)
                except BlockingIOError:
                    break
                if meta[1] != 0x0800:
                    continue
                pair = route(header)
                if not pair:
                    continue
                label, request = pair
                packets[ip][label] += 1
                if (ip, label) not in first:
                    first[ip, label] = time.monotonic() - start
                if request and not joining:
                    joining = True
                    end = min(end, time.monotonic() + 12)
                    print('Envoi direct de J2 détecté, observation des réponses…', flush=True)
        time.sleep(.015)
    for ip, counts in packets.items():
        print('UDP vu par J' + ip[-1], [(label, n, f'+{first[ip, label]:.2f}s')
                                      for label, n in counts.items()][:24])
    for key, values in changes.items():
        print(key, dict(values) or 'aucune pression')


def main():
    active = dict(games())
    if not {J1, J2}.issubset(active):
        print('Ouvrir les deux instances de Dying Light sur le LAN privé puis relancer ce test.')
        return
    readers()
    devices = dict(pads())
    links = {}
    try:
        for ip in (J1, J2):
            try:
                links[ip] = game_socket(active[ip], ip)
            except OSError as error:
                print(ip, 'observation directe indisponible', error)
        positions = list(log_positions(active))
        before = {ip: udp_counts(active[ip]) for ip in (J1, J2)}
        observe(links, devices, active)
        for ip, counts in before.items():
            try:
                print(ip, 'UDP/ICMP', dict(udp_counts(active[ip]) - counts))
            except OSError:
                print(ip, 'jeu fermé')
        fresh_logs(positions)
    finally:
        for f in devices.values():
            f.close()
        for link in links.values():
            link.close()


if __name__ == '__main__':
    main()
