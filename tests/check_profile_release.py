"""Check the profile payload assembled by install-windows-party.sh."""
from pathlib import Path
import re
import shlex

root = Path(__file__).resolve().parents[1]
scripts = root / 'scripts'
installer = (scripts / 'install-windows-party.sh').read_text()


def payload(name, directory):
    match = re.search(rf'^\s*{name}=\(([^)]*)\)', installer, re.M)
    assert match, f'Installer list missing: {name}'
    files = shlex.split(match[1], comments=True)
    assert files and len(files) == len(set(files)), name
    return [directory / item for item in files]


files = (payload('modules', scripts) + payload('assets', root) + payload('templates', root)
         + [root / 'plugins/partydeck_bo1_zombies.gsc', root / 'install.sh'])
retired = {'partydeck_bo3_diagnostic.py', 'bo3_pilot.py', 'partydeck_dying_log.py', 'partydeck_together_diagnostic.py',
           'reparer-borderlands-partydeck.py'}
traces = (b'PD-BO3', b'PadTrace', b'trace-bo3', b'bl2-dlc.log', b'bl2-startup.log',
          b'bl2-measure.log', b'bl2-fields.log', b'partydeck:startup:', b'pdScores', b'bindTrace',
          b'PARTYDECK_DYING_DEBUG', b'partydeck_dying_log', b'bo3-launch.txt',
          b'bo3-last.txt', b'bl2-lan.log', b'borderlands-goty-lan.log',
          b'partydeck_l4d2_console.log', b'TD2LAN_8080_', b'PartyDeck NFSMW: race UDP 3658 redirect active',
          b'PartyDeck NFSU2: LAN assistance active', b'PartyDeck NFSU2: driving FOV active',
          b"PartyDeck Fable III: reused local player")
for path in files:
    assert path.is_file(), path
    assert path.name not in retired and 'tests' not in path.relative_to(root).parts, path
    assert path.suffix not in {'.bak', '.log', '.old', '.orig', '.pdb', '.pyc'}, path
    if path.name == 'partydeck_migrate.py':
        continue  # The updater recognizes old files to retire them safely.
    data = path.read_bytes()
    for trace in traces:
        assert trace not in data, (path, trace)
    if path.name in {'WindowsParty.NativeWide.dll', 'WindowsParty.HKMultiplayer.dll'}:
        assert '-test'.encode('utf-16le') not in data, path

print(f'PartyDeck: {len(files)} install entries checked for obsolete diagnostics.')
