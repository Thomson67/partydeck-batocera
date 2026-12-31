"""Exercise reconnection with no hardware and optionally with Linux uinput."""
import json
import os
import socket
from contextlib import ExitStack
from pathlib import Path
import runpy
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

scripts = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
coop = runpy.run_path(str(scripts / 'partydeck-batocera-coop.py'))

route = coop['reconnect_players']
def device(i):
    return coop['Device'](Path(f'/dev/input/event{i}'), coop['GAMEPADS'], '', Path(f'/sys/pad{i}'))


pads = [device(i) for i in range(4)]
keyboard = coop['Device'](Path('/dev/input/event9'), coop['KEYBOARDS'], '', Path('/sys/test'))
bridge = Mock()
bridge.attach.side_effect = lambda pad, *args: 'relay' + pad.node.name
with ExitStack() as stack, patch.dict(sys.modules, partydeck_reconnect=bridge):
    assert route([[keyboard]], 0, [keyboard], stack) == [[keyboard]]
    bridge.attach.assert_not_called()
    for groups, offset, labels in (([[pads[0]]], 0, ['j1']),
                                   ([[pads[0]]], 1, ['j2']),
                                   ([[keyboard], [pads[1]]], 2, ['j4']),
                                   ([[p] for p in pads], 4, ['j5','j6','j7','j8']),
                                   ([pads], 0, ['j1','j2','j3','j4'])):
        bridge.attach.reset_mock()
        result = route(groups, offset, pads, stack)
        assert [c.args[1] for c in bridge.attach.call_args_list] == labels
        assert result == [[keyboard if p == keyboard else 'relay'+p.node.name for p in g] for g in groups]
    bridge.attach.side_effect = [None, 'relay']
    assert route([[pads[0]], [pads[1]]], 0, pads, stack) == [[pads[0]], ['relay']]
    # One shared BO3 window on the guest. Keep the LAN offset separate
    # from the local slot, including on a direct-access fallback.
    bridge.attach.reset_mock()
    bridge.attach.side_effect = [pads[2], None]
    assert route([pads[:2]], 2, pads, stack) == [[pads[2], pads[1]]]
    assert [c.args[1] for c in bridge.attach.call_args_list] == ['j3', 'j4']
    assert route([[keyboard]], 0, [keyboard], stack) == [[keyboard]]
with ExitStack() as stack, patch.dict(sys.modules, partydeck_reconnect=None):
    assert route([pads], 0, pads, stack) == [pads]

try:
    import partydeck_reconnect as relay
except ImportError:
    if '--uinput' in sys.argv:
        raise
    print('Seat routing OK. Install python-evdev to test the relay.')
    sys.exit(0)

E = relay.E
assert relay.neutral(E.ABS_X, SimpleNamespace(min=0, max=255)) == 128
assert relay.neutral(E.ABS_Y, SimpleNamespace(min=-32768, max=32767)) == 0
assert relay.neutral(E.ABS_Z, SimpleNamespace(min=0, max=255)) == 0
assert relay.neutral(E.ABS_RZ, SimpleNamespace(min=-32768, max=32767)) == -32768
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    sysfs = root / 'input0'
    (sysfs / 'id').mkdir(parents=True)
    for name in ('bustype', 'vendor', 'product', 'version'):
        (sysfs / 'id' / name).write_text('0005' if name == 'bustype' else '0001')
    (sysfs / 'phys').write_text('receiver')
    (sysfs / 'uniq').write_text('AA:BB:CC:DD:EE:FF\n')
    node = root/'event17'
    node.touch()
    database = root/'c0:0'
    database.write_text('E:ID_PATH=usb-1\n')
    pad = relay.replace(pads[0], node=node, sysfs=sysfs)
    assert relay.identify(pad, root).serial == 'aa:bb:cc:dd:ee:ff'
    assert not relay.identify(pad, root).port
    (sysfs / 'uniq').write_text('00:00:00:00:00:00')
    assert relay.identify(pad, root) is None
    (sysfs / 'id/bustype').write_text('0003')
    assert relay.identify(pad, root).port == 'usb-1'
    database.write_text('E:ID_SERIAL_SHORT=1234\n')
    assert relay.identify(pad, root).serial == '1234'
    database.write_text('')
    (sysfs / 'phys').write_text('usb-0000:01:00.0-1/input0')
    assert relay.identify(pad, root).port == 'usb-0000:01:00.0-1/input0'
    (sysfs / 'phys').write_text('partydeck/j1')
    assert relay.identify(pad, root) is None

