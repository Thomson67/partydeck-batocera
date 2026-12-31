"""Local in-game mixer. No control messages or mute choices go to other players."""

import json
import os
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import partydeck_voice_mic as mic
import partydeck_voice_tags as tags
from partydeck_voice_audio import MAX_VOLUME, open_audio

RANGES = {"volume": (0, MAX_VOLUME, 5), **mic.LIMITS}
DEFAULTS = {
    **mic.DEFAULTS,
    "volume": 80,
    "muted": False,
    "input": "",
    "output": "",
    "badge": True,
    "badge_style": tags.DEFAULT_STYLE,
}


def settings(values):
    result = {key: values.get(key, default) for key, default in DEFAULTS.items()}
    for key, (low, high, _) in RANGES.items():
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError
    if (
        type(result["badge"]) is not bool
        or not isinstance(result["badge_style"], str)
        or result["badge_style"] not in tags.STYLES
        or type(result["muted"]) is not bool
        or result["activation"] not in ("voice", "continuous")
    ):
        raise ValueError
    for key in ("input", "output"):
        name = result[key]
        if not isinstance(name, str) or len(name) > 512 or "\0" in name:
            raise ValueError
    return result


def open_devices(mode, cfg, listening):
    try:
        return open_audio(mode, cfg)
    except OSError:
        if mode != "talk" or listening:
            raise
        # If only the selected mic is missing, keep hearing the room.
        return open_audio("listen", cfg)


def discard(future):
    if not future.cancelled() and future.exception() is None:
        future.result().close()


class Devices:
    """Keep control traffic and mixing responsive while Pulse enumerates and opens devices."""

    def __init__(self, room):
        self.room = room
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-device")
        self.opening = None
        self.retry = 0
        self.pinned = ""

    def reset(self):
        if self.opening:
            self.opening.cancel()
            self.opening.add_done_callback(discard)
            self.opening = None
        self.retry = 0
        if self.room.audio:
            self.room.audio.close()
            self.room.audio = None
        if self.room.gate:
            self.room.gate.reset()

    def ensure(self, now):
        room = self.room
        mode = room.args.mode
        if room.audio and (mode == "listen" or room.audio.mic):
            return False
        if not self.opening:
            if now >= self.retry:
                cfg = room.cfg.copy()
                if self.pinned:
                    cfg["input"] = self.pinned
                self.opening = self.worker.submit(open_devices, mode, cfg, bool(room.audio))
            return False
        if not self.opening.done():
            return False
        pending, self.opening = self.opening, None
        self.retry = now + 1.5
        try:
            device = pending.result()
        except OSError:
            return False
        if room.audio:
            room.audio.close()
        room.audio = device
        device.volume = room.cfg["volume"] / 100
        if device.mic:
            # Even a system default or legacy SDL name can resolve to a different
            # source after a USB disconnect. Only resume on the original Pulse ID.
            self.pinned = getattr(device, "devices", {}).get("input", "")
        return True

    def close(self):
        if self.opening:
            self.opening.cancel()
            self.opening.add_done_callback(discard)
            self.opening = None
        self.worker.shutdown(wait=False)


