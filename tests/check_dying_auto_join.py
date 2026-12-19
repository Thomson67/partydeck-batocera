"""Private Dying Light quick join: scene ownership, visual gates and reversed host."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import socket
import sys
import time
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dying_join as join
import partydeck_dying_light as dl
from partydeck_lan import Link
from partydeck_dying_hud import HUD_FILE, SKIN_FILE, TUTORIAL_FILE

for count in range(1, 6):
    for host in range(1, 5):
        settings = dict(dl.DEFAULTS, auto_join=True, host_player=host)
        assert dl.auto_join_enabled(settings, count) == (2 <= count <= 4 and host <= count)
        assert not dl.auto_join_enabled(dict(settings, private_lan=False), count)
        assert not dl.auto_join_enabled(dict(settings, auto_join=False), count)


for language in dl.LANGUAGES:
    for host in (1, 2):
        settings = dl.validate(dict(dl.DEFAULTS, auto_join=True, host_player=host, language=language))
        assert dl.auto_join_enabled(settings, 2)


def scene(stage, wrap=False):
    name, path, kind, color = join.CONTROLS[stage]
    if wrap:
        path = 'health_wrap/' + path
    child = ''
    for key in reversed(path.split('/')):
        visual = '<Visual>ButtonMainNewV</Visual>' if key.startswith('B_') else ''
        child = (f'<AdvGroup><Properties><Id>{key}</Id><Height>54</Height>'
                 f'<ClassOverride>{kind}</ClassOverride>{visual}</Properties>{child}</AdvGroup>')
    data = (f'<XuiCanvas><XuiScene><Properties><Id>{name}</Id><Width>1280</Width>'
            f'<Height>720</Height></Properties>{child}</XuiScene></XuiCanvas>')
    return Path('Data0.pak'), data.encode()


times = {'Normal': 0, 'EndFocusSel': 83, 'NormalDisable': 84, 'FocusDisable': 89, 'EndFocusDisable': 93}
frames_extra = dict(Focus=21, EndFocus=24, KillFocus=25, FocusSel=75)
frames = ''.join(f'<NamedFrame><Name>{name}</Name><Time>{time}</Time></NamedFrame>'
                 for name, time in {**times, **frames_extra}.items()).encode()
original = (b'<XuiVisual><Properties><Id>ButtonMainNewV</Id><Height>54</Height></Properties>'
            b'<AdvGroup><Properties><Id>grp</Id></Properties><FocusBackground/>'
            b'<Timelines><NamedFrames>' + frames + b'</NamedFrames></Timelines>'
            b'</AdvGroup><Timelines></Timelines></XuiVisual>')
skin = b'<XuiCanvas>' + original + b'<OriginalList/></XuiCanvas>'
files = {HUD_FILE: scene('play'), join.PAUSE_FILE: scene('pause'), join.MATCH_FILE: scene('quick'),
         SKIN_FILE: (Path('Data0.pak'), skin)}
for key, name in join.DIALOGS.items():
    files[key] = (Path('Data0.pak'), (
        f'<XuiCanvas><XuiScene><Properties><Id>{name}</Id><Width>1280</Width><Height>720</Height>'
        '</Properties><XuiGroup><Properties><Id>G_Content</Id></Properties></XuiGroup>'
        '<Timelines></Timelines></XuiScene></XuiCanvas>').encode())
# Match the affirmative control only. An OK-only notice must stay untouched.
yes = ('<AdvButton><Properties><Id>ButtonYes</Id><Height>38</Height>'
       '<ClassOverride>UIDialogButton</ClassOverride><Visual>ButtonDialogV</Visual>'
       '<UnfocusedInput>true</UnfocusedInput></Properties></AdvButton>')
for part in reversed(join.YES_PATH.split('/')[:-1]):
    yes = f'<AdvGroup><Properties><Id>{part}</Id></Properties>{yes}</AdvGroup>'
path, dialog = files[join.YESNO_FILE]
assert join.marker(join.DIALOG_COLOR, 8, 8, 50, x=70) in join.mark_dialog(dialog, join.DIALOGS[join.YESNO_FILE])
files[join.YESNO_FILE] = path, dialog.replace(b'<Timelines>', yes.encode()+b'<Timelines>')
overrides = {HUD_FILE: scene('play', True),
             TUTORIAL_FILE: (Path('Data3.pak'), files[TUTORIAL_FILE][1].replace(
                 b'</XuiGroup>', b'<AdjustedText/></XuiGroup>')),
             SKIN_FILE: (Path('Data3.pak'), skin.replace(b'OriginalList', b'AdjustedList'))}
host = join.marked_scenes(files, overrides, 'host')
guest_files = join.marked_scenes(files, overrides, 'guest')
assert host == guest_files and set(guest_files) == set(files)
assert guest_files[TUTORIAL_FILE] == host[TUTORIAL_FILE] and b'AdjustedText' in host[TUTORIAL_FILE][1]
assert len(ET.fromstring(host[TUTORIAL_FILE][1]).findall('XuiScene/XuiGroup/MyImage')) == 5
assert host[HUD_FILE] == guest_files[HUD_FILE] and b'health_wrap' in host[HUD_FILE][1]
for key, (_, data) in guest_files.items():
    assert b'PartyDeckJoin' not in files[key][1]
    assert len(ET.fromstring(data).findall('.//MyImage')) == (10 if key in (SKIN_FILE, join.YESNO_FILE) else 5)
assert guest_files[SKIN_FILE][0] == Path('Data3.pak') and b'AdjustedList' in guest_files[SKIN_FILE][1]
assert b'OriginalList' in join.marked_scenes(files, {}, 'guest')[SKIN_FILE][1]
assert original in guest_files[SKIN_FILE][1]
visuals = {v.findtext('Properties/Id'): v for v in ET.fromstring(guest_files[SKIN_FILE][1]).findall('XuiVisual')}
for stage, key in [('pause', join.PAUSE_FILE), ('quick', join.MATCH_FILE)]:
    scene_root = ET.fromstring(guest_files[key][1])
    assert [v.text for v in scene_root.iter('Visual')] == [join.VISUALS[stage]]
    group = visuals[join.VISUALS[stage]].find('AdvGroup')
    assert [n.tag for n in group] == ['Properties', 'FocusBackground'] + ['MyImage']*5 + ['Timelines']
    assert group.findtext('MyImage/Properties/Height') == '8'
    assert group.findall('MyImage')[2].findtext('Properties/Color') == '0xff' + join.DISABLED_COLOR
    focus = group.find('Timelines/Timeline[Id="PartyDeckJoin1"]')
    assert [int(k.findtext('Time')) for k in focus.findall('KeyFrame')
            if k.findtext('Prop') == '0xffffffff'] == [21, 24, 75, 83]
    track = group.find('Timelines/Timeline[Id="PartyDeckJoin2"]')
    assert track.findtext('TimelineProp') == 'Color'
    assert [(int(k.findtext('Time')), k.findtext('Prop')) for k in track.findall('KeyFrame')] == [
        (time, '0xff' + (join.CONTROLS[stage][3] if time < 84 else join.DISABLED_COLOR)) for time in times.values()]
for broken in ({HUD_FILE: files[HUD_FILE]}, dict(files, **{join.MATCH_FILE: scene('pause')}),
               {k: v for k, v in files.items() if k != SKIN_FILE},
               {k: v for k, v in files.items() if k != TUTORIAL_FILE},
               dict(files, **{join.PAUSE_FILE: (Path('Data0.pak'),
                                               files[join.PAUSE_FILE][1].replace(b'ButtonMainNewV', b'Other'))})):
    try:
        join.marked_scenes(broken, overrides, 'guest')
    except ValueError:
        pass
    else:
        raise AssertionError('unsafe partial join')
for broken in (skin.replace(b'54', b'60'), skin.replace(original, original*2), guest_files[SKIN_FILE][1],
               skin.replace(b'FocusDisable', b'Other'), skin.replace(b'KillFocus', b'Unknown'), skin.replace(b'>84<', b'>81<')):
    try:
        join.button_visuals(broken)
    except ValueError:
        pass
    else:
        raise AssertionError('unknown menu skin accepted')


def strip(stage, pixels, opacity=1):
    focused = stage.endswith('_focus')
    stage = stage.removesuffix('_focus')
    if stage in ('yesno', 'confirm'):
        root = ET.fromstring(guest_files[join.YESNO_FILE][1]).find('XuiScene')
        if stage == 'confirm':
            root = root.find('.//AdvButton')
    elif stage in join.VISUALS:
        root = visuals[join.VISUALS[stage]]
    elif stage == 'dialog':
        root = ET.fromstring(guest_files[TUTORIAL_FILE][1])
    elif stage == 'disabled':
        root = visuals[join.VISUALS['pause']]
    else:
        name = stage.split('_')[0]
        root = ET.fromstring(join.mark(scene(name)[1], name))
    values = root.findall(('./' if stage == 'yesno' else './/')+'MyImage/Properties/Color')
    colors = [v.text[-6:] for v in values]
    if stage in join.VISUALS:
        colors[2] = root.findtext('AdvGroup/Timelines/Timeline[Id="PartyDeckJoin2"]/KeyFrame/Prop')[-6:]
    if focused:
        colors[1] = root.findtext('AdvGroup/Timelines/Timeline[Id="PartyDeckJoin1"]/KeyFrame[Time="21"]/Prop')[-6:]
    return b''.join((bytes(round(v*opacity) for v in bytes.fromhex(c)[::-1])+b'\xff')*pixels for c in colors)


stride = 960*4
for stage in join.PATTERNS.keys() - {'yesno', 'confirm'}:
    for size in (3, 4, 6, 9, 15):
        marker = strip(stage, size, .75)
        row = (bytes(80) + marker).ljust(stride, b'\0')
        data = bytes(stride*3) + row*4
        point = join.check_frame(data, stride, stage)
        assert point and point[0] == 20+size*5//2
        assert point[1] == (5 + round(size*5*21/45) if stage in join.VISUALS else 5)
        assert not join.check_frame(row, stride, stage)
        assert not join.check_frame(data+data, stride, stage)
        for other in join.PATTERNS.keys() - {stage}:
            assert not join.locate(join.indexed(data), stride//4, other)
assert not join.check_frame(bytes(stride*28), stride, 'pause')

# Render both the menu and the button into one 960-wide BGRX buffer.
# Account for the 0.8 stack scale and non-integer band width (5.4 px).
for stage in join.VISUALS:
    frame = bytearray(stride*120)
    colors = strip(stage, 1)
    row = b''.join(colors[i*4:i*4+4]*(round((i+1)*5.4)-round(i*5.4)) for i in range(5))
    for y, line in ((43, strip(stage+'_menu', 5)), (82, row)):
        for dy in range(5):
            pos = (y+dy)*stride + 110*4
            frame[pos:pos+len(line)] = line
    assert join.check_frame(frame, stride, stage+'_menu') == (122, 45)
    assert join.check_frame(frame, stride, stage) == (123, 97)


def picture(*markers):
    return b''.join((bytes(80) + strip(name, 5)).ljust(stride, b'\0')*4 for name in markers)


def notice_frame(width, height, zoom):
    # Synthetic feed line. Same word bounds as the French LAN notice.
    pitch = min(width/960, height/540)
    x = round(width/2 - 405.75*pitch)
    y = round(height*.73) - round(13*pitch*zoom)
    row_bytes = width*2
    data = bytearray(row_bytes*(height*5//6))
    for line in range(round(12.33*pitch*zoom)):
        spans = [(0, 2)]
        if line == 4:
            spans.extend([(5, 29), (34, 84), (88, 114), (126, 159), (164, 184)])
            spans.append((118, 121))
        for left, right in spans:
            start = row_bytes*(y+line) + x*4
            a, b = (start + 4*round(v*pitch*zoom) for v in (left, right))
            data[a:b] = b'\xff'*(b-a)
    return data


for w, h in ((960, 1080), (1920, 540), (2560, 720), (3840, 1080)):
    for zoom in (1, 1.6, 2):
        data = notice_frame(w, h, zoom)
        # A notification, even the former French match, is never a HUD.
        assert join.check_frame(data, w*2, 'play', (w, h)) is None
        line = strip('play', 5)
        for offset in (0, w*2):
            data[offset:offset+len(line)] = line
        assert join.check_frame(data, w*2, 'play', (w, h))
        for veto, reason in [('pause_menu', 'menu'), ('dialog', 'dialog')]:
            line = strip(veto, 5)
            data[0:len(line)] = line
            assert join.check_frame(data, w*2, 'play', (w, h)) == reason

# Faded health indicator on a bright wall in the lower 1920 x 540 seat.
faded = bytearray(stride*450)
line = b''.join(bytes([b, g, r, 0])*5 for r, g, b in
                [(159, 201, 184), (252, 184, 223), (231, 213, 196), (243, 164, 202), (174, 215, 203)])
for y in (26, 27):
    i = y*stride + 550*4
    faded[i:i+len(line)] = line
    assert bool(join.check_frame(faded, stride, 'play', (1920, 540))) == (y == 27)
faded[i+40:i+60] = bytes(20)
assert not join.check_frame(faded, stride, 'play', (1920, 540))
for y in (58, 59):
    i = y*stride + 27*4
    faded[i:i+len(line)] = line
point = join.check_frame(faded, stride, 'play', (1920, 540))
assert point and 34 < point[0] < 44 and point[1] == 59


for stage in join.CONTROLS:
    assert join.check_frame(picture(stage, 'dialog'), stride, stage) == 'dialog'
    assert join.check_frame(picture('dialog', stage, 'dialog'), stride, stage) == 'dialog'
for stage in join.VISUALS:
    assert join.check_frame(picture('disabled', stage + '_menu'), stride, stage) == 'disabled'
    for visible in (stage, stage + '_menu', stage + '_focus'):
        assert join.check_frame(picture('play', visible), stride, 'play') == (
            'matchmaking' if stage == 'quick' else 'menu')
assert join.check_frame(picture('play', 'disabled'), stride, 'play') == 'menu'


def connected_seats():
    host = Mock(window='1', blocked=None)
    guest = Mock(window='2', blocked=None, direct_keys=False)
    return host, guest


def menu_target(tag, guest, x=70):
    if tag == 'confirm' and any(c.args[0] == 'confirm' for c in guest.activate.call_args_list):
        return None
    return ('2', x, 40, True) if tag in join.VISUALS else ('2', x, 40)


def ports():
    return True, True


def run_trial(host, guest, active=True):
    now = 0

    def wait(seconds):
        nonlocal now
        now += seconds

    return join.attempt(host, guest, lambda: active, wait=wait, network=ports, clock=lambda: now)


def trial(stages, ready=True, active=True):
    host, guest = connected_seats()
    host.observe.return_value = ('1', 18, 30) if ready else None
    guest.observe.side_effect = lambda tag: menu_target(tag, guest) if tag in stages else None
    result = run_trial(host, guest, active)
    host.activate.assert_not_called()
    return result, [c.args[0] for c in guest.activate.call_args_list]


all_steps = ['play', 'pause', 'quick', 'confirm']
assert trial(all_steps) == (True, all_steps)
assert trial(all_steps, ready=False) == (False, [])
assert trial(all_steps, active=False) == (False, [])
assert trial(['play', 'quick']) == (False, ['play', 'play'])
assert trial(['play', 'pause']) == (False, ['play', 'pause'])
with patch.object(join, 'log') as log:
    assert trial(['play', 'pause_menu']) == (False, ['play'])
    assert 'menu visible, button not detected' in log.call_args.args[0]
    assert trial(['play']) == (False, ['play', 'play'])
    assert 'guest HUD still visible' in log.call_args.args[0]

# The host can hide its health indicator after Escape. Menu animations may move
# a button a couple of pixels. Only a verified target on the original guest is safe.
host, guest = connected_seats()
# Two probes per second, then a second sample and a final guest recheck.
delay = ['play'] * (2 * join.LAN_GRACE + join.PLAY_SAMPLES + 1)
short = ['play'] * (2 * join.STARTUP_GRACE + join.PLAY_SAMPLES + 1)
retry_delay = ['play'] * (2 * join.RETRY_GRACE + join.PLAY_SAMPLES + 1)
host.observe.side_effect = [('1', 18, 30)]*(len(delay)-1) + [None]
guest.observe.side_effect = lambda tag: menu_target(tag, guest, 70 + (guest.observe.call_count % 3))
guest.activate.side_effect = [True, False, True, True, True]
assert run_trial(host, guest)
assert host.observe.call_count == len(delay)-1
assert [c.args[0] for c in guest.activate.call_args_list] == ['play', 'pause', 'pause', 'quick', 'confirm']
assert not join.same_target(('2', 35, 40), ('3', 35, 40))
assert not join.same_target(('2', 35, 40), ('2', 35, 55))
_, guest = connected_seats()
host.observe.side_effect = None
host.observe.return_value = ('1', 18, 30)
guest.observe.side_effect = lambda tag: ('2' if tag == 'play' else '3', 30, 40)
assert not run_trial(host, guest)
assert guest.activate.call_count == 1
_, guest = connected_seats()
guest.observe.return_value = ('2', 70, 40)
guest.activate.side_effect = [True, False, False]
assert not run_trial(host, guest)
assert guest.activate.call_count == 3
_, guest = connected_seats()
guest.observe.return_value = ('2', 70, 40)
guest.activate.side_effect = join.subprocess.TimeoutExpired('xdotool', 1)
assert not run_trial(host, guest)
assert guest.activate.call_count == 1

seat = join.Seat({})
with patch.object(seat, 'x', return_value='133'):
    assert not seat.activate('pause', ('100', 20, 42))
for stage, selected, key in [('pause', False, 'Down'), ('pause', True, 'Return'),
                             ('quick', False, 'Up'), ('quick', True, 'Return'),
                             ('confirm', False, 'Return'), ('play', False, 'Escape')]:
    target = ('100', 20, 42, True) if selected else ('100', 20, 42)
    with patch.object(seat, 'focused', return_value='100'), patch.object(seat, 'x') as x, \
            patch.object(seat, 'observe', return_value=target):
        assert seat.activate(stage, target)
        x.assert_called_once_with('keydown', key, 'sleep', '0.16' if key == 'Escape' else '0.10', 'keyup', key)
        assert not seat.activate('pause_menu', target)
for point in [None, ('100', 20, 42), ('101', 20, 42, True)]:
    with patch.object(seat, 'focused', return_value='100'), patch.object(seat, 'x') as x, \
            patch.object(seat, 'observe', return_value=point):
        assert not seat.activate('quick', ('100', 20, 42, True))
        x.assert_not_called()


def x11(*args):
    return 'WIDTH=960\nHEIGHT=1080' if args[0] == 'getwindowgeometry' else ''


def simulate(guest_frames, host_frames=(), network=ports, *, times=None, direct=False, methods=None,
             grace_limit=join.LAN_GRACE, stagger=0):
    # Each entry is one capture, including all focus and selection rechecks.
    host = join.Seat({'DISPLAY': ':1'})
    guest = join.Seat({'DISPLAY': ':2'}, direct_keys=direct)
    events = []
    frames = iter(guest_frames)
    host_frames = iter(host_frames)
    captured = 0
    now = 0

    def wait(seconds):
        nonlocal now
        now += seconds

    def observe(env, window, width, height, stage):
        nonlocal captured
        if env == host.env:
            tags = next(host_frames, 'play')
        else:
            captured += 1
            tags = next(frames, 'play')
        if tags == 'grey':
            return join.check_frame(grey, stride, stage, (1920, 540))
        return join.check_frame(picture(*tags.split()), stride, stage)

    def command(*args):
        if args[0] == 'keydown':
            targeted = args[1] == '--window'
            key = args[3] if targeted else args[1]
            if targeted:
                hold = '0.32' if key == 'Escape' else '0.16'
                assert args == ('keydown', '--window', '100', key, 'sleep', hold,
                                'keyup', '--window', '100', key)
            if methods is not None:
                methods.append(targeted)
            events.append((captured, key))
            if times is not None:
                times.append(now)
        return x11(*args)

    with patch.object(join, 'read_marker', side_effect=observe), patch.object(join.time, 'sleep'), \
            patch.object(join.Seat, 'focused', return_value='100'), \
            patch.object(guest, 'x', side_effect=command), patch.object(host, 'x', side_effect=x11):
        result = join.attempt(host, guest, lambda: True, wait=wait, network=network, clock=lambda: now,
                              grace_limit=grace_limit, stagger=stagger)
    return result, events


pause = ['pause']*3 + ['pause_focus']*3
quick = ['quick_focus']*3
prompt = ['yesno confirm']*3 + ['']*2
menus = pause + quick + prompt
with patch.object(join, 'log'):
    # Each remote player uses its own Wine window for the entire sequence.
    # A missing menu may switch transport once, never a repeated validation.
    for direct in (True, False):
        methods = []
        done, events = simulate(delay + menus, direct=direct, methods=methods)
        assert done and methods == [direct]*5
        ignored = ['play'] * (25 + 6)  # 25 pause checks and 6 menu witnesses
        retry = ['play'] * (join.PLAY_SAMPLES + 1)
        methods, times = [], []
        done, events = simulate(delay + ignored + retry + menus, direct=direct, methods=methods, times=times)
        assert done and [k for _, k in events] == ['Escape', 'Escape', 'Down', 'Return', 'Return', 'Return']
        assert methods == [direct] + [not direct]*5 and times[1] - times[0] >= 7
        done, events = simulate(delay + ['play']*100, direct=direct)
        assert not done and [k for _, k in events] == ['Escape', 'Escape']
        for veto in ('pause_menu', 'quick_menu', 'pause_focus', 'disabled', 'dialog', ''):
            done, events = simulate(delay + ignored + ['play', veto], direct=direct)
            assert not done and events == [(len(delay), 'Escape')], veto
        done, events = simulate(delay + ['play', 'pause_menu'] + ignored, direct=direct)
        assert not done and events == [(len(delay), 'Escape')]
        states = iter([ports()] * (len(delay) - 1))
        done, events = simulate(delay + ignored + retry, network=lambda: next(states, (False, True)), direct=direct)
        assert not done and events == [(len(delay), 'Escape')]
for debug in ('', '0', '1'):
    with patch.dict(os.environ, PARTYDECK_DYING_DEBUG=debug), redirect_stdout(StringIO()) as output:
        done, events = simulate(delay + menus)
    assert done and [key for _, key in events] == ['Escape', 'Down', 'Return', 'Return', 'Return']
    assert 'prompt closed' in output.getvalue()
    for detail in ('UDP host=', 'stable=', 'Escape sent', 'Return sent'):
        assert (detail in output.getvalue()) == (debug == '1')
    if debug != '1':
        assert len(output.getvalue().splitlines()) == 1
with patch.object(join, 'log'):
    for wrong in ('yesno', 'dialog', 'confirm', 'yesno confirm dialog', 'pause_menu yesno confirm', ''):
        done, events = simulate(delay + pause + quick + [wrong]*25)
        assert not done and [k for _, k in events] == ['Escape', 'Down', 'Return', 'Return']
    done, events = simulate(delay + ['pause']*60)
    assert not done and [k for _, k in events] == ['Escape', 'Down']
    done, events = simulate(delay + ['pause_focus']*3 + ['quick']*3 + quick + prompt)
    assert done and [k for _, k in events] == ['Escape', 'Return', 'Up', 'Return', 'Return']
    done, events = simulate(delay + pause + quick + ['yesno confirm']*20)
    assert not done and [k for _, k in events].count('Return') == 3
    assert not join.check_frame(picture('pause_focus', 'pause'), stride, 'pause')
    assert join.check_frame(picture('yesno', 'play'), stride, 'play') == 'dialog'
    assert join.check_frame(picture('confirm', 'quick_focus'), stride, 'quick') == 'dialog'
# No Escape during either dialog, including the short clear gap between them.
intro = ['play']*15 + ['play dialog']*10 + ['play']*12 + ['play dialog']*30
# HUDs can show in solo mode before the LAN is enabled.
with patch.object(join, 'log'):
    for missing in ((False, False), (False, True), (True, False)):
        assert simulate(intro + delay + menus, network=lambda: missing) == (False, [])
    # Either player may load much later. A player with no visible HUD must
    # never let the other player's HUD trigger a pause.
    for slow in ('guest', 'host'):
        done, events = simulate(([''] if slow == 'guest' else ['play'])*80 + delay + menus,
                                ['']*80 if slow == 'host' else [])
        assert done and events[0] == (80 + len(delay), 'Escape')
    assert simulate([''] * 1200) == (False, [])
    states = iter([(True, False)] * len(intro))
    done, events = simulate(intro + short + menus, ['dialog'], lambda: next(states, ports()))
    assert done and events[0] == (len(intro + short), 'Escape')
done, events = simulate(delay[:-1] + [''] + delay + menus)
assert done and events[0] == (2*len(delay), 'Escape')
done, events = simulate(intro + delay + ['disabled']*27 + menus)
assert done and events[0] == (len(intro+delay), 'Escape')
assert events[1][0] > len(intro+delay)+27
assert [key for _, key in events] == ['Escape', 'Down', 'Return', 'Return', 'Return']
# The second screen can also arrive on the final check immediately before Escape.
race = delay[:-1] + ['play dialog']
done, events = simulate(race + delay + menus)
assert done and events[0] == (len(race+delay), 'Escape')
# An overlay on the host blocks the guest too. Neither side gets a dismiss key.
done, events = simulate(['play']*4 + delay + menus, ['play dialog']*4)
assert done and events[0] == (len(delay)+4, 'Escape')
assert simulate(['play dialog']*1200) == (False, [])
# The third grey observation adds a separate Resume check.
assert simulate(delay + ['disabled']*61) == (False, [(len(delay), 'Escape')])
# A button disabled during the final focus check must never receive Return.
done, events = simulate(delay + ['pause_focus']*2 + ['disabled']*60)
assert not done and [key for _, key in events] == ['Escape']

# A grey Matchmaking page can close before the two startup dialogs. Don't
# press anything on the dialogs. Resume only after fresh, stable gameplay.
back = delay + ['disabled']*2 + ['play']*2 + intro
done, events = simulate(back + retry_delay + menus)
assert done and events[:2] == [(len(delay), 'Escape'), (len(back + retry_delay), 'Escape')]
assert [key for _, key in events].count('Return') == 3
with patch.object(join, 'log'):
    states = iter([ports()] * (len(delay) - 1))
    assert simulate(back, network=lambda: next(states, (True, False))) == (False, [(len(delay), 'Escape')])

# Reproduce a stacked guest's pause menu, with Resume still selected.
grey = bytearray(stride*160)
for row, x, name in [(77, 608, 'pause_menu'), (121, 612, 'disabled')]:
    for y in range(row, row+5):
        offset = y*stride + x*4
        grey[offset:offset+100] = strip(name, 5)
assert not join.check_frame(grey, stride, 'resume', (1920, 540))
for y in range(86, 93):
    offset = y*stride + 612*4
    grey[offset:offset+800] = bytes((20, 128, 250, 0))*200
assert join.check_frame(grey, stride, 'resume', (1920, 540)) == (620, 79)
assert join.check_frame(grey, stride, 'pause', (1920, 540)) == 'disabled'
assert join.check_frame(grey + picture('dialog'), stride, 'resume', (1920, 540)) == 'dialog'
assert not join.check_frame(grey + picture('quick_menu'), stride, 'resume', (1920, 540))
assert not join.check_frame(grey + picture('pause'), stride, 'resume', (1920, 540))

with TemporaryDirectory() as tmp:
    directory = Path(tmp)/'101/net'
    directory.mkdir(parents=True)
    udp = directory/'udp'
    game = ' 12: 00000000:4E85 00000000:0000 07\n'
    discovery = ' 13: 0BF7A8C0:4E8F 00000000:0000 07\n'
    for row in ['', game, discovery.replace('0BF7A8C0', '0100007F'),
                discovery.replace('00000000:0000', '0CF7A8C0:4E8F'), discovery.replace(' 07', ' 01')]:
        udp.write_text(game + row)
        assert not join.lan_ports(101, 1, Path(tmp))
    udp.write_text(game + discovery)
    assert join.lan_ports(101, 1, Path(tmp))
    assert not join.lan_ports(101, 2, Path(tmp))
    assert not join.lan_ports(102, 1, Path(tmp))

# Startup dialogs and a return to the menu reset the delay.
def opening():
    # J1 brings up the two sockets before J2 while both dialogs are visible.
    states = iter([(False, False), (True, False)])
    return lambda: next(states, (True, True))


startup = (['play']*16 + ['play dialog']*3 + ['play']*20 + ['pause_menu']*4)
with patch.object(join, 'log'):
    # Both sockets initially missing, then the host clears first, then
    # both HUDs return. A new overlay must restart the full two seconds.
    assert join.STARTUP_GRACE == 2 and join.LAN_GRACE == 12
    first = ['play', 'dialog', 'play']
    last = ['play', 'dialog', 'dialog', 'dialog', 'play dialog']
    for guest, host in [(last, first), (first, last)]:
        # Reverse the order of the port pairs along with the seats.
        network = opening()
        done, events = simulate(guest + ['play']*(len(last)-len(guest)) + short + menus,
                                host, network if guest == last else lambda: network()[::-1])
        assert done and events[0] == (len(last + short), 'Escape')
    again = last + short[:-3] + ['dialog']*10
    done, events = simulate(again + short + menus, first, opening())
    assert done and events[0] == (len(again + short), 'Escape')
    # Socket opens before, during or after the last dialog, including when
    # both prompts close between two probes. Measure the navigation waits too.
    for network in (ports, opening()):
        times = []
        done, events = simulate(last + short + menus, first, network, times=times)
        assert done and events[0] == (len(last + short), 'Escape')
        assert 2 <= times[0] - .5*len(last) < 3 and times[-1] - times[0] < 2
    # Both dialogs already closed when UDP binding completes (no overlap).
    for guest, host in ((first, last), (last, first)):
        states = iter([(False, False)] * len(last))
        done, events = simulate(guest + ['play']*(len(last)-len(guest)) + short + menus, host,
                                lambda: next(states, (True, True)))
        assert done and events[0] == (len(last + short), 'Escape')
    # No dialog on one or both seats, but we witnessed both sockets open.
    for guest in (last, ['play']*2):
        done, events = simulate(guest + short + menus, [], opening())
        assert done and events[0] == (len(guest + short), 'Escape')
    # A missing socket or an obscured HUD restarts the full timer even on
    # the last sample, before Escape is sent.
    for missing in ((True, False), (False, True)):
        states = iter([(True, True)]*(len(last)+len(short)-2) + [missing])
        prefix = last + short[:-1]
        done, events = simulate(prefix + short + menus, first, lambda: next(states, (True, True)))
        assert done and events[0] == (len(prefix + short), 'Escape')
    prefix = last + short[:-2] + ['']
    done, events = simulate(prefix + short + menus, first, ports)
    assert done and events[0] == (len(prefix + short), 'Escape')
    # Already bound on one seat with no startup signal, or a return to the
    # menu: keep the original delay. Never accelerate a grey retry.
    for guest, host, network in [(last, [], ports), (['play']*2, first, ports),
                                 (last + ['pause_menu'], first, opening())]:
        done, events = simulate(guest + delay + menus, host, network)
        assert done and events[0] == (len(guest + delay), 'Escape')
    done, events = simulate(last + short + ['grey']*5 + retry_delay + menus, first, opening())
    assert done and [c for c, k in events if k == 'Escape'][-1] == len(last + short + retry_delay) + 5
    done, events = simulate(startup + delay + menus, [], ports)
    assert done and events[0] == (len(startup + delay), 'Escape')
    assert simulate(delay + menus, [], lambda: (True, False)) == (False, [])
    assert simulate(delay + menus, ['']*1200, ports) == (False, [])
    assert simulate(['quick_menu'] + delay + menus, [], ports) == (False, [])
    assert simulate(['grey']*60, [], ports)[1][0][0] > 60
    done, events = simulate(delay + ['grey']*5 + retry_delay + menus, [], ports)
    assert done and [c for c, k in events if k == 'Escape'] == [
        len(delay), len(delay)+5, len(delay)+5+len(retry_delay)]
    assert [k for c, k in events].count('Return') == 3
    # Losing focus on Resume or opening a dialog must never send Escape.
    done, events = simulate(delay + ['grey']*4 + ['dialog']*60, [], ports)
    assert not done and events == [(len(delay), 'Escape')]
    done, events = simulate(delay + ['grey']*5 + (retry_delay + ['grey']*5)*3, [], ports)
    assert not done and [k for _, k in events] == ['Escape'] * (2*(1+join.MAX_RETRIES))

timer = join.Gameplay()
assert [timer.seconds(t, ports(), ('1',), ('2',)) for t in (0, 1, 2, 6, 7)] == [0, 1, 2, 0, 1]
assert timer.seconds(8, ports(), ('1',), ('3',)) == 0
assert timer.seconds(9, (False, True), ('1',), ('3',)) == 0
assert timer.seconds(10, ports(), ('1',), ('3',)) == 0

# Keep the real local IPC, substituting only the game processes and the two-PC link.


def display(s):
    return {'DISPLAY': ':' + s.parent.name[1]}


paths = [Path(f'j{i}/session-a.json') for i in range(1, 5)]
with patch.object(Path, 'is_file', return_value=True), patch.object(join.subprocess, 'Popen') as launch:
    for holders in [(), (5,), (101, 101), (0, 101)]:
        join.QuickJoin(1, paths[:2], display, holders).poll()
    join.QuickJoin(1, paths[:2], lambda s: {'DISPLAY': ':1'}, (101, 102)).poll()
    join.QuickJoin(1, paths[2:], display, (101, 102)).poll()
    launch.assert_not_called()


def verify_split(count, local, host):
    links = []
    if local < count:
        links = [Link(None, True, local, count-local, b'key'), Link(None, False, count-local, local, b'key')]
    nodes, children, processes = [], {}, {}
    with ExitStack() as stack:
        def spawn(command, *, pass_fds, env):
            fd, selected, n, pid, guest_seat = map(int, command[2:])
            assert guest_seat == max(0, n - local)
            assert selected == host and n not in children and pid == 100+n
            assert env['DISPLAY'] == f':{n}' and pass_fds == (fd,)
            children[n] = stack.enter_context(socket.socket(fileno=os.dup(fd)))
            children[n].setblocking(False)
            processes[n] = Mock()
            processes[n].poll.return_value = None
            return processes[n]

        stack.enter_context(patch.object(join.subprocess, 'Popen', side_effect=spawn))
        ready = stack.enter_context(patch.object(Path, 'is_file', return_value=False))
        for link in links or [None]:
            slots = link.slots if link else range(count)
            q = join.QuickJoin(host, [paths[i] for i in slots], display, [101+i for i in slots], link)
            stack.callback(q.close)
            nodes.append(q)
            q.poll()
        assert not children
        ready.return_value = True

        def poll():
            for node in nodes:
                if node.link and not node.link.host:
                    node.link.remote = links[0].local.copy()
                    node.link.updated = time.monotonic()
                node.next_poll = 0
                node.poll()

        poll()
        assert sorted(children) == list(range(1, count+1))
        guests = sorted(set(children) - {host})
        for playing, ports in [(False, True), (True, False), (True, True)]:
            join.notify(children[host], (time.monotonic(), 99, playing, ports))
            poll()
            for n in guests:
                view = join.HostView()
                view.status = join.latest(children[n], join.OFFLINE)
                assert bool(view.observe('play')) == playing and view.status[3] == ports
        if links and local > 1:
            # The host must keep advertising even once its own guest is finished.
            processes[2].returncode = processes[2].poll.return_value = 0
            poll()
            assert 2 not in nodes[0].workers and 1 in nodes[0].workers
            join.notify(children[host], (time.monotonic(), 99, False, True))
            poll()
            assert links[0].local['playing'] is False
        for node in nodes:
            node.close()
            node.poll()
            assert not node.workers
        assert all(p.wait.called or p.poll.return_value == 0 for p in processes.values())


for count in range(2, 5):
    for host in range(1, count+1):
        verify_split(count, count, host)
    for local in range(1, count):
        verify_split(count, local, 1)


def inspect_guest(view, seat, active, *, network, stagger, grace_limit):
    assert seat.direct_keys == bool(guest_seat)
    assert active() and not view.observe('play')  # stale host
    if guest_seat:
        assert grace_limit == 4 and stagger == 2*(guest_seat-1)
    else:
        assert grace_limit == 12 and stagger == 3*(n-2)
    assert network() == (True, False)
    join.notify(parent, (time.monotonic(), 19, True, True))
    assert active() and view.observe('play')
    assert network() == (True, True)


for n, guest_seat in ((2, 0), (3, 0), (4, 0), (2, 1), (3, 1), (4, 1), (3, 2), (4, 2), (4, 3)):
    parent, child = socket.socketpair(type=socket.SOCK_SEQPACKET)
    with parent, child, patch.object(join, 'attempt', side_effect=inspect_guest) as attempt, \
            patch.object(join, 'lan_ports', side_effect=[False, True]) as checked:
        join.notify(parent, (time.monotonic()-10, 19, True, True))
        join.watch(child, 1, n, n+100, guest_seat=guest_seat)
        attempt.assert_called_once()
        assert [c.args for c in checked.call_args_list] == [(100+n, n)]*2

# The first Escape follows stable gameplay on both PCs, not process launch.
with patch.object(join, 'log'):
    for seat, seconds in enumerate((4, 6, 8), 1):
        opts = dict(direct=True, grace_limit=join.GUEST_PC_GRACE, stagger=(seat-1)*join.GUEST_PC_SPACING)
        ready = ['play']*(2*seconds + join.PLAY_SAMPLES + 1)
        times = []
        done, events = simulate(ready + menus, times=times, **opts)
        assert done and events[0][1] == 'Escape' and seconds <= times[0] < seconds + .5
        prefix = ready[:-3]
        for lost in ('host', 'guest', 'ports'):
            network = iter([ports()]*len(prefix) + [(True, lost != 'ports')])
            done, events = simulate(prefix + ['dialog' if lost == 'guest' else 'play'] + ready + menus,
                                    prefix + ['' if lost == 'host' else 'play'],
                                    lambda: next(network, ports()), **opts)
            assert done and events[0] == (len(prefix)+1+len(ready), 'Escape')
        done, events = simulate(ready + ['grey']*5 + retry_delay + menus, **opts)
        assert done and [c for c, k in events if k == 'Escape'][-1] == len(ready + retry_delay) + 5
print('Dying Light: auto-join, LAN seat routing and timing, split, visual gates and fallback verified.')
