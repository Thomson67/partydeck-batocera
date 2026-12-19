"""Sunshine keyboard/mouse routing, with and without local USB devices."""
from contextlib import redirect_stdout
import importlib
import io
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
coop = importlib.import_module('partydeck-batocera-coop')


def device(index, name, category, *, rel=None):
    node = dev / f'event{index}'
    node.touch()
    root = sys_input / node.name / 'device'
    root.mkdir(parents=True)
    (root / 'name').write_text(name + '\n')
    if rel:
        (root / 'capabilities').mkdir()
        (root / 'capabilities/rel').write_text(rel + '\n')
    if category:
        (database / f'c13:{index}').write_text(f'E:{category}=1\n')
    return node


def scan():
    original = Path.stat

    def stat(path, *args, **kwargs):
        if path.parent == dev and path.name.startswith('event'):
            return Mock(st_rdev=os.makedev(13, int(path.name[5:])))
        return original(path, *args, **kwargs)

    with patch.object(Path, 'stat', stat):
        return coop.read_input_devices(dev, sys_input, database)


def launch(seat, local, *, shared=False, lan=False, player=2):
    game = root / 'Game.wine'
    network = None
    if lan:
        network = Mock()
        network.link.slots = range(local) if player == 1 else range(2, 2 + local)
        network.child_prefix.return_value = []
        network.address.side_effect = lambda i: f'192.168.247.{11 + i}'
    profile = {'adapter': 'standard', 'play_mode': 'lan' if lan else 'split'}
    with (patch('partydeck_profiles.profile_path', return_value=game),
          patch('partydeck_profiles.read_profile', return_value=profile),
          patch.object(coop, 'sandbox_arguments', return_value=[]) as sandbox,
          patch.object(coop, 'start_compositor') as start,
          redirect_stdout(io.StringIO()) as log):
        remote_count = 1 if player == 1 else 2
        coop.start_player(root, root / f'j{player}', game, game, seat,
                          (0, 0, 1920 if local == 1 else 960, 1080), 'stream',
                          player_count=local + (remote_count if lan else 0), network_index=player - 1,
                          screen_count=local, saves=root / 'saves', network=network,
                          shared_keyboard_mouse=shared)
        args = start.call_args.args[0]
        return args[:args.index('--')], sandbox.call_args.args[1], log.getvalue()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    dev, sys_input, database = root / 'input', root / 'sys', root / 'udev'
    for folder in (dev, sys_input, database, root / 'Game.wine'):
        folder.mkdir()
    # A single local player on the LAN host. The simultaneous USB receiver
    # and hotkey keyboard must not hide either Moonlight input.
    key = device(14, 'Logitech USB Receiver', coop.KEYBOARDS)
    mouse = device(15, 'Logitech USB Receiver Mouse', coop.MICE, rel='103')
    device(20, 'batocera hotkeys', coop.KEYBOARDS)
    stream_key = device(21, 'libvirtualhid Keyboard', coop.KEYBOARDS)
    stream_mouse = device(22, 'libvirtualhid Mouse', coop.MICE, rel='903')
    device(23, 'libvirtualhid Mouse (Absolute)', coop.MICE, rel='900')
    with patch.dict(os.environ, WAYLAND_DISPLAY='wayland-0', PARTYDECK_WAYLAND_MOUSE='1'):
        devices = scan()
        player, = coop.assign_players(devices, 'auto', 'auto')
        assert [d.node for d in player] == [stream_key, stream_mouse]
        args, raw, log = launch(player, 1, lan=True, player=1)
        assert 'PartyDeck input J1: Sunshine/Moonlight (SDL)' in log
        assert not raw and '--force-grab-cursor' in args
        assert not any(arg.startswith(('--libinput-', '--backend-disable-', '--grab')) for arg in args)
        # Without Sunshine the physical pair still uses its original path.
        usb, = coop.assign_players(devices[:3], 'auto', 'auto')
        args, raw, _ = launch(usb, 1, lan=True, player=1)
        assert raw == usb and f'--libinput-hold-dev={key},{mouse},' in args

    dev, sys_input, database = root / 'more', root / 'more-sys', root / 'more-udev'
    for folder in (dev, sys_input, database):
        folder.mkdir()
    usb_key = device(0, 'USB Keyboard', coop.KEYBOARDS)
    usb_mouse = device(1, 'USB Mouse', coop.MICE, rel='103')
    pad = device(2, 'Generic X-Box pad', coop.GAMEPADS)
    physical = scan()
    assert not any(d.streamed for d in physical)
    # The absolute device can expose a joystick node. The keyboard may be
    # ready on the desktop before its udev record is present.
    absolute = device(3, 'libvirtualhid Mouse (Absolute)', coop.GAMEPADS)
    key = device(4, 'libvirtualhid Keyboard', None)
    mouse = device(5, 'libvirtualhid Mouse', coop.MICE, rel='903')
    devices = scan()
    assert [d.node for d in devices if d.category == coop.GAMEPADS] == [pad]
    assert [d.node for d in devices if d.streamed] == [absolute, key, mouse]
    assert next(d for d in devices if d.node == absolute).category == coop.MICE
    streamed = [d for d in devices if d.streamed]
    for session in ('', 'wayland-0'):
        with patch.dict(os.environ, WAYLAND_DISPLAY=session, PARTYDECK_WAYLAND_MOUSE='1'):
            players = coop.assign_players(devices, 'auto', 'auto')
            assert [[d.node for d in p] for p in players] == [[pad], [key, mouse]]
            controller, pair = players
            assert coop.assign_players(streamed, 'auto', 'auto') == [pair]
            assert coop.assign_players(devices, '2', 'clavier-j1') == [pair, controller]
            assert coop.assign_players(devices, '2', 'clavier-j2') == players
            assert coop.assign_players(devices, 'auto', 'auto', False) == [controller]
            assert coop.assign_players(devices, '1', 'auto') == [controller]
            with patch.object(coop, 'focus_window') as focus:
                coop.focus_startup_window({0: '810', 1: '811'}, players)
                focus.assert_called_once_with('811')
                coop.focus_startup_window({0: '810'}, players)
                focus.assert_called_with('810')
            for local in (1, 2):
                for lan in (False, True):
                    args, raw, log = launch(pair, local, lan=lan, player=3 if lan else local)
                    assert 'Sunshine/Moonlight (SDL)' in log
                    assert not raw
                    assert args.count('--force-grab-cursor') == 1
                    assert not {'--backend-disable-keyboard', '--backend-disable-mouse', '--grab'}.intersection(args)
                    assert not any(arg.startswith('--libinput-hold-dev=') for arg in args)
            args, raw, _ = launch(controller, 2)
            assert '--backend-disable-keyboard' in args and '--backend-disable-mouse' in args
            assert raw == controller
            args, raw, _ = launch(controller, 2, shared=True)
            assert '--backend-disable-keyboard' not in args and '--backend-disable-mouse' not in args
            assert raw == controller
            if not session:
                physical_pair = coop.assign_players(physical, '2', 'clavier-j1')[0]
                args, raw, _ = launch(physical_pair, 2)
                assert f'--libinput-hold-dev={usb_key},{usb_mouse},' in args
                assert raw == physical_pair and '--grab' in args

    # Legacy Sunshine names, plus unrelated virtual controls, are distinct.
    device(6, 'Keyboard passthrough', coop.KEYBOARDS)
    device(7, 'Mouse passthrough', coop.MICE)
    device(8, 'Mouse passthrough (absolute)', None)
    device(9, 'PartyDeck J1 Mouse', coop.MICE)
    device(10, 'libvirtualhid Gamepad', coop.GAMEPADS)
    combined = scan()
    assert [(d.category, d.streamed) for d in combined[-5:]] == [
        (coop.KEYBOARDS, True), (coop.MICE, True), (coop.MICE, True),
        (coop.MICE, False), (coop.GAMEPADS, False)]
    # A local pad and a streamed pad keep their own devices even when an
    # explicit keyboard seat combines physical and streamed desktop input.
    pads = coop.assign_players(combined, 'auto', 'auto')
    assert [[d.node for d in p] for p in pads] == [[pad], [dev / 'event10']]
    first, desktop, third = coop.assign_players(combined, '3', 'clavier-j2')
    assert [first, third] == pads and desktop == pair
    for seat in (first, third):
        args, raw, _ = launch(seat, 3)
        assert raw == seat
        assert '--backend-disable-keyboard' in args and '--backend-disable-mouse' in args
print('Sunshine input discovery, player assignment, focus, split, LAN and hybrid routing passed.')
