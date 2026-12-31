"""One opt-in voice process per machine, independent of any game or Wine prefix."""

import hashlib
import ipaddress
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

import partydeck_voice_mic as mic
import partydeck_voice_tags as tags
from partydeck_i18n import tr
from partydeck_voice_audio import MAX_VOLUME

TITLE = "PartyDeck Voice"
MODES = ("off", "listen", "talk")
DEFAULTS = {
    **mic.DEFAULTS,
    "online": "off",
    "connection": "room",
    "lan": "off",
    "input": "",
    "output": "",
    "volume": 80,
    "badge": True,
    "badge_style": tags.DEFAULT_STYLE,
    "code": "",
    "address": "",
}
VERSION = "PartyDeck-Voice-v1"
PACKAGE = VERSION + "-linux-x86_64.zip"
REVISION = "6d0dc00f3197ee12ee14c50f1391f509714c6ea9"
LIBS = {
    "voice.so": "206076497c7efb8eadba29596614a2351b12efc62f1c1a7cc2b542d63d33cc8e",
    "libGameNetworkingSockets.so.1": "975faafbf10692a596071f8c58d236f2ce1ff9f7f1f6446b0fc4da215452ee7f",
    "libopus.so.0": "621e97f23655dbf2727873b7717e3b65ae8c734f84a0848f88c21edb95202357",
    "libprotobuf.so.32": "993fe6c3aa495bf8efac8a0b73f14a1a12a4d028816eb4f55c704ddbf1403e3a",
    "libstdc++.so.6": "26f50b46a70d73e0289499509f0c24db8fc5386de40c3e0f9d800717eadeeda7",
}


def new_code():
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(16))


def checked_code(value):
    text = value.replace("-", "").replace(" ", "").upper()
    if not re.fullmatch("[A-Z0-9]{12,24}", text):
        raise ValueError(tr("Code vocal invalide. Utilisez 12 à 24 lettres ou chiffres."))
    return text


def checked_address(value):
    if not value.strip():
        return ""
    try:
        ip = ipaddress.IPv4Address(value.strip())
        if not (ip.is_multicast or ip.is_unspecified or ip.is_reserved or ip.is_loopback):
            return str(ip)
    except ValueError:
        pass
    raise ValueError(tr("Entrez une IPv4 valide ou laissez le champ vide pour le réseau local."))


def validate(data):
    if not isinstance(data, dict):
        raise ValueError
    cfg = {key: data.get(key, default) for key, default in DEFAULTS.items()}
    # Existing private groups must not silently open their microphone in public.
    if "connection" not in data and cfg["online"] != "off" and cfg["code"]:
        cfg["connection"] = "private"
    if cfg["connection"] not in ("room", "private"):
        raise ValueError
    if not all(type(cfg[k]) is type(v) for k, v in DEFAULTS.items()):
        raise ValueError
    if cfg["badge_style"] not in tags.STYLES:
        raise ValueError
    if cfg["activation"] not in ("continuous", "voice"):
        raise ValueError
    for key, (low, high, step) in mic.LIMITS.items():
        if not low <= cfg[key] <= high or (cfg[key] - low) % step:
            raise ValueError
    if any(cfg[k] not in MODES for k in ("lan", "online")) or not 0 <= cfg["volume"] <= MAX_VOLUME:
        raise ValueError
    for key in ("input", "output"):
        if len(cfg[key]) > 512 or "\0" in cfg[key]:
            raise ValueError
    if cfg["code"] or (cfg["connection"] == "private" and cfg["online"] != "off"):
        cfg["code"] = checked_code(cfg["code"])
    cfg["address"] = checked_address(cfg["address"])
    return cfg


def read(base):
    path = Path(base) / "voice.json"
    try:
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 8192:
            return validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return DEFAULTS.copy()


def save(base, cfg):
    from partydeck_profiles import atomic_write

    data = validate(cfg)
    atomic_write(
        Path(base) / "voice.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n", mode=0o600
    )
    return data


