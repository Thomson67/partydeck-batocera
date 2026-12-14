"""Exercise the two Pad2Key routes without physical controllers, uinput or user saves."""
import errno
import json
import math
import os
from contextlib import ExitStack, nullcontext
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_element_td2 as et
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, private_lan_enabled, profile_path, read_profile, save_profile, validate

# Check what the private display actually reports, not the host locale or
# a guessed mapping. Losing the display during the probe must be harmless.
for letters in ('aw', 'qz'):
    with patch('ctypes.CDLL') as load:
        x11 = load.return_value
        x11.XOpenDisplay.return_value = 123
        x11.XkbKeycodeToKeysym.side_effect = [ord(c) for c in letters]
        assert et.display_letters() == letters
        assert [c.args for c in x11.XkbKeycodeToKeysym.call_args_list] == [
            (123, 38, 0, 0), (123, 25, 0, 0)]
        x11.XCloseDisplay.assert_called_once_with(123)
with patch.object(et.subprocess, 'run') as probe:
    env = {'DISPLAY': ':2', 'XAUTHORITY': '/tmp/nested.auth'}
    assert et.pad_letters(None) == 'unknown'
    probe.assert_not_called()
    probe.return_value.stdout = 'aw\n'
    assert et.pad_letters(env) == 'aw'
    assert probe.call_args.kwargs['env'] == env
    probe.side_effect = et.subprocess.TimeoutExpired('probe', 2)
    assert et.pad_letters(env) == 'unknown'

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    rom = root / 'Element TD 2[Wine-9.17].wsquashfs'
    rom.touch()
    assert recipe_for(rom).adapter == et.ADAPTER
    assert et.matches(Path('ElementTD2.pc')) and et.matches(Path('Element Tower Defense 2.wine'))
    assert not et.matches(Path('Element TD 20.wine'))
    profile = defaults(rom)
    assert profile['adapter'] == et.ADAPTER and not profile['keyboard_player']
    assert profile[et.ADAPTER] == {'cursor_speed': 100, 'right_cursor_speed': 100,
                                   'controller_icons': True, 'horizontal_hud_scale': 100,
                                   'music_j1_only': True, 'private_lan': True}
    for old in ('native', 'fit', 'full'):
        settings = {'cursor_speed': 125, 'private_lan': False}
        assert et.validate({**settings, 'vertical_mode': old}) == {
            **settings, 'right_cursor_speed': 100, 'controller_icons': True,
            'horizontal_hud_scale': 100, 'music_j1_only': True}
    assert not private_lan_enabled(profile, 1)
    assert all(private_lan_enabled(profile, n) for n in (2, 3, 4))
    for bad in (False, {'controller_icons': 1},
                {'music_j1_only': 'yes'}, {'music_j1_only': 0},
                {'horizontal_hud_scale': 150.0}, {'horizontal_hud_scale': 200}, {'horizontal_hud_scale': '125'},
                {'cursor_speed': True}, {'cursor_speed': 120}, {'private_lan': 'yes'},
                {'right_cursor_speed': False}, {'right_cursor_speed': 100.0}, {'right_cursor_speed': 210}):
        try:
            validate({**profile, et.ADAPTER: bad}, rom)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    profile[et.ADAPTER]['music_j1_only'] = False
    for percent in et.HORIZONTAL_HUD_SCALES:
        profile[et.ADAPTER]['horizontal_hud_scale'] = percent
        save_profile(root, rom, profile)
        assert read_profile(root, rom)[et.ADAPTER] == profile[et.ADAPTER]
    for percent in et.RIGHT_SPEEDS:
        profile[et.ADAPTER].update(cursor_speed=150, right_cursor_speed=percent, private_lan=False)
        save_profile(root, rom, profile)
        assert read_profile(root, rom)[et.ADAPTER] == profile[et.ADAPTER]
    # Old settings must have no effect, even on the first launch after updating.
    # Loading a profile does not silently rewrite the user's file.
    path = profile_path(root, rom)
    for layout in ('auto', 'azerty', 'qwerty'):
        profile[et.ADAPTER]['controller_icons'] = layout == 'auto'
        old = {**profile[et.ADAPTER], 'keyboard_layout': layout, 'swap_aq': [True, False, False, True]}
        raw = json.dumps({**profile, et.ADAPTER: old})
        path.write_text(raw)
        loaded = read_profile(root, rom)
        assert loaded == profile and path.read_text() == raw
        save_profile(root, rom, loaded)
        assert json.loads(path.read_text()) == profile
    assert not private_lan_enabled(profile, 2)


