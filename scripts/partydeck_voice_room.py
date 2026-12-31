"""Pair opt-in voice peers without publishing addresses or codes to a directory."""

import hmac
import secrets
import socket
import time

CONTROL = 48438
HELLO = b"PDV1?"
REPLY = b"PDV1!"


def route(peer):
    # Select the actual LAN interface, not Wine's virtual interface.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((peer, CONTROL))
        return probe.getsockname()[0]


def sign(key, message):
    return hmac.digest(key, message, "sha256")


class Meeting:
    """A fresh session nonce prevents an old room invitation from starting audio."""

    def __init__(self, host, target, key, *, port=CONTROL):
        self.host = host
        self.key = key
        self.port = port
        self.target = target
        self.nonce = secrets.token_bytes(16)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        try:
            if host:
                self.sock.bind(("", port))
            elif not target:
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:
            self.sock.close()
            raise
        self.next_send = 0

    def close(self):
        self.sock.close()

    def poll(self, admit):
        if not self.host and time.monotonic() >= self.next_send:
            self.next_send = time.monotonic() + 1
            query = HELLO + self.nonce
            self.sock.sendto(
                query + sign(self.key, query), (self.target or "255.255.255.255", self.port)
            )
        for _ in range(12):
            try:
                packet, (peer, port) = self.sock.recvfrom(128)
            except (BlockingIOError, ConnectionResetError):
                return
            if self.target and peer != self.target:
                continue
            if self.host:
                if len(packet) != 53 or not packet.startswith(HELLO):
                    continue
                if not hmac.compare_digest(packet[-32:], sign(self.key, packet[:-32])):
                    continue
                if not admit(peer):
                    continue
                answer = REPLY + packet[5:21] + self.nonce
                self.sock.sendto(answer + sign(self.key, answer), (peer, port))
                return peer, self.nonce
            if (
                port == self.port
                and len(packet) == 69
                and packet.startswith(REPLY + self.nonce)
                and hmac.compare_digest(packet[-32:], sign(self.key, packet[:-32]))
            ):
                return peer, packet[21:37]

    def wait(self, deadline, stopped):
        while time.monotonic() < deadline and not stopped():
            result = self.poll(lambda ip: True)
            if result:
                address, nonce = result
                return address, sign(self.key, b"voice-session/" + nonce)
            time.sleep(0.025)
        raise TimeoutError("Voice room unavailable")
