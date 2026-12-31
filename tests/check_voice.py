"""Shared settings and real synthetic Opus/GNS exchanges on loopback. Never capture audio."""

import json
import os
import secrets
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import Future
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_voice as voice
import voice_fixture
import partydeck_voice_audio as audio
from partydeck_voice_panel import ROWS, Panel
from partydeck_voice_room import Meeting


class Settings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.app = SimpleNamespace(
            voice_config=voice.read(self.base),
            model=SimpleNamespace(base=self.base),
            library_pool=Mock(),
            keyboard=None,
            toast=Mock(),
        )
        devices = patch.object(
            audio,
            "devices",
            return_value={"input": ["Micro USB", "Headset"], "output": ["TV", "DAC"]},
        )
        self.devices = devices.start()
        self.addCleanup(devices.stop)
        self.app.voice_panel = self.panel = Panel(self.app)

    def test_controls(self):
        def select(row, action):
            self.panel.row = ROWS.index(row)
            self.panel.action(self.app, action)

        self.assertEqual(self.app.voice_config, voice.DEFAULTS)
        select("online", "right")
        self.assertNotIn("code", self.panel.rows())
        self.assertEqual(self.panel.cfg["code"], "")
        select("connection", "right")
        code = self.panel.cfg["code"]
        self.assertEqual(len(code), 16)
        self.assertNotIn(code[:4], self.panel.value("code"))
        select("lan", "left")
        select("input", "right")
        select("output", "left")
        select("volume", "left")
        self.assertEqual(voice.read(self.base), voice.DEFAULTS)
        self.devices.return_value = {"input": [], "output": ["DAC"]}
        select("input", "search")
        select("input", "launch")
        self.assertTrue(self.panel.warning)
        self.app.library_pool.submit.assert_not_called()
        self.devices.return_value["input"].append("Micro USB")
        select("input", "search")
        future = Future()
        self.app.library_pool.submit.return_value = future
        select("output", "launch")
        self.app.library_pool.submit.assert_called_once_with(voice.prepare, self.base)
        future.set_exception(OSError())
        self.panel.poll(self.app)
        self.assertTrue(self.panel.warning)
        self.assertEqual(voice.read(self.base), voice.DEFAULTS)
        self.app.library_pool.submit.return_value = Future()
        select("output", "launch")
        self.panel.future.set_result(None)
        self.panel.poll(self.app)
        self.assertIsNone(self.app.voice_panel)
        saved = voice.read(self.base)
        self.assertEqual(
            saved,
            dict(
                voice.DEFAULTS,
                input="Micro USB",
                output="DAC",
                volume=75,
                online="listen",
                connection="private",
                lan="talk",
                code=code,
            ),
        )
        self.assertEqual(Panel(self.app).cfg, saved)
        if os.name == "posix":
            self.assertEqual((self.base / "voice.json").stat().st_mode & 0o077, 0)
        self.assertNotEqual(voice.online_key("fh2", saved), voice.online_key("other", saved))
        self.assertEqual(voice.checked_code("abcd efgh-ijkl"), "ABCDEFGHIJKL")

    def test_indicator_and_playback_boost(self):
        panel = self.panel
        self.assertEqual(voice.validate({"badge": False})["badge_style"], "white")
        panel.row = ROWS.index("badge_style")
        for style in ("black", "dark", "light"):
            panel.action(self.app, "right")
            self.assertEqual(panel.cfg["badge_style"], style)
        panel.action(self.app, "ok")
        self.assertFalse(panel.cfg["badge"])
        panel.action(self.app, "left")
        self.assertTrue(panel.cfg["badge"])
        panel.row = ROWS.index("volume")
        for _ in range(30):
            panel.action(self.app, "right")
        panel.action(self.app, "launch")
        saved = voice.read(self.base)
        self.assertEqual((saved["volume"], saved["badge_style"]), (200, "light"))
        self.assertEqual(saved["gain"], voice.DEFAULTS["gain"])

    def test_disabled_and_invalid(self):
        self.panel.confirm(self.app)
        self.app.library_pool.submit.assert_not_called()
        with ExitStack() as stack, patch.object(voice, "prepare") as prepare:
            profile = {"adapter": "fh2", "play_mode": "online"}
            self.assertIsNone(voice.attach(stack, self.base, profile, None, internet_host=True))
            voice.save(self.base, {"online": "talk", "lan": "talk", "code": voice.new_code()})
            for mode in ("lan", "online", "split"):
                profile["play_mode"] = mode
                self.assertIsNone(voice.attach(stack, self.base, profile, None))
            prepare.assert_not_called()
        for bad in (
            {"online": "talk", "connection": "private"},
            {"connection": "invalid"},
            {"volume": True},
            {"volume": 201},
            {"badge_style": "blue"},
            {"code": "123"},
            {"address": "example.com"},
            {"lan": "yes"},
        ):
            with self.assertRaises(ValueError):
                voice.save(self.base, bad)
        path = self.base / "voice.json"
        path.write_text("{")
        self.assertEqual(voice.read(self.base), voice.DEFAULTS)
        if os.name == "posix":
            path.unlink()
            path.symlink_to(self.base / "elsewhere")
            with self.assertRaises((ValueError, OSError)):
                voice.save(self.base, {"lan": "talk"})
            self.assertFalse((self.base / "elsewhere").exists())

    def test_device_isolation(self):
        # Record the exact calls to SDL without opening any real endpoint.
        with patch.object(audio, "audio") as load:
            s = load.return_value
            s.SDL_GetNumAudioDevices.return_value = 1
            s.SDL_GetAudioDeviceName.side_effect = lambda i, capture: b"Mic" if capture else b"DAC"
            s.SDL_OpenAudioDevice.side_effect = [1, 2, 3, 4]
            cfg = dict(voice.DEFAULTS, input="Mic", output="DAC")
            listen = audio.Audio("listen", cfg)
            self.assertFalse(listen.mic)
            self.assertIsNone(listen.capture())
            listen.close()
            talk = audio.Audio("talk", cfg)
            self.assertTrue(talk.mic)
            self.assertEqual(
                [call.args[:2] for call in s.SDL_OpenAudioDevice.call_args_list],
                [(b"DAC", 0), (b"DAC", 0), (b"Mic", 1)],
            )
            talk.close()
            with self.assertRaises(OSError):
                audio.Audio("talk", dict(cfg, input="Missing"))
            self.assertEqual(s.SDL_OpenAudioDevice.call_count, 4)

    def test_session_roles_and_shutdown(self):
        cfg = voice.save(
            self.base,
            {"online": "listen", "lan": "talk", "code": voice.new_code(), "address": "192.0.2.1"},
        )
        profile = {"adapter": "fh2", "play_mode": "online"}
        with (
            patch.object(voice, "prepare", return_value=self.base) as prepare,
            patch.object(voice, "process") as run,
        ):
            run.return_value.poll.return_value = None
            for host in (False, True):
                with ExitStack() as stack:
                    session = voice.attach(stack, self.base, profile, None, internet_host=host)
                    session.thread.join(3)
                    self.assertEqual(
                        run.call_args.args[2:5], ("listen", host, "" if host else cfg["address"])
                    )
                    self.assertTrue(run.call_args.kwargs["online"])
                    prepare.assert_called_with(self.base, fetch=False)
                run.return_value.terminate.assert_called_once()
                run.reset_mock()
            event = threading.Event()
            run.side_effect = lambda *args: (event.set(), run.return_value)[1]
            link = SimpleNamespace(peer=None, host=True)
            with ExitStack() as stack:
                voice.attach(stack, self.base, dict(profile, play_mode="lan"), link)
                peer = SimpleNamespace(sock=Mock(), voice_key=secrets.token_bytes(32))
                peer.sock.getpeername.return_value = ("192.0.2.2", 1234)
                link.peer = peer
                self.assertTrue(event.wait(3))
                self.assertEqual(
                    run.call_args.args[2:6], ("talk", True, "192.0.2.2", peer.voice_key)
                )
            run.return_value.terminate.assert_called_once()

    def test_discovery(self):
        key = secrets.token_bytes(32)
        with patch("partydeck_voice_room.socket.socket") as socket:
            sock = socket.return_value
            sock.recvfrom.side_effect = BlockingIOError
            guest = Meeting(False, "", key)
            self.assertIsNone(guest.poll(None))
            packet, address = sock.sendto.call_args.args
            self.assertEqual(address, ("255.255.255.255", 48438))
            host = Meeting(True, "", secrets.token_bytes(32))
            sock.recvfrom.side_effect = [(packet, ("192.0.2.3", 1234)), BlockingIOError()]
            admit = Mock()
            self.assertIsNone(host.poll(admit))
            admit.assert_not_called()
            self.assertEqual(sock.sendto.call_count, 1)
            host.close()
            guest.close()


