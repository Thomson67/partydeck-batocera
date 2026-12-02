"""Need for Speed controls restricted to one player's input/display.

Read key state without grabbing or remapping the controller. Each game
receives keys on its own Gamescope X11 display.
"""
from contextlib import contextmanager
from pathlib import Path
import fcntl,os,subprocess,threading,time
import json
import re
from ipaddress import IPv4Address
from partydeck_i18n import tr

BTN_TL=310
BTN_TR=311
KEY_BYTES=96
EVIOCGKEY=0x80000000 | (KEY_BYTES<<16) | (ord('E')<<8) | 0x18
WINDOW_TITLES = {
    'nfsmw': '^Need for Speed.*Most Wanted.*$',
    'nfsu2': ('^((Need for Speed|NFS).*Underground[[:space:]]*2([^0-9].*)?'
             '|NFSU2 Co-op - Player [12])$'),
}
NFSU2_WINDOW_CLASS = r'^speed2(\.exe)?$'
UNDERCOOP_TITLE = '^Undercoop - Mod Manager$'


def undercoop_window():
    result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', UNDERCOOP_TITLE],
                            capture_output=True, text=True, timeout=2)
    ids = result.stdout.split()
    return ids[0] if result.returncode == 0 and len(ids) == 1 and ids[0].isdigit() else None


def click_undercoop_play(window):
    output = subprocess.check_output(['xdotool', 'getwindowgeometry', '--shell', window],
                                     text=True, timeout=2)
    geometry = dict(line.split('=', 1) for line in output.splitlines() if '=' in line)
    x, y, width, height = (int(geometry[key]) for key in ('X', 'Y', 'WIDTH', 'HEIGHT'))
    screen_width, screen_height = map(int, subprocess.check_output(
        ['xdotool', 'getdisplaygeometry'], text=True, timeout=2).split())
    # This point is inside the launcher's Play button at 100–200% DPI.
    # Check the clipping in split-screen before sending a single local click.
    play_x, play_y = width - 72, height - 43
    if not (play_x > 0 and play_y > 0 and 0 <= x + play_x < screen_width
            and 0 <= y + play_y < screen_height):
        return
    subprocess.run(['xdotool', 'windowfocus', '--sync', window,
                    'mousemove', '--window', window, str(play_x), str(play_y), 'click', '1'],
                   check=True, capture_output=True, timeout=2)


def wait_for_undercoop_play(stop):
    deadline = time.monotonic() + 120
    try:
        while not stop.is_set() and time.monotonic() < deadline:
            window = undercoop_window()
            if window:
                # The launcher gives its first status check up to four seconds.
                if not stop.wait(4.5) and undercoop_window() == window:
                    click_undercoop_play(window)
                return
            stop.wait(0.25)
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        # Leave the launcher usable by hand if its window can't be targeted.
        return


@contextmanager
def undercoop_autoplay(enabled):
    if not enabled:
        yield
        return
    stop = threading.Event()
    worker = threading.Thread(target=wait_for_undercoop_play, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=3)


