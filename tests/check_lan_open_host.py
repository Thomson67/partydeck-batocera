"""Start P1 first, then pair real UDP guests. Datagram pairs stand in for TAPs."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_lan as lan
import partydeck_private_lan as private
import partydeck_bo2 as bo
import partydeck_d2rloader as d2r
from partydeck_hkmultiplayer import lan_room
from partydeck_bl2_session import join_endpoint, GOTY


def wait(condition):
    until = time.monotonic() + 4
    while not condition():
        assert time.monotonic() < until
        time.sleep(.02)


def udp(ip='127.0.0.1', port=0):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((ip, port))
    return sock


def attach(link):
    device, game = socket.socketpair(type=socket.SOCK_DGRAM)
    device.setblocking(False)
    link.tap = device.detach()
    game.settimeout(3)
    return game


def address(index):
    return f'127.0.0.{11+index}'


def listen(profile, count, stack):
    owner = lan.OpenHost(profile, count)
    assert len(owner.slots) == count and owner.offset == 0
    assert owner.profile['lan_players'] == str(count) and profile['lan_players'] == 'auto'
    bridge = private.PrivateLAN(owner.total, link=owner)
    bridge.address = address
    bridge.probe = stack.enter_context(udp(address(0)))
    bridge.check_routes = partial(bridge.check_routes, port=bridge.probe.getsockname()[1])
    game = stack.enter_context(attach(owner))
    # Restrict both discovery and session sockets to this test's loopback addresses.
    with udp() as available:
        target = available.getsockname()
    stack.enter_context(patch.object(lan, 'session_socket', side_effect=lambda host: udp(*target)))
    stack.enter_context(patch.object(lan, 'local_address', side_effect=lambda ip: ip == '127.0.0.1'))
    owner.start(bridge)
    stack.callback(owner.close)
    return owner, bridge, target, game


def idle():
    pass


def synchronized_game(adapter, pairing, seats):
    """Keep the original host side alive across two separate guest launches."""
    profile = lan.DEFAULTS | dict(adapter=adapter, play_mode='lan', lan_pairing=pairing,
                                  lan_code=lan.new_code() if pairing == 'code' else '')
    guest = profile | {'lan_role': 'guest'}
    with ExitStack() as stack, ThreadPoolExecutor(2) as pool:
        host_sock = stack.enter_context(udp())
        target = host_sock.getsockname()
        stack.enter_context(patch.object(lan, 'session_socket', side_effect=lambda host: udp(*target)))
        stack.enter_context(patch.object(lan, 'local_address', side_effect=lambda ip: ip.startswith('127.')))
        pending = pool.submit(lan.pair, host_sock, profile, idle, 4, destination=target, detected=seats)
        tokens = set()
        for attempt in range(3):
            with ExitStack() as client:
                sock = client.enter_context(udp())
                peer = lan.pair(sock, guest, idle, 4, destination=target, detected=seats)
                client.callback(peer.close)
                assert peer.token not in tokens and peer.slots == range(seats, 2 * seats)
                tokens.add(peer.token)
                remote = client.enter_context(attach(peer))
                peer.publish(paired=True)
                peer.worker.start()
                if attempt == 0:
                    first = pending.result()
                    stack.callback(first.close)
                    assert first.token == peer.token
                    local = stack.enter_context(attach(first))
                    bridge = private.PrivateLAN(first.total, link=first)
                    bridge.address = address
                    bridge.probe = stack.enter_context(udp(address(0)))
                    port = bridge.probe.getsockname()[1]
                    bridge.check_routes = partial(bridge.check_routes, port=port)
                    if adapter == 'black-ops-1':
                        first.publish(mode='t5sp')
                        first.game_udp = lan.GameUDP('192.168.247.11', 1111, {'192.168.247.12': 'j2'})
                    if adapter == 'hollowknight-hkmultiplayer':
                        room = lan_room(first)
                    if adapter == d2r.ADAPTER:
                        first.publish(d2r_wide=False)
                    first.publish(paired=True)
                    first.worker.start()
                    first.wait('paired', idle, timeout=3)
                    verified = pool.submit(bridge.verify_link, idle)
                peer.wait('paired', idle, timeout=3)
                lan.check_return_seats(peer)
                if adapter == 'hollowknight-hkmultiplayer':
                    assert lan_room(peer) == room
                if adapter == 'black-ops-1':
                    assert peer.remote['mode'] == 't5sp'
                if adapter == d2r.ADAPTER:
                    # The guest changes its layout after the first launch.
                    peer.publish(d2r_wide=not attempt)
                other = private.PrivateLAN(peer.total, link=peer)
                other.address = address
                probe = client.enter_context(udp(address(seats), port))
                other.check_routes({seats: probe}, (seats, 0), idle, port)
                if adapter == d2r.ADAPTER:
                    chosen = d2r.lan_runtime(not attempt, hosting=False, peer=peer.remote)
                    assert chosen == d2r.D2R_WIDE_RUNTIME
                peer.publish(launch=True)
                if not attempt:
                    verified.result(timeout=3)
                    assert bridge.probe.fileno() >= 0
                    first.publish(launch=True)
                    owner = lan.OpenHost(profile, seats, initial=first)
                    if adapter == d2r.ADAPTER:
                        owner.setup['d2r_runtime'] = d2r.lan_runtime(False, hosting=True, peer=first.remote)
                        assert owner.setup['d2r_runtime'] == chosen
                    bridge.link = owner
                    owner.start(bridge)
                    stack.callback(owner.close)
                    if adapter == 'black-ops-1':
                        monitor = bo.AutoJoin([Path('j1')], owner.token, 't5sp', ':0', 0)
                        monitor.use_link(owner)
                        monitor.host_ready, monitor.round = 1, 3
                peer.wait('launch', idle, timeout=3)
                assert owner.token == first.token and owner.peer.token == peer.token
                assert owner.generation == attempt
                if adapter == 'black-ops-1':
                    # BO1 can miss the departure. Don't tell a fresh guest
                    # it has already joined or sent traffic to this map.
                    monitor.sync_match(10)
                    wait(lambda: peer.remote.get('match') == 3)
                    assert peer.remote['joined'] == [] and peer.remote['t5_received'] == []
                    monitor.connected.add('j2')
                    owner.game_udp.sent.add('j2')
                    monitor.sync_match(11)
                    wait(lambda: peer.remote.get('joined') == ['j2'])
                for source, dest in ((local, remote), (remote, local)):
                    frame = os.urandom(12) + b'\x08\x00' + os.urandom(64)
                    source.send(frame)
                    assert dest.recv(2048) == frame
                if attempt == 2:
                    owner.close()
                    wait(peer.stopped.is_set)
                    break
            wait(lambda: owner.peer is None and first.sock.fileno() == -1)
            assert owner.worker.is_alive()
            if attempt == 0 and adapter == 'celestenet':
                with udp('127.0.0.2') as stranger:
                    try:
                        lan.pair(stranger, guest, idle, .6, destination=target, detected=seats)
                        raise AssertionError('other PC accepted in automatic mode')
                    except RuntimeError:
                        pass
                with udp() as wrong:
                    mismatch = lan.pair(wrong, guest, idle, 3, destination=target, detected=seats + 1)
                    try:
                        mismatch.publish(paired=True)
                        mismatch.worker.start()
                        mismatch.wait('paired', idle, timeout=3)
                        lan.check_return_seats(mismatch)
                        raise AssertionError('different roster accepted')
                    except ValueError as exc:
                        assert str(seats) in str(exc)
                    finally:
                        mismatch.close()
        assert not owner.worker.is_alive() and owner.tap is None
        with udp(*target):
            pass


for game, mode, count in (('celestenet', 'auto', 1), ('celestenet', 'auto', 2), (d2r.ADAPTER, 'auto', 2),
                          ('black-ops-1', 'code', 1), ('hollowknight-hkmultiplayer', 'auto', 1)):
    synchronized_game(game, mode, count)


for mode, seats in (('auto', 1), ('code', 2)):
    profile = lan.DEFAULTS | dict(adapter=GOTY, play_mode='lan', lan_start='early', lan_pairing=mode,
                                 lan_code=lan.new_code() if mode == 'code' else '')
    guest = profile | {'lan_start': 'together', 'lan_role': 'guest'}
    assert lan.game_signature(profile) == lan.game_signature(guest)
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        host, bridge, target, game = listen(profile, seats, stack)
        assert host.total == 4 and host.peer is None
        signal = lan.Signals(host, root/'host', GOTY, 7777)
        signal.path.parent.mkdir(parents=True)
        signal.path.write_text(json.dumps(dict(token=host.token, ready=True, campaign='b'*32)))
        signal.poll()
        game.send(b'\xff'*12 + b'\x08\x06' + b'old')
        previous = host.token
        with udp() as wrong:
            try:
                lan.pair(wrong, guest | {'adapter': 'sm64coopdx'}, idle, .5, destination=target, detected=1)
                raise AssertionError('unrelated game accepted')
            except (ValueError, RuntimeError):
                pass
        assert host.worker.is_alive() and host.peer is None
        for detected in (2, 4):
            with ExitStack() as connection:
                sock = connection.enter_context(udp())
                peer = lan.pair(sock, guest, idle, 4, destination=target, detected=detected)
                connection.callback(peer.close)
                assert peer.token != previous and peer.token != host.token
                previous = peer.token
                assert peer.slots == range(seats, min(4, seats + detected))
                client = connection.enter_context(attach(peer))
                peer.publish(paired=True)
                peer.worker.start()
                assert peer.wait('paired', idle, timeout=3)
                remote = private.PrivateLAN(peer.total, link=peer)
                remote.address = address
                port = bridge.probe.getsockname()[1]
                probe = connection.enter_context(udp(address(seats), port))
                remote.check_routes({seats: probe}, (seats, 0), idle, port)
                assert peer.wait('launch', idle, timeout=3)
                assert host.peer.token == peer.token and host.peer.total == peer.total
                receiver = lan.Signals(peer, root/'guest', GOTY, 7777)
                connection.callback(receiver.close)
                def campaign_ready():
                    signal.poll()
                    return peer.remote.get('ready')
                wait(campaign_ready)
                receiver.poll()
                plan = dict(kind=GOTY, index=seats, host_player=1, token=peer.token, port=7777,
                            host_marker=str(receiver.path), host_address=signal.address)
                assert join_endpoint(plan) == ('192.168.247.11', 'b'*32)
                for source, dest in ((game, client), (client, game)):
                    frame = os.urandom(12) + b'\x08\x00' + os.urandom(64)
                    source.send(frame)
                    assert dest.recv(2048) == frame
            wait(lambda: host.peer is None)
            assert host.worker.is_alive() and not host.stopped.is_set()
        time.sleep(.3)
    assert not host.worker.is_alive() and host.tap is None

# A cancelled session must not block on discovery or a missing guest ack.
for connect in (False, True):
    with ExitStack() as stack:
        host, bridge, target, game = listen(profile, 1, stack)
        if connect:
            with udp() as sock:
                peer = lan.pair(sock, guest, idle, 3, destination=target, detected=1)
                time.sleep(.1)
        started = time.monotonic()
        host.close()
        assert time.monotonic() - started < 2 and not host.worker.is_alive()
        with udp(*target):
            pass
print('LAN open host: delayed join, seat limits, readiness, bidirectional traffic, reconnect and shutdown passed.')
