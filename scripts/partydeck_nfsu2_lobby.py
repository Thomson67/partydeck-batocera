"""Broaden Underground 2's game searches within a PartyDeck session."""
import asyncio
from contextlib import AsyncExitStack
import re
import select
import socket
import struct
import subprocess
import sys
from pathlib import Path

from partydeck_i18n import tr
from partydeck_nfsu2 import PORT

# The original server compares requested flags under these masks. Keep
# private and in-progress games hidden, as the stock browser does.
# Protocol reference: th0mk/nfsu2-web, online lobby game_search and aries.rs.
SEARCH_FIELDS = {
    b'CUSTFLAGS': b'0',
    b'CUSTMASK': b'256',
    b'SYSFLAGS': b'0',
    b'SYSMASK': b'524288',
}
HEADER_SIZE = 12
MAX_FRAME = 8192
UPSTREAM_MARK = 0x5044
TAG = re.compile(rb'[a-zA-Z0-9~+@#$%]{1,4}\x00*')


def broaden_search(frame):
    if frame[:8] != b'gsea\0\0\0\0' or not frame.endswith(b'\0'):
        return frame
    fields = frame[HEADER_SIZE:-1].splitlines(keepends=True)
    updated = []
    found = set()
    for field in fields:
        name, _, value = field.partition(b'=')
        if name in SEARCH_FIELDS:
            match = re.fullmatch(rb'[+-]?[0-9]+(\r?\n)?', value)
            if name in found or not match:
                return frame
            found.add(name)
            field = name + b'=' + SEARCH_FIELDS[name] + (match[1] or b'')
        updated.append(field)
    if found != SEARCH_FIELDS.keys():
        return frame
    body = b''.join(updated) + b'\0'
    return frame[:8] + struct.pack('!I', HEADER_SIZE + len(body)) + body


class SearchStream:
    """Handle fragmented TCP frames and pass unknown framing through."""

    def __init__(self, on_rewrite=None):
        self.on_rewrite = on_rewrite
        self.pending = bytearray()
        self.passthrough = False

    def feed(self, data):
        if self.passthrough:
            return data
        self.pending.extend(data)
        output = bytearray()
        while len(self.pending) >= HEADER_SIZE:
            size, = struct.unpack_from('!I', self.pending, 8)
            if not HEADER_SIZE <= size <= MAX_FRAME or not TAG.fullmatch(self.pending[:4]):
                self.passthrough = True
                output.extend(self.finish())
                break
            if len(self.pending) < size:
                break
            frame = bytes(self.pending[:size])
            updated = broaden_search(frame)
            if updated != frame and self.on_rewrite is not None:
                self.on_rewrite()
            output.extend(updated)
            del self.pending[:size]
        return bytes(output)

    def finish(self):
        pending = bytes(self.pending)
        self.pending.clear()
        return pending


async def copy_stream(reader, writer, search=None):
    while data := await reader.read(MAX_FRAME):
        writer.write(search.feed(data) if search else data)
        await writer.drain()
    if search:
        writer.write(search.finish())
    writer.write_eof()
    await writer.drain()


async def relay(client, downstream, destination, mark, on_rewrite=None):
    upstream = None
    jobs = []
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        try:
            if mark:
                connection.setsockopt(socket.SOL_SOCKET, getattr(socket, 'SO_MARK', 36), mark)
            connection.setblocking(False)
            await asyncio.wait_for(asyncio.get_running_loop().sock_connect(connection, destination), 5)
            server, upstream = await asyncio.open_connection(sock=connection)
            jobs = [asyncio.create_task(copy_stream(client, upstream, SearchStream(on_rewrite))),
                    asyncio.create_task(copy_stream(server, downstream))]
            await asyncio.gather(*jobs)
        except (OSError, TimeoutError):
            pass
        finally:
            for job in jobs:
                job.cancel()
            if jobs:
                await asyncio.gather(*jobs, return_exceptions=True)
            for writer in (downstream, upstream):
                if writer is not None:
                    writer.close()


