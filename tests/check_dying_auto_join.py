"""Private Dying Light quick join: scene ownership, visual gates and reversed host."""
from pathlib import Path
import sys
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dying_join as join
import partydeck_dying_light as dl
from partydeck_dying_hud import HUD_FILE, SKIN_FILE

for count in range(1, 5):
    for host in range(1, 5):
        settings = dict(dl.DEFAULTS, auto_join=True, host_player=host)
        assert dl.auto_join_enabled(settings, count) == (count == 2 and host in (1, 2))
        assert not dl.auto_join_enabled(dict(settings, private_lan=False), count)
        assert not dl.auto_join_enabled(dict(settings, auto_join=False), count)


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


original = (b'<XuiVisual><Properties><Id>ButtonMainNewV</Id><Height>54</Height></Properties>'
            b'<AdvGroup><Properties><Id>grp</Id></Properties><FocusBackground/>'
            b'<Timelines></Timelines></AdvGroup><Timelines></Timelines></XuiVisual>')
skin = b'<XuiCanvas>' + original + b'<OriginalList/></XuiCanvas>'
files = {HUD_FILE: scene('play'), join.PAUSE_FILE: scene('pause'), join.MATCH_FILE: scene('quick'),
         SKIN_FILE: (Path('Data0.pak'), skin)}
overrides = {HUD_FILE: scene('play', True),
             SKIN_FILE: (Path('Data3.pak'), skin.replace(b'OriginalList', b'AdjustedList'))}
host = join.marked_scenes(files, overrides, 'host')
guest = join.marked_scenes(files, overrides, 'guest')
assert set(host) == {HUD_FILE} and set(guest) == set(files)
assert host[HUD_FILE] == guest[HUD_FILE] and b'health_wrap' in host[HUD_FILE][1]
for key, (_, data) in guest.items():
    assert b'PartyDeckJoin' not in files[key][1]
    assert len(ET.fromstring(data).findall('.//MyImage')) == (10 if key == SKIN_FILE else 5)
assert guest[SKIN_FILE][0] == Path('Data3.pak') and b'AdjustedList' in guest[SKIN_FILE][1]
assert b'OriginalList' in join.marked_scenes(files, {}, 'guest')[SKIN_FILE][1]
assert original in guest[SKIN_FILE][1]
visuals = {v.findtext('Properties/Id'): v for v in ET.fromstring(guest[SKIN_FILE][1]).findall('XuiVisual')}
for stage, key in [('pause', join.PAUSE_FILE), ('quick', join.MATCH_FILE)]:
    scene_root = ET.fromstring(guest[key][1])
    assert [v.text for v in scene_root.iter('Visual')] == [join.VISUALS[stage]]
    group = visuals[join.VISUALS[stage]].find('AdvGroup')
    assert [n.tag for n in group] == ['Properties', 'FocusBackground'] + ['MyImage']*5 + ['Timelines']
    assert group.findtext('MyImage/Properties/Height') == '8'
for broken in ({HUD_FILE: files[HUD_FILE]}, dict(files, **{join.MATCH_FILE: scene('pause')}),
               {k: v for k, v in files.items() if k != SKIN_FILE},
               dict(files, **{join.PAUSE_FILE: (Path('Data0.pak'),
                                               files[join.PAUSE_FILE][1].replace(b'ButtonMainNewV', b'Other'))})):
    try:
        join.marked_scenes(broken, overrides, 'guest')
    except ValueError:
        pass
    else:
        raise AssertionError('unsafe partial join')
for broken in (skin.replace(b'54', b'60'), skin.replace(original, original*2), guest[SKIN_FILE][1]):
    try:
        join.button_visuals(broken)
    except ValueError:
        pass
    else:
        raise AssertionError('unknown menu skin accepted')


def strip(stage, pixels, opacity=1):
    if stage in join.VISUALS:
        root = visuals[join.VISUALS[stage]]
    else:
        name = stage.split('_')[0]
        root = ET.fromstring(join.mark(scene(name)[1], name))
    values = root.findall('.//MyImage/Properties/Color')
    return b''.join((bytes(round(v*opacity) for v in bytes.fromhex(c.text[-6:])[::-1])+b'\xff')*pixels for c in values)


stride = 960*4
for stage in join.PATTERNS:
    for size in (3, 4, 6, 9, 15):
        marker = strip(stage, size, .75)
        row = (bytes(80) + marker).ljust(stride, b'\0')
        data = bytes(stride*3) + row*4
        point = join.locate(data, stride, stage)
        assert point and point[0] == 20+size*5//2
        assert point[1] == (5 + round(size*5*21/45) if stage in join.VISUALS else 5)
        assert not join.locate(row, stride, stage)
        assert not join.locate(data+data, stride, stage)
        for other in join.PATTERNS.keys() - {stage}:
            assert not join.locate(data, stride, other)
assert not join.locate(bytes(stride*28), stride, 'pause')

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
    assert join.locate(frame, stride, stage+'_menu') == (122, 45)
    assert join.locate(frame, stride, stage) == (123, 97)


