"""Verify migration, device selection and actual playback on an isolated PipeWire graph."""

import array
import ctypes
import itertools
import json
import math
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from collections import deque
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_voice as voice
import voice_fixture
import partydeck_voice_audio as audio
import partydeck_voice_engine as engine
import partydeck_voice_live as live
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


class Resume(unittest.TestCase):
    """A virtual speaker consumes exactly one frame on each 20 ms tick."""

    def prepare(self):
        args = SimpleNamespace(role="join", mode="listen", name="test")
        self.room = engine.Room(args, b"", {})
        self.queue = deque()
        self.room.audio = SimpleNamespace(
            driver="pulse",
            playback=bytearray(),
            queued=lambda: len(self.queue) * pulse.FRAME,
            play=lambda block, trim=0: self.queue.append(tuple(block)),
        )
        decoder = SimpleNamespace(decode=lambda frame: frame)
        with patch.object(engine, "Decoder", return_value=decoder, create=True):
            self.stream = engine.Stream()
        self.room.streams[0] = self.stream

    def test_silence_between_words(self):
        for hold in (500, 1000):
            for driver in ("pulse", "sdl"):
                with self.subTest(hold=hold, driver=driver):
                    self.prepare()
                    self.room.audio.driver = driver
                    self.check_phrases(hold)

    def check_phrases(self, hold):
        gate = mic.Gate(
            dict(mic.DEFAULTS, activation="voice", threshold=-55, gain=120, hold_ms=hold)
        )
        # Include a short pause inside a phrase and several complete closures.
        markers = []
        for number, pause in enumerate([10, 55, 80, 175, 300, 75], start=1):
            markers.extend([1000 * number + i for i in range(12)])
            markers.extend([0] * pause)
        played = []
        stops = 0
        seq = 0
        max_depth = 0
        started = False
        for i, marker in enumerate(markers):
            t = i * 0.02
            for frame in gate.process([marker] * 320):
                with patch.object(engine, "now", return_value=t):
                    self.stream.enqueue(seq, frame, self.room.stats)
                seq += 1
            self.room.tick(t)
            max_depth = max(max_depth, len(self.queue))
            if self.queue:
                played.append(self.queue.popleft()[0])
                started = True
            elif started:
                stops += 1
        self.assertEqual(stops, 0, "Output ran dry between phrases")
        self.assertEqual([x for x in played if x], [round(x * 1.2) for x in markers if x])
        self.assertLessEqual(max_depth, 3)
        self.assertLess(seq, len(markers) // 2)
        self.assertEqual(self.room.stats["decoded"], seq)
        self.assertEqual(self.room.stats["concealed"], 0)
        self.assertEqual(self.room.stats["tx"], 0)
        self.assertGreater(self.room.stats["silence_ms"], 0)

    def test_idle_limits_and_shutdown(self):
        self.prepare()
        for i in range(50):
            self.room.tick(i * 0.02)
        self.assertFalse(self.queue, "Do not wake the sink before the first speaker")
        self.room.stats["decoded"] = 1
        # A suspended output must not accumulate seconds of extra latency.
        self.room.audio.driver = "sdl"
        for i in range(3000):
            self.room.tick(1 + i * 0.02)
        self.assertLessEqual(len(self.queue), 3)
        self.assertGreater(len(self.queue), 0)
        self.queue.clear()
        self.room.tick(61.0, draining=True)
        self.room.streams.clear()
        self.room.tick(61.02)
        self.assertFalse(self.queue)

    def test_pulse_waiting_for_prebuffer(self):
        self.prepare()
        self.room.stats["decoded"] = 1
        # A Pulse server can report most of its target as occupied despite
        # draining the last submitted block. Keep feeding one block per tick.
        self.room.audio.queued = lambda: 5 * pulse.FRAME
        for i in range(100):
            self.room.tick(i * 0.02)
            self.assertEqual(len(self.queue), 1)
            self.assertEqual(self.queue.popleft(), (0,) * 320)
        self.assertEqual(self.room.stats["silence_ms"], 2000)
        self.room.audio.playback = bytearray(pulse.FRAME)
        for i in range(100):
            self.room.tick(2 + i * 0.02)
        self.assertFalse(self.queue)

    def test_first_syllable_out_of_order(self):
        self.prepare()
        stats = self.room.stats
        with patch.object(engine, "now", return_value=0.0):
            self.stream.enqueue(0, b"one", stats)
        self.assertEqual(self.stream.pull(0.06, stats), b"one")
        for i in range(1, 100):
            self.assertIsNone(self.stream.pull(0.06 + i * 0.02, stats))
        self.stream.enqueue(2, b"second", stats)
        self.assertIsNone(self.stream.pull(2.06, stats))
        self.assertIsNone(self.stream.pull(2.08, stats))
        self.stream.enqueue(1, b"first", stats)
        self.assertEqual(self.stream.pull(2.10, stats), b"first")
        self.assertEqual(self.stream.pull(2.12, stats), b"second")
        self.assertEqual((stats["concealed"], stats["late"]), (0, 0))
        # A genuine loss is still concealed after a bounded wait.
        for i in range(5):
            self.stream.pull(2.14 + i * 0.02, stats)
        self.stream.enqueue(4, b"after loss", stats)
        for i in range(3):
            self.stream.pull(2.24 + i * 0.02, stats)
        self.assertEqual(stats["concealed"], 1)
        self.assertEqual(self.stream.pull(2.30, stats), b"after loss")

    def test_overlapping_voices(self):
        self.prepare()
        quiet = [1200] * 320
        self.assertEqual(list(engine.mix([quiet])), quiet)
        loud = [30000, 15000, -30000, 0] * 80
        for count in (2, 4, 12):
            block = list(engine.mix([loud] * count))
            self.assertLessEqual(max(map(abs, block)), 32767.001)
            self.assertAlmostEqual(block[0], 2 * block[1])
            self.assertAlmostEqual(block[2], -block[0])
        self.room.streams[1] = SimpleNamespace(
            next=0, start=0, pending={0: quiet}, pull=lambda t, stats: quiet
        )
        self.room.stats["decoded"] = 1
        self.room.tick(1)
        self.assertEqual(list(self.queue), [tuple(quiet)])
        self.assertEqual(self.room.stats["silence_ms"], 0)


class Playback(unittest.TestCase):
    def sink(self):
        stream = pulse.SharedAudio.__new__(pulse.SharedAudio)
        stream.playback = bytearray()
        stream.written = stream.discarded = 0
        stream.speaker = 1
        stream.volume = 1.0
        stream.limiter_gain = 1.0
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

    def test_boost_and_peak_limit(self):
        stream = self.sink()
        quiet = [1234, -1234] * 160
        for level in (0, 80, 100, 125, 150, 200):
            stream.volume = level / 100
            expected = [round(s * stream.volume) for s in quiet]
            self.assertEqual(list(audio.playback_frame(iter(quiet), 0, stream)), expected)
        for count in (1, 2, 4, 12):
            # One participant at 200%, plus normal voices, then 200% master.
            loud = [30000, 15000, -30000, 0] * 80
            mix = engine.mix([[2 * x for x in loud]] + [loud] * (count - 1))
            output = list(audio.playback_frame(mix, 0, stream))
            self.assertLessEqual(max(map(abs, output)), 32767)
            self.assertGreater(output[0], 0)
            self.assertAlmostEqual(output[0], 2 * output[1], delta=2)
            self.assertEqual(output[2], -output[0])
            self.assertLess(stream.limiter_gain, 1)
            for _ in range(8):
                last = stream.limiter_gain
                block = audio.playback_frame(quiet, 8, stream)
                self.assertEqual(len(block), 312)
                self.assertTrue(last <= stream.limiter_gain <= last + 0.125)
            self.assertEqual(stream.limiter_gain, 1)
        stream.play(quiet)
        self.assertEqual(list(array.array("h", stream.playback)), [2 * s for s in quiet])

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
    def check_hotplug(self, ctl):
        alt = "pulse:pdv_spare"

        def plug():
            module = ctl(
                "load-module",
                "module-remap-source",
                "source_name=pdv_spare",
                "master=pdv_signal.monitor",
            )
            until(lambda: alt in audio.devices()["input"])
            return module

        cfg = dict(voice.DEFAULTS, input=alt, output="pulse:" + SINK)
        room = engine.Room(SimpleNamespace(role="host", mode="talk", name="A"), b"", cfg)
        room.ready.add(1)
        room.live = mixer = live.Mixer(room)

        def ready():
            mixer.devices.ensure(time.monotonic())
            return room.audio is not None

        def lost():
            try:
                room.audio.service_playback()
                room.audio.capture()
            except OSError:
                mixer.devices.reset()
                return True
            return False

        try:
            module = plug()
            until(ready)
            self.assertTrue(room.audio.mic)
            self.assertEqual(mixer.devices.pinned, alt)
            ctl("unload-module", module)
            until(lambda: alt not in audio.devices()["input"])
            until(lost)
            until(ready)
            self.assertFalse(room.audio.mic)
            self.assertEqual(room.audio.devices["output"], "pulse:" + SINK)
            module = plug()
            until(lambda: ready() and room.audio.mic)
            self.assertEqual(room.audio.devices["input"], alt)
            mixer.apply(dict(mixer.local, output="pulse:pdv_signal"))
            until(ready)
            self.assertEqual(room.audio.devices["output"], "pulse:pdv_signal")
            self.assertEqual(room.ready, {1})
            ctl("unload-module", module)
            print("Voice: microphone unplugged, listening preserved, mic restored, output changed")
        finally:
            room.close()

    def test_pipewire(self):
        for quantum in (0, 2048):
            with self.subTest(quantum=quantum):
                self.check_output(quantum)
            with self.subTest(quantum=quantum, pauses=True):
                self.check_output(quantum, pauses=True)

    def test_pipewire_cold_start(self):
        # A fresh default-period stream once split the first 400 ms phrase.
        # Exercise a separate audio server and require the same waveform checks.
        self.check_output(0, pauses=True)

    def check_output(self, quantum, pauses=False):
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
            if not quantum and not pauses:
                self.check_hotplug(ctl)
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
            if pauses:
                # Each 400 ms burst is followed by 1.2 s of silence, long
                # enough for the microphone gate and the playback buffer to close.
                source.write((tone[:6400].tobytes() + bytes(38400)) * 16)
            else:
                source.write(tone.tobytes() * 36)
            source.seek(0)
            feed = spawn([*pacat, "--playback", "--device=pdv_signal"], stdin=source)
            until(lambda: len(ctl("list", "short", "sink-inputs").splitlines()) >= 2)
            if not quantum and not pauses:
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
                if host and pauses:
                    cfg.update(activation="voice", gain=120, threshold=-55, hold_ms=500)
                elif host and quantum:
                    cfg.update(activation="voice", gain=120, threshold=-38)
                log = stack.enter_context(tempfile.TemporaryFile())
                proc = voice_fixture.process(
                    libs,
                    cfg,
                    "talk" if host else "listen",
                    host,
                    "127.0.0.1",
                    key,
                    "test",
                    online=True,
                    seconds=8 if pauses else 6,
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
                self.assertGreater(
                    counters["decoded" if i else "tx"], 160 if pauses else 260, counters
                )
                if pauses and not i:
                    self.assertLess(counters["tx"], 300, "Silence must stay off the wire")
                if i:
                    self.assertEqual(counters["tx"], 0)
                    self.assertGreaterEqual(counters["decoded"], 0.98 * counters["rx"], counters)
                    self.assertGreaterEqual(
                        counters["written_ms"] - counters["silence_ms"],
                        counters["decoded"] * 19,
                        counters,
                    )
                    self.assertEqual(counters["discarded_ms"], 0, counters)
                    if pauses:
                        self.assertGreater(counters["silence_ms"], 2000, counters)
                        self.assertEqual(counters["concealed"], 0, counters)
                        self.assertEqual(counters["late"], 0, counters)
                        self.assertEqual(counters["expired"], 0, counters)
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
            if pauses:
                bursts = [sum(run) for playing, run in itertools.groupby(windows) if playing]
                active_gaps = counters["output_underruns"] - counters["drain_underruns"]
                # The start and end may intersect a burst. Require all interior
                # phrases to be intact, and no false activity during pauses.
                print(
                    "Voice resumes",
                    quantum,
                    "burst ms",
                    [n * 20 for n in bursts],
                    "local silence ms",
                    counters["silence_ms"],
                    "active underruns",
                    active_gaps,
                    "final drain",
                    counters["drain_underruns"],
                )
                self.assertLessEqual(active_gaps, 1, "Repeated underruns between phrases")
                self.assertIn(len(bursts), (5, 6), counters)
                for n in bursts[1:-1]:
                    self.assertTrue(18 <= n <= 22, bursts)
                self.assertTrue(90 <= sum(bursts) <= 108, bursts)
                return
            active = windows[windows.index(True) : len(windows) - windows[::-1].index(True)]
            print(
                "Voice output", quantum, "active ms", sum(active) * 20, "span ms", len(active) * 20
            )
            self.assertGreaterEqual(sum(active), 260)
            self.assertGreaterEqual(sum(active), 0.94 * len(active), "Gaps in shared output")


if __name__ == "__main__":
    unittest.main()
