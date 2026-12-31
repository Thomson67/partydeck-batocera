"""Authenticated UDP front door for password-protected FH2 rooms.

Only the gateway is reachable via playit. The unmodified game, activity relay and
Voice use loopback. Authentication covers each datagram, not just the first join.
This is access control and integrity, not encryption of game traffic.
"""

import hashlib
import hmac
import json
import os
import secrets
import select
import socket
import struct
import threading
import time
from dataclasses import dataclass, field

from partydeck_i18n import tr

LOOP = "127.0.0.1"
HANDOFF = "PARTYDECK_FH2_ROOM_FD"
ROUTE = "PARTYDECK_FH2_ROOM_ROUTE"
UP, DOWN, CHECK, ACK = b"PDL1>", b"PDL1<", b"PDL1?", b"PDL1!"
HEADER = struct.Struct("!5s12sQ")
MAX_PACKET = 16384
MAC = 16


@dataclass(frozen=True)
class Ticket:
    salt: bytes
    key: bytes = field(repr=False)


def derive(password, salt=None):
    if not password and salt is None:
        return None
    if not 8 <= len(password) <= 64 or not password.isprintable() or not password.strip():
        raise ValueError(tr("Choisissez entre 8 et 64 caractères."))
    if salt is None:
        salt = secrets.token_bytes(16)
    if len(salt) != 16:
        raise ValueError(tr("Ce salon a changé. Actualisez la liste."))
    try:
        key = hashlib.scrypt(
            password.encode(),
            salt=b"PartyDeck FH2 v1" + salt,
            n=131072,
            r=8,
            p=1,
            maxmem=256 * 1024 * 1024,
            dklen=32,
        )
    except (AttributeError, ValueError, MemoryError) as error:
        raise ValueError(tr("Protection indisponible sur ce PC.")) from error
    return Ticket(salt, key)


def signed(key, packet):
    return packet + hmac.digest(key, packet, "sha256")[:MAC]


def valid(key, packet):
    return len(packet) > MAC and hmac.compare_digest(signed(key, packet[:-MAC]), packet)


