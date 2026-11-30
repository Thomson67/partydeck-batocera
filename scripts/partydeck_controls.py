"""Need for Speed controls restricted to one player's input/display.

Read key state without grabbing or remapping the controller. Each game
receives keys on its own Gamescope X11 display.
"""
from contextlib import contextmanager
from pathlib import Path
import fcntl,os,subprocess,threading,time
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


def send_enter(player, game='nfsmw'):
    if player not in ('j1','j2','j3','j4'):raise ValueError('Invalid player for Need for Speed naming')
    result=subprocess.run(['xdotool','search','--onlyvisible','--name',
                           WINDOW_TITLES[game]],
                          capture_output=True,text=True,timeout=2)
    ids=result.stdout.split()
    if game == 'nfsu2' and result.returncode == 1 and not ids and not result.stderr.strip():
        result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--class', NFSU2_WINDOW_CLASS],
                                capture_output=True, text=True, timeout=2)
        ids = result.stdout.split()
    if result.returncode or len(ids)!=1 or not ids[0].isdigit():return False
    window = ids[0]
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
        result=subprocess.run(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout)
        if result.returncode:return False
    return True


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
