"""Two real UDP peers with datagram socket pairs standing in for kernel TAPs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import json
import os
import socket
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_lan as lan
import partydeck_private_lan as private
import partydeck_bo2 as bo
import partydeck_autoconnect as auto
import partydeck_profiles as profiles
import partydeck_element_td2 as td
from partydeck_story_coop import client_host

def idle():
    pass


def peers(stack, first=1, second=1, *, pairing='auto', **change):
    sockets = [stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) for _ in range(2)]
    for sock in sockets:
        sock.bind(('127.0.0.1', 0))
    target = sockets[0].getsockname()
    host = lan.DEFAULTS | dict(adapter='sm64coopdx', lan_pairing=pairing, lan_code=lan.new_code() if pairing == 'code' else '', play_mode='lan',
                               lan_players=str(first))
    guest = host | dict(lan_role='guest', lan_players=str(second)) | change
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(lan.pair, sock, profile, idle, 1.8, destination=target)
                   for sock, profile in zip(sockets, (host, guest))]
        guest_link = futures[1].result()
        return [futures[0].result(), guest_link]


def wait(test):
    deadline = time.monotonic() + 3
    while not test():
        assert time.monotonic() < deadline
        time.sleep(.02)


for settings in (dict(lan_address='8.8.8.8'), dict(lan_address='127.0.0.1'), dict(lan_players=2),
                 dict(lan_role='visitor'), dict(lan_pairing='unknown'), dict(lan_pairing='code', lan_code=''), dict(play_mode='online'), dict(lan_code='bad\nvalue\n'),
                 dict(lan_code='a'*12, adapter='fable3-coop', lan_players='2')):
    try:
        lan.validate(dict(lan_code='b'*12) | settings, launching=True)
        raise AssertionError(settings)
    except ValueError:
        pass

for count, change, error in ((3, {}, ValueError), (1, dict(adapter='celestenet', pairing='code'), ValueError),
                             (1, dict(lan_code=lan.new_code(), pairing='code'), RuntimeError)):
    with ExitStack() as stack:
        try:
            peers(stack, 2, count, **change)
            raise AssertionError('invalid session accepted')
        except error:
            pass

# The manual option retains the original protocol. Auto never reuses a saved code.
with ExitStack() as stack:
    a, b = peers(stack, pairing='code')
    assert a.token == b.token
    a.close()
    b.close()

saved = dict(play_mode='lan', lan_code=lan.new_code(), adapter='standard', rom='/local/Game.wine')
lan.validate(saved, launching=True)
assert saved['lan_pairing'] == 'auto'
assert lan.game_signature(saved) == lan.game_signature(saved | dict(rom='/nas/game.wsquashfs'))
assert lan.game_signature(saved) != lan.game_signature(saved | dict(rom='/local/Other.pc'))
assert lan.game_signature(saved | dict(lan_pairing='code')) == lan.game_signature(
    saved | dict(lan_pairing='code', rom='/nas/Custom name.pc'))
assert lan.offer_key(b's'*32, ('127.0.0.1', 42), b'x') != lan.offer_key(b's'*32, ('127.0.0.1', 43), b'x')

# The CI environment has no physical LAN. Fan out only broadcast discovery
# packets to real UDP hosts on separate loopback addresses, using one port.
class GuestSocket(socket.socket):
    def sendto(self, packet, address):
        assert saved['lan_code'].encode() not in packet
        if address[0] == '255.255.255.255':
            assert packet.startswith(lan.DISCOVERY + b'?') and len(packet) == 38
            assert b'Game' not in packet and b'/local' not in packet
            for host in hosts:
                super().sendto(packet, host.getsockname())
            return len(packet)
        assert address == hosts[1].getsockname()
        return super().sendto(packet, address)


with ExitStack() as stack:
    hosts = [stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) for _ in range(6)]
    for i, host in enumerate(hosts, 1):
        host.bind((f'127.0.0.{i}', hosts[0].getsockname()[1]))
    guest = stack.enter_context(GuestSocket(socket.AF_INET, socket.SOCK_DGRAM))
    guest.bind(('127.0.0.9', 0))
    target = ('255.255.255.255', hosts[0].getsockname()[1])
    choices = []

    def choose(ips):
        choices.append(ips)
        return 1

    def controls():
        pass

    controls.choose_host = choose
    profiles_to_offer = [saved, saved | dict(lan_players='2'), saved | dict(adapter='diagnostic'),
                         saved | dict(rom='/nas/Other.wine'), saved | dict(lan_pairing='code'),
                         saved | dict(lan_players='3')]
    with ThreadPoolExecutor(len(hosts)) as pool:
        servers = [pool.submit(lan.pair, sock, profile, idle, 2.5, destination=target)
                   for sock, profile in zip(hosts, profiles_to_offer)]
        client = lan.pair(guest, saved | dict(lan_role='guest', lan_players='2', lan_code='',
                                            rom='/nas/game.wsquashfs'), controls, 2.5, destination=target)
        server = servers[1].result()
        assert choices == [['127.0.0.1','127.0.0.2']]
        assert client.token == server.token and client.offset == 2 and client.total == 4
        client.close()
        server.close()
        for i, result in enumerate(servers):
            if i != 1:
                assert isinstance(result.exception(), RuntimeError)

try:
    lan.choose_host({('192.168.1.3',42): b'a', ('192.168.1.4',42): b'b'}, idle)
    raise AssertionError('headless auto-join picked a host arbitrarily')
except RuntimeError as err:
    assert '192.168.1.3' in str(err) and '192.168.1.4' in str(err)
print('LAN: automatic selection, multiple hosts, seat limit, manual fallback and standard ROM matching passed.')

for first, second in ((1,1), (2,1), (1,2), (2,2), (3,1), (1,3)):
    with ExitStack() as stack:
        a, b = peers(stack, first, second)
        assert a.total == b.total == first + second and a.token == b.token
        assert list(a.slots) + list(b.slots) == list(range(a.total))
        assert a.tx == b.rx and a.rx == b.tx and a.rx != a.tx
        for link in (a, b):
            stack.callback(link.close)
            network = private.PrivateLAN(link.total, link=link)
            assert network.address(link.offset) == f'192.168.247.{11 + link.offset}'
            assert network.indices == link.slots
            try:
                network.prefix(first if link.host else 0)
                raise AssertionError('remote namespace permitted')
            except ValueError:
                pass
        tapped = []
        for link in (a, b):
            device, game = socket.socketpair(type=socket.SOCK_DGRAM)
            link.tap = device.detach()
            game.settimeout(3)
            tapped.append(stack.enter_context(game))
            link.worker.start()
        a.publish(launch=True)
        b.publish(ready=True)
        assert b.wait('launch', idle, timeout=3) and a.wait('ready', idle, timeout=3)
        for i, frame in enumerate((b'\xff'*6 + os.urandom(6) + b'\x08\x06' + os.urandom(28),
                                   os.urandom(12) + b'\x08\x00' + os.urandom(1360))):
            tapped[i].send(frame)
            assert tapped[1-i].recv(2048) == frame
        wait(lambda: a.sent == a.received == b.sent == b.received == 1)
        # Invalid tags, reflected packets and duplicate datagrams are ignored.
        good = lan.tagged(a.tx, lan.MAGIC + b'S' + (100).to_bytes(8, 'big') + b'{"value":5}')
        b.receive(good[:-1] + bytes([good[-1]^1]))
        assert 'value' not in b.remote
        a.receive(good)
        assert 'value' not in a.remote
        b.receive(good)
        assert b.remote['value'] == 5
        b.remote.clear()
        b.receive(good)
        assert not b.remote

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    rom = root / 'Game.pc'
    legacy = {key:value for key,value in profiles.defaults(rom).items() if key not in lan.DEFAULTS}
    legacy.update(gpu='system', players='4', split='vertical')
    profiles.atomic_write(profiles.profile_path(root, rom), json.dumps(legacy))
    profile = profiles.read_profile(root, rom)
    assert 'gpu' not in profile and profile['play_mode'] == 'split' and profile['lan_players'] == '1'
    assert profile['players'] == '4' and profile['split'] == 'vertical'
    with ExitStack() as stack:
        a, b = peers(stack)
        for link in (a,b):
            stack.callback(link.close)
            link.worker.start()
        host_marker, guest_marker = root/'host', root/'guest'
        host = lan.Signals(a, root/'a', 'd2rloader', marker=host_marker)
        guest = lan.Signals(b, root/'b', 'd2rloader', marker=guest_marker)
        for ready in (True,False,True):
            if ready:
                host_marker.touch()
            else:
                host_marker.unlink()
            host.poll()
            wait(lambda: b.remote.get('ready') is ready)
            guest.poll()
            assert guest_marker.exists() is ready
        host = lan.Signals(a, root/'a', 'borderlands-goty', port=7777)
        guest = lan.Signals(b, root/'b', 'borderlands-goty', port=7777)
        imported = dict(token=a.token,ready=True,campaign='f'*32,address='192.168.247.11',port=7777)
        profiles.atomic_write(host.path, json.dumps(imported | {'address':'other', 'port':42, 'path':'private'}))
        host.poll()
        wait(lambda: b.remote.get('campaign') == 'f'*32)
        guest.poll()
        assert json.loads(guest.path.read_text()) == imported
        guest.close()
        assert not guest.path.exists()
        # T6 restart, acknowledgement and a second map without replaying the old join.
        host = bo.AutoJoin([root/'j1'], a.token, 'plutonium-zm', ':0', 0)
        guest = bo.AutoJoin([root/'j2'], a.token, 'plutonium-zm', ':0', 0)
        host.use_link(a)
        guest.use_link(b)
        assert guest.host is None and guest.guests == [root/'j2']
        with patch.object(bo, 'join_window', return_value=True) as join:
            for n in (1, 2):
                start = n * 100
                host.observe_host(bo.GAME_INITIALIZATION, start)
                host.sync_match(start)
                wait(lambda: b.remote.get('match') == n)
                guest.poll(start)
                guest.poll(start + 3)
                assert join.call_count == n
                host.connected.add('j2')
                host.sync_match(start + 4)
                wait(lambda: 'j2' in b.remote.get('joined', []))
                guest.poll(start + 25)
                assert join.call_count == n
                host.observe_host(b'SV_Shutdown:', start + 26)
                host.sync_match(start + 26)
                wait(lambda: b.remote.get('match') == 0)
                guest.poll(start + 27)
                assert guest.host_ready is None

    with patch.dict(os.environ, PARTYDECK_TWO_PC='1'):
        settings = root / 'settings'
        settings.mkdir()
        (settings/'configs.main.ini').touch()
        generated = []
        for i, seed in enumerate(('76561197960265799', '76561197960265999')):
            (settings/'configs.user.ini').write_text('[user::general]\naccount_steamid=' + seed)
            generated.append(td.lan_settings(root/str(i)/f'j{i+1}', settings, [f'192.168.247.{12-i}']))
        for i in range(2):
            assert generated[i][td.SEND_INVITE].strip() in generated[1-i]['configs.user.ini']

assert client_host(2) == '127.0.0.2' and client_host(2, linked=True) == '192.168.247.202'
plan = dict(kind='sm64coopdx', host_player=1,index=1,lan_host='192.168.247.11',port=7777)
assert auto.game_arguments(plan) == ['--client','192.168.247.11','7777']
with patch.object(auto, 'source_ready', return_value=True) as ready:
    assert auto.wait_host(plan | dict(kind='l4d2',port=27015)) == plan['lan_host']
    ready.assert_called_once_with(27015, address=plan['lan_host'])
print('Two-PC LAN: six layouts, pairing, Ethernet frames, replay rejection, match and ready signals passed.')
