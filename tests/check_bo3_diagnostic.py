"""Offline checks for BO3 relay diagnostics. No evdev, SSH, or game needed."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase, main
from unittest.mock import Mock, patch
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_bo3_diagnostic as d

LOG = Path('partydeck-20261222-000001-Test01')
PAIRS = [
    'PD-BO3 input +90ms J1 slot=0 A down',
    'PD-BO3 UI ms=186 pad=1 port=1 A down mode=zm used=0 idle=1 input=open joins=0',
    'PD-BO3 input +120ms J2 slot=1 B down',
    'PD-BO3 UI ms=205 pad=2 port=2 B down mode=zm used=1 idle=1 input=open joins=0',
    'PD-BO3 input +193ms J3 slot=2 A down',
    'PD-BO3 UI ms=309 pad=0 port=0 A down mode=zm used=1 idle=1 input=open joins=0',
]
ROUTES = [f'PD-BO3 input J{i+1} slot={i} route=relay' for i in range(3)]
FULL = ('PD-BO3 host zm used=3/3 pads=1110 private=3/1 game=3/1 '
        'rows=L0L1L2 privateRows=L0L2L1 localByPad=012- primary=0')
PART = ('PD-BO3 host zm used=2/3 pads=1100 private=2/1 game=2/1 '
        'rows=L0L1 privateRows=L0L1 localByPad=01-- primary=0')


def snapshot(lines, active=True):
    return d.Snapshot(LOG, ('\n'.join(lines)+'\n').encode(), 42, active)


def host(row=FULL, extra=()):
    phase = 'partial' if row == PART else 'zombies'
    return snapshot([*ROUTES, *PAIRS, row, 'PD-BO3 phase='+phase, *extra])


class StateTests(TestCase):
    def test_map_rotated_and_powered_off(self):
        state = host(extra=['PD-BO3 input +12000ms J2 slot=1 disconnected'])
        state.check(state.token)
        self.assertEqual(state.mapping, {'0': 'J3', '1': 'J1', '2': 'J2'})
        self.assertFalse(state.connected['J2'])
        self.assertEqual(state.pads, '012')
        with self.assertRaisesRegex(d.Stop, 'stale-snapshot'):
            state.check(host().token)

    def test_missing_or_ambiguous_mapping(self):
        self.assertEqual(d.learn(PAIRS[:4]), {})
        self.assertEqual(d.learn(PAIRS + ['', '', '', PAIRS[0], PAIRS[5]]), {})
        self.assertEqual(d.learn([PAIRS[1], *PAIRS]), {})
        self.assertEqual(d.learn([PAIRS[0], '', '', '', *PAIRS[1:]]), {})

    def test_still_blocked_in_same_menu(self):
        state = host(extra=[PAIRS[1].replace('input=open', 'input=blocked'), FULL])
        with self.assertRaisesRegex(d.Stop, 'input-blocked'):
            state.check()
        with self.assertRaisesRegex(d.Stop, 'incomplete-trio'):
            d.pulse(host(PART), '0', 'A', Mock(), Mock())

    def test_line_numbers_and_size_limit(self):
        state = snapshot(['noise', *[FULL] * 101])
        self.assertEqual(len(state.events(0)), 100)
        self.assertEqual(state.events(101), [[102, FULL]])
        self.assertFalse(d.Snapshot(LOG, b'partial', 42, True).active)

    def test_invalid_states(self):
        for line in ('PD-BO3 phase=loading', 'PD-BO3 phase=live', 'PD-BO3 phase=partial',
                     'PD-BO3 input J1 slot=0 route=direct', 'EXCEPTION_ACCESS_VIOLATION',
                     PAIRS[1].replace('input=open', 'input=blocked'),
                     PAIRS[1].replace('idle=1', 'idle=0'), PAIRS[1].replace('joins=0', 'joins=1'),
                     FULL.replace('1110', '1111'), FULL.replace('012-', '011-'),
                     FULL.replace('3/3', '2/2'), FULL.replace('L0L2L1', 'L0L1'),
                     FULL.replace('L0L1L2', 'L0L1R'), FULL.replace('primary=0', 'primary=2'),
                     FULL.replace('game=3/1', 'game=-'), FULL.replace('private=3/1', 'private=0/0')):
            with self.subTest(line=line), self.assertRaises(d.Stop):
                host(extra=[line]).check()
        with self.assertRaises(d.Stop):
            snapshot(host().lines, False).check()
        with self.assertRaises(d.Stop):
            snapshot(host().lines[1:]).check()

    def test_guest(self):
        lines = ['PD-BO3 input J4 slot=0 route=relay', 'PD-BO3 phase=menu',
                 'PD-BO3 zm used=1/1 pads=10 private=1/1 game=1/1 rows=L0',
                 'PD-BO3 host=zombies guest=menu', 'PD-BO3 input +234ms J4 slot=0 disconnected']
        state = snapshot(lines)
        state.check_guest(state.token)
        for line in ('PD-BO3 host=loading guest=menu from=partial', 'PD-BO3 connect auto',
                     'PD-BO3 phase=live', ROUTES[0]):
            other = snapshot([*lines, line])
            with self.assertRaises(d.Stop):
                other.check_guest(other.token)

    def test_plans(self):
        self.assertEqual(d.plan(['cycle', '21', '12'], host()),
                         [('2', 'B'), ('1', 'B'), ('1', 'A'), ('2', 'A')])
        self.assertEqual(d.plan(['probe', '2'], host(PART)), [('2', 'A')])
        for plan in (['cycle', '10', '21'], ['cycle', '11', '12'], ['probe', '1'],
                     ['probe', '0'], ['unknown']):
            with self.assertRaises(d.Stop):
                d.plan(plan, host())

    def test_reject_ssh_payload(self):
        with patch.object(sys, 'argv', ['test', 'ssh']), patch.dict(os.environ, {
                'SSH_ORIGINAL_COMMAND': 'uname -a'}), redirect_stdout(StringIO()) as out:
            self.assertEqual(d.main(), 2)
        self.assertIn('invalid-command', out.getvalue())


class TimingTests(TestCase):
    def setUp(self):
        self.now = 100.0
        self.clock = patch.object(d, 'time', NS(monotonic=lambda: self.now, sleep=self.advance))
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def advance(self, seconds):
        self.now += seconds

    def test_pulse_waits_for_both_lobbies(self):
        before = host(PART)
        after = snapshot(before.lines + [FULL, 'PD-BO3 phase=zombies'])
        controls = Mock()
        read = lambda: before if self.now < 101 else after
        with redirect_stdout(StringIO()):
            self.assertIs(d.pulse(before, '2', 'A', controls, self.guard, read), after)
        controls.tap.assert_called_once_with('J2', 'A', self.guard)
        self.assertGreaterEqual(self.now, 102.3)

    def test_reserved_cycle_keeps_real_seats(self):
        before = host()
        controls = Mock()
        for pad, action, phase, ready in [('2', 'pause', 'menu', '01'), ('1', 'pause', 'menu', '0'),
                                         ('2', 'resume', 'menu', '02'), ('1', 'resume', 'zombies', '012')]:
            after = snapshot(before.lines + [f'PD-BO3 {action} local pad={pad}', 'PD-BO3 phase='+phase])
            self.assertEqual((after.status()['pads'], after.ready), ('012', ready))
            changed = self.now + .6
            with redirect_stdout(StringIO()):
                self.assertIs(d.pulse(before, pad, 'B' if action == 'pause' else 'A',
                                      controls, self.guard, lambda: before if self.now < changed else after), after)
            before = after
        self.assertEqual(controls.tap.call_count, 4)

    def test_pause_must_not_cover_a_missing_seat(self):
        state = host(extra=['PD-BO3 pause local pad=2', 'PD-BO3 phase=menu'])
        state.check()
        with self.assertRaisesRegex(d.Stop, 'incomplete-trio'):
            d.pulse(state, '0', 'A', Mock(), self.guard)
        with self.assertRaisesRegex(d.Stop, 'lost-reserved-seat'):
            snapshot(state.lines + [PART, 'PD-BO3 phase=partial']).check()
        self.assertEqual(snapshot(state.lines + ['PD-BO3 phase=loading']).paused, '')

    def guard(self):
        pass

    def test_never_retry_or_press_on_wrong_seat(self):
        controls, state = Mock(), host()
        for target, key in [('2', 'A'), ('3', 'A'), ('1', 'DOWN'), ('0', 'START')]:
            with self.assertRaises(d.Stop):
                d.pulse(state, target, key, controls, self.guard, lambda: state)
        with self.assertRaisesRegex(d.Stop, 'stale-snapshot'):
            d.pulse(state, '2', 'B', controls, self.guard, lambda: host(PART))
        controls.tap.assert_not_called()
        with redirect_stdout(StringIO()), self.assertRaisesRegex(d.Stop, 'no-stable-confirmation'):
            d.pulse(state, '2', 'B', controls, self.guard, lambda: state)
        controls.tap.assert_called_once()

    def test_after_press_stop_on_loading_or_external_change(self):
        state = host()
        for change in ('PD-BO3 phase=loading', 'PD-BO3 release stale local pad=2',
                       'PD-BO3 input +14000ms J1 slot=0 disconnected'):
            controls = Mock()
            read = Mock(side_effect=[state, host(extra=[change])])
            with redirect_stdout(StringIO()), self.assertRaises(d.Stop):
                d.pulse(state, '2', 'B', controls, self.guard, read)
            controls.tap.assert_called_once()

    def test_probe_changed_and_stable(self):
        state = host()
        divergence = FULL.replace('game=3/1', 'game=2/1').replace('rows=L0L1L2', 'rows=L0L1')
        other = host(extra=[divergence])
        data = d.observe(state, self.guard, self.now, lambda: state if self.now < 145 else other)
        self.assertEqual(data['result'], 'roster-changed')
        self.assertEqual(data['samples'][0]['lines'], [[len(other.lines), divergence]])
        self.assertLessEqual(abs(data['samples'][0]['ms'] - 45000), 201)
        data = d.observe(state, self.guard, self.now, lambda: state)
        self.assertEqual(data['result'], 'stable')
        self.assertLess(self.now, 211)

    def test_probe_interrupt(self):
        state = host()
        for line in ('PD-BO3 phase=live', 'PD-BO3 input +123ms J2 slot=1 reconnected'):
            with self.assertRaises(d.Stop):
                d.observe(state, self.guard, self.now, lambda: host(extra=[line]))


E = NS(EV_SYN=0, SYN_REPORT=0, SYN_DROPPED=3, EV_KEY=1, EV_ABS=3, ABS_X=0, ABS_Y=1,
       ABS_RX=3, ABS_RY=4, ABS_Z=2, ABS_RZ=5, ABS_HAT0X=16, ABS_HAT0Y=17,
       BTN_SOUTH=304, BTN_EAST=305)


class Device:
    __hash__ = None

    def __init__(self, path):
        self.phys = 'partydeck/' + path.lower()
        self.events = []
        self.sent = []

    def capabilities(self, absinfo=True):
        if not absinfo:
            return {3: [0, 16, 17], 1: [304, 305]}
        return {3: [(n, NS(value=0, min=-300, max=300)) for n in (0, 16, 17)]}

    def active_keys(self):
        return []

    def write(self, kind, code, value):
        self.sent.append((kind, code, value))
        self.events.append(NS(type=kind, code=code, value=value))

    def read(self):
        result, self.events = self.events, []
        return result

    def close(self):
        pass


class RelayTests(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(sys.modules, {'evdev': NS(InputDevice=Device, ecodes=E)}))
        self.stack.enter_context(patch.object(d, 'endpoints', return_value={'J1': 'J1'}))
        self.now = 12.0
        self.stack.enter_context(patch.object(d, 'time', NS(monotonic=lambda: self.now, sleep=self.advance)))
        self.controls = d.Controls(self.stack, guest=True)
        self.dev = self.controls.pads['J4']

    def advance(self, seconds):
        self.now += seconds

    def test_older_evdev(self):
        self.controls.tap('J4', 'UP', self.controls.check)
        self.assertEqual(self.dev.sent, [(3, 17, -1), (0, 0, 0), (3, 17, 0), (0, 0, 0)])
        with self.assertRaisesRegex(d.Stop, 'wrong-relay-count'):
            d.Controls(self.stack)

    def test_release_on_cancel(self):
        guard = Mock(side_effect=[None, d.Stop('cancelled')])
        with self.assertRaisesRegex(d.Stop, 'cancelled'):
            self.controls.tap('J4', 'DOWN', guard)
        self.assertEqual(self.dev.sent[-2:], [(3, 17, 0), (0, 0, 0)])

    def test_manual_takeover(self):
        self.dev.write(3, 0, 1)
        self.controls.check()
        for event in [(3, 0, -250), (1, 304, 1), (3, 16, 1), (0, 3, 0)]:
            self.dev.write(*event)
            with self.assertRaises(d.Stop):
                self.controls.check()


if __name__ == '__main__':
    main()