ids = {p: relay.Identity(('model',), str(i), f'usb-{i}') for i, p in enumerate(pads)}
present = pads.copy()
with patch.object(relay, 'identify', side_effect=ids.get):
    find = relay.locator(pads[1], pads, lambda: present)
    assert find() == pads[1].node
    ids[pads[0]], ids[pads[1]] = ids[pads[1]], ids[pads[0]]
    assert find() == pads[0].node  # recycled event number, same model
    ids[pads[1]] = relay.replace(ids[pads[0]], port='usb-another')
    assert find() is None
    pinned = relay.locator(pads[0], pads, lambda: present)
    assert pinned() == pads[0].node
    present.pop(0)
    assert pinned() is None
    ids[pads[0]] = ids[pads[1]]
    assert relay.locator(pads[0], pads, lambda: present) is None

with ExitStack() as stack, patch.object(relay, 'locator', return_value=Mock()), \
        patch.object(relay, 'Pad', side_effect=PermissionError()):
    assert relay.attach(pads[0], 'j1', pads, Mock(), stack) is None
print('Solo, split, LAN, shared seats, Bluetooth, duplicate controller identity and fallback OK')


def wait_until(check):
    deadline = time.monotonic() + 4
    while not check():
        if time.monotonic() >= deadline:
            raise AssertionError('Controller relay timeout')
        time.sleep(.025)


def test_virtual(root, stack):
    def source(i):
        dev = relay.UInput({
            E.EV_KEY: [E.BTN_SOUTH, E.BTN_EAST, E.BTN_WEST, E.BTN_NORTH, E.BTN_START],
            E.EV_ABS: [(axis, (0, -32768, 32767, 0, 0, 0)) for axis in (E.ABS_X, E.ABS_Y)]
        }, name='PartyDeck test controller', phys=f'test/{i}')
        stack.callback(dev.close)
        (root / str(i)).symlink_to(dev.device.path)
        return dev

    seats = range(4)
    pads = [source(i) for i in seats]
    relays = []
    for i in seats:
        link = root / str(i)
        item = relay.Pad(lambda path=link: path.resolve() if path.exists() else None, link.resolve(), f'test{i}')
        stack.callback(item.close)
        relays.append(item)
    identities = [item.node.stat().st_ino for item in relays]

    def positions():
        return [r.ui.device.absinfo(E.ABS_X).value for r in relays]

    for i in seats:
        pads[i].write(E.EV_ABS, E.ABS_X, 1000+i)
        pads[i].syn()
    wait_until(lambda: positions() == [1000+i for i in seats])
    for i in seats:
        (root / str(i)).unlink()
        pads[i].close()
    wait_until(lambda: positions() == [0]*4)
    for i in reversed(seats):
        pads[i] = source(i)
        pads[i].write(E.EV_ABS, E.ABS_X, -2000-i)
        pads[i].syn()
    wait_until(lambda: positions() == [-2000-i for i in seats])
    assert identities == [item.node.stat().st_ino for item in relays]
    return relays


if '--uinput' in sys.argv:
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        relays = test_virtual(Path(tmp), stack)
    assert not any(item.thread.is_alive() for item in relays)
    print('Four seats reconnected in reverse order, controls neutralized and relays stopped')


# Use a private socket pair so the test cannot contact a running evmapy.
with ExitStack() as stack:
    server, client = [stack.enter_context(sock) for sock in socket.socketpair(type=socket.SOCK_DGRAM)]
    client.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
    server.send(b'[{"path":"/dev/input/event14"}]')
    endpoint = Mock(wraps=client)
    endpoint.bind = Mock()
    endpoint.connect = Mock()
    factory = stack.enter_context(patch.object(relay.socket, 'socket'))
    factory.return_value.__enter__.return_value = endpoint
    assert relay.evmapy_devices(Path('/unused')) == {'/dev/input/event14'}
    assert json.loads(server.recv(1024)) == {'command': 'list', 'wait': True}


with tempfile.TemporaryDirectory() as tmp, patch.object(relay, 'evmapy_devices') as devices, \
        patch.object(relay.os, 'kill') as signal_exit:
    root = Path(tmp)
    source, endpoint, current = [p.node for p in pads[:3]]
    config = root / (source.name + '.json')
    mapping = json.dumps({'buttons': [{'name': 'select', 'code': E.BTN_SELECT}, {'name': 'start', 'code': E.BTN_START}],
                          'actions': [{'trigger': ['select','start'], 'type': 'key', 'target': ['KEY_EXIT']}]})
    config.write_text(mapping)
    devices.return_value = {str(source)}
    assert relay.exit_keys(source, root) == {E.BTN_SELECT, E.BTN_START}
    assert relay.exit_keys(endpoint, root) is None
    for bound in (current, endpoint):
        devices.return_value = {str(bound)}
        relay.request_exit(current, endpoint, root)
    signal_exit.assert_not_called()
    devices.return_value = set()
    relay.request_exit(current, endpoint, root)
    signal_exit.assert_called_once_with(os.getpid(), relay.signal.SIGTERM)
    assert list(root.iterdir()) == [config] and config.read_text() == mapping
    config.write_text(mapping.replace('KEY_EXIT', 'KEY_MENU'))
    devices.return_value = {str(source)}
    assert relay.exit_keys(source, root) is None


