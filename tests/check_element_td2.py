"""Exercise the two Pad2Key routes without a controller, X server or user saves."""
import errno
import math
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import call, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_element_td2 as et
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, private_lan_enabled, read_profile, save_profile, validate

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    rom = root / 'Element TD 2[Wine-9.17].wsquashfs'
    rom.touch()
    assert recipe_for(rom).adapter == et.ADAPTER
    assert et.matches(Path('ElementTD2.pc')) and et.matches(Path('Element Tower Defense 2.wine'))
    assert not et.matches(Path('Element TD 20.wine'))
    profile = defaults(rom)
    assert profile['adapter'] == et.ADAPTER and not profile['keyboard_player']
    assert profile[et.ADAPTER] == {'cursor_speed': 100, 'private_lan': True}
    assert not private_lan_enabled(profile, 1)
    assert all(private_lan_enabled(profile, n) for n in (2, 3, 4))
    for bad in (False, {'cursor_speed': True}, {'cursor_speed': 120}, {'private_lan': 'yes'}):
        try:
            validate({**profile, et.ADAPTER: bad}, rom)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    profile[et.ADAPTER].update(cursor_speed=150, private_lan=False)
    save_profile(root, rom, profile)
    assert read_profile(root, rom)[et.ADAPTER] == profile[et.ADAPTER]
    assert not private_lan_enabled(profile, 2)


def ioctl(fd, request, buf, mutable):
    if request == 0x80604518:
        return 0
    axis = request - 0x80184540
    if axis in et.HAT:
        if fd == 2:
            raise OSError(errno.EINVAL, 'D-pad buttons only')
        info = 0, -1, 1
    else:
        assert axis in (0, 1)
        info = (128, 0, 255) if fd == 1 else (0, -32768, 32767)
    et.ABSINFO.pack_into(buf, 0, *info, 0, 0, 0)
    return 0


with patch.object(et.fcntl, 'ioctl', side_effect=ioctl):
    p1, p2 = et.Pad(1), et.Pad(2)
    for pad in (p1, p2):
        assert pad.velocity(100) == (0, 0) and pad.actions() == set()
    for axis, value, button, key in [(16, -1, 546, 'KEY_LEFT'), (16, 1, 547, 'KEY_RIGHT'),
                                     (17, -1, 544, 'KEY_UP'), (17, 1, 545, 'KEY_DOWN')]:
        p1.event(3, axis, value)
        p2.event(1, button, 1)
        assert p1.actions() == p2.actions() == {key}
        p1.event(3, axis, 0)
        p2.event(1, button, 0)
    p1.event(1, 315, 1)
    assert p1.actions() == {'KEY_ESC'} and p2.actions() == set()
    p1.event(1, 316, 1)
    assert p1.actions() == set()
    p1.event(0, 3, 0)  # SYN_DROPPED, then recover from the device on SYN_REPORT
    p1.event(1, 304, 1)
    assert p1.event(0, 0, 0) and p1.actions() == set()
    p1.event(3, 0, 139)
    assert p1.velocity(100) == (0, 0)
    p1.event(3, 0, 200)
    assert 0 < p1.velocity(100)[0] < 50
    p1.event(3, 0, 255)
    p2.event(3, 0, -32768)
    assert math.isclose(math.hypot(*p1.velocity(100)), 100)
    pointers = et.Pointer(), et.Pointer()
    (x1, y1), (x2, y2) = [ptr.step(pad.velocity(800), .02) for ptr, pad in zip(pointers, (p1, p2))]
    assert 0 < x1 == -x2 <= 16 and y1 == y2 == 0
    slow = et.Pointer()
    assert sum(slow.step((10., 0.), .025)[0] for _ in range(4)) == 1

