"""PartyDeck Voice. A game adapter supplies a short-lived room ticket via stdin.
A single instance per machine, independent of Wine, game processes and accounts.
"""

import argparse
import collections
import hmac
import json
import math
import os
import secrets
import signal as signals
import struct
import sys
import time

import partydeck_voice_mic as mic
from partydeck_voice_audio import open_audio
from partydeck_voice_room import Meeting, route

# Signed 16-bit mono at 16 kHz. Only the local speaker receives these samples.
SILENCE = (0,) * 320
FRAME_BYTES = 2 * len(SILENCE)


def now():
    return time.monotonic()


def mix(parts):
    if len(parts) == 1:
        return parts[0]
    samples = list(map(sum, zip(*parts)))
    peak = max(map(abs, samples), default=0)
    # Keep the relative levels intact when several loud voices coincide.
    scale = min(1 / math.sqrt(len(parts)), 32767 / max(1, peak))
    return (s * scale for s in samples)


class Stream:
    def __init__(self):
        self.dec = Decoder()
        self.pending = {}
        self.next = None
        self.start = 0
        self.gaps = 0
        self.empty_ticks = 0
        self.reorder_wait = 0

    def enqueue(self, seq, blob, stats):
        if self.next is None or seq - self.next > 50:
            stats["expired"] += len(self.pending)
            self.pending.clear()
            self.next = seq
            self.start = now() + 0.045
            self.gaps = 0
            self.empty_ticks = self.reorder_wait = 0
        # If playback is behind, keep the 12 most recent frames instead of
        # clearing the entire queue (an audible quarter-second dropout).
        while seq - self.next > 12:
            if self.pending.pop(self.next, None) is not None:
                stats["expired"] += 1
            self.next += 1
        if seq < self.next or seq in self.pending:
            stats["late"] += 1
            return
        self.pending[seq] = blob

    def pull(self, t, stats):
        if self.next is None or t < self.start:
            return None
        # A capture device and its remote playback clock may drift. Do not mark
        # a frame lost until a later one arrives, or underruns become permanent.
        if not self.pending:
            self.empty_ticks += 1
            return None
        # A returning speaker may send the pre-roll in a burst. If a later
        # packet gets here first, allow two ticks for the missing onset.
        # In-order speech still resumes immediately, even after a long pause.
        if self.empty_ticks >= 3 and self.next not in self.pending and self.reorder_wait < 2:
            self.reorder_wait += 1
            return None
        self.empty_ticks = self.reorder_wait = 0
        seq = self.next
        self.next += 1
        data = self.pending.pop(seq, None)
        self.gaps = 0 if data else self.gaps + 1
        if self.gaps > 3:
            # Resume on the first valid queued packet after a long burst.
            self.next = min(self.pending)
            self.gaps = 0
            return None
        if not data:
            if self.pending:
                stats["concealed"] += 1
            return self.dec.decode(None)
        frame = self.dec.decode(data)
        if frame is None:
            stats["invalid"] += 1
        else:
            stats["decoded"] += 1
        return frame


