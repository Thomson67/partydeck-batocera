"""Opt-in BO3 relay checks. No daemon, new gamepad, game patch or network listener."""
import contextlib
import json
import os
from pathlib import Path
import re
import socket
import sys
import time

BASE = Path('/userdata/system/windows-party')
LOCK = Path('/run/partydeck-bo3-diagnostic.lock')
MAX_LOG = 4 * 1024 * 1024
LOG_NAME = re.compile(r'partydeck-\d{8}-\d{6}-[A-Za-z0-9]{6}')
ROUTE = re.compile(r'PD-BO3 input (J[1-4]) slot=(\d) route=(\w+)$')
LOBBY = re.compile(
    r'PD-BO3 host (?:zm|resume) used=(\d)/3 pads=([01]{4}) private=(\d)/1 game=(\d)/1 '
    r'rows=((?:L[012])+) privateRows=((?:L[012])+) localByPad=([0-2-]{4}) primary=0$')
PHYSICAL = re.compile(r'PD-BO3 input \+\d+ms (J[123]) slot=\d ([AB]) down$')
UI = re.compile(r'PD-BO3 UI ms=\d+ pad=([012]) port=\d+ ([AB]) down ')
BUTTONS = ('A', 'B', 'UP', 'DOWN', 'LEFT', 'RIGHT')
FATAL = ('EXCEPTION_ACCESS_VIOLATION', 'CRASH DETECTED', 'Fermeture de la session',
         'Wine=', 'LUA ERROR', 'LOBBY_FAILED')


class Stop(Exception):
    """Stop, never retry a gesture or repair a roster."""


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def learn(lines):
    # The relay slot and BO3's localController are different number spaces.
    # Require reciprocal, unambiguous pairs in this launch. Never compare clocks.
    physical, ui = {}, {}
    for i, line in enumerate(lines):
        if m := PHYSICAL.match(line):
            physical[i] = m.groups()
        if m := UI.match(line):
            ui[i] = m.groups()

    def nearest(table, index, key):
        for distance in (1, 2, 3):
            matches = [j for j in (index-distance, index+distance)
                       if j in table and table[j][1] == key]
            if matches:
                return matches[0] if len(matches) == 1 else None

    pairs = set()
    for i, (player, key) in physical.items():
        j = nearest(ui, i, key)
        if j is not None and nearest(physical, j, key) == i:
            pairs.add((ui[j][0], player))
    if len(pairs) == 3 and len(dict(pairs)) == len({p for _, p in pairs}) == 3:
        return dict(sorted(pairs))
    return {}


def roster(line):
    m = LOBBY.fullmatch(line)
    if not m:
        return None
    used, bits, private, game, shown, actual, slots = m.groups()
    pads = ''.join(str(i) for i, bit in enumerate(bits) if bit == '1')
    ids = ''.join(str(i) for i, slot in enumerate(slots) if slot != '-')
    assigned = slots.replace('-', '')
    if (not pads.startswith('0') or pads != ids or len(set(assigned)) != len(pads)
            or not used == game == private == str(len(pads))):
        return None
    for rows in shown, actual:
        if ''.join(sorted(rows[1::2])) != pads:
            return None
    return pads


