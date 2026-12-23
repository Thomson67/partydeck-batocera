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
import partydeck_bottles as bottles
import partydeck_bl2_session as willow
import partydeck_storage as storage
import partydeck_sm64coopdx as sm64
from partydeck_couch import l4d2_modes
import partydeck_element_td2 as td
from partydeck_story_coop import client_host

def idle():
    pass


def peers(stack, first=1, second=1, *, pairing='auto', game='sm64coopdx',
          detected=(None, None), extra=(False, False), **change):
    sockets = [stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) for _ in range(2)]
    for sock in sockets:
        sock.bind(('127.0.0.1', 0))
    target = sockets[0].getsockname()
    host = lan.DEFAULTS | dict(adapter=game, lan_pairing=pairing, lan_code=lan.new_code() if pairing == 'code' else '', play_mode='lan',
                               lan_players=str(first))
    guest = host | dict(lan_role='guest', lan_players=str(second)) | change
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(lan.pair, sock, profile, idle, 1.8, destination=target,
                               detected=number, extra_second=optional)
                   for sock, profile, number, optional in zip(sockets, (host, guest), detected, extra)]
        guest_link = futures[1].result()
        return [futures[0].result(), guest_link]


def wait(test):
    deadline = time.monotonic() + 3
    while not test():
        assert time.monotonic() < deadline
        time.sleep(.02)


for settings in (dict(lan_address='8.8.8.8'), dict(lan_address='127.0.0.1'), dict(lan_players=2), dict(lan_players='5'),
                 dict(lan_role='visitor'), dict(lan_pairing='unknown'), dict(lan_pairing='code', lan_code=''), dict(play_mode='online'), dict(lan_code='bad\nvalue\n'),
                 dict(lan_code='a'*12, adapter='fable3-coop', lan_players='2')):
    try:
        lan.validate(dict(lan_code='b'*12) | settings, launching=True)
        raise AssertionError(settings)
    except ValueError:
        pass

for count, change, error in ((3, {'game':'borderlands2'}, ValueError), (3, {'game':'dying-light','pairing':'code'}, ValueError), (1, dict(adapter='celestenet', pairing='code'), ValueError),
                             (1, dict(lan_code=lan.new_code(), pairing='code'), RuntimeError)):
    with ExitStack() as stack:
        try:
            peers(stack, 2, count, **change)
            raise AssertionError('invalid session accepted')
        except error:
            pass

# Both pairing methods must agree on the final split before creating namespaces.
for pairing in ('auto', 'code'):
    for game, counts, detected, extra, expected in (
        ('fh2', ('auto','auto'), (4,4), (False,False), (4,4)),
        ('fh2', ('2','1'), (2,1), (False,False), (2,1)),
        ('sm64coopdx', ('auto','auto'), (4,4), (False,False), (4,4)),
        ('sm64coopdx', ('auto','auto'), (1,3), (False,False), (1,3)),
        ('borderlands2', ('auto','auto'), (4,4), (False,False), (2,2)),
        ('borderlands2', ('auto','auto'), (4,1), (False,False), (3,1)),
        ('dying-light', ('auto','auto'), (2,3), (True,False), (1,3)),
        ('dying-light', ('auto','auto'), (3,2), (False,True), (3,1)),
        ('borderlands2', ('auto','3'), (4,3), (False,False), (1,3)),
        ('borderlands2', ('3','auto'), (3,4), (False,False), (3,1)),
        ('dont-starve-together', ('auto','auto'), (4,4), (False,False), (3,3)),
        ('nfsu2-lan', ('auto','auto'), (4,2), (False,False), (4,2)),
        ('fable3-coop', ('auto','auto'), (4,3), (False,False), (1,1)),
    ):
        with ExitStack() as stack:
            a, b = peers(stack, *counts, pairing=pairing, game=game, detected=detected, extra=extra)
            stack.callback(a.close)
            stack.callback(b.close)
            assert a.token == b.token and a.total == b.total == sum(expected)
            assert (len(a.slots), len(b.slots)) == expected and b.offset == expected[0]

assert {n for n in range(256) if lan.valid_request(n)} == {1,2,3,4,0x82,0x83,0x84,0xc2}
for bad in (None, True, 0, '1', 5):
    try:
        lan.seat_request(lan.DEFAULTS, bad, False)
        raise AssertionError(bad)
    except ValueError:
        pass

