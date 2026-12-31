"""Use the shared audio server on Batocera without changing game or desktop settings."""

import ctypes as C
import os
from pathlib import Path

import partydeck_voice_pulse as pulse

MAX_VOLUME = 200


class Spec(C.Structure):
    _fields_ = [
        ("freq", C.c_int),
        ("format", C.c_uint16),
        ("channels", C.c_uint8),
        ("silence", C.c_uint8),
        ("samples", C.c_uint16),
        ("padding", C.c_uint16),
        ("size", C.c_uint32),
        ("callback", C.c_void_p),
        ("userdata", C.c_void_p),
    ]


def audio():
    if os.name == "nt":
        import pygame

        s = C.CDLL(str(Path(pygame.__file__).parent / "SDL2.dll"))
    else:
        s = C.CDLL("libSDL2-2.0.so.0")
    I, U, B, P = C.c_int, C.c_uint32, C.c_char_p, C.c_void_p
    for name, r, *args in [
        ("InitSubSystem", I, U),
        ("QuitSubSystem", None, U),
        ("GetError", B),
        ("GetCurrentAudioDriver", B),
        ("GetNumAudioDevices", I, I),
        ("GetAudioDeviceName", B, I, I),
        ("OpenAudioDevice", U, B, I, P, P, I),
        ("PauseAudioDevice", None, U, I),
        ("CloseAudioDevice", None, U),
        ("GetQueuedAudioSize", U, U),
        ("ClearQueuedAudio", None, U),
        ("DequeueAudio", U, U, P, U),
        ("QueueAudio", I, U, P, U),
        ("GetAudioDeviceStatus", I, U),
    ]:
        fn = getattr(s, "SDL_" + name)
        fn.restype = r
        fn.argtypes = args
    if s.SDL_InitSubSystem(0x10) != 0:
        raise OSError(s.SDL_GetError().decode(errors="replace"))
    return s


def names(s, capture):
    found = []
    for i in range(s.SDL_GetNumAudioDevices(capture)):
        raw = s.SDL_GetAudioDeviceName(i, capture)
        if raw:
            name = raw.decode(errors="replace")
            if name not in found:
                found.append(name)
    return found


def devices():
    endpoint = pulse.server()
    if endpoint:
        return pulse.catalog(endpoint)
    s = audio()
    try:
        return {
            "input": names(s, 1),
            "output": names(s, 0),
            "driver": s.SDL_GetCurrentAudioDriver().decode(),
        }
    finally:
        s.SDL_QuitSubSystem(0x10)


def open_audio(mode, cfg):
    endpoint = pulse.server()
    if endpoint:
        return pulse.SharedAudio(endpoint, mode, cfg)
    if any(cfg[key].startswith(pulse.PREFIX) for key in ("output", "input")):
        raise OSError("Shared audio server unavailable")
    return Audio(mode, cfg)


def playback_frame(block, trim, device):
    # Both the personal mix and the speaker gain may exceed unity. Limit the
    # final 20 ms block as a whole, before int16 conversion, with no extra queue.
    scaled = [x * device.volume for x in block]
    peak = max(map(abs, scaled), default=0)
    ceiling = 32767 / peak if peak > 32767 else 1.0
    start = min(ceiling, device.limiter_gain)
    # Attack immediately. Recover over up to eight frames to avoid pumping.
    end = device.limiter_gain = min(ceiling, start + 0.125)
    if start == end:
        samples = [round(x * start) for x in scaled]
    else:
        step = (end - start) / max(1, len(scaled))
        samples = [round(x * (start + i * step)) for i, x in enumerate(scaled)]
    if trim:
        # A short overlap keeps the splice continuous. No processing at
        # nominal playout speed or on the transmitted signal.
        bridge = [
            (samples[128 + i] * (32 - i) + samples[128 + i + trim] * i) // 32 for i in range(32)
        ]
        samples[128 : 160 + trim] = bridge
    return (C.c_int16 * len(samples))(*samples)


class Audio:
    """SDL2 for standalone machines without a shared server and virtual tests."""

    driver = "sdl"

    def __init__(self, mode, cfg):
        self.s = audio()
        self.mic = self.speaker = 0
        self.overruns = 0
        self.volume = cfg["volume"] / 100
        self.limiter_gain = 1.0
        try:
            self.speaker = self.open(cfg["output"], 0)
            if mode == "talk":
                self.mic = self.open(cfg["input"], 1)
        except Exception:
            self.close()
            raise

    def open(self, name, capture):
        if name and name not in names(self.s, capture):
            raise OSError("Selected audio device unavailable. Check Voice settings.")
        # SDL2 needs power-of-two periods. Accumulate the resulting PCM into
        # independent 20 ms frames for Opus, including on slow audio drivers.
        spec = Spec(16000, 0x8010, 1, 0, 256)
        device = self.s.SDL_OpenAudioDevice(
            name.encode() if name else None, capture, C.byref(spec), None, 0
        )
        if not device:
            raise OSError(self.s.SDL_GetError().decode(errors="replace"))
        self.s.SDL_PauseAudioDevice(device, 0)
        return device

    def capture(self):
        if not self.mic:
            return None
        if self.s.SDL_GetAudioDeviceStatus(self.mic) != 1:
            raise OSError("Microphone disconnected")
        waiting = self.s.SDL_GetQueuedAudioSize(self.mic)
        if waiting > 640 * 6:
            self.s.SDL_ClearQueuedAudio(self.mic)
            self.overruns += 1
            return None
        if waiting < 640:
            return None
        pcm = (C.c_int16 * 320)()
        if self.s.SDL_DequeueAudio(self.mic, pcm, 640) == 640:
            return pcm

    def service_playback(self):
        if self.s.SDL_GetAudioDeviceStatus(self.speaker) != 1:
            raise OSError("Playback disconnected")
        # Backpressure on playout only. Keep processing the microphone and the
        # network while the sink already has 60 ms of samples to consume.
        return self.s.SDL_GetQueuedAudioSize(self.speaker) < 640 * 3

    def finish_capture(self):
        if self.mic:
            self.s.SDL_CloseAudioDevice(self.mic)
            self.mic = 0

    def queued(self):
        return self.s.SDL_GetQueuedAudioSize(self.speaker)

    def play(self, block, trim=0):
        if self.s.SDL_GetAudioDeviceStatus(self.speaker) != 1:
            raise OSError("Playback disconnected")
        if self.s.SDL_GetQueuedAudioSize(self.speaker) > 640 * 5:
            self.s.SDL_ClearQueuedAudio(self.speaker)
            self.overruns += 1
        data = playback_frame(block, trim, self)
        if self.s.SDL_QueueAudio(self.speaker, data, C.sizeof(data)):
            raise OSError("Playback unavailable")

    def close(self):
        for d in (self.mic, self.speaker):
            if d:
                self.s.SDL_CloseAudioDevice(d)
        self.s.SDL_QuitSubSystem(0x10)
