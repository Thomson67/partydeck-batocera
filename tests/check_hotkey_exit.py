"""One Batocera context, missing daemon, independent pads and delayed Voice."""
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
import runpy
import os
import signal
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

scripts = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
import partydeck_voice_overlay as overlay
import partydeck_voice as voice
coop = runpy.run_path(str(scripts/'partydeck-batocera-coop.py'))
SessionHotkey = coop['SessionHotkey']
hk, start, select, l3 = 316, 315, 314, 317
pad1, pad2, relay, kb = [Path('/dev/input/event' + i) for i in ('25', '26', '38', '2')]
def device(node, kind='GAMEPADS'):
    return coop['Device'](node, coop[kind], '', node)

src = [[device(pad1), device(kb, 'KEYBOARDS')], [device(pad2)]]
dst = [src[0], [device(relay)]]
original = ('ports', {'exit': 'normal', 'screenshot': 'shot'}, True)
panel = SimpleNamespace(cfg={'_overlay': {'state': '/tmp/Voice test/settings.json'}})
es = dict(hotkey=dict(type='button', code='316'), start=dict(type='button', code='315'))


class Pad:
    def __init__(self):
        self.down = set()
        self.sampled = threading.Event()
        self.close = Mock()

    def capabilities(self, absinfo):
        return {1: [304, hk, start, select, l3]}

    def active_keys(self):
        keys = self.down.copy()
        self.sampled.set()
        return keys

    def hold(self, *buttons):
        self.down = set(buttons)
        self.sampled.clear()
        assert self.sampled.wait(2)


# Exercise the PID file and real Linux /proc without sending any signals.
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    pidfile = root/'hotkeygen.pid'
    script = root/'hotkeygen'
    script.write_text('import sys\nsys.stdin.read()\n')
    with patch.dict(SessionHotkey.start.__globals__, HOTKEY_PID=pidfile):
        daemon = coop['hotkey_daemon']
        assert daemon() is None
        for value in ('', 'bad', '0', '-1', '1', str(os.getpid())):
            pidfile.write_text(value)
            assert daemon() is None
        for option in ('--default-context', '--permanent'):
            with subprocess.Popen([sys.executable, str(script), option], stdin=subprocess.PIPE) as child:
                try:
                    pidfile.write_text(str(child.pid) + '\n')
                    observed = daemon()
                    if option == '--permanent':
                        assert observed == (child.pid, coop['process_start_time'](child.pid))
                    else:
                        assert observed is None
                finally:
                    child.stdin.close()
            assert daemon() is None  # The old PID is still on disk.