class Native(unittest.TestCase):
    def test_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            if os.name == "nt":
                libs = Path(os.environ["PARTYDECK_VOICE_LIB"])
            else:
                libs = voice.prepare(base)
                (libs / "voice.so").write_bytes(b"invalid")
                self.assertEqual(libs, voice.prepare(base, fetch=False))
            for online, count in ((False, 2), (True, 3)):
                with self.subTest(online=online), ExitStack() as stack:
                    key = secrets.token_bytes(32)
                    children = []
                    for i in range(count):
                        log = stack.enter_context(tempfile.TemporaryFile())
                        proc = voice_fixture.process(
                            libs,
                            voice.DEFAULTS,
                            "talk",
                            i == 0,
                            "" if online and i == 0 else "127.0.0.1",
                            key,
                            "Test",
                            online=online,
                            output=log,
                            seconds=4,
                            probe=True,
                        )
                        stack.callback(voice.stop, proc)
                        self.assertNotIn(key.hex(), " ".join(proc.args))
                        children.append((proc, log))
                        if i == 0:
                            time.sleep(0.4)
                    for proc, log in children:
                        proc.wait(timeout=15)
                        log.seek(0)
                        raw = log.read().decode(errors="replace")
                        self.assertNotIn(key.hex(), raw)
                        self.assertEqual(proc.returncode, 0, raw)
                        result = json.loads(raw.splitlines()[-1])
                        self.assertEqual(result["sources"], count - 1)
                        self.assertGreater(result["decoded"], 140 * (count - 1))
                        self.assertEqual(result["invalid"], 0)
                        print(
                            "Online" if online else "LAN",
                            result["role"],
                            result["decoded"],
                            "frames decoded",
                        )


if __name__ == "__main__":
    unittest.main()
