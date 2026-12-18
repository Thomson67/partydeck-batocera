"""BO1 LAN host and guest consoles, including a split host and slow remote J3."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import ANY, call, patch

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
    on = b'\x1b[2K"zombiemode" is: "1^7"\r\n'
    connect = call(display, ':0', ANY)
    server, guest = session([j1, j2], [j3])
    output = io.StringIO()
    with (patch.object(bo, 'join_t5_guest', return_value='sent') as send,
          patch.object(bo, 'send_console_command') as raw,
          patch.object(bo, 'join_window', return_value=True) as join,
          patch.object(bo, 'press_menu_keys') as keys, redirect_stdout(output)):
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
        assert send.call_args_list == [connect] and send.call_args.args[2]()
        keys.assert_not_called()
        raw.assert_not_called()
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
        guest.poll(205)
        assert send.call_args_list == [connect, connect]
        raw.assert_not_called()
        keys.assert_not_called()
        assert 'Black Ops II' not in output.getvalue()

    # Each remote player uses only their own status. A slow UMU launch can
    # finish after the other player's original connection deadline.
    token = '2'*32
    server, guest = session([j1, j2], [j3, j4])
    append(j1, first)
    append(j3, front)
    d3, d4 = [bo.automatic_path(p, token, 'display') for p in (j3, j4)]
    with (patch.object(bo, 'join_t5_guest', return_value='sent') as send,
          patch.object(bo, 'game_display', return_value=None),
          patch.object(bo, 'press_menu_keys') as keys):
        server.poll(0)
        guest.poll(0)
        guest.poll(5)
        append(j3, on)
        guest.poll(8)
        guest.poll(91)
        assert send.call_args_list == [call(d3, ':0', ANY)]
        (j4/'umu-logs').mkdir()
        runner = j4/'umu-logs/runner-t5.log'
        runner.write_bytes(front)
        guest.poll(115)
        guest.poll(120)
        runner.write_bytes(front + on)
        guest.poll(123)
        assert send.call_args_list == [call(d3, ':0', ANY), call(d4, ':0', ANY)]
        keys.assert_not_called()
        runner.unlink()

    # No keyboard fallback if the prompt is missing, even after 20s.
    # A new map gets a new chance. Losing J1 cancels ongoing input.
    token = '4'*32
    server, guest = session([j1], [j2])
    append(j1, first)
    append(j2, front)
    with (patch.object(bo, 'join_t5_guest', return_value='retry') as send,
          patch.object(bo, 'send_console_command') as raw,
          patch.object(bo, 'press_menu_keys') as keys):
        server.poll(0)
        guest.poll(0)
        guest.poll(5)
        guest.poll(8)
        assert send.call_count == 1
        check = send.call_args.args[2]
        assert check()
        guest.link.updated -= 10
        assert not check()
        guest.poll(12)
        assert send.call_count == 1
        guest.link.updated = time.monotonic()
        for tick in (15, 17, 22, 52, 72):
            guest.poll(tick)
        assert send.call_count == 3 and guest.attempts['j2'] == 4
        append(j1, second)
        server.poll(80)
        assert not check()
        guest.poll(80)
        send.return_value = 'sent'
        guest.poll(82)
        assert send.call_count == 4 and guest.attempts['j2'] == 1
        keys.assert_not_called()
        raw.assert_not_called()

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

    # T5 r5369 has yellow title text and a green build number followed
    # by the input area. Model the color layout without shipping game art.
    def band(text='', cell=8, version=True):
        w, h = bo.T5_BAND
        frame = bytearray(b'\x11\x28\x20\xff' * (w * h))
        for index, glyph in enumerate('Plutonium T5 r5369 > ' + text):
            if glyph == ' ' or not version and 13 <= index < 18:
                continue
            color = (b'\x30\xe0\x30' if 13 <= index < 18 else
                     b'\x00\xff\xff' if index < 20 else b'\xff\xff\xff')
            x = 14 + index * cell
            for y in range(17, 17 + cell):
                for col in range(x, x + max(3, cell - 2)):
                    i = 4 * (y*w + col)
                    frame[i:i+3] = color
        return bytes(frame)

    assert bo.t5_prompt(b'') is None
    assert bo.t5_prompt(bytes(480*64*4)) is None
    assert bo.t5_prompt(band(version=False)) == 'closed'
    for size in (6, 8, 12):
        assert bo.t5_prompt(band('²', size)) == 'prompt'
        assert bo.t5_prompt(band('', size)) == 'prompt'
        assert bo.t5_prompt(band('vstr', size)) == 'busy'
        assert bo.t5_prompt(band('vstr pdjoin', size)) == 'text'

    def enter(states, active=lambda: True):
        display.write_text('{"DISPLAY":":83","XAUTHORITY":"/tmp/guest"}')
        with (patch.object(bo, 'game_window', return_value='31'),
              patch.object(bo, 't5_console_state', side_effect=states),
              patch.object(bo.subprocess, 'run') as run, patch.object(bo.time, 'sleep')):
            result = bo.join_t5_guest(display, ':0', active)
            commands = []
            for item in run.call_args_list:
                assert item.kwargs['env']['DISPLAY'] == ':83'
                assert item.kwargs['env']['XAUTHORITY'] == '/tmp/guest'
                args = item.args[0]
                if args[1] == 'key':
                    commands.append(args[3])
                if args[1] == 'type':
                    commands.append(args[-1])
            return result, commands

    assert enter([], lambda: False) == ('wait', [])
    assert enter([None]) == ('wait', [])
    assert enter(['closed', 'closed']) == ('retry', ['49'])
    assert enter(['busy']) == ('blocked', [])
    assert enter(['prompt', None]) == ('blocked', ['BackSpace'])
    assert enter(['prompt', 'prompt', 'closed']) == ('blocked', ['BackSpace', 'vstr pdjoin'])
    assert enter(['prompt', 'prompt', 'text'], iter((True, True, True, False)).__next__) == (
        'blocked', ['BackSpace', 'vstr pdjoin'])
    assert enter(['prompt', 'prompt', 'text', 'closed']) == ('sent', ['BackSpace', 'vstr pdjoin', 'Return'])
    assert enter(['closed', 'prompt', 'prompt', 'text', 'prompt']) == (
        'sent', ['49', 'BackSpace', 'vstr pdjoin', 'Return', '49'])
    display.write_text('{"DISPLAY":":0.0"}')
    with patch.object(bo.subprocess, 'run') as run:
        assert bo.join_t5_guest(display, ':0', lambda: True) == 'wait'
        run.assert_not_called()
    with (patch.object(bo.subprocess, 'check_output', return_value='32'),
          patch.object(bo.subprocess, 'run') as run):
        assert bo.t5_console_state({'DISPLAY':':83'}, '31') is None
        run.assert_not_called()

print('BO1 LAN: remote Zombies prompt, no blind input, 1+1, 2+1, 2+2, delayed UMU, restart and MP passed.')
