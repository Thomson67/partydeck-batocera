"""Shared microphone processing and an explicit, offline, memory-only sound check."""

import math
import threading
import time
from collections import deque

# Settings apply to this PC only. The gain never changes the system mixer.
DEFAULTS = dict(activation="continuous", gain=100, threshold=-40, hold_ms=500)
LIMITS = {"gain": (25, 200, 5), "threshold": (-60, -15, 1), "hold_ms": (100, 1500, 100)}
PREROLL = 3  # keep 60 ms before the threshold crossing


class Gate:
    def __init__(self, cfg):
        self.continuous = cfg["activation"] == "continuous"
        self.threshold = cfg["threshold"]
        self.gain = cfg["gain"] / 100
        self.hold = cfg["hold_ms"] // 20
        self.buffer = deque(maxlen=PREROLL)
        self.reset()

    def reset(self):
        self.buffer.clear()
        self.level = -80
        self.clipped = self.active = False
        self.remaining = 0

    def process(self, frame):
        if self.gain != 1:
            for i, sample in enumerate(frame):
                frame[i] = max(-32768, min(32767, round(sample * self.gain)))
        energy = sum(x * x for x in frame) / len(frame)
        self.level = max(-80, 10 * math.log10(max(1, energy) / (32768**2)))
        self.clipped = max(frame) >= 32767 or min(frame) <= -32768
        # A small hysteresis and a release delay keep the ends of words intact.
        if self.continuous or self.level >= self.threshold - (3 if self.active else 0):
            self.remaining = self.hold
        elif self.remaining:
            self.remaining -= 1
        else:
            self.active = False
            self.buffer.append(frame)
            return ()
        self.active = True
        if not self.buffer:
            return (frame,)
        ready = (*self.buffer, frame)
        self.buffer.clear()
        return ready


def reference_tone():
    """Two seconds of a low-level 450 Hz sine, with 60 ms fades."""
    for i in range(100):
        yield [
            round(
                4700 * min(1, n / 960, (31999 - n) / 960) * math.sin(2 * math.pi * 450 * n / 16000)
            )
            for n in range(i * 320, (i + 1) * 320)
        ]


class MicTest:
    """Capture only on request, close capture before replay, never join a room."""

    def __init__(self, cfg, calibrate=False, output_only=False):
        self.cfg = cfg.copy()
        self.calibrate = calibrate
        self.output_only = output_only
        self.phase = "opening_output" if output_only else "opening"
        self.level = self.peak = -80
        self.progress = 0
        self.clipped = self.active = self.triggered = False
        self.suggestion = None
        self.delivery = {}
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="Voice sound check", daemon=True)

    def start(self):
        self.thread.start()

    def cancel(self):
        self.stop.set()

    def replay(self, device, frames):
        self.phase = "tone" if self.output_only else "replaying"
        self.progress = 0
        start = time.monotonic()
        silence = (0,) * 320
        count = len(frames)
        for i, block in enumerate(frames):
            while True:
                if self.stop.is_set():
                    return "cancelled"
                can_play = device.service_playback()
                elapsed = time.monotonic() - start
                if elapsed > count * 0.02 + 3:
                    raise TimeoutError
                # The whole preview is already available. Feed the first 80 ms
                # together so waking a suspended sink cannot cut the first word.
                if can_play and elapsed >= (i - 3) * 0.02:
                    break
                self.stop.wait(0.003)
            device.play(block if block is not None else silence)
            self.progress = (i + 1) / count
        # A sink naturally runs dry at the end of the last block. PipeWire can
        # report that at a resampling boundary slightly before the byte total.
        # Only treat starvation while feeding the signal as an interruption.
        gaps = device.underruns if device.driver == "pulse" else 0
        until = time.monotonic() + 0.45
        while time.monotonic() < until and not self.stop.wait(0.004):
            device.service_playback()
            if not device.queued():
                break
        if device.driver == "pulse":
            self.delivery = dict(
                submitted=device.written,
                discarded=device.discarded,
                gaps=gaps,
                drain_events=device.underruns - gaps,
                last_index=device.last_underflow,
            )
            if device.discarded or device.written != count * 640 or gaps:
                return "interrupted"
        return "done"

    def run(self):
        from partydeck_voice_audio import open_audio

        device = None
        frames = []
        gate = Gate(self.cfg)
        result = "error"
        try:
            if self.stop.is_set():
                return
            if self.output_only:
                device = open_audio("listen", self.cfg)
                frames.extend(reference_tone())
                result = self.replay(device, frames)
                return
            device = open_audio("talk", self.cfg)
            self.phase = "calibrating" if self.calibrate else "recording"
            count = 100 if self.calibrate else 200
            levels = []
            deadline = time.monotonic() + count * 0.02 + 3
            while len(levels) < count:
                if self.stop.wait(0.002):
                    return
                if time.monotonic() > deadline:
                    raise TimeoutError
                device.service_playback()
                frame = device.capture()
                if frame is None:
                    continue
                batch = gate.process(frame)
                self.level = gate.level
                self.peak = max(self.peak, gate.level)
                self.active = gate.active
                self.clipped |= gate.clipped
                self.triggered |= gate.active
                levels.append(self.level)
                self.progress = len(levels) / count
                if not self.calibrate:
                    frames.append(None)
                    if batch:
                        frames[-len(batch) :] = batch
            # The input must be closed before any sound leaves the speakers.
            device.finish_capture()
            gate.reset()
            self.active = False
            self.level = -80
            if self.calibrate:
                # The upper quartile ignores brief clicks. Never infer a useful
                # setting from a muted microphone or a very loud room.
                floor = sorted(levels)[75]
                if floor <= -79 or floor > -24:
                    result = "noise_error"
                else:
                    self.suggestion = max(-60, min(-15, round(floor) + 9))
                    result = "calibrated"
                return
            if self.peak <= -79 or not self.triggered:
                result = "quiet"
                return
            result = self.replay(device, frames)
        except (OSError, ValueError, AttributeError, RuntimeError):
            result = "error"
        finally:
            frames.clear()
            gate.reset()
            if device is not None:
                device.close()
            self.active = False
            self.phase = "cancelled" if self.stop.is_set() else result