def package():
    from partydeck_dependencies import Asset

    return Asset(
        "partydeck-voice",
        "",
        "1",
        PACKAGE,
        "voice/v1",
        5691163,
        "a683f4d0f92a62a6d89d7b1beed01bc0494a925b04d52cf76692978254f64615",
        origin=f"https://raw.githubusercontent.com/Thomson67/partydeck-dependencies/{REVISION}/voice/v1/{PACKAGE}",
        mirror=f"{VERSION}/{PACKAGE}",
    )


def prepare(base, *, fetch=True):
    """Reuse the checked package. Never extract paths supplied by the archive."""
    from partydeck_bottles import regular_directory
    from partydeck_dependencies import ensure

    archive = ensure(Path(base), package(), fetch=fetch)
    destination = regular_directory(archive.parent / "linux")
    with zipfile.ZipFile(archive) as z:
        for name, digest in LIBS.items():
            dest = destination / name
            if dest.is_symlink():
                raise ValueError(tr("Bibliothèque Voice invalide."))
            if (
                dest.is_file()
                and dest.stat().st_size == z.getinfo(name).file_size
                and hashlib.sha256(dest.read_bytes()).hexdigest() == digest
            ):
                continue
            data = z.read(name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(tr("Bibliothèque Voice invalide."))
            with tempfile.NamedTemporaryFile(dir=destination, delete=False) as f:
                temp = Path(f.name)
                f.write(data)
            try:
                temp.replace(dest)
            finally:
                temp.unlink(missing_ok=True)
    if fetch and sys.platform.startswith("linux"):
        # Check the native loader in a separate process before enabling Voice.
        # Loading the bindings neither opens devices nor starts a connection.
        subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("partydeck_voice_transport.py"))],
            env=dict(os.environ, PARTYDECK_VOICE_LIB=str(destination)),
            check=True,
            timeout=10,
        )
    return destination


ENGINE_COMMAND = (sys.executable, "-B", str(Path(__file__).with_name("partydeck_voice_engine.py")))


def process(
    libs,
    cfg,
    mode,
    host,
    address,
    key,
    nickname,
    *,
    online=False,
    room_port=None,
    output=None,
    seconds=0,
):
    """Secrets travel only over a private pipe, never in the game environment or command line."""
    if mode not in ("listen", "talk") or len(key) != 32:
        raise ValueError
    args = [
        *ENGINE_COMMAND,
        "host" if host else "join",
        "--ip",
        address,
        "--name=" + nickname,
        "--mode",
        mode,
        "--seconds",
        str(seconds),
        "--wait",
        "180" if not host else "0",
        "--parent",
        str(os.getpid()),
    ]
    if online:
        args.append("--online")
    if room_port is not None:
        args.extend(("--room", "--port", str(room_port)))
    env = os.environ.copy()
    env["PARTYDECK_VOICE_LIB"] = str(libs)
    audio = {
        name: cfg.get(name, DEFAULTS[name]) for name in ("input", "output", "volume", *mic.DEFAULTS)
    }
    if cfg.get("_overlay"):
        audio["_overlay"] = cfg["_overlay"]
        audio["badge"] = cfg.get("badge", True)
        audio["badge_style"] = cfg.get("badge_style", tags.DEFAULT_STYLE)
    payload = (key.hex() + "\n" + json.dumps(audio) + "\n").encode()
    child = subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=output, stderr=output)
    try:
        with child.stdin:
            child.stdin.write(payload)
    except OSError:
        stop(child)
        raise
    return child


def stop(child):
    if child is not None and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)


def online_key(adapter, cfg):
    # A private group is independent of the public game listing and game account.
    return hashlib.pbkdf2_hmac(
        "sha256",
        checked_code(cfg["code"]).encode("ascii"),
        b"partydeck-voice-v1/" + adapter.encode("utf-8"),
        200000,
    )


