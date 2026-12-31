"""Small UDP voice adapter shared with Horizon Connect's embedded Python.

Only the host loads the hub. The game keeps its own socket and its normal
dispatch path. Voice uses a separate datagram type through the same tunnel.
"""

import hmac
import os
import select
import socket
import threading
import time

PREFIX = b"PDV2"
ASK = PREFIX + b"?"
INVITE = PREFIX + b"!"
FRAME = PREFIX + b"+"
LOOP = "127.0.0.1"
VOICE_PORT = 48437
LEASE = 4.0
LIMIT = 1400


def tag(player, payload):
    # Correlate with the J1 seat already in the game without sending its ID.
    # An FH2 seat is a game identifier, not a private group credential.
    return hmac.digest(str(player).encode("ascii"), payload, "sha256")


def question(player, nonce):
    return ASK + nonce + tag(player, ASK + nonce)


def invitation(player, nonce, packet):
    if (
        len(packet) == 85
        and packet.startswith(INVITE + nonce)
        and hmac.compare_digest(packet[-32:], tag(player, packet[:-32]))
    ):
        return packet[21:53]


class Guest:
    def __init__(self, address, player, peer, port):
        self.address, self.player, self.peer = address, player, peer
        self.until = time.monotonic() + LEASE
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        self.sock.connect((LOOP, port))
        self.remaining, self.reset = 160, time.monotonic() + 1

    def send(self, body, now):
        if now >= self.reset:
            self.remaining, self.reset = 160, now + 1
        if self.remaining and now < self.until:
            self.remaining -= 1
            self.sock.send(body)


class VoiceHub:
    """One local GNS endpoint per admitted guest, even behind a common NAT."""

    def __init__(self, hub, owner, port=VOICE_PORT):
        self.hub, self.owner, self.port = hub, owner, port
        self.lock = threading.Lock()
        self.guests = {}
        self.world = self.leader = None
        self.room = None
        self.owner_until = 0
        self.next_check = 0
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.pump, daemon=True)
        self.thread.start()

    @staticmethod
    def players(world):
        with world.mu:
            return {
                p.user: p for p in world.peers.values() if not p.is_bot and p.user and p.finalised
            }

    def release(self, address):
        self.guests.pop(address).sock.close()

    def clear(self):
        for addr in list(self.guests):
            self.release(addr)
        self.room = self.world = self.leader = None

    def expire(self, now):
        if self.room is None or now < self.next_check:
            return
        self.next_check = now + 0.2
        players = self.players(self.world)
        if self.owner_until <= now or players.get(self.owner) is not self.leader:
            self.clear()
            return
        for address, guest in list(self.guests.items()):
            if guest.until <= now or players.get(guest.player) is not guest.peer:
                self.release(address)

    def enroll(self, packet, address, now):
        nonce = packet[5:21]
        if hmac.compare_digest(packet, question(self.owner, nonce)):
            for world in self.hub.worlds.values():
                leader = self.players(world).get(self.owner)
                if leader is not None:
                    if self.world is not world or self.leader is not leader:
                        self.clear()
                        self.world, self.leader = world, leader
                        self.room = os.urandom(32)
                    self.owner_until = now + LEASE
                    return self.owner
            return
        if self.room is None or self.owner_until <= now:
            return
        for player, peer in self.players(self.world).items():
            if player == self.owner or not hmac.compare_digest(packet, question(player, nonce)):
                continue
            guest = self.guests.get(address)
            if guest and guest.peer is peer:
                guest.until = now + LEASE
                return player
            if (
                guest
                or len(self.guests) >= 11
                or any(g.player == player for g in self.guests.values())
            ):
                return
            self.guests[address] = Guest(address, player, peer, self.port)
            return player

    def receive(self, packet, address):
        # Called on the game thread. No DNS, blocking reads or audio here.
        try:
            now = time.monotonic()
            with self.lock:
                if packet.startswith(FRAME) and 5 < len(packet) <= 5 + LIMIT:
                    guest = self.guests.get(address)
                    if guest is not None and now < self.owner_until:
                        guest.send(packet[5:], now)
                elif len(packet) == 53 and packet.startswith(ASK):
                    player = self.enroll(packet, address, now)
                    if player is not None:
                        reply = INVITE + packet[5:21] + self.room
                        self.hub.sock.sendto(reply + tag(player, reply), address)
        except (OSError, ValueError):
            pass

    def pump(self):
        while not self.stopped.is_set():
            with self.lock:
                self.expire(time.monotonic())
                active = {g.sock: g for g in self.guests.values()}
            if not active:
                self.stopped.wait(0.025)
                continue
            try:
                ready = select.select(list(active), [], [], 0.025)[0]
            except (OSError, ValueError):
                continue
            for sock in ready:
                guest = active[sock]
                try:
                    data = sock.recv(LIMIT + 1)
                    if 0 < len(data) <= LIMIT:
                        with self.lock:
                            now = time.monotonic()
                            if self.guests.get(guest.address) is guest and now < min(
                                guest.until, self.owner_until
                            ):
                                self.hub.sock.sendto(FRAME + data, guest.address)
                except OSError:
                    pass

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=1)
        with self.lock:
            self.clear()
