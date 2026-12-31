"""Exercise protected rooms. Packets stay on loopback, route lookup sends nothing."""

import os
import socket
import sys
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_fh2 as fh
import partydeck_fh2_lock as lock
import partydeck_fh2_online as net


class Rooms(unittest.TestCase):
    def setUp(self):
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        self.relay = self.local()
        self.messages = []
        done = threading.Event()

        def echo():
            self.relay.settimeout(0.1)
            while not done.is_set():
                try:
                    data, addr = self.relay.recvfrom(65536)
                except socket.timeout:
                    continue
                if data == b"FH2O?":
                    reply = b'FH2O!{"max":12,"players":2,"roadtrip":1,"voice":2,"room":"Club 67","extra":"private"}'
                else:
                    self.messages.append((data, addr))
                    reply = b"reply" + data
                self.relay.sendto(reply, addr)

        worker = threading.Thread(target=echo, daemon=True)
        worker.start()
        stack.callback(worker.join, 2)
        stack.callback(done.set)
        self.password = "0X7Z"
        self.ticket = lock.derive(self.password)
        self.host = self.gateway(self.ticket, self.relay.getsockname(), True)
        self.end = self.host.sock.getsockname()

    def gateway(self, ticket, target, host):
        gate = lock.Gateway(ticket, target, host=host).start()
        self.stack.callback(gate.close)
        return gate

    def local(self):
        s = self.stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        s.bind((lock.LOOP, 0))
        s.settimeout(1)
        return s

    def test_password_room(self):
        with patch.object(net, "public_endpoint", return_value=self.end):
            info = net.status("lobby.ply.gg:12345")
        self.assertEqual(
            (info.free, info.trip, info.voice, info.salt), (2, 1, True, self.ticket.salt.hex())
        )
        direct = self.local()
        self.assertEqual(info.room_name, "Club 67")
        direct.connect(self.end)
        direct.send(b"FH2O?")
        reply = direct.recv(4096)
        self.assertNotIn(b"private", reply)
        self.assertNotIn(self.password.encode(), reply)
        self.assertNotIn(self.ticket.key.hex().encode(), reply)
        direct.settimeout(0.2)
        for data in (b"FH2N?", b"FH2C!demo", b"PDV2test", b"game-data"):
            direct.send(data)
        with self.assertRaises(socket.timeout):
            direct.recv(4096)
        self.assertEqual(self.messages, [])
        with self.assertRaises(ValueError):
            lock.verify("0428", info, self.end)
        ticket = lock.verify(self.password, info, self.end)
        self.assertEqual(ticket, self.ticket)
        guest = self.gateway(ticket, self.end, False)
        game, voice = self.local(), self.local()
        for client, body in ((game, b"free roam"), (voice, b"PDV2voice"), (game, b"road trip")):
            client.sendto(body, guest.sock.getsockname())
            self.assertEqual(client.recv(4096), b"reply" + body)
        self.assertEqual(self.messages[0][1], self.messages[2][1])
        self.assertNotEqual(self.messages[0][1], self.messages[1][1])
        self.assertEqual(len(self.host.channels), 2)
        self.assertEqual(len(self.messages), 3)

    def test_guest_route(self):
        # A UDP connect selects a source without transmitting a datagram. The
        # documentation address stands in for the remote playit endpoint.
        target = ("192.0.2.1", 5101)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            try:
                probe.connect(target)
            except OSError:
                self.skipTest("No outbound IPv4 route on this test machine")
            source = probe.getsockname()[0]
        self.assertNotEqual(source, lock.LOOP)
        guest = lock.Gateway(self.ticket, target, host=False)
        self.stack.callback(guest.close)
        self.assertEqual(guest.sock.getsockname()[0], lock.LOOP)
        self.assertEqual(self.host.sock.getsockname()[0], lock.LOOP)
        for port in (5100, 48437):
            client = (lock.LOOP, port)
            channel = guest.channel(client, client)
            self.assertEqual(channel.sock.getsockname()[0], source)
            self.assertEqual(channel.sock.getpeername(), target)
        self.assertEqual(len(guest.channels), 2)

    def test_sequence_and_confirmation(self):
        p = lock.Channel(b"012345678901", None, None)
        self.assertTrue(p.accept(2))
        self.assertTrue(p.accept(1))
        self.assertFalse(p.accept(2))
        self.assertTrue(p.accept(512))
        self.assertFalse(p.accept(1))
        self.assertIsNone(lock.derive(""))
        self.assertIsNotNone(lock.derive("X" * 64))
        for invalid in ("a", "ab", "abc", " " * 4, "too\nlong!", "X" * 65):
            with self.assertRaises(ValueError):
                lock.derive(invalid)
        self.assertNotIn(self.ticket.key.hex(), repr(self.ticket))

    @unittest.skipUnless(sys.platform == "linux", "Linux anonymous descriptor")
    def test_handoff(self):
        env = {}
        lock.handoff(env, "game", self.ticket, True)
        self.assertNotIn(self.ticket.key.hex(), repr(env))
        self.assertNotIn(self.password, repr(env))
        self.assertEqual(lock.take(env, "game", True), self.ticket)
        self.assertFalse(env)
        with patch.dict(os.environ, {}, clear=True), ExitStack() as session:
            os.environ[fh.HOST_REQUEST] = "game/roadtrip/public"
            lock.handoff(os.environ, "game", self.ticket, False)
            with patch.object(fh, "PORT", 0):
                lock.activate(session, {"fh2": {"server": ""}}, "game")
            self.assertNotIn(lock.HANDOFF, os.environ)
            self.assertGreater(lock.local_port("game", False), 1024)
            with self.assertRaises(ValueError):
                lock.local_port("other", False)


if __name__ == "__main__":
    unittest.main()
