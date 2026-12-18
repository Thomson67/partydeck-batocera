"""BO1 LAN: native startup and per-player terminal reconnect after the frontend returns."""
from contextlib import redirect_stdout
import io
import os
import select
import subprocess
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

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
    guest.t5_terminals = {player: Mock() for player in guests}
    for terminal in guest.t5_terminals.values():
        terminal.unread.return_value = False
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
        guest.t5_terminals[j3].join.assert_not_called()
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
        # Only the local guest uses XTEST. The remote instance has a private terminal.
        terminal = guest.t5_terminals[j3]
        terminal.join.assert_not_called()
        append(j1, second)
        server.poll(200)
        guest.poll(200)
        assert guest.host_ready == 202
        guest.poll(202)
        guest.poll(205)
        terminal.join.assert_called_once_with(reconnect=True)
        guest.link.game_udp.observe(packet(3), True)
        guest.poll(220)
        terminal.join.assert_called_once_with(reconnect=True)
        keys.assert_not_called()
        send.assert_not_called()
        assert 'Black Ops II' not in output.getvalue()

    # Hybrid 2+1: J3 saw frontend, sent UDP before the first map
    # status and never heard back. Delivery alone must not prevent a retry.
    token = '5'*32
    server, guest = session([j1, j2], [j3])
    append(j3, front)
    terminal = guest.t5_terminals[j3]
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
        terminal.join.assert_not_called()
        send.assert_not_called()
        guest.poll(58)
        guest.poll(80)
        terminal.join.assert_called_once_with(reconnect=False)
        guest.link.game_udp.observe(packet(3, reply=True), False)
        guest.poll(82)
        terminal.join.assert_called_once_with(reconnect=False)
        send.assert_not_called()
        keys.assert_not_called()

    # With no traffic on J4, fall back only for that instance and only once.
    token = '2'*32
    server, guest = session([j1, j2], [j3, j4])
    append(j1, first)
    append(j3, front)
    terminal = guest.t5_terminals[j4]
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
        terminal.join.assert_not_called()
        send.assert_not_called()
        guest.poll(172)
        guest.poll(199)
        terminal.join.assert_called_once_with(reconnect=False)
        guest.t5_terminals[j3].join.assert_not_called()
        send.assert_not_called()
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

        guest.t5_terminals[j2].join.assert_not_called()

    # Replay T5 r5369: the shutdown at first launch is the menu server.
    # After the real disconnect, J3 and J4 may reach their menus at different times.
    token = '6'*32
    server, guest = session([j1, j2], [j3, j4], first_map=1)
    loaded = b'LOADING... maps/zombie_theater.d3dbsp\n'
    returned = (b'Com_ERROR: EXE_DISCONNECTED\nDisconnecting: Session lost\n'
                b'SV_Shutdown: EXE_DISCONNECTED\nServer: frontend\nLOADING... maps/frontend.d3dbsp\n')
    confirmed = b'Going from CS_CONNECTED to CS_CLIENTLOADING for Player 3\n'
    with (bo.guest_terminal() as three, bo.guest_terminal() as four,
          patch.object(bo, 'join_window', return_value=True) as host_join,
          patch.object(bo, 'send_console_command', side_effect=AssertionError('unexpected keyboard')),
          patch.object(bo, 'game_display', side_effect=AssertionError('unexpected display access'))):
        assert three and four
        guest.t5_terminals = {j3: three, j4: four}
        def read(terminal, expected=None):
            ready = select.select([terminal.slave], [], [], .1 if expected else 0)[0]
            if expected:
                assert ready and os.read(terminal.slave, 1024) == expected
            else:
                assert not ready

        append(j1, first + confirmed)
        server.poll(0)
        for player in (j3, j4):
            append(player, front + b'SV_Shutdown: EXE_SERVERKILLED\n0:Player 3 EXE_DISCONNECTED\n' + loaded)
        guest.poll(0)
        guest.poll(25)
        read(three)
        read(four)
        append(j3, returned)
        append(j1, b'----- Server Shutdown -----\nServer: frontend\n')
        server.poll(31)
        guest.poll(31)
        guest.poll(41)
        read(three)
        append(j1, first)
        server.poll(42)
        guest.poll(42)
        guest.poll(43)
        read(three)
        guest.poll(44)
        read(three, b'reconnect\r')
        read(four)
        append(j4, returned)
        guest.poll(45)
        guest.poll(49)
        read(four)
        guest.poll(50)
        read(four, b'reconnect\r')
        guest.link.game_udp.observe(packet(3, reply=True), False)
        guest.poll(56)
        read(three)
        guest.poll(62)
        # J4 alone had no new packets. Try the endpoint once, via stdin.
        read(four, (bo.JOIN_HOST+'\r').encode())
        guest.poll(80)
        read(four)
        read(three)
        append(j1, confirmed)
        server.poll(81)
        append(j3, loaded)
        guest.poll(81)
        host_join.assert_called_once_with(bo.automatic_path(j2, token, "display"), ":0")
        assert 'j3' in guest.connected
        append(j1, second)
        server.poll(90)
        guest.poll(90)
        guest.poll(93)
        read(three)
        append(j3, returned)
        guest.poll(94)
        guest.poll(99)
        read(three, b'reconnect\r')
        # Stale and stopped sessions must discard any unread input.
        guest.link.updated -= 5
        guest.poll(101)
        assert not guest.t5_pending
        read(four)
        guest.link.updated = time.monotonic()
        guest.link.stopped.set()
        guest.poll(120)
        read(three)
        read(four)

    # A wrapper ignoring its standard input must not leave a queued command.
    token = '7'*32
    server, guest = session([j1], [j2], first_map=1)
    output = io.StringIO()
    with bo.guest_terminal() as terminal, redirect_stdout(output):
        guest.t5_terminals = {j2: terminal}
        append(j1, first)
        append(j2, front)
        server.poll(0)
        guest.poll(0)
        guest.poll(22)
        assert terminal.unread()
        guest.poll(34)
        assert not terminal.unread() and not guest.t5_pending
        assert 'Commande non lue par Plutonium' in output.getvalue()

    # Exercise a real child through the display handoff instead of a key mock.
    state = j3/'session.json'
    state.with_suffix('.display').write_text('{"DISPLAY":":83"}')
    helper = Path(bo.__file__).with_name('partydeck-batocera-coop.py')
    with bo.guest_terminal() as terminal:
        child = [sys.executable, str(helper), '_await-display', str(state), sys.executable, '-c',
                 'import os; assert os.isatty(0) and os.environ["DISPLAY"] == ":83"; '
                 'os.write(1, os.read(0, 256))']
        with subprocess.Popen(child, start_new_session=True, stdin=terminal.slave, stdout=subprocess.PIPE) as proc:
            try:
                assert terminal.join(reconnect=True)
                assert proc.communicate(timeout=5)[0] == b'reconnect\r' and proc.returncode == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
    for fd in (terminal.slave, terminal.master):
        try:
            os.fstat(fd)
            raise AssertionError('terminal still open')
        except OSError:
            pass
    with patch.object(bo.os, 'openpty', side_effect=OSError), bo.guest_terminal() as terminal:
        assert terminal is None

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
print('BO1 LAN: held buttons, unanswered request, cancellation, traffic, split, slow UMU, guest terminals, three maps and MP passed.')
