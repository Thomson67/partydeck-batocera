"""Real loopback GNS over the room UDP endpoint. No game, account or audio hardware."""

import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_fh2_lock as lock
import partydeck_voice as voice
import voice_fixture
from partydeck_voice_hub import LOOP, VoiceHub, invitation, question
from partydeck_voice_online import Channel, fh2_settings


def seat(user):
    return SimpleNamespace(user=user, is_bot=False, finalised=True)


def world():
    return SimpleNamespace(peers={}, mu=threading.RLock())


def wait_for(predicate, timeout=5):
    until = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > until:
            raise TimeoutError("Voice state transition timed out")
        time.sleep(0.025)


class Automatic(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.stack = stack
        self.game = self.udp()
        self.free, self.trip = world(), world()
        self.free.peers = {1: seat(101), 2: seat(102)}
        self.trip.peers = {3: seat(103)}
        self.hub = SimpleNamespace(
            sock=self.game, worlds={"freeroam": self.free, "roadtrip": self.trip}
        )
        self.voice = VoiceHub(self.hub, 101)
        stack.callback(self.voice.close)
        self.done = threading.Event()
        self.errors = []
        self.enabled = True
        self.game_traffic = 0
        self.thread(self.dispatch)
        stack.callback(self.done.set)

    def tearDown(self):
        self.stack.close()
        if self.errors:
            raise self.errors[0]

    def udp(self):
        sock = self.stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind((LOOP, 0))
        sock.settimeout(0.1)
        return sock

    def thread(self, func):
        def serve():
            try:
                func()
            except Exception as error:
                self.errors.append(error)

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        self.stack.callback(t.join, 2)
        self.stack.callback(self.done.set)

    def dispatch(self):
        while not self.done.is_set():
            try:
                packet, address = self.game.recvfrom(65536)
            except TimeoutError:
                continue
            if packet == b"FH2O?":
                response = {"players": 2, "max": 11}
                if self.enabled:
                    response["voice"] = 2
                self.game.sendto(b"FH2O!" + json.dumps(response).encode(), address)
            elif packet.startswith(b"PDV2"):
                self.voice.receive(packet, address)
            else:
                self.game_traffic += 1
                self.game.sendto(packet, address)

    def tunnel(self):
        # One externally visible UDP endpoint per test client. No extra voice port.
        sock = self.udp()
        target = self.game.getsockname()

        def relay():
            client = None
            while not self.done.is_set():
                try:
                    data, peer = sock.recvfrom(65536)
                except TimeoutError:
                    continue
                if peer == target:
                    sock.sendto(data, client)
                else:
                    client = peer
                    sock.sendto(data, target)

        self.thread(relay)
        return sock.getsockname()

    def ask(self, user, sock):
        nonce = os.urandom(16)
        sock.sendto(question(user, nonce), self.game.getsockname())
        try:
            return invitation(user, nonce, sock.recv(512))
        except TimeoutError:
            return None

    def test_activity_and_departure(self):
        host, guest = self.udp(), self.udp()
        self.assertIsNone(self.ask(102, guest))
        key = self.ask(101, host)
        self.assertIsNotNone(key)
        self.assertIsNone(self.ask(103, guest))
        self.assertIsNone(self.ask(999, guest))
        self.free.peers[2].is_bot = True
        self.assertIsNone(self.ask(102, guest))
        self.free.peers[2].is_bot = False
        self.free.peers[2].finalised = False
        self.assertIsNone(self.ask(102, guest))
        self.free.peers[2].finalised = True
        self.assertEqual(self.ask(102, guest), key)
        self.free.peers.pop(2)
        wait_for(lambda: not self.voice.guests)
        self.assertIsNone(self.ask(102, guest))
        self.trip.peers[1] = self.free.peers.pop(1)
        new = self.ask(101, host)
        self.assertTrue(new and new != key)
        self.assertEqual(self.ask(103, guest), new)
        self.trip.peers.pop(1)
        wait_for(lambda: self.voice.room is None)
        self.assertFalse(self.voice.guests)

    def test_legacy_and_late_join(self):
        self.enabled = False
        self.free.peers.pop(2)
        host = self.udp()
        self.assertIsNotNone(self.ask(101, host))
        events = []
        channel = Channel(self.tunnel(), 102, False)
        self.thread(lambda: channel.serve(self.done, lambda key, _: events.append(key)))
        time.sleep(0.3)
        self.assertFalse(events)
        self.enabled = True
        self.free.peers[2] = seat(102)
        self.thread(lambda: self.renew(host))
        wait_for(lambda: bool(events))
        self.assertEqual(events[0], self.voice.room)
        self.free.peers.pop(2)
        wait_for(lambda: events[-1] is None, 6)

    def renew(self, host):
        while not self.done.wait(0.6):
            self.ask(101, host)

    def protected_guest(self):
        ticket = lock.derive("test room 67")
        host = lock.Gateway(ticket, self.game.getsockname(), host=True).start()
        self.stack.callback(host.close)
        guest = lock.Gateway(ticket, host.sock.getsockname(), host=False).start()
        self.stack.callback(guest.close)
        return guest.sock.getsockname()

    def test_protected_guest_waits_for_free_roam(self):
        from partydeck_fh2_online import INI

        target = self.protected_guest()
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        player = root / "game" / "j1"
        path = player / "fh2" / INI
        path.parent.mkdir(parents=True)
        path.write_text(
            "[xbl]\nXuid=102\n[PartyDeck]\nInternetJoin=1\nVoice=2\n"
            f"Relay={target[0]}:{target[1]}\n",
            encoding="utf-16",
        )
        voice.save(root, dict(online="listen"))
        self.free.peers[2].finalised = False
        host = self.udp()
        key = self.ask(101, host)
        self.assertIsNotNone(key)
        checked = threading.Event()
        receive = self.voice.receive

        def after_check(packet, address):
            receive(packet, address)
            checked.set()

        env = {lock.ROUTE: f"game/1/{target[1]}", "DISPLAY": ":1"}
        with (
            patch.dict(os.environ, env),
            patch.object(voice, "prepare"),
            patch.object(voice, "process") as start,
            patch.object(self.voice, "receive", after_check),
        ):
            start.return_value.poll.return_value = None
            with ExitStack() as cleanup:
                voice.attach(
                    cleanup,
                    root,
                    dict(play_mode="online", adapter="fh2"),
                    None,
                    internet_host=False,
                    player=player,
                    pads=["pad2"],
                    screen=(0, 0, 1920, 1080),
                )
                self.assertTrue(checked.wait(3))
                self.assertFalse(self.voice.guests)
                start.assert_not_called()
                game = self.udp()
                game.sendto(b"free roam", target)
                self.assertEqual(game.recv(1024), b"free roam")
                with self.free.mu:
                    self.free.peers[2].finalised = True
                wait_for(lambda: start.called)
                start.assert_called_once()
                args = start.call_args.args
                self.assertEqual(args[2:6], ("listen", False, LOOP, key))
                if sys.platform == "linux":
                    self.assertEqual(args[1]["_overlay"]["pads"], ["pad2"])

    def test_current_launch(self):
        from partydeck_fh2_online import INI

        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        path = root / "fh2" / INI
        path.parent.mkdir(parents=True)
        path.write_text(
            "[xbl]\nXuid=102\n[PartyDeck]\nInternetJoin=2\nVoice=2\nRelay=93.184.216.34:32123\n",
            encoding="utf-16",
        )
        stat = path.stat()
        self.assertIsNone(fh2_settings(root, (stat.st_ino, stat.st_mtime_ns), False))
        self.assertIsNone(fh2_settings(root, None, True))
        self.assertEqual(fh2_settings(root, None, False), (("93.184.216.34", 32123), 102))
        cfg = voice.save(root, dict(online="listen"))
        self.assertEqual(cfg["connection"], "room")
        self.assertFalse(cfg["address"] or cfg["code"])
        with patch.object(voice, "prepare"), patch("partydeck_voice_online.follow") as follow:
            with ExitStack() as cleanup:
                session = voice.attach(
                    cleanup,
                    root,
                    dict(play_mode="online", adapter="fh2"),
                    None,
                    internet_host=False,
                    player=root,
                )
                session.thread.join(2)
            follow.assert_called_once()
        legacy = voice.validate(dict(online="talk", code=voice.new_code()))
        self.assertEqual(legacy["connection"], "private")

    def test_multiplexed_audio(self):
        tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        libs = Path(os.environ["PARTYDECK_VOICE_LIB"]) if os.name == "nt" else voice.prepare(tmp)
        children = {}
        logs = [self.stack.enter_context(tempfile.TemporaryFile()) for _ in range(3)]
        self.free.peers[3] = self.trip.peers.pop(3)
        # Set up both transports before starting the timed audio probes.
        targets = self.game.getsockname(), self.tunnel(), self.protected_guest()

        def run(i):
            channel = Channel(targets[i], 101 + i, i == 0)

            def connect(key, port):
                if key is not None and i not in children:
                    children[i] = voice_fixture.process(
                        libs,
                        voice.DEFAULTS,
                        "talk",
                        i == 0,
                        LOOP,
                        key,
                        "Test",
                        room_port=port,
                        output=logs[i],
                        seconds=4,
                        probe=True,
                    )

            self.thread(lambda: channel.serve(self.done, connect))

        try:
            run(0)
            wait_for(lambda: 0 in children)
            time.sleep(0.45)
            run(1)
            run(2)
            wait_for(lambda: len(children) == 3)
            other = self.udp()
            for i in range(20):
                frame = b"game" + bytes([i])
                other.sendto(frame, self.game.getsockname())
                self.assertEqual(other.recv(1024), frame)
                time.sleep(0.05)
            self.assertEqual(self.game_traffic, 20)
            for i, log in enumerate(logs):
                child = children[i]
                child.wait(timeout=12)
                log.seek(0)
                data = log.read().decode(errors="replace")
                self.assertEqual(child.returncode, 0, data)
                result = json.loads(data.splitlines()[-1])
                self.assertEqual(result["sources"], 2)
                self.assertGreater(result["decoded"], 280)
                self.assertEqual(result["invalid"], 0)
                print("Voice over room UDP", i, result["decoded"], "frames decoded")
        finally:
            self.done.set()
            for child in list(children.values()):
                voice.stop(child)


if __name__ == "__main__":
    unittest.main()
