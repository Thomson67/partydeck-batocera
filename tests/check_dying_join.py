"""Exercise the shipped Dying Light Wine helper with real, isolated UDP sockets."""
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'scripts'))
import partydeck_dying_light as dl

plugin = root/'plugins/DyingLight/lan-join.so'
with patch('partydeck_private_lan.verify_offline') as offline, patch.dict(os.environ, clear=True):
    assert not dl.join_workaround(root, root/'j2')
    os.environ['PARTYDECK_PRIVATE_LAN_IP'] = '192.168.247.11'
    assert not dl.join_workaround(root, root/'j1')
    assert not dl.join_workaround(root, root/'j2')
    offline.assert_not_called()
    for seat in (2, 3, 4):
        os.environ['PARTYDECK_PRIVATE_LAN_IP'] = f'192.168.247.1{seat}'
        assert dl.join_workaround(root, root/f'j{seat}') == plugin
    os.environ[dl.HOST_ENV] = '2'
    os.environ['PARTYDECK_PRIVATE_LAN_IP'] = '192.168.247.12'
    assert not dl.join_workaround(root, root/'j2')
    os.environ['PARTYDECK_PRIVATE_LAN_IP'] = '192.168.247.11'
    assert dl.join_workaround(root, root/'j1') == plugin
    os.environ[dl.HOST_ENV] = '5'
    assert not dl.join_workaround(root, root/'j1')
    os.environ[dl.HOST_ENV] = '2'
    os.environ['PARTYDECK_PRIVATE_LAN_IP'] = '192.168.247.14'
    offline.side_effect = RuntimeError('not isolated')
    assert not dl.join_workaround(root, root/'j4')

# All addresses exist inside a new network namespace only. No LAN or
# Internet connection, no iproute2 dependency and no host interface changes.
test = r"""
import errno, fcntl, os, socket, struct, select
from socket import AF_INET, SOCK_DGRAM
host = '192.168.247.1' + os.environ.get('PARTYDECK_DYING_HOST', '1')
def udp():
    sock = socket.socket(AF_INET, SOCK_DGRAM)
    sock.settimeout(.5)
    return sock

tx = udp()
for op, ip in [(0x8916, host), (0x891c, '255.255.255.255')]:
    fcntl.ioctl(tx, op, struct.pack('16sH2x4s16x', b'lo', AF_INET, socket.inet_aton(ip)))
fcntl.ioctl(tx, 0x8914, struct.pack('16sH22x', b'lo', 1))

def listen(ip, port):
    s = udp()
    s.bind((ip, port))
    return s

game, discover, discard = [listen(host, port) for port in (20101, 20111, 9)]
ip = os.environ.get('PARTYDECK_PRIVATE_LAN_IP')
guest = ip if ip and ip != host else ('192.168.247.12' if host.endswith('11') else '192.168.247.11')
fcntl.ioctl(tx, 0x8916, struct.pack('16sH2x4s16x', b'lo:1', AF_INET, socket.inet_aton(guest)))
other = listen('127.0.0.1', 9)
for name in ('sendmsg', 'sendto'):
    def send(ip, port, receiver):
        dest = (ip, port)
        if name == 'sendmsg':
            tx.sendmsg([b'a', b'b'], [], 0, dest)
        else:
            tx.sendto(b'ab', dest)
        payload, sender = receiver.recvfrom(4)
        assert payload == b'ab'
        receiver.sendto(b'reply', sender)
        assert tx.recvfrom(12) == (b'reply', receiver.getsockname())

    tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    if os.environ.get('EXPECT_HOST_ONLY') == '1':
        for address in ('255.255.255.255', '192.168.247.255'):
            send(address, 20111, discover)
    else:
        try:
            tx.sendto(b'other', ('255.255.255.255', 20111))
        except OSError as error:
            assert error.errno == errno.ENETUNREACH  # loopback without broadcast route
        assert not select.select([discover], [], [], 0)[0]
    send(host, 20111, discover)
    send(host, 20101, game)
    send('127.0.0.1', 9, other)
    if os.environ.get('PARTYDECK_PRIVATE_LAN_IP') == guest:
        send(host, 0, game)
        send(host, 9, game)
    else:
        send(host, 9, discard)

# Reproduce the actual game pair. Only the guest socket on 20101 should
# see the original Windows peer. A duplicate handle is the same UDP socket.
tx.close()
tx = listen(guest, 20101)
is_guest = os.environ.get('PARTYDECK_PRIVATE_LAN_IP') == guest
with tx.dup() as reader:
    for port in (20101, 9, 20111, 0, 20101) if is_guest else (9, 20101):
        tx.sendmsg([b'join'], [], 0, (host, port))
        receiver = discover if port == 20111 else (discard if port == 9 and not is_guest else game)
        data, address = receiver.recvfrom(4)
        assert data == b'join' and address == (guest, 20101)
        expected = 0 if is_guest and port in (0, 9) else port
        receiver.sendto(b'reply', address)
        assert reader.recvmsg(10)[::3] == (b'reply', (host, expected))
        receiver.sendto(b'other', address)
        assert tx.recvfrom(10) == (b'other', (host, expected))
        discover.sendto(b'list', address)
        assert tx.recvfrom(10) == (b'list', (host, 20111))
        with listen(guest, 0) as separate:
            game.sendto(b'other', separate.getsockname())
            assert separate.recvfrom(10) == (b'other', (host, 20101))
"""
for host, seat in ((1, 2), (1, 1), (1, 0), (2, 1), (2, 2), (3, 1), (4, 1)):
    ip = f'192.168.247.1{seat}' if seat else ''
    env = dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=ip, LD_PRELOAD=str(plugin))
    env.pop(dl.HOST_ENV, None)
    if host != 1:
        env[dl.HOST_ENV] = str(host)
    enabled = bool(seat and seat != host)
    for debug in (None, '0', '1'):
        if debug is None:
            env.pop('PARTYDECK_DYING_DEBUG', None)
        else:
            env['PARTYDECK_DYING_DEBUG'] = debug
        result = subprocess.run(['unshare', '-Urn', '--', sys.executable, '-c', test],
                                env=env, text=True, stderr=subprocess.PIPE)
        assert result.returncode == 0, result.stderr
        if debug != '1' or not enabled:
            assert not result.stderr, result.stderr
            continue
        assert result.stderr.count('20111 discovery') == 1, result.stderr
        assert result.stderr.count(f'20111 received from host (J{host})') == 1, result.stderr
        assert result.stderr.count(f'-> 20101 (J{host})') == 1, result.stderr
        assert result.stderr.count(f'-> 0 (J{host} reply)') == 1, result.stderr
for host, seat, count, auto, direct in ((1, 2, 2, 1, False), (1, 2, 3, 1, True), (1, 3, 4, 1, True),
                                        (1, 4, 4, 1, True), (4, 2, 4, 1, True), (1, 2, 4, 0, False),
                                        (1, 1, 4, 1, False), (1, 4, 3, 1, False)):
    env = dict(os.environ, PARTYDECK_PRIVATE_LAN_IP=f'192.168.247.1{seat}', LD_PRELOAD=str(plugin),
               PARTYDECK_DYING_HOST=str(host), PARTYDECK_DYING_AUTO_JOIN=str(auto),
               PARTYDECK_SESSION_PLAYERS=str(count), EXPECT_HOST_ONLY=str(int(direct)))
    subprocess.run(['unshare', '-Urn', '--', sys.executable, '-c', test], env=env, check=True)
print('Dying Light: guest-only LAN UDP port handling, discovery and replies verified.')