def held(fd):
    keys=bytearray(KEY_BYTES)
    fcntl.ioctl(fd,EVIOCGKEY,keys,True)
    return all(keys[code//8] & (1<<(code%8)) for code in (BTN_TL,BTN_TR))


def game_window(game, environment=None):
    result=subprocess.run(['xdotool','search','--onlyvisible','--name',
                           WINDOW_TITLES[game]],
                          env=environment,capture_output=True,text=True,timeout=2)
    ids=result.stdout.split()
    if game == 'nfsu2' and result.returncode == 1 and not ids and not result.stderr.strip():
        result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--class', NFSU2_WINDOW_CLASS],
                                env=environment,capture_output=True, text=True, timeout=2)
        ids = result.stdout.split()
    return ids[0] if not result.returncode and len(ids) == 1 and ids[0].isdigit() else None


def send_enter(player, game='nfsmw', *, environment=None, guard=None):
    if player not in ('j1','j2','j3','j4'):raise ValueError('Invalid player for Need for Speed naming')
    window = game_window(game, environment)
    if not window:
        return False
    if game == 'nfsu2':
        # Use the same XTEST path as the Black Ops console so Wine receives
        # ordinary keyboard events. Focus is local to the player's display.
        focus = ['xdotool', 'windowfocus', '--sync', window]
        commands = [
            ([*focus, 'sleep', '0.2', 'key', '--clearmodifiers', '--delay', '12',
              'End', *(['BackSpace'] * 16), *(['Delete'] * 16)], 3),
            ([*focus, 'type', '--clearmodifiers', '--delay', '20', player.upper()], 2),
            ([*focus, 'key', '--clearmodifiers', '--delay', '40', 'Return'], 2),
        ]
    else:
        # Preserve Most Wanted's working XSendEvent sequence and timings.
        commands=[(['xdotool','key','--window',window,'--delay','0',
                    'End',*(['BackSpace']*4),*(['Delete']*4)],3),
                  (['xdotool','type','--window',window,'--delay','0','--',player.upper()],2),
                  (['xdotool','key','--window',window,'--delay','40','Return'],2)]
    # Give the game time to consume clearing and typing before the next step.
    for index,(command,timeout) in enumerate(commands):
        if index:time.sleep(1.0)
        if guard is not None and not guard():
            return False
        result=subprocess.run(command,env=environment,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout)
        if result.returncode:return False
    return True


MW_SERVER_SELECT = 'UI_PC_LAN_ServerSelect.fng'
MW_NAME_ENTRY = 'UI_PC_LAN.fng'


def most_wanted_screen(read):
    def word(address):
        data = read(address, 4) if address >= 0x400000 else b''
        return int.from_bytes(data, 'little') if len(data) == 4 else 0

    # Most Wanted 2005 PC v1.3, the same PE entry point checked by Together.
    header = word(0x40003c)
    if not 0x40 <= header <= 0x1000 or word(0x400028 + header) != 0x3c4040 or word(0x925e90) != 3:
        return None, False
    package = word(word(word(0x91cadc)) + 0xe4)
    for _ in range(32):
        if not package:
            break
        if word(package + 0x20):
            address = word(package + 0xc)
            if address:
                name = read(address, 80).split(b'\0', 1)[0].decode('ascii', 'replace')
                return name, bool(word(0x91d8c4))
            break
        package = word(package + 8)
    return None, False


def mw_screen(proc):
    try:
        with (proc / 'mem').open('rb', buffering=0) as stream:
            return most_wanted_screen(lambda address, size: os.pread(stream.fileno(), size, address))
    except OSError:
        return None, False


class MostWantedLanMenu:
    def __init__(self, host):
        self.host = host
        self.attempts = 0
        self.next_attempt = 0
        self.named = False
        self.host_since = None
        self.server_select_since = None

    def action(self, screen, editing, host_ready, now):
        on_server_list = screen == MW_SERVER_SELECT and not editing
        if not on_server_list:
            self.server_select_since = None
        if screen == 'MainMenu.fng':
            self.attempts, self.next_attempt, self.named = 0, 0, False
            self.host_since = None
        elif on_server_list and not self.named:
            if self.host:
                if self.server_select_since is None:
                    self.server_select_since = now
                elif self.attempts < 2 and now >= max(self.next_attempt, self.server_select_since + .6):
                    self.attempts += 1
                    self.next_attempt = now + 2
                    return '2'
            else:
                if not host_ready:
                    self.host_since = None
                elif self.host_since is None:
                    self.host_since = now
                elif self.attempts < 4 and now >= max(self.next_attempt, self.host_since + 1):
                    self.attempts += 1
                    self.next_attempt = now + 2
                    return 'Return'
        elif screen == MW_NAME_ENTRY and editing and self.attempts and not self.named:
            self.named = True
            return 'name'
        return None


class MostWantedLAN:
    def __init__(self, states, network):
        self.states = states[:2]
        self.listeners = [(Path(f'/proc/{holder.pid}/net/tcp'),
                           int.from_bytes(IPv4Address(network.address(index)).packed, 'little'))
                          for index, holder in enumerate(network.holders)]
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self.run, name='Most Wanted LAN', daemon=True)

    def start(self):
        self.worker.start()

    def close(self):
        self.stop.set()
        self.worker.join(timeout=5)

    def host_ready(self):
        hosts = []
        try:
            for index, (table, address) in enumerate(self.listeners):
                for line in table.read_text().splitlines()[1:]:
                    fields = line.split()
                    if len(fields) >= 4 and fields[3] == '0A' and fields[1] in ('00000000:26AC', f'{address:08X}:26AC'):
                        hosts.append(index)
                        break
        except OSError:
            return False
        return hosts == [0]

    def discover(self, players):
        found = {}
        for proc in Path('/proc').glob('[0-9]*'):
            try:
                env = (proc / 'environ').read_bytes().split(b'\0')
                player = next((name for name, marker in players.items() if marker in env), None)
                if player and any(line.casefold().endswith('/speed.exe')
                                  for line in (proc / 'maps').read_text(errors='replace').splitlines()):
                    found[player] = proc
            except OSError:
                continue
        return found

    def run(self):
        markers = {state: b'PARTYDECK_PRIVATE_PLAYER=' + os.fsencode(state.parent) for state in self.states}
        menus = {state: MostWantedLanMenu(index == 0) for index, state in enumerate(self.states)}
        processes, next_scan = {}, 0
        while not self.stop.is_set():
            now = time.monotonic()
            if now >= next_scan:
                observed = self.discover(markers)
                for index, state in enumerate(self.states):
                    if observed.get(state) != processes.get(state):
                        menus[state] = MostWantedLanMenu(index == 0)
                processes, next_scan = observed, now + 1
            for state, proc in processes.items():
                screen, editing = mw_screen(proc)
                host_ready = screen == MW_SERVER_SELECT and not menus[state].host and self.host_ready()
                menu = menus[state]
                action = menu.action(screen, editing, host_ready, now)
                if action and not self.stop.is_set():
                    self.perform(state, proc, screen, editing, action, retry=menu.attempts > 1)
            self.stop.wait(.2)

    def perform(self, state, proc, screen, editing, action, *, retry=False):
        try:
            display = json.loads(state.with_suffix('.display').read_text())
            name, authority = display.get('DISPLAY'), display.get('XAUTHORITY')
            if (not isinstance(name, str) or not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', name)
                    or name.split('.')[0] == os.environ.get('DISPLAY', '').split('.')[0]):
                return
            environment = dict(os.environ, DISPLAY=name)
            environment.pop('XAUTHORITY', None)
            if isinstance(authority, str) and authority:
                environment['XAUTHORITY'] = authority

            def guard():
                return (not self.stop.is_set() and mw_screen(proc) == (screen, editing)
                        and (action != 'Return' or self.host_ready()))

            if action == 'name':
                if send_enter(state.parent.name, environment=environment, guard=guard):
                    print(tr('Most Wanted {p0} · nom LAN saisi et validé.', p0=state.parent.name.upper()), flush=True)
            else:
                window = game_window('nfsmw', environment)
                if window and guard():
                    if action == '2':
                        # The create command is polled by the game. Hold it over several frames.
                        # On the retry, address the window directly for Xwayland without XTEST.
                        target = ['--window', window] if retry else []
                        focus = [] if retry else ['windowfocus', '--sync', window]
                        command = [*focus, 'keydown', *target, '2', 'sleep', '0.18', 'keyup', *target, '2']
                    else:
                        command = ['key', '--window', window, '--delay', '80', action]
                    result = subprocess.run(['xdotool', *command],
                                            env=environment, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, timeout=2)
                    if result.returncode == 0:
                        message = ('Most Wanted J1 · demande de création du serveur LAN envoyée.' if action == '2'
                                   else 'Most Wanted J2 · demande de jonction au serveur LAN envoyée.')
                        print(tr(message), flush=True)
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            # Keep the LAN menus available to the player when no unique target can be found.
            return


