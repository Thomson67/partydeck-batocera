"""One local Voice panel per game process, separate from the audio thread."""

import contextlib
import json
import os
import select
import shlex
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from partydeck_i18n import tr
from partydeck_voice_audio import MAX_VOLUME, devices
from partydeck_voice_live import RANGES
from partydeck_voice_pulse import resolve
from partydeck_voice_tags import Tags, cycle_style, speakers, style_label

LABELS = {
    "volume": "Volume des voix",
    "output": "Sortie vocale",
    "input": "Microphone",
    "gain": "Gain du micro",
    "activation": "Transmission",
    "threshold": "Seuil d’activation",
    "hold_ms": "Délai de coupure",
    "badge_style": "Indicateur vocal",
}
LISTEN_LABELS = ("volume", "output", "badge_style")
VISIBLE = 3
CHORD_TIME = 0.06
W, H = 760, 960


def send(pipe, value):
    pipe.send(json.dumps(value).encode())


class Panel:
    def __init__(self, options, deliver):
        self.options = options
        self.deliver = deliver
        self.status = {}
        self.selected = None
        self.top = 0
        self.notice = ""
        self.until = 0
        self.catalog = None
        self.labels = {}
        self.preview = None
        self.scan = None
        self.next_scan = 0

    def refresh(self, pool, now):
        if self.scan and self.scan.done():
            scan, self.scan = self.scan, None
            try:
                self.catalog = scan.result()
                self.labels.update(self.catalog.get("labels", {}))
            except OSError:
                pass
        if not self.scan and now >= self.next_scan:
            self.scan = pool.submit(devices)
            self.next_scan = now + 1.5

    def current(self, key):
        val = self.local[key]
        if self.catalog and self.catalog["driver"] == "pulse":
            return resolve(self.catalog, key, val)
        return val

    def device(self, key):
        choosing = key == self.selected and self.preview is not None
        val = self.preview if choosing else self.current(key)
        actual = None if choosing else self.status.get("actual", {}).get(key)
        label = self.labels.get(val, val) if val else tr("Périphérique par défaut")
        if not val and actual:
            label = tr("Par défaut · {device}", device=self.labels.get(actual, actual))
        missing = (
            self.catalog is not None
            and (val or actual)
            and (val or actual) not in self.catalog[key]
        )
        if missing:
            label = tr("Indisponible · {device}", device=label)
        return label, bool(missing)

    @property
    def talk(self):
        return self.status["mode"] == "talk"

    @property
    def local(self):
        return self.status["local"]

    def rows(self):
        keys = [p["id"] for p in self.status["people"]]
        keys += list(LABELS) if self.talk else LISTEN_LABELS
        return keys

    def update(self, status):
        self.status = status
        keys = self.rows()
        if self.selected not in keys:
            self.preview = None
            # Never transfer an action to someone who just took another seat.
            self.selected = keys[0] if self.selected is None else "volume"
        n = len(status["people"])
        self.top = max(0, min(self.top, n - VISIBLE))
        if isinstance(self.selected, int):
            i = keys.index(self.selected)
            self.top = max(0, min(i, max(i - VISIBLE + 1, self.top)))

    def message(self, text):
        self.notice, self.until = tr(text), time.monotonic() + 2.2

    def save(self):
        from partydeck_voice import read, save

        base = Path(self.options["base"])
        try:
            values = read(base)
            values.update({k: self.local[k] for k in LABELS if k in self.rows()})
            values["badge"] = self.local.get("badge", True)
            save(base, values)
            self.message("Réglages audio enregistrés sur ce PC.")
        except (OSError, ValueError):
            self.message("Impossible d’enregistrer les paramètres Voice.")

    def action(self, action):
        if not self.status:
            return
        keys = self.rows()
        key = self.selected
        if action in ("up", "down"):
            self.preview = None
            self.until = 0
            self.selected = keys[(keys.index(key) + (1 if action == "down" else -1)) % len(keys)]
            self.update(self.status)
            return
        if action == "save":
            if self.preview is not None:
                self.message("Validez le périphérique avec A / Croix.")
                return
            self.save()
            return
        cfg = self.local.copy()
        reselect = None
        direction = 1 if action == "right" else -1
        if action == "badge":
            cfg["badge"] = not cfg.get("badge", True)
        elif action == "mic":
            if not self.talk:
                return
            cfg["muted"] = not cfg["muted"]
        elif action not in ("ok", "left", "right"):
            return
        elif isinstance(key, int):
            person = next(p for p in self.status["people"] if p["id"] == key)
            if action == "ok":
                if not person["volume"]:
                    person.update(muted=False, volume=100)
                else:
                    person["muted"] = not person["muted"]
            else:
                person["volume"] = max(0, min(MAX_VOLUME, person["volume"] + 5 * direction))
                person["muted"] = False
            self.deliver(dict(type="peer", id=key, volume=person["volume"], muted=person["muted"]))
            return
        elif key in ("input", "output"):
            if self.catalog is None:
                return
            choices = ["", *self.catalog[key]]
            if action != "ok":
                current = self.current(key) if self.preview is None else self.preview
                i = choices.index(current) if current in choices else (0 if direction < 0 else -1)
                self.preview = choices[(i + direction) % len(choices)]
                self.until = 0
                return
            if self.preview is None or self.preview not in choices:
                return
            cfg[key] = self.preview
            reselect = key
            self.preview = None
        elif key == "badge_style":
            cycle_style(cfg, -1 if action == "left" else 1)
        elif key == "activation":
            cfg[key] = "continuous" if cfg[key] == "voice" else "voice"
        elif action != "ok":
            low, high, step = RANGES[key]
            cfg[key] = max(low, min(high, cfg[key] + direction * step))
            if key in ("threshold", "hold_ms"):
                cfg["activation"] = "voice"
        else:
            return
        self.deliver(dict(type="local", settings=cfg, reselect=reselect))
        self.status["local"] = cfg
        # The launcher owns this private temporary directory until game exit.
        # Only general preferences and self-mute survive an activity switch.
        path = Path(self.options["state"])
        try:
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(cfg), encoding="utf-8")
            temp.replace(path)
        except OSError:
            self.message("Réglages limités au salon actuel.")


