#!/usr/bin/env python3
"""Launch concurrent native Batocera Wine sessions in nested Gamescope windows."""
import argparse
from contextlib import ExitStack, nullcontext
import ctypes as C
from dataclasses import dataclass, field
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import traceback
import time
import uuid
import xml.etree.ElementTree as ET
from urllib.parse import unquote_to_bytes

from partydeck_borderlands2 import BL2, GOTY, goty_split_camera
from partydeck_display import GPU_SELECTORS, discover_gpus, selected_gpu
from partydeck_dst import KEYBOARD_SEAT as DST_KEYBOARD, split_display as dst_split_display
from partydeck_storage import session as storage_session, settings as storage_settings
from partydeck_i18n import tr
from partydeck_migrate import PARTY_ROMS
from partydeck_uinput import dualsense_model
import partydeck_fable3 as fable3
import partydeck_dying_light as dying
import partydeck_bo3 as bo3
import partydeck_lan as lan
import partydeck_element_td2 as element
import partydeck_fh2 as fh2
from partydeck_nfsu2 import (ADAPTER as NFSU2, HOST_STATUS as NFSU2_HOST_STATUS,
                              LOBBY_PEERS as NFSU2_LOBBY_PEERS, LAN_PORTS as NFSU2_LAN_PORTS)


ROM_TYPES = {".wine", ".pc", ".wsquashfs"}
PARTY_SAVES = Path("/userdata/saves/windows-party")
GAMEPADS = "ID_INPUT_JOYSTICK"
KEYBOARDS = "ID_INPUT_KEYBOARD"
MICE = "ID_INPUT_MOUSE"
# Sunshine presents one logical mouse through two Linux input devices.
# An absolute pointer can even have a js* node. It must not claim a pad seat.
STREAM_INPUTS = {
    'libvirtualhid keyboard': KEYBOARDS,
    'libvirtualhid mouse': MICE,
    'libvirtualhid mouse (absolute)': MICE,
    'keyboard passthrough': KEYBOARDS,
    'mouse passthrough': MICE,
    'mouse passthrough (absolute)': MICE,
}
WRITABLE = {
    "/userdata/system/wine-bottles/windows": "bottles",
    "/userdata/saves/windows": "saves",
    "/var/run/wine": "wine-run",
    "/userdata/system/cache": "cache",
    "/userdata/system/logs": "logs",
    "/var/cache/ldconfig": "ldconfig-cache",
}
UMU_HOME = Path("/userdata/system/umu")
UMU_LOGS = Path("/userdata/system/logs/umu-runner")
UMU_SESSION_STATE = Path("/run/umu-batocera")
UMU_PRIVATE = ("compatdata", "materialized-prefixes", "merged-prefixes",
               "gameviews", "exports")
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
MOUNT_CAPS = ["--cap-add", "CAP_SYS_ADMIN", "--cap-add", "CAP_MKNOD"]
# AppRun and sharun set these for the bundled compositor. The native Wine
# runner must resolve its utilities and graphics libraries as on Batocera.
NATIVE_GRAPHICS_ENV = (
    "PATH", "LD_LIBRARY_PATH", "LD_PRELOAD", "XDG_CONFIG_DIRS", "XDG_DATA_DIRS",
    "LIBGL_DRIVERS_PATH", "LIBVA_DRIVERS_PATH", "GBM_BACKENDS_PATH", "DRIRC_CONFIGDIR",
    "__EGL_VENDOR_LIBRARY_DIRS", "__EGL_VENDOR_LIBRARY_FILENAMES", "__GLX_VENDOR_LIBRARY_NAME",
    "VK_LAYER_PATH", "VK_ADD_LAYER_PATH", *GPU_SELECTORS,
    "MESA_LOADER_DRIVER_OVERRIDE", "LIBGL_KOPPER_DRI2", "SDL_VIDEO_X11_WMCLASS",
)


def hybrid_nvidia(devices=Path('/sys/bus/pci/devices')):
    """Require a bound proprietary NVIDIA display driver and another GPU."""
    nvidia,other=False,False
    for device in devices.glob('*'):
        try:
            if int((device/'class').read_text().strip(),16)>>16 != 3:continue
            vendor=int((device/'vendor').read_text().strip(),16)
            nvidia |= vendor==0x10de and (device/'driver').resolve().name=='nvidia'
            other |= vendor!=0x10de
        except (OSError,ValueError):continue
    return nvidia and other


def graphics_environment(environment, mode='auto'):
    if mode == 'system':
        return {}
    if mode == 'nvidia' or (mode == 'auto' and hybrid_nvidia()):
        return dict(__NV_PRIME_RENDER_OFFLOAD='1', __VK_LAYER_NV_optimus='NVIDIA_only',
                    __GLX_VENDOR_LIBRARY_NAME='nvidia', VK_LOADER_DRIVERS_SELECT='*nvidia*')
    cards = discover_gpus(automatic=mode == 'auto', environment=environment)
    card = selected_gpu(cards, mode)
    if card is None and mode != 'auto':
        print(tr('GPU {gpu} absent. Sélection automatique pour cette session.', gpu=mode), flush=True)
        return graphics_environment(environment)
    return {'DRI_PRIME': card.prime} if card else {}


def apply_graphics_environment(environment, mode):
    graphics = graphics_environment(environment, mode)
    if not graphics:
        return
    for key in GPU_SELECTORS:
        environment.pop(key, None)
    if 'DRI_PRIME' in graphics:
        if environment.get('__GLX_VENDOR_LIBRARY_NAME') == 'nvidia':
            environment.pop('__GLX_VENDOR_LIBRARY_NAME')
        print(tr('GPU demandé pour Gamescope et Wine · DRI_PRIME={gpu}', gpu=graphics['DRI_PRIME']), flush=True)
    else:
        print(tr('GPU hybride : rendu NVIDIA demandé pour Gamescope et Wine.'), flush=True)
    environment.update(graphics)


@dataclass(frozen=True)
class Device:
    node: Path
    category: str
    identity: str
    sysfs: Path
    streamed: bool = False
    relay: object = field(default=None, compare=False, repr=False)

    @property
    def joystick_nodes(self):
        return [Path("/dev/input") / p.name for p in self.sysfs.glob("js*")
                if (Path("/dev/input") / p.name).exists()]


def read_input_devices(dev=Path("/dev/input"), sys_input=Path("/sys/class/input"),
                       database=Path("/run/udev/data")):
    stable = {}
    for directory in (dev / "by-path", dev / "by-id"):
        for link in sorted(directory.glob("*-event-*")):
            stable[link.resolve()] = str(link)
    devices = []
    for node in dev.glob("event[0-9]*"):
        sysfs = (sys_input / node.name / "device").resolve()
        try:
            name = (sysfs / 'name').read_text(errors='replace').strip().casefold()
        except OSError:
            name = ''
        stream_kind = STREAM_INPUTS.get(name)
        category = stream_kind
        if not category:
            try:
                n = node.stat().st_rdev
                path = database / f"c{os.major(n)}:{os.minor(n)}"
                tags = set(path.read_text().splitlines())
            except FileNotFoundError:
                continue
            category = next((kind for kind in (GAMEPADS, KEYBOARDS, MICE)
                             if f"E:{kind}=1" in tags), None)
        if category:
            devices.append(Device(node, category, stable.get(node, ""), sysfs, streamed=bool(stream_kind)))
    return sorted(devices, key=lambda dev: (not dev.identity, dev.identity,
                                            int(dev.node.name[5:])))


def wayland_mouse_capture(count):
    # install-windows-party verifies the host Wayland socket before launch.
    # Gamescope also creates a nested Wayland display on Xorg, so check here.
    return (count > 1 and bool(os.environ.get("WAYLAND_DISPLAY"))
            and os.environ.get("PARTYDECK_WAYLAND_MOUSE") != "0")


def keyboard_focus(players):
    return wayland_mouse_capture(len(players)) or any(d.streamed for seat in players for d in seat)


def mouse_priority(device):
    # Some keyboards and virtual input devices also advertise ID_INPUT_MOUSE.
    # Prefer a real XY mouse. Keep the stable udev order for equivalent nodes.
    try:
        rel = int((device.sysfs / "capabilities/rel").read_text().split()[-1], 16)
    except (OSError, ValueError, IndexError):
        rel = 0
    virtual = device.sysfs.is_relative_to("/sys/devices/virtual/input")
    return ((rel & 3) == 3, not virtual, bool(rel & (1 << 8)))  # REL_X/Y, REL_WHEEL


def assign_players(devices, count, input_mode, allow_keyboard_player=True):
    pads = [d for d in devices if d.category == GAMEPADS]
    if not allow_keyboard_player:
        wanted = max(1, min(4, len(pads))) if count == "auto" else int(count)
        if len(pads) < wanted:
            raise ValueError('\n'.join((
                tr('Manettes détectées : {p0}. Manettes nécessaires : {p1}.', p0=len(pads), p1=wanted),
                tr('Le clavier et la souris sont réservés aux menus pour ce jeu.'),
                tr('Reconnectez les manettes ou vérifiez les réglages de l’onglet Session.'),
            )))
        return [[pad] for pad in pads[:wanted]]
    # Prefer the streamed pair as representatives of one desktop seat,
    # even with a USB keyboard/mouse plugged in. SDL handles both sources.
    keyboard_mouse = [max((d for d in devices if d.category == kind), key=lambda d: d.streamed, default=None)
                      for kind in (KEYBOARDS, MICE)]
    available = all(keyboard_mouse)
    if count == "auto":
        add_keyboard = input_mode != "auto" or (available and len(pads) == 1)
        count = max(1, min(4, len(pads) + add_keyboard))
        if input_mode == "clavier-j2":
            count = max(2, count)
    count = int(count)
    use_keyboard = input_mode != "auto" or len(pads) < count
    keyboard_index = 0 if input_mode == "clavier-j1" else (
        1 if input_mode == "clavier-j2" else count - 1)
    if use_keyboard and (not available or keyboard_index >= count or len(pads) < count - 1):
        raise ValueError('\n'.join((
            tr('Périphériques insuffisants. Joueurs demandés : {p0}. Manettes détectées : {p1}.',
               p0=count, p1=len(pads)),
            tr('Vérifiez les manettes, le clavier et la souris dans les réglages de l’onglet Session.'),
        )))
    if use_keyboard and (wayland_mouse_capture(count) or keyboard_mouse[1].streamed):
        keyboard_mouse[1] = max((d for d in devices if d.category == MICE),
                                key=lambda d: (d.streamed, mouse_priority(d)))
    return [keyboard_mouse if use_keyboard and i == keyboard_index else [pads.pop(0)]
            for i in range(count)]


def lan_inputs(players, input_mode):
    has_keyboard = any(d.category == KEYBOARDS for seat in players for d in seat)
    if has_keyboard:
        summary = tr('Sur ce PC · Manettes : {pads} · Clavier et souris', pads=len(players) - 1)
    else:
        summary = tr('Sur ce PC · Manettes : {pads}', pads=len(players))
    return summary, input_mode == 'auto' and len(players) == 2 and has_keyboard


def layout(monitor, count, split):
    x, y, width, height = monitor
    columns = 2 if count > 2 or (count == 2 and split == "vertical") else 1
    rows = 2 if count > 2 or (count == 2 and split == "horizontal") else 1
    rectangles = []
    for index in range(count):
        row, column = divmod(index, columns)
        left, right = width * column // columns, width * (column + 1) // columns
        top, bottom = height * row // rows, height * (row + 1) // rows
        rectangles.append((x + left, y + top, right - left, bottom - top))
    return rectangles


def primary_monitor(output='auto'):
    from partydeck_display import discover_outputs,choose_output
    return choose_output(discover_outputs(),output).rectangle


def session_layout(desktop, count, split):
    from partydeck_display import PLAYER_OUTPUT_KEYS, discover_outputs, choose_output
    names = [desktop[key] for key in PLAYER_OUTPUT_KEYS[:count]]
    if all(name == 'auto' for name in names):
        return layout(primary_monitor(desktop['output']), count, split), [count] * count

    outputs = discover_outputs()
    fallback = choose_output(outputs, desktop['output']).rectangle
    active = {output.name: output.rectangle for output in outputs if output.rectangle is not None}
    screens = [active.get(name, fallback) for name in names]
    boxes = []
    sizes = []
    for index, screen in enumerate(screens):
        group_size = screens.count(screen)
        slot = screens[:index].count(screen)
        boxes.append(layout(screen, group_size, split)[slot])
        sizes.append(group_size)
    return boxes, sizes


def reposition_windows(classes, boxes, *, mapped_only=False):
    complete=True
    for index, (window_class, rectangle) in enumerate(zip(classes, boxes), 1):
        try:
            window = top_window(window_class, visible_only=True) if mapped_only else top_window(window_class)
            if not window:
                complete = False
                continue
            if mapped_only and window_geometry(window) == rectangle:
                continue
            placed = place_window(window, rectangle)
            complete = complete and placed
            if mapped_only and placed:
                print(tr('Fenêtre J{p0} replacée dans sa zone : {p1}.', p0=index, p1=rectangle), flush=True)
        except (OSError,subprocess.SubprocessError):
            complete=False
    return complete


class ClientMessage(C.Structure):
    _fields_ = [
        ("type", C.c_int), ("serial", C.c_ulong), ("send_event", C.c_int),
        ("display", C.c_void_p), ("window", C.c_ulong),
        ("message_type", C.c_ulong), ("format", C.c_int), ("data", C.c_long * 5),
    ]


class XEvent(C.Union):
    _fields_ = [("message", ClientMessage), ("pad", C.c_long * 24)]


def x11_client_library():
    x11 = C.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [C.c_char_p]
    x11.XOpenDisplay.restype = C.c_void_p
    x11.XDefaultRootWindow.argtypes = [C.c_void_p]
    x11.XDefaultRootWindow.restype = C.c_ulong
    x11.XInternAtom.argtypes = [C.c_void_p, C.c_char_p, C.c_int]
    x11.XInternAtom.restype = C.c_ulong
    x11.XSendEvent.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_long, C.POINTER(XEvent)]
    x11.XCloseDisplay.argtypes = [C.c_void_p]
    return x11


def remove_fullscreen(window):
    x11 = x11_client_library()
    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError("Impossible d’ouvrir l’affichage X11.")
    try:
        root = x11.XDefaultRootWindow(display)
        state, full, vertical, horizontal = [
            x11.XInternAtom(display, name, 0) for name in (
                b"_NET_WM_STATE", b"_NET_WM_STATE_FULLSCREEN",
                b"_NET_WM_STATE_MAXIMIZED_VERT", b"_NET_WM_STATE_MAXIMIZED_HORZ",
            )
        ]
        for first, second in ((full, 0), (vertical, horizontal)):
            event = XEvent()
            event.message = ClientMessage(33, 0, 1, display, int(window), state, 32,
                                          (C.c_long * 5)(0, first, second, 2, 0))
            x11.XSendEvent(display, root, 0, (1 << 19) | (1 << 20), C.byref(event))
    finally:
        x11.XCloseDisplay(display)


def top_window(window_class, *, visible_only=False):
    # A window launched from SSH may still be unmapped behind the desktop.
    # Match only this player's exact class, and never choose an ambiguous ID.
    for visible in (True,) if visible_only else (True, False):
        command = ["xdotool", "search"]
        if visible:
            command.append("--onlyvisible")
        result = subprocess.run(command + ["--class", f"^{window_class}$"],
                                text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=2)
        ids = result.stdout.split()
        if result.returncode == 0 and ids:
            return ids[0] if len(ids) == 1 else None
    return None


def window_geometry(window, *, env=None):
    geometry = subprocess.check_output(["xdotool", "getwindowgeometry", "--shell", window],
                                       text=True, timeout=2, env=env)
    values = dict(line.partition("=")[::2] for line in geometry.splitlines())
    try:
        return tuple(int(values[name]) for name in ("X", "Y", "WIDTH", "HEIGHT"))
    except (KeyError, ValueError):
        return None


def place_window(window, rectangle):
    if window_geometry(window) == rectangle:
        return True
    remove_fullscreen(window)
    time.sleep(0.25)
    x, y, width, height = rectangle
    current = window_geometry(window)
    command = ["xdotool"]
    resize = current is None or current[2:] != (width, height)
    if resize:
        command.extend(["windowsize", window, str(width), str(height)])
    if resize or current[:2] != (x, y):
        command.extend(["windowmove", window, str(x), str(y)])
        subprocess.run(command, check=True, timeout=2)
    time.sleep(0.15)
    return window_geometry(window) == rectangle


def focus_startup_window(windows, players):
    # Only hand off focus once after placement. Never chase the cursor or
    # undo an intentional focus change (e.g. the toolbox virtual keyboard).
    index = min(windows)
    if keyboard_focus(players):
        index = next((i for i in windows if any(d.category == MICE for d in players[i])), index)
    focus_window(windows[index])