with ExitStack() as stack:
    a, b = Pad(), Pad()
    pads = {str(pad1): a, str(pad2): b}
    bridge = SimpleNamespace(name='Wireless pad', keys=[304, hk, start], exit=None, enable_exit=Mock())
    dst[1][0] = replace(dst[1][0], relay=bridge)
    evdev = SimpleNamespace(InputDevice=Mock(side_effect=pads.__getitem__),
                            ecodes=SimpleNamespace(EV_KEY=1, BTN_SOUTH=304))
    mapping = Mock(side_effect=lambda node: {hk, start} if node == pad1 else None)
    stack.enter_context(patch.dict(sys.modules, {'evdev': evdev,
                            'partydeck_reconnect': SimpleNamespace(exit_keys=mapping)}))
    current = Mock(return_value=original)
    install = Mock()
    daemon = Mock(return_value=(123, 'stamp'))
    stack.enter_context(patch.dict(SessionHotkey.start.__globals__, hotkey_context=current,
                                   set_hotkey_context=install, hotkey_daemon=daemon,
                                   process_start_time=lambda pid: 'stamp'))
    stack.enter_context(patch('shutil.which', return_value='/usr/bin/hotkeygen'))
    stack.enter_context(patch.object(overlay, 'available', return_value=True))
    bindings = stack.enter_context(patch.object(overlay, 'bindings', return_value=es))
    # A missing hotkeygen must not change the existing context, even briefly.
    # The physical relay already has everything needed to handle HK + START.
    daemon.return_value = None
    hot = SessionHotkey()
    hot.start(panel)
    hot.watch([src[1]], [dst[1]])
    hot.worker.join(2)
    bridge.enable_exit.assert_called_once_with({hk, start}, hot.requested)
    assert not hot.native and not hot.action
    hot.close()
    current.assert_not_called()
    install.assert_not_called()
    bridge.enable_exit.reset_mock()
    daemon.return_value = (123, 'stamp')
    hot = SessionHotkey()
    hot.start(panel)
    hot.watch(src, dst)
    assert hot.worker is None and install.call_count == 1
    bridge.enable_exit.assert_not_called()
    _, context = install.call_args.args
    assert context[1]['screenshot'] == 'shot' and '_stop-session' in context[1]['exit']
    assert context[1]['previous_slot'] == overlay.hotkey_action(panel.cfg['_overlay'])
    current.return_value = context
    hot.close()
    assert install.call_args.args[1] == original
    evdev.InputDevice.assert_not_called()
    current.return_value = ('ports', {'previous_slot': 'custom'}, True)
    hot = SessionHotkey()
    hot.start(panel)
    assert install.call_args.args[1][1]['previous_slot'] == 'custom'
    hot.close()

    # The new context may have been written before SIGHUP failed.
    current.return_value = original
    install.reset_mock()
    install.side_effect = [subprocess.CalledProcessError(1, 'hotkeygen'), None]
    b.down = {hk, start}
    hot = SessionHotkey()
    hot.start(panel)
    current.return_value = install.call_args.args[1]
    hot.watch(src, src)
    try:
        assert b.sampled.wait(2)
        assert [call.args[0] for call in evdev.InputDevice.call_args_list] == list(pads)
        assert [call.args[0] for call in mapping.call_args_list] == [pad1, pad2]
        b.hold(hk, start)  # held at launch
        b.hold()
        a.hold(hk)
        b.hold(start)      # different pads
        b.hold(hk, select)
        b.hold(hk, l3)
        b.hold(hk, start, select)
        b.hold(hk)
        hot.poll()
        b.hold(hk, start)
        assert hot.requested.wait(2)
        try:
            hot.poll()
        except coop['SessionStopped'] as stopped:
            assert stopped.args == (signal.SIGTERM,)
        else:
            raise AssertionError('HK + START did not request coordinated shutdown')
    finally:
        hot.close()
    assert install.call_count == 2 and install.call_args.args[1] == original
    assert not hot.worker.is_alive()
    a.close.assert_called_once()
    b.close.assert_called_once()

    root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
    custom = root/'hotkeys.keys'
    custom.write_text('{}')
    assert coop['exit_buttons'](bridge, bridge.keys, None, custom) is None
    bindings.return_value = dict(es, hotkey=es['start'])
    assert coop['exit_buttons'](bridge, bridge.keys, None) is None
    bindings.return_value = es
    # Only the relay owns its input stream, even if the native daemon
    # disappears mid-session. Resolve the ES mapping from cached metadata.
    evdev.InputDevice.reset_mock()
    bindings.reset_mock()
    hot = SessionHotkey()
    hot.watch([src[1]], [dst[1]])
    hot.worker.join(2)
    assert not hot.worker.is_alive()
    hot.poll()
    bridge.enable_exit.assert_called_once_with({hk, start}, hot.requested)
    bindings.assert_called_once_with(bridge)
    evdev.InputDevice.assert_not_called()
    hot.close()
    bridge.enable_exit.reset_mock()
    bridge.exit = {hk, start}
    bindings.reset_mock()
    a.sampled.clear()
    install.side_effect = None
    current.return_value = original
    hot = SessionHotkey()
    hot.start()
    assert 'previous_slot' not in install.call_args.args[1][1]
    current.return_value = install.call_args.args[1]
    calls = install.call_count
    daemon.return_value = None
    hot.watch(src, dst)
    assert a.sampled.wait(2)
    hot.close()
    assert install.call_count == calls
    assert not hot.worker.is_alive()
    evdev.InputDevice.assert_called_once_with(str(pad1))
    bridge.enable_exit.assert_called_once_with({hk, start}, hot.requested)
    bindings.assert_not_called()

    with patch.object(voice, 'read', return_value=dict(online='listen', connection='room')), \
         patch.object(voice.sys, 'platform', 'linux'), patch.dict(voice.os.environ, DISPLAY=':0'), \
         patch.object(voice.Session, 'serve') as serve:
        with ExitStack() as cleanup:
            session = voice.plan_session(cleanup, root, dict(play_mode='online', adapter='fh2'),
                                         None, internet_host=False, player=root, screen=(0, 0, 800, 600))
            serve.assert_not_called()
            session.start(cleanup, [str(relay)])
        serve.assert_called_once()
        assert session.cfg['_overlay']['pads'] == [str(relay)]
print('Native hotkeys, unavailable daemon, independent pads and delayed Voice OK')