def trial(stages, ready=True, active=True):
    host, guest = Mock(), Mock()
    host.observe.return_value = ('1', 18, 30) if ready else None
    guest.observe.side_effect = lambda tag: ('2', 70, 40) if tag in stages else None
    result = join.attempt(host, guest, lambda: active, wait=lambda _: None)
    host.activate.assert_not_called()
    return result, [c.args[0] for c in guest.activate.call_args_list]


all_steps = ['play', 'pause', 'quick']
assert trial(all_steps) == (True, all_steps)
assert trial(all_steps, ready=False) == (False, [])
assert trial(all_steps, active=False) == (False, [])
assert trial(['play', 'quick']) == (False, ['play'])
assert trial(['play', 'pause']) == (False, ['play', 'pause'])
with patch.object(join, 'log') as log:
    assert trial(['play', 'pause_menu']) == (False, ['play'])
    assert 'menu visible, button not detected' in log.call_args.args[0]
    assert trial(['play']) == (False, ['play'])
    assert 'guest HUD still visible' in log.call_args.args[0]

# The host can hide its health indicator after Escape. Menu animations may move
# a button a couple of pixels. Only a verified target on the original guest is safe.
host, guest = Mock(), Mock()
host.observe.side_effect = [('1', 18, 30)]*3 + [None]
guest.observe.side_effect = lambda tag: ('2', 70 + (guest.observe.call_count % 3), 40)
guest.activate.side_effect = [True, False, True, True]
assert join.attempt(host, guest, lambda: True, wait=lambda _: None)
assert host.observe.call_count == 3
assert [c.args[0] for c in guest.activate.call_args_list] == ['play', 'pause', 'pause', 'quick']
assert not join.same_target(('2', 35, 40), ('3', 35, 40))
assert not join.same_target(('2', 35, 40), ('2', 35, 55))
guest = Mock()
host.observe.side_effect = None
guest.observe.side_effect = lambda tag: ('2' if tag == 'play' else '3', 30, 40)
assert not join.attempt(host, guest, lambda: True, wait=lambda _: None)
assert guest.activate.call_count == 1
guest = Mock()
guest.observe.return_value = ('2', 70, 40)
guest.activate.side_effect = [True, False, False]
assert not join.attempt(host, guest, lambda: True, wait=lambda _: None)
assert guest.activate.call_count == 3
guest = Mock()
guest.observe.return_value = ('2', 70, 40)
guest.activate.side_effect = join.subprocess.TimeoutExpired('xdotool', 1)
assert not join.attempt(host, guest, lambda: True, wait=lambda _: None)
assert guest.activate.call_count == 1

seat = join.Seat({})
with patch.object(seat, 'x', return_value='133'):
    assert not seat.activate('pause', ('100', 20, 42))
with patch.object(seat, 'focused', return_value='100'), patch.object(seat, 'x') as x, \
        patch.object(seat, 'observe', side_effect=[('100', 20, 42), None]):
    assert not seat.activate('quick', ('100', 20, 42))
    assert x.call_count == 1 and x.call_args.args[0] == 'mousemove'

for cursor, clicked in [('X=20\nY=42', True), ('X=82\nY=42', False)]:
    with patch.object(seat, 'focused', return_value='100'), patch.object(seat, 'x', return_value=cursor) as x, \
            patch.object(seat, 'observe', return_value=('100', 20, 42)), patch.object(join.time, 'sleep'):
        assert seat.activate('pause', ('100', 20, 42)) == clicked
        assert (x.call_args.args[0] == 'mousedown') == clicked

def x11(*args):
    return {'getwindowgeometry': 'X=15\nY=60\nWIDTH=960\nHEIGHT=1080',
            'getmouselocation': 'X=35\nY=102'}.get(args[0], '')


with patch.object(seat, 'focused', return_value='100'), patch.object(seat, 'x', side_effect=x11) as x, \
        patch.object(join, 'read_marker', side_effect=[(20, 42), (22, 43), (18, 40)]), \
        patch.object(join.time, 'sleep'):
    assert seat.activate('pause', ('100', 21, 42))
    assert x.call_args.args == ('mousedown', '1', 'sleep', '0.10', 'mouseup', '1')
    assert not seat.activate('pause_menu', ('100', 20, 42))
    assert seat.activate('play', ('100', 18, 40))
    assert x.call_args.args == ('keydown', 'Escape', 'sleep', '0.16', 'keyup', 'Escape')

paths = [Path('j1/session-a.json'), Path('j2/session-b.json')]
with patch.object(Path, 'is_file', return_value=True), patch.object(join, 'attempt') as attempt:
    join.run(1, paths, lambda s: {'DISPLAY': ':1'})
    attempt.assert_not_called()
    for number in (1, 2):
        join.run(number, paths, lambda s: {'DISPLAY': ':' + s.parent.name[1]})
        host, guest, _ = attempt.call_args.args
        assert host.env['DISPLAY'] == f':{number}' and guest.env['DISPLAY'] == f':{3-number}'
    assert attempt.call_count == 2
print('Dying Light: auto-join role, scene gates, missing focus and fallback verified.')