class Room:
    def __init__(self, args, key, cfg):
        self.host = args.role == "host"
        self.meeting = None
        self.key = key
        self.cfg = cfg
        self.args = args
        self.gate = mic.Gate(mic.DEFAULTS | cfg) if args.mode == "talk" else None
        self.slot = 0 if self.host else None
        self.peers = {}
        self.ready = set()
        self.streams = {}
        self.stats = collections.Counter()
        self.names = {0: args.name} if self.host else {}
        self.rtt = {}
        self.seq = 0
        self.wire = self.audio = self.enc = None
        self.active = None
        self.stopping = False
        self.live = None

    def stop(self, *_):
        self.stopping = True

    def should_stop(self):
        # Also release capture if the launcher exits without running its cleanup.
        if self.args.parent and os.getppid() != self.args.parent:
            self.stopping = True
        return self.stopping

    def ready_peer(self, c):
        self.ready.add(c)
        if self.active is None:
            self.active = now()
        if self.host:
            for slot, name in self.names.items():
                self.wire.send(c, b"N" + bytes([slot]) + name.encode())
        else:
            self.wire.send(c, b"N" + bytes([self.slot]) + self.args.name.encode())

    def proof(self, label, body):
        return hmac.digest(self.key, b"PDV1" + label + body, "sha256")

    def connect(self, c):
        used = {p["slot"] for p in self.peers.values()}
        slot = next(i for i in range(1, 13) if i not in used)
        seed = bytes([slot]) + secrets.token_bytes(24)
        self.peers[c] = {"slot": slot, "seed": seed, "at": now(), "last": 0, "count": 0}
        if self.host:
            self.wire.send(c, b"H" + seed)

    def handle(self, c, msg):
        p = self.peers.get(c)
        if not p:
            return
        op = msg[:1]
        data = msg[1:]
        if c not in self.ready:
            if op == b"H" and not self.host and len(data) == 25 and 1 <= data[0] <= 12:
                p["seed"] = data + secrets.token_bytes(24)
                self.wire.send(c, b"J" + p["seed"][25:] + self.proof(b"guest", p["seed"]))
            elif op == b"J" and self.host and len(data) == 56:
                seed = p["seed"] + data[:24]
                if not hmac.compare_digest(data[24:], self.proof(b"guest", seed)):
                    self.stats["rejected"] += 1
                    net.pd_drop(c)
                    return
                self.wire.send(c, b"K" + self.proof(b"host", seed))
                self.ready_peer(c)
            elif (
                op == b"K"
                and not self.host
                and len(p["seed"]) == 49
                and hmac.compare_digest(data, self.proof(b"host", p["seed"]))
            ):
                self.slot = p["seed"][0]
                self.ready_peer(c)
            return
        if op == b"N" and 2 <= len(data) <= 65 and data[0] <= 12:
            slot = data[0]
            if self.host and (slot != p["slot"] or slot in self.names):
                return
            name = clean_name(data[1:].decode(errors="ignore"))
            self.names[slot] = name
            if self.host:
                for d in self.ready - {c}:
                    self.wire.send(d, b"N" + bytes([slot]) + name.encode())
            return
        if op == b"X" and not self.host and len(data) == 1:
            self.names.pop(data[0], None)
            if self.live:
                self.live.forget(data[0])
            old = self.streams.pop(data[0], None)
            if old:
                old.dec.close()
            return
        if op == b"P" and len(data) == 8:
            self.wire.send(c, b"R" + data, False)
            return
        if op == b"R" and len(data) == 8 and self.rtt.get(c) == data:
            self.rtt.pop(c, None)
            return
        if op != b"A" or not 6 <= len(data) <= 1280:
            return
        src, seq = struct.unpack("!BI", data[:5])
        if src > 12 or src == self.slot or (self.host and src != p["slot"]):
            return
        if now() - p["last"] >= 1:
            p.update(last=now(), count=0)
        p["count"] += 1
        if p["count"] > 80 * (1 if self.host else 12):
            return
        if self.host:
            for d in self.ready - {c}:
                if self.wire.send(d, msg, False):
                    self.stats["relayed"] += 1
        self.stats["rx"] += 1
        self.stats["rx_bytes"] += len(data) - 5
        if src not in self.streams:
            self.streams[src] = Stream()
        self.streams[src].enqueue(seq, data[5:], self.stats)

    def drop(self, c):
        if c in self.ready:
            self.ready.discard(c)
            if self.host:
                sid = self.peers[c]["slot"]
                self.names.pop(sid, None)
                if self.live:
                    self.live.forget(sid)
                for d in self.ready:
                    self.wire.send(d, b"X" + bytes([sid]))
                old = self.streams.pop(sid, None)
                if old:
                    old.dec.close()
        self.peers.pop(c, None)
        self.rtt.pop(c, None)

    def send_frame(self, frame):
        blob = self.enc.encode(frame)
        self.stats["encoded"] += 1
        self.stats["encoded_bytes"] += len(blob)
        msg = b"A" + struct.pack("!BI", self.slot, self.seq) + blob
        self.seq += 1
        for c in self.ready:
            if self.wire.send(c, msg, False):
                self.stats["tx"] += 1
            else:
                self.stats["send_drops"] += 1

    def tick(self, t, *, draining=False):
        parts = []
        backlog = max((len(st.pending) for st in self.streams.values()), default=0)
        for sid, stream in self.streams.items():
            pcm = stream.pull(t, self.stats)
            if pcm is not None and self.live:
                pcm = self.live.receive(sid, pcm, t)
            if pcm is not None:
                parts.append(pcm)
        if self.audio and parts:
            # Packet bursts alone don't imply device clock drift. Only shorten
            # PCM when the output queue itself is also running behind.
            trim = min(32, max(0, backlog - 4) * 8) if self.audio.driver == "sdl" else 0
            if self.audio.driver == "pulse" and len(self.audio.playback) > 4 * 640:
                trim = 8
            self.audio.play(mix(parts), trim)
            self.stats["trim_samples"] += trim
        elif self.audio and self.streams and not draining and self.stats["decoded"]:
            # Voice activation intentionally stops sending packets. Keep the
            # sink running between phrases without feeding the codec, mixer or
            # network. A returning speaker takes priority on the very next tick.
            budget = (3 * FRAME_BYTES - self.audio.queued()) // FRAME_BYTES
            # On Pulse, target minus writable is only an estimate: the server
            # may withhold new requests until prebuffering completes. Maintain
            # the 20 ms cadence even then, unless a full block is still unsent.
            if self.audio.driver == "pulse":
                if len(self.audio.playback) >= FRAME_BYTES:
                    return
                budget = max(1, budget)
            for _ in range(min(2, budget)):
                self.audio.play(SILENCE)
                self.stats["silence_ms"] += 20

    def run(self):
        a = self.args
        options = self.cfg.pop("_overlay", None)
        if options:
            from partydeck_voice_live import Mixer

            self.live = Mixer(self)
            self.live.start(options)
        start = now()
        deadline = start + a.wait if a.wait else math.inf
        tick = ping = start
        stop = None
        if a.room:
            self.wire = Wire("127.0.0.1", a.port, ["127.0.0.1"] if self.host else [])
        else:
            self.meeting = Meeting(self.host, a.ip, self.key)
            peer, self.key = self.meeting.wait(deadline, self.should_stop)
            if self.host:
                self.wire = Wire(route(peer), a.port, [peer])
            else:
                self.wire = Wire(peer, a.port, [])
        self.enc = Encoder() if a.mode != "listen" else None
        deadline = now() + a.wait if a.wait else math.inf
        while not self.should_stop():
            t = now()
            if self.live:
                self.live.poll(t)
            if self.host and self.meeting:
                self.meeting.poll(self.wire.admit)
            try:
                ids = self.wire.poll()
            except ConnectionError:
                if self.active is None:
                    raise
                break
            for c in set(self.peers) - ids:
                self.drop(c)
            for c in ids - set(self.peers):
                self.connect(c)
            for c in ids - self.ready:
                if t - self.peers[c]["at"] > 4:
                    net.pd_drop(c)
            for c, msg in self.wire.recv():
                self.handle(c, msg)
            if self.active is None:
                if t >= deadline:
                    raise TimeoutError("No matching voice peer")
                time.sleep(0.003)
                continue
            if stop is None:
                stop = self.active + a.seconds if a.seconds else math.inf
                tick = ping = now()
            if t >= stop + 0.25:
                break
            if not self.ready and t > self.active + 0.2:
                if self.host:
                    if self.live:
                        if self.audio or self.live.devices.opening:
                            self.live.devices.reset()
                    elif self.audio:
                        self.audio.close()
                        self.audio = None
                        if self.gate:
                            self.gate.reset()
                    if t >= stop:
                        break
                    time.sleep(0.01)
                    continue
                break
            opened = False
            if self.live and self.ready:
                opened = self.live.devices.ensure(t)
            elif self.ready and not self.audio:
                self.audio = open_audio(a.mode, self.cfg)
                opened = True
            if opened:
                self.stats["silence_ms"] = 0
                tick = now()
            if t >= ping and t < stop:
                for c in self.ready:
                    payload = time.monotonic_ns().to_bytes(8, "big")
                    self.rtt[c] = payload
                    self.wire.send(c, b"P" + payload, False)
                ping = t + 0.25
            # Service the audio server even between 20 ms decode deadlines.
            try:
                can_play = not self.audio or self.audio.service_playback()
                frame = self.audio.capture() if self.audio and self.audio.mic and t < stop else None
            except OSError:
                if not self.live:
                    raise
                self.live.devices.reset()
                frame, can_play = None, True
            if frame is not None and not (self.live and self.live.local["muted"]):
                for part in self.gate.process(frame):
                    self.send_frame(part)
            if t >= tick and can_play:
                try:
                    self.tick(t)
                except OSError:
                    if not self.live:
                        raise
                    self.live.devices.reset()
                tick += 0.020
                if tick < t - 0.20:
                    tick = t + 0.02
                    self.stats["timing_resets"] += 1
            time.sleep(0.002)
        if self.audio and not self.stopping:
            # Stop capture immediately. Give frames received just before the
            # remote disconnect a bounded opportunity to finish playing.
            self.audio.finish_capture()
            deadline = now() + 0.30
            # Keep the raw output count, and identify the subset observed
            # while the sink empties after the last remote packet.
            last_active = getattr(self.audio, "underruns", 0)
            while not self.stopping and now() < deadline:
                can_play = self.audio.service_playback()
                if any(s.pending for s in self.streams.values()):
                    if can_play:
                        self.tick(now(), draining=True)
                    last_active = getattr(self.audio, "underruns", 0)
                elif not self.audio.queued():
                    break
                time.sleep(0.003)
            self.stats["drain_underruns"] = getattr(self.audio, "underruns", 0) - last_active


    def close(self):
        if self.meeting:
            self.meeting.close()
        if self.audio:
            self.audio.close()
        for st in self.streams.values():
            st.dec.close()
        if self.enc:
            self.enc.close()
        if self.wire:
            self.wire.close()
        if self.live:
            self.live.close()


