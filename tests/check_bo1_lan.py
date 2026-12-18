"""BO1 LAN: start T5 Zombies with J1's endpoint, fall back only on an idle menu."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_bo2 as bo
import partydeck_lan as lan
from partydeck_i18n import set_language


def traffic():
    return lan.GameUDP('192.168.247.11', 1111, {'192.168.247.13': 'j3', '192.168.247.14': 'j4'})


def packet(player, reply=False, port=1111, options=0):
    client, server = ('192.168.247.' + str(10+player), 1110+player), ('192.168.247.11', port)
    src, dst = (server, client) if reply else (client, server)
    udp = struct.pack('!HHHH', src[1], dst[1], 8, 0)
    ip = struct.pack('!BBHHHBBH4s4s', 0x45+options, 0, 28+4*options, 123, 0, 64, 17, 0,
                     socket.inet_aton(src[0]), socket.inet_aton(dst[0]))
    return bytes(12) + b'\x08\x00' + ip + bytes(4*options) + udp


def append(player, data):
    with bo.automatic_path(player, token, 'log').open('ab') as stream:
        stream.write(data)


def session(hosts, guests, mode='t5sp', first_map=None):
    status = {}
    server = bo.AutoJoin(hosts, token, mode, ':0', 0)
    server.use_link(SimpleNamespace(host=True, publish=status.update, game_udp=traffic()))
    guest = bo.AutoJoin(guests, token, mode, ':0', 0)
    guest.use_link(SimpleNamespace(host=False, remote=status, updated=time.monotonic(),
                                   game_udp=traffic(), stopped=threading.Event()), first_map=first_map)
    return server, guest


# Ignore non-game traffic and unknown seats, including unrelated startup probes.
stats = traffic()
for frame in (b'', packet(3)[:32], packet(3, port=39754), packet(2), packet(3, reply=True),
              packet(3)[:23]+b'\x06'+packet(3)[24:], packet(3)[:21]+b'\x01'+packet(3)[22:]):
    stats.observe(frame, True)
assert not stats.sent and not stats.replied
stats.observe(packet(3, options=1), True)
stats.observe(packet(4, reply=True), False)
assert stats.sent == {'j3'} and stats.replied == {'j4'}

set_language('fr')
link = lan.Link(Mock(), False, 1, 2, b'x'*32)
link.remote = dict(launch=True, match=0, joined=[])
for value in (0, False, True, None, -1, '1'):
    link.remote['match'] = value
    assert bo.live_match(link)[0] is None
link.remote.update(match=1, joined=[])
link.updated -= 10
assert bo.live_match(link)[0] is None

# A held confirm key must not launch ahead of J1, even after 1 second.
# Stale status, transient maps and a return to the frontend reset the wait.
sequence = iter([(0, 0), (2, 0), (3, 1), (4, 0), (5, 2), (6, 3), (6.5, 3),
                 (7, 3), (8, 3)])


def pump():
    link.updated, link.remote['match'] = next(sequence)
    return ['ok']


with patch.object(bo.time, 'monotonic', side_effect=lambda: link.updated), patch.object(bo.time, 'sleep') as sleep:
    assert bo.wait_zombies_map(link, pump) == 3 and sleep.call_count == 8

for error in (lan.Cancelled, RuntimeError):
    if error is RuntimeError:
        link.stopped.set()
    try:
        bo.wait_zombies_map(link, Mock(side_effect=lan.Cancelled))
        raise AssertionError('cancelled guest should not launch')
    except error:
        pass

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    j1, j2, j3, j4 = [root/f'j{index}' for index in range(1,5)]
    for directory in (j1, j2, j3, j4):
        directory.mkdir()
    token = '1'*32
    display = bo.automatic_path(j3, token, 'display')
    local = bo.automatic_path(j2, token, 'display')
    first = b'Server: zombie_theater\r\n'
    second = b'----- Server Shutdown -----\nServer: zombie_coast\n'
    front = b"Loading fastfile 'plutonium_ui'\nServer: frontend\n"
    server, guest = session([j1, j2], [j3], first_map=1)
    output = io.StringIO()
    with (patch.object(bo, 'send_console_command', return_value=True) as send,
          patch.object(bo, 'join_window', return_value=True) as join,
          patch.object(bo, 'press_menu_keys') as keys, redirect_stdout(output)):
        append(j1, front)
        server.poll(0)
        guest.poll(0)
        assert not guest.host_ready
        append(j1, first)
        server.poll(1)
        guest.poll(1)
        server.poll(3)
        guest.poll(3)
        join.assert_called_once_with(local, ':0')
        append(j1, b'Going from CS_CONNECTED to CS_CLIENTLOADING for Player 2\n')
        server.poll(5)
        append(j3, front)
        guest.poll(10)
        guest.link.game_udp.observe(packet(3), True)
        server.link.game_udp.observe(packet(3), True)
        server.poll(14)
        guest.poll(15)
        assert 'Paquet UDP reçu sur le PC hôte' in output.getvalue()
        guest.link.game_udp.observe(packet(3, reply=True), False)
        guest.poll(45)
        send.assert_not_called()
        assert 'Premier envoi UDP' in output.getvalue() and 'Réponse UDP' in output.getvalue()
        append(j3, b'LOADING... maps/zombie_theater.d3dbsp\n')
        guest.poll(50)
        # No second connect while J3 is loading, including on a transient server restart.
        append(j1, second)
        server.poll(51)
        guest.poll(51)
        guest.poll(57)
        send.assert_not_called()
        append(j1, b'Going from CS_CONNECTED to CS_CLIENTLOADING for Player 3\n')
        server.poll(60)
        guest.poll(60)
        assert 'j3' in guest.connected
        assert 'J3 : connexion confirmée par J1' in output.getvalue()
        append(j1, b"client 'Player 3' disconnected\n")
        server.poll(65)
        guest.poll(65)
        assert 'j3' not in guest.connected
        append(j3, front)
        guest.poll(66)
        send.assert_not_called()
        # A new map can need the split-screen command after returning to the menu.
        append(j1, second)
        server.poll(200)
        guest.poll(200)
        assert guest.host_ready == 202
        guest.poll(202)
        guest.poll(205)
        send.assert_called_once_with(display, ':0', bo.JOIN_HOST, guest_ready=ANY)
        keys.assert_not_called()
        assert 'Black Ops II' not in output.getvalue()

    # Hybrid 2+1: J3 saw frontend, sent UDP before the first map
    # status and never heard back. Delivery alone must not prevent a retry.
    token = '5'*32
    server, guest = session([j1, j2], [j3])
    append(j3, front)
    d3 = bo.automatic_path(j3, token, 'display')
    with (patch.object(bo, 'send_console_command', return_value=True) as send,
          patch.object(bo, 'press_menu_keys') as keys):
        guest.link.game_udp.observe(packet(3), True)
        server.link.game_udp.observe(packet(3), True)
        server.poll(0)
        guest.poll(0)
        guest.poll(35)
        send.assert_not_called()
        append(j1, first)
        server.poll(36)
        guest.poll(36)
        guest.poll(38)
        guest.poll(57)
        send.assert_not_called()
        guest.poll(58)
        guest.poll(80)
        send.assert_called_once_with(d3, ':0', bo.JOIN_HOST, guest_ready=ANY)
        assert send.call_args.kwargs['guest_ready']()
        guest.link.game_udp.observe(packet(3, reply=True), False)
        assert not send.call_args.kwargs['guest_ready']()
        keys.assert_not_called()

    # With no traffic on J4, fall back only for that instance and only once.
    token = '2'*32
    server, guest = session([j1, j2], [j3, j4])
    append(j1, first)
    append(j3, front)
    d4 = bo.automatic_path(j4, token, 'display')
    with (patch.object(bo, 'send_console_command', return_value=True) as send,
          patch.object(bo, 'game_display', return_value=None),
          patch.object(bo, 'press_menu_keys') as keys):
        server.poll(0)
        guest.poll(0)
        guest.link.game_udp.observe(packet(3), True)
        guest.link.game_udp.observe(packet(3, reply=True), False)
        guest.poll(5)
        guest.poll(91)
        send.assert_not_called()
        (j4/'umu-logs').mkdir()
        runner = j4/'umu-logs/runner-t5.log'
        runner.write_bytes(front)
        guest.poll(115)
        guest.poll(120)
        guest.poll(134)
        send.assert_not_called()
        guest.link.updated -= 10
        guest.poll(135)
        send.assert_not_called()
        guest.link.updated = time.monotonic()
        guest.poll(150)
        guest.poll(152)
        guest.poll(170)
        send.assert_not_called()
        guest.poll(172)
        guest.poll(199)
        send.assert_called_once_with(d4, ':0', bo.JOIN_HOST, guest_ready=ANY)
        keys.assert_not_called()
        runner.unlink()

    token = '4'*32
    server, guest = session([j1], [j2])
    append(j1, first)
    append(j2, front)
    with patch.object(bo, 'send_console_command') as send:
        server.poll(0)
        guest.poll(0)
        guest.poll(5)
        append(j2, first)
        guest.poll(8)
        guest.poll(40)
        send.assert_not_called()

    # Do not submit a partial command after the native connection starts.
    display.write_text('{"DISPLAY":":83"}')
    with (patch.object(bo, 'game_window', return_value='31'), patch.object(bo.subprocess, 'run') as run):
        assert not bo.send_console_command(display, ':0', bo.JOIN_HOST,
                                           guest_ready=iter((True, True, False)).__next__)
        assert run.call_count == 2 and 'BackSpace' in run.call_args_list[0].args[0]
        assert all('Return' not in c.args[0] for c in run.call_args_list)
        assert all(c.kwargs['env']['DISPLAY'] == ':83' for c in run.call_args_list)
    display.write_text('{"DISPLAY":":0.0"}')
    with patch.object(bo.subprocess, 'run') as run:
        assert not bo.send_console_command(display, ':0', bo.JOIN_HOST, guest_ready=lambda: True)
        run.assert_not_called()

    token = '3'*32
    server, guest = session([j1], [j2], 't5mp')
    append(j1, bo.GAME_INITIALIZATION+b'\n')
    with (patch.object(bo, 'game_display', return_value={'DISPLAY': ':2'}),
          patch.object(bo, 'game_window', side_effect=['21', None, '22', '22', '22']),
          patch.object(bo, 'join_window', return_value=True) as join):
        server.poll(0)
        for tick in (0, 2, 4, 8, 15):
            guest.poll(tick)
        join.assert_not_called()
        guest.poll(20)
        join.assert_called_once_with(bo.automatic_path(j2, token, 'display'), ':0')
print('BO1 LAN: held buttons, unanswered request, cancellation, traffic, split, slow UMU, restart and MP passed.')
