"""Follow the room selected by the game. Keep voice out of the directory and game data."""

import configparser
import json
import os
import select
import socket
import time
from contextlib import ExitStack
from pathlib import Path

import partydeck_voice as voice
from partydeck_voice_hub import (
    FRAME,
    LEASE,
    LIMIT,
    LOOP,
    VOICE_PORT,
    invitation,
    question,
)


class Channel:
    """GNS uses loopback. Only the game endpoint receives multiplexed UDP."""

    def __init__(self, target, seat, host):
        self.target, self.seat, self.host = target, seat, host
        self.key = None
        self.nonce = None
        self.until = self.next_check = self.supported_until = 0
        self.engine = None
        self.port = VOICE_PORT

    def serve(self, stop, start):
        with ExitStack() as stack:
            remote = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            remote.connect(self.target)
            remote.setblocking(False)
            readers = [remote]
            if not self.host:
                local = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                local.bind((LOOP, 0))
                local.setblocking(False)
                self.port = local.getsockname()[1]
                readers.append(local)
            while not stop.is_set():
                now = time.monotonic()
                if now >= self.until and self.key is not None:
                    self.key = self.engine = None
                    start(None, self.port)
                if now >= self.next_check:
                    self.next_check = now + 1
                    try:
                        if now >= self.supported_until:
                            remote.send(b"FH2O?")
                            self.next_check = now + 3
                        else:
                            self.nonce = os.urandom(16)
                            remote.send(question(self.seat, self.nonce))
                    except OSError:
                        pass
                for source in select.select(readers, [], [], 0.08)[0]:
                    try:
                        if source is remote:
                            packet = remote.recv(4097)
                            if packet.startswith(FRAME):
                                if self.engine and self.key and 5 < len(packet) <= LIMIT + 5:
                                    local.sendto(packet[5:], self.engine)
                            elif packet.startswith(b"FH2O!") and len(packet) <= 4096:
                                try:
                                    info = json.loads(packet[5:])
                                except (ValueError, RecursionError):
                                    continue
                                if isinstance(info, dict) and info.get("voice") == 2:
                                    self.supported_until = now + 20
                                    self.next_check = 0
                            elif self.nonce is not None:
                                key = invitation(self.seat, self.nonce, packet)
                                if key is not None:
                                    self.nonce = None
                                    self.until = now + LEASE
                                    self.supported_until = now + 20
                                    if key != self.key:
                                        self.engine = None
                                        self.key = key
                                    start(key, self.port)
                        else:
                            data, address = local.recvfrom(LIMIT + 1)
                            if (
                                self.key
                                and address[0] == LOOP
                                and 0 < len(data) <= LIMIT
                                and self.engine in (None, address)
                            ):
                                self.engine = address
                                remote.send(FRAME + data)
                    except (ConnectionResetError, ConnectionRefusedError, BlockingIOError):
                        continue


def fh2_settings(player, previous, host):
    """Use only the current launch's J1 INI and the exact relay chosen by FH2."""
    import partydeck_fh2 as fh2
    from partydeck_fh2_online import INI, public_endpoint

    path = Path(player) / "fh2" / INI
    try:
        if path.resolve() != path or not path.is_file():
            return
        stat = path.stat()
        if (stat.st_ino, stat.st_mtime_ns) == previous or stat.st_size > 131072:
            return
        cfg = fh2.ini(path.read_bytes())
        options = {k.lower(): v for k, v in fh2.section(cfg, "PartyDeck").items()}
        if options.get("voice") != "2":
            return
        seat = int(next(v for k, v in fh2.section(cfg, "xbl").items() if k.lower() == "xuid"))
        if not 0 < seat < 2**64:
            return
        from partydeck_fh2_lock import local_port

        port = local_port(Path(player).parent.name, not host)
        if host and options.get("internethost") in ("1", "2") and not options.get("relay"):
            return (LOOP, port or fh2.PORT), seat
        if not host and options.get("internetjoin") in ("1", "2"):
            if port and options.get("relay") == f"{LOOP}:{port}":
                return (LOOP, port), seat
            target = public_endpoint(options.get("relay", ""))
            if target:
                return target, seat
    except (OSError, configparser.Error, StopIteration, RuntimeError, ValueError):
        return


def follow(session, player, previous, host, libs):
    while not session.done.is_set():
        settings = fh2_settings(player, previous, host)
        if settings:
            break
        session.done.wait(0.4)
    else:
        return
    target, seat = settings
    active = None
    retry = 0
    channel = Channel(target, seat, host)

    def start(key, port):
        nonlocal active, retry
        if key == active and session.child is not None and session.child.poll() is None:
            return
        if key != active:
            voice.stop(session.child)
            session.child = None
            active, retry = key, 0
        if key is None or session.done.is_set() or time.monotonic() < retry:
            return
        channel.engine = None
        retry = time.monotonic() + 5
        session.child = voice.process(
            libs,
            session.cfg,
            session.cfg["online"],
            host,
            LOOP,
            key,
            session.nickname,
            room_port=port,
        )

    try:
        channel.serve(session.done, start)
    finally:
        voice.stop(session.child)
        session.child = None
