"""Simulate two Wine namespaces without launching the game or reading real logs."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_together_diagnostic as diagnostic


def instance(proc, pid, player):
    folder = proc / str(pid)
    view = folder / 'root/tmp/partydeck-nfs-scripts-test'
    view.mkdir(parents=True)
    (view / 'MWTogether.asi').touch()
    (folder / 'comm').write_text('Speed.exe\n')
    (folder / 'mountinfo').write_text(f'123 34 8:2 / /userdata/system/windows-party/runtime/0123456789abcdef/j{player} rw - ext4\n')
    return view / 'MWTogether.log'


def capture(base, proc):
    with redirect_stdout(StringIO()) as output:
        diagnostic.report(base, proc)
    return output.getvalue()


with tempfile.TemporaryDirectory() as work:
    base = Path(work)
    proc = base / 'proc'
    logs = base / 'logs'
    logs.mkdir()
    (base / 'install-source').write_text('test/lan\n' + 'a' * 40 + '\n')
    (logs / 'partydeck-20261218-024506-abc').write_text('Together J1 · v1.13.0 · hôte 10.1.1.1\n')
    (logs / 'partydeck-20261219-130405-def').write_text(
        'Together J1 · v1.15.0 · hôte 192.168.247.11, port UDP 47555, 2 joueurs.\n'
        'Together P2 · v1.15.0 · host 192.168.247.11, UDP port 47555, 2 players.\n')
    (logs / 'partydeck-20261219-170000-ghi').write_text("Don't Starve Together\n")
    assert 'NO_LIVE_VIEW' in capture(base, proc)
    host = instance(proc, 567, 1)
    guest = instance(proc, 123, 2)
    duplicate = proc / '678'
    duplicate.mkdir()
    (duplicate / 'comm').write_text('wineserver\n')
    for item in ('root', 'mountinfo'):
        (duplicate / item).symlink_to(host.parents[2] / item)
    host.write_text(
        '[13:05:01.123] NFS MW Together 1.16.0 loading (dir private)\n'
        '[13:05:02.321] Config: mode=host hostip=192.168.247.11 port=47555 name=private\n'
        '[13:05:02.400] Game::Init: speed.exe v1.3 detected\n'
        '[13:05:02.500] Host: listening on UDP port 47555\n'
        '[13:05:04.500] Connected to peer 192.168.247.12:47555\n'
        '[13:05:05.001] Peer name: private\n'
        '[13:05:06.010] Co-op: off - the other player is still in the prologue\n')
    assert 'NO_LOG' in capture(base, proc)
    guest.write_text(
        '[13:05:02.321] Config: mode=client hostip=192.168.247.11 port=47555 name=private\n'
        '[13:05:03.333] Client: will connect to 192.168.247.11:47555\n'
        '[13:05:03.444] Net: no answer from the host 192.168.247.11 - wrong IP\n'
        '[13:05:04.555] Connected to peer 192.168.247.11:47555\n'
        '[13:05:04.666] Co-op: off - we are in the prologue, the other player is past it\n'
        + 'private data\n' * 105000 + '[13:07:08.999] Co-op: on - both in the same part of the career (past the prologue)\n')
    text = capture(base, proc)
    assert '1.13.0' not in text and 'private' not in text and '192.168.' not in text
    assert text.count('PartyDeck Together=1.15.0') == 2 and 'Together=1.16.0' in text
    assert text.count('MWTogether.log') == 2 and text.count('Net=CONNECTED') == 2
    assert 'J1 · MWTogether.log' in text and 'J2 · MWTogether.log' in text
    assert 'Host=LISTEN' in text and 'speed.exe=1.3' in text and 'Client=J1:47555' in text
    assert text.index('NO_HOST_REPLY') < text.index('PROLOGUE_MISMATCH') < text.index('Co-op=ON')
    assert 'PEER_IN_PROLOGUE' in text
    guest.write_bytes(b'[13:08:00.001] Net: Version mismatch: private\xff\n'
                      b'[13:08:01.002] Game::Init: unexpected speed.exe (entry 00000000)\n'
                      b'[13:08:03.004] bind(port 47555) failed: 10048\n')
    text = capture(base, proc)
    assert 'VERSION_MISMATCH' in text and 'UNSUPPORTED' in text and 'BIND_FAILED code=10048' in text
    assert 'private' not in text

print('Together · split, phases de carrière, erreurs réseau et confidentialité vérifiés.')
