"""Controller, settings and local mixing checks. No system devices are required."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_voice as voice
import partydeck_voice_engine as engine
import partydeck_voice_live as live
import partydeck_voice_overlay as overlay
import partydeck_voice_tags as tags


class MixerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.options = dict(
            state=str(self.root / "session.json"),
            base=str(self.root),
            pads=[],
            screen=[0, 0, 1280, 720],
        )
        args = SimpleNamespace(role="host", mode="talk", name="Me", participants=False)
        self.room = r = engine.Room(args, b"", dict(voice.DEFAULTS, online="talk"))
        r.names.update({1: "Lee", 2: "Cam"})
        r.ready.update([11, 12])
        r.peers.update({11: dict(slot=1), 12: dict(slot=2)})
        self.mix = r.live = live.Mixer(r)
        self.addCleanup(r.close)
        self.ui = overlay.Panel(self.options, self.mix.command)
        self.update()

    def update(self):
        self.ui.update(self.mix.snapshot(1.0))

    def test_mix_local_only(self):
        m, p, r = self.mix, self.ui, self.room
        r.wire = Mock()
        p.action("left")
        self.assertEqual(m.receive(1, [1000, -1000], 1), [950, -950])
        self.assertEqual(m.receive(2, [1000, -1000], 1), [1000, -1000])
        p.action("ok")
        self.assertIsNone(m.receive(1, [1000, -1000], 1))
        self.assertTrue(m.snapshot(1.1)["people"][0]["talking"])
        self.assertFalse(m.snapshot(1.5)["people"][0]["talking"])
        r.wire.send.assert_not_called()
        old_id = p.selected
        r.drop(11)
        r.names[1] = "New"
        self.update()
        self.assertEqual(p.selected, "volume")
        self.assertNotEqual(old_id, p.status["people"][0]["id"])
        m.command(dict(type="peer", id=old_id, muted=True, volume=0))
        self.assertEqual(m.receive(1, [1000], 1), [1000])

    def test_controls_and_settings(self):
        voice.save(self.root, dict(voice.DEFAULTS, lan="talk", online="talk"))
        r, p = self.room, self.ui
        r.audio = Mock()
        p.selected = "volume"
        p.action("right")
        self.assertEqual(r.audio.volume, 0.85)
        p.selected = "threshold"
        p.action("left")
        self.assertFalse(r.gate.continuous)
        r.gate.process([1] * 320)
        self.assertTrue(r.gate.buffer)
        p.action("mic")
        self.assertFalse(r.gate.buffer)
        self.assertTrue(self.mix.local["muted"])
        p.selected = "gain"
        p.action("right")
        self.assertEqual(r.gate.gain, 1.05)
        p.action("save")
        saved = voice.read(self.root)
        self.assertEqual((saved["gain"], saved["volume"], saved["lan"]), (105, 85, "talk"))
        self.assertNotIn("muted", saved)
        data = Path(self.options["state"]).read_text(encoding="utf-8")
        self.assertNotIn("Lee", data)
        self.assertTrue(json.loads(data)["muted"])
        with self.assertRaises(ValueError):
            self.mix.apply(dict(self.mix.local, input="a" * 513))

    def test_catalogue_and_confirmation(self):
        p = self.ui
        devices = {"driver": "test", "input": ["mic 1"], "output": ["HDMI", "USB"]}
        with (
            patch.object(overlay, "devices", side_effect=lambda: dict(devices)),
            ThreadPoolExecutor(1) as pool,
        ):

            def scan(now):
                p.refresh(pool, now)
                p.scan.result(2)
                p.refresh(pool, now + 0.1)

            scan(0)
            p.selected = "input"
            p.action("right")
            self.assertEqual(p.preview, "mic 1")
            self.assertEqual(self.room.cfg["input"], "")
            devices["input"] = ["mic 2"]
            scan(2)
            self.assertTrue(p.device("input")[1])
            p.action("ok")
            self.assertEqual(self.room.cfg["input"], "")
            p.action("left")
            p.action("ok")
            self.assertEqual(self.room.cfg["input"], "mic 2")
            p.action("up")
            self.assertEqual(p.selected, "output")
            p.action("left")
            p.action("ok")
            p.action("save")
            self.assertEqual(voice.read(self.root)["output"], "USB")
            self.assertEqual(voice.read(self.root)["input"], "mic 2")
            devices["input"] = []
            scan(4)
            self.assertTrue(p.device("input")[1])
            devices["input"] = ["mic 2"]
            scan(6)
            self.assertFalse(p.device("input")[1])

    def opened(self, t):
        d = self.mix.devices
        self.assertFalse(d.ensure(t))
        self.assertIsNotNone(d.opening)
        d.opening.exception(timeout=2)
        return d.ensure(t + 0.1)

    def test_disconnected_microphone(self):
        devices, r = self.mix.devices, self.room

        def sound(mic):
            return SimpleNamespace(
                mic=mic, devices={"input": "pulse:usb"} if mic else {}, close=Mock()
            )

        original, fallback, resumed = sound(True), sound(False), sound(True)
        with patch.object(
            live, "open_audio", side_effect=[original, OSError(), fallback, OSError(), resumed]
        ) as op:
            self.assertTrue(self.opened(1))
            self.assertEqual(devices.pinned, "pulse:usb")
            devices.reset()
            original.close.assert_called_once()
            self.assertTrue(self.opened(2))
            self.assertIs(r.audio, fallback)
            self.assertFalse(self.mix.snapshot(3)["mic_ready"])
            self.assertFalse(self.opened(4))
            fallback.close.assert_not_called()
            self.assertTrue(self.opened(6))
            self.assertIs(r.audio, resumed)
            self.assertTrue(self.mix.snapshot(7)["mic_ready"])
            fallback.close.assert_called_once()
            self.assertEqual(
                [x.args[0] for x in op.call_args_list], ["talk", "talk", "listen", "talk", "talk"]
            )
            self.assertEqual({x.args[1]["input"] for x in op.call_args_list[1:]}, {"pulse:usb"})
            self.assertEqual(r.ready, {11, 12})

    def test_cancel_stale_open(self):
        started = threading.Event()
        done = threading.Event()
        closing = threading.Event()

        def slow(mode, cfg):
            started.set()
            done.wait(2)
            return SimpleNamespace(mic=True, close=closing.set)

        with patch.object(live, "open_audio", slow):
            self.assertFalse(self.mix.devices.ensure(1))
            self.assertTrue(started.wait(2))
            self.mix.apply(dict(self.mix.local, input="usb"))
            done.set()
            self.assertTrue(closing.wait(2))
            self.assertIsNone(self.room.audio)

    def test_listen_only(self):
        p, r = self.ui, self.room
        r.args.mode, r.gate = "listen", None
        self.update()
        self.assertNotIn("input", p.rows())
        p.action("mic")
        self.assertFalse(self.mix.local["muted"])
        with patch.object(live, "open_audio", side_effect=[OSError(), Mock(mic=False)]) as op:
            self.assertFalse(self.opened(1))
            self.assertTrue(self.opened(3))
            self.assertEqual([x.args[0] for x in op.call_args_list], ["listen", "listen"])

    def test_boost_and_style_in_game(self):
        p = self.ui
        for _ in range(22):
            p.action("right")
        self.assertEqual(self.mix.receive(1, [1200], 1), [2400])
        self.assertEqual(self.mix.receive(2, [1200], 1), [1200])
        self.mix.command(dict(type="peer", id=p.selected, volume=205, muted=False))
        self.assertEqual(self.mix.levels[1], 200)
        p.selected = "volume"
        for _ in range(30):
            p.action("right")
        self.assertEqual(self.mix.local["volume"], 200)
        self.room.args.mode = "listen"
        self.update()
        self.assertIn("badge_style", p.rows())
        p.selected = "badge_style"
        p.action("right")
        p.action("badge")
        self.assertFalse(self.mix.local["badge"])
        p.action("badge")
        p.action("save")
        saved = voice.read(self.root)
        self.assertEqual(
            (saved["badge_style"], saved["badge"], saved["volume"]), ("black", True, 200)
        )
        with self.assertRaises(ValueError):
            live.settings(dict(saved, badge_style="invalid"))

    def test_indicator_pixels(self):
        import pygame as pg

        for screen in ((1280, 720), (1920, 1080), (3840, 2160)):
            names = ("Léa.67", "Cam", "Test", "Lou")
            _, _, w, h = tags.placement((0, 0, *screen), len(names))
            for style in tags.STYLES:
                surface = tags.render(pg, names, (w, h), style)
                raw = pg.image.tostring(surface, "BGRA")
                visible = sum(r.width * r.height for r in tags.bounds(raw, w, h))
                if style in ("white", "black"):
                    self.assertEqual(surface.get_at((0, 0)).a, 0)
                    self.assertTrue(0 < visible < w * h // 2)
                    self.assertEqual(visible, sum(a >= 128 for a in raw[3::4]))
                else:
                    self.assertEqual(visible, w * h)

    def test_name_tags(self):
        self.mix.receive(1, [1000], 1)
        self.mix.receive(2, [900], 1)
        self.update()
        self.assertEqual(tags.speakers(self.ui.status), ("Lee", "Cam"))
        self.ui.action("ok")
        self.assertEqual(tags.speakers(self.ui.status), ("Cam",))
        self.ui.action("badge")
        self.assertFalse(tags.speakers(self.ui.status))
        self.ui.action("save")
        self.assertFalse(voice.read(self.root)["badge"])
        self.ui.action("badge")
        self.assertFalse(tags.speakers(self.mix.snapshot(2)))
        x, y, w, h = tags.placement((0, 0, 1920, 1080), 1)
        self.assertTrue(960 < x and x + w < 1728 and y + h < 100)

    def test_controller_after_keyboard_open(self):
        self.options["pads"] = ["assigned"]
        win, pad, shortcut = Mock(screen=None), Mock(), Mock()
        win.keys.return_value = []
        win.show.side_effect = lambda _: setattr(win, "screen", True)
        shortcut.poll.side_effect = iter([True] + [False] * 300)
        pad.poll.side_effect = lambda _: "mic" if not self.ui.local["muted"] else None
        with (
            patch.object(overlay, "Pad", return_value=pad),
            patch.object(overlay, "Shortcut", return_value=shortcut),
            patch.object(overlay, "Window", return_value=win),
            patch.object(overlay, "available", return_value=False),
        ):
            channel = Mock()
            channel.recv.side_effect = [json.dumps(self.options), json.dumps(self.ui.status), b""]
            with patch.object(
                overlay.select,
                "select",
                side_effect=[([channel], [], []), ([], [], []), ([], [], []), ([channel], [], [])],
            ):
                overlay.run(channel)
            self.assertTrue(json.loads(channel.send.call_args.args[0])["settings"]["muted"])
            pad.grab.assert_called_once()
            pad.poll.assert_called_once()

    @unittest.skipUnless(
        os.environ.get("PARTYDECK_TEST_OVERLAY") == "1", "only on a private Xvfb display"
    )
    def test_controller_window(self):
        import pygame as pg

        # A bare Xvfb display has no focused application or window manager.
        pg.display.init()
        self.addCleanup(pg.display.quit)
        pg.display.set_mode((880, 480))
        pg.display.set_caption("Test game")
        game = str(pg.display.get_wm_info()["window"])
        overlay.tool("windowfocus", game)
        self.assertEqual(overlay.tool("getwindowfocus", "-f"), game)
        tags_window = tags.Tags([0, 0, 1280, 720])
        try:
            import ctypes as C

            names = ("Léa.67", "Cam")
            tags_window.update(names)
            shape = tags_window.shape.XShapeGetRectangles
            shape.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_void_p, C.c_void_p]
            shape.restype = C.POINTER(tags.Rectangle)
            free = tags_window.x.XFree
            free.argtypes = [C.c_void_p]

            def area(kind):
                count, order = C.c_int(), C.c_int()
                rects = shape(
                    tags_window.display, tags_window.wid, kind, C.byref(count), C.byref(order)
                )
                try:
                    return sum(rects[i].width * rects[i].height for i in range(count.value))
                finally:
                    if rects:
                        free(rects)

            _, _, width, height = tags.placement(tags_window.screen, len(names))
            for style in ("white", "dark", "light", "black"):
                tags_window.update(names, style)
                self.assertEqual(area(2), 0)
                if style in ("dark", "light"):
                    self.assertEqual(area(0), width * height)
                else:
                    self.assertTrue(0 < area(0) < width * height // 2)
            self.assertEqual(
                overlay.tool("getwindowname", str(tags_window.wid)), "PartyDeck Speakers"
            )
            self.assertEqual(overlay.tool("getwindowfocus", "-f"), game)
            tags_window.update(("Cam",))
            tags_window.update(())
            self.assertEqual(overlay.tool("getwindowfocus", "-f"), game)
        finally:
            tags_window.close()

        def wait(predicate, seconds=4):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                self.assertIsNone(self.mix.child.poll())
                self.mix.poll(time.monotonic())
                result = predicate()
                if result:
                    return result
                time.sleep(0.025)
            return None

        def visible():
            focused = overlay.tool("getwindowfocus", "-f")
            return focused if focused.isdigit() and focused != game else None

        def key(*args):
            subprocess.run(["xdotool", "key", "--delay", "65", *args], check=True, timeout=3)

        # Check the passive binding even without the helper process.
        binding = overlay.Shortcut()
        try:
            key("Control_L+F8")
            self.assertTrue(binding.poll(time.monotonic()), "X11 did not deliver Ctrl+F8")
        finally:
            binding.close()
        self.mix.start(self.options)
        self.assertIsNotNone(self.mix.child)
        wait(lambda: False, 1)
        key("Control_L+F8")
        wid = wait(visible)
        if not wid:
            self.fail(
                "Panel did not take focus: " + overlay.tool("getwindowfocus", "-f", "getwindowname")
            )
        self.assertEqual(overlay.tool("getwindowname", wid), "PartyDeck Voice")
        key("Return", "Right", "Return", "m")
        self.assertTrue(wait(lambda: self.mix.local["muted"] and 1 in self.mix.muted))
        key("Down", "Down", "Left", "F5")
        self.assertTrue(wait(lambda: voice.read(self.root)["volume"] == 75))
        key("Escape")
        self.assertTrue(wait(lambda: not visible()))
        self.assertTrue(wait(lambda: overlay.tool("getwindowfocus", "-f") == game))
        wait(lambda: False, 1)
        # Batocera's previous_slot command opens the very same panel.
        import shlex

        subprocess.run(shlex.split(overlay.hotkey_action(self.options)), check=True)
        self.assertTrue(wait(visible))
        wait(lambda: False, 0.2)
        child = self.mix.child
        self.mix.close()
        self.assertEqual(child.poll(), 0)


class Shortcuts(unittest.TestCase):
    def test_avoid_conflicts(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            config = path / "hotkeys.keys"
            self.assertTrue(overlay.available(config, path))
            action = dict(trigger=["hotkey", "up"], target=["KEY_PREVIOUS"])
            config.write_text(json.dumps(dict(actions_player1=[action])))
            self.assertTrue(overlay.available(config, path))
            action["target"] = ["KEY_CUSTOM"]
            config.write_text(json.dumps(dict(actions_player1=[action])))
            self.assertFalse(overlay.available(config, path))
            config.write_text("{}")
            (path / "hotkeygen.state").write_text(
                json.dumps(dict(context=dict(keys={"previous_slot": "used"})))
            )
            self.assertFalse(overlay.available(config, path))

    def test_hotkey_hat_and_select(self):
        e = SimpleNamespace(
            BTN_SOUTH=304,
            BTN_EAST=305,
            BTN_NORTH=307,
            BTN_START=315,
            BTN_MODE=316,
            BTN_SELECT=314,
            EV_KEY=1,
            EV_ABS=3,
            ABS_HAT0Y=17,
            ABS_HAT0X=16,
            BTN_DPAD_UP=544,
            BTN_DPAD_DOWN=545,
            BTN_DPAD_LEFT=546,
            BTN_DPAD_RIGHT=547,
        )
        device = Mock(phys="partydeck/1")
        device.name = "USB Pad"
        device.capabilities.return_value = {1: [304, 305, 307, 308, 314, 315, 316], 3: [16, 17]}
        fake = SimpleNamespace(ecodes=e, InputDevice=lambda _: device)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "es_input.cfg"
            path.write_text(
                '<inputList><inputConfig deviceName="USB Pad"><input name="hotkey" type="button" code="314"/><input name="x" type="button" code="308"/></inputConfig></inputList>'
            )
            mapping = overlay.bindings(device, path)
        with (
            patch.dict(sys.modules, evdev=fake),
            patch.object(overlay, "bindings", return_value=mapping),
        ):
            pad = overlay.Pad("mock")
        self.addCleanup(pad.close)

        def poll(t, keys=(), y=0, x=0):
            device.active_keys.return_value = keys
            device.absinfo.side_effect = lambda code: SimpleNamespace(value=y if code == 17 else x)
            return pad.poll(t)

        for keys, y, x in [
            ([314, 315], 0, 0),
            ([316], -1, 0),
            ([314], -1, 1),
            ([314, 304], -1, 0),
            ([314], 1, 0),
        ]:
            self.assertIsNone(poll(0, keys, y, x))
            self.assertIsNone(poll(0.6, keys, y, x))
            self.assertIsNone(poll(0.8))
        poll(1, [314], -1)
        self.assertIsNone(poll(1.02))
        poll(2, [314], -1)
        poll(2.4, [314], -1)
        poll(2.5, [314, 315])
        self.assertIsNone(poll(2.6))
        poll(3, [314], -1)
        poll(3.4, [314], -1)
        self.assertIsNone(poll(3.5, [314]))
        self.assertEqual(poll(3.6), "open")
        device.grab.assert_not_called()
        pad.grab()
        poll(3.9)
        self.assertEqual(poll(4, [308]), "mic")
        self.assertIsNone(poll(4.5, [308]))
        self.assertIsNone(poll(5, [314, 315]))
        poll(5.5)
        self.assertEqual(poll(6, [], 0, 1), "right")
        pad.release()
        device.ungrab.assert_called_once()
        pad.virtual = False
        pad.grab()
        device.grab.assert_called_once()


if __name__ == "__main__":
    unittest.main()