# GOTY uses the private lobby on both PCs even when the previous Split
# choices differ. The authenticated game signature still includes the effective
# feature flag so that an older, unprepared peer cannot join by mistake.
for pairing in ('auto', 'code', 'global'):
    for host_choice, guest_choice in ((True,False), (False,True), (False,False), (True,True)):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp)
            rom = root / 'Borderlands GOTY Enhanced.wsquashfs'
            code = lan.new_code() if pairing != 'auto' else ''
            raw, effective, sockets = [], [], []
            for role, choice in (('host',host_choice), ('guest',guest_choice)):
                data = profiles.defaults(rom)
                data.update(play_mode='lan', lan_role=role)
                if pairing == 'global':
                    lan.save_global_code(root/role, code.upper() if role == 'host' else code)
                    data.update(lan_pairing='auto' if role == 'guest' else 'code', lan_code=lan.new_code())
                else:
                    data.update(lan_pairing=pairing, lan_code=code)
                data[willow.GOTY].update(private_matchmaking=choice, host_player=2)
                profiles.save_profile(root/role, rom, data)
                saved = profiles.read_profile(root/role, rom)
                if pairing == 'global':
                    assert saved['lan_pairing'] == 'code' and saved['lan_code'] == code
                    assert profiles.stored_profile(root/role, rom)['lan_code'] == data['lan_code']
                raw.append(saved)
                effective.append(lan.settings(saved))
                sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                sock.bind(('127.0.0.1', 0))
                sockets.append(sock)
            assert lan.game_signature(raw[0]) == lan.game_signature(raw[1])
            for i, choice in enumerate((host_choice,guest_choice)):
                assert effective[i][willow.GOTY]['private_matchmaking'] is True
                assert effective[i][willow.GOTY]['host_player'] == 1
                split = lan.settings(raw[i] | dict(play_mode='split'))
                assert split[willow.GOTY]['private_matchmaking'] is choice
                assert split[willow.GOTY]['host_player'] == 2
            with ThreadPoolExecutor(2) as pool:
                results = [pool.submit(lan.pair, sock, profile, idle, 2, destination=sockets[0].getsockname(),
                                       detected=1) for sock, profile in zip(sockets, effective)]
                a,b = [result.result() for result in results]
            for link in (a,b):
                stack.callback(link.close)
                link.worker.start()
            assert a.total == b.total == 2 and a.token == b.token and b.offset == 1
            owner = lan.Signals(a, root/'host', willow.GOTY, 7777)
            guest = lan.Signals(b, root/'guest', willow.GOTY, 7777)
            stack.callback(guest.close)
            owner.path.parent.mkdir(exist_ok=True)
            server = auto.WillowHost(owner.path.parent, 7777, a.token, owner.address, willow.GOTY)
            stack.callback(server.close)
            server.gameplay.write_text('a'*32)
            with patch.object(auto, 'bl2_owns_port', return_value=True):
                server.poll()
            owner.poll()
            wait(lambda: b.remote.get('campaign') == 'a'*32)
            guest.poll()
            plan = dict(kind=willow.GOTY, index=1, host_player=1, token=b.token, port=7777,
                        host_address=owner.address, player=str(root/'guest'/'j2'))
            plan['host_marker'] = str(auto.marker(plan))
            assert willow.join_endpoint(plan) == ('192.168.247.11','a'*32)

# The manual option retains the original protocol. Auto never reuses a saved code.
with ExitStack() as stack:
    a, b = peers(stack, pairing='code')
    assert a.token == b.token
    a.close()
    b.close()

saved = dict(play_mode='lan', lan_players='1', lan_code=lan.new_code(), adapter='standard', rom='/local/Game.wine')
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
                         saved | dict(lan_players='5')]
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
                assert isinstance(result.exception(), ValueError if i == 5 else RuntimeError)

try:
    lan.choose_host({('192.168.1.3',42): b'a', ('192.168.1.4',42): b'b'}, idle)
    raise AssertionError('headless auto-join picked a host arbitrarily')
except RuntimeError as err:
    assert '192.168.1.3' in str(err) and '192.168.1.4' in str(err)
print('LAN: automatic selection, multiple hosts, seat limit, manual fallback and standard ROM matching passed.')

for first, second in ((a,b) for a in range(1,5) for b in range(1,5)):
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

