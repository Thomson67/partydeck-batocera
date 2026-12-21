"""Read-only MW Together report. Also runs from stdin on older PartyDeck builds."""

from pathlib import Path
import re


BASE = Path('/userdata/system/windows-party')
VERSION = r'[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}'
# Only print fixed status codes and numeric fields. The original logs contain
# names, paths, peer addresses and potentially arbitrary text from other mods.
EVENTS = (
    (rf'NFS MW Together v?({VERSION}) loading', r'Together=\1'),
    (r'Config: mode=(host|client) hostip=\S* port=(\d{1,5}) ', r'Mode=\1 UDP=\2'),
    (r'Game::Init: speed.exe v1\.3 detected', 'speed.exe=1.3'),
    (r'Game::Init: unexpected speed.exe', 'speed.exe=UNSUPPORTED'),
    (r'Game::Init: racer AI slot holds', 'Game=AI_HOOK_CONFLICT'),
    (r'Failed to install D3D hooks', 'Game=D3D_HOOK_FAILED'),
    (r'Game flow state -?\d+ -> 3 ', 'Game=MENU'),
    (r'Game flow state -?\d+ -> 6 ', 'Game=IN_GAME'),
    (r'Net: waiting for Host / Join', 'Net=WAIT_HOST_JOIN'),
    (r'Net: session stopped', 'Net=STOPPED'),
    (r'Host: listening on UDP port (\d{1,5})', r'Host=LISTEN UDP=\1'),
    (r'Client: will connect to 192\.168\.247\.11:47555\b', 'Client=J1:47555'),
    (r'Client: will connect to ', 'Client=OTHER_TARGET'),
    (r"can't resolve HostIP|Net: that address is this PC", 'Net=HOST_IP_ERROR'),
    (r'bind(?:\(port \d+\))? failed: (\d+)', r'Net=BIND_FAILED code=\1'),
    (r'Net: Version mismatch', 'Net=VERSION_MISMATCH'),
    (r'Host: .* wants to join - full', 'Net=FULL'),
    (r'Connected to peer ', 'Net=CONNECTED'),
    (r'Net: one-way', 'Net=ONE_WAY'),
    (r'Net: no answer from the host', 'Net=NO_HOST_REPLY'),
    (r'Peer timed out', 'Net=TIMEOUT'),
    (r'Peer said bye', 'Net=DISCONNECTED'),
    (r'Co-op: off until this profile starts', 'Co-op=NO_CAREER'),
    (r'Co-op: off - we are in the prologue, the other player is past it', 'Co-op=PROLOGUE_MISMATCH'),
    (r'Co-op: off .*other player is (?:still )?in the prologue', 'Co-op=PEER_IN_PROLOGUE'),
    (r'Co-op: off .*prologue', 'Co-op=CHECK_PROLOGUE'),
    (r'Co-op: on - both in the same part', 'Co-op=ON'),
    (r'Co-op: connected in the menus while ', 'Co-op=WAIT_EVENT'),
    (r'Career: different rivals', 'Career=DIFFERENT_RIVALS'),
    (r'Ghost: waiting .*hasCar (-?\d+), flow (-?\d+)', r'Ghost=WAIT peerCar=\1 flow=\2'),
    (r'CRASH:', 'Game=CRASH'),
)
RULES = [(re.compile(pattern), code) for pattern, code in EVENTS]
STAMP = re.compile(r'^\[([0-9]{2}:[0-9]{2}:[0-9]{2})\.[0-9]{3}\] (.+)')


def events(path):
    # Keep boot information plus the most recent state changes, even for long races.
    with path.open('rb') as stream:
        first = stream.read(256 * 1024)
        end = stream.seek(0, 2)
        stream.seek(max(len(first), end - 1024 * 1024))
        data = first + (b'\n' if stream.tell() > len(first) else b'') + stream.read(1024 * 1024)
    latest = {}
    for line in data.decode('utf-8', 'replace').splitlines():
        stamp = STAMP.match(line)
        if not stamp:
            continue
        for pattern, code in RULES:
            match = pattern.match(stamp[2])
            if match:
                status = match.expand(code)
                latest.pop(code, None)
                latest[code] = f'{stamp[1]}  {status}'
                break
    return list(latest.values())


def active_views(proc):
    # Bubblewrap gives each player a private /tmp. Several Wine processes can
    # see the same scripts directory. Count each mounted directory only once.
    seen = set()
    for pid in proc.glob('[0-9]*'):
        try:
            name = (pid / 'comm').read_text(errors='replace').strip().casefold()
            if name != 'speed.exe' and not name.startswith(('wine', 'bwrap')):
                continue
            for view in (pid / 'root/tmp').glob('partydeck-nfs-scripts-*'):
                if view.is_symlink() or not (view / 'MWTogether.asi').is_file():
                    continue
                info = view.stat()
                key = info.st_dev, info.st_ino
                if key in seen:
                    continue
                mounts = (pid / 'mountinfo').read_text(errors='replace')
                player = re.search(r'/runtime/[0-9a-f]{16}/(j[1-8]) ', mounts)
                label = player[1].upper() if player else '?'
                log = view / 'MWTogether.log'
                rows = events(log) if log.is_file() and not log.is_symlink() else []
                seen.add(key)
                yield label, rows
        except OSError:
            continue  # process exited or its namespace is inaccessible


def launcher(base):
    try:
        branch, revision, *_ = (base / 'install-source').read_text().splitlines()
        if re.fullmatch(r'[0-9a-f]{40}', revision):
            print('PartyDeck', branch if branch in ('test/lan', 'main') else '', revision[:12])
    except (OSError, ValueError):
        pass
    for log in sorted((base / 'logs').glob('partydeck-*'), reverse=True)[:20]:
        if not log.is_file() or log.is_symlink():
            continue
        try:
            with log.open('rb') as stream:
                text = stream.read(512 * 1024).decode('utf-8', 'replace')
        except OSError:
            continue
        if not re.search(r'(?:Together|Most Wanted) [JP][1-8]\b|MWTogether\.zip', text):
            continue
        date = re.match(r'partydeck-(\d{8}-\d{6})', log.name)
        print('PartyDeck / NFS MW', date[1] if date else '')
        versions = dict(re.findall(rf'Together [JP]([1-8]) · v({VERSION})\b', text))
        players = set(re.findall(r'(?:Most Wanted|Together) [JP]([1-8])\b', text))
        for player in sorted(players):
            print(f'  J{player}  PartyDeck Together={versions.get(player, "?")}')
        if 'Traceback (most recent call last)' in text:
            print('  PartyDeck=TRACEBACK')
        return
    print('PartyDeck / NFS MW = NO_RECENT_LOG')


def report(base=BASE, proc=Path('/proc')):
    launcher(base)
    views = sorted(active_views(proc))
    if not views:
        print('MWTogether = NO_LIVE_VIEW')
    for player, rows in views:
        print(player, '· MWTogether.log')
        for row in rows or ['NO_LOG']:
            print(' ', row)


if __name__ == '__main__':
    report()