def focus_window(window):
    # Ask the WM/compositor to activate Xwayland windows over native ES.
    # Keep the map/raise/focus fallback that works on Batocera Xorg.
    commands = (["xdotool", "windowmap", window],
                ["xdotool", "windowactivate", window],
                ["xdotool", "windowraise", window, "windowfocus", window])
    for command in commands:
        try:
            subprocess.run(command, check=False, timeout=3,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass


def rom_path(value):
    original = Path(value).absolute()
    target = original.resolve(strict=True)
    suffix = original.suffix.lower()
    if suffix not in ROM_TYPES:
        raise ValueError(tr('Formats acceptés : .wine, .pc, .wsquashfs'))
    if suffix == '.wsquashfs' and not target.is_file():
        raise ValueError(tr('Une archive .wsquashfs doit être un fichier.'))
    if suffix != '.wsquashfs' and not target.is_dir():
        raise ValueError(tr('Un jeu .wine ou .pc doit être un répertoire.'))
    if any(token in str(target) for token in (',', ':', '\\', '\n', '\r')):
        raise ValueError(tr('Le chemin réel contient un caractère incompatible avec OverlayFS.'))
    return original, target


def install_system(config_dir=Path("/userdata/system/configs/emulationstation"),
                   stock_config=Path("/usr/share/emulationstation/es_systems.cfg")):
    from partydeck_theme import SYSTEM_MARKER, active_theme, install_logo, system_theme, theme_status

    selected = active_theme(config_dir / "es_settings.cfg")
    stock = ET.parse(stock_config).getroot()
    ports = next((s for s in stock.findall("system") if s.findtext("name") == "ports"), None)
    if ports is None or not ports.findtext("command"):
        raise ValueError("Commande Ports absente de la configuration Batocera.")
    command = ports.findtext("command").replace("%SYSTEM%", "ports")
    root = ET.Element("systemList")
    root.append(ET.Comment(f" {SYSTEM_MARKER} "))
    system = ET.SubElement(root, "system")
    for key, value in (
        ("name", "windows-party"), ("fullname", "Windows Party"),
        ("manufacturer", "PartyDeck"), ("hardware", "computer"),
        ("path", str(PARTY_ROMS)), ("extension", ".sh"),
        ("command", command), ("platform", "windows"), ("theme", system_theme(selected)),
    ):
        ET.SubElement(system, key).text = value
    emulators = ports.find("emulators")
    if emulators is not None:
        system.append(ET.fromstring(ET.tostring(emulators)))
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "es_systems_windows-party.cfg"
    if path.is_symlink() or (path.exists() and SYSTEM_MARKER not in path.read_text()):
        raise ValueError(f"Une configuration utilisateur existe déjà : {path}")
    ET.indent(root, space="  ")
    with tempfile.NamedTemporaryFile(dir=config_dir, prefix=".partydeck-system-", delete=False) as staged:
        temporary = Path(staged.name)
        try:
            ET.ElementTree(root).write(staged, encoding="utf-8", xml_declaration=True)
            staged.flush()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    from partydeck_profiles import install_runner_editor
    install_runner_editor(config_dir)
    PARTY_ROMS.mkdir(parents=True, exist_ok=True)
    PARTY_SAVES.mkdir(parents=True, exist_ok=True)
    install_logo(Path(__file__).resolve().parent, PARTY_ROMS, selected)
    theme_status(selected, system.findtext("theme"), PARTY_ROMS)
    print(f"Système Windows Party installé : {path}")


def write_port(port_dir, launcher, original, count, split, input_mode, mode="coop", profile=False):
    digest = hashlib.sha256(os.fsencode(original)).hexdigest()[:10]
    prefix = "" if mode == "party" else "PartyDeck - "
    port = port_dir / f"{prefix}{original.stem[:90]} [{digest}].sh"
    marker = "# Entrée gérée par PartyDeck Wine"
    port_dir.mkdir(parents=True, exist_ok=True)
    if port.is_symlink() or (port.exists() and marker not in port.read_text().splitlines()[:2]):
        raise ValueError(f"Une entrée utilisateur existe déjà : {port}")
    with tempfile.NamedTemporaryFile(mode="w", prefix=".partydeck-", dir=port_dir,
                                     delete=False) as script:
        staged = Path(script.name)
        try:
            script.write(f"#!/bin/bash\n{marker}\nexec ")
            command = ([str(launcher), "profil", str(original)] if profile else
                       [str(launcher), mode, str(original), count, split, input_mode])
            script.write(shlex.join(command))
            script.write("\n")
            script.flush()
            staged.chmod(0o755)
            staged.replace(port)
        finally:
            staged.unlink(missing_ok=True)
    if mode=="party":
        from partydeck_profiles import inherit_scrapes
        inherit_scrapes([(original,port)],port_dir)
    return port


def player_paths(player, saves=None):
    paths = dict(WRITABLE)
    if UMU_HOME.is_dir():
        paths[str(UMU_LOGS)] = "umu-logs"
    for destination, relative in paths.items():
        Path(destination).mkdir(parents=True, exist_ok=True)
        if saves is not None and relative in {"saves", "bottles"}:
            if relative == "saves":
                source = saves / "windows"
            else:
                from partydeck_bottles import location
                source = location(player) / "prefixes"
        else:
            source = player / relative
        source.mkdir(parents=True, exist_ok=True)
        yield "--bind", str(source), destination


def bubblewrap_command(app):
    # The AppImage's bin/bwrap wrapper breaks --cap-add argument parsing.
    # Invoke its packaged binary with its own loader, including on Batocera.
    library = app / "lib"
    return [str(library / "ld-linux-x86-64.so.2"), "--library-path",
            str(library), str(app / "shared/bin/bwrap")]


def dbus_socket_mounts(address):
    # Pressure Vessel needs the filesystem socket named by the session address.
    # Abstract addresses and filesystem sockets outside /tmp are already visible.
    for value in dict.fromkeys(re.findall(r"(?:^|;)unix:(?:[^;,]+,)*path=([^;,]+)", address)):
        path = Path(os.path.normpath(os.fsdecode(unquote_to_bytes(value))))
        if path.is_relative_to("/tmp") and path.is_socket():
            yield "--ro-bind", str(path), str(path)


def _fh2_trigger_off(bus, sequence):
    """Output only. Keep the motors, lights, speaker and microphone unchanged."""
    import zlib
    if bus == 0x03:  # Linux BUS_USB
        report = bytearray(63)
        report[0] = 0x02
        start = 1
    elif bus == 0x05:  # BUS_BLUETOOTH
        report = bytearray(78)
        report[:3] = bytes((0x31, (sequence & 15) << 4, 0x10))
        start = 3
    else:
        raise ValueError('unsupported DualSense bus')
    # SDL testcontroller.c (CyclePS5TriggerEffect), DS5EffectsState_t.
    report[start] = 0x0c
    report[start + 10] = report[start + 21] = 0x05
    if bus == 0x05:
        # Linux hid-playstation.c uses 0xa2 before the Bluetooth output data.
        report[-4:] = zlib.crc32(b'\xa2' + report[:-4]).to_bytes(4, 'little')
    return bytes(report)


def _fh2_pad_off(device, model):
    """Only reopen the exact physical hidraw endpoint assigned to this player."""
    import errno
    import fcntl
    import stat
    import struct
    pad = device.sysfs
    event = Path('/sys/class/input') / device.node.name / 'device'
    if not re.fullmatch(r'event[0-9]+', device.node.name) or event.resolve(strict=True) != pad:
        raise ValueError('assigned input changed')
    matches = []
    for raw in Path('/sys/class/hidraw').glob('hidraw[0-9]*'):
        if not re.fullmatch(r'hidraw[0-9]+', raw.name):
            continue
        try:
            parent = (raw / 'device').resolve(strict=True)
        except OSError:
            continue
        if pad.is_relative_to(parent):
            matches.append((raw, parent))
    if len(matches) != 1:
        raise ValueError('no unique hidraw endpoint')
    raw, parent = matches[0]
    fd = os.open(Path('/dev') / raw.name, os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        number = f'{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}'
        if (not stat.S_ISCHR(info.st_mode) or (raw / 'dev').read_text().strip() != number
                or (raw / 'device').resolve(strict=True) != parent or event.resolve(strict=True) != pad):
            raise ValueError('device changed')
        # HIDIOCGRAWINFO (Linux x86_64). Verify the open fd before writing.
        bus, vendor, product = struct.unpack('=IHH', fcntl.ioctl(fd, 0x80084803, bytes(8)))
        if (vendor != 0x054c or product != {'DualSense': 0x0ce6, 'DualSense Edge': 0x0df2}[model]
                or bus not in (3, 5) or bus != int((pad / 'id/bustype').read_text().strip(), 16)):
            raise ValueError('HID identity mismatch')
        # The last Bluetooth sequence sent by Wine is unknown. Use two
        # successive frames so a controller discarding repeats still sees Off.
        sent = 0
        for seq in range(3):
            if seq:
                time.sleep(.035)
            data = _fh2_trigger_off(bus, seq)
            try:
                if os.write(fd, data) == len(data):
                    sent += 1
            except OSError as error:
                if error.errno not in (errno.EINTR, errno.EBUSY, errno.EAGAIN):
                    if sent:
                        break
                    raise
            if sent == (2 if bus == 5 else 1):
                break
        if not sent:
            raise OSError(errno.EIO, 'no complete trigger report')
        return 'Bluetooth' if bus == 5 else 'USB'
    finally:
        os.close(fd)


def _fh2_release_triggers(players, offset):
    """Best effort after the last Wine process, once per local FH2 pad."""
    done = set()
    for slot, devices in enumerate(players, offset + 1):
        for device in devices:
            try:
                if device.category != GAMEPADS or device.streamed or device.sysfs in done:
                    continue
                model = dualsense_model(device.sysfs)
                if not model:
                    continue
                done.add(device.sysfs)
                link = _fh2_pad_off(device, model)
                print(f'PartyDeck FH2 · J{slot} · {model} {link} · L2/R2 OFF sent', flush=True)
            except Exception as error:
                # A disconnected pad must not mask Wine's status or stop cleanup of the other seats.
                print(f'PartyDeck FH2 · J{slot} · L2/R2 OFF skipped '
                      f'({type(error).__name__}, errno={getattr(error, "errno", None)})', flush=True)


def reconnect_players(players, offset, detected, cleanup, *, adapter=None):
    # Keep one endpoint per physical pad, including BO3's shared Wine view.
    # Pad2Key and Dying Light's DualSense translator read it just like evdev.
    if not any(d.category == GAMEPADS and not d.streamed for seat in players for d in seat):
        return players
    try:
        from partydeck_reconnect import attach
    except ImportError:
        attach = None
    result = []
    for slot, devices in enumerate(players, offset + 1):
        seat = []
        for index, device in enumerate(devices):
            if device.category == GAMEPADS and not device.streamed:
                player = f'j{slot + index}'
                # FH2-DualSense opens the controller via HID. Keep the physical
                # sysfs path so sandbox_arguments exposes only this pad's hidraw.
                model = dualsense_model(device.sysfs) if adapter == fh2.ADAPTER else None
                if model:
                    print(tr('FH2 · J{p0} · {p1} en accès direct, sans reconnexion automatique.',
                             p0=slot + index, p1=model), flush=True)
                    seat.append(device)
                    continue
                relay = attach(device, player, detected, read_input_devices, cleanup) if attach else None
                if relay is None:
                    print(tr('Manette {p0} : reconnexion automatique indisponible, accès direct conservé.',
                             p0=player.upper()), flush=True)
                else:
                    device = relay
            seat.append(device)
        result.append(seat)
    return result


def dying_seat(player, devices, inputs, sandbox):
    pad = next((d for d in devices if d.category == GAMEPADS and dying.pad.is_dualsense(d.sysfs)), None)
    if pad is None:
        return devices, ''
    from partydeck_dying_xbox import FRAME_PATH, virtual_pad
    label = player.name.upper()
    try:
        node, frame = inputs.enter_context(virtual_pad(pad.node, label))
    except (OSError, ValueError, RuntimeError) as error:
        print(f'PartyDeck Dying Light {label} DualSense: uinput failed ({error}), using runner XInput', flush=True)
        return devices, 'xinput'
    # Replace only this seat's pad and keep the supervisor assignment.
    virtual = Device(node, GAMEPADS, '', (Path('/sys/class/input')/node.name/'device').resolve())
    sandbox.extend(['--bind', frame, FRAME_PATH])
    return [virtual if d is pad else d for d in devices], 'virtual-x360'


def sandbox_arguments(player, devices, hidraw=Path("/sys/class/hidraw"), saves=None):
    args = ["--die-with-parent", "--unshare-pid", "--ro-bind", "/", "/",
            "--proc", "/proc", "--dev-bind", "/dev", "/dev",
            *MOUNT_CAPS,
            "--tmpfs", "/tmp", "--tmpfs", "/dev/input",
            # The Batocera UMU runner derives its runtime directory from its own HOME.
            "--unsetenv", "XDG_DATA_HOME",
            "--setenv", "ENABLE_GAMESCOPE_WSI", "0",
            "--setenv", "PARTYDECK_PRIVATE_PLAYER", str(player),
            "--bind", str(player), str(player)]
    if saves is not None:
        saves.mkdir(parents=True, exist_ok=True)
        args.extend(["--bind", str(saves), str(saves)])
        from partydeck_bottles import location
        area = location(player)
        area.mkdir(parents=True, exist_ok=True)
        args.extend(["--bind", str(area), str(area)])
    for key in NATIVE_GRAPHICS_ENV:
        if key in os.environ:
            args.extend(["--setenv", key, os.environ[key]])
        else:
            args.extend(["--unsetenv", key])
    for item in dbus_socket_mounts(os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")):
        args.extend(item)
    if UMU_HOME.is_dir():
        # Session filenames include a PID, which can repeat across players'
        # PID namespaces. Keep state writable and private to each launch.
        UMU_SESSION_STATE.mkdir(parents=True, exist_ok=True)
        args.extend(["--tmpfs", str(UMU_SESSION_STATE)])
        proton_logs = player / "proton-logs"
        proton_logs.mkdir(exist_ok=True)
        shared = os.environ.get("PRESSURE_VESSEL_FILESYSTEMS_RW", "")
        shared = f"{shared}:{proton_logs}" if shared else str(proton_logs)
        args.extend(["--setenv", "PRESSURE_VESSEL_FILESYSTEMS_RW", shared,
                     "--setenv", "PROTON_LOG", os.environ.get("PROTON_LOG", "1" if storage_settings(player.parents[2])['diagnostic'] else "0"),
                     "--setenv", "PROTON_LOG_DIR", str(proton_logs)])
    for item in player_paths(player, saves):
        args.extend(item)
    for device in devices:
        for node in [device.node, *device.joystick_nodes]:
            args.extend(["--dev-bind", str(node), str(node)])
    pad_paths = [device.sysfs for device in devices if device.category == GAMEPADS]
    for raw in hidraw.glob("hidraw[0-9]*"):
        node = Path("/dev") / raw.name
        parent = (raw / "device").resolve()
        if node.exists() and not any(dev.is_relative_to(parent) for dev in pad_paths):
            args.extend(["--ro-bind", "/dev/null", str(node)])
    return args


def enter_sandbox(outer_display, command):
    # The Gamescope child is the first place where DISPLAY names this player's
    # Xwayland. Pass its socket through the private /tmp for Pressure Vessel.
    display = os.environ.get("DISPLAY", "")
    nested = re.fullmatch(r":([0-9]+)(?:\.[0-9]+)?", display)
    if not nested or display.split(".")[0] == outer_display.split(".")[0]:
        raise RuntimeError(f"Affichage Xwayland du joueur indisponible ({display!r}).")
    socket = Path("/tmp/.X11-unix") / f"X{nested[1]}"
    mounts = []
    if socket.is_socket():
        mounts.extend(["--ro-bind", str(socket), str(socket)])
    authority = os.environ.get("XAUTHORITY")
    if authority:
        path = Path(authority).absolute()
        if path.is_relative_to("/tmp") and path.is_file():
            mounts.extend(["--ro-bind", str(path), str(path)])
    end = command.index("--")
    command[end:end] = mounts
    os.execv(command[0], command)


NESTED_DISPLAY_ENV = ('DISPLAY', 'WAYLAND_DISPLAY', 'GAMESCOPE_WAYLAND_DISPLAY',
                      'XAUTHORITY', 'XDG_RUNTIME_DIR')


def publish_nested_display(state, command=()):
    from partydeck_profiles import atomic_write
    environment = {key: os.environ[key] for key in NESTED_DISPLAY_ENV if key in os.environ}
    atomic_write(state.with_suffix('.display'), json.dumps(environment))
    if command:
        # In direct mode Wine stays attached to Gamescope. Wait until the
        # parent has checked the compositor's outer Vulkan swapchain.
        while not state.with_suffix('.launch').is_file():
            time.sleep(.1)
        os.execvp(command[0], command)
    while (code := read_wine_exit(state)) is None:
        time.sleep(.1)
    return code


def await_nested_display(state, command):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            environment = json.loads(state.with_suffix('.display').read_text())
        except FileNotFoundError:
            time.sleep(.1)
            continue
        for key in NESTED_DISPLAY_ENV:
            if key in environment:
                os.environ[key] = environment[key]
            else:
                os.environ.pop(key, None)
        # This exec is supervised directly by PartyDeck. Bubblewrap still dies
        # with its parent, but a lost Gamescope/Xwayland cannot kill Wine mid-sync.
        os.execv(command[0], command)
    return 1


def nested_x_environment(state):
    display = json.loads(state.with_suffix('.display').read_text())
    screen = display.get('DISPLAY') if isinstance(display, dict) else None
    outer = os.environ.get('DISPLAY', '')
    if (not isinstance(screen, str) or not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', screen)
            or screen.split('.')[0] == outer.split('.')[0]):
        return None
    env = dict(os.environ, DISPLAY=screen)
    env.pop('XAUTHORITY', None)
    if isinstance(display.get('XAUTHORITY'), str) and display['XAUTHORITY']:
        env['XAUTHORITY'] = display['XAUTHORITY']
    return env


def fit_nested_window(state, width, height, selectors, *, resize=True, align_origin=False):
    """Resize the Wine client on this player's Xwayland, never the outer desktop."""
    try:
        env = nested_x_environment(state)
        if env is None:
            return None
        for field, pattern in selectors:
            query = subprocess.run(['xdotool', 'search', '--onlyvisible', field, pattern],
                                   env=env, capture_output=True, text=True, timeout=1)
            ids = query.stdout.split()
            if not query.returncode and ids:
                break
        else:
            return None
        if len(ids) != 1 or not ids[0].isdecimal():
            return None
        window = ids[0]
        geometry = window_geometry(window, env=env)
        # A horizontal half of a 720p display is only 360 pixels high.
        if not geometry or min(geometry[2:]) < (min(width, height, 480) if align_origin else 480):
            return None
        wrong_size = geometry[2:] != (width, height)
        # Gamescope can present the whole surface while Xwayland still clips
        # the pointer to its desktop. A matching size alone misses that case.
        if resize and (wrong_size or (align_origin and geometry[:2] != (0, 0))):
            command = ['xdotool']
            if wrong_size:
                command.extend(['windowsize', window, str(width), str(height)])
            command.extend(['windowmove', window, '0', '0'])
            subprocess.run(command, check=True, env=env, capture_output=True, timeout=1)
            if align_origin:
                return None
        # Report the measured size. Confirm any resize on a later poll.
        return geometry[2:]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def fit_dst_window(state, width, height):
    selectors = (('--class', r'^dontstarve_steam(_x64)?(\.exe)?$'),
                 ('--name', r"^Don.?t Starve Together( |$)"))
    return fit_nested_window(state, width, height, selectors, align_origin=True) == (width, height)


def check_dying_window(state, size, attempts, expired):
    """Bound retries to startup and to the seat that enabled borderless mode."""
    if not state.with_suffix('.dl-fit').is_file():
        return None if expired else attempts
    selectors = (('--class', r'^DyingLightGame(\.exe)?$'),
                 ('--name', r'^Dying Light($|[ :\-])'))
    retry = attempts < 3 and not expired
    actual = fit_nested_window(state, *size, selectors, resize=retry)
    label = f'PartyDeck Dying Light {state.parent.name.upper()} window:'
    if actual == size:
        return None
    if actual is not None:
        if not retry:
            print(f'{label} {actual[0]}x{actual[1]}, could not apply {size[0]}x{size[1]}', flush=True)
        return attempts + 1 if retry else None
    if expired:
        print(f'{label} no unique game window found', flush=True)
        return None
    return attempts


def story_window(state, *, reveal=False):
    try:
        env = nested_x_environment(state)
        if env is None:
            return None
        command = ['xdotool', 'search']
        if not reveal:
            command.append('--onlyvisible')
        result = subprocess.run([*command, '--name', r'^Ship of Harkinian( |$)'],
                                env=env, capture_output=True, text=True, timeout=2)
        # xdotool returns 1 with no output when no window matched.
        if result.returncode == 1 and not result.stderr.strip():
            return False
        windows = result.stdout.split()
        if result.returncode or not windows:
            return None
        if not reveal:
            return True
        if len(windows) != 1 or not windows[0].isdecimal():
            return None
        window = windows[0]
        result = subprocess.run(['xdotool', 'windowmap', window, 'windowraise', window],
                                env=env, capture_output=True, text=True, timeout=2)
        return result.returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def close_fable_window():
    # Runs on a single nested X server. Wine maps WM_DELETE_WINDOW to WM_CLOSE.
    for field, pattern in (('--name', r'^Fable (III|3)$'), ('--class', r'^Fable3(\.exe)?$')):
        query = subprocess.run(['xdotool', 'search', '--onlyvisible', field, pattern],
                               capture_output=True, text=True, timeout=1)
        ids = query.stdout.split()
        if query.returncode == 0 and len(ids) == 1 and ids[0].isdecimal():
            break
    else:
        return 1
    window = int(ids[0])
    x11 = x11_client_library()
    display = x11.XOpenDisplay(None)
    if not display:
        return 1
    try:
        protocols = x11.XInternAtom(display, b'WM_PROTOCOLS', 1)
        close = x11.XInternAtom(display, b'WM_DELETE_WINDOW', 1)
        if not protocols or not close:
            return 1
        event = XEvent()
        event.message = ClientMessage(33, 0, 1, display, window, protocols, 32,
                                      (C.c_long * 5)(close, 0, 0, 0, 0))
        return 0 if x11.XSendEvent(display, window, 0, 0, C.byref(event)) else 1
    finally:
        x11.XCloseDisplay(display)


def close_fable_players(processes, states):
    pending = []
    for process, state in zip(processes, states):
        if process.poll() is not None or read_wine_exit(state) is not None:
            continue
        try:
            env = nested_x_environment(state)
            if env is None:
                continue
            result = subprocess.run([sys.executable, __file__, '_close-fable-window'],
                                    env=env, timeout=3, stderr=subprocess.DEVNULL)
            if result.returncode == 0:
                pending.append((process, state))
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and any(
            process.poll() is None and read_wine_exit(state) is None for process, state in pending):
        time.sleep(.1)


class StoryStartup:
    TIMEOUT = 60

    def __init__(self, states, now):
        self.pending = dict.fromkeys(range(len(states)), now + self.TIMEOUT)
        self.visible = set()
        self.revealed = set()
        self.retried = set()

    def check(self, states, now):
        missing = []
        for index in list(self.pending):
            visible = story_window(states[index])
            if visible:
                self.visible.add(index)
                del self.pending[index]
                print(tr('Story Co-op {p0} : fenêtre du jeu visible.', p0=states[index].parent.name.upper()), flush=True)
            elif visible is False:
                missing.append(index)
        for index, deadline in list(self.pending.items()):
            if now < deadline:
                continue
            name = states[index].parent.name.upper()
            if index in missing and self.visible:
                if index not in self.revealed and story_window(states[index], reveal=True):
                    self.revealed.add(index)
                    self.pending[index] = now + 4
                    print(tr('Story Co-op {p0} : tentative de réaffichage de la fenêtre du jeu.', p0=name), flush=True)
                    continue
                if index not in self.retried:
                    print(tr('Story Co-op {p0} : fenêtre du jeu absente, relance de ce joueur.', p0=name), flush=True)
                    return index
            del self.pending[index]
            print(tr('Story Co-op {p0} : fenêtre du jeu non confirmée après {p1} s.',
                     p0=name, p1=self.TIMEOUT), flush=True)
        return None

    def restarted(self, index, now):
        self.retried.add(index)
        self.revealed.discard(index)
        self.pending[index] = now + self.TIMEOUT


def clear_player_state(state):
    for suffix in ('.json', '.umu-ready', '.stop', '.display', '.launch', '.runner', '.native', '.dl-fit'):
        state.with_suffix(suffix).unlink(missing_ok=True)


def mount_overlay(target, area, shared=None):
    upper, work, view = (area / name for name in ("upper", "work", "view"))
    for path in (upper, work, view):
        path.mkdir(parents=True, exist_ok=True)
    lower = str(target)
    if shared is not None and shared.is_dir():
        from partydeck_bottles import regular_directory, _safe_path
        regular_directory(shared)
        _safe_path(shared)
        subprocess.run(["mount", "--bind", str(shared), str(shared)], check=True)
        subprocess.run(["mount", "-o", "remount,bind,ro", str(shared)], check=True)
        lower = f"{shared}:{lower}"
    options = f"lowerdir={lower},upperdir={upper},workdir={work},redirect_dir=on"
    subprocess.run(["mount", "-t", "overlay", "-o", options, "overlay", str(view)], check=True)
    subprocess.run(["mount", "--bind", str(view), str(target)], check=True)


def mount_umu_home(home, area):
    from partydeck_umu import installed_steam_runtimes, STEAM_RUNTIME_HOME
    from partydeck_bottles import regular_directory, _safe_path
    shared = installed_steam_runtimes(home)
    if shared:
        cache = area / 'runtime-cache'
        source, upper, work = (regular_directory(cache / name)
                               for name in ('source', 'upper', 'work'))
        for path in (source, upper, work):
            _safe_path(path)
        # Pin the host runtime before the per-player overlay covers UMU home.
        subprocess.run(['mount', '--bind', str(home / STEAM_RUNTIME_HOME), str(source)], check=True)
        subprocess.run(['mount', '-o', 'remount,bind,ro', str(source)], check=True)
    mount_overlay(home, area, shared=area / 'shared')
    if shared:
        destination = regular_directory(home / STEAM_RUNTIME_HOME)
        lower = str(source)
        fallback = area / 'shared' / STEAM_RUNTIME_HOME
        if fallback.is_dir():
            _safe_path(regular_directory(fallback))
            lower = f'{fallback}:{lower}'
        options = f'lowerdir={lower},upperdir={upper},workdir={work},redirect_dir=on'
        subprocess.run(['mount', '-t', 'overlay', '-o', options, 'overlay', str(destination)], check=True)
    return shared


def run_wine(original, target, player, saves=None):
    # Gamescope's SDL backend can stay alive after its primary Wine child exits.
    # Report native completion independently of the compositor's lifetime/code.
    status = 1
    try:
        from partydeck_bo2 import PUBLISH_DISPLAY
        if os.environ.get(PUBLISH_DISPLAY) == '1':
            from partydeck_bo2 import automatic_path
            from partydeck_profiles import atomic_write
            token = os.environ['PARTYDECK_SESSION_TOKEN']
            display = {key: os.environ[key] for key in ('DISPLAY', 'XAUTHORITY') if key in os.environ}
            atomic_write(automatic_path(player, token, 'display'), json.dumps(display))
        status = _run_wine(original,target,player,saves)
        return status
    finally:
        state = os.environ.get('PARTYDECK_EXIT_STATE')
        if state:
            from partydeck_profiles import atomic_write
            path = Path(state)
            if path.parent.resolve() != player.resolve() or not re.fullmatch(r'session-[0-9a-f]{32}\.json',path.name):
                raise ValueError(tr('État de fin Wine hors du dossier privé du joueur.'))
            atomic_write(path,json.dumps(dict(version=1,wine_exit=status)))


def _run_wine(original, target, player, saves=None):
    goldberg_result=None
    nfs_result=None
    windows_views=[]
    if saves is not None:
        from partydeck_bottles import location, mount_windows
        windows_views=mount_windows(player)
    hkmultiplayer_result=None
    if original.suffix.lower() != ".wsquashfs":
        mount_overlay(target, (location(player) if saves is not None else player) / "content")
    shared_runtimes = ()
    if UMU_HOME.is_dir():
        area = player / "umu"
        shared_runtimes = mount_umu_home(UMU_HOME, area)
        for name in UMU_PRIVATE:
            private = player / "umu-private" / name
            private.mkdir(parents=True, exist_ok=True)
            destination = UMU_HOME / name
            destination.mkdir(parents=True, exist_ok=True)
            subprocess.run(["mount", "--bind", str(private), str(destination)], check=True)
    if saves is not None:
        from partydeck_profiles import install_party_runner_hook
        install_party_runner_hook(original, player, track_runner=os.environ.get('PARTYDECK_TRACK_RUNNER') == '1',
                                  mono_cache=player.parents[2]/'mono-cache',
                                  forced_runner=os.environ.get(fh2.RUNNER))
        from partydeck_mangohud import install_hook as install_mangohud
        install_mangohud(original,player)
        from partydeck_story_coop import install_hook as install_story_coop
        install_story_coop(Path(__file__).resolve().parent, original, player)
        from partydeck_borderlands2 import install_hook as install_bl2
        install_bl2(Path(__file__).resolve().parent, original, player)
        from partydeck_sm64coopdx import install_hook as install_sm64
        install_sm64(Path(__file__).resolve().parent, original, player)
        from partydeck_l4d2 import install_hook as install_l4d2, finish_launch as finish_l4d2
        goldberg_result=install_l4d2(Path(__file__).resolve().parent, original, player)
        from partydeck_nfsmw import install_hook as install_nfs, finish_launch as finish_nfs
        nfs_result=install_nfs(Path(__file__).resolve().parent,original,player)
        from partydeck_hkmultiplayer import install_hook as install_multi, finish_launch as finish_multi
        hkmultiplayer_result=install_multi(Path(__file__).resolve().parent,original,player)
        from partydeck_bo2 import install_hook as install_bo2
        install_bo2(Path(__file__).resolve().parent, original, player)
        from partydeck_d2rloader import install_hook as install_d2r
        install_d2r(Path(__file__).resolve().parent, original, player)
        from partydeck_celestenet import install_hook as install_celestenet
        install_celestenet(Path(__file__).resolve().parent,player)
        if os.environ.get('PARTYDECK_DST') == '1':
            from partydeck_dst import install_hook as install_dst
            install_dst(Path(__file__).resolve().parent, player, original)
        from partydeck_autoconnect import install_hook as install_autoconnect
        install_autoconnect(Path(__file__).resolve().parent, original, player)
        if fable3.VSYNC in os.environ:
            fable3.install_hook(Path(__file__).resolve().parent, original, player,
                                location(player) / "prefixes", saves / "windows")
    # All UMU distributions receive cheap COW views: native Wine resolves the
    # selected runner itself, including per-ROM and filename overrides.
    from partydeck_umu import runner_views,pressure_vessel_environment
    from partydeck_controls import Confirmation
    confirm=False
    naming_game='nfsmw'
    if saves is not None:
        from partydeck_profiles import profile_path,read_profile
        base=Path(__file__).resolve().parent
        if profile_path(base,original).exists():
            profile=read_profile(base,original)
            if profile.get('adapter') == bo3.ADAPTER:
                bo3.install_hook(base, player, original)
            if profile.get('adapter') == dying.ADAPTER:
                dying.install_hook(base, player, profile[dying.ADAPTER], original)
            if profile.get('adapter') == fh2.ADAPTER:
                fh2.install_hook(base, player, original, profile)
            if profile.get('adapter') == element.ADAPTER:
                element.install_hook(base, player)
            if profile.get('adapter') == NFSU2:
                naming_game='nfsu2'
                confirm=profile[naming_game]['controller_enter']
            elif profile.get('adapter') == 'nfsmw-lan':
                confirm=profile[naming_game]['controller_enter']
    try:
        with (runner_views(player, shared_runtimes=shared_runtimes) as views,
              Confirmation(confirm, player=player.name, game=naming_game)):
            if windows_views:
                from partydeck_bottles import adapt_prefix_isolation
                adapt_prefix_isolation(views,windows_views)
            exports=[*views,*windows_views]
            environment={'env':pressure_vessel_environment(exports)} if exports else {}
            if os.environ.get('PARTYDECK_DST') == '1' and player.name != 'j1':
                from partydeck_dst import readiness_dir
                ready = readiness_dir(player, os.environ.get('PARTYDECK_SESSION_TOKEN'))
                environment['env'] = pressure_vessel_environment(
                    [ready], environment.get('env'), writable=False)
            if os.environ.get('PARTYDECK_D2R') == 'automatic' and player.name != 'j1':
                from partydeck_d2rloader import readiness_dir
                ready = readiness_dir(player, os.environ['PARTYDECK_SESSION_TOKEN'])
                environment['env'] = pressure_vessel_environment([ready], environment.get('env'), writable=False)
            if naming_game == 'nfsu2' and NFSU2_HOST_STATUS.is_dir():
                environment['env'] = pressure_vessel_environment(
                    [NFSU2_HOST_STATUS], environment.get('env'), writable=False)
            status = run_native_wine(original, environment, watch_umu=bool(views) or
                                     os.environ.get('PARTYDECK_TRACK_RUNNER') == '1')
            if goldberg_result is not None:
                status=finish_l4d2(goldberg_result,status)
            if nfs_result is not None:
                status=finish_nfs(nfs_result,status)
            if hkmultiplayer_result is not None:
                status=finish_multi(hkmultiplayer_result,status)
    finally:
        if goldberg_result is not None:
            goldberg_result.unlink(missing_ok=True)
        if nfs_result is not None:
            nfs_result.unlink(missing_ok=True)
        if hkmultiplayer_result is not None:
            hkmultiplayer_result.unlink(missing_ok=True)
    print(f"{player.name.upper()} batocera-wine : code {status}", flush=True)
    return 128 - status if status < 0 else status


def run_native_wine(original, options, watch_umu=False):
    command = ["batocera-wine", "windows", "play", str(original)]
    state_path = os.environ.get('PARTYDECK_EXIT_STATE')
    if not watch_umu or not state_path:
        return subprocess.run(command, **options).returncode

    state = Path(state_path)
    ready, request = state.with_suffix('.umu-ready'), state.with_suffix('.stop')
    with subprocess.Popen(command, **options) as wine:
        try:
            stop_command = None
            while True:
                try:
                    return wine.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
                if stop_command is None:
                    stop_command = umu_stop_command()
                    command_env = None
                    if stop_command is None:
                        native = native_stop_command(state, options.get('env', os.environ))
                        if native is not None:
                            stop_command, command_env = native
                    if stop_command is not None:
                        ready.touch()
                if stop_command is not None and request.exists():
                    try:
                        subprocess.run(stop_command, env=command_env, check=True, timeout=12)
                    except (OSError, subprocess.SubprocessError) as error:
                        ready.unlink(missing_ok=True)
                        print(f"UMU stop: {error}", flush=True)
                    return wine.wait()
        finally:
            ready.unlink(missing_ok=True)


def umu_stop_command():
    # These state files and PIDs are visible only within the player's sandbox.
    # The runner validates the owner token before asking its wineserver to stop.
    for state in UMU_SESSION_STATE.glob('session-*.state'):
        try:
            fields = state.read_text().splitlines()
        except (OSError, UnicodeError):
            continue
        if len(fields) < 7 or not fields[5].isdecimal() or not fields[6]:
            continue
        runner = Path(fields[4])
        helper = runner / 'umu-batocera/runtime-prefix.py'
        if runner.is_absolute() and helper.is_file():
            return [sys.executable, str(helper), 'stop-hotkey', '--state-file', str(state),
                    '--pid', fields[5], '--owner-token', fields[6]]
    return None


def native_stop_command(state, environment):
    if os.environ.get('PARTYDECK_TRACK_RUNNER') != '1':
        return None
    try:
        server, prefix, libraries = state.with_suffix('.native').read_text().splitlines()
    except (OSError, ValueError):
        return None
    binary = Path(server)
    if (binary.name != 'wineserver' or not binary.is_file() or not binary.is_absolute()
            or not Path(prefix).is_absolute() or not Path(prefix).is_dir()):
        return None
    return [server, '-k'], dict(environment, WINEPREFIX=prefix, LD_LIBRARY_PATH=libraries)


def run_compositor(command):
    # ES can pass both a low soft limit and a low hard limit to its ports.
    # Raise them in this child before Gamescope opens Vulkan/Wayland descriptors.
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    desired = 65536
    current, maximum = soft, hard
    if hard != resource.RLIM_INFINITY and hard < desired:
        try:
            desired = min(desired, int(Path('/proc/sys/fs/nr_open').read_text()))
        except (OSError, ValueError):
            pass
        if hard < desired:
            try:
                resource.setrlimit(resource.RLIMIT_NOFILE, (desired, desired))
                current = maximum = desired
            except (OSError, ValueError) as error:
                print(tr('Gamescope : plafond de fichiers limité à {p0} ({p1}).', p0=hard, p1=error),
                      flush=True)
    target = desired if maximum == resource.RLIM_INFINITY else min(desired, maximum)
    if current != resource.RLIM_INFINITY and current < target:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, maximum))
        except (OSError, ValueError) as error:
            print(tr('Gamescope : relèvement de la limite de fichiers impossible : {p0}',p0=error),flush=True)
    os.execv(command[0], command)


def gamescope_cursor_environment(app, environment):
    shim = Path(__file__).resolve().parent / 'plugins' / 'GamescopeCursorRelease' / 'cursor-release.so'
    if not shim.is_file():
        return environment
    # wlroots exposes an unstable C ABI. Limit the shim to the tested binaries.
    expected = {
        'shared/bin/gamescope-kbm': '3169e9b0187b98a47613e37252d20a9814abbe1f17bb37aea791d44c482967fe',
        'lib/libwlroots-0.20.so': '0a89bdd24ced7628fbd75d2dbbfed269c1363e169ddfe25c19bb94cb40c3a628',
    }
    try:
        for path, digest in expected.items():
            with (app / path).open('rb') as binary:
                if hashlib.file_digest(binary, 'sha256').hexdigest() != digest:
                    return environment
    except OSError:
        return environment
    preloads = environment.get('LD_PRELOAD', '') if environment.get('SHARUN_ALLOW_LD_PRELOAD') == '1' else ''
    return dict(environment, SHARUN_ALLOW_LD_PRELOAD='1', LD_PRELOAD=':'.join(filter(None, (str(shim), preloads))))


def compositor_ready(process, state, log):
    display = state.with_suffix('.display')
    name = state.parent.name.upper()
    deadline = time.monotonic() + 120
    while not display.is_file():
        if process.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError(tr('{p0} : écran Gamescope indisponible. Journal {p1}.', p0=name, p1=log))
        time.sleep(.1)
    # While Wine is still stopped, a normal compositor may recreate the
    # swapchain a few times when its window appears. Sustained recreation,
    # as seen on NVIDIA/Xorg, makes it impossible to display the game.
    with log.open('rb') as stream:
        stream.seek(0, os.SEEK_END)
        time.sleep(2)
        if process.poll() is not None:
            raise RuntimeError(tr('{p0} : écran Gamescope indisponible. Journal {p1}.', p0=name, p1=log))
        return not swapchain_loop(stream)


def swapchain_loop(stream):
    return stream.read(64 * 1024).count(b'Creating Gamescope nested swapchain') >= 16


class GamescopeStartup:
    INTERVAL = 2
    TIMEOUT = 24

    def __init__(self, state, now):
        self.log = state.parent / 'logs' / 'gamescope.log'
        self.next_check = now + self.INTERVAL
        self.deadline = now + self.TIMEOUT
        self.previous_loop = False
        try:
            self.offset = self.log.stat().st_size
        except OSError:
            self.offset = 0
            self.deadline = now

    def stuck(self, now):
        if now < self.next_check:
            return False
        self.next_check = now + self.INTERVAL
        try:
            with self.log.open('rb') as stream:
                stream.seek(self.offset)
                looping = swapchain_loop(stream)
                self.offset = stream.tell()
        except OSError:
            self.deadline = now
            return False
        stuck = looping and self.previous_loop
        self.previous_loop = looping
        return stuck


def start_compositor(command, environment, output, check_state):
    options = dict(stdout=output, stderr=subprocess.STDOUT) if output is not None else {}
    for attempt in range(2):
        process = subprocess.Popen(command, env=environment, start_new_session=True,
                                   stdin=subprocess.DEVNULL, **options)
        if check_state is None:
            return process
        ready = False
        log = Path(output.name)
        name = check_state.parent.name.upper()
        try:
            ready = compositor_ready(process, check_state, log)
            if ready:
                return process
        finally:
            if not ready:
                stop_players([process])
                check_state.with_suffix('.display').unlink(missing_ok=True)
        if attempt == 0:
            print(tr('{p0} : Gamescope recrée son affichage en boucle. Relance avant Wine.',
                     p0=name), flush=True)
    raise RuntimeError(tr('{p0} : affichage Gamescope toujours en boucle. Journal {p1}.', p0=name, p1=log))


def start_player(app, player, original, target, devices, rectangle, window_class,
                 shared_keyboard_mouse=True, saves=None, exit_state=None,network=None,network_index=0,
                 session_token=None,player_count=1,l4d2_launch=None,celestenet=False,celeste_options=None,
                 track_runner=False, casc_blocks=None, dst=False, split=None, story_coop=None, bo2_settings=None,
                 d2r=False, d2r_ready=None, d2r_ultrawide=False, nfsu2_ready=None, nfsu2_ports=None,
                 screen_count=None, audio_state=None,
                 virtual_input=False, join_terminal=None, mw_mode=None, fh2_runner=None, bo3_guest=None,
                 bo3_directory_port=None):
    screen_count = player_count if screen_count is None else screen_count
    # Orientation describes the tiles on this monitor, not the other PC.
    if screen_count == 1:
        split = None
    _, _, width, height = rectangle
    bo2_resolution = None
    bo2_desktop = None
    bo2_publish_display = False
    adapter = None
    profile = None
    split_fov = 0
    from partydeck_bo2 import (BO1, T5_REMOTE_JOIN, PROFILE_KEYS as BLACK_OPS_PROFILES,
                               PUBLISH_DISPLAY, DESKTOP_MODE, SESSION_MODE, PLUTONIUM_MODES,
                               T5_FOV_OVERRIDE, T6_FOV_OVERRIDE, custom_lobby_enabled, desktop_size, render_size)
    from partydeck_d2rloader import ADAPTER as D2R, ultrawide_mode, validate as d2r_options, screen_options
    from partydeck_nfsmw import TOGETHER_HOST
    d2r_display = None
    args = [str(app / "AppRun"), "gamescope-kbm", "--backend=sdl", "--borderless",
            "-W", str(width), "-H", str(height)]
    d2r_horizontal = screen_count == 2 and split == 'horizontal'
    wide_mode = ultrawide_mode(width, height) if d2r_ultrawide and d2r_horizontal else None
    if wide_mode:
        args.extend(['-w', str(wide_mode[0]), '-h', str(wide_mode[1]), '-S', 'fit'])
    if saves is not None:
        from partydeck_profiles import profile_path, read_profile
        base = Path(__file__).resolve().parent
        if profile_path(base,original).exists():
            profile = lan.settings(read_profile(base,original))
            adapter = profile.get('adapter')
            if adapter in BLACK_OPS_PROFILES:
                bo2_settings = bo2_settings if bo2_settings is not None else profile[BLACK_OPS_PROFILES[adapter]]
                settings = bo2_settings
                bo2_publish_display = (
                    settings['mode'] in PLUTONIUM_MODES
                    and ((network is not None and settings['automatic_join'])
                         or (player.name == 'j1' and custom_lobby_enabled(settings)))
                )
                render = 'standard'
                if screen_count == 2 and split == 'horizontal' and settings['mode'] in PLUTONIUM_MODES:
                    render = settings['horizontal_render']
                if screen_count == 2 and split in ('horizontal', 'vertical'):
                    if adapter == BO1 or settings['mode'] in PLUTONIUM_MODES:
                        split_fov = settings.get(f'{split}_fov', 0)
                    native_vertical = (settings['vertical_native'] if adapter == BO1
                                       else settings['mode'] in PLUTONIUM_MODES)
                    if split == 'vertical' and native_vertical:
                        render = 'native'
                render_width, render_height = render_size(width, height, horizontal_render=render)
                desktop_width, desktop_height = desktop_size(render_width, render_height)
                args.extend(['-w', str(desktop_width), '-h', str(desktop_height)])
                bo2_resolution = f'{render_width}x{render_height}'
                bo2_desktop = f'{desktop_width}x{desktop_height}'
            elif adapter == D2R:
                d2r_display = screen_options(d2r_options(profile.get(D2R)), screen_count, split == 'horizontal')
                narrow_vertical_tile = screen_count == 2 and split == 'vertical' and width * 9 < height * 16
                small_grid_tile = screen_count > 2 and (width < 1280 or height < 720)
                if narrow_vertical_tile or small_grid_tile:
                    # Let Diablo II lay out its menus and HUD in 16:9 before Gamescope fits the frame.
                    args.extend(['-w', '1280', '-h', '720', '-S', 'fit'])
            elif adapter == fh2.ADAPTER:
                display = fh2.split_display(width, height, screen_count, profile[fh2.ADAPTER]['render_resolution'])
                if display:
                    args.extend(['-w', str(display[0]), '-h', str(display[1]), '-S', 'fit'])
            elif adapter == dying.ADAPTER and screen_count > 1:
                args.extend(['-w', str(width), '-h', str(height), '-S', 'fit'])
            elif adapter in (BL2,GOTY,fable3.ADAPTER,element.ADAPTER,'l4d2-goldberg','nfsmw-lan',NFSU2,'hollowknight-hkmultiplayer'):
                args.extend(['-w',str(width),'-h',str(height)])
                if adapter == 'l4d2-goldberg':
                    args.extend(['-S', 'fit'])
    kb_mouse = [str(d.node) for d in devices if d.category in {KEYBOARDS, MICE}]
    dst_display = None
    if dst and (profile or {}).get('dst', {}).get('fullscreen', True):
        dst_display = dst_split_display(width, height, split, screen_count, bool(kb_mouse))
    nfs_split = adapter in ('nfsmw-lan', NFSU2) and screen_count == 2
    if dst_display:
        game_width, game_height = dst_display
        args.extend(['-w', str(game_width), '-h', str(game_height), '-S', 'fit'])
    elif dst or story_coop:
        args.extend(['-w', str(width), '-h', str(height)])
    elif nfs_split:
        # Fit the first game window inside this player's tile before Wine starts.
        args.extend(['-S', 'fit'])
    if dst_display or nfs_split or (adapter == fh2.ADAPTER and screen_count > 1):
        try:
            help_log = Path(__file__).resolve().parent/'logs'/'gamescope-help.log'
            if '--force-windows-fullscreen' in help_log.read_text(errors='replace'):
                args.append('--force-windows-fullscreen')
        except OSError:
            pass
    link = network.link if network and (profile or {}).get('play_mode') == 'lan' else None
    fullscreen_lan = bool(link) and screen_count == 1
    if celestenet and not fullscreen_lan:
        from partydeck_celestenet import viewport_variant
        if viewport_variant(width, height):
            # The game's XWayland display must match the output as well.
            args.extend(['-w', str(width), '-h', str(height)])
    element_pad = adapter == element.ADAPTER and not kb_mouse
    relative = wayland_mouse_capture(len(link.slots) if link else player_count)
    # A raw grab of one pair misses Sunshine events on other nodes. Keep
    # the desktop path on Xorg and with a single local player as well.
    streamed = any(d.streamed for d in devices)
    sdl_player = streamed or (relative and bool(kb_mouse) and adapter != element.ADAPTER)
    if not sdl_player and (kb_mouse or not (shared_keyboard_mouse or virtual_input)):
        args.extend(["--backend-disable-keyboard", "--backend-disable-mouse"])
    elif element_pad:
        # Allow text entry in the selected window without moving its private pointer.
        args.append("--backend-disable-mouse")
    if streamed:
        args.append("--force-grab-cursor")
        print(f"PartyDeck input {player.name.upper()}: Sunshine/Moonlight (SDL)", flush=True)
    elif relative and not element_pad and (kb_mouse or shared_keyboard_mouse):
        # Under labwc the outer SDL windows are Xwayland clients. In absolute
        # mode even an unfocused window forwards desktop motion as a touch.
        # Relative mode confines the focused window and forwards only deltas.
        args.append("--force-grab-cursor")
        route = "dedicated SDL keyboard/mouse" if sdl_player else (
            "libinput " + ",".join(kb_mouse) if kb_mouse else "focused SDL")
        print(f"PartyDeck Wayland mouse {player.name.upper()}: relative requested ({route})", flush=True)
    elif kb_mouse:
        print(f"PartyDeck input {player.name.upper()}: libinput {','.join(kb_mouse)}", flush=True)
    helper = str(Path(__file__).resolve())
    sandbox = []
    if adapter == fh2.ADAPTER:
        network_index = fh2.network_seat(profile, network, network_index)
        sandbox.extend(fh2.sandbox(profile, network, network_index, fh2_runner))
    if adapter == element.ADAPTER:
        # Use the seat assignment before Pad2Key creates its own keyboard and
        # mouse. A shared keyboard for chat does not replace a player's pad.
        icons = element_pad and profile[element.ADAPTER]['controller_icons']
        sandbox.extend(['--setenv', element.PAD_HUD, '1' if icons else '0'])
        if player_count > 1 and player.name != 'j1':
            mute = profile[element.ADAPTER]['music_j1_only']
            sandbox.extend(['--setenv', element.MUTE_MUSIC, '1' if mute else '0'])
        if screen_count == 2 and split == 'horizontal':
            scale = profile[element.ADAPTER]['horizontal_hud_scale']
            sandbox.extend(['--setenv', element.HORIZONTAL_HUD, str(scale)])
    if adapter == fable3.ADAPTER:
        split_window = screen_count == 2 and split in ('horizontal', 'vertical')
        sandbox.extend(['--setenv', fable3.SPLIT_WINDOW, '1' if split_window else '0'])
        if split_window:
            # Fable recreates its window on Apply. Fit each new surface instead
            # of sending it a second, conflicting X11 resize request.
            args.extend(['-S', 'fit'])
        if split_window and split == 'horizontal':
            # Preserve the wide aspect on Apply but allow other modes with it.
            modes = f'd3d9.forceAspectRatio = {width}:{height}'
            config = os.environ.get('DXVK_CONFIG', '')
            sandbox.extend(['--setenv', 'DXVK_CONFIG', ';'.join(filter(None, (config, modes)))])
        sandbox.extend(['--setenv', fable3.VSYNC, '1' if profile[fable3.ADAPTER]['vsync'] else '0'])
        sandbox.extend(['--setenv', fable3.SKIP_INTRO, '1' if profile[fable3.ADAPTER]['skip_intro'] else '0'])
        settings = profile[fable3.ADAPTER]
        sandbox.extend(['--setenv', fable3.LANGUAGE, settings['language']])
        for key in fable3.DISPLAY_OPTIONS:
            value = settings[key]
            if fullscreen_lan:
                value = 0 if key == 'fov' else 100
            elif key == 'fov' and value == -1:
                value = {'vertical': 80, 'horizontal': 50}[split] if split_window else 0
            elif key == 'text_scale' and value == 0:
                value = 125 if split_window else 100
            sandbox.extend(['--setenv', 'PARTYDECK_FABLE3_' + key.upper(), str(value)])
    if dst and player.name != 'j1':
        from partydeck_dst import readiness_dir
        ready = str(readiness_dir(player, session_token))
        sandbox.extend(['--ro-bind', ready, ready])
    if d2r_ready is not None and player.name != 'j1':
        sandbox.extend(['--ro-bind', str(d2r_ready), str(d2r_ready)])
    if bo3_guest is not None and adapter == bo3.ADAPTER and profile.get('play_mode') == 'online':
        from partydeck_bo3_online import GUEST_FILE
        sandbox.extend(['--ro-bind', str(bo3_guest), str(GUEST_FILE)])
    if network is not None:
        sandbox.extend(['--setenv','PARTYDECK_PRIVATE_LAN_IP',network.address(network_index)])
        if adapter == dying.ADAPTER:
            settings = profile[dying.ADAPTER]
            sandbox.extend(['--setenv', dying.HOST_ENV, str(settings['host_player'])])
            if dying.auto_join_enabled(settings, network.count):
                sandbox.extend(['--setenv', dying.JOIN_ENV, '1'])
        if adapter == element.ADAPTER:
            peers = ','.join(network.address(i) for i in range(network.count) if i != network_index)
            sandbox.extend(['--setenv', element.PEERS, peers])
        if adapter == 'nfsmw-lan' and mw_mode == 'together' and player_count > 1:
            sandbox.extend(['--setenv', TOGETHER_HOST, network.address(0)])
        if adapter == fable3.ADAPTER:
            sandbox.extend(['--setenv', fable3.PEER, network.address(1 - network_index)])
            if player.name == 'j2' and profile[fable3.ADAPTER]['music_j1_only']:
                sandbox.extend(['--setenv', fable3.MUTE_MUSIC, '1'])
            # Both adapters use j1 for the host role and j2 for the guest role.
            # The physical slot still selects the save, controller and music.
            host_slot = profile[fable3.ADAPTER]['host_player']
            is_host = player.name == f'j{host_slot}'
            role = 'j1' if is_host else 'j2'
            if audio_state is not None:
                for name in ('movie', 'guild'):
                    sandbox.extend(['--bind' if is_host else '--ro-bind',
                                    str(Path(audio_state) / name), str(player / f'fable3-{name}.state')])
                sandbox.extend(['--setenv', fable3.MOVIE_ROLE, role])
            if not link and not is_host and profile[fable3.ADAPTER]['nearby_voice']:
                sandbox.extend(['--setenv', fable3.NEARBY_VOICE, '1'])
            if profile[fable3.ADAPTER]['auto_join']:
                sandbox.extend(['--setenv', fable3.AUTOJOIN, role])
        if adapter == NFSU2:
            if nfsu2_ready is not None and network_index != 0:
                sandbox.extend(['--ro-bind', str(nfsu2_ready), str(NFSU2_HOST_STATUS)])
            # Slot order puts J1 first for every guest.
            peers = ','.join(network.address(i) for i in range(network.count) if i != network_index)
            sandbox.extend(['--setenv', NFSU2_LOBBY_PEERS, peers])
            if nfsu2_ports is not None:
                sandbox.extend(['--setenv', NFSU2_LAN_PORTS, ','.join(map(str, nfsu2_ports))])
        elif adapter == GOTY and profile[GOTY]['private_matchmaking']:
            from partydeck_goty_lobby import HOST, PEERS
            peers = ','.join(network.address(i) for i in range(network.count) if i != network_index)
            sandbox.extend(['--setenv', HOST, network.address(profile[GOTY]['host_player'] - 1), '--setenv', PEERS, peers])
    # SDL writes this identifier to the outer X11 window's WM_CLASS. The
    # AppImage's launcher PID and the game's title can both differ.
    environment = {**os.environ, "SDL_VIDEODRIVER": "x11",
                                       "SDL_VIDEO_X11_WMCLASS": window_class,
                                       "PARTYDECK_PLAYER_WIDTH": str(width),
                                       "PARTYDECK_PLAYER_HEIGHT": str(height)}
    environment.pop(fh2.RUNNER, None)
    environment.pop(fh2.RELAY, None)
    environment.pop('PARTYDECK_PRIVATE_LAN_IP',None)
    environment.pop('PARTYDECK_TWO_PC', None)
    environment.pop(bo3.JOIN_ENV, None)
    environment.pop(bo3.PAIR_ENV, None)
    environment.pop('PARTYDECK_BO3_DIRECTORY_PORT', None)
    if bo3_directory_port is not None and adapter == bo3.ADAPTER and profile.get('play_mode') == 'online':
        environment['PARTYDECK_BO3_DIRECTORY_PORT'] = str(bo3_directory_port)
    if link:
        environment['PARTYDECK_TWO_PC'] = '1'
        if adapter == bo3.ADAPTER:
            environment[bo3.JOIN_ENV] = 'host' if link.host else '1'
            # BO3 always runs in a single window per PC. Count the paired pads.
            if 1 <= len(link.slots) <= 2:
                environment[bo3.PAIR_ENV] = '1'
    environment.pop(dying.HOST_ENV, None)
    environment.pop(dying.JOIN_ENV, None)
    environment.pop(element.PEERS, None)
    environment.pop(element.PAD_HUD, None)
    environment.pop(element.HORIZONTAL_HUD, None)
    environment.pop(element.MUTE_MUSIC, None)
    if element_pad:
        environment['gamescope_cursor_composite'] = '2'
        # Gamescope builds its keyboard group before Wine starts. Keep
        # character and physical shortcuts aligned in this pad window only.
        environment.update(element.PAD_XKB)
    environment.pop(TOGETHER_HOST, None)
    environment.pop(NFSU2_LOBBY_PEERS, None)
    environment.pop(NFSU2_LAN_PORTS, None)
    environment.pop(fable3.MUTE_MUSIC, None)
    environment.pop(fable3.MOVIE_ROLE, None)
    environment.pop(fable3.NEARBY_VOICE, None)
    environment.pop(fable3.AUTOJOIN, None)
    environment.pop(fable3.PEER, None)
    environment.pop(fable3.VSYNC, None)
    environment.pop(fable3.LANGUAGE, None)
    environment.pop(fable3.SKIP_INTRO, None)
    environment.pop('PARTYDECK_BO2_RESOLUTION', None)
    environment.pop(DESKTOP_MODE, None)
    environment.pop(T5_FOV_OVERRIDE, None)
    environment.pop(T6_FOV_OVERRIDE, None)
    if split_fov:
        environment[T5_FOV_OVERRIDE if adapter == BO1 else T6_FOV_OVERRIDE] = str(split_fov)
    environment.pop(PUBLISH_DISPLAY, None)
    environment.pop(T5_REMOTE_JOIN, None)
    environment.pop(SESSION_MODE, None)
    if bo2_publish_display:
        environment[PUBLISH_DISPLAY] = '1'
        if link and not link.host and bo2_settings['mode'] == 't5sp':
            environment[T5_REMOTE_JOIN] = 'terminal' if join_terminal is not None else 'startup'
    environment.pop('PARTYDECK_BO2_ZM_OPEN_LOBBY', None)
    if bo2_resolution is not None:
        if player.name == 'j1' and bo2_settings['mode'] == 'plutonium-zm' and custom_lobby_enabled(bo2_settings):
            environment['PARTYDECK_BO2_ZM_OPEN_LOBBY'] = '1'
        environment[SESSION_MODE] = bo2_settings['mode']
        environment['PARTYDECK_BO2_RESOLUTION'] = bo2_resolution
        environment[DESKTOP_MODE] = bo2_desktop
    environment.pop('PARTYDECK_SESSION_TOKEN',None)
    environment['PARTYDECK_SESSION_PLAYERS']=str(player_count)
    environment['PARTYDECK_SCREEN_PLAYERS'] = str(screen_count)
    environment['PARTYDECK_SESSION_SPLIT'] = split or ''
    if session_token is not None:environment['PARTYDECK_SESSION_TOKEN']=session_token
    environment.pop('PARTYDECK_L4D2_LAUNCH',None)
    if l4d2_launch is not None:environment['PARTYDECK_L4D2_LAUNCH']=json.dumps(l4d2_launch)
    environment.pop('PARTYDECK_CELESTE_OPTIONS', None)
    if celeste_options is not None:
        environment['PARTYDECK_CELESTE_OPTIONS'] = json.dumps(celeste_options)
    environment.pop('PARTYDECK_CELESTENET',None)
    environment.pop('PARTYDECK_DST', None)
    environment.pop(DST_KEYBOARD, None)
    if dst:
        environment['PARTYDECK_DST'] = '1'
        # SDL removes raw devices below. Record the assigned seat first,
        # independently of the player number or the shared menu keyboard.
        if kb_mouse:
            environment[DST_KEYBOARD] = '1'
            if dst_display:
                environment.setdefault('gamescope_cursor_composite', '2')
    for key in ('PARTYDECK_D2R', 'PARTYDECK_D2R_HOST', 'PARTYDECK_D2R_READY', 'PARTYDECK_D2R_ULTRAWIDE',
                'PARTYDECK_D2R_ZOOM', 'PARTYDECK_D2R_HORIZONTAL'):
        environment.pop(key, None)
    if d2r_display is not None:
        # Diablo II moves its controller cursor inside the nested display.
        environment.setdefault('gamescope_cursor_composite', '2')
        if d2r_horizontal:
            environment['PARTYDECK_D2R_HORIZONTAL'] = '1'
    if d2r:
        environment.update(PARTYDECK_D2R='manual', PARTYDECK_D2R_HOST=network.address(0))
        if d2r_display and not fullscreen_lan and d2r_display['fine_zoom']:
            environment['PARTYDECK_D2R_ZOOM'] = str(d2r_display['fine_zoom'])
        if wide_mode:
            environment['PARTYDECK_D2R_ULTRAWIDE'] = '1'
        if d2r_ready is not None:
            environment.update(PARTYDECK_D2R='automatic',
                               PARTYDECK_D2R_READY='Z:' + str(d2r_ready / 'ready').replace('/', '\\'))
    environment.pop('PARTYDECK_D2R_BLOCK_WHEEL', None)
    if casc_blocks:
        environment['PARTYDECK_D2R_BLOCK_WHEEL'] = str(casc_blocks)
    environment.pop('PARTYDECK_STORY_COOP', None)
    environment.pop('PARTYDECK_STORY_LOCAL_SKIN', None)
    if story_coop:
        from partydeck_story_coop import client_host
        host = client_host(int(player.name.removeprefix('j')), linked=bool(link))
        environment.update(PARTYDECK_STORY_COOP=session_token, OOT_SERVER=f'{host}:{story_coop["port"]}')
        if story_coop.get('local_skin'):
            environment['PARTYDECK_STORY_LOCAL_SKIN'] = story_coop['local_skin']
    if celestenet:
        environment['PARTYDECK_CELESTENET']='1'
    environment.pop('PARTYDECK_EXIT_STATE',None)
    environment.pop('PARTYDECK_TRACK_RUNNER',None)
    if track_runner:
        environment['PARTYDECK_TRACK_RUNNER'] = '1'
    if exit_state is not None:
        environment['PARTYDECK_EXIT_STATE'] = str(exit_state)
    # Only the guest bootstrapper gets this seat's private stdin. Gamescope
    # and J1 keep their normal inputs, including the host's lobby controls.
    terminal = join_terminal if bo2_publish_display and player.name != 'j1' else None
    supervise_wine = exit_state is not None and (UMU_HOME.is_dir() or story_coop or terminal is not None)
    log = player / 'logs' / 'gamescope.log'
    if exit_state is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
    compositor_environment = gamescope_cursor_environment(app, environment)
    with ExitStack() as inputs, log.open('wb') if exit_state is not None else nullcontext() as output:
        pad_mode = ''
        if sdl_player:
            # Wine gets keyboard/pointer events on the nested display. Do
            # not expose raw or composite joystick nodes to this player.
            devices = []
        if adapter == dying.ADAPTER and player_count > 1:
            devices, pad_mode = dying_seat(player, devices, inputs, sandbox)
            sandbox.extend(dying.pad.seat_arguments(pad_mode))
        outer_display = os.environ.get("DISPLAY", "")
        wine_command = [*(network.child_prefix(network_index) if network is not None else []),
                        sys.executable, helper, "_sandbox", outer_display,
                        *bubblewrap_command(app), *sandbox_arguments(player, devices, saves=saves), *sandbox,
                        "--", sys.executable, helper, "_wine", str(original), str(target), str(player)]
        if saves is not None:
            wine_command.append(str(saves))
        nested_command = wine_command
        if exit_state is not None:
            nested_command = [sys.executable, helper, "_publish-display", str(exit_state)]
            if not supervise_wine:
                nested_command.extend(wine_command)
        if element_pad:
            # Gamescope tracks the rendered cursor separately from Xwayland.
            # Feed the assigned gamepad through the same route as a physical mouse.
            pad, = (d for d in devices if d.category == GAMEPADS)
            seat = inputs.enter_context(element.controls(
                player, pad.node, profile[element.ADAPTER], width, height))
            kb_mouse = seat.nodes
        if kb_mouse and not sdl_player:
            args.extend(["--libinput-hold-dev=" + ",".join(kb_mouse) + ",", "--grab"])
        args.extend(["--", "/bin/sh", "-c", 'unset LD_LIBRARY_PATH LD_PRELOAD; exec "$@"',
                     "sh", *nested_command])
        process = start_compositor([sys.executable, helper, "_gamescope", *args],
                                   compositor_environment, output, exit_state)
        if element_pad:
            try:
                seat.start()
                process.pad2key = inputs.pop_all()
            except BaseException:
                stop_players([process])
                raise
        elif pad_mode == 'virtual-x360':
            process.virtual_xbox = inputs.pop_all()
        if supervise_wine:
            sandbox_environment = environment.copy()
            sandbox_environment.pop('LD_LIBRARY_PATH', None)
            sandbox_environment.pop('LD_PRELOAD', None)
            try:
                process.wine_sandbox = subprocess.Popen(
                    [sys.executable, helper, "_await-display", str(exit_state), *wine_command],
                    env=sandbox_environment, start_new_session=True,
                    stdin=terminal.slave if terminal is not None else subprocess.DEVNULL)
            except BaseException:
                stop_players([process])
                exit_state.with_suffix('.display').unlink(missing_ok=True)
                raise
        elif exit_state is not None:
            try:
                exit_state.with_suffix('.launch').touch(exist_ok=False)
            except BaseException:
                stop_players([process])
                exit_state.with_suffix('.display').unlink(missing_ok=True)
                raise
    return process


def stop_players(processes, timeout=5, states=(), sync_timeout=120):
    # Every compositor has its own process group. Never use a global process
    # name or wineserver kill: solo games and unrelated sessions must survive.
    for process in processes:
        for key in ('pad2key', 'virtual_xbox'):
            inputs = vars(process).pop(key, None)
            if inputs is not None:
                inputs.close()
    sandboxes = [vars(process).get('wine_sandbox') for process in processes]
    syncing = []
    for process, sandbox, state in zip(processes, sandboxes, states):
        owner = sandbox if sandbox is not None else process
        if owner.poll() is None and state.with_suffix('.umu-ready').exists():
            state.with_suffix('.stop').touch()
            syncing.append((owner, state))
            print(f"Windows Party {state.parent.name.upper()}: graceful Wine stop requested.", flush=True)
    deadline = time.monotonic() + sync_timeout
    while syncing and time.monotonic() < deadline:
        syncing = [(process, state) for process, state in syncing
                   if process.poll() is None and read_wine_exit(state) is None
                   and state.with_suffix('.umu-ready').exists()]
        if syncing:
            time.sleep(.1)
    if syncing:
        print("UMU: prefix synchronization timed out.", flush=True)
    owned = [*processes, *(sandbox for sandbox in sandboxes if sandbox is not None)]
    active = [process for process in owned if process.poll() is None]
    for process in active:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic()+timeout
    for process in owned:
        try:
            process.wait(timeout=max(0,deadline-time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    # Allow descendants the same grace period if their leader exits first.
    # Never signal a group belonging to a leader reaped earlier in the session:
    # its PID could have been recycled by the time the last Xorg player quits.
    groups = {process.pid for process in active}
    while groups and time.monotonic() < deadline:
        for group in list(groups):
            try:
                os.killpg(group,0)
            except ProcessLookupError:
                groups.remove(group)
        if groups:
            time.sleep(min(.05,max(0,deadline-time.monotonic())))
    for group in groups:
        try:
            os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass
    for process in owned:
        process.wait()


class SessionStopped(Exception):
    pass


def handle_exit(signum, _frame):
    raise SessionStopped(signum)


HOTKEY_STATE = (Path('/run/hotkeygen.state'), Path('/run/hotkeygen.context'))
HOTKEY_PID = Path('/var/run/hotkeygen.pid')


def hotkey_context():
    for path in HOTKEY_STATE:
        try:
            state = json.loads(path.read_text())
            context = state.get('context', state)
            if isinstance(context['name'], str) and isinstance(context['keys'], dict):
                return context['name'], context['keys'], state.get('include_common', False)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def process_start_time(pid):
    try:
        return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def hotkey_daemon():
    # Batocera 43 writes the context *before* signalling the PID in this
    # file. A stale PID can also belong to a completely different process.
    try:
        pid = int(HOTKEY_PID.read_text())
        if pid <= 1:
            return None
        started = process_start_time(pid)
        if not started:
            return None
        args = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        if b'--permanent' in args and any(arg.rsplit(b'/', 1)[-1] == b'hotkeygen' for arg in args[:2]):
            return pid, started
    except (OSError, ValueError):
        pass
    return None


def stop_session_from_hotkey(pid, start):
    if start and process_start_time(pid) == start:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    return 0


def set_hotkey_context(binary, context):
    name, keys, common = context
    command = [binary, '--new-context', name, json.dumps(keys)]
    if not common:
        command.append('--disable-common')
    subprocess.run(command, check=True, timeout=5)


def exit_buttons(pad, keys, codes, custom=Path('/userdata/system/configs/hotkeys.keys')):
    """Use the original pad's live exit mapping, even if Wine sees its relay."""
    from evdev import ecodes as e
    keys = set(keys)
    if e.BTN_SOUTH not in keys:
        return None
    if not codes:
        if custom.exists():
            return None
        from partydeck_voice_overlay import bindings
        layout = bindings(pad)
        pair = (layout.get('hotkey') or layout.get('hotkeyenable'), layout.get('start'))
        if not all(item and item.get('type') == 'button' and item.get('code') for item in pair):
            return None
        codes = {int(item['code']) for item in pair}
    return codes if len(codes) == 2 and codes <= keys else None


def watch_exit(pairs, stop, requested):
    # Never query our own uinput device here. EVIOCGKEY can block behind
    # Wine's EVIOCSFF while the relay needs the GIL to answer that request.
    try:
        from evdev import InputDevice, ecodes as e
        from partydeck_reconnect import exit_keys
    except ImportError:
        print('Windows Party · HK+Start fallback · evdev unavailable', flush=True)
        return
    with ExitStack() as stack:
        pads = {}
        for node, relay in pairs:
            try:
                if relay is not None:
                    codes = exit_buttons(relay, relay.keys, relay.exit)
                    if codes:
                        relay.enable_exit(codes, requested)
                    continue
                pad = InputDevice(str(node))
                stack.callback(pad.close)
                keys = pad.capabilities(absinfo=False).get(e.EV_KEY, ())
                codes = exit_buttons(pad, keys, exit_keys(node))
                if codes:
                    pads[node] = pad, codes, codes.isdisjoint(pad.active_keys())
            except (OSError, ValueError, TypeError, ImportError):
                continue
        while pads and not stop.wait(0.025):
            for node, (pad, codes, armed) in list(pads.items()):
                try:
                    down = set(pad.active_keys())
                except OSError:
                    del pads[node]
                    continue
                if not armed:
                    pads[node] = pad, codes, codes.isdisjoint(down)
                elif down == codes:
                    requested.set()
                    return


class SessionHotkey:
    def __init__(self):
        self.binary = shutil.which('hotkeygen')
        self.previous = None
        self.action = None
        self.native = False
        self.monitor = None
        self.pairs = ()
        self.next_check = 0
        self.worker = None
        self.stop = threading.Event()
        self.requested = threading.Event()

    def start(self, voice=None):
        pid = os.getpid()
        stamp = process_start_time(pid)
        if not self.binary or not stamp:
            return
        daemon = hotkey_daemon()
        if not daemon:
            print('Windows Party · hotkeygen unavailable · HK+Start fallback', flush=True)
            return
        self.previous = hotkey_context()
        if self.previous and self.previous[0] == 'windows-party':
            self.previous = None
        _, keys, common = self.previous or ('', {}, True)
        self.action = shlex.join([sys.executable, str(Path(__file__).resolve()),
                                  '_stop-session', str(pid), stamp])
        # A context update reloads all input devices on Batocera 43. Register
        # Voice together with exit, before creating any virtual controllers.
        keys = {**keys, 'exit': self.action}
        options = voice.cfg.get('_overlay') if voice else None
        if options and not keys.get('previous_slot') and not keys.get('KEY_PREVIOUS') and shutil.which('touch'):
            try:
                from partydeck_voice_overlay import available, hotkey_action
                if available():
                    keys['previous_slot'] = hotkey_action(options)
            except (ImportError, OSError, ValueError, KeyError):
                pass
        try:
            set_hotkey_context(self.binary, ('windows-party', keys, common))
        except (OSError, subprocess.SubprocessError) as error:
            print(f'Windows Party hotkey: {error}', flush=True)
            return
        self.native = True
        self.monitor = daemon

    def watch(self, original, players):
        self.pairs = [(src.node, dst.relay) for seat, targets in zip(original, players)
                      for src, dst in zip(seat, targets)
                      if src.category == dst.category == GAMEPADS and not src.streamed
                      and (src.node == dst.node or dst.relay is not None)]
        self.poll()

    def poll(self):
        if self.requested.is_set():
            raise SessionStopped(signal.SIGTERM)
        if self.monitor and time.monotonic() >= self.next_check:
            self.next_check = time.monotonic() + 1
            if hotkey_daemon() != self.monitor:
                self.native = False
                self.monitor = None
        if not self.native and self.pairs and self.worker is None:
            self.worker = threading.Thread(target=watch_exit, name='partydeck-exit', daemon=True,
                                           args=(self.pairs, self.stop, self.requested))
            self.worker.start()

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=1)
        if not self.action or not hotkey_daemon():
            return
        current = hotkey_context()
        if current is None or current[0] != 'windows-party' or current[1].get('exit') != self.action:
            return
        try:
            if self.previous:
                set_hotkey_context(self.binary, self.previous)
            else:
                subprocess.run([self.binary, '--default-context'], check=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as error:
            print(f'Windows Party hotkey restore: {error}', flush=True)


def read_wine_exit(path):
    import json
    try:
        data = json.loads(path.read_text())
        code = data.get('wine_exit') if isinstance(data,dict) and data.get('version')==1 else None
        return code if type(code) is int and 0 <= code <= 255 else None
    except (OSError,ValueError):
        return None


def successful_runner(state, started):
    report = state.with_suffix('.runner')
    if read_wine_exit(state) != 0 or report.is_symlink() or not report.is_file():
        return None
    active = report.read_text().rstrip('\n')
    if Path(active).parent.name.endswith('-UMU'):
        logs = [path for path in (state.parent/'umu-logs').glob('runner-*.log')
                if not path.is_symlink() and path.stat().st_mtime_ns >= started]
        if not logs:
            return None
        last = max(logs, key=lambda path: path.stat().st_mtime_ns)
        if 'wine_persistence_rc=0' not in last.read_text(errors='replace').splitlines():
            return None
    return active


def exit_code(status):
    # Passing -11 to SystemExit used to wrap it to 245 at the shell boundary.
    return 128-status if status < 0 else status


def session_result(processes, states, wayland):
    statuses = [process.poll() for process in processes]
    wine = [read_wine_exit(path) for path in states]
    for index, process in enumerate(processes):
        sandbox = vars(process).get('wine_sandbox')
        if wine[index] is None and sandbox is not None:
            code = sandbox.poll()
            if code is not None:
                wine[index] = exit_code(code)
    finished = [i for i,status in enumerate(statuses) if status is not None or (wayland and wine[i] is not None)]
    failed = any((status is not None and status != 0) or
                 (native is not None and native != 0) for status,native in zip(statuses,wine))
    # A failed Xorg player must not strand ES behind a surviving compositor.
    # Normal Xorg exits still wait for every player, as before.
    if failed:
        finished = [i for i,status in enumerate(statuses) if status is not None or wine[i] is not None]
    if not finished or (not wayland and not failed and len(finished) != len(processes)):
        return None
    results = []
    for index in finished:
        status, native = statuses[index],wine[index]
        print(tr('J{p0} : fin Wine={p1}, Gamescope={p2}.',p0=index+1,p1=native,p2=status),flush=True)
        if native is not None:
            results.append(native)
        if status is not None and status != 0:
            # Only a proven normal Wine exit permits treating this Wayland
            # teardown failure as cleanup. Startup/in-game crashes still fail.
            if wayland and native==0 and status in (-signal.SIGSEGV,139,245):
                print(tr('Wine a terminé normalement ; incident Gamescope à la fermeture ({p0}), non transmis à EmulationStation.',p0=status),flush=True)
            else:
                results.append(exit_code(status))
    return next((code for code in results if code),0)


def run_session(app, base, original, target, count, split, input_mode, party=False):
    # Keep maintenance and the whole process lifetime mutually exclusive.
    with storage_session(base, PARTY_SAVES):
        return _run_session(app, base, original, target, count, split, input_mode, party)


def _run_session(app, base, original, target, count, split, input_mode, party=False):
    with ExitStack() as cleanup:
        try:
            return launch_session(app, base, original, target, count, split, input_mode, party, cleanup)
        except lan.Cancelled:
            return 0


def launch_session(app, base, original, target, count, split, input_mode, party, cleanup):
    for tool in ("batocera-wine", "xdotool", "mount"):
        if not shutil.which(tool):
            raise RuntimeError(f"Commande indisponible : {tool}")
    from partydeck_display import settings as desktop_settings
    desktop=desktop_settings(base)
    keyboard_player = True
    profile=None
    gpu=desktop['gpu']
    if party:
        from partydeck_profiles import profile_path, read_profile
        if profile_path(base, original).exists():
            profile=read_profile(base, original)
            keyboard_player = profile.get("keyboard_player", True)
            if profile.get('play_mode') == 'lan':
                profile = lan.settings(profile)
                count = profile['lan_players']
                if profile.get('adapter') == fable3.ADAPTER and count == 'auto':
                    count = '1'
                if count == '1' and input_mode == 'clavier-j2':
                    input_mode = 'clavier-j1'
    from partydeck_nfsmw import prepare_multiplayer, SESSIONS as MW_SESSIONS
    adapter = profile.get('adapter', 'standard') if profile else None
    bo3_guest = None
    if adapter == bo3.ADAPTER and profile.get('play_mode') == 'online':
        count, input_mode = '1', 'auto'
        from partydeck_bo3_online import prepare_guest
        bo3_guest = prepare_guest(cleanup, profile_path(base, original).stem)
    fh2_runner = None
    if adapter == fh2.ADAPTER:
        if fh2.online(profile):
            from partydeck_fh2_lock import activate
            activate(cleanup, profile, profile_path(base, original).stem)
        fh2_runner = fh2.provision(base, original)
        if fh2.online(profile):
            count = '1'
            if input_mode == 'clavier-j2':
                input_mode = 'clavier-j1'
    if profile and profile.get('adapter')=='hollowknight-hkmultiplayer':
        from partydeck_hkmultiplayer import session_code
        os.environ['PARTYDECK_HKMULTIPLAYER_CODE']=session_code()
    apply_graphics_environment(os.environ, gpu)
    if adapter == fh2.ADAPTER:
        amd = fh2.select_online_amd(profile, os.environ)
        if not fh2.online(profile) or amd or fh2.online_assets(profile, profile_path(base, original).stem):
            import partydeck_fh2_assets
            partydeck_fh2_assets.prepare(base)
    if not keyboard_player:
        input_mode = "auto"
    elif adapter == 'nfsmw-lan' and count == '1' and input_mode == 'clavier-j2':
        input_mode = 'clavier-j1'
    if adapter == fable3.ADAPTER and count in ('3', '4'):
        raise ValueError(tr('Fable III : le mod coop est limité à deux joueurs.'))
    detected = read_input_devices()
    bo3_startup = None
    players = assign_players(detected, count, input_mode, keyboard_player)
    link = open_host = None
    if profile and profile.get('play_mode') == 'lan':
        # Use the same input snapshot as Split. The two PCs only exchange
        # seat counts and whether those seats can yield to the game limit.
        available = len(players)
        inputs, extra_second = lan_inputs(players, input_mode)
        if lan.host_starts_first(profile):
            open_host = lan.OpenHost(profile, available)
        with (nullcontext() if open_host else lan.waiting(profile, lan.waiting_message(profile), inputs)) as pump:
            link = open_host or cleanup.enter_context(lan.connected(profile, pump, detected=available, extra_second=extra_second))
            lan.check_capacity(adapter, link.total)
            local = len(link.slots)
            if local != available:
                if profile['lan_players'] != 'auto' or not 1 <= local < available:
                    raise ValueError(tr('Réglages LAN invalides.'))
                if local == 1 and input_mode == 'clavier-j2':
                    input_mode = 'clavier-j1'
                players = assign_players(detected, str(local), input_mode, keyboard_player)
            if not open_host:
                distribution = tr('Joueurs sur ce PC : {local} · Autre PC : {remote} · Total : {total}',
                                  local=local, remote=link.total - local, total=link.total)
                if adapter == dying.ADAPTER:
                    link.publish(quick_join=profile[adapter]['auto_join'])
                link.publish(paired=True)
                link.wait('paired', pump, timeout=20)
                lan.check_return_seats(link)
                if (adapter == dying.ADAPTER
                        and link.remote.get('quick_join', False) is not profile[adapter]['auto_join']):
                    raise ValueError(tr('Dying Light · Choisissez la même valeur pour « Rejoindre automatiquement l’hôte » sur les deux PC.'))
        if adapter == 'hollowknight-hkmultiplayer':
            from partydeck_hkmultiplayer import lan_room
            os.environ['PARTYDECK_HKMULTIPLAYER_CODE'] = lan_room(link)
    hosting = link is None or link.host
    if adapter == bo3.ADAPTER:
        # Keep all selected evdev/js/hidraw devices in one Gamescope + Wine view.
        # From here on, layout, storage and cleanup count processes, not pads.
        players = [[pad for seat in players for pad in seat]]
        bo3_startup = bo3.Startup()
        bo3.provision(base, link=link)
        print(tr('BO3 · Une instance, {p0} manette(s).', p0=len(players[0])), flush=True)
    if adapter == fable3.ADAPTER:
        players = players[:2]
        if link or len(players) == 2:
            if not link and os.environ.get('PARTYDECK_PRIVATE_LAN') == '0':
                raise ValueError(tr('Fable III : le coop local exige le LAN privé de PartyDeck.'))
            fable3.prepare_dependency(base)
    total = link.total if link else len(players)
    # BO3 always runs one local game with the native pad roster.
    offset = link.offset if link and adapter != bo3.ADAPTER else 0
    signal_relay = None
    relay_port = None
    from partydeck_managed_mods import prepare as prepare_managed_mod
    managed = adapter if party and total > 1 and adapter != 'd2rloader' else None
    prepare_managed_mod(base, managed)
    goty_matchmaking = adapter == GOTY and total > 1 and profile[GOTY]['private_matchmaking']
    if adapter == GOTY:
        mode = tr('Connexion automatique en LAN privé') if goty_matchmaking else tr('Mode standard')
        print(tr('Borderlands GOTY Enhanced : mode réseau {p0}.', p0=mode), flush=True)
    mw_mode = None
    if not keyboard_player:
        print("Clavier/souris exclu de l’attribution des joueurs ; accès aux menus conservé.", flush=True)
    # Keep a dedicated keyboard player distinct from shared menu input.
    shared_keyboard_mouse = not any(d.category in {KEYBOARDS, MICE}
                                    for devices in players for d in devices)
    boxes, screen_counts = session_layout(desktop, len(players), split)
    paired = 2 in screen_counts
    session_token=link.token if link else uuid.uuid4().hex
    started = time.time_ns()
    from partydeck_bo2 import (ADAPTER as BO2, PROFILE_KEYS as BLACK_OPS_PROFILES,
                               PLUTONIUM_MODES, AutoJoin, automatic_path, custom_lobby_enabled, startup_ready)
    bo2_settings = None
    bo2_mode = None
    if adapter == 'nfsmw-lan' and total > 1:
        # A returning guest must use the original host's choice as well.
        if hosting:
            from partydeck_couch import choose_nfsmw_mode
            mw_mode = choose_nfsmw_mode(profile['nfsmw'], total)
            if mw_mode is None:
                return 0
            if link:
                link.publish(mode=mw_mode)
        elif 'mode' in link.remote:
            link.check()
            mw_mode = link.remote['mode']
        else:
            with lan.waiting(profile, tr('L’hôte choisit le mode de jeu…')) as pump:
                mw_mode = link.wait('mode', pump)
        if mw_mode not in MW_SESSIONS:
            raise ValueError(tr('Réglages LAN invalides.'))
        lan.check_capacity(adapter, total, mw_mode)
        prepare_multiplayer(base, mw_mode)
    if adapter in BLACK_OPS_PROFILES:
        from partydeck_couch import choose_bo2_mode
        options = profile[BLACK_OPS_PROFILES[adapter]]
        if hosting:
            selected_mode = (choose_bo2_mode(options, total) if adapter == BO2
                             else choose_bo2_mode(options, total, adapter))
            if link:
                link.publish(mode=selected_mode)
        else:
            from partydeck_bo2 import SELECTABLE_MODES
            peer = link.remote
            if adapter == BO2 and 'mode' in peer:
                link.check()
                selected_mode = peer['mode']
            else:
                with lan.waiting(profile, tr('L’hôte choisit le mode de jeu…')) as pump:
                    selected_mode = link.wait('mode', pump)
            if selected_mode not in SELECTABLE_MODES[adapter]:
                raise ValueError(tr('Réglages LAN invalides.'))
        if selected_mode is None:
            return 0
        lan.check_capacity(adapter, total, selected_mode)
        bo2_settings = options | {'mode': selected_mode}
        bo2_mode = PLUTONIUM_MODES.get(selected_mode)
    parallel_t6 = link is not None and adapter == BO2 and bo2_mode in ('t6zm', 't6mp')
    track_runner = party and original.suffix.lower() == '.wsquashfs'
    keep_latest_runner = track_runner and storage_settings(base)['keep_latest_runner']
    from partydeck_celestenet import ADAPTER as CELESTENET
    celeste_options = profile[CELESTENET] if party and (profile or {}).get('adapter') == CELESTENET else None
    celestenet = celeste_options is not None and total > 1
    from partydeck_story_coop import (ADAPTER as STORY_COOP, VERSION as STORY_VERSION,
                                     prepare_game_skin,
                                     session_config as story_session_config, start_server as start_story_server,
                                     stop_server as stop_story_server)
    story_coop = profile[STORY_COOP] if party and total > 1 and (profile or {}).get('adapter') == STORY_COOP else None
    shared_lan = not link and (celestenet or bool(story_coop))
    from partydeck_dst import ADAPTER as DST
    dst = party and total > 1 and (profile or {}).get('adapter') == DST
    from partydeck_d2rloader import (ADAPTER as D2R, D2R_WIDE_RUNTIME, lan_runtime as d2r_lan_runtime,
                                     prepare_ultrawide, ultrawide_mode,
                                     readiness_dir as d2r_readiness_dir, sync_readiness)
    d2r_profile = party and (profile or {}).get('adapter') == D2R
    d2r = d2r_profile and total > 1
    wide_requested = (d2r and paired and split == 'horizontal'
                      and any(n == 2 and ultrawide_mode(w, h) for n, (_, _, w, h) in zip(screen_counts, boxes)))
    if d2r and link and not open_host:
        # Every verified status includes this request. A running host instead
        # advertises its already selected loader in OpenHost.setup.
        link.publish(d2r_wide=wide_requested)
    willow_lan=None
    l4d2_launch=None
    from partydeck_autoconnect import prepare_sdk, options as session_options, ADAPTERS, udp_bound, bl2_lan_address, WillowHost
    if goty_matchmaking:
        host_number = profile[GOTY]['host_player']
        if host_number > total:
            raise ValueError(tr('Le joueur hôte choisi ne participe pas à cette session.'))
        from partydeck_dependencies import prepare_goldberg
        prepare_goldberg(base, 'Borderlands GOTY Enhanced')
        prepare_sdk(base,profile)
    elif (adapter == GOTY and total > 1
          and ((paired and split == 'horizontal') or any(w < h for _, _, w, h in boxes) or (paired and goty_split_camera(profile[GOTY], 2, split)))):
        prepare_sdk(base, profile)
    elif party and total>1 and adapter != GOTY:
        kind=ADAPTERS.get((profile or {}).get('adapter'))
        if kind:
            automatic=session_options(profile[kind],kind)
            if automatic['automatic'] and automatic['host_player']>total:
                raise ValueError(tr('Le joueur hôte choisi ne participe pas à cette session.'))
            if not link and automatic['automatic'] and udp_bound(automatic['port']):
                raise ValueError(tr('Le port de la partie est déjà occupé. Changez le port dans le profil.'))
            if link and kind in (BL2, 'sm64coopdx') and automatic['automatic']:
                relay_port = automatic['port']
            elif kind == BL2 and automatic['automatic']:
                willow_lan=(automatic['host_player'],automatic['port'],bl2_lan_address(),kind)
            if kind=='l4d2' and automatic['automatic'] and hosting:
                from partydeck_couch import choose_l4d2_session
                l4d2_launch=choose_l4d2_session(profile[kind],total)
                if l4d2_launch is None:
                    return 0
                if l4d2_launch.get('campaign') != 'menu':
                    lan.check_capacity(adapter, total, l4d2_launch['campaign_mode'])
        if (kind == BL2 and paired
                and ((split == 'horizontal' and profile[BL2]['horizontal_mode'] != 'game')
                     or (split == 'vertical' and any(w < h for _, _, w, h in boxes)))):
            prepare_sdk(base, profile, display_only=True)
        else:
            prepare_sdk(base,profile)
    print(tr('Écran demandé : {p0} · zone active : {p1}',p0=desktop['output'],p1=boxes),flush=True)
    if adapter != bo3.ADAPTER:
        print(f"Joueurs : {len(players)} | demande : {count} | entrées : {input_mode} | "
              f"partage : {split}", flush=True)
    if shared_keyboard_mouse and adapter != element.ADAPTER:
        print("Clavier et souris disponibles sur la fenêtre sélectionnée.", flush=True)
    from partydeck_virtual_input import probe as virtual_input_probe, Watcher
    # The toolbox routes one virtual mouse to the focused outer window.
    # Element TD 2 already has its own mouse for each Gamescope instance.
    virtual_input=party and adapter != element.ADAPTER and virtual_input_probe(original)
    probe = subprocess.run([*bubblewrap_command(app), *MOUNT_CAPS,
                            "--ro-bind", "/", "/", "--unshare-pid", "--proc", "/proc",
                            "--", "/bin/true"])
    if probe.returncode:
        raise RuntimeError("Bubblewrap ne peut pas initialiser l’espace de noms Wine.")
    print("Vérification Bubblewrap Wine OK.", flush=True)
    if party:
        from partydeck_bottles import ROOT as bottles_root, prepare_game_directory, regular_directory
        regular_directory(bottles_root)
        helper=Path(__file__).resolve().with_name('partydeck_bottles.py')
        bottle_probe=subprocess.run([*bubblewrap_command(app),*MOUNT_CAPS,
            "--ro-bind","/","/","--bind",str(bottles_root),str(bottles_root),
            "--unshare-pid","--proc","/proc","--",sys.executable,str(helper),"_probe"])
        if bottle_probe.returncode:
            raise RuntimeError(tr('Le disque des bottles ne permet pas la copie privée Windows. Aucune migration effectuée.'))
        prepare_game_directory(base, PARTY_SAVES, original)
    game_id = hashlib.sha256(os.fsencode(original)).hexdigest()[:16]
    player_root = base / ("runtime" if party else "coop") / game_id
    if party and UMU_HOME.is_dir():
        from partydeck_storage import clean_umu_work
        try:
            clean_umu_work(base/'runtime'/game_id, resume=True)
        except (OSError, RuntimeError) as error:
            print(f"UMU: deferred prefix cleanup: {error}", flush=True)
    for index in range(1 + offset, len(players) + offset + 1):
        (player_root / f'j{index}').mkdir(parents=True,exist_ok=True)
    save_name = f"{original.stem[:90]} [{game_id[:10]}]"
    processes, states, launchers = [], [], []
    fable_requested_exits = set()
    bottle_players=[]
    d2r_clones = {}
    casc_blocks = None
    from partydeck_umu import clean_shared_steam_runtimes, prepare_shared_steam_runtimes
    shared_runtimes = ()
    virtual_watcher=None
    network=None
    race_routing = None
    nfsu2_lobby_search = None
    nfsu2_ready = None
    nfsu2_ports = None
    celeste_processes=[]
    story_server=None
    story_settings = None
    bo2_join = None
    dying_join = None
    bo2_automatic = False
    zombies_startup_map = None
    join_terminals = {}
    bo2_custom_lobby = False
    mw_lan = None
    willow_host=None
    wayland = bool(os.environ.get('WAYLAND_DISPLAY'))
    window_classes = [f"partydeck-coop-{os.getpid()}-j{i}" for i in range(1, len(players) + 1)]
    handlers = {signum:signal.signal(signum,handle_exit) for signum in SIGNALS}
    hotkey = SessionHotkey()
    audio_state = None
    dst_ready = None
    dst_signal = None
    dst_windows = {}
    d2r_ready = None
    d2r_ultrawide = False

    def prepare_local_runtime():
        if bo2_mode:
            from partydeck_plutonium import prepare as prepare_plutonium
            prepare_plutonium(base, bo2_mode)
            if hosting and bo2_mode == 't6zm' and total < 4 and bo2_settings.get('zombie_bots', 0):
                from partydeck_bo2 import prepare_t6_zombie_bots
                prepare_t6_zombie_bots(base)
        if party and adapter != fh2.ADAPTER:
            from partydeck_mono import prepare_mono
            prepare_mono(original, base/'mono-cache')
        runtimes = prepare_shared_steam_runtimes(UMU_HOME, player_root)
        if runtimes:
            from partydeck_storage import ensure_idle
            ensure_idle(base)
            for folder in (base / 'runtime', base / 'coop'):
                for game in folder.glob('*'):
                    if re.fullmatch('[0-9a-f]{16}', game.name):
                        for index in range(1, 9):
                            clean_shared_steam_runtimes(game / f'j{index}', runtimes)
        return runtimes

    try:
        if not parallel_t6:
            shared_runtimes = prepare_local_runtime()
        if willow_lan is not None:
            host,port,address,kind=willow_lan
            willow_host=WillowHost(base/'runtime'/game_id/f'j{host}',port,session_token,address,kind)
        from partydeck_profiles import private_lan_enabled,PRIVATE_LAN_PROFILES
        requested=os.environ.get('PARTYDECK_PRIVATE_LAN',os.environ.get('PARTYDECK_NFSMW_PRIVATE_LAN'))
        use_private=private_lan_enabled(profile,total)
        if link:
            use_private=True
        elif requested=='1':
            if not (shared_lan or dst or goty_matchmaking) and (not profile or profile.get('adapter') not in PRIVATE_LAN_PROFILES):
                raise ValueError(tr('Le LAN privé exige un profil compatible.'))
            use_private=True
        elif requested=='0':use_private=False
        if adapter == fh2.ADAPTER:
            use_private = not fh2.online(profile)
        elif adapter == 'nfsmw-lan':
            use_private = mw_mode is not None
        elif adapter == fable3.ADAPTER:
            use_private = total == 2
        elif shared_lan or dst or goty_matchmaking:
            use_private=True
        if use_private:
            if adapter == element.ADAPTER and total > 1:
                element.prepare_invites(base, original)
            from partydeck_private_lan import PrivateLAN
            if link:
                network = PrivateLAN(total, subnet_broadcast=True, link=link)
            elif adapter == fh2.ADAPTER and len(players) == 1:
                # Single-seat split still gets a loopback-only namespace.
                network = PrivateLAN(1, shared=True)
            elif adapter == dying.ADAPTER:
                if len(players) > 1 and profile[adapter]['host_player'] > len(players):
                    raise ValueError(tr('Le joueur hôte choisi ne participe pas à cette session.'))
                network = PrivateLAN(len(players), subnet_broadcast=True)
            else:
                network=PrivateLAN(len(players),shared=True) if shared_lan else PrivateLAN(len(players))
            network.start()
            if link:
                if not open_host:
                    with lan.waiting(profile, tr('Vérification de la liaison de jeu entre les deux PC…'), distribution) as pump:
                        network.verify_link(pump)
                if goty_matchmaking:
                    relay_port = session_options(profile[GOTY], GOTY)['port']
                if hosting and relay_port and not goty_matchmaking:
                    willow_host = WillowHost(base/'runtime'/game_id/'j1', relay_port, session_token,
                                             network.address(0), adapter,
                                             udp_table=Path(f'/proc/{network.holders[0].pid}/net/udp'))
            if goty_matchmaking and hosting:
                port = session_options(profile[GOTY], GOTY)['port']
                host_index = host_number - 1
                willow_host = WillowHost(base/'runtime'/game_id/f'j{host_number}', port, session_token,
                                         network.address(host_index), GOTY,
                                         udp_table=Path(f'/proc/{network.holders[host_index].pid}/net/udp'))
            if adapter == fable3.ADAPTER:
                host = profile[fable3.ADAPTER]['host_player']
                guest = 3 - host
                if profile[fable3.ADAPTER]['auto_join']:
                    print(tr('Fable III : chargez les deux héros. J{guest} rejoindra le monde de J{host}.',
                             guest=guest, host=host), flush=True)
                else:
                    print(tr('Fable III : depuis le Sanctuaire de J{guest}, rejoignez J{host} ({ip}).',
                             guest=guest, host=host, ip=network.address(host - 1)), flush=True)
            if adapter == NFSU2:
                from partydeck_nfsu2 import RaceRouting, has_nat
                use_plugin = not has_nat(network)
                if profile['nfsu2']['auto_lan']:
                    nfsu2_ready = base / 'runtime' / game_id / f'nfsu2-lan-{session_token}'
                    nfsu2_ready.mkdir()
                marker = nfsu2_ready / 'ready' if nfsu2_ready else None
                race_routing = RaceRouting(network, host_marker=marker, use_plugin=use_plugin)
                if profile['nfsu2']['all_race_types']:
                    from partydeck_nfsu2_lobby import LobbySearchRelay
                    nfsu2_lobby_search = LobbySearchRelay(network, use_plugin=use_plugin)
                    nfsu2_lobby_search.start()
                if use_plugin:
                    nfsu2_ports = nfsu2_lobby_search.ports if nfsu2_lobby_search else {}
        if parallel_t6:
            # A local download must not hold the other PC at the LAN check.
            shared_runtimes = prepare_local_runtime()
        if bo2_mode:
            bo2_automatic = network is not None and bo2_settings['automatic_join']
            if bo2_automatic:
                from partydeck_bo2 import guest_terminal
                # Global seat numbers cover split, the host's local guests
                # and the first player on the second PC (never J1).
                for slot in range(offset + 1, offset + len(players) + 1):
                    if slot != 1:
                        join_terminals[player_root / f'j{slot}'] = cleanup.enter_context(guest_terminal())
            bo2_custom_lobby = hosting and custom_lobby_enabled(bo2_settings)
        d2r = d2r and network is not None
        if d2r:
            print(tr('D2RLoader : lancez Multijoueur après avoir choisi votre personnage hors ligne. Adresse LAN de J1 : {p0}.',
                     p0=network.address(0)), flush=True)
            wide_runtime = wide_requested
            if link:
                d2r_runtime = d2r_lan_runtime(wide_requested, hosting=hosting, peer=None if open_host else link.remote)
                wide_runtime = d2r_runtime == D2R_WIDE_RUNTIME
            prepare_managed_mod(base, D2R, d2r_wide=wide_runtime, required=link is not None)
            if wide_requested and wide_runtime:
                try:
                    prepare_ultrawide(base)
                    d2r_ultrawide = True
                except (OSError, ValueError) as error:
                    print(tr('Diablo II : plugin Ultrawide indisponible ({p0}). Affichage standard.',
                             p0=error), file=sys.stderr, flush=True)
            if profile[D2R]['automatic']:
                d2r_ready = d2r_readiness_dir(base / 'runtime' / game_id / 'j1', session_token)
                d2r_ready.mkdir(exist_ok=False)
        if celestenet:
            from partydeck_celestenet import start_server, start_join
            if hosting:
                celeste_processes.append(start_server(base,base/'runtime'/game_id/'celestenet',network))
        if story_coop:
            cache = base / 'dependencies' / STORY_COOP / STORY_VERSION
            if '' in story_coop['skins'][:total]:
                story_coop = story_coop | {'local_skin': prepare_game_skin(target, cache)}
            if hosting:
                story_settings = story_session_config(base / 'runtime' / game_id / 'j1', session_token)
                story_server = start_story_server(target, PARTY_SAVES / save_name / 'story-coop',
                                                 network, cache, story_coop, total, story_settings)
            else:
                from partydeck_story_coop import skins
                skins.prepare(story_coop['skins'][:total], cache / 'skins')
        if dst:
            from partydeck_dst import WorldSignal, readiness_dir
            dst_ready = readiness_dir(base/'runtime'/game_id/'j1', session_token)
            dst_ready.mkdir(parents=True, exist_ok=False)
            if hosting:
                dst_signal = WorldSignal(PARTY_SAVES/save_name/'j1'/'windows', dst_ready, session_token)
            if profile['dst']['fullscreen']:
                for i, box in enumerate(boxes):
                    keyboard = any(d.category in {KEYBOARDS, MICE} for d in players[i])
                    size = dst_split_display(*box[2:], split, screen_counts[i], keyboard)
                    if size:
                        dst_windows[i] = size
        if link:
            marker = (dst_ready/'ready.txt' if dst_ready else d2r_ready/'ready' if d2r_ready
                      else nfsu2_ready/'ready' if nfsu2_ready else None)
            if not open_host:
                link.publish(launch=True)
                remote_zombies = bo2_automatic and bo2_mode == 't5sp' and not link.host
                if parallel_t6:
                    # The mode and private routes are agreed. Keep publishing
                    # launch for older peers, but only AutoJoin needs a map.
                    link.check()
                elif remote_zombies and any(terminal is None for terminal in join_terminals.values()):
                    # Only builds without PTY support need the old delayed +connect.
                    from partydeck_bo2 import wait_zombies_map
                    with lan.waiting(profile, tr('Black Ops démarrera ici dès que J1 lancera la carte Zombies.'),
                                     tr('Démarrage automatique. Aucune validation nécessaire.')) as pump:
                        link.wait('launch', pump)
                        zombies_startup_map = wait_zombies_map(link, pump)
                elif join_terminals and not link.host and 'launch' in link.remote:
                    link.check()
                else:
                    with lan.waiting(profile, tr('Préparation du jeu sur le second PC…'), distribution) as pump:
                        link.wait('launch', pump)
                if bo2_automatic and (not link.host or bo2_mode == 't5sp'):
                    from partydeck_bo2 import HOST_PORT
                    guests = range(link.slots.stop, link.total) if link.host else link.slots
                    link.game_udp = lan.GameUDP(network.address(0), HOST_PORT,
                                                {network.address(i): f'j{i+1}' for i in guests})
                if link.host:
                    # Hand the verified connection to the persistent host.
                    # Keep local game processes, namespaces and saves intact.
                    open_host = lan.OpenHost(profile, available, initial=link)
                    network.link = link = open_host
            if adapter == bo3.ADAPTER:
                observer = bo3.HostMatch if hosting else bo3.GuestJoin
                bo3_startup.join = observer(base, player_root/'j1', session_token, network, cleanup)
            signal_relay = lan.Signals(link, base/'runtime'/game_id, adapter, relay_port, marker)
            cleanup.callback(signal_relay.close)
            if open_host:
                if d2r:
                    open_host.setup['d2r_runtime'] = d2r_runtime
                open_host.start(network)
        if adapter == fable3.ADAPTER and len(players) == 2 and profile[adapter]['nearby_voice']:
            audio_state = tempfile.TemporaryDirectory(prefix='partydeck-fable3-audio-')
            for name, size in (('movie', 128), ('guild', fable3.SPEECH_STATE_SIZE)):
                (Path(audio_state.name) / name).write_bytes(bytes(size))
        voice_session = None
        if link is not None or (profile and profile.get('play_mode') == 'online'):
            try:
                from partydeck_profiles import online_name
                from partydeck_voice import plan_session
                role = None
                nickname = ''
                previous = None
                if adapter == fh2.ADAPTER and fh2.online(profile):
                    from partydeck_fh2_online import INI
                    try:
                        info = (player_root/'j1'/'fh2'/INI).stat()
                        previous = info.st_ino, info.st_mtime_ns
                    except OSError:
                        pass
                    if profile['fh2']['server']:
                        role = False
                    elif os.environ.get(fh2.HOST_REQUEST,'').partition('/')[0] == profile_path(base, original).stem:
                        role = True
                    nickname = online_name(base) or profile['fh2']['names'][0]
                if adapter == bo3.ADAPTER and profile.get('play_mode') == 'online':
                    nickname = online_name(base) or profile['bo3']['names'][0]
                voice_session = plan_session(cleanup, base, profile, link, internet_host=role,
                                             nickname=nickname, player=player_root/'j1',
                                             previous=previous, screen=boxes[0])
            except Exception as exc:
                print('PartyDeck Voice · unavailable ·', type(exc).__name__, flush=True)
        hotkey.start(voice_session)
        bo2_startup_deadline = 0
        if d2r_profile and original.suffix.lower() == '.wsquashfs':
            from partydeck_dependencies import package
            from partydeck_d2r_blocks import WHEEL
            casc_blocks = package(WHEEL, base)
        # The same endpoints feed Wine, the toolbox watcher and automatic restarts.
        # A LAN seat is multiplayer even when it occupies a whole PC.
        original_players = players
        players = reconnect_players(players, offset, detected, cleanup, adapter=adapter)
        hotkey.watch(original_players, players)
        for index, (devices, rectangle) in enumerate(zip(players, boxes), 1):
            slot = index + offset
            player = player_root / f"j{slot}"
            saves = PARTY_SAVES / save_name / f"j{slot}" if party else None
            player.mkdir(parents=True, exist_ok=True)
            if saves is not None:
                from partydeck_bottles import prepare
                saves.mkdir(parents=True, exist_ok=True)
                area = prepare(player,saves,original,target)
                bottle_players.append((player,saves))
                if d2r_profile:
                    from partydeck_bottles import stage_d2r_archives
                    try:
                        cloned = stage_d2r_archives(area, target, original=original)
                    except (OSError, RuntimeError, ValueError) as error:
                        print(tr('Diablo II {p0} : reflink indisponible ({p1}).',
                                 p0=player.name.upper(), p1=error), flush=True)
                    else:
                        if cloned:
                            d2r_clones[player] = cloned
                            print(tr('Diablo II {p0} : {p1} archives préparées en reflink.',
                                     p0=player.name.upper(), p1=len(cloned)), flush=True)
            if bo2_mode and processes:
                previous = states[-1].parent
                print(tr('Black Ops II {p0} : attente de l’initialisation de {p1}.',
                         p0=player.name.upper(), p1=previous.name.upper()), flush=True)
                while not startup_ready(previous, session_token, started, bo2_mode):
                    hotkey.poll()
                    result = session_result(processes, states, wayland)
                    if result is not None:
                        return result
                    remaining = bo2_startup_deadline - time.monotonic()
                    if remaining <= 0:
                        print(tr('Black Ops II {p0} : initialisation de {p1} non confirmée après 10 s.',
                                 p0=player.name.upper(), p1=previous.name.upper()), flush=True)
                        break
                    time.sleep(min(.25, remaining))
            bo3_directory_port = None
            if adapter == bo3.ADAPTER and profile.get('play_mode') == 'online':
                from partydeck_bo3_online import advertise, start_browser_directory
                advertise(cleanup, profile_path(base, original).stem)
                bo3_directory_port = start_browser_directory(cleanup)
            state = player/f'session-{uuid.uuid4().hex}.json'
            launch = partial(start_player, app, player, original, target, devices, rectangle,
                             window_classes[index - 1],
                             shared_keyboard_mouse=shared_keyboard_mouse, virtual_input=virtual_input,
                             saves=saves, exit_state=state, join_terminal=join_terminals.get(player),
                             network=network, network_index=0 if shared_lan else index - 1 + (link.offset if link else 0),
                             fh2_runner=fh2_runner, bo3_guest=bo3_guest, session_token=session_token,
                             bo3_directory_port=bo3_directory_port,
                             player_count=1 if adapter == bo3.ADAPTER else total,
                             l4d2_launch=l4d2_launch, celestenet=celestenet, mw_mode=mw_mode,
                             celeste_options=celeste_options, track_runner=track_runner, dst=dst,
                             screen_count=screen_counts[index-1], split=split, story_coop=story_coop, bo2_settings=bo2_settings,
                             casc_blocks=casc_blocks, d2r=d2r, d2r_ready=d2r_ready, d2r_ultrawide=d2r_ultrawide and screen_counts[index-1] == 2,
                             nfsu2_ready=nfsu2_ready,
                             nfsu2_ports=nfsu2_ports.get(slot-1, ()) if nfsu2_ports is not None else None,
                             audio_state=audio_state.name if audio_state else None)
            processes.append(launch())
            if bo2_mode:
                bo2_startup_deadline = time.monotonic() + 10
            launchers.append(launch)
            if celestenet and celeste_options['automatic']:
                celeste_processes.append(start_join(network,slot-1))
            states.append(state)
        if adapter == fh2.ADAPTER and fh2.online(profile):
            from partydeck_fh2_online import advertise
            advertise(cleanup, player_root/'j1', profile)
        if voice_session:
            # Voice stays outside each private Wine/game network. An audio error
            # must not tear down the game, its lobby or the LAN link.
            try:
                voice_session.start(cleanup, [str(d.node) for seat in players for d in seat
                                              if d.category == GAMEPADS])
            except Exception as exc:
                print('PartyDeck Voice · unavailable ·', type(exc).__name__, flush=True)
        if mw_mode == 'lan' and profile['nfsmw']['auto_lan']:
            from partydeck_controls import MostWantedLAN
            mw_lan = MostWantedLAN(states, network)
            mw_lan.start()
        if bo2_automatic or bo2_custom_lobby:
            watched_players = states if bo2_automatic else states[:1]
            bo2_join = AutoJoin([state.parent for state in watched_players], session_token,
                                bo2_settings['mode'], os.environ.get('DISPLAY', ''), started,
                                open_custom_lobby=bo2_custom_lobby, terminals=join_terminals)
            if link and bo2_automatic:
                bo2_join.use_link(link, startup_map=zombies_startup_map)
            bo2_join.start()
        if virtual_input:
            virtual_watcher=Watcher(base,original,processes,players,window_classes,
                                    restore_keyboard=keyboard_focus(players) and not shared_keyboard_mouse)
            virtual_watcher.start()
        split_affinity = None
        if adapter == NFSU2 and 2 <= len(states) <= 4:
            from partydeck_nfsu2 import SplitAffinity
            split_affinity = SplitAffinity(states)
        gamescope_startup = {}
        gamescope_retried = set()
        if not wayland:
            now = time.monotonic()
            gamescope_startup = {index: GamescopeStartup(state, now) for index, state in enumerate(states)}
        pending = dict(enumerate(processes))
        seen_windows = {}
        next_attempt = dict.fromkeys(pending, 0)
        focus_pending = True
        next_dst_check = 0
        deadline = time.monotonic() + 120
        while (pending or gamescope_startup) and time.monotonic() < deadline:
            hotkey.poll()
            if split_affinity is not None:
                split_affinity.poll()
            if willow_host is not None:willow_host.poll()
            if signal_relay is not None:signal_relay.poll()
            if race_routing is not None:
                race_routing.poll()
            if nfsu2_lobby_search is not None:
                nfsu2_lobby_search.poll()
            if d2r_ready is not None and hosting:
                sync_readiness(d2r_ready / 'ready', network.holders[0].pid)
            if bo3_startup:
                bo3_startup.poll(states[0], nested_x_environment)
            result = session_result(processes,states,wayland)
            if result is not None:
                if adapter == bo3.ADAPTER:
                    bo3.check_error(states[0].parent, session_token)
                return result
            now = time.monotonic()
            # Xorg startup checks can outlast the first menu. Recheck after
            # startup too, since Gamescope can restart a player's display.
            if (dst_signal is not None or dst_windows) and now >= next_dst_check:
                next_dst_check = now + 3
                if dst_signal is not None:
                    dst_signal.poll()
                for index, size in dst_windows.items():
                    fit_dst_window(states[index], *size)
            for index, startup in list(gamescope_startup.items()):
                if now >= startup.deadline or processes[index].poll() is not None:
                    del gamescope_startup[index]
                    continue
                if not startup.stuck(now):
                    continue
                state = states[index]
                name = state.parent.name.upper()
                if index in gamescope_retried:
                    raise RuntimeError(tr('{p0} : affichage Gamescope toujours en boucle. Journal {p1}.',
                                          p0=name, p1=startup.log))
                print(tr('{p0} : Gamescope recrée son affichage après le démarrage de Wine. Relance de ce joueur.',
                         p0=name), flush=True)
                stop_players([processes[index]], states=[state])
                clear_player_state(state)
                processes[index] = pending[index] = launchers[index]()
                gamescope_startup[index] = GamescopeStartup(state, time.monotonic())
                gamescope_retried.add(index)
                seen_windows.pop(index, None)
                next_attempt[index] = 0
                focus_pending = True
                if virtual_watcher is not None:
                    virtual_watcher.close()
                    virtual_watcher.start()
            for index, process in list(pending.items()):
                status = process.poll()
                if status is not None:
                    print(f"J{offset + index + 1} a quitté avant l’affichage (code {status}).", flush=True)
                    del pending[index]
                    continue
                if time.monotonic() < next_attempt[index]:
                    continue
                try:
                    window = top_window(window_classes[index])
                    if window:
                        if seen_windows.get(index) != window:
                            seen_windows[index] = window
                            focus_window(window)
                        next_attempt[index] = time.monotonic() + 1
                        if place_window(window, boxes[index]):
                            del pending[index]
                except (OSError, subprocess.SubprocessError):
                    pass  # The window can disappear during startup.
            if not pending and seen_windows and focus_pending:
                focus_startup_window(seen_windows, players)
                focus_pending = False
            if pending or gamescope_startup:
                time.sleep(0.5)
        for index in pending:
            if index in seen_windows:
                print(f"Placement J{offset + index + 1} non confirmé : {seen_windows[index]}", flush=True)
            else:
                print(f"Fenêtre J{offset + index + 1} non repérée : {window_classes[index]}", flush=True)
        if seen_windows and focus_pending:
            focus_startup_window(seen_windows, players)
        story_startup = StoryStartup(states, time.monotonic()) if story_coop else None
        next_story_check = 0
        story_placement = {}
        next_output_check=time.monotonic()+2
        fit_deadline = next_output_check + 90
        if adapter == dying.ADAPTER and network is not None and dying.auto_join_enabled(profile[adapter], total):
            from partydeck_dying_join import QuickJoin
            slots = link.slots if link else range(total)
            dying_join = QuickJoin(profile[adapter]['host_player'], states, nested_x_environment,
                                   [network.holders[i].pid for i in slots], link)
        dying_windows = {}
        if adapter == dying.ADAPTER and split == 'vertical':
            dying_windows = {i: 0 for i, count in enumerate(screen_counts) if count == 2}
        while True:
            hotkey.poll()
            if willow_host is not None:willow_host.poll()
            if signal_relay is not None:signal_relay.poll()
            if dying_join is not None:dying_join.poll()
            if split_affinity is not None:
                split_affinity.poll()
            if race_routing is not None:
                race_routing.poll()
            if nfsu2_lobby_search is not None:
                nfsu2_lobby_search.poll()
            if bo3_startup:
                bo3_startup.poll(states[0], nested_x_environment)
            result = session_result(processes,states,wayland)
            if result is not None:
                if adapter == bo3.ADAPTER:
                    bo3.check_error(states[0].parent, session_token)
                return result
            now = time.monotonic()
            if story_startup is not None and now >= next_story_check:
                next_story_check = now + 2
                index = story_startup.check(states, now)
                if index is not None:
                    state = states[index]
                    stop_players([processes[index]], states=[state])
                    clear_player_state(state)
                    processes[index] = launchers[index]()
                    now = time.monotonic()
                    story_startup.restarted(index, now)
                    story_placement[index] = now + 30
                    seen_windows.pop(index, None)
                    if virtual_watcher is not None:
                        virtual_watcher.close()
                        virtual_watcher.start()
                for index, deadline in list(story_placement.items()):
                    if now >= deadline:
                        del story_placement[index]
                        continue
                    try:
                        window = top_window(window_classes[index])
                        if window:
                            if seen_windows.get(index) != window:
                                # Mapping a hidden SDL window can trigger the
                                # window manager's centering policy.
                                focus_window(window)
                                seen_windows[index] = window
                            if place_window(window, boxes[index]):
                                del story_placement[index]
                                if not shared_keyboard_mouse and keyboard_focus(players):
                                    focus_startup_window(seen_windows, players)
                                print(tr('Story Co-op {p0} : fenêtre replacée après relance.', p0=states[index].parent.name.upper()), flush=True)
                    except (OSError, subprocess.SubprocessError):
                        pass
                if not story_startup.pending and not story_placement:
                    story_startup = None
            if now>=next_output_check:
                next_output_check=now+2
                if dst_signal is not None:
                    dst_signal.poll()
                for index, (width, height) in list(dst_windows.items()):
                    aligned = fit_dst_window(states[index], width, height)
                    if not aligned and now < fit_deadline:
                        continue
                    if not aligned:
                        seat = states[index].parent.name.upper()
                        print(f'PartyDeck DST {seat}: window {width}x{height} not confirmed', flush=True)
                    del dst_windows[index]
                for index, attempts in list(dying_windows.items()):
                    result = check_dying_window(states[index], boxes[index][2:], attempts, now >= fit_deadline)
                    if result is None:
                        del dying_windows[index]
                    else:
                        dying_windows[index] = result
                if d2r_ready is not None and hosting:
                    sync_readiness(d2r_ready / 'ready', network.holders[0].pid)
                try:
                    current, _ = session_layout(desktop, len(players), split)
                    if current != boxes and reposition_windows(window_classes, current):
                        boxes=current
                        print(tr('Écran reconnecté : fenêtres replacées sur {p0}.',p0=current),flush=True)
                    elif current == boxes and len(players) > 1:
                        # SDL may remap a window on the same output and let the
                        # window manager reset its position or size.
                        reposition_windows(window_classes, boxes, mapped_only=True)
                except (OSError,RuntimeError,subprocess.SubprocessError):
                    pass  # A dock can temporarily report no active outputs.
            time.sleep(0.1)
    except SessionStopped as stopped:
        if adapter == fable3.ADAPTER:
            fable_requested_exits = {state.parent for process, state in zip(processes, states)
                                     if process.poll() is None and read_wine_exit(state) is None}
            close_fable_players(processes, states)
        print(tr('Fermeture de la session demandée (signal {p0}).',p0=stopped.args[0]),flush=True)
        return 0
    finally:
        for signum in SIGNALS:
            signal.signal(signum, signal.SIG_IGN)
        try:
            try:
                if mw_lan is not None:
                    mw_lan.close()
                if dying_join is not None:
                    dying_join.close()
                if bo2_join is not None:
                    bo2_join.close()
                if virtual_watcher is not None:virtual_watcher.close()
            finally:
                try:
                    stop_players(processes,states=states)
                    if adapter == fh2.ADAPTER and processes:
                        _fh2_release_triggers(players[:len(processes)], offset)
                finally:
                    try:
                        if story_server is not None:
                            stop_story_server(story_server)
                        if story_settings is not None:
                            story_settings.unlink(missing_ok=True)
                        if celeste_processes:
                            from partydeck_celestenet import stop
                            for process in reversed(celeste_processes):
                                stop(process)
                    finally:
                        try:
                            if nfsu2_lobby_search is not None:
                                nfsu2_lobby_search.close()
                        finally:
                            if open_host is not None:
                                open_host.close()
                            if network is not None:network.close()
        finally:
            hotkey.close()
            if willow_host is not None:willow_host.close()
            if states:
                try:
                    from partydeck_storage import clean_umu_work,ensure_idle
                    ensure_idle(base)
                    result = clean_umu_work(states[0].parent.parent)
                    if result['removed']:
                        print(f"UMU: deferred prefix cleanup removed={result['removed']}", flush=True)
                except (OSError, RuntimeError, ValueError) as error:
                    print(f"UMU: deferred prefix cleanup: {error}", flush=True)
            # All Wine namespaces must be gone before touching physical uppers.
            # A failed optimization never masks the game exit or removes saves.
            if bottle_players:
                try:
                    from partydeck_storage import ensure_idle, human
                    from partydeck_bottles import prepare,collect_objects,prune_d2r_archives,prune_inherited_dependencies
                    from partydeck_umu import compact_steam_runtime
                    ensure_idle(base)
                    for player,saves in bottle_players:
                        area = prepare(player,saves,original,target)
                        if player in fable_requested_exits:
                            fable3.clear_requested_exit_markers(area, player, started)
                        freed = prune_inherited_dependencies(area,target)
                        if freed:
                            print(f"UMU {player.name.upper()}: inherited dependency bytes removed={freed}", flush=True)
                        if d2r_profile and original.suffix.lower() in ('.pc', '.wine'):
                            freed = prune_d2r_archives(area, target, prepared=d2r_clones.get(player), original=original)
                            if freed:
                                print(tr('Diablo II {p0} : espace récupéré sur les copies d’archives identiques ({p1}).',
                                         p0=player.name.upper(), p1=human(freed)), flush=True)
                        if not shared_runtimes:
                            compact_steam_runtime(player)
                    if keep_latest_runner and len(states) == len(players):
                        from partydeck_bottles import retire_runner_bottles
                        reports = [successful_runner(state, started) for state in states]
                        if all(reports):
                            for (player, _), report in zip(bottle_players, reports):
                                count = retire_runner_bottles(player, original, report)
                                if count:
                                    print(f"Windows Party {player.name.upper()}: retired runner bottles={count}", flush=True)
                    collect_objects()
                except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as error:
                    print(tr('Optimisation des bottles différée : {p0}',p0=error),flush=True)
            for path in states:
                if shared_runtimes:
                    try:
                        from partydeck_storage import ensure_idle
                        ensure_idle(base)
                        clean_shared_steam_runtimes(path.parent, shared_runtimes)
                    except (OSError, RuntimeError) as error:
                        print(f"UMU runtime cache: {error}", flush=True)
                clear_player_state(path)
                if bo2_mode:
                    for kind in ('log', 'display', 'native-lobby'):
                        automatic_path(path.parent, session_token, kind).unlink(missing_ok=True)
                if dst:
                    (path.parent/'dst-scripts.zip').unlink(missing_ok=True)
            if audio_state is not None:
                audio_state.cleanup()
            for ready in (dst_ready, d2r_ready, nfsu2_ready):
                if ready is None:
                    continue
                try:
                    (ready / ('ready.txt' if ready == dst_ready else 'ready')).unlink(missing_ok=True)
                    ready.rmdir()
                except OSError as error:
                    print(f'PartyDeck: readiness cleanup: {error}', flush=True)
            for signum,handler in handlers.items():
                signal.signal(signum,handler)


def main():
    if sys.argv[1:] == ["_close-fable-window"]:
        return close_fable_window()
    if len(sys.argv) > 2 and sys.argv[1] == "_gamescope":
        run_compositor(sys.argv[2:])
        return 0
    if len(sys.argv) == 4 and sys.argv[1] == "_stop-session":
        return stop_session_from_hotkey(int(sys.argv[2]), sys.argv[3])
    if sys.argv[1:] == ["install-system"]:
        install_system()
        return 0
    if len(sys.argv) > 3 and sys.argv[1] == "_sandbox":
        enter_sandbox(sys.argv[2], sys.argv[3:])
    if len(sys.argv) >= 3 and sys.argv[1] == "_publish-display":
        return publish_nested_display(Path(sys.argv[2]), sys.argv[3:])
    if len(sys.argv) > 3 and sys.argv[1] == "_await-display":
        return await_nested_display(Path(sys.argv[2]), sys.argv[3:])
    if len(sys.argv) in {5, 6} and sys.argv[1] == "_wine":
        return run_wine(*(Path(path) for path in sys.argv[2:]))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "play", "prepare-party", "play-party"))
    parser.add_argument("app", type=Path)
    parser.add_argument("base", type=Path)
    parser.add_argument("ports", type=Path)
    parser.add_argument("rom")
    parser.add_argument("count", nargs="?", default="auto", choices=("auto", "1", "2", "3", "4"))
    parser.add_argument("split", nargs="?", default="horizontal", choices=("horizontal", "vertical"))
    parser.add_argument("input_mode", nargs="?", default="auto",
                        choices=("auto", "clavier-j1", "clavier-j2"))
    args = parser.parse_args()
    if args.mode in {"prepare", "prepare-party"}:
        original, _ = rom_path(args.rom)
        party = args.mode == "prepare-party"
        if party:
            from partydeck_profiles import prepare_profile
            # Registration runs before the editor commits its ES changes.
            # Prefetch from the profile just saved, not the old ES session.
            profile = prepare_profile(args.base, original, args.count, args.split, args.input_mode)
        port = write_port(PARTY_ROMS if party else args.ports,
                          args.base / "windows-party", original,
                          args.count, args.split, args.input_mode,
                          mode="party" if party else "coop", profile=party)
        if party:
            from partydeck_bo2 import PROFILE_KEYS as BLACK_OPS_PROFILES, PLUTONIUM_MODES
            section = BLACK_OPS_PROFILES.get(profile.get('adapter'))
            if section is not None:
                mode = PLUTONIUM_MODES.get(profile[section]['mode'])
                if mode:
                    from partydeck_plutonium import prefetch
                    prefetch(args.base, mode)
        print(f"Entrée enregistrée : {port}")
        print("Actualise les listes de jeux dans EmulationStation, puis ouvre "
              + ("Windows Party." if party else "Ports."))
        return 0
    from partydeck_launch_error import failure_message, show_launch_error
    report_fd = 3 if os.environ.pop('PARTYDECK_LAUNCH_ERROR_FD', '') == '3' else None
    if report_fd is not None:
        os.set_inheritable(report_fd, False)
    try:
        original, target = rom_path(args.rom)
        status = run_session(args.app, args.base, original, target, args.count,
                             args.split, args.input_mode, party=args.mode == "play-party")
        if status == 0:
            return 0
        message = failure_message(status)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        message, status = str(error), 1
    except Exception as error:
        traceback.print_exc()
        message, status = f'{type(error).__name__}: {error}', 1
    print(f'PartyDeck Wine : {message}', file=sys.stderr, flush=True)
    if report_fd is not None:
        with os.fdopen(report_fd, 'w', encoding='utf-8') as output:
            print(message, file=output)
    else:
        show_launch_error(message, os.environ.get('PARTYDECK_LAUNCH_LOG'))
    return status


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"PartyDeck Wine : {exc}", file=sys.stderr)
        raise SystemExit(1)