class Session:
    def __init__(self, base, cfg, nickname):
        self.base, self.cfg, self.nickname = base, cfg, nickname
        self.child = None
        self.done = threading.Event()
        self.thread = None

    def start(self, cleanup, pads=None):
        if pads is not None and "_overlay" in self.cfg:
            self.cfg["_overlay"]["pads"] = list(pads)
        self.thread.start()
        cleanup.callback(self.close)

    def close(self):
        self.done.set()
        if self.thread:
            self.thread.join(timeout=3)
        stop(self.child)

    def serve(self, mode, adapter, link, host, player, previous):
        try:
            libs = prepare(self.base, fetch=False)
            if mode == "online":
                if self.cfg["connection"] == "room":
                    from partydeck_voice_online import follow

                    follow(self, player, previous, host, libs)
                    return
                self.child = process(
                    libs,
                    self.cfg,
                    self.cfg[mode],
                    host,
                    "" if host else self.cfg["address"],
                    online_key(adapter, self.cfg),
                    self.nickname,
                    online=True,
                )
                return
            # OpenHost may replace its single peer without restarting the game.
            previous = None
            while not self.done.is_set():
                peer = getattr(link, "peer", link)
                if peer is not previous:
                    stop(self.child)
                    self.child = None
                    previous = peer
                    if peer is not None:
                        try:
                            address = peer.sock.getpeername()[0]
                        except OSError:
                            continue
                        self.child = process(
                            libs,
                            self.cfg,
                            self.cfg[mode],
                            host,
                            address,
                            peer.voice_key,
                            self.nickname,
                        )
                self.done.wait(0.25)
        except Exception as exc:
            print("PartyDeck Voice · unavailable ·", type(exc).__name__, flush=True)
        finally:
            if self.done.is_set():
                stop(self.child)
                self.child = None


def plan_session(
    cleanup,
    base,
    profile,
    link,
    *,
    internet_host=None,
    nickname="",
    player=None,
    previous=None,
    pads=(),
    screen=None,
):
    """Reserve the panel request path before Batocera binds the session hotkeys."""
    if not profile:
        return
    mode = profile.get("play_mode")
    if mode not in ("lan", "online") or (mode == "lan" and link is None):
        return
    if mode == "online" and profile.get("adapter") == "black-ops-3":
        from partydeck_bo3_online import read_voice
        from partydeck_profiles import profile_path

        if not profile.get("rom"):
            return
        path = profile_path(base, Path(profile["rom"]))
        group = read_voice(base / "online-bo3" / path.name)
        if group["mode"] != "private":
            return
        # Two friends joining the same Ezz server can still host their own voice group.
        internet_host = group["role"] == "host"
        cfg = read(base)
        cfg.update(connection="private", online=group["online"], code=group["code"], address=group["address"])
    else:
        if mode == "online" and internet_host is None:
            return
        cfg = read(base)
    if cfg[mode] == "off":
        return
    if (
        mode == "online"
        and cfg["connection"] == "room"
        and (profile["adapter"] != "fh2" or player is None)
    ):
        return
    host = link.host if mode == "lan" else internet_host
    if screen and sys.platform == "linux" and os.environ.get("DISPLAY"):
        # Session settings survive a change of FH2 activity. Player identities
        # and individual mutes never leave the active room.
        try:
            temp = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="pd-voice-"))
            cfg["_overlay"] = dict(
                pads=list(pads),
                screen=list(screen),
                base=str(base),
                state=str(Path(temp) / "settings.json"),
            )
        except OSError:
            pass
    session = Session(base, cfg, nickname or ("Host" if host else "Player"))
    session.thread = threading.Thread(
        target=session.serve,
        name=TITLE,
        daemon=True,
        args=(mode, profile["adapter"], link, host, player, previous),
    )
    return session


def attach(cleanup, *args, **kwargs):
    session = plan_session(cleanup, *args, **kwargs)
    if session:
        session.start(cleanup)
    return session