def threaded_relays(root, stack):
    # Real file descriptors exercise select(), disconnection and shutdown
    # without access to the machine's input devices.
    from partydeck_uinput import EVENT
    from evdev import AbsInfo, InputEvent

    class Source:
        name = 'Identical pad'
        info = SimpleNamespace(vendor=1, product=2, version=3, bustype=5)
        phys = 'Bluetooth'
        ff_effects_count = 2

        def __init__(self, path):
            self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            self.upload_effect = Mock(return_value=1)
            self.erase_effect = Mock()
            self.write = Mock()

        def fileno(self):
            return self.fd

        def capabilities(self):
            return {E.EV_ABS: [(E.ABS_X, self.absinfo(E.ABS_X))],
                    E.EV_KEY: [E.BTN_SOUTH, E.BTN_START], E.EV_FF: [E.FF_RUMBLE]}

        def active_keys(self):
            return []

        def absinfo(self, code):
            return AbsInfo(0, -32768, 32767, 0, 0, 0)

        def read(self):
            data = os.read(self.fd, EVENT.size * 64)
            if not data:
                raise OSError('unplugged')
            return [InputEvent(*ev) for ev in EVENT.iter_unpack(data)]

        def close(self):
            os.close(self.fd)

    class Endpoint:
        def __init__(self, capabilities, *, phys, **kwargs):
            self.device = SimpleNamespace(path='/dev/input/event9' + phys[-1], phys=phys)
            self.reader, self.writer = os.pipe()
            self.values = {}

        def fileno(self):
            return self.reader

        def read(self):
            return [InputEvent(*ev) for ev in EVENT.iter_unpack(os.read(self.reader, EVENT.size * 64))]

        def write(self, kind, code, value):
            self.values[kind, code] = value

        def syn(self):
            pass

        def write_event(self, ev):
            self.write(ev.type, ev.code, ev.value)

        def close(self):
            os.close(self.reader)
            os.close(self.writer)

    sources = {}
    writers = {}
    seats = range(4)

    def plug(i, event):
        node = root / f'event{event}'
        os.mkfifo(node)
        writers[i] = os.open(node, os.O_RDWR | os.O_NONBLOCK)
        sources[i] = node

    def unplug(i):
        sources.pop(i).unlink()
        os.close(writers.pop(i))

    def event(i, kind, code, value):
        os.write(writers[i], EVENT.pack(0, 0, kind, code, value))

    stack.enter_context(patch.object(relay, 'InputDevice', Source))
    stack.enter_context(patch.object(relay, 'UInput', Endpoint))
    stack.enter_context(patch.object(relay, 'event_node', side_effect=[Path(f'/dev/input/event9{i+1}') for i in seats]))
    stack.enter_context(patch.object(relay, 'exit_keys', return_value=None))
    relays = []
    for i in seats:
        plug(i, i)
        source = relay.replace(pads[i], node=sources[i])
        with patch.object(relay, 'locator', return_value=lambda i=i: sources.get(i)):
            endpoint = route([[source]], i, [source], stack)[0][0]
        assert endpoint.relay and endpoint.node == endpoint.relay.node
        relays.append(endpoint.relay)
    endpoints = [p.ui for p in relays]
    # Physical disconnect/reconnect events are distinct from an in-game B.
    exit_request = stack.enter_context(patch.object(relay, 'request_exit'))
    relays[0].exit = {E.BTN_SOUTH, E.BTN_START}
    event(0, E.EV_KEY, E.BTN_START, 1)

    def values(kind, code):
        return [p.ui.values[kind, code] for p in relays]

    for i in seats:
        event(i, E.EV_KEY, E.BTN_SOUTH, 1)
        event(i, E.EV_ABS, E.ABS_X, 900+i)
    wait_until(lambda: values(E.EV_ABS, E.ABS_X) == [900+i for i in seats])
    assert values(E.EV_KEY, E.BTN_SOUTH) == [1]*4
    exit_request.assert_not_called()  # Batocera owns the initial shortcut
    for i in seats:
        unplug(i)
    wait_until(lambda: values(E.EV_ABS, E.ABS_X) == [0]*4)
    assert values(E.EV_KEY, E.BTN_SOUTH) == [0]*4
    for i in reversed(seats):
        plug(i, 3-i)
        event(i, E.EV_ABS, E.ABS_X, -900-i)
    wait_until(lambda: values(E.EV_ABS, E.ABS_X) == [-900-i for i in seats])
    assert endpoints == [p.ui for p in relays]
    event(1, E.EV_KEY, E.BTN_EAST, 1)
    wait_until(lambda: relays[1].ui.values.get((E.EV_KEY, E.BTN_EAST)) == 1)
    event(1, E.EV_KEY, E.BTN_EAST, 0)
    wait_until(lambda: relays[1].ui.values[E.EV_KEY, E.BTN_EAST] == 0)
    for i in seats:
        event(i, E.EV_KEY, E.BTN_SOUTH, 1)
        event(i, E.EV_KEY, E.BTN_START, 1)
        event(i, E.EV_KEY, E.BTN_START, 2)
    wait_until(lambda: values(E.EV_KEY, E.BTN_START) == [2]*4)
    exit_request.assert_called_once_with(sources[0], relays[0].node)
    event(1, E.EV_SYN, E.SYN_DROPPED, 0)
    event(1, E.EV_ABS, E.ABS_X, 555)
    event(1, E.EV_SYN, E.SYN_REPORT, 0)
    wait_until(lambda: values(E.EV_ABS, E.ABS_X) == [-900,0,-902,-903])

    # Missing hotkeygen, with both buttons already down. Querying the
    # endpoint from this process could deadlock Wine's rumble upload.
    item = relays[2]
    item.exit = {E.BTN_SOUTH, E.BTN_START}
    hot = coop['SessionHotkey']()
    stack.callback(hot.close)
    with patch('evdev.InputDevice') as opened:
        hot.watch([[pads[2]]], [[relay.replace(pads[2], node=item.node, relay=item)]])
        hot.worker.join(2)
        assert not hot.worker.is_alive() and item.fallback
        opened.assert_not_called()
    event(2, E.EV_KEY, E.BTN_START, 0)
    event(2, E.EV_KEY, E.BTN_START, 1)
    event(2, E.EV_ABS, E.ABS_X, 555)
    wait_until(lambda: values(E.EV_ABS, E.ABS_X)[2] == 555)
    assert not hot.requested.is_set()

    # Queue feedback and button releases through the same select loop.
    req = SimpleNamespace(effect=relay.ff.Effect(), retval=None)
    req.effect.type, req.effect.id = E.FF_RUMBLE, 0
    item.ui.begin_upload, item.ui.end_upload = Mock(return_value=req), Mock()
    os.write(item.ui.writer, EVENT.pack(0, 0, E.EV_UINPUT, E.UI_FF_UPLOAD, 1))
    for key in item.exit:
        event(2, E.EV_KEY, key, 0)
    wait_until(lambda: item.ui.end_upload.called and all(values(E.EV_KEY, key)[2] == 0 for key in item.exit))
    item.ui.end_upload.assert_called_once_with(req)
    assert req.retval == 0 and item.physical_ids == {0: 1}
    unplug(2)
    wait_until(lambda: item.pad is None)
    plug(2, 10)
    wait_until(lambda: item.physical_ids == {0: 1})
    item.pad.upload_effect.assert_called_once()
    item.feedback(SimpleNamespace(type=E.EV_FF, code=0, value=1))
    item.pad.write.assert_called_once_with(E.EV_FF, 1, 1)
    event(2, E.EV_KEY, E.BTN_EAST, 1)
    for key in item.exit:
        event(2, E.EV_KEY, key, 1)
    for key in (*item.exit, E.BTN_EAST):
        event(2, E.EV_KEY, key, 0)
    event(2, E.EV_ABS, E.ABS_X, 999)
    wait_until(lambda: values(E.EV_ABS, E.ABS_X)[2] == 999)
    assert not hot.requested.is_set()
    for key in item.exit:
        event(2, E.EV_KEY, key, 1)
    assert hot.requested.wait(2)
    exit_request.assert_called_once_with(sources[0], relays[0].node)
    for i in seats:
        unplug(i)
    return relays


with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
    relays = threaded_relays(Path(tmp), stack)
assert all(not pad.thread.is_alive() for pad in relays)
print('Four threaded relays, reverse reconnect, state recovery and rumble OK')