def ioctl(fd, request, buf, mutable):
    if request == 0x80604518:
        return 0
    axis = request - 0x80184540
    if axis in et.HAT:
        if fd == 2:
            raise OSError(errno.EINVAL, 'D-pad buttons only')
        info = 0, -1, 1
    elif axis in (3, 4):
        if fd == 3:
            raise OSError(errno.EINVAL, 'no right stick')
        info = (0, 0, 0) if fd == 4 and axis == 4 else (0, -1000, 1000)
    elif axis in (2, 5):
        if fd == 2:
            raise OSError(errno.EINVAL, 'digital triggers only')
        info = {1: (0, 0, 255), 3: (0, 0, 0), 4: (128, 0, 255), 5: (-1000, -1000, 1000)}[fd]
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
    # Batocera can use Select as its hotkey. Holding it through a repeat
    # must not send Space, including when either part of the chord is released first.
    for first, last in ((314, 315), (315, 314)):
        for button, value in ((314, 1), (314, 2), (315, 1), (first, 0), (last, 0)):
            p1.event(1, button, value)
            assert not p1.actions()
    p1.event(1, 314, 1)
    assert not p1.actions()
    p1.event(1, 314, 0)
    assert p1.actions() == {'KEY_SPACE'} and not p2.actions()
    assert not p1.actions()
    p1.event(1, 314, 1)
    p1.event(0, 3, 0)
    assert p1.event(0, 0, 0) and not p1.actions()  # dropped events cancel Select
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

    # Independent ranges, dead zones, and speeds. The most deflected stick
    # takes control, without combining movements or affecting another player.
    pad = et.Pad(1)
    pad.event(3, 2, 255)
    pad.event(3, 5, 255)
    pad.event(3, 3, 170)
    assert pad.velocity(100, 200) == (0, 0)
    pad.event(3, 3, 1000)
    assert pad.velocity(100, 25) == (25, 0)
    assert pad.velocity(100, 0) == (0, 0)
    assert pad.velocity(100, 200) == (200, 0)
    assert p2.velocity(100, 200)[0] < 0
    pad.event(3, 3, 0)
    pad.event(3, 4, -1000)
    pad.event(3, 0, 220)
    assert pad.velocity(100, 25) == (0, -25)
    pad.event(3, 4, -400)
    assert pad.velocity(100, 200) == pad.velocity(100)
    pad.event(3, 3, 1000)
    pad.event(3, 4, 1000)
    assert math.isclose(math.hypot(*pad.velocity(100, 150)), 150)
    pad.event(0, 3, 0)
    assert pad.event(0, 0, 0) and pad.velocity(100, 150) == (0, 0)
    for fd in (3, 4):
        single = et.Pad(fd)
        single.event(3, 3, -1000)
        single.event(3, 0, 32767)
        assert not single.has_right and single.velocity(100, 200)[0] > 99

    analog, digital, signed = et.Pad(1), et.Pad(2), et.Pad(5)
    assert all(et.Pad(fd).zoom() == 0 for fd in range(1, 6))
    analog.event(3, 5, 80)
    assert analog.zoom() == 0
    analog.event(3, 5, 100)
    digital.event(1, 312, 1)
    signed.event(3, 2, 1000)
    assert (analog.zoom(), digital.zoom(), signed.zoom()) == (1, -1, -1)
    analog.event(3, 5, 80)  # pressure fluctuating near the press threshold
    assert analog.zoom() == 1 and not analog.actions()
    analog.event(3, 5, 30)
    assert analog.zoom() == 0
    digital.event(1, 313, 1)
    assert digital.zoom() == 0
    digital.event(1, 312, 0)
    assert digital.zoom() == 1
    digital.event(0, 3, 0)
    assert digital.event(0, 0, 0) and digital.zoom() == 0
    signed.event(3, 2, -1000)
    assert signed.zoom() == 0 and signed.velocity(100, 100) == (0, 0)

    # One player can use LB shortcuts while the other drags with Xbox A.
    first, second = et.Pad(1), et.Pad(2)
    first.event(1, 310, 1)
    assert first.actions() == set()
    second.event(1, 304, 1)
    for button, key in [(304, 'KEY_D'), (305, 'KEY_W'), (307, 'KEY_F'),
                        (308, 'KEY_N'), (311, 'KEY_E'), (318, 'KEY_P')]:
        first.event(1, button, 1)
        assert first.actions() == {key} and second.actions() == {'BTN_LEFT'}
        first.event(1, button, 0)
        assert first.actions() == set()
    second.event(1, 310, 1)
    assert second.actions() == {'BTN_LEFT'}
    second.event(1, 304, 0)
    assert second.actions() == set()
    first.event(3, 0, 255)
    movement = first.velocity(100)
    assert movement[0] > 0
    first.event(1, 317, 1)
    assert first.actions() == {'KEY_X'}
    first.event(1, 318, 1)
    assert first.actions() == {'KEY_P', 'KEY_X'} and first.velocity(100) == movement
    first.event(1, et.LB, 0)
    assert first.actions() == {'KEY_P', 'KEY_X'}  # no upgrade when releasing LB first
    first.event(1, et.R3, 0)
    first.event(1, et.R3, 1)
    assert first.actions() == {'KEY_U', 'KEY_X'}
    first.event(1, et.LB, 1)
    assert first.actions() == {'KEY_U', 'KEY_X'}  # don't select a second action mid-click


