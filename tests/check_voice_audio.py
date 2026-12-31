"""Verify migration, device selection and actual playback on an isolated PipeWire graph."""

import array
import ctypes
import json
import math
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_voice as voice
import partydeck_voice_audio as audio
import partydeck_voice_mic as mic
import partydeck_voice_pulse as pulse
from partydeck_voice_panel import Panel

OLD = "USB Audio Device, USB Audio"
USB = "usb-C-Media_Electronics_Inc._USB_Audio_Device-00.analog-stereo"
SINK = "alsa_output." + USB
SOURCE = "alsa_input." + USB


def devices(endpoint, *args):
    if args == ("info",):
        return f"Default Sink: {SINK}\nDefault Source: {SOURCE}\n"
    if args == ("list", "sinks"):
        return f"""Sink #53
    Name: {SINK}
    Description: USB Headset stereo
Sink #58
    Name: alsa_output.pci-00.hdmi-stereo
    Description: HDMI
"""
    if args == ("list", "sources"):
        return f"""Source #53
    Name: {SINK}.monitor
    Description: Monitor of USB Headset
    Monitor of Sink: {SINK}
Source #54
    Name: {SOURCE}
    Description: USB Headset mic
    Monitor of Sink: n/a
    Properties:
        api.alsa.card.name = "USB Audio Device"
Source #57
    Name: unrelated
    Description: Display audio
    Properties:
        device.class = "monitor"
"""
    raise AssertionError(args)


class Devices(unittest.TestCase):
    def test_controller_migration(self):
        app = SimpleNamespace(voice_config=dict(voice.DEFAULTS, input=OLD, output=OLD))
        with (
            patch.object(pulse, "server", return_value="local"),
            patch.object(pulse, "pactl", devices),
            patch.object(audio, "audio") as sdl,
        ):
            panel = Panel(app)
            self.assertEqual(panel.devices["input"], ["pulse:" + SOURCE])
            self.assertEqual(panel.cfg["input"], "pulse:" + SOURCE)
            self.assertEqual(panel.cfg["output"], "pulse:" + SINK)
            self.assertEqual(panel.value("input"), "USB Headset mic")
            self.assertEqual(panel.value("output"), "USB Headset stereo")
            self.assertFalse(panel.missing("input"))
            self.assertEqual(app.voice_config["input"], OLD)
            for key, expected in [("input", SOURCE), ("output", SINK)]:
                for saved in ("", OLD, "pulse:" + expected):
                    self.assertEqual(
                        pulse.choose("local", panel.devices, key, saved), expected.encode()
                    )
            sdl.assert_not_called()

    def test_missing_and_ambiguous_never_change_microphone(self):
        with patch.object(pulse, "pactl", devices):
            found = pulse.catalog("local")
        alias = "pulse:alsa_input.second"
        found["input"].append(alias)
        found["properties"][alias] = {
            "Name": "alsa_input.second",
            "alsa.card_name": "USB Audio Device",
        }
        for name in (OLD, "pulse:removed", "pulse:" + SINK + ".monitor"):
            with self.assertRaises(OSError):
                pulse.choose("local", found, "input", name)
        with patch.object(pulse, "pactl", return_value="Default Source: " + SINK + ".monitor\n"):
            with self.assertRaises(OSError):
                pulse.choose("local", found, "input", "")
        with (
            patch.object(pulse, "server", return_value="local"),
            patch.object(pulse, "pactl", side_effect=OSError()),
            patch.object(audio, "audio") as sdl,
        ):
            with self.assertRaises(OSError):
                audio.open_audio("talk", voice.DEFAULTS)
            sdl.assert_not_called()

    def test_listen_only(self):
        with (
            patch.object(pulse, "server", return_value="local"),
            patch.object(pulse, "pactl", side_effect=devices) as calls,
            patch.object(pulse, "library") as load,
        ):
            pa = load.return_value
            pa.pa_context_connect.return_value = pa.pa_stream_connect_playback.return_value = 0
            pa.pa_context_get_state.return_value = 4
            pa.pa_stream_get_state.return_value = 2
            pa.pa_stream_get_device_name.return_value = SINK.encode()
            stream = audio.open_audio("listen", dict(voice.DEFAULTS, input="missing"))
            self.assertIsNone(stream.capture())
            stream.close()
            pa.pa_stream_connect_record.assert_not_called()
            self.assertFalse(any("sources" in c.args for c in calls.call_args_list))
            pa.pa_stream_disconnect.assert_called_once()
            pa.pa_context_disconnect.assert_called_once()