class Snapshot:
    def __init__(self, path, raw, inode, active):
        self.log = path.name
        self.token = f'{self.log}.{inode}.{len(raw)}'
        self.lines = raw.decode('utf-8', 'replace').splitlines()
        self.active = active and raw.endswith(b'\n')
        self.phase, self.row, self.routes = '', '', {}
        self.connected = {}
        self.blocked = False
        self.guest_menu = False
        self.host_waiting = False
        paused = set()
        for line in self.lines:
            if line.startswith(FATAL) or 'EXCEPTION_ACCESS_VIOLATION' in line:
                self.active = False
            if line.startswith('PD-BO3 phase='):
                self.phase = line.split('=', 1)[1]
                if self.phase not in ('zombies', 'partial', 'menu'):
                    self.row = ''
                    paused.clear()
                    self.guest_menu = False
            if m := re.fullmatch(r'PD-BO3 (pause|resume) local pad=([12])', line):
                if m[1] == 'pause':
                    paused.add(m[2])
                else:
                    paused.discard(m[2])
            if re.match(r'PD-BO3 (zm|resume|mp|cp) ', line):
                self.guest_menu = line == 'PD-BO3 zm used=1/1 pads=10 private=1/1 game=1/1 rows=L0'
            if line.startswith('PD-BO3 host='):
                self.host_waiting = bool(re.fullmatch('PD-BO3 host=(menu|zombies|partial) guest=menu', line))
            if line.startswith('PD-BO3 connect '):
                self.guest_menu = False
            if m := ROUTE.match(line):
                self.routes[m[1]] = (m[2], m[3])
                self.connected[m[1]] = True
            if m := re.match(r'PD-BO3 input \+\d+ms (J\d) slot=\d (disconnected|reconnected)$', line):
                self.connected[m[1]] = m[2] == 'reconnected'
            if line.startswith(('PD-BO3 host zm ', 'PD-BO3 host resume ', 'PD-BO3 host mp ', 'PD-BO3 host cp ')):
                # Only a confirmed switch of menu supersedes a blocked UI.
                if self.row.split()[:3] != line.split()[:3]:
                    self.blocked = False
                self.row = line
            if line.startswith('PD-BO3 UI ms='):
                self.blocked = 'idle=1 input=open joins=0' not in line
        self.pads = roster(self.row)
        # A reserved seat remains in both lobbies. Never treat a pause
        # as evidence of a native removal or accept a missing player.
        self.paused = ''.join(sorted(paused))
        self.ready = self.pads and ''.join(p for p in self.pads if p not in paused)
        self.resume = self.row.startswith('PD-BO3 host resume ')
        self.mapping = learn(self.lines)
        self.trio = self.routes == {f'J{i+1}': (str(i), 'relay') for i in range(3)}

    def expected_phase(self):
        if self.pads != '012':
            return 'partial'
        return 'menu' if self.resume or self.paused else 'zombies'

    def check(self, token=None):
        require(self.active and self.trio, 'inactive-or-not-trio-relay')
        require(token is None or token == self.token, 'stale-snapshot')
        require(self.phase in ('partial', 'zombies', 'menu') and self.pads, 'unsafe-roster-or-phase')
        require(not self.paused or self.pads == '012', 'lost-reserved-seat')
        require(self.phase == self.expected_phase(), 'transitional-roster')
        require(not self.blocked, 'input-blocked')
        require(self.mapping, 'ambiguous-controller-map')

    def check_guest(self, token):
        require(self.active and self.token == token and not self.blocked and self.guest_menu and self.host_waiting
                and self.phase == 'menu' and self.routes == {'J4': ('0', 'relay')}, 'not-solo-guest-menu')

    def status(self):
        return dict(host=socket.gethostname(), log=self.log, lines=len(self.lines), token=self.token,
                    active=self.active, phase=self.phase, trio_relays=self.trio, connected=self.connected,
                    pads=self.pads, paused=self.paused, ready=self.ready,
                    pad_to_relay=self.mapping, blocked=self.blocked, row=self.row[:220])

    def events(self, start):
        return [[n, line[:240]] for n, line in enumerate(self.lines, 1)
                if n > start and line.startswith(('PD-BO3 ', *FATAL))][-100:]


def session_active(base):
    import fcntl
    try:
        with (base/'session.lock').open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False


def snapshot(base=BASE):
    logs = base/'logs'
    path = max((p for p in logs.iterdir() if LOG_NAME.fullmatch(p.name)),
               default=None, key=lambda p: p.name)
    require(path is not None, 'no-session-log')
    import stat
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_LOG, 'unsafe-log')
        raw = stream.read(MAX_LOG+1)
        require(len(raw) <= MAX_LOG, 'log-too-large')
    return Snapshot(path, raw, info.st_ino, session_active(base))


def endpoints():
    # Match the exact phys tag from partydeck_reconnect.Pad, never a name,
    # physical controller or an arbitrary /dev/input path supplied by a caller.
    devices = {}
    for entry in Path('/sys/class/input').glob('event[0-9]*'):
        try:
            phys = (entry/'device/phys').read_text().strip()
        except OSError:
            continue
        if re.fullmatch(r'partydeck/j[1-4]', phys):
            player = phys.split('/')[1].upper()
            require(player not in devices, 'duplicate-relay')
            devices[player] = '/dev/input/' + entry.name
    return devices