# Exercise the eight diagnostic sockets using one UDP port and eight local IPs.
with ExitStack() as stack:
    endpoints = {}
    port = 0
    for i in range(8):
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind((f'127.0.0.{11+i}', port))
        port = sock.getsockname()[1]
        endpoints[i] = sock
    a, b = peers(stack, 4, 4, pairing='code', game='diagnostic')
    networks = []
    for link in (a, b):
        stack.callback(link.close)
        link.worker.start()
        network = private.PrivateLAN(8, link=link)
        network.address = lambda i: f'127.0.0.{11+i}'
        networks.append(network)
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(net.check_routes, {i:endpoints[i] for i in net.indices}, range(8), idle, port)
                   for net in networks]
        for future in futures:
            future.result(timeout=6)
    assert a.remote['verified'] and b.remote['verified']

assert lan.capacity(bo.BO1, 't5sp') == 4 and lan.capacity(bo.BO1, 't5mp') == 8
assert lan.capacity(bo.ADAPTER, 'plutonium-zm') == 8
assert lan.capacity('l4d2-goldberg','coop') == 4
modes, mutations = l4d2_modes(8)
assert 'versus' in modes and 'coop' not in modes and 'survival' not in modes
assert mutations and all(lan.capacity('l4d2-goldberg', mode) == 8 for mode in mutations)
for adapter, maximum in [('fable3-coop',2), ('borderlands2',4), ('nfsu2-lan',6), ('dont-starve-together',6),
                         ('sm64coopdx',8), ('element-td2',8), ('nfsmw-lan',8)]:
    lan.check_capacity(adapter, maximum)
    try:
        lan.check_capacity(adapter, maximum+1)
        raise AssertionError(adapter)
    except ValueError:
        pass

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    rom = root / 'Super Mario 64 Coop Deluxe.wsquashfs'
    data = profiles.defaults(rom)
    data.update(play_mode='lan', lan_role='guest', lan_players='4')
    data['sm64coopdx']['names'][0] = 'Joueur5'
    profiles.save_profile(root, rom, data)
    data = profiles.read_profile(root, rom)
    options = data['sm64coopdx']
    assert options['names'][0] == 'Joueur5' and len(set(options['names'])) == len(options['characters']) == 8
    options['names'][7] = 'Luigi8'
    template = (Path(__file__).resolve().parents[1]/'templates/sm64coopdx-common.txt').read_text()
    assert 'Luigi8' in sm64.configured_template(template, options, 7, 960, 540)
    folder = root / 'runtime' / ('a'*16)
    seats = [folder / f'j{n}' for n in range(1,9)]
    for slot in seats:
        slot.mkdir(parents=True)
    assert list(storage.players(root)) == seats
    assert len({bottles.location(slot, root/'bottles') for slot in seats}) == 8
    try:
        bottles.location(folder/'j9', root/'bottles')
        raise AssertionError('unexpected bottle J9')
    except ValueError:
        pass
    with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='8', PARTYDECK_SESSION_TOKEN='a'*32):
        assert auto.context(seats[-1])['count'] == 8

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    rom = root / 'Game.pc'
    legacy = {key:value for key,value in profiles.defaults(rom).items() if key not in lan.DEFAULTS}
    legacy.update(gpu='system', players='4', split='vertical')
    profiles.atomic_write(profiles.profile_path(root, rom), json.dumps(legacy))
    profile = profiles.read_profile(root, rom)
    assert 'gpu' not in profile and profile['play_mode'] == 'split' and profile['lan_players'] == 'auto'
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

        addresses = [f'192.168.247.{11+i}' for i in range(8)]
        people = [td.lan_settings(root/f'j{i+1}', settings, [peer for peer in addresses if peer != address])
                  for i, address in enumerate(addresses)]
        for i, person in enumerate(people):
            invites = set(person[td.SEND_INVITE].splitlines())
            assert len(invites) == 7
            for j, other in enumerate(people):
                assert any(ident in other['configs.user.ini'] for ident in invites) == (i != j)

assert client_host(2) == '127.0.0.2' and client_host(2, linked=True) == '192.168.247.202'
plan = dict(kind='sm64coopdx', host_player=1,index=1,lan_host='192.168.247.11',port=7777)
assert auto.game_arguments(plan) == ['--client','192.168.247.11','7777']
with patch.object(auto, 'source_ready', return_value=True) as ready:
    assert auto.wait_host(plan | dict(kind='l4d2',port=27015)) == plan['lan_host']
    ready.assert_called_once_with(27015, address=plan['lan_host'])
print('Two-PC LAN: sixteen layouts, pairing, Ethernet frames, replay rejection, match and ready signals passed.')
