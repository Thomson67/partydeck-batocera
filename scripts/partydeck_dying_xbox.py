"""Translate the assigned hid-playstation gamepad to a single xpad-style device."""
from contextlib import contextmanager
import fcntl
import os
import re
import select
import struct
import threading

from partydeck_uinput import (ABSINFO, EVENT, SETUP, SYN, UI_DEV_CREATE, UI_DEV_SETUP,
                              UI_GET_SYSNAME_64, UI_SET_EVBIT, UI_SET_KEYBIT, event_node)

UI_SET_ABSBIT, UI_ABS_SETUP = 0x40045567, 0x401c5504
ABS_SETUP = struct.Struct('=H2x6i')
# hid-playstation uses WEST for square and NORTH for triangle, whereas
# xpad reports BTN_X (307) and BTN_Y (308). L2/R2 have separate analog axes.
BUTTONS = {304: 304, 305: 305, 308: 307, 307: 308, 310: 310, 311: 311,
           314: 314, 315: 315, 316: 316, 317: 317, 318: 318}
STICKS = (0, 1, 3, 4)
AXES = (*STICKS, 2, 5, 16, 17)


def create(fd):
    for kind in (1, 3):  # EV_KEY, EV_ABS
        fcntl.ioctl(fd, UI_SET_EVBIT, kind)
    for code in BUTTONS.values():
        fcntl.ioctl(fd, UI_SET_KEYBIT, code)
    for axis in AXES:
        fcntl.ioctl(fd, UI_SET_ABSBIT, axis)
        low, high = (-32768, 32767) if axis in STICKS else ((-1, 1) if axis >= 16 else (0, 255))
        info = ABS_SETUP.pack(axis, 0, low, high, 0, 128 if axis in STICKS else 0, 0)
        fcntl.ioctl(fd, UI_ABS_SETUP, info)
    setup = SETUP.pack(3, 0x045e, 0x028e, 0x0114, b'Microsoft X-Box 360 pad', 0)
    fcntl.ioctl(fd, UI_DEV_SETUP, setup)
    fcntl.ioctl(fd, UI_DEV_CREATE)
    name = bytearray(64)
    fcntl.ioctl(fd, UI_GET_SYSNAME_64, name, True)
    sysname = name.split(b'\0', 1)[0].decode('ascii')
    if not re.fullmatch(r'input[0-9]+', sysname):
        raise OSError('UI_GET_SYSNAME')
    return event_node(sysname, 'JOYSTICK')


def axis_value(axis, value):
    if axis in STICKS:
        return 0 if value in (127, 128) else value * 257 - 32768
    return value


def snapshot(fd):
    bits = bytearray(96)
    fcntl.ioctl(fd, 0x80604518, bits, True)  # EVIOCGKEY
    events = [(1, target, (bits[key // 8] >> (key % 8)) & 1) for key, target in BUTTONS.items()]
    for axis in AXES:
        data = bytearray(ABSINFO.size)
        fcntl.ioctl(fd, 0x80184540 + axis, data, True)  # EVIOCGABS
        value, low, high, *_ = ABSINFO.unpack(data)
        if (low, high) != ((-1, 1) if axis >= 16 else (0, 255)):
            raise ValueError(f'not a DualSense gamepad axis: {axis} ({low}, {high})')
        events.append((3, axis, axis_value(axis, value)))
    return events


def send(output, events):
    packet = b''.join(EVENT.pack(0, 0, *event) for event in events) + SYN
    if output.write(packet) != len(packet):
        raise OSError('short uinput write')


def forward(source, output, stop, label):
    poll = select.poll()
    poll.register(source, select.POLLIN)
    pending = []
    dropped = False
    try:
        while not stop.is_set():
            if not poll.poll(100):
                continue
            data = source.read(EVENT.size * 64)
            if not data:
                raise OSError('controller disconnected')
            for _, _, kind, code, value in EVENT.iter_unpack(data):
                if kind == 0 and code == 3:  # SYN_DROPPED
                    dropped = True
                    pending.clear()
                elif kind == 0 and code == 0:
                    if dropped:
                        pending = snapshot(source.fileno())
                        dropped = False
                    if pending:
                        send(output, pending)
                        pending.clear()
                elif not dropped and kind == 1 and code in BUTTONS and value in (0, 1):
                    pending.append((1, BUTTONS[code], value))
                elif not dropped and kind == 3 and code in AXES:
                    pending.append((3, code, axis_value(code, value)))
    except (OSError, ValueError, struct.error) as error:
        print(f'PartyDeck Dying Light {label} DualSense: {error}', flush=True)
        try:
            send(output, [(1, key, 0) for key in BUTTONS.values()] + [(3, axis, 0) for axis in AXES])
        except OSError:
            pass


@contextmanager
def virtual_pad(node, label):
    # No exclusive grab: the original controller still provides HK+Start.
    # Close uinput on every exit path, even if the compositor fails to start.
    with open(node, 'rb', buffering=0) as source, open(
            '/dev/uinput', 'wb', buffering=0, opener=lambda path, _: os.open(path, os.O_WRONLY)) as output:
        state = snapshot(source.fileno())
        target = create(output.fileno())
        send(output, state)
        stop = threading.Event()
        worker = threading.Thread(target=forward, args=(source, output, stop, label), daemon=True)
        worker.start()
        try:
            yield target
        finally:
            stop.set()
            worker.join()
