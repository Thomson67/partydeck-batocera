"""Check the profile payload assembled by install-windows-party.sh."""
from pathlib import Path
import posixpath
import re
import shlex
import sys
import tarfile
from urllib.parse import unquote, urlsplit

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
          b"PartyDeck Fable III: reused local player",
          b'partydeck-vkd3d-', b'VKD3D_LOG_FILE=', b'MESA_SHADER_CACHE_SHOW_STATS=true',
          b'FH2_REPORT47=', b'v48_requested=', b'partydeck:probe', b'PDImpact v17 track=',
          b'def diagnose(', b'--pads-only', b'voice_stats', b'def test_frame(', b'--drop-every', b'--participants',
          b'PartyDeck Voice \xc2\xb7 controllers=', b'protected guest \xc2\xb7 game reply received')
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

if '--archive' in sys.argv:
    # Check what Git actually exports after applying .gitattributes.
    expected = {p.relative_to(root).as_posix() for p in files}
    exported = set()
    links = []
    with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as archive:
        for item in archive:
            path = Path(item.name)
            assert not {'tests', '.github', '__pycache__'}.intersection(path.parts), item.name
            assert not path.name.startswith(('test-', 'test_', 'check_')), item.name
            assert path.name not in retired and path.suffix not in {'.log', '.pdb', '.pyc', '.bak'}, item.name
            if not item.isfile():
                continue
            exported.add(item.name)
            if item.name not in expected and path.suffix != '.md':
                continue
            data = archive.extractfile(item).read()
            if item.name in expected:
                assert data == (root / path).read_bytes(), item.name
            if path.suffix == '.md':
                text = data.decode('utf-8-sig')
                for url in re.findall(r'\]\(([^\s)]+)', text):
                    target = urlsplit(url)
                    if target.path and not target.scheme and not target.netloc and not target.path.startswith('/'):
                        links.append((item.name, unquote(target.path)))
    assert not expected - exported, expected - exported
    for source, link in links:
        dest = posixpath.normpath(posixpath.join(posixpath.dirname(source), link))
        assert dest in exported or any(p.startswith(dest + '/') for p in exported), (source, link)
    print(f'PartyDeck: {len(exported)} exported files and {len(links)} relative links checked.')