def clean_name(name):
    return "".join(ch for ch in name if ch.isalnum() or ch in " ._-")[:16].strip() or "Player"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["host", "join"])
    parser.add_argument("--ip", default="")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--room", action="store_true")
    parser.add_argument("--port", type=int, default=48437)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--wait", type=int, default=20)
    parser.add_argument("--parent", type=int, default=0)
    parser.add_argument("--mode", choices=["listen", "talk"], required=True)
    parser.add_argument("--name", type=clean_name, default="Player")
    a = parser.parse_args()
    if (
        (not a.ip and not a.online)
        or (a.room and (a.ip != "127.0.0.1" or a.online or not 1 <= a.port <= 65535))
        or not 0 <= a.seconds <= 14400
        or not 0 <= a.wait <= 14400
    ):
        parser.error("Invalid session")
    global Wire, Encoder, Decoder, net
    from partydeck_voice_transport import Decoder, Encoder, Wire, net

    key = bytes.fromhex(sys.stdin.readline(66).strip())
    if len(key) != 32:
        raise ValueError("Expected an ephemeral invitation on stdin")
    cfg = json.loads(sys.stdin.readline(16384))
    room = Room(a, key, cfg)
    signals.signal(signals.SIGTERM, room.stop)
    signals.signal(signals.SIGINT, room.stop)
    ok = False
    try:
        room.run()
        ok = True
    except (TimeoutError, ConnectionError, OSError) as exc:
        print(f"PartyDeck Voice · {type(exc).__name__}", file=sys.stderr, flush=True)
    finally:
        room.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
