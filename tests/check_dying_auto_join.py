"""Private Dying Light quick join: scene ownership, visual gates and reversed host."""
from pathlib import Path
import sys
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dying_join as join
import partydeck_dying_light as dl
from partydeck_dying_hud import HUD_FILE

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
        child = (f'<AdvGroup><Properties><Id>{key}</Id><Height>54</Height>'
                 f'<ClassOverride>{kind}</ClassOverride></Properties>{child}</AdvGroup>')
    data = (f'<XuiCanvas><XuiScene><Properties><Id>{name}</Id><Width>1280</Width>'
            f'<Height>720</Height></Properties>{child}</XuiScene></XuiCanvas>')
    return Path('Data0.pak'), data.encode()


files = {HUD_FILE: scene('play'), join.PAUSE_FILE: scene('pause'), join.MATCH_FILE: scene('quick')}
overrides = {HUD_FILE: scene('play', True)}
host = join.marked_scenes(files, overrides, 'host')
guest = join.marked_scenes(files, overrides, 'guest')
assert set(host) == {HUD_FILE} and set(guest) == set(files)
assert host[HUD_FILE] == guest[HUD_FILE] and b'health_wrap' in host[HUD_FILE][1]
for image, source in ((host, overrides), (guest, files)):
    for key, (_, data) in image.items():
        assert b'PartyDeckJoin' not in source[key][1]
        assert len(ET.fromstring(data).findall('.//MyImage')) == 5
for broken in ({HUD_FILE: files[HUD_FILE]}, dict(files, **{join.MATCH_FILE: scene('pause')})):
    try:
        join.marked_scenes(broken, overrides, 'guest')
    except ValueError:
        pass
    else:
        raise AssertionError('unsafe partial join')


def strip(stage, pixels, opacity=1):
    values = ET.fromstring(join.mark(scene(stage)[1], stage)).findall('.//MyImage/Properties/Color')
    return b''.join((bytes(round(v*opacity) for v in bytes.fromhex(c.text[-6:])[::-1])+b'\xff')*pixels for c in values)


stride = 960*4
for stage in join.CONTROLS:
    for size in (3, 4, 6, 9, 15):
        marker = strip(stage, size, .75)
        row = (bytes(80) + marker).ljust(stride, b'\0')
        data = bytes(stride*3) + row*4
        point = join.locate(data, stride, stage)
        assert point and point[0] == 20+size*5//2 and (point[1] == 5 if stage == 'play' else point[1] > 6)
        assert not join.locate(row, stride, stage)
        assert not join.locate(data+data, stride, stage)
        for other in join.CONTROLS.keys() - {stage}:
            assert not join.locate(data, stride, other)
assert not join.locate(bytes(stride*28), stride, 'pause')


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
        assert (x.call_args.args[0] == 'click') == clicked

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