# These are different X connections even when both players click at once.
x, test = Mock(), Mock()
x.XOpenDisplay.side_effect = [11, 12]
x.XKeysymToKeycode.return_value = 55
test.XTestQueryExtension.return_value = 1
with patch.object(et.C, 'CDLL', side_effect=[x, test, x, test]):
    d1, d2 = et.Display(':1'), et.Display(':2')
    assert x.XOpenDisplay.call_args_list == [call(b':1'), call(b':2')]
    p1.event(1, 304, 1)
    p2.event(1, 305, 1)
    d1.send(p1.actions(), x1, y1)
    d2.send(p2.actions(), x2, y2)
    p2.event(1, 315, 1)
    d2.send(p2.actions())
    d1.send(p1.actions())  # holding the button must not produce another click
    d1.close()
    assert d2.held == {'BTN_RIGHT', 'KEY_ESC'}
    d2.close()
    assert test.XTestFakeButtonEvent.call_args_list == [
        call(11, 1, True, 0), call(12, 3, True, 0), call(11, 1, False, 0), call(12, 3, False, 0)]
    assert test.XTestFakeRelativeMotionEvent.call_args_list == [call(11, x1, 0, 0), call(12, x2, 0, 0)]
    assert test.XTestFakeKeyEvent.call_args_list == [call(12, 55, True, 0), call(12, 55, False, 0)]
    assert x.XCloseDisplay.call_args_list == [call(11), call(12)]

player = Path('/runtime/game/j2')
# Split a frame at a read boundary. The first click is visible only after
# SYN_REPORT. Disconnecting with another click held must still close the display.
stream = Mock()
stream.fileno.return_value = 1
syn = et.EVENT.pack(0, 0, 0, 0, 0)
stream.read.side_effect = [
    et.EVENT.pack(0, 0, 1, 304, 1),
    syn + et.EVENT.pack(0, 0, 1, 304, 0) + syn + et.EVENT.pack(0, 0, 1, 305, 1) + syn,
    b'']
with patch.dict(os.environ, DISPLAY=':2', PARTYDECK_PRIVATE_PLAYER=str(player),
                PARTYDECK_PLAYER_WIDTH='960', PARTYDECK_PLAYER_HEIGHT='1080'), \
     patch.object(et, 'open', create=True) as device, patch.object(et, 'Display') as display, \
     patch.object(et.fcntl, 'ioctl', side_effect=ioctl), patch.object(et.signal, 'signal'), \
     patch.object(et.select, 'select', return_value=([stream], [], [])):
    device.return_value.__enter__.return_value = stream
    et.run('/dev/input/event6', 100)
    device.assert_called_once_with('/dev/input/event6', 'rb', buffering=0)
    display.assert_called_once_with(':2')
    assert [item.args[0] for item in display.return_value.send.call_args_list] == [
        set(), set(), set(), {'BTN_LEFT'}, set(), {'BTN_RIGHT'}, {'BTN_RIGHT'}]
    display.return_value.close.assert_called_once()

with patch.dict(os.environ, DISPLAY=':2', PARTYDECK_PRIVATE_PLAYER=str(player)), \
     patch.object(et.subprocess, 'Popen') as launch, patch.object(et.select, 'select') as ready:
    os.environ.pop(et.PAD, None)
    with et.controls(player, et.defaults()):
        launch.assert_not_called()
    proc = launch.return_value
    proc.poll.return_value = None
    proc.stdout.readline.return_value = b'ready\n'
    ready.return_value = [proc.stdout], [], []
    os.environ[et.PAD] = '/dev/input/event6'
    with et.controls(player, dict(cursor_speed=125)):
        assert launch.call_args.args[0][-2:] == ['/dev/input/event6', '125']
        assert et.PAD not in os.environ
    proc.terminate.assert_called_once()
    proc.wait.assert_called_once()
    os.environ[et.PAD] = '/dev/input/event6'
    ready.return_value = [], [], []
    try:
        with et.controls(player, et.defaults()):
            raise AssertionError('missing startup handshake')
    except RuntimeError as error:
        assert 'Pad2Key' in str(error)
    assert proc.terminate.call_count == 2

print('Element TD 2 — catalogue, profiles, independent inputs and lifecycle OK')