class Confirmation:
    def __init__(self,enabled,inputs=Path('/dev/input'),player='j1',game='nfsmw'):
        if player not in ('j1','j2','j3','j4'):raise ValueError('Invalid Need for Speed player')
        self.game=game
        self.player=player
        self.enabled=enabled;self.inputs=inputs;self.stop=threading.Event();self.thread=None

    def __enter__(self):
        if self.enabled:
            self.thread=threading.Thread(target=self.run,daemon=True)
            self.thread.start()
            message = ('Underground 2 : LB + RB / L1 + R1 remplace le champ par {p0} puis valide.'
                       if self.game == 'nfsu2' else
                       'Most Wanted : LB + RB / L1 + R1 remplace le champ par {p0} puis valide.')
            print(tr(message,p0=self.player.upper()),flush=True)
        return self

    def __exit__(self,*args):
        self.stop.set()
        if self.thread:self.thread.join(timeout=8)

    def run(self):
        # Only this player's devices exist under /dev/input in the sandbox.
        devices={}
        try:
            while not self.stop.is_set():
                for path in self.inputs.glob('event[0-9]*'):
                    if path in devices:continue
                    try:
                        fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
                        try:previous=held(fd)
                        except OSError:os.close(fd);continue
                        devices[path]=(fd,previous)
                    except OSError:continue
                for path,(fd,previous) in list(devices.items()):
                    try:
                        current=held(fd)
                        # One Enter per chord, rearmed only after release.
                        if current and not previous:
                            try:sent=send_enter(self.player,self.game)
                            except (OSError,subprocess.SubprocessError):sent=False
                            if self.game == 'nfsu2':
                                message = ('Underground 2 {p0} : nom et Entrée envoyés.'
                                           if sent else 'Underground 2 {p0} : envoi du nom ou d’Entrée impossible.')
                                print(tr(message,p0=self.player.upper()),flush=True)
                        devices[path]=(fd,current)
                    except OSError:
                        os.close(fd);del devices[path]
                self.stop.wait(.05)
        finally:
            for fd,_ in devices.values():os.close(fd)