def held_combo(fd, request, buf, mutable):
    if request == 0x80604518:
        for button in (310, 304):
            buf[button // 8] |= 1 << (button % 8)
    return ioctl(fd, request, buf, mutable)


with patch.object(et.fcntl, 'ioctl', side_effect=held_combo):
    pad = et.Pad(1)
    assert pad.actions() == {'KEY_D'}
    pad.event(0, 3, 0)
    pad.event(1, 304, 0)
    assert pad.event(0, 0, 0) and pad.actions() == {'KEY_D'}
with patch.object(et.fcntl, 'ioctl', side_effect=ioctl):
    pad.event(0, 3, 0)
    assert pad.event(0, 0, 0) and pad.actions() == set()
    pad.event(1, 304, 1)
    assert pad.actions() == {'BTN_LEFT'}

wheel = et.Wheel()
assert wheel.change(1, 0) == 1
assert wheel.change(1, .2) == wheel.repeat(.34) == 0
assert wheel.repeat(.35) == 1 and wheel.repeat(.37) == 0
assert wheel.repeat(.48) == 1
assert wheel.change(-1, .5) == -1 and wheel.repeat(.61) == 0
assert wheel.change(0, .7) == 0 and wheel.repeat(20) == 0


def fake_device(index):
    d = object.__new__(et.Device)
    d.node = Path(f'/dev/input/event{index}')
    d.output = Mock()
    d.output.write.side_effect = len
    d.guard = Mock()
    d.guard.fileno.return_value = index
    return d


def packets(device):
    return [[event[2:] for event in et.EVENT.iter_unpack(item.args[0])]
            for item in device.output.write.call_args_list]


# Check the actual uinput bytes for two simultaneous drags in opposite directions.
k1, m1, k2, m2 = (fake_device(i) for i in range(10, 14))
c1, c2 = et.Controls('J1', Mock(), k1, m1, 100), et.Controls('J2', Mock(), k2, m2, 100)
assert not set(c1.nodes).intersection(c2.nodes)
busy = OSError(errno.EBUSY, 'held by Gamescope')
with patch.object(et.fcntl, 'ioctl', side_effect=busy):
    p1.event(1, 304, 1)
    p2.event(1, 305, 1)
    c1.send(p1.actions(), x1, y1)
    c2.send(p2.actions(), x2, y2)
    p2.event(1, 315, 1)
    c2.send(p2.actions())
    c1.send(p1.actions())  # no repeated button event on hold
    c1.send(set())
    assert c2.held == {'BTN_RIGHT', 'KEY_ESC'}
    c2.send(set())
    sync = (0, 0, 0)
    assert packets(m1) == [[(2, 0, x1), (1, 272, 1), sync], [(1, 272, 0), sync]]
    assert packets(m2) == [[(2, 0, x2), (1, 273, 1), sync], [(1, 273, 0), sync]]
    assert packets(k1) == []
    assert packets(k2) == [[(1, 1, 1), sync], [(1, 1, 0), sync]]

# No output without an exclusive grab, including after a compositor exit.
with patch.object(et.fcntl, 'ioctl', return_value=0) as grab:
    try:
        c1.start()
        raise AssertionError('started on an unclaimed device')
    except RuntimeError as error:
        assert 'Pad2Key' in str(error)
    assert [item.args for item in grab.call_args_list] == [(10, et.EVIOCGRAB, 1), (10, et.EVIOCGRAB, 0)]
    try:
        c1.send({'BTN_LEFT'}, 3, 0)
        raise AssertionError('sent to an unclaimed mouse')
    except OSError:
        pass
    assert len(packets(m1)) == 2

# Feed the real select/read loop. Ending the stream during a click must release it.
rfd, wfd = os.pipe()
with os.fdopen(rfd, 'rb', buffering=0) as stream:
    with os.fdopen(wfd, 'wb') as writer:
        writer.write(et.EVENT.pack(0, 0, 1, 304, 1) + et.SYN)
    mouse = fake_device(18)
    seat = et.Controls('J1', stream, fake_device(17), mouse, 100)
    with patch.object(et.fcntl, 'ioctl', side_effect=ioctl):
        seat.pad = et.Pad(1)
    with patch.object(et.fcntl, 'ioctl', side_effect=busy):
        seat.run()
    assert packets(mouse) == [[(1, 272, 1), sync], [(1, 272, 0), sync]]

# Right stick motion through the real input loop, including a held left click.
rfd, wfd = os.pipe()
with os.fdopen(rfd, 'rb', buffering=0) as stream:
    with os.fdopen(wfd, 'wb') as writer:
        writer.write(et.EVENT.pack(0, 0, 1, 304, 1) + et.EVENT.pack(0, 0, 3, 4, -1000) + et.SYN)
    mouse = fake_device(20)
    with patch.object(et, 'open', create=True, return_value=stream), \
         patch.object(et, 'Device', side_effect=[fake_device(19), mouse]), \
         et.controls(Path('j1'), Path('/dev/input/event6'),
                     et.validate({'cursor_speed': 150, 'right_cursor_speed': 50}), 1000, 540) as seat:
        assert seat.speed == 1050 and seat.right_speed == 350
        with patch.object(et.fcntl, 'ioctl', side_effect=ioctl):
            seat.pad = et.Pad(1)
        with patch.object(et.fcntl, 'ioctl', side_effect=busy), \
             patch.object(et.time, 'monotonic', side_effect=[0., 0., .02, .02]):
            seat.run()
        assert packets(mouse) == [[(1, 272, 1), sync], [(2, 1, -7), sync], [(1, 272, 0), sync]]

def report(*events):
    return b''.join(et.EVENT.pack(0, 0, *event) for event in events) + et.SYN


def grabbed_ioctl(fd, request, buf, mutable=True):
    if request == et.EVIOCGRAB:
        raise busy
    return ioctl(fd, request, buf, mutable)


# A single report can list a face button before LB. Release LB first,
# hold the button through a repeat, then check the next unmodified press.
reports = []
for button in (304, 305, 307, 308, 311, 318):
    reports.append(report((1, button, 1), (1, 310, 1)) + report((1, 310, 0))
                   + report((1, button, 2)) + report((1, button, 0)))
for button in (307, 308, 311, 317):
    reports.append(report((1, button, 1)) + report((1, button, 0)))
reports.append(report((1, 314, 1)) + report((1, 314, 0)))

# A and W are physical hotkeys in the game. A French text layout and old
# per-player overrides must not change any key press or release.
for player, layout in enumerate(('azerty', 'auto', 'qwerty', None), 1):
    options = et.defaults()
    if layout:
        options.update(keyboard_layout=layout, swap_aq=[True, False, False, True])
    stream = Mock()
    stream.fileno.return_value = player
    stream.read.side_effect = [*reports, report((1, 318, 1)), b'']  # unplug during Select pulse and R3
    with patch.dict(os.environ, {'DISPLAY': f':{player}', 'XKB_DEFAULT_LAYOUT': 'fr'}), \
         patch.object(et, 'open', create=True, return_value=nullcontext(stream)), \
         patch.object(et, 'Device', side_effect=[fake_device(23), fake_device(24)]), \
         patch.object(et.fcntl, 'ioctl', side_effect=grabbed_ioctl), \
         patch.object(et.select, 'select', return_value=([stream], [], [])), \
         patch.object(et.subprocess, 'run') as probe, \
         et.controls(Path(f'j{player}'), Path('/dev/input/event6'), options, 960, 1080) as seat, \
         patch.object(seat.worker, 'start'), patch.object(et.time, 'monotonic', return_value=1.):
        seat.start()
        seat.run()
        probe.assert_not_called()
        assert os.environ['XKB_DEFAULT_LAYOUT'] == 'fr'
    assert packets(seat.mouse) == [] and not seat.held
    keys = packets(seat.keyboard)
    assert keys[:-3] == [[(1, code, value), sync]
                         for code in (32, 17, 33, 49, 18, 25, 30, 46, 38, 45)
                         for value in (1, 0)]
    assert keys[-3:-1] == [[(1, 57, 1), sync], [(1, 22, 1), sync]]
    assert sorted(keys[-1][:-1]) == [(1, 22, 0), (1, 57, 0)]


# Run the translator with a stationary pointer. An analog + digital trigger
# sends one notch, then repeats without more events. Release wins over a tick.
stream = Mock()
stream.read.side_effect = [
    report((3, 5, 255), (1, 304, 1)) + report((1, 313, 1)),
    report((3, 5, 0)) + report((1, 313, 0)),
    report((3, 2, 255)) + report((3, 2, 0)),
    b'',
]
mouse = fake_device(22)
seat = et.Controls('J2', stream, fake_device(21), mouse, 100, 100)
with patch.object(et.fcntl, 'ioctl', side_effect=ioctl):
    seat.pad = et.Pad(1)
clock = [0.]
timeline = iter(((.01, True), (.11, False), (.21, False), (.31, False), (.36, False),
                 (.46, False), (.485, True), (.50, True), (.51, True)))


def poll(readers, writers, errors, timeout):
    now, readable = next(timeline)
    assert 0 <= timeout <= .1 and now <= clock[0] + timeout + 1e-6
    clock[0] = now
    return (readers if readable else [], [], [])


with patch.object(et.fcntl, 'ioctl', side_effect=busy), \
     patch.object(et.select, 'select', side_effect=poll), \
     patch.object(et.time, 'monotonic', side_effect=lambda: clock[0]):
    seat.run()
assert packets(mouse) == [[(2, 8, 1), (1, 272, 1), sync], [(2, 8, 1), sync],
                          [(2, 8, -1), sync], [(1, 272, 0), sync]]
assert packets(seat.keyboard) == []

# Select sends a single pulse. Preserve a concurrently held mouse button,
# ignore hardware repeats and release Space without needing another input.
stream.read.side_effect = [
    report((1, 314, 1), (1, 304, 1)), report((1, 314, 2)), report((1, 314, 0)),
    report((3, 0, 128)), report((1, 304, 0)),
    report((1, 314, 1)) + report((1, 315, 1)) + report((1, 314, 0)) + report((1, 315, 0)),
    b'',
]
seat = et.Controls('J1', stream, fake_device(23), fake_device(24), 100)
with patch.object(et.fcntl, 'ioctl', side_effect=ioctl):
    seat.pad = et.Pad(1)
clock = [0.]
timeline = iter(((.01, True), (.02, True), (.03, True), (.04, True), (.09, False),
                 (.10, True), (.11, True), (.12, True)))
with patch.object(et.fcntl, 'ioctl', side_effect=busy), \
     patch.object(et.select, 'select', side_effect=poll), \
     patch.object(et.time, 'monotonic', side_effect=lambda: clock[0]):
    seat.run()
assert packets(seat.keyboard) == [[(1, 57, 1), sync], [(1, 57, 0), sync]]
assert packets(seat.mouse) == [[(1, 272, 1), sync], [(1, 272, 0), sync]]

# Check the two device classes, discovery by sysname and cleanup on partial setup.
def setup(fd, request, arg=0, mutable=False):
    if request == et.UI_GET_SYSNAME_64:
        arg[:8] = b'input456'
    return 0


for kind in ('MOUSE', 'KEYBOARD'):
    with tempfile.TemporaryDirectory() as folder, ExitStack() as resources:
        handles = [tempfile.TemporaryFile(dir=folder), tempfile.TemporaryFile(dir=folder)]
        with patch.object(et, 'open', create=True, side_effect=handles), \
             patch.object(et.fcntl, 'ioctl', side_effect=setup) as calls, \
             patch.object(et, 'event_node', return_value=Path('/dev/input/event41')) as locate:
            item = et.Device(resources, 'J1', kind)
            locate.assert_called_once_with('input456', kind)
            assert item.node == Path('/dev/input/event41')
            codes = {c.args[2] for c in calls.call_args_list if c.args[1] == et.UI_SET_KEYBIT}
            if kind == 'MOUSE':
                assert codes == {272, 273, 274}
                assert {c.args[2] for c in calls.call_args_list if c.args[1] == et.UI_SET_RELBIT} == {0, 1, 8}
            else:
                assert set(et.KEYS.values()) <= codes and not codes.intersection(et.MOUSE.values())
                assert set(range(1, 32)) <= codes
    assert all(handle.closed for handle in handles)

with tempfile.TemporaryFile() as stream, tempfile.TemporaryFile() as output:
    with patch.object(et, 'open', create=True, side_effect=[stream, output]), \
         patch.object(et.fcntl, 'ioctl', side_effect=setup), \
         patch.object(et, 'event_node', side_effect=OSError('udev')):
        try:
            with et.controls(Path('j1'), Path('/dev/input/event6'), et.defaults(), 1920, 540):
                raise AssertionError('node was unavailable')
        except RuntimeError as error:
            assert 'udev' in str(error)
        assert stream.closed and output.closed

print('Element TD 2 — mappings, exclusive input, independent cursors and cleanup OK')
