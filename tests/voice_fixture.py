"""Only the test suite runs generated signals and measures the decoded waveform."""
import functools
import json
import math
from pathlib import Path
import statistics
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_voice as voice
import partydeck_voice_engine as engine

_lock = threading.Lock()


def process(*args, probe=False, **kwargs):
    command = (sys.executable, "-B", str(Path(__file__).resolve()), "signal" if probe else "audio")
    with _lock, patch.object(voice, "ENGINE_COMMAND", command):
        return voice.process(*args, **kwargs)


def log(**fields):
    print(json.dumps(fields, ensure_ascii=True), flush=True)


def signal(slot, seq):
    return test_frame(slot, seq % 25)


@functools.lru_cache(maxsize=325)
def test_frame(slot, seq):
    """Deterministic non-musical test signal with varying pitch and amplitude."""
    phase = seq * N
    f = 205 + slot * 48

    def sample(i):
        t = i / 16000
        p = math.tau * f * t + 1.8 * math.sin(48 * t)
        env = 0.65 + 0.26 * math.sin(27 * t) + 0.08 * math.sin(81 * t)
        return int(env * (8200 * math.sin(p) + 3300 * math.sin(2 * p) + 1350 * math.sin(4 * p)))

    return PCM(*(sample(i) for i in range(phase, phase + N)))


def correlation(frame, slot, seq):
    # Opus VOIP has algorithmic delay. Compare on the interior of a frame.
    src = signal(slot, seq)
    a = src[: N - 104]
    b = frame[104:]
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(
        max(1, sum(x * x for x in a) * sum(y * y for y in b))
    )


class MeasuredStream(engine.Stream):
    def pull(self, t, stats):
        seq = self.next
        valid = seq in self.pending and t >= self.start
        pcm = super().pull(t, stats)
        if pcm is not None and synthetic and valid and seq % 10 == 5:
            self.owner.levels.append(sum(x * x for x in pcm) / N)
            self.owner.measures.append(correlation(pcm, self.slot, seq))
        return pcm


class MeasuredRoom(engine.Room):
    def __init__(self, *args):
        super().__init__(*args)
        self.ids, self.pings, self.measures, self.levels = set(), [], [], []

    def handle(self, c, msg):
        if msg[:1] == b"R" and len(msg) == 9 and self.rtt.get(c) == msg[1:]:
            self.pings.append((time.monotonic_ns() - int.from_bytes(msg[1:], "big")) / 1e6)
        super().handle(c, msg)
        self.ids.update(self.streams)

    def tick(self, t, *, draining=False):
        if synthetic and not draining and t < self.active + self.args.seconds and self.seq < self.args.seconds * 50:
            self.send_frame(signal(self.slot, self.seq))
        for sid, stream in self.streams.items():
            stream.owner, stream.slot = self, sid
        super().tick(t, draining=draining)

    def close(self):
        super().close()
        self.test_time = engine.now() - self.active if self.active else 0
        r = self.result()
        if synthetic:
            assert r["decoded"] >= self.args.seconds * 39 and r["rtt_samples"], r
            assert r["rms"] > 300 and r["correlation"] > 0.60 and not r["invalid"], r

    def result(self):
        m = self.stats
        result = {
            "event": "end",
            "role": self.args.role,
            "seconds": round(self.test_time, 2),
            "sources": len(self.ids),
            "tx": m["tx"],
            "rx": m["rx"],
            "decoded": m["decoded"],
            "concealed": m["concealed"],
            "late": m["late"],
            "invalid": m["invalid"],
            "send_drops": m["send_drops"],
            "encoded": m["encoded"],
            "relayed": m["relayed"],
            "rejected": m["rejected"],
            "rtt_samples": len(self.pings),
            "rtt_median_ms": round(statistics.median(self.pings), 2) if self.pings else None,
            "rtt_p95_ms": round(sorted(self.pings)[math.ceil(0.95 * len(self.pings)) - 1], 2)
            if self.pings
            else None,
            "opus_kbps": round(8 * m["encoded_bytes"] * 0.05 / max(m["encoded"], 1), 2),
            "correlation": round(statistics.mean(self.measures), 3) if self.measures else None,
            "rms": round(math.sqrt(statistics.mean(self.levels)), 1) if self.levels else 0,
            "driver_overruns": self.audio.overruns if self.audio else 0,
            "written_ms": getattr(self.audio, "written", 0) // 32,
            "silence_ms": m["silence_ms"],
            "discarded_ms": getattr(self.audio, "discarded", 0) // 32,
            "output_underruns": getattr(self.audio, "underruns", 0),
            "drain_underruns": m["drain_underruns"],
            "expired": m["expired"],
            "recovered_ms": round(m["trim_samples"] / 16, 1),
            "pending": sum(len(stream.pending) for stream in self.streams.values()),
        }
        log(**result)
        return result


def measured_audio(mode, cfg):
    if synthetic:
        # Never open a host device in a synthetic room.
        return SimpleNamespace(
            driver="sdl", mic=None, overruns=0, service_playback=lambda: True,
            finish_capture=lambda: None, close=lambda: None, queued=lambda: 0,
            play=lambda *args: None,
        )
    device = open_audio(mode, cfg)
    log(event="audio", driver=device.driver, capture=bool(device.mic))
    return device


if __name__ == "__main__":
    from partydeck_voice_transport import PCM, N
    from partydeck_voice_audio import open_audio

    synthetic = sys.argv.pop(1) == "signal"
    if synthetic:
        for slot in (0, 1):
            for seq in range(25):
                signal(slot, seq)
    engine.Room, engine.Stream = MeasuredRoom, MeasuredStream
    engine.open_audio = measured_audio
    sys.exit(engine.main())
