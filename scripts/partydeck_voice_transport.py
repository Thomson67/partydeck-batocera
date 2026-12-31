"""Game-independent Opus and Valve GameNetworkingSockets bindings for PartyDeck."""

import ctypes as C
import ipaddress
import os
from pathlib import Path

WIN = os.name == "nt"
LIB = Path(os.environ["PARTYDECK_VOICE_LIB"])
I, U, P = C.c_int, C.c_uint32, C.c_void_p
N = 320  # one 20 ms frame, mono at 16 kHz
PCM = C.c_int16 * N


def load(name):
    return C.CDLL(str(LIB / name))


if not WIN:
    # Private to this process. No changes to the game's dynamic loader or audio configuration.
    cpp = load("libstdc++.so.6")
    proto = load("libprotobuf.so.32")
    gns = load("libGameNetworkingSockets.so.1")
net = load("voice.dll" if WIN else "voice.so")
opus = load("opus.dll" if WIN else "libopus.so.0")


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


bind(net, "pd_start", I, U, I, P, I, P)
bind(net, "pd_send", I, U, P, I, I)
bind(net, "pd_recv", I, P, P, I)
bind(net, "pd_poll", I, P)
bind(net, "pd_admit", I, U)
bind(net, "pd_ping", I, U)
bind(net, "pd_drop", None, U)
bind(net, "pd_stop", None)
bind(opus, "opus_encoder_create", P, I, I, I, P)
bind(opus, "opus_encoder_ctl", I, P, I)
bind(opus, "opus_encode", I, P, P, I, P, I)
bind(opus, "opus_encoder_destroy", None, P)
bind(opus, "opus_decoder_create", P, I, I, P)
bind(opus, "opus_decode", I, P, P, I, P, I, I)
bind(opus, "opus_decoder_destroy", None, P)
bind(opus, "opus_get_version_string", C.c_char_p)


def ipv4(addr):
    ip = ipaddress.IPv4Address(addr)
    if ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        raise ValueError("invalid session address")
    return int(ip)


class Wire:
    def __init__(self, address, port, peers):
        err = C.create_string_buffer(1024)
        acl = (U * len(peers))(*(ipv4(ip) for ip in peers))
        ret = net.pd_start(ipv4(address), port, acl, len(peers), err)
        if ret:
            net.pd_stop()
            raise RuntimeError(f"GNS start {ret} {err.value[:160]!r}")
        self.ids = (U * 12)()
        self.buf = C.create_string_buffer(1400)
        self.rc = U()

    def poll(self):
        n = net.pd_poll(self.ids)
        if n < 0:
            raise ConnectionError("voice session closed")
        return set(self.ids[:n])

    def admit(self, address):
        return bool(net.pd_admit(ipv4(address)))

    def recv(self):
        for _ in range(96):
            n = net.pd_recv(C.byref(self.rc), self.buf, len(self.buf))
            if n == 0:
                break
            if n == -1:
                raise RuntimeError("GNS poll group")
            if n > 0:
                yield self.rc.value, self.buf.raw[:n]

    def send(self, c, packet, control=True):
        return bool(net.pd_send(c, packet, len(packet), int(control)))

    def close(self):
        net.pd_stop()


class Encoder:
    def __init__(self):
        err = I()
        self.enc = opus.opus_encoder_create(16000, 1, 2048, C.byref(err))
        if not self.enc or err.value:
            raise RuntimeError("Opus encoder")
        # Keep the 20 ms wideband voice frames and moderate CPU complexity.
        for ctl, value in [(4002, 40000), (4010, 5)]:
            if opus.opus_encoder_ctl(self.enc, ctl, I(value)) != 0:
                raise RuntimeError("Opus setup")
        self.buf = C.create_string_buffer(1275)

    def encode(self, pcm):
        n = opus.opus_encode(self.enc, pcm, N, self.buf, len(self.buf))
        if n <= 0:
            raise RuntimeError(f"Opus encode {n}")
        return self.buf.raw[:n]

    def close(self):
        if self.enc:
            opus.opus_encoder_destroy(self.enc)
            self.enc = None


class Decoder:
    def __init__(self):
        err = I()
        self.dec = opus.opus_decoder_create(16000, 1, C.byref(err))
        if not self.dec or err.value:
            raise RuntimeError("Opus decoder")

    def decode(self, blob):
        pcm = PCM()
        n = opus.opus_decode(self.dec, blob, len(blob or b""), pcm, N, 0)
        if n != N:
            return None
        return pcm

    def close(self):
        if self.dec:
            opus.opus_decoder_destroy(self.dec)
            self.dec = None