class Playback(unittest.TestCase):
    def sink(self):
        stream = pulse.SharedAudio.__new__(pulse.SharedAudio)
        stream.playback = bytearray()
        stream.written = stream.discarded = 0
        stream.speaker = 1
        stream.volume = 1.0
        stream.pump = lambda: None
        self.budget = 0
        self.output = bytearray()

        def write(_, data, size, *_args):
            self.assertLessEqual(size, self.budget)
            self.assertEqual(size % 2, 0)
            self.output.extend(ctypes.string_at(data, size))
            self.budget -= size
            return 0

        stream.pa = SimpleNamespace(
            pa_stream_write=write, pa_stream_writable_size=lambda _: self.budget
        )
        return stream

    def test_fragmented_playback(self):
        # 1500 packets per 30 s, but the device only wakes 672 times. Some
        # requests are also smaller than a single 20 ms packet.
        output = self.sink()
        expected = bytearray()
        bursts = 0
        for ms in range(0, 30000, 2):
            if ms % 20 == 0:
                pcm = array.array("h", [ms] * 320)
                expected.extend(pcm.tobytes())
                output.play(pcm)
            if ms * 672 >= bursts * 30000:
                self.budget += 192 if bursts % 2 == 0 else 2666
                bursts += 1
            self.assertTrue(output.service_playback())
        self.budget += pulse.OUTPUT_LIMIT
        output.service_playback()
        self.assertEqual(bursts, 672)
        self.assertEqual(output.discarded, 0)
        self.assertEqual(output.written, len(expected))
        self.assertEqual(self.output, expected)

    def test_short_usb_periods(self):
        # 64 samples at 48 kHz is a shorter period than a 3 ms UI tick.
        # Model a stream of 42/44-byte grants, including separate dispatches
        # for protocol events that do not grant any space.
        stream = self.sink()
        del stream.pump
        stream.loop = stream.context = 1
        stream.mic = None
        stream.last_underflow = -1
        stream.underruns = 0
        events = []
        stream.pa.pa_context_get_state = lambda _: 4
        stream.pa.pa_stream_get_state = lambda _: 2
        stream.pa.pa_stream_get_underflow_index = lambda _: -1

        def dispatch(_loop, block, _result):
            self.assertEqual(block, 0)
            if not events:
                return 0
            self.budget += events.pop(0)
            return 1

        stream.pa.pa_mainloop_iterate = dispatch
        sent = 0
        expected = bytearray()
        frames = list(mic.reference_tone())
        for ms in range(0, 2010, 3):
            while sent < min(1500, ms * 3 // 4):
                events.extend([0, (42, 42, 44)[sent % 3]])
                sent += 1
            stream.service_playback()
            if frames and ms >= (100 - len(frames)) * 20:
                data = array.array("h", frames.pop(0))
                expected.extend(data.tobytes())
                stream.play(data)
        self.assertEqual(stream.written, 64000)
        self.assertEqual(stream.discarded, 0)
        self.assertEqual(self.output, expected)
        self.assertFalse(stream.playback)
        self.assertFalse(events)
        events.extend([0] * (pulse.MAX_DISPATCH + 1))
        stream.pump()
        self.assertEqual(events, [0], "A busy server must not starve the network loop")
        for index in (0, 598, 598, 1196, 64000):
            stream.pa.pa_stream_get_underflow_index = lambda _, pos=index: pos
            stream.pump()
        self.assertEqual(stream.underruns, 2)

    def test_stalled_device_is_bounded(self):
        output = self.sink()
        for i in range(100):
            output.play([i] * 320)
        self.assertEqual(len(output.playback), pulse.OUTPUT_LIMIT)
        self.assertEqual(output.discarded, 100 * pulse.FRAME - pulse.OUTPUT_LIMIT)
        self.budget = pulse.OUTPUT_LIMIT
        output.service_playback()
        self.assertEqual(self.output[-640:], array.array("h", [99] * 320).tobytes())


def stop_proc(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


def until(test):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        try:
            if test():
                return
        except (OSError, subprocess.CalledProcessError):
            pass
        time.sleep(0.1)
    raise TimeoutError("Virtual audio server not ready")


@unittest.skipUnless(
    os.environ.get("PARTYDECK_TEST_PIPEWIRE") == "1", "requires a private PipeWire test session"
)
class SharedPlayback(unittest.TestCase):
    def test_pipewire(self):
        for quantum in (0, 2048):
            with self.subTest(quantum=quantum):
                self.check_output(quantum)

    def check_output(self, quantum):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp).resolve()
            libs = voice.prepare(root)
            endpoint = "unix:" + str(root / "pulse/native")
            env = dict(
                XDG_RUNTIME_DIR=str(root),
                PIPEWIRE_RUNTIME_DIR=str(root),
                PULSE_SERVER=endpoint,
                SDL_AUDIODRIVER="alsa",
            )
            stack.enter_context(patch.dict(os.environ, env))

            def spawn(args, **kwargs):
                proc = subprocess.Popen(args, **kwargs)
                stack.callback(stop_proc, proc)
                return proc

            def ctl(*args):
                return subprocess.check_output(["pactl", *args], text=True, timeout=4).strip()

            spawn(["pipewire"])
            until(lambda: (root / "pipewire-0").is_socket())
            spawn(["wireplumber"])
            spawn(["pipewire-pulse"])
            until(lambda: (root / "pulse/native").is_socket() and "PipeWire" in ctl("info"))
            if quantum:
                # Only change the graph in this test's private runtime directory.
                subprocess.run(
                    ["pw-metadata", "-n", "settings", "0", "clock.force-quantum", str(quantum)],
                    check=True,
                    timeout=4,
                )
            # A silent game stream and both voice clients share this virtual output.
            ctl("load-module", "module-null-sink", "sink_name=" + SINK)
            ctl("load-module", "module-null-sink", "sink_name=pdv_signal")
            ctl(
                "load-module",
                "module-remap-source",
                "source_name=" + SOURCE,
                "master=pdv_signal.monitor",
            )
            until(lambda: "pulse:" + SOURCE in audio.devices()["input"])
            ctl("set-default-sink", SINK)
            ctl("set-default-source", SOURCE)
            before = ctl("get-default-sink"), ctl("get-default-source")
            pacat = [
                "pacat",
                "--raw",
                "--format=s16le",
                "--rate=16000",
                "--channels=1",
                "--latency-msec=160",
            ]
            game = spawn(
                [*pacat, "--playback", "--device=" + SINK],
                stdin=stack.enter_context(open("/dev/zero", "rb")),
            )
            # Only the synthetic signal connected to pdv_signal enters this graph.
            source = stack.enter_context(tempfile.TemporaryFile())
            tone = array.array(
                "h", (round(7200 * math.sin(2 * math.pi * i * 431 / 16000)) for i in range(16000))
            )
            source.write(tone.tobytes() * 36)
            source.seek(0)
            feed = spawn([*pacat, "--playback", "--device=pdv_signal"], stdin=source)
            until(lambda: len(ctl("list", "short", "sink-inputs").splitlines()) >= 2)
            if not quantum:
                # Listen on the private sink only. Verify the waveform instead of
                # assuming a successful write means the server played the tone.
                ref = stack.enter_context(tempfile.TemporaryFile())
                tap = spawn([*pacat, "--record", "--device=" + SINK + ".monitor"], stdout=ref)
                until(lambda: ref.tell() > 0)
                check = mic.MicTest(
                    dict(voice.DEFAULTS, input="absent", output=OLD), output_only=True
                )
                stack.callback(check.cancel)
                check.start()
                check.thread.join(9)
                time.sleep(0.45)
                stop_proc(tap)
                ref.seek(0)
                samples = array.array("h")
                samples.frombytes(ref.read())
                # 450 Hz is nine periods per 320-sample block. Project onto
                # both quadratures so the monitor's initial phase is irrelevant.
                sine = [math.sin(math.tau * 9 * i / 320) for i in range(320)]
                cosine = [math.cos(math.tau * 9 * i / 320) for i in range(320)]
                clean = 0
                for i in range(0, len(samples) - 319, 320):
                    window = samples[i : i + 320]
                    energy = sum(x * x for x in window)
                    power = sum(
                        sum(x * y for x, y in zip(window, wave)) ** 2 for wave in (sine, cosine)
                    )
                    if energy > 320 * 100**2 and power > 0.96 * 160 * energy:
                        clean += 1
                print("Reference tone, clean ms", clean * 20, check.delivery)
                self.assertGreaterEqual(clean, 92)
                self.assertEqual(check.phase, "done", check.delivery)
                preview = mic.MicTest(
                    dict(voice.DEFAULTS, activation="voice", input=OLD, output=OLD)
                )
                stack.callback(preview.cancel)
                preview.start()
                preview.thread.join(14)
                self.assertEqual(preview.phase, "done", preview.delivery)
                self.assertTrue(preview.triggered)
                self.assertFalse(preview.clipped)
                print("Local microphone replay complete on virtual PipeWire devices")
            observed = stack.enter_context(tempfile.TemporaryFile())
            monitor = spawn([*pacat, "--record", "--device=" + SINK + ".monitor"], stdout=observed)
            key = secrets.token_bytes(32)
            clients = []
            for host in (True, False):
                cfg = dict(voice.DEFAULTS, input=OLD, output=OLD) if host else dict(voice.DEFAULTS)
                if host and quantum:
                    cfg.update(activation="voice", gain=120, threshold=-38)
                log = stack.enter_context(tempfile.TemporaryFile())
                proc = voice.process(
                    libs,
                    cfg,
                    "talk" if host else "listen",
                    host,
                    "127.0.0.1",
                    key,
                    "test",
                    online=True,
                    seconds=6,
                    output=log,
                )
                stack.callback(voice.stop, proc)
                clients.append((proc, log))
                time.sleep(0.35)
            for i, (proc, log) in enumerate(clients):
                try:
                    proc.wait(timeout=14)
                except subprocess.TimeoutExpired:
                    voice.stop(proc)
                log.seek(0)
                data = log.read().decode(errors="replace")
                self.assertEqual(proc.returncode, 0, data)
                events = [json.loads(line) for line in data.splitlines() if line.startswith("{")]
                ready = next(e for e in events if e["event"] == "audio")
                self.assertEqual((ready["driver"], ready["capture"]), ("pulse", i == 0))
                counters = events[-1]
                self.assertGreater(counters["decoded" if i else "tx"], 260, counters)
                if i:
                    self.assertEqual(counters["tx"], 0)
                    self.assertGreaterEqual(counters["decoded"], 0.98 * counters["rx"], counters)
                    self.assertGreaterEqual(
                        counters["written_ms"], counters["decoded"] * 19, counters
                    )
                    self.assertEqual(counters["discarded_ms"], 0, counters)
                    print(
                        "Voice quality",
                        quantum,
                        "received",
                        counters["rx"],
                        "decoded",
                        counters["decoded"],
                        "submitted ms",
                        counters["written_ms"],
                        "expired",
                        counters["expired"],
                    )
                print(
                    "Shared PipeWire audio", counters["role"], counters["tx"], counters["decoded"]
                )
            self.assertTrue(all(proc.poll() is None for proc in (game, feed, monitor)))
            self.assertEqual(before, (ctl("get-default-sink"), ctl("get-default-source")))
            time.sleep(0.45)
            stop_proc(monitor)
            observed.seek(0)
            samples = array.array("h")
            samples.frombytes(observed.read())
            windows = [
                sum(abs(n) > 100 for n in samples[j : j + 320]) > 160
                for j in range(0, len(samples) - 319, 320)
            ]
            self.assertIn(True, windows, "No audio reached the shared output")
            active = windows[windows.index(True) : len(windows) - windows[::-1].index(True)]
            print(
                "Voice output", quantum, "active ms", sum(active) * 20, "span ms", len(active) * 20
            )
            self.assertGreaterEqual(sum(active), 260)
            self.assertGreaterEqual(sum(active), 0.94 * len(active), "Gaps in shared output")


if __name__ == "__main__":
    unittest.main()