INK = (11, 19, 32)
CARD = (23, 36, 54)
MINT = (86, 237, 199)
WHITE = (244, 248, 255)
GREY = (167, 190, 216)
CORAL = (255, 143, 125)


class View:
    def __init__(self, pg):
        self.pg = pg
        self.canvas = pg.Surface((W, H))
        self.fonts = {}

    def text(self, value, x, y, size, color=WHITE, width=680, bold=False, right=False):
        if (size, bold) not in self.fonts:
            self.fonts[size, bold] = self.pg.font.SysFont("DejaVu Sans", size, bold=bold)
        font = self.fonts[size, bold]
        surface = font.render(value, True, color)
        if surface.get_width() > width:
            surface = self.pg.transform.smoothscale(surface, (width, surface.get_height()))
        if right:
            x -= surface.get_width()
        self.canvas.blit(surface, (x, y - surface.get_height() // 2))

    def bar(self, x, y, fraction, color, width=140):
        self.pg.draw.rect(self.canvas, (56, 76, 97), (x, y, width, 7), border_radius=4)
        fraction = min(1, max(0, fraction))
        if fraction:
            self.pg.draw.rect(
                self.canvas, color, (x, y, max(2, round(width * fraction)), 7), border_radius=4
            )

    def row(self, top, height, selected):
        pg = self.pg
        box = (26, top, W - 52, height)
        pg.draw.rect(self.canvas, (24, 64, 71) if selected else CARD, box, border_radius=13)
        if selected:
            pg.draw.rect(self.canvas, MINT, box, 2, border_radius=13)

    def draw(self, panel):
        d = panel.status
        cfg = panel.local
        self.canvas.fill(INK)
        self.text("PartyDeck", 32, 45, 32, bold=True)
        self.text("Voice", 237, 45, 32, MINT, bold=True)
        self.text(
            tr("En salon") if d["connected"] else tr("En attente"),
            725,
            45,
            20,
            MINT if d["connected"] else GREY,
            304,
            right=True,
        )
        self.row(85, 76, False)
        self.text(d["name"], 50, 123, 23, WHITE, 247, True)
        label = (
            "Écoute seule" if not panel.talk else "Micro coupé" if cfg["muted"] else "Micro actif"
        )
        if d["connected"] and not d["audio_ready"]:
            label = "Sortie en attente"
        elif panel.talk and d["connected"] and not d["mic_ready"]:
            label = "Micro en attente"
        self.text(
            tr(label),
            316,
            123,
            20,
            CORAL if label not in ("Micro actif", "Écoute seule") else GREY,
            188,
        )
        if panel.talk:
            self.bar(522, 119, (d["level"] + 60) / 60, MINT if d["level"] < -4 else CORAL, 183)
        people = d["people"]
        self.text(tr("SALON VOCAL"), 32, 197, 18, GREY, bold=True)
        n = len(people)
        if n:
            self.text(
                f"{panel.top + 1} – {min(n, panel.top + VISIBLE)} / {n}",
                724,
                197,
                18,
                GREY,
                right=True,
            )
        else:
            self.text(tr("Aucun autre participant vocal"), 45, 259, 22, GREY)
        for i, p in enumerate(people[panel.top : panel.top + VISIBLE]):
            y = 252 + i * 64
            self.row(y - 28, 57, panel.selected == p["id"])
            muted = p["muted"] or not p["volume"]
            color = CORAL if muted else MINT if p["talking"] else GREY
            for j, height in enumerate([9, 23, 15, 8] if p["talking"] and not muted else [5] * 4):
                self.pg.draw.rect(
                    self.canvas, color, (46 + j * 7, y - height // 2, 4, height), border_radius=2
                )
            self.text(p["name"], 88, y, 22, WHITE, 234)
            if p["host"]:
                self.text(tr("Hôte"), 330, y, 17, GREY, 58)
            if muted:
                self.text(tr("Son coupé"), 706, y, 20, CORAL, 220, right=True)
            else:
                self.bar(427, y - 3, p["volume"] / MAX_VOLUME, color, 156)
                self.text(f"{p['volume']} %", 706, y, 20, color, 102, right=True)
        self.text(tr("MES RÉGLAGES"), 32, 446, 18, GREY, bold=True)
        self.text(
            tr("X / Carré · Indicateur actif")
            if cfg.get("badge", True)
            else tr("X / Carré · Indicateur masqué"),
            724,
            446,
            17,
            GREY,
            412,
            right=True,
        )
        values = dict(
            badge_style=tr(style_label(cfg)),
            volume=f"{cfg['volume']} %",
            gain=f"{cfg['gain']} %",
            threshold=f"{cfg['threshold']} dB",
            hold_ms=f"{cfg['hold_ms']} ms",
            activation=tr("À la voix") if cfg["activation"] == "voice" else tr("En continu"),
        )
        for i, key in enumerate(LABELS if panel.talk else LISTEN_LABELS):
            y = 493 + i * 50
            selected = panel.selected == key
            self.row(y - 22, 44, selected)
            dim = key in ("threshold", "hold_ms") and cfg["activation"] == "continuous"
            color = MINT if selected else GREY if dim else WHITE
            self.text(tr(LABELS[key]), 50, y, 20, color, 330)
            if key in ("input", "output"):
                name, missing = panel.device(key)
                self.text(
                    ("‹   " + name + "   ›") if selected else name,
                    710,
                    y,
                    20,
                    CORAL if missing else color,
                    466,
                    right=True,
                )
                continue
            if key in ("volume", "gain"):
                self.bar(400, y - 3, cfg[key] / RANGES[key][1], MINT, 150)
            self.text(
                ("‹   " + values[key] + "   ›") if selected else values[key],
                710,
                y,
                20,
                color,
                300,
                right=True,
            )
        if not panel.talk:
            self.text(tr("Le micro reste fermé en écoute seule."), 50, 706, 22, GREY)
        if panel.until > time.monotonic():
            self.text(panel.notice, 34, 902, 20, MINT)
        elif panel.selected in ("input", "output"):
            self.text(
                tr("← →  ·  Choisir      A / Croix  ·  Utiliser ce périphérique"), 34, 902, 19, MINT
            )
        else:
            self.text(tr("A / Croix  ·  Couper ou rétablir      ← →  ·  Régler"), 34, 902, 19, MINT)
        hint = (
            "Y / Triangle  ·  Mon micro      START  ·  Enregistrer      B  ·  Fermer"
            if panel.talk
            else "START  ·  Enregistrer      B  ·  Fermer"
        )
        self.text(tr(hint), 34, 935, 18, GREY, 700)
        return self.canvas


class Buttons:
    """Hold the chord on one assigned controller. Wait for neutral before grabbing."""

    def __init__(self):
        self.since = None
        self.armed = False
        self.last = None
        self.repeat = 0

    def poll(self, chord, action, now, visible):
        if not visible:
            if chord:
                if self.since is None:
                    self.since = now
                if now - self.since >= CHORD_TIME:
                    self.armed = True
            elif not action:
                ready = self.armed
                self.since = None
                self.armed = False
                return "open" if ready else None
            elif action != "release":
                self.since = None
                self.armed = False
            else:
                self.since = None
            return
        if not action:
            self.last = None
        elif action != self.last:
            self.last = action
            self.repeat = now + 0.38
            return action
        elif now >= self.repeat and action in ("left", "right", "up", "down"):
            self.repeat = now + 0.11
            return action


def request_path(options):
    return Path(options["state"]).with_name("open-panel")


def hotkey_action(options):
    return shlex.join(["touch", "--", str(request_path(options))])


def available(
    config=Path("/userdata/system/configs/hotkeys.keys"), runtime=Path("/run"), owned=None
):
    """Only reuse the stock, unused previous-slot binding. Never change it."""
    try:
        if config.is_file():
            groups = json.loads(config.read_text(encoding="utf-8"))
            for name, actions in groups.items():
                if not name.startswith("actions_"):
                    continue
                for action in actions:
                    trigger = action.get("trigger")
                    if isinstance(trigger, list) and set(trigger) == {"hotkey", "up"}:
                        if action.get("target") not in (["KEY_PREVIOUS"], "KEY_PREVIOUS"):
                            return False
        for name in ("hotkeygen.state", "hotkeygen.context"):
            path = runtime / name
            if path.is_file():
                state = json.loads(path.read_text(encoding="utf-8"))
                keys = state.get("context", state).get("keys", {})
                return all(
                    not keys.get(k) or keys[k] == owned for k in ("previous_slot", "KEY_PREVIOUS")
                )
    except (OSError, ValueError, TypeError, AttributeError):
        return False
    return True


def bindings(device, path=Path("/userdata/system/configs/emulationstation/es_input.cfg")):
    try:
        profiles = ET.parse(path).findall(".//inputConfig")
    except (OSError, ET.ParseError):
        return {}
    for profile in profiles:
        if profile.get("deviceName") == device.name:
            return {item.get("name"): item.attrib for item in profile.findall("input")}
    return {}


class Pad:
    def __init__(self, path):
        from evdev import InputDevice
        from evdev import ecodes as e

        self.device = InputDevice(path)
        self.e = e
        self.buttons = Buttons()
        self.grabbed = False
        self.virtual = (self.device.phys or "").startswith("partydeck/")
        try:
            caps = self.device.capabilities(absinfo=False)
            keys = caps.get(e.EV_KEY, [])
            layout = bindings(self.device)

            def button(name, default):
                item = layout.get(name, {})
                if item.get("type") == "button" and item.get("code"):
                    return int(item["code"])
                return default

            self.hk = button("hotkey", e.BTN_MODE if e.BTN_MODE in keys else e.BTN_SELECT)
            self.up = button("up", e.BTN_DPAD_UP)
            if e.BTN_SOUTH not in keys:
                raise ValueError
            if (
                self.hk in (self.up, e.BTN_START)
                or layout.get("hotkey", {}).get("type", "button") != "button"
            ):
                self.hk = -1
            self.mapping = {
                button("b", e.BTN_SOUTH): "ok",
                button("a", e.BTN_EAST): "close",
                button("x", e.BTN_NORTH): "mic",
                button("y", 308 if button("x", e.BTN_NORTH) == 307 else 307): "badge",
                button("start", e.BTN_START): "save",
                self.up: "up",
                button("down", e.BTN_DPAD_DOWN): "down",
                button("left", e.BTN_DPAD_LEFT): "left",
                button("right", e.BTN_DPAD_RIGHT): "right",
            }
            self.axes = caps.get(e.EV_ABS, [])
        except Exception:
            self.device.close()
            raise

    def poll(self, now):
        keys = set(self.device.active_keys())
        if (
            not self.grabbed
            and self.hk not in keys
            and self.buttons.since is None
            and not self.buttons.armed
        ):
            return
        actions = {name for code, name in self.mapping.items() if code in keys}
        for axis, pair in (
            (self.e.ABS_HAT0Y, ("up", "down")),
            (self.e.ABS_HAT0X, ("left", "right")),
        ):
            if axis in self.axes:
                value = self.device.absinfo(axis).value
                if value:
                    actions.add(pair[int(value > 0)])
        if self.grabbed:
            # Never mistake HK + Start for "save" or another system combo for mute.
            if self.hk in keys:
                self.neutral = False
                return
            if not self.neutral:
                self.neutral = not actions
                return
            action = next(iter(actions)) if len(actions) == 1 and self.hk not in keys else None
            return self.buttons.poll(False, action, now, True)
        eligible = actions <= {"up"} and keys <= {self.hk, self.up}
        chord = eligible and self.hk in keys and "up" in actions
        action = ("release" if eligible else "other") if keys or actions else None
        return self.buttons.poll(chord, action, now, False)

    def grab(self):
        # Leave physical pads available to evmapy and Batocera's exit combo.
        if self.virtual:
            with contextlib.suppress(OSError):
                self.device.grab()
        self.neutral = False
        self.grabbed = True

    def release(self):
        if self.grabbed and self.virtual:
            with contextlib.suppress(OSError):
                self.device.ungrab()
        self.grabbed = False
        self.buttons = Buttons()

    def close(self):
        self.release()
        self.device.close()


class Shortcut:
    """A passive Ctrl+F8 binding on the host X display. No keyboard polling."""

    def __init__(self):
        import ctypes as c

        x = self.x = c.CDLL("libX11.so.6")
        ptr, win, integer = c.c_void_p, c.c_ulong, c.c_int
        for name, result, *args in [
            ("XOpenDisplay", ptr, c.c_char_p),
            ("XDefaultRootWindow", win, ptr),
            ("XKeysymToKeycode", c.c_ubyte, ptr, win),
            ("XGrabKey", integer, ptr, integer, c.c_uint, win, integer, integer, integer),
            ("XPending", integer, ptr),
            ("XNextEvent", integer, ptr, ptr),
            ("XCloseDisplay", integer, ptr),
            ("XSetErrorHandler", ptr, ptr),
            ("XSync", integer, ptr, integer),
        ]:
            f = getattr(x, name)
            f.argtypes, f.restype = args, result
        self.event = (c.c_long * 24)()
        self.display = d = x.XOpenDisplay(None)
        if not d:
            raise OSError("X11 unavailable")
        key = x.XKeysymToKeycode(d, 0xFFC5)
        if not key:
            self.close()
            raise OSError("No F8")
        # A conflicting binding must not take down controller support.
        handler = c.CFUNCTYPE(integer, ptr, ptr)(lambda *_: 0)
        old = x.XSetErrorHandler(handler)
        try:
            for mask in (4, 6, 20, 22):
                x.XGrabKey(d, key, mask, x.XDefaultRootWindow(d), 0, 1, 1)
            x.XSync(d, 0)
        finally:
            x.XSetErrorHandler(old)
        self.last = 0

    def poll(self, now):
        pressed = False
        while self.x.XPending(self.display):
            self.x.XNextEvent(self.display, self.event)
            if self.event[0] & 0xFFFFFFFF == 2:
                pressed = pressed or now - self.last > 0.8
                self.last = now
        return pressed

    def close(self):
        self.x.XCloseDisplay(self.display)


def tool(*args):
    try:
        p = subprocess.run(["xdotool", *args], capture_output=True, timeout=0.35, text=True)
        return p.stdout.strip() if not p.returncode else ""
    except (OSError, subprocess.SubprocessError):
        return ""


class Window:
    def __init__(self, options):
        self.options = options
        self.screen = None
        self.old = self.wid = ""
        self.view = None

    def show(self, panel):
        x, y, w, h = self.options["screen"]
        scale = min(0.94 * h / H, 0.90 * w / W)
        size = (max(1, round(W * scale)), max(1, round(H * scale)))
        x += w - size[0] - max(3, round(16 * scale))
        y += (h - size[1]) // 2
        os.environ.update(
            SDL_VIDEO_WINDOW_POS=f"{x},{y}", SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR="0"
        )
        if os.environ.get("DISPLAY"):
            os.environ["SDL_VIDEODRIVER"] = "x11"
        import pygame as pg

        self.pg = pg
        self.old = tool("getwindowfocus", "-f")
        pg.font.init()
        pg.display.init()
        self.screen = pg.display.set_mode(size, pg.NOFRAME)
        pg.display.set_caption("PartyDeck Voice")
        pg.mouse.set_visible(False)
        pg.key.set_repeat(350, 110)
        self.pressed = set()
        self.view = self.view or View(pg)
        self.draw(panel)
        self.wid = str(pg.display.get_wm_info().get("window", ""))
        if self.wid.isdigit():
            tool(
                "windowmove",
                self.wid,
                str(x),
                str(y),
                "windowraise",
                self.wid,
                "windowfocus",
                self.wid,
            )

    def draw(self, panel):
        pg = self.pg
        image = self.view.draw(panel)
        self.screen.blit(pg.transform.smoothscale(image, self.screen.get_size()), (0, 0))
        pg.display.flip()

    def keys(self):
        pg = self.pg
        mapping = {
            pg.K_UP: "up",
            pg.K_DOWN: "down",
            pg.K_LEFT: "left",
            pg.K_RIGHT: "right",
            pg.K_ESCAPE: "close",
            pg.K_RETURN: "ok",
            pg.K_m: "mic",
            pg.K_i: "badge",
            pg.K_F5: "save",
        }
        for event in pg.event.get():
            if event.type == pg.QUIT:
                yield "close"
            elif event.type == pg.KEYUP:
                self.pressed.discard(event.key)
            elif event.type == pg.KEYDOWN and event.key in mapping:
                key = mapping[event.key]
                if key in ("up", "down", "left", "right") or event.key not in self.pressed:
                    self.pressed.add(event.key)
                    yield key

    def close(self):
        if self.screen is not None:
            self.screen = None
            restore = self.old.isdigit() and self.wid and tool("getwindowfocus", "-f") == self.wid
            self.pg.display.quit()
            if restore:
                tool("windowfocus", self.old)


def take_request(path):
    try:
        if path.is_file():
            path.unlink()
            return True
    except OSError:
        pass
    return False


def run(pipe):
    raw = pipe.recv(8192)
    if not raw:
        return
    options = json.loads(raw)
    revision = 0

    def deliver(value):
        nonlocal revision
        revision += 1
        send(pipe, dict(value, revision=revision))

    panel = Panel(options, deliver)
    win = Window(options)
    shortcut = None
    pads = []
    active = None
    last_input = last_draw = 0
    with contextlib.ExitStack() as cleanup:
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-scan")
        cleanup.callback(pool.shutdown, wait=False)
        request = request_path(options)
        direct = available(owned=hotkey_action(options))
        for path in dict.fromkeys(options["pads"]):
            try:
                pad = Pad(path)
            except (OSError, ValueError, ImportError, AttributeError):
                continue
            cleanup.callback(pad.close)
            pads.append(pad)
        try:
            shortcut = Shortcut()
            cleanup.callback(shortcut.close)
        except (OSError, AttributeError):
            pass
        cleanup.callback(win.close)
        tags = Tags(options["screen"])
        cleanup.callback(tags.close)
        print(
            f"PartyDeck Voice · controllers={len(pads)}/{len(options['pads'])} direct={int(direct)} keyboard={int(bool(shortcut))}",
            flush=True,
        )
        while True:
            wait = 0.015 if win.screen is not None else 0.025
            if select.select([pipe], [], [], wait)[0]:
                while True:
                    data = pipe.recv(16384)
                    if not data:
                        return
                    snapshot = json.loads(data)
                    if snapshot["ack"] >= revision:
                        panel.update(snapshot)
                    if not select.select([pipe], [], [], 0)[0]:
                        break
            if not panel.status:
                continue
            now = time.monotonic()
            keys = []
            if shortcut and shortcut.poll(now):
                keys.append("close" if win.screen is not None else "open")
            if take_request(request) and win.screen is None and not keys:
                keys.append("open")
            for pad in list(pads):
                if (
                    keys
                    or (win.screen is not None and pad is not active)
                    or (win.screen is None and not direct)
                ):
                    continue
                try:
                    action = pad.poll(now)
                except OSError:
                    pads.remove(pad)
                    if pad is active:
                        keys.append("close")
                    continue
                if action:
                    if action == "open":
                        active = pad
                    keys.append(action)
                    break
            if win.screen is not None:
                panel.refresh(pool, now)
                keys.extend(win.keys())
                if now - last_input > 60:
                    keys.append("close")
            for key in keys:
                last_input = now
                if key == "open":
                    panel.next_scan = 0
                    panel.preview = None
                    # The native hotkey and Ctrl+F8 have no originating evdev
                    # endpoint. Default to the first assigned gamepad in both cases.
                    active = active or next(iter(pads), None)
                    win.show(panel)
                    if active:
                        active.grab()
                    break
                if key == "close":
                    if active:
                        active.release()
                        active = None
                    win.close()
                    break
                panel.action(key)
            if win.screen is not None and (keys or now - last_draw > 0.10):
                win.draw(panel)
                last_draw = now
            if tags:
                try:
                    tags.update(
                        speakers(panel.status) if win.screen is None else (),
                        panel.local["badge_style"],
                    )
                except (OSError, AttributeError, ImportError, RuntimeError, MemoryError):
                    tags.close()
                    tags = None


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as channel:
        try:
            run(channel)
        except (BrokenPipeError, ConnectionResetError):
            pass