def connected_udp(target):
    """Let the OS choose the source for password checks, game and Voice.

    The guest's target is the remote tunnel. Forcing a loopback source here
    strands its packets. The host's target is its private relay on loopback.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(target)
        return sock
    except Exception:
        sock.close()
        raise


def verify(password, info, target):
    ticket = derive(password, bytes.fromhex(info.salt))
    nonce = secrets.token_bytes(24)
    request = signed(ticket.key, CHECK + nonce)
    expected = signed(ticket.key, ACK + nonce)
    try:
        with connected_udp(target) as sock:
            sock.settimeout(0.55)
            for _ in range(3):
                sock.send(request)
                try:
                    if hmac.compare_digest(expected, sock.recv(256)):
                        return ticket
                except socket.timeout:
                    pass
    except OSError:
        pass
    raise ValueError(tr("Mot de passe incorrect ou salon indisponible."))


def handoff(env, digest, ticket, guest):
    """Pass only derived material through an anonymous fd, never in argv, profile or env."""
    env.pop(HANDOFF, None)
    env.pop(ROUTE, None)
    if not ticket:
        return
    import fcntl

    fd = os.memfd_create("partydeck-room", os.MFD_CLOEXEC)
    try:
        os.write(fd, ticket.salt + ticket.key)
        # Bash reserves low descriptors for locking, logging and launch errors.
        copy = fcntl.fcntl(fd, fcntl.F_DUPFD, 20)
        os.set_inheritable(copy, True)
        env[HANDOFF] = f"{digest}/{int(guest)}/{copy}"
    finally:
        os.close(fd)


def take(env, digest, guest):
    raw = env.pop(HANDOFF, None)
    env.pop(ROUTE, None)
    if raw is None:
        return
    try:
        name, role, number = raw.split("/")
        fd = int(number)
        if name != digest or role != str(int(guest)) or fd < 20:
            raise ValueError
        with os.fdopen(fd, "rb") as stream:
            if os.fstat(fd).st_size != 48:
                raise ValueError
            data = os.pread(stream.fileno(), 49, 0)
        if len(data) != 48:
            raise ValueError
        return Ticket(data[:16], data[16:])
    except (ValueError, OSError) as exc:
        raise ValueError(tr("Protection indisponible sur ce PC.")) from exc


class Channel:
    def __init__(self, identity, addr, sock):
        self.identity, self.addr, self.sock = identity, addr, sock
        self.last = time.monotonic()
        self.sent = self.highest = self.seen = 0

    def packet(self, key, direction, payload):
        self.sent += 1
        return signed(key, HEADER.pack(direction, self.identity, self.sent) + payload)

    def accept(self, number):
        # Allow out-of-order delivery in a bounded window, once per sequence.
        if not number or number <= self.highest - 256:
            return False
        if number > self.highest:
            shift = number - self.highest
            self.seen = (self.seen << shift) & ((1 << 256) - 1) if shift < 256 else 0
            self.highest = number
        bit = 1 << (self.highest - number)
        if self.seen & bit:
            return False
        self.seen |= bit
        self.last = time.monotonic()
        return True


def udp(port=0):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((LOOP, port))
        sock.setblocking(False)
        return sock
    except Exception:
        sock.close()
        raise


class Gateway:
    def __init__(self, ticket, target, *, host, port=0):
        self.ticket, self.target, self.host = ticket, target, host
        self.sock = udp(port)
        self.port = self.sock.getsockname()[1]
        self.stop = threading.Event()
        self.channels = {}
        self.retired = set()
        self.status = None
        self.next_query = 0
        self.reported_error = False
        self.game_reply = False
        self.thread = threading.Thread(target=self.run, name="fh2-room", daemon=True)

    def start(self):
        try:
            if self.host:
                self.status = udp()
                self.status.connect(self.target)
            self.thread.start()
        except Exception:
            self.close()
            raise
        return self

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=1)
        for channel in self.channels.values():
            channel.sock.close()
        self.sock.close()
        if self.status:
            self.status.close()

    def channel(self, identity, addr):
        if identity in self.channels:
            return self.channels[identity]
        if identity in self.retired or len(self.retired) >= 4096 or len(self.channels) >= 48:
            return None
        sock = connected_udp(self.target)
        try:
            sock.setblocking(False)
            c = Channel(identity if self.host else secrets.token_bytes(12), addr, sock)
            self.channels[identity] = c
            return c
        except Exception:
            sock.close()
            raise

    def receive(self, data, addr):
        if not data or len(data) > MAX_PACKET:
            return
        if not self.host:
            c = self.channel(addr, addr)
            if c:
                c.sock.send(c.packet(self.ticket.key, UP, data))
            return
        if data == b"FH2O?":
            now = time.monotonic()
            if now >= self.next_query:
                self.next_query = now + 0.25
                self.status.send(data)
            if self.latest and self.latest[0] > now:
                self.sock.sendto(self.latest[1], addr)
            else:
                if len(self.waiters) < 64:
                    self.waiters.add(addr)
            return
        if not valid(self.ticket.key, data):
            return
        if data.startswith(CHECK) and len(data) == 5 + 24 + MAC:
            self.sock.sendto(signed(self.ticket.key, ACK + data[5:-MAC]), addr)
            return
        if not data.startswith(UP) or len(data) <= HEADER.size + MAC:
            return
        _, identity, number = HEADER.unpack_from(data)
        c = self.channel(identity, addr)
        if c and c.accept(number):
            c.addr = addr
            c.sock.send(data[HEADER.size : -MAC])

    def reply(self, c, data):
        if self.host:
            packet = c.packet(self.ticket.key, DOWN, data)
        else:
            if (
                not data.startswith(DOWN)
                or len(data) <= HEADER.size + MAC
                or not valid(self.ticket.key, data)
            ):
                return
            _, identity, number = HEADER.unpack_from(data)
            if identity != c.identity or not c.accept(number):
                return
            packet = data[HEADER.size : -MAC]
        self.sock.sendto(packet, c.addr)
        if not self.host and not self.game_reply and not packet.startswith((b"PDV2", b"FH2O!")):
            self.game_reply = True
            print("PartyDeck FH2 · protected guest · game reply received", flush=True)

    def advertise(self):
        data = self.status.recv(4097)
        if not data.startswith(b"FH2O!") or len(data) > 4096:
            return
        info = json.loads(data[5:])
        if not isinstance(info, dict):
            return
        safe = {
            k: info[k] for k in ("players", "roadtrip", "max", "voice") if type(info.get(k)) is int
        }
        safe["lock"] = self.ticket.salt.hex()
        response = b"FH2O!" + json.dumps(safe, separators=(",", ":")).encode()
        self.latest = time.monotonic() + 2, response
        while self.waiters:
            self.sock.sendto(response, self.waiters.pop())

    def run(self):
        self.latest = None
        self.waiters = set()
        expire = 0
        while not self.stop.is_set():
            now = time.monotonic()
            if now >= expire:
                expire = now + 5
                for identity, c in list(self.channels.items()):
                    if now - c.last > 180:
                        self.channels.pop(identity).sock.close()
                        if self.host:
                            self.retired.add(identity)
            by_socket = {c.sock: c for c in self.channels.values()}
            reads = [self.sock, *by_socket]
            if self.status:
                reads.append(self.status)
            for sock in select.select(reads, [], [], 0.08)[0]:
                try:
                    if sock is self.sock:
                        self.receive(*sock.recvfrom(MAX_PACKET + 1))
                    elif sock is self.status:
                        self.advertise()
                    else:
                        self.reply(by_socket[sock], sock.recv(MAX_PACKET + 1))
                except (BlockingIOError, ValueError, RecursionError):
                    continue
                except OSError as exc:
                    if not self.host and not self.reported_error:
                        self.reported_error = True
                        print(
                            f"PartyDeck FH2 · protected guest · UDP errno={exc.errno}", flush=True
                        )


def activate(cleanup, profile, digest):
    """Run on Batocera outside Wine. Only the tunnel gateway sees UDP 5101."""
    import partydeck_fh2 as fh
    from partydeck_fh2_online import public_endpoint

    server = profile[fh.ADAPTER]["server"]
    ticket = take(os.environ, digest, bool(server))
    if ticket is None:
        return
    if server:
        target = public_endpoint(server)
        if not target:
            raise ValueError(tr("Ce salon a changé. Actualisez la liste."))
        bridge = Gateway(ticket, target, host=False).start()
        port = bridge.port
    else:
        if os.environ.get(fh.HOST_REQUEST, "").partition("/")[0] != digest:
            raise ValueError(tr("Protection indisponible sur ce PC."))
        # Reserve a separate port for the game's own loopback TCP/UDP services.
        with udp() as probe, socket.socket(socket.AF_INET, socket.SOCK_STREAM) as tcp:
            port = probe.getsockname()[1]
            tcp.bind((LOOP, port))
            bridge = Gateway(ticket, (LOOP, port), host=True, port=fh.PORT).start()
    cleanup.callback(bridge.close)
    os.environ[ROUTE] = f"{digest}/{int(bool(server))}/{port}"
    cleanup.callback(os.environ.pop, ROUTE, None)


def local_port(digest, guest):
    value = os.environ.get(ROUTE)
    if not value:
        return 0
    name, role, port = value.split("/")
    if (
        name != digest
        or role != str(int(guest))
        or not 1024 <= int(port) <= 65535
        or int(port) == 5101
    ):
        raise ValueError(tr("Protection indisponible sur ce PC."))
    return int(port)
