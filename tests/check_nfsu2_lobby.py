"""Verify Underground 2 search framing and the bidirectional TCP relay."""
import asyncio
import struct
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_nfsu2_lobby as lobby
from partydeck_nfsu2_lobby import SearchStream, broaden_search, relay


def frame(tag, body, code=b'\0' * 4):
    return tag + code + struct.pack('!I', 12 + len(body)) + body


request = frame(b'gsea', b'START=0\nCOUNT=20\nCUSTFLAGS=67109107\nCUSTMASK=67109363\nSYSFLAGS=0\nSYSMASK=786432\x00')
wide = frame(b'gsea', b'START=0\nCOUNT=20\nCUSTFLAGS=0\nCUSTMASK=256\nSYSFLAGS=0\nSYSMASK=524288\x00')
join = frame(b'gjoi', b'IDENT=321\n\x00')
reply = frame(b'+gam', b'IDENT=321\nCUSTFLAGS=8388848\n\x00')
assert broaden_search(request) == wide
assert broaden_search(join) == join
bad_length_field = frame(b'gsea', b'CUSTFLAGS=0\nCUSTMASK=0\nSYSFLAGS=0\x00')
assert broaden_search(bad_length_field) == bad_length_field
duplicate = frame(b'gsea', request[12:-1] + b'\nCUSTMASK=7\x00')
assert broaden_search(duplicate) == duplicate
explicit = frame(b'gsea', request[12:], b'filt')
assert broaden_search(explicit) == explicit
for split in range(len(request + join) + 1):
    stream = SearchStream()
    original = request + join
    assert stream.feed(original[:split]) + stream.feed(original[split:]) == wide + join
unknown = b'\xffunknown wire format\x00'
stream = SearchStream()
assert stream.feed(unknown) == unknown and stream.feed(request) == request
stream = SearchStream()
assert stream.feed(b'gse') == b'' and stream.finish() == b'gse'


async def tcp_test():
    async def host(reader, writer):
        try:
            assert await reader.readexactly(len(wide + join)) == wide + join
            writer.write(reply)
            await writer.drain()
        finally:
            writer.close()

    events = []
    server = await asyncio.start_server(host, '127.0.0.1', 0)
    async with server:
        address = server.sockets[0].getsockname()
        proxy = await asyncio.start_server(
            lambda r, w: relay(r, w, address, 0, lambda: events.append('rewritten')), '127.0.0.1', 0)
        async with proxy:
            reader, writer = await asyncio.open_connection(*proxy.sockets[0].getsockname())
            try:
                for chunk in (request[:7], request[7:] + join[:2], join[2:]):
                    writer.write(chunk)
                    await writer.drain()
                    await asyncio.sleep(0)
                assert await asyncio.wait_for(reader.readexactly(len(reply)), 2) == reply
                assert events == ['rewritten']
            finally:
                writer.close()
                await writer.wait_closed()


asyncio.run(tcp_test())
network = MagicMock(count=4, indices=range(4))
network.address.side_effect = lambda index: f'192.168.247.{11 + index}'
network.child_prefix.side_effect = lambda index: ['namespace', str(index)]
processes = [MagicMock() for _ in range(network.count)]
for process in processes:
    process.stdout.readline.return_value = '43210 43211 43212 43213 43214\n'
    process.poll.return_value = None

def iptables(index, args):
    if index == 1 and args[5] == '-I' and args[10] == '192.168.247.12':
        raise subprocess.CalledProcessError(1, 'iptables')

network.command.side_effect = iptables
controller = lobby.LobbySearchRelay(network)
with patch.object(lobby.subprocess, 'Popen', side_effect=processes) as spawn, \
        patch.object(lobby.select, 'select', return_value=([True], [], [])):
    controller.start()
hosts = [network.address(index) for index in range(network.count)] + ['127.0.0.1']
assert [call.args[0][:2] for call in spawn.call_args_list] == [['namespace', str(i)] for i in range(4)]
assert all(call.args[0][-5:] == hosts for call in spawn.call_args_list)
assert list(controller.players) == [0, 2, 3] and processes[1].terminate.called
for index, (_, rules) in controller.players.items():
    assert [rule[4] for rule in rules] == hosts
    assert [rule[-1] for rule in rules] == [f'{network.address(index)}:{43210+i}' for i in range(5)]
    assert all(rule[7:12] == ['-m', 'mark', '!', '--mark', hex(lobby.UPSTREAM_MARK)] for rule in rules)
rollback = [args for index, args in (call.args for call in network.command.call_args_list) if index == 1]
assert [args[5] for args in rollback] == ['-I', '-I', '-D']
assert rollback[-1][6:] == rollback[0][6:]
_, rules = controller.players[0]
processes[0].poll.return_value = 1
controller.poll()
assert list(controller.players) == [2, 3]
assert network.command.call_args.args == (0, ['iptables', '-w', '2', '-t', 'nat', '-D', *rules[0]])
controller.close()
assert not controller.players

# A guest PC owns only J2/J3. The loopback listeners still follow global
# player order and the child talks to port 9900 without marks or NAT.
network = MagicMock(count=3, indices=range(1, 3))
network.address.side_effect = lambda index: f'192.168.247.{11 + index}'
network.child_prefix.side_effect = lambda index: ['namespace', str(index)]
processes = [MagicMock() for _ in network.indices]
for proc in processes:
    proc.stdout.readline.return_value = '42101 42102 42103'
    proc.poll.return_value = None
controller = lobby.LobbySearchRelay(network, use_plugin=True)
with patch.object(lobby.subprocess, 'Popen', side_effect=processes) as spawn, \
        patch.object(lobby.select, 'select', return_value=([True], [], [])):
    controller.start()
assert controller.ports == {i: (42101, 42102, 42103) for i in network.indices}
for call in spawn.call_args_list:
    assert call.args[0][-4:] == ['127.0.0.1', *(network.address(i) for i in range(3))]
processes[0].poll.return_value = 1
controller.poll()
assert set(controller.ports) == {2}
controller.close()
assert not controller.ports
network.command.assert_not_called()
print('Underground 2: search masks, TCP relay with and without NAT, rollback and cleanup verified.')
