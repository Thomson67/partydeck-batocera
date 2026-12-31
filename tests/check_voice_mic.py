"""Synthetic microphone tests. Do not select or open a real audio device."""

import ctypes
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_voice as voice
import partydeck_voice_audio as audio
import partydeck_voice_mic as mic
from partydeck_voice_panel import MIC_ROWS, ROWS, Panel


def frame(level):
    return (ctypes.c_int16 * 320)(*([level] * 320))


class TestGate(unittest.TestCase):
    def test_onset_hysteresis_release(self):
        gate = mic.Gate(dict(voice.DEFAULTS, activation="voice", hold_ms=100, threshold=-40))
        for value in (5, 10, 15, 20, 25):
            self.assertFalse(gate.process(frame(value)))
        # Retain exactly 60 ms from immediately before the first syllable.
        self.assertEqual([block[0] for block in gate.process(frame(500))], [15, 20, 25, 500])
        self.assertTrue(gate.active)
        self.assertTrue(gate.process(frame(270)))
        for _ in range(5):
            self.assertTrue(gate.process(frame(0)))
        self.assertFalse(gate.process(frame(0)))
        self.assertFalse(gate.active)
        gate.reset()
        self.assertEqual(len(gate.process(frame(450))), 1)

    def test_gain_and_saturation(self):
        gate = mic.Gate(dict(voice.DEFAULTS, gain=200))
        self.assertTrue(gate.process(frame(0)))
        self.assertEqual(gate.process(frame(123))[0][0], 246)
        self.assertFalse(gate.clipped)
        self.assertEqual(gate.process(frame(20000))[0][0], 32767)
        self.assertTrue(gate.clipped)
        self.assertEqual(gate.process(frame(-20000))[0][0], -32768)
        gate = mic.Gate(dict(voice.DEFAULTS, activation="voice", gain=50))
        self.assertFalse(gate.process(frame(500)))
        self.assertTrue(gate.process(frame(800)))

    def test_preferences(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve()
            self.assertEqual(voice.validate({"online": "off"})["activation"], "continuous")
            cfg = voice.save(path, dict(gain=160, hold_ms=700, activation="voice", threshold=-38))
            self.assertEqual(voice.read(path), cfg)
            for bad in (
                dict(gain=0),
                dict(gain=True),
                dict(activation="auto"),
                dict(threshold=1),
                dict(hold_ms=999),
            ):
                with self.assertRaises(ValueError):
                    voice.save(path, bad)


class TestPreview(unittest.TestCase):
    def exercise(self, levels, calibrate=False, cancel=False):
        test = mic.MicTest(dict(voice.DEFAULTS, activation="voice"), calibrate)
        device = Mock()
        replay = []
        self.closed = False
        tick = [0]

        def wait(seconds):
            tick[0] += seconds
            return test.stop.is_set()

        test.stop.wait = wait

        def close_input():
            self.closed = True

        def play(samples):
            self.assertTrue(self.closed)
            replay.append(samples[0])

        def read():
            self.assertFalse(self.closed)
            if cancel:
                test.cancel()
            return frame(next(levels))

        device.finish_capture.side_effect = close_input
        device.capture.side_effect = read
        device.play.side_effect = play
        device.queued.return_value = 0
        with (
            patch.object(audio, "open_audio", return_value=device),
            patch.object(mic, "time", SimpleNamespace(monotonic=lambda: tick[0])),
            patch.object(voice, "process") as connect,
        ):
            test.run()
            connect.assert_not_called()
        device.close.assert_called_once()
        return test, replay

    def test_local_replay(self):
        test, replay = self.exercise(iter([30] * 50 + [900] * 50 + [20] * 100))
        self.assertEqual(test.phase, "done")
        self.assertEqual(replay, [0] * 47 + [30] * 3 + [900] * 50 + [20] * 25 + [0] * 75)
        self.assertFalse(test.clipped)

    def test_output_tone_no_microphone(self):
        cfg = dict(voice.DEFAULTS, input="disconnected")
        for lost, count, gaps, phase in (
            (0, 64000, 0, "done"),
            (320, 63680, 0, "interrupted"),
            (0, 62000, 0, "interrupted"),
            (0, 64000, 2, "interrupted"),
        ):
            device = Mock(driver="pulse", discarded=lost, written=count, underruns=gaps)
            device.queued.return_value = 0

            # A final empty request after playback is distinct from an
            # underrun in the middle of the reference sound.
            def finish():
                device.underruns += 1
                device.last_underflow = count - 30
                return 0

            device.queued.side_effect = finish
            test = mic.MicTest(cfg, output_only=True)
            with (
                patch.object(audio, "open_audio", return_value=device) as opened,
                patch.object(mic.time, "monotonic", side_effect=(i * 0.02 for i in range(200))),
                patch.object(voice, "process") as connect,
            ):
                test.run()
            opened.assert_called_once_with("listen", cfg)
            device.capture.assert_not_called()
            device.close.assert_called_once()
            connect.assert_not_called()
            self.assertEqual(test.phase, phase)
            self.assertEqual(test.delivery["drain_events"], 1)
            samples = [v for call in device.play.call_args_list for v in call.args[0]]
            self.assertEqual((len(samples), samples[0], samples[-1]), (32000, 0, 0))
            self.assertEqual(max(map(abs, samples)), 4700)

    def test_output_controller(self):
        app = SimpleNamespace(voice_config=dict(voice.DEFAULTS, input="missing"), keyboard=None)
        with (
            patch.object(audio, "devices", return_value={"input": [], "output": ["USB"]}),
            patch.object(mic, "MicTest") as fake,
        ):
            panel = Panel(app)
            panel.action(app, "save")
            panel.mic_row = MIC_ROWS.index("output_test")
            panel.action(app, "right")
            panel.cfg["volume"] = 0
            panel.action(app, "ok")
            fake.assert_not_called()
            panel.cfg["volume"] = 80
            panel.action(app, "ok")
            fake.assert_called_once_with(panel.cfg, calibrate=False, output_only=True)
            panel.action(app, "back")
            fake.return_value.cancel.assert_called_once()

    def test_calibration(self):
        test, replay = self.exercise(iter([100] * 85 + [1400] * 15), True)
        self.assertFalse(replay)
        self.assertEqual((test.phase, test.suggestion), ("calibrated", -41))
        for level in [0, 5000]:
            test, _ = self.exercise(iter([level] * 100), True)
            self.assertIsNone(test.suggestion)
            self.assertEqual(test.phase, "noise_error")

    def test_cancel_and_silence(self):
        test, replay = self.exercise(iter([2200]), cancel=True)
        self.assertEqual((test.phase, replay), ("cancelled", []))
        test, replay = self.exercise(iter([15] * 200))
        self.assertEqual((test.phase, replay), ("quiet", []))

    def test_controller(self):
        app = SimpleNamespace(voice_config=voice.DEFAULTS.copy(), keyboard=None)
        with (
            patch.object(audio, "devices", return_value={"input": ["USB"], "output": ["USB"]}),
            patch.object(mic, "MicTest") as fake,
        ):
            panel = Panel(app)
            panel.row = ROWS.index("mic")
            panel.action(app, "ok")
            fake.assert_not_called()
            self.assertEqual(panel.mic_row, 0)
            panel.action(app, "search")
            self.assertTrue(fake.call_args.kwargs["calibrate"])
            fake.return_value.thread.is_alive.return_value = False
            fake.return_value.phase = "calibrated"
            fake.return_value.suggestion = -35
            panel.poll(app)
            self.assertEqual((panel.cfg["threshold"], panel.cfg["activation"]), (-35, "voice"))
            self.assertEqual(app.voice_config, voice.DEFAULTS)
            panel.mic_row = MIC_ROWS.index("threshold")
            panel.action(app, "left")
            self.assertEqual(panel.cfg["threshold"], -36)
            panel.action(app, "save")
            self.assertFalse(fake.call_args.kwargs["calibrate"])
            panel.action(app, "back")
            fake.return_value.cancel.assert_called_once()


if __name__ == "__main__":
    unittest.main()