class Controls:
    def __init__(self, resources, guest=False):
        from evdev import InputDevice, ecodes as E
        self.E = E
        devices = endpoints()
        # A solo guest occupies the first local endpoint even though its
        # LAN label is J4. Fail closed if there is another relay on the PC.
        if guest:
            require(set(devices) in ({'J1'}, {'J4'}), 'wrong-guest-relay')
        else:
            require(set(devices) == {'J1', 'J2', 'J3'}, 'wrong-relay-count')
        self.pads = {}
        self.sticks = {}
        for player, path in devices.items():
            dev = resources.enter_context(contextlib.closing(InputDevice(path)))
            require(dev.phys == 'partydeck/' + player.lower(), 'relay-changed')
            label = 'J4' if guest else player
            self.pads[label] = dev
            for axis, info in dev.capabilities().get(E.EV_ABS, []):
                if axis in (E.ABS_X, E.ABS_Y, E.ABS_RX, E.ABS_RY, E.ABS_Z, E.ABS_RZ):
                    self.sticks[label, axis] = (info.value, max(1, (info.max-info.min)//6))
        self.expected = []

    def neutral(self):
        for dev in self.pads.values():
            require(not dev.active_keys(), 'physical-input')
            for axis, info in dev.capabilities().get(self.E.EV_ABS, []):
                if axis in (self.E.ABS_HAT0X, self.E.ABS_HAT0Y):
                    require(not info.value, 'physical-input')

    def check(self):
        for label, dev in self.pads.items():
            try:
                for ev in dev.read():
                    if ev.type == self.E.EV_SYN and ev.code == self.E.SYN_DROPPED:
                        raise Stop('event-overrun')
                    if ev.type == self.E.EV_ABS and (label, ev.code) in self.sticks:
                        origin, tolerance = self.sticks[label, ev.code]
                        require(abs(ev.value-origin) <= tolerance, 'physical-input')
                    if ev.type == self.E.EV_KEY or (ev.type == self.E.EV_ABS and ev.code in
                                                   (self.E.ABS_HAT0X, self.E.ABS_HAT0Y)):
                        require(self.expected and
                                self.expected[0] == (label, ev.type, ev.code, ev.value), 'physical-input')
                        self.expected.pop(0)
            except BlockingIOError:
                pass

    def tap(self, player, button, guard):
        e = self.E
        dev = self.pads[player]
        commands = {'A': (e.EV_KEY, e.BTN_SOUTH, 1), 'B': (e.EV_KEY, e.BTN_EAST, 1),
                    'LEFT': (e.EV_ABS, e.ABS_HAT0X, -1), 'RIGHT': (e.EV_ABS, e.ABS_HAT0X, 1),
                    'UP': (e.EV_ABS, e.ABS_HAT0Y, -1), 'DOWN': (e.EV_ABS, e.ABS_HAT0Y, 1)}
        kind, code, value = commands[button]
        require(code in dev.capabilities(absinfo=False).get(kind, []), 'unsupported-button')
        guard()
        self.neutral()
        self.expected = [(player, kind, code, value), (player, kind, code, 0)]
        # Older python-evdev has syn() on UInput only, not InputDevice.
        try:
            dev.write(kind, code, value)
            dev.write(e.EV_SYN, e.SYN_REPORT, 0)
            wait_checked(.12, guard)
        finally:
            dev.write(kind, code, 0)
            dev.write(e.EV_SYN, e.SYN_REPORT, 0)
        wait_checked(.05, guard)
        require(not self.expected, 'relay-did-not-echo')
        self.neutral()


def wait_checked(duration, guard):
    # Some sticks report noise continuously. Drain the evdev queue even
    # between log samples and keep cancellation responsive.
    until = time.monotonic() + duration
    while (left := until - time.monotonic()) > 0:
        time.sleep(min(left, .01))
        guard()


def pulse(before, target, key, controls, guard, read=snapshot):
    before.check()
    require(target in before.mapping and key in BUTTONS, 'unknown-button-or-pad')
    if target == '0' and key == 'A' and not before.resume:
        require(before.ready == '012', 'incomplete-trio')
    require(target == '0' or (key == 'B' and target in before.ready)
            or (key == 'A' and target not in before.ready), 'unexpected-seat')
    # Wait for the previous input/transition to settle and reject stale commands.
    wait_checked(.25, guard)
    read().check(before.token)
    controls.tap(before.mapping[target], key, guard)
    print(json.dumps(dict(pad=target, player=before.mapping[target], button=key)), flush=True)
    if target == '0':
        # Primary navigation requires a fresh visual decision for each step.
        return None
    wanted = ''.join(sorted(before.ready + target)) if key == 'A' else before.ready.replace(target, '')
    until = time.monotonic() + 6
    stable = None
    while time.monotonic() < until:
        guard()
        after = read()
        require(after.active and after.log == before.log and after.trio and
                after.phase in ('zombies', 'partial', 'menu'), 'session-changed')
        require(after.mapping == before.mapping, 'mapping-changed')
        new = after.lines[len(before.lines):]
        require(before.resume == after.resume, 'changed-menu')
        require(not any(s.startswith(('PD-BO3 input +', 'PD-BO3 unlisted active',
                                      'PD-BO3 release ')) for s in new),
                'external-input-or-repair')
        require(after.ready in (None, before.ready, wanted), 'unexpected-roster')
        if before.paused or after.paused:
            require(after.pads == '012', 'lost-reserved-seat')
        if after.ready == wanted and after.phase == after.expected_phase():
            stable = stable or time.monotonic()
            if time.monotonic() - stable >= 1.3:
                after.check()
                return after
        else:
            stable = None
        wait_checked(.1, guard)
    raise Stop('no-stable-confirmation')


def plan(args, state):
    if len(args) == 3 and args[0] == 'tap':
        return [(args[1], args[2])]
    if len(args) == 3 and args[0] == 'cycle':
        require(not state.resume and state.ready == '012' and all(part in ('12', '21') for part in args[1:]),
                'invalid-cycle')
        return [(p, 'B') for p in args[1]] + [(p, 'A') for p in args[2]]
    if len(args) == 2 and args[0] == 'probe':
        require(args[1] in ('1', '2', '12', '21') and not set(args[1]).intersection(state.ready),
                'invalid-probe')
        return [(p, 'A') for p in args[1]]
    raise Stop('invalid-command')


def observe(state, guard, started, read=snapshot):
    """Measure changes after the last A. No more writes to a gamepad."""
    cursor = len(state.lines)
    samples = []
    while time.monotonic() - started < 65:
        guard()
        now = read()
        require(now.active and now.log == state.log and now.trio and now.resume == state.resume
                and now.phase in ('partial', 'zombies', 'menu'), 'session-changed')
        changes = now.events(cursor)
        if changes:
            require(not any(line.startswith('PD-BO3 input +') for _, line in changes),
                    'external-input-or-reconnection')
            ms = round(1000 * (time.monotonic() - started))
            samples.append(dict(ms=ms, lines=changes))
            cursor = len(now.lines)
            require(len(samples) <= 32, 'too-many-changes')
        if now.pads != state.pads or now.row != state.row or now.ready != state.ready:
            return dict(result='roster-changed', initial=state.row, samples=samples, final=now.row)
        wait_checked(.2, guard)
    return dict(result='stable', initial=state.row, samples=samples)


def run(args):
    import fcntl
    if args == ['stop']:
        with LOCK.open('ab') as lock:
            lock.truncate(1)
        return {'stop': True}
    state = snapshot()
    if args == ['status']:
        return dict(state.status(), devices=sorted(endpoints()))
    if args[:1] == ['events'] and len(args) <= 2:
        require(len(args) == 1 or re.fullmatch(r'[0-9]{1,9}', args[1]), 'invalid-cursor')
        start = int(args[1]) if len(args) == 2 else 0
        return dict(log=state.log, lines=len(state.lines), events=state.events(start))
    guest = len(args) == 3 and args[0] == 'guest-nav' and args[2] in ('UP', 'DOWN')
    if guest:
        state.check_guest(args[1])
    else:
        require((len(args) == 4 and args[0] in ('tap', 'cycle')) or
                (len(args) == 3 and args[0] == 'probe'), 'invalid-command')
        state.check(args[1])
        steps = plan([args[0], *args[2:]], state)
    with contextlib.ExitStack() as stack:
        lock = stack.enter_context(LOCK.open('a+b'))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock.truncate(0)
        controls = Controls(stack, guest)

        def guard():
            require(os.fstat(lock.fileno()).st_size == 0, 'cancelled')
            controls.check()

        if guest:
            snapshot().check_guest(args[1])
            controls.tap('J4', args[2], guard)
            return {'result': 'sent-check-screen'}
        for target, key in steps:
            started = time.monotonic()
            state = pulse(state, target, key, controls, guard)
        if args[0] == 'probe':
            return observe(state, guard, started)
        return {'result': 'confirmed' if state else 'sent-check-screen'}


def main():
    args = sys.argv[1:]
    if args == ['ssh']:
        # Forced SSH command. Never interpret the argument as a command line,
        # filename or shell fragment. Standard input is not a control channel.
        args = os.environ.get('SSH_ORIGINAL_COMMAND', '').split()
    try:
        require(args[:1] == ['bo3'] and 2 <= len(args) <= 5, 'invalid-command')
        print(json.dumps(run(args[1:])))
    except Stop as exc:
        print(json.dumps({'stop': str(exc)}))
        return 2
    except (OSError, ValueError, ImportError, AttributeError) as exc:
        print(json.dumps({'stop': type(exc).__name__}))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