async def serve(address, *hosts):
    # Only the iptables backend needs marked sockets to avoid forwarding
    # upstream connections back to the relay.
    mark = 0 if address == '127.0.0.1' else UPSTREAM_MARK
    if mark:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, getattr(socket, 'SO_MARK', 36), mark)
    logged = False

    def on_rewrite():
        nonlocal logged
        if not logged:
            print(tr('Underground 2 {p0} : demande de liste élargie transmise au serveur.', p0=address),
                  file=sys.stderr, flush=True)
            logged = True

    async with AsyncExitStack() as stack:
        servers = []
        for host in hosts:
            server = await asyncio.start_server(
                lambda client, writer, host=host: relay(client, writer, (host, PORT), mark, on_rewrite),
                address, 0)
            servers.append(await stack.enter_async_context(server))
        print(*(server.sockets[0].getsockname()[1] for server in servers), flush=True)
        await asyncio.gather(*(server.serve_forever() for server in servers))


class LobbySearchRelay:
    """Own the listeners and TCP redirections in each player namespace."""

    def __init__(self, network, *, use_plugin=False):
        self.network = network
        self.use_plugin = use_plugin
        self.ports = {}
        self.players = {}

    def start(self):
        # A player can join any private peer or use the server in their own
        # namespace. A separate local listener keeps each original destination.
        addresses = [self.network.address(index) for index in range(self.network.count)]
        hosts = addresses if self.use_plugin else [*addresses, '127.0.0.1']
        for index in getattr(self.network, 'indices', range(len(addresses))):
            address = '127.0.0.1' if self.use_plugin else addresses[index]
            process = None
            try:
                command = [sys.executable, __file__, address, *hosts]
                process = subprocess.Popen(self.network.child_prefix(index) + command,
                                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                           text=True)
                if not select.select([process.stdout], [], [], 3)[0]:
                    raise RuntimeError('relay startup timed out')
                ports = [int(port) for port in process.stdout.readline().split()]
                if len(ports) != len(hosts) or len(set(ports)) != len(ports) or not all(1024 <= port <= 65535 and port != PORT for port in ports):
                    raise ValueError('invalid relay ports')
                rules = []
                self.players[index] = process, rules
                if self.use_plugin:
                    self.ports[index] = tuple(ports)
                else:
                    for host, port in zip(hosts, ports):
                        rule = ['OUTPUT', '-p', 'tcp', '-d', host, '--dport', str(PORT),
                                '-m', 'mark', '!', '--mark', hex(UPSTREAM_MARK),
                                '-j', 'DNAT', '--to-destination', f'{address}:{port}']
                        self.network.command(index, ['iptables', '-w', '2', '-t', 'nat', '-I', *rule])
                        rules.append(rule)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                if index in self.players:
                    self.remove(index)
                elif process is not None:
                    self.stop_process(process)
                print(tr('Underground 2 J{p0} : recherche de tous les types indisponible ({p1}).',
                         p0=index + 1, p1=error), flush=True)
            else:
                print(tr('Underground 2 J{p0} : recherche sur tous les types activée.',
                         p0=index + 1), flush=True)

    @staticmethod
    def stop_process(process):
        if process.stdout is not None:
            process.stdout.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def remove(self, index):
        self.ports.pop(index, None)
        process, rules = self.players.pop(index)
        try:
            for rule in reversed(rules):
                try:
                    self.network.command(index, ['iptables', '-w', '2', '-t', 'nat', '-D', *rule])
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    print(tr('Underground 2 J{p0} : retrait de la recherche élargie impossible ({p1}).',
                             p0=index + 1, p1=error), flush=True)
        finally:
            self.stop_process(process)

    def poll(self):
        for index, (process, _) in list(self.players.items()):
            if process.poll() is not None:
                self.remove(index)

    def close(self):
        for index in list(self.players):
            self.remove(index)


if __name__ == '__main__':
    asyncio.run(serve(*sys.argv[1:]))
