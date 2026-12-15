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


def logs():
    items = list((BASE/'logs').glob('partydeck-*'))
    if not items:
        return
    sources = [max(items, key=lambda p: p.stat().st_mtime)]
    sources += list((BASE/'runtime').glob('*/j[12]/logs/gamescope.log'))
    for path in sources:
        if path.stat().st_mtime + 90 < sources[0].stat().st_mtime:
            continue
        with path.open('rb') as stream:
            stream.seek(max(0, path.stat().st_size - 524288))
            lines = [line.decode(errors='replace').strip() for line in stream
                     if b'PartyDeck Dying Light J' in line and (b' UDP ' in line or b'join fix' in line)]
        for line in lines[-5:]:
            print(line[:150])


def udp_counts(p):
    rows = [s.split() for s in (p/'net/snmp').read_text().splitlines() if s.startswith('Udp:')]
    return Counter({k: int(v) for k, v in zip(*rows) if k in ('InDatagrams', 'OutDatagrams', 'NoPorts', 'InErrors')})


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


def guest_socket(p):
    # Only J2's separate, offline network namespace. The socket remains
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
                addr = fcntl.ioctl(probe, 0x8915, struct.pack('256s', b'eth0'))[20:24]
                routes = (PROC/'self/net/route').read_text().splitlines()[1:]
                if socket.inet_ntoa(addr) != J2 or any(r.split()[1] == '00000000' for r in routes):
                    raise OSError('LAN privé J2 non confirmé')
            s = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0)
            s.bind(('eth0', 0x0800))
            s.setblocking(False)
            return s
        finally:
            enter(home)


def route(header):
    # 20 bytes of IPv4 header + 4 bytes for UDP source/destination ports.
    if len(header) != 24 or header[0] != 0x45 or header[9] != 17 or header[6] & 31 or header[7]:
        return
    src, dst = socket.inet_ntoa(header[12:16]), socket.inet_ntoa(header[16:20])
    if {src, dst} != {J1, J2}:
        return
    a, b = struct.unpack_from('!HH', header, 20)
    return f'J{src[-1]}:{a} -> J{dst[-1]}:{b}'


def main():
    active = dict(games())
    readers()
    devices = dict(pads())
    before = {ip: udp_counts(p) for ip, p in active.items() if ip in (J1, J2)}
    link = None
    if J2 in active:
        try:
            link = guest_socket(active[J2])
        except OSError as error:
            print('Ports en direct indisponibles', error)
    if not active and not devices:
        print('Aucune instance ni manette reconnue')
        logs()
        return
    changes = {key: Counter() for key in devices}
    prev = {}
    packets = Counter()
    print('20 s • J2 : haut, bas, Croix puis tenter de rejoindre J1', flush=True)
    end = time.monotonic() + 20
    while time.monotonic() < end:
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
        if link:
            for _ in range(128):
                try:
                    pair = route(link.recv(24))
                except BlockingIOError:
                    break
                if pair:
                    packets[pair] += 1
        time.sleep(.015)
    for f in devices.values():
        f.close()
    if link:
        link.close()
        print('UDP entre joueurs', packets.most_common(10))
    for key, values in changes.items():
        print(key, dict(values) or 'aucune pression')
    for ip, counts in before.items():
        try:
            print(ip, 'UDP', dict(udp_counts(active[ip]) - counts))
        except OSError:
            print(ip, 'jeu fermé')
    logs()


if __name__ == '__main__':
    main()
