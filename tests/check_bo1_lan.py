"""BO1 LAN host and guest consoles, including a split host and slow remote J3."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_bo2 as bo
from partydeck_i18n import set_language


def append(player, data):
    with bo.automatic_path(player, token, 'log').open('ab') as stream:
        stream.write(data)


def session(hosts, guests, mode='t5sp'):
    status = {}
    server = bo.AutoJoin(hosts, token, mode, ':0', 0)
    server.use_link(SimpleNamespace(host=True, publish=status.update))
    guest = bo.AutoJoin(guests, token, mode, ':0', 0)
    guest.use_link(SimpleNamespace(host=False, remote=status, updated=time.monotonic(),
                                   stopped=threading.Event()))
    return server, guest


set_language('fr')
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
    off = b'"zombiemode" is: "0^7" default: "0^7"\n'
    on = b'\x1b[2K"zombiemode" is: "1^7"\r\n'
    query = call(display, ':0', 'zombiemode; ui_skipMainLockout')
    connect = call(display, ':0', 'vstr pdjoin')
    server, guest = session([j1, j2], [j3])
    output = io.StringIO()
    with (patch.object(bo, 'send_console_command', return_value=True) as send,
          patch.object(bo, 'join_window', return_value=True) as join,
          patch.object(bo, 'press_menu_keys', return_value=True) as keys, redirect_stdout(output)):
        append(j1, front)
        server.poll(0)
        guest.poll(0)
        assert not guest.host_ready
        append(j1, first)
        server.poll(1)
        guest.poll(1)
        with patch.object(bo, 'game_display', return_value=None):
            server.poll(3)
            guest.poll(3)
        join.assert_called_once_with(local, ':0')
        send.assert_not_called()
        append(j1, b'Going from CS_CONNECTED to CS_CLIENTLOADING for Player 2\n')
        server.poll(5)
        append(j3, front)
        guest.poll(10)
        guest.poll(14)
        send.assert_not_called()
        guest.poll(15)
        assert send.call_args_list == [query]
        append(j3, off + b'"ui_skipMainLockout" is: "0^7"\n')
        guest.poll(18)
        keys.assert_called_once_with(display, ':0', ('Return',))
        guest.poll(20)
        append(j3, off + b'"ui_skipMainLockout" is: "1^7"\n')
        guest.poll(23)
        assert keys.call_args_list[-1] == call(display, ':0', ('Down', 'Return'))
        guest.poll(25)
        append(j3, on)
        guest.poll(28)
        assert send.call_args_list == [query, query, query, connect]
        append(j3, b'Error: onlinegame cannot be modified via the console\nLOADING... maps/zombie_theater.d3dbsp\n')
        guest.poll(50)
        # No second connect while J3 is loading, including on a transient server restart.
        append(j1, second)
        server.poll(51)
        guest.poll(51)
        guest.poll(57)
        assert send.call_args_list.count(connect) == 1
        append(j1, b'Going from CS_CONNECTED to CS_CLIENTLOADING for Player 3\n')
        server.poll(60)
        guest.poll(60)
        assert 'j3' in guest.connected
        append(j1, b"client 'Player 3' disconnected\n")
        server.poll(65)
        guest.poll(65)
        assert 'j3' not in guest.connected
        append(j3, front)
        guest.poll(66)
        assert send.call_args_list.count(connect) == 1
        # The guest can miss 'match=0' between two adjacent network snapshots.
        append(j1, second)
        server.poll(200)
        guest.poll(200)
        assert guest.host_ready == 202
        guest.poll(202)
        append(j3, on)
        guest.poll(205)
        assert send.call_args_list.count(connect) == 2
        assert 'Black Ops II' not in output.getvalue()

    # Each remote player uses only their own status. A slow UMU launch can
    # finish after the other player's original connection deadline.
    token = '2'*32
    server, guest = session([j1, j2], [j3, j4])
    append(j1, first)
    append(j3, front)
    d3, d4 = [bo.automatic_path(p, token, 'display') for p in (j3, j4)]
    with (patch.object(bo, 'send_console_command', return_value=True) as send,
          patch.object(bo, 'game_display', return_value=None),
          patch.object(bo, 'press_menu_keys') as keys):
        server.poll(0)
        guest.poll(0)
        guest.poll(5)
        append(j3, on)
        guest.poll(8)
        guest.poll(91)
        assert send.call_args_list == [call(d3, ':0', query.args[2]), call(d3, ':0', 'vstr pdjoin')]
        (j4/'umu-logs').mkdir()
        runner = j4/'umu-logs/runner-t5.log'
        runner.write_bytes(front)
        guest.poll(115)
        guest.poll(120)
        runner.write_bytes(front + on)
        guest.poll(123)
        assert send.call_args_list[-1] == call(d4, ':0', 'vstr pdjoin')
        keys.assert_not_called()
        runner.unlink()

    # Some UMU setups omit console replies. Never navigate blindly, and
    # never inject a join after losing the host's readiness signal.
    token = '4'*32
    server, guest = session([j1, j2], [j3])
    append(j1, first)
    append(j3, front)
    with (patch.object(bo, 'send_console_command', return_value=True) as send,
          patch.object(bo, 'press_menu_keys') as keys):
        server.poll(0)
        guest.poll(0)
        guest.poll(5)
        guest.poll(18)
        assert send.call_count == 1
        guest.link.updated -= 10
        guest.poll(26)
        assert send.call_count == 1
        guest.link.updated = time.monotonic()
        guest.poll(28)
        guest.poll(52)
        assert send.call_count == 2 and send.call_args.args[-1] == 'vstr pdjoin'
        guest.poll(72)
        assert send.call_count == 2
        keys.assert_not_called()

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
print('BO1 LAN: remote Zombies menu, 2+1 and 2+2, delayed UMU, map restart and MP passed.')
