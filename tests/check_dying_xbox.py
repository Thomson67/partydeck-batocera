"""Synthetic Linux DualSense packets. No physical pad or /dev/uinput required."""
from contextlib import redirect_stdout
import io
import os
import struct
from pathlib import Path
import sys
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dying_xbox as xbox

for mode in ('0', 'yes', '1'):
    with patch.dict(os.environ, PARTYDECK_DYING_DEBUG=mode), redirect_stdout(io.StringIO()) as output:
        bridge = xbox.XInput(bytearray(36), 'J1')
        bridge.data[32] = 7
        for _ in range(2):
            bridge.publish([(1, 304, 1)])
            bridge.report()
        assert len(output.getvalue().splitlines()) == (4 if mode == '1' else 0)

setup = {}
axes = {}
keys = []


def ioctl(fd, request, data=None, mutate=False):
    if request == xbox.UI_DEV_SETUP:
        setup['device'] = xbox.SETUP.unpack(data)
    elif request == xbox.UI_ABS_SETUP:
        axis, _, low, high, *_ = xbox.ABS_SETUP.unpack(data)
        axes[axis] = low, high
    elif request == xbox.UI_SET_KEYBIT:
        keys.append(data)
    elif request == xbox.UI_GET_SYSNAME_64:
        data[:8] = b'input252'
    elif request == 0x80604518:
        data[308 // 8] |= 1 << (308 % 8)  # square
    elif request >= 0x80184540:
        axis = request - 0x80184540
        value = 128 if axis in xbox.STICKS else 0
        low, high = (-1, 1) if axis >= 16 else (0, 255)
        xbox.ABSINFO.pack_into(data, 0, value, low, high, 0, 0, 0)


with patch.object(xbox.fcntl, 'ioctl', ioctl), patch.object(xbox, 'event_node') as lookup:
    xbox.create(1)
    lookup.assert_called_once_with('input252', 'JOYSTICK')
    assert setup['device'][:4] == (3, 0x045e, 0x028e, 0x114)
    assert sorted(keys) == [304, 305, 307, 308, 310, 311, 314, 315, 316, 317, 318]
    assert len(axes) == 8
    for axis in (0, 1, 3, 4):
        assert axes[axis] == (-32768, 32767)
        assert [xbox.axis_value(axis, v) for v in (0, 127, 128, 255)] == [-32768, 0, 0, 32767]
    assert axes[2] == axes[5] == (0, 255)
    assert axes[16] == axes[17] == (-1, 1)
    state = xbox.snapshot(1)
    assert [event for event in state if event[2]] == [(1, 307, 1)]

    def packet(*events):
        return b''.join(xbox.EVENT.pack(0, 0, *event) for event in events) + xbox.SYN

    # Exercise synchronization, duplicate digital triggers, touchpad keys,
    # key repeat, recovery after SYN_DROPPED and neutral state on unplug.
    raw = packet((1, 304, 1), (1, 305, 1), (1, 307, 1), (1, 308, 1),
                 (3, 16, -1), (3, 17, 1), (3, 2, 255), (3, 5, 147),
                 (1, 312, 1), (1, 313, 1), (1, 330, 1), (1, 304, 2))
    raw += packet((1, 304, 0), (3, 4, 255), (3, 0, 127))
    raw += packet((1, 305, 0), (0, 3, 0), (1, 308, 0))
    rd, wr = os.pipe()
    output = io.BytesIO()
    os.write(wr, raw)
    os.close(wr)
    with os.fdopen(rd, 'rb', buffering=0) as source:
        xbox.forward(source, output, threading.Event(), 'J2')
    expected = packet((1, 304, 1), (1, 305, 1), (1, 308, 1), (1, 307, 1),
                      (3, 16, -1), (3, 17, 1), (3, 2, 255), (3, 5, 147))
    expected += packet((1, 304, 0), (3, 4, 32767), (3, 0, 0))
    expected += packet(*state) + packet(*[(kind, code, 0) for kind, code, _ in state])
    assert output.getvalue() == expected
    # Match the 36-byte Windows frame and make sure releasing buttons,
    # duplicate states and hotplug recovery stay local to the assigned seat.
    first, second = [xbox.XInput(bytearray(36), seat) for seat in ('J1', 'J2')]
    def read(bridge):
        magic, seq = struct.unpack_from('<4sI', bridge.data)
        assert magic == b'PDX1'
        return (seq, *struct.unpack_from('<HBBhhhh', bridge.data, 8 + 12 * (seq & 1)))
    first.publish(state)
    assert read(first) == (1, 0x4000, 0, 0, 0, 0, 0, 0)
    second.publish([(1, 304, 1), (3, 17, -1), (3, 16, 1), (3, 2, 255), (3, 5, 147),
                    (3, 0, -32768), (3, 1, -32768), (3, 3, 32767), (3, 4, 32767)])
    assert read(second) == (1, 0x1009, 255, 147, -32768, 32767, 32767, -32768)
    second.publish([(1, 304, 0), (3, 17, 1), (3, 16, -1), (1, 317, 1)])
    second.publish([(1, 317, 1), (1, 316, 1)])
    assert read(second) == (2, 0x46, 255, 147, -32768, 32767, 32767, -32768)
    assert read(first)[1] == 0x4000
    rd, wr = os.pipe()
    os.write(wr, raw)
    os.close(wr)
    with os.fdopen(rd, 'rb', buffering=0) as source:
        xbox.forward(source, io.BytesIO(), threading.Event(), 'J2', second)
    assert read(second)[1:] == (0, 0, 0, 0, 0, 0, 0)
print('Dying Light: Xbox capabilities, DualSense buttons, D-pad, sticks, triggers and resync verified.')
