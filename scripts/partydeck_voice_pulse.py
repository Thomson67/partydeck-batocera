"""Shared audio for Batocera, through PipeWire's PulseAudio server.

This module runs only in PartyDeck. It never sets a system default or opens an
ALSA device. The native stream API keeps audio I/O off the network wait path.
"""

import ctypes as C
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FRAME = 640  # 20 ms of signed 16-bit mono at 16 kHz
OUTPUT_LIMIT = 8 * FRAME
MAX_DISPATCH = 64
PREFIX = "pulse:"
LOOPBACK = "/var/run/pulse/native"


def server():
    """Use the game session's server or Batocera's /var/run runtime socket."""
    if sys.platform != "linux":
        return None
    if os.environ.get("PULSE_SERVER"):
        return os.environ["PULSE_SERVER"]
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        path = Path(runtime) / "pulse/native"
        if path.is_socket():
            return "unix:" + str(path)
    if Path(LOOPBACK).is_socket() or Path("/usr/bin/batocera-audio").exists():
        return "unix:" + LOOPBACK
    return None


def pactl(endpoint, *args):
    try:
        proc = subprocess.run(
            ["pactl", *args],
            env=dict(os.environ, PULSE_SERVER=endpoint, LC_ALL="C", LANGUAGE="C"),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError("Shared audio server unavailable") from exc
    return proc.stdout.decode("utf-8", errors="replace")


def nodes(text, capture):
    """Parse pactl's C locale. Some Batocera builds lack JSON support."""
    for block in re.split(r"(?m)^(?:Sink|Source) #\d+\s*$", text)[1:]:
        props = {}
        for line in block.splitlines():
            item = line.strip()
            for field in ("Name", "Description", "Monitor of Sink"):
                if item.startswith(field + ":"):
                    props[field] = item.partition(":")[2].strip()
                    break
            else:
                key, sep, value = item.partition(" = ")
                if sep:
                    props[key] = value.strip('"')
        name = props.get("Name", "")
        if not name or len(name) > 500:
            continue
        if capture and (
            name.endswith(".monitor")
            or props.get("device.class") == "monitor"
            or props.get("Monitor of Sink", "n/a") not in ("n/a", "4294967295")
        ):
            continue
        yield name, props


def catalog(endpoint, keys=("input", "output")):
    result = {"driver": "pulse", "labels": {}, "properties": {}, "input": [], "output": []}
    for key in keys:
        capture = key == "input"
        raw = pactl(endpoint, "list", "sources" if capture else "sinks")
        for name, props in nodes(raw, capture):
            ident = PREFIX + name
            result[key].append(ident)
            result["labels"][ident] = props.get("Description") or name
            result["properties"][ident] = props
        # Identical human-readable names can correspond to different USB devices.
        labels = result["labels"]
        duplicates = {
            label
            for label in (labels[n] for n in result[key])
            if sum(labels[n] == label for n in result[key]) > 1
        }
        for n in result[key]:
            if labels[n] in duplicates:
                labels[n] += " · " + n[len(PREFIX) :]
    return result


def normalized(value):
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def resolve(devices, key, saved):
    """Keep stable Pulse IDs. Migrate old SDL labels only on a unique match."""
    if not saved or saved in devices[key] or saved.startswith(PREFIX):
        return saved
    card = normalized(saved.partition(",")[0])
    exact, candidates = [], []
    for ident in devices[key]:
        props = devices["properties"][ident]
        label = props.get("Description", "")
        if saved in (label, props["Name"]):
            exact.append(ident)
        names = [
            props.get(k, "")
            for k in (
                "alsa.card_name",
                "api.alsa.card.name",
                "device.product.name",
                "alsa.long_card_name",
                "Name",
                "Description",
            )
        ]
        if card and any(" " + card + " " in " " + normalized(n) + " " for n in names):
            candidates.append(ident)
    matches = exact or candidates
    return matches[0] if len(matches) == 1 else saved


def choose(endpoint, devices, key, saved):
    ident = resolve(devices, key, saved)
    if not ident:
        which = "Default Source:" if key == "input" else "Default Sink:"
        info = pactl(endpoint, "info")
        name = next(
            (line[len(which) :].strip() for line in info.splitlines() if line.startswith(which)), ""
        )
        ident = PREFIX + name
    if ident not in devices[key]:
        raise OSError("Selected shared audio " + key + " unavailable. Check Voice settings.")
    return ident[len(PREFIX) :].encode("utf-8")


class SampleSpec(C.Structure):
    _fields_ = [("format", C.c_int), ("rate", C.c_uint32), ("channels", C.c_uint8)]


class Buffer(C.Structure):
    _fields_ = [(k, C.c_uint32) for k in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]


def library():
    lib = C.CDLL("libpulse.so.0")
    P, I, B, Z = C.c_void_p, C.c_int, C.c_char_p, C.c_size_t
    for name, result, *args in [
        ("mainloop_new", P),
        ("mainloop_free", None, P),
        ("mainloop_get_api", P, P),
        ("mainloop_iterate", I, P, I, P),
        ("context_new", P, P, B),
        ("context_connect", I, P, B, I, P),
        ("context_get_state", I, P),
        ("context_disconnect", None, P),
        ("context_unref", None, P),
        ("context_errno", I, P),
        ("strerror", B, I),
        ("stream_new", P, P, B, P, P),
        ("stream_connect_playback", I, P, B, P, I, P, P),
        ("stream_connect_record", I, P, B, P, I),
        ("stream_get_state", I, P),
        ("stream_get_device_name", B, P),
        ("stream_get_buffer_attr", C.POINTER(Buffer), P),
        ("stream_readable_size", Z, P),
        ("stream_writable_size", Z, P),
        ("stream_get_underflow_index", C.c_int64, P),
        ("stream_peek", I, P, C.POINTER(P), C.POINTER(Z)),
        ("stream_drop", I, P),
        ("stream_write", I, P, P, Z, P, C.c_int64, I),
        ("stream_disconnect", I, P),
        ("stream_unref", None, P),
    ]:
        fn = getattr(lib, "pa_" + name)
        fn.restype = result
        fn.argtypes = args
    return lib


class SharedAudio:
    driver = "pulse"

    def __init__(self, endpoint, mode, cfg):
        keys = ("output", "input") if mode == "talk" else ("output",)
        devices = catalog(endpoint, keys)
        targets = {key: choose(endpoint, devices, key, cfg[key]) for key in keys}
        self.devices = {key: PREFIX + name.decode("utf-8") for key, name in targets.items()}
        self.source = targets.get("input")
        self.pa = pa = library()
        self.loop = self.context = self.speaker = self.mic = None
        self.pending = bytearray()
        self.playback = bytearray()
        self.written = self.discarded = 0
        self.underruns = 0
        self.last_underflow = -1
        self.overruns = 0
        self.volume = cfg["volume"] / 100
        self.limiter_gain = 1.0
        try:
            self.loop = pa.pa_mainloop_new()
            if not self.loop:
                raise OSError("Audio main loop unavailable")
            self.context = pa.pa_context_new(pa.pa_mainloop_get_api(self.loop), b"PartyDeck Voice")
            # PA_CONTEXT_NOAUTOSPAWN. Only use the running desktop server.
            if (
                not self.context
                or pa.pa_context_connect(self.context, endpoint.encode(), 1, None) < 0
            ):
                raise OSError("Shared audio connection failed")
            self.wait(self.context, pa.pa_context_get_state, 4, "server")
            self.speaker = self.open(targets["output"], False)
            attr = pa.pa_stream_get_buffer_attr(self.speaker)
            self.target = attr.contents.tlength if attr else 6 * FRAME
            if mode == "talk":
                self.mic = self.open(targets["input"], True)
        except Exception:
            self.close()
            raise

    def error(self, stage):
        reason = self.pa.pa_strerror(self.pa.pa_context_errno(self.context))
        return OSError(f"PulseAudio {stage}: {(reason or b'error').decode(errors='replace')}")

    def wait(self, obj, state, ready, stage):
        deadline = time.monotonic() + 2
        while True:
            status = state(obj)
            if status == ready:
                return
            if status > ready or self.pa.pa_mainloop_iterate(self.loop, 0, None) < 0:
                raise self.error(stage)
            if time.monotonic() >= deadline:
                raise OSError("PulseAudio timeout opening " + stage)
            time.sleep(0.002)

    def open(self, name, capture):
        pa = self.pa
        role = "microphone" if capture else "playback"
        spec = SampleSpec(3, 16000, 1)  # PA_SAMPLE_S16LE
        stream = pa.pa_stream_new(self.context, role.encode(), C.byref(spec), None)
        if not stream:
            raise self.error(role)
        try:
            flags = 0x0200  # PA_STREAM_DONT_MOVE
            unused = 0xFFFFFFFF
            if capture:
                flags |= 0x2000  # PA_STREAM_ADJUST_LATENCY
                attr = Buffer(10 * FRAME, unused, unused, unused, FRAME)
                rc = pa.pa_stream_connect_record(stream, name, C.byref(attr), flags)
            else:
                # Keep the client buffer independent of the output device latency.
                # Large PipeWire periods may span several 20 ms Opus packets.
                # Prime with four frames (80 ms) to leave one more tick for
                # startup jitter. The running stream stays warm between words.
                attr = Buffer(12 * FRAME, 6 * FRAME, 4 * FRAME, FRAME // 2, unused)
                rc = pa.pa_stream_connect_playback(stream, name, C.byref(attr), flags, None, None)
            if rc < 0:
                raise self.error(role)
            self.wait(stream, pa.pa_stream_get_state, 2, role)
            if pa.pa_stream_get_device_name(stream) != name:
                raise OSError("Server could not select the requested " + role)
            return stream
        except Exception:
            self.release(stream)
            raise

    def pump(self):
        pa = self.pa
        # A single dispatch can service just one of several pending requests.
        # On small USB periods they arrive faster than the 2–3 ms service tick.
        # Drain what is ready without blocking or starving the network loop.
        for _ in range(MAX_DISPATCH):
            dispatched = pa.pa_mainloop_iterate(self.loop, 0, None)
            if dispatched < 0:
                raise self.error("connection")
            if not dispatched:
                break
        if pa.pa_context_get_state(self.context) != 4:
            raise self.error("connection")
        if pa.pa_stream_get_state(self.speaker) != 2:
            raise self.error("playback")
        if self.mic and pa.pa_stream_get_state(self.mic) != 2:
            raise self.error("microphone")
        if self.mic and pa.pa_stream_get_device_name(self.mic) != self.source:
            raise OSError("Microphone changed")
        # A dry stream after the end of a phrase is normal. Only count
        # advances *inside* the data submitted for this stream.
        if self.written:
            index = pa.pa_stream_get_underflow_index(self.speaker)
            if index > self.last_underflow:
                self.last_underflow = index
                if 0 < index < self.written:
                    self.underruns += 1

    def capture(self):
        if not self.mic:
            return None
        pa = self.pa
        for _ in range(16):
            size = pa.pa_stream_readable_size(self.mic)
            if size == C.c_size_t(-1).value:
                raise self.error("microphone")
            if not size:
                break
            ptr, count = C.c_void_p(), C.c_size_t()
            if pa.pa_stream_peek(self.mic, C.byref(ptr), C.byref(count)) < 0:
                raise self.error("microphone")
            if not count.value:
                break
            # A null pointer with positive length represents a gap, i.e. silence.
            if count.value <= 10 * FRAME:
                self.pending.extend(C.string_at(ptr, count.value) if ptr else bytes(count.value))
            else:
                self.overruns += 1
            if pa.pa_stream_drop(self.mic) < 0:
                raise self.error("microphone")
        if len(self.pending) > 6 * FRAME:
            del self.pending[:-FRAME]
            self.overruns += 1
        if len(self.pending) >= FRAME:
            pcm = (C.c_int16 * 320).from_buffer_copy(self.pending)
            del self.pending[:FRAME]
            return pcm

    def writable(self):
        size = self.pa.pa_stream_writable_size(self.speaker)
        if size == C.c_size_t(-1).value:
            raise self.error("playback")
        return size

    def flush_playback(self):
        if not self.playback:
            return
        # A server request can end in the middle of a packet. Keep the unplayed
        # suffix and submit whole S16 samples without waiting for a full packet.
        size = min(self.writable(), len(self.playback)) & ~1
        if size:
            data = bytes(self.playback[:size])
            if self.pa.pa_stream_write(self.speaker, data, size, None, 0, 0) < 0:
                raise self.error("playback")
            del self.playback[:size]
            self.written += size

    def service_playback(self):
        # Listen-only sessions also need to dispatch Pulse events between ticks.
        self.pump()
        self.flush_playback()
        return True

    def queued(self):
        return len(self.playback) + max(0, self.target - self.writable())

    def play(self, block, trim=0):
        from partydeck_voice_audio import playback_frame

        self.playback.extend(bytes(playback_frame(block, trim, self)))
        self.flush_playback()
        if len(self.playback) > OUTPUT_LIMIT:
            # Bound delay even if a device is suspended while a game runs.
            excess = len(self.playback) - OUTPUT_LIMIT
            del self.playback[:excess]
            self.discarded += excess

    def release(self, stream):
        self.pa.pa_stream_disconnect(stream)
        self.pa.pa_stream_unref(stream)

    def finish_capture(self):
        if self.mic:
            self.release(self.mic)
            self.mic = None
        self.pending.clear()

    def close(self):
        self.finish_capture()
        self.playback.clear()
        if self.speaker:
            self.release(self.speaker)
            self.speaker = None
        if self.context:
            self.pa.pa_context_disconnect(self.context)
            self.pa.pa_context_unref(self.context)
            self.context = None
        if self.loop:
            self.pa.pa_mainloop_free(self.loop)
            self.loop = None
