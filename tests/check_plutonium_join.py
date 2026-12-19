"""Replay guest startup, host acknowledgements and map changes with actual PTYs."""
from contextlib import ExitStack, redirect_stdout
import io
import os
from pathlib import Path
import select
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_bo2 as bo
import partydeck_lan as lan

TOKEN = 'a' * 32
CONNECT = b'connect 192.168.247.11:1111\r'
RECONNECT = b'reconnect\r'
MENU = {
    't5sp': b'Server: frontend\n',
    't5mp': b'Loading fastfile plutonium_ui_mp\n',
    'plutonium-zm': b"Loading fastfile 'common_zm'\n",
    'plutonium-mp': b'Loading fastfile common_mp\n',
}


def append(player, data):
    with bo.automatic_path(player, TOKEN, 'log').open('ab') as log:
        log.write(data)


def read(terminal, expected=None):
    if expected is None:
        assert not terminal.unread()
    else:
        assert select.select([terminal.slave], [], [], .2)[0]
        assert os.read(terminal.slave, 1024) == expected
        assert not terminal.unread()


def early_guest(mode, *, logless=False):
    """The guest can finish the intro before P1 even starts Plutonium."""
    with tempfile.TemporaryDirectory() as tmp, bo.guest_terminal() as terminal:
        j2 = Path(tmp) / 'j2'
        j2.mkdir()
        client = bo.AutoJoin([j2], TOKEN, mode, ':0', 0, terminals={j2: terminal})
        status = {}
        client.use_link(SimpleNamespace(host=False, remote=status, updated=time.monotonic(),
                                        stopped=threading.Event(), game_udp=None))
        if not logless:
            append(j2, MENU[mode])
        with patch.object(bo, 'game_display', return_value={'DISPLAY': ':1'}), \
                patch.object(bo, 'game_window', return_value='123'):
            client.poll(0)
            client.poll(12)
        assert j2 in client.prepared and not client.pending
        client.poll(240)  # Waiting in the menu must not consume any attempts.
        assert not client.attempts['j2']
        read(terminal)
        slow_dlc = mode == 'plutonium-zm' and not logless
        if slow_dlc:
            append(j2, b"Loading fastfile 'dlc1_load_zm'\n")
        status.update(match=1, joined=[])
        client.poll(241)
        client.poll(243)
        if slow_dlc:
            read(terminal)
            client.poll(246)
        read(terminal, CONNECT)
        status.update(joined=['j2'])
        client.poll(247)
        status.update(match=0, joined=[])
        client.poll(248)
        read(terminal)
        status.update(match=2)
        client.poll(260)
        client.poll(262)
        read(terminal, RECONNECT)


def run(mode, hybrid):
    zombies = mode == 't5sp'
    t6 = mode.startswith('plutonium-')
    start = b'Server: zombie_theater\n' if zombies else bo.GAME_INITIALIZATION + b'\n'
    if mode == 'plutonium-mp':
        start += b"client 'Player 1' connected\n"
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        j1, j2, other = (Path(tmp) / f'j{n}' for n in (1, 2, 8 if hybrid and t6 else 3))
        for seat in (j1, j2, other):
            seat.mkdir()
        one, two = (stack.enter_context(bo.guest_terminal()) for _ in range(2))
        assert one and two and one.slave != two.slave
        local = [j1, j2] if hybrid else [j1, j2, other]
        host = bo.AutoJoin(local, TOKEN, mode, ':0', 0,
                           terminals={j2: one} if hybrid else {j2: one, other: two})
        if hybrid:
            status = {}
            udp = lan.GameUDP('192.168.247.11', 1111, {'192.168.247.1' + other.name[1]: other.name})
            host.use_link(SimpleNamespace(host=True, publish=status.update, game_udp=udp))
            client = bo.AutoJoin([other], TOKEN, mode, ':0', 0, terminals={other: two})
            client.use_link(SimpleNamespace(host=False, remote=status, updated=time.monotonic(),
                                            stopped=threading.Event(), game_udp=udp))

        def poll(now):
            host.poll(now)
            if hybrid:
                client.poll(now)

        def acknowledge(player):
            number = player.name[1:].encode()
            append(j1, (b'Going from CS_CONNECTED to CS_CLIENTLOADING for Player ' + number + b'\n'
                        if zombies else b"client 'Player " + number + b"' connected\n"))
            if zombies:
                append(player, b'LOADING... maps/zombie_theater.d3dbsp\n')

        # One player skips the intro. The other player misses the entire map.
        append(j2, MENU[mode])
        poll(0)
        poll(20)
        read(one)
        append(j1, start)
        poll(21)
        poll(23)
        read(one, CONNECT)
        poll(37)
        read(one)  # No local resend based on the second PC's idle bridge.
        read(two)
        acknowledge(j2)
        poll(39)
        assert not host.pending
        if t6:
            # T6 rotation keeps players in the game.
            append(j1, b'==== ShutdownGame (1) ====\n' + start)
            poll(40)
            poll(43)
            read(one)
        # Shutdown and restart can appear in the same read.
        append(j1, b'SV_Shutdown: EXE_SERVERQUIT\n' + start)
        poll(50)
        poll(52)
        if zombies:
            read(one)
            append(j2, MENU[mode])
            poll(53)
            poll(57)
            read(one)
            poll(58)
        read(one, RECONNECT)
        read(two)
        acknowledge(j2)
        append(other, MENU[mode])
        poll(60)
        if mode == 'plutonium-zm':
            append(other, b"Loading fastfile 'dlc1_load_zm'\n")
            poll(64)
            poll(66)
            read(two)
        poll(69)
        read(two, CONNECT)
        acknowledge(other)
        poll(70)
        poll(85)
        read(one)
        read(two)
        # A player who leaves should not be forced back into this map.
        append(j1, b"client 'Player " + other.name[1:].encode() + b"' disconnected\n")
        if zombies:
            append(other, MENU[mode])
        poll(90)
        poll(100)
        read(two)
        append(j1, b'SV_Shutdown: EXE_SERVERQUIT\n' + start)
        if zombies:
            append(j2, MENU[mode])
        poll(110)
        poll(115)
        read(two, RECONNECT)
        read(one, RECONNECT)
        if t6:
            append(j2, b'Unknown command "reconnect"\n')
            poll(116)
            poll(117)
            read(one, CONNECT)
        append(j1, b'SV_Shutdown: EXE_SERVERQUIT\n')
        poll(118)
        assert not host.pending and (not hybrid or not client.pending)
        # Never leave an unread command queued from an aborted host map.
        append(j1, start)
        poll(125)
        poll(128)
        assert one.unread() and two.unread()
        append(j1, b'SV_Shutdown: EXE_SERVERQUIT\n')
        poll(129)
        read(one)
        read(two)


with patch.object(bo, 'join_window', side_effect=AssertionError('unexpected keyboard join')):
    for mode in MENU:
        if mode in bo.SELECTABLE_MODES[bo.ADAPTER]:
            early_guest(mode)
            early_guest(mode, logless=True)
        for hybrid in (False, True):
            output = io.StringIO()
            with redirect_stdout(output):
                run(mode, hybrid)
            assert ('Black Ops II' in output.getvalue()) == mode.startswith('plutonium-')
print('BO1/BO2 Plutonium terminal joins in split and hybrid sessions passed.')
