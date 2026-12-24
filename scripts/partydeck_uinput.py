"""Shared Linux evdev/uinput layouts and udev readiness checks."""
import os
from pathlib import Path
import struct
import time

EVENT = struct.Struct('@llHHi')
ABSINFO = struct.Struct('=6i')


# Linux uinput v5, as shipped on x86_64 Batocera. UI_GET_SYSNAME identifies
# exactly the device we created, even if a real mouse is plugged in meanwhile.
SETUP = struct.Struct('=HHHH80sI')
UI_DEV_SETUP, UI_DEV_CREATE, UI_GET_SYSNAME_64 = 0x405c5503, 0x5501, 0x8040552c
UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_RELBIT = 0x40045564, 0x40045565, 0x40045566
EVIOCGRAB = 0x40044590
SYN = EVENT.pack(0, 0, 0, 0, 0)


def dualsense_model(path):
    """Identify the assigned evdev pad by Sony IDs on USB and Bluetooth."""
    try:
        vendor, product = (int((path/'id'/key).read_text().strip(), 16)
                           for key in ('vendor', 'product'))
    except (OSError, ValueError):
        return None
    if vendor == 0x054c:
        return {0x0ce6: 'DualSense', 0x0df2: 'DualSense Edge'}.get(product)
    return None


def event_node(sysname, category):
    source = Path('/sys/class/input') / sysname
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        for path in source.glob('event[0-9]*'):
            node = Path('/dev/input') / path.name
            try:
                number = node.stat().st_rdev
                data = Path('/run/udev/data') / f'c{os.major(number)}:{os.minor(number)}'
                if f'E:ID_INPUT_{category}=1' in data.read_text().splitlines():
                    return node
            except FileNotFoundError:
                pass  # devtmpfs and udev may not have published the node yet.
        time.sleep(.025)
    raise OSError(f'udev {sysname} ID_INPUT_{category}')