class Mixer:
    def __init__(self, room):
        self.room = room
        self.local = settings(room.cfg)
        self.devices = Devices(room)
        self.muted = set()
        self.levels = {}
        self.ids = {}
        self.serial = 0
        self.ack = 0
        self.activity = {}
        self.pipe = self.child = None
        self.next_read = self.next_update = 0

    def apply(self, values, reselect=None):
        cfg = settings(values)
        room = self.room
        if room.gate and any(cfg[k] != self.local[k] for k in (*mic.DEFAULTS, "muted")):
            # Drop the old pre-roll on mute and unmute. Never replay a private word.
            room.gate = mic.Gate(cfg)
        if room.args.mode == "listen":
            cfg["input"] = self.local["input"]
        if cfg["input"] != self.local["input"] or reselect == "input":
            self.devices.pinned = ""
        if reselect in ("input", "output") or any(
            cfg[k] != self.local[k] for k in ("input", "output")
        ):
            self.devices.reset()
        room.cfg.update({k: cfg[k] for k in (*mic.DEFAULTS, "volume", "input", "output")})
        if room.audio:
            room.audio.volume = cfg["volume"] / 100
        self.local = cfg

    def forget(self, slot):
        self.ids.pop(slot, None)
        self.levels.pop(slot, None)
        self.muted.discard(slot)
        self.activity.pop(slot, None)
        self.next_update = 0

    def receive(self, slot, block, now):
        # Decoding and relay always continue. Only the local mix is affected.
        if max(block) > 400 or min(block) < -400:
            self.activity[slot] = now + 0.32
        level = self.levels.get(slot, 100)
        if slot in self.muted or not level:
            return None
        if level == 100:
            return block
        return [v * level / 100 for v in block]

    def snapshot(self, now):
        room = self.room
        people = []
        for slot, name in sorted(room.names.items()):
            if slot == room.slot:
                continue
            if slot not in self.ids:
                self.serial += 1
                self.ids[slot] = self.serial
            people.append(
                dict(
                    id=self.ids[slot],
                    name=name,
                    host=slot == 0,
                    talking=now < self.activity.get(slot, 0),
                    muted=slot in self.muted,
                    volume=self.levels.get(slot, 100),
                )
            )
        return dict(
            ack=self.ack,
            connected=bool(room.ready),
            people=people,
            local=self.local,
            audio_ready=bool(room.audio),
            mic_ready=bool(room.audio and room.audio.mic),
            actual={**getattr(room.audio, "devices", {}), "input": self.devices.pinned},
            mode=room.args.mode,
            name=room.args.name,
            host=room.host,
            level=round(room.gate.level) if room.gate and not self.local["muted"] else -80,
        )

    def command(self, data):
        if data.get("type") == "local":
            self.apply(data["settings"], data.get("reselect"))
        elif data.get("type") == "peer":
            slot = next((s for s, uid in self.ids.items() if uid == data.get("id")), None)
            if slot is None or slot not in self.room.names:
                return
            level, muted = data.get("volume"), data.get("muted")
            if type(level) is not int or not 0 <= level <= MAX_VOLUME or type(muted) is not bool:
                return
            self.levels[slot] = level
            (self.muted.add if muted else self.muted.discard)(slot)
        self.next_update = 0

    def start(self, options):
        # Only the local UI receives mixer state. No invitation or audio.
        path = Path(options["state"])
        try:
            self.apply(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        try:
            self.pipe, other = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            self.pipe.setblocking(False)
            with other:
                self.child = subprocess.Popen(
                    [
                        sys.executable,
                        "-B",
                        str(Path(__file__).with_name("partydeck_voice_overlay.py")),
                        str(other.fileno()),
                    ],
                    pass_fds=(other.fileno(),),
                    stdin=subprocess.DEVNULL,
                    env=dict(os.environ, PYGAME_HIDE_SUPPORT_PROMPT="1", SDL_AUDIODRIVER="dummy"),
                )
                self.pipe.send(json.dumps(options).encode())
        except (OSError, ValueError, subprocess.SubprocessError):
            self.close_panel()

    def poll(self, now):
        if not self.pipe or now < self.next_read:
            return
        self.next_read = now + 0.015
        try:
            for _ in range(12):
                try:
                    raw = self.pipe.recv(16384)
                except BlockingIOError:
                    break
                if not raw:
                    raise EOFError
                data = json.loads(raw)
                self.command(data)
                self.ack = data.get("revision", 0)
            if now >= self.next_update:
                self.next_update = now + 0.10
                self.pipe.send(json.dumps(self.snapshot(now)).encode())
        except BlockingIOError:
            pass  # A slow renderer must never delay audio.
        except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError):
            self.pipe.close()
            self.pipe = None

    def close(self):
        self.devices.close()
        self.close_panel()

    def close_panel(self):
        if self.pipe:
            self.pipe.close()
            self.pipe = None
        if self.child:
            try:
                self.child.wait(timeout=0.45)
            except subprocess.TimeoutExpired:
                self.child.terminate()
                try:
                    self.child.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait()
            self.child = None
