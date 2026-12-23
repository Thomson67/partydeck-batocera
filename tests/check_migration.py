"""Data-preserving root migration, generated launchers and legacy isolation."""
import os,sys,tempfile,shlex,subprocess
from pathlib import Path
import xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from partydeck_migrate import LIBRARY_NAME, migrate_root,finalize, retire_theme_overrides

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    base = root / 'system/windows-party'
    art = base / 'assets/animatics'
    layout = root / 'themes/renamed/config/system/systemview/figurines.xml'
    layout.parent.mkdir(parents=True)
    path = '"${themePath}/art/figurines/" + {system:theme} + ".png"'
    override = f'firstfile("{art}/figurines/" + {{system:name}} + ".png", {path})'
    original = b'\xef\xbb\xbf<!-- custom -->\r\n' + f'<path>{path}</path>\r\n'.encode()
    patched = original.replace(path.encode(), override.encode())
    layout.write_bytes(patched)
    layout.chmod(0o640)
    retire_theme_overrides(base)
    assert layout.read_bytes() == patched  # Fresh installs never touch theme files.
    base.mkdir(parents=True)
    (base / 'install-source').write_text('main\n')
    retire_theme_overrides(base)
    assert layout.read_bytes() == original  # Orphaned firstfile() after assets were removed.
    layout.write_bytes(patched)
    art.mkdir(parents=True)
    (art / 'avatar.png').write_bytes(b'personal')
    (art / 'background.jpg').symlink_to(layout)
    (root / 'themes/linked').symlink_to(root / 'themes/renamed')
    other = root / 'themes/another/config/system/systemview/figurines.xml'
    other.parent.mkdir(parents=True)
    modified = patched.replace(b'firstfile(', b'firstfile("custom.png", ')
    other.write_bytes(modified)
    for _ in range(2):
        retire_theme_overrides(base)
        assert layout.read_bytes() == original and layout.stat().st_mode & 0o777 == 0o640
        assert other.read_bytes() == modified
        assert (art / 'avatar.png').read_bytes() == b'personal'
        assert (art / 'background.jpg').is_symlink()
    (art / 'avatar.png').unlink()
    (art / 'background.jpg').unlink()
    retire_theme_overrides(base)
    assert not art.exists()


with tempfile.TemporaryDirectory() as temp:
 root=Path(temp);old=root/'partydeck-test';new=root/'windows-party';old.mkdir()
 roms=root/'roms/windows-party';ports=root/'roms/ports';roms.mkdir(parents=True);ports.mkdir(parents=True)
 (old/'profiles').mkdir();(old/'profiles/game.json').write_bytes(b'OPTIONS')
 (old/'party/game/j1').mkdir(parents=True);(old/'party/game/j1/state').write_bytes(b'PLAYER')
 (old/'partydeck-test').write_bytes(b'OLD PROGRAM');(old/'partydeck').symlink_to('partydeck-test')
 (old/'jeux').mkdir();(old/'jeux/Original.exe').write_bytes(b'GAME')
 (old/'coop').mkdir();(old/'coop/saved').write_bytes(b'LEGACY DATA')
 (old/'data').mkdir();(old/'data/settings').write_bytes(b'LEGACY SETTINGS')
 saves=root/'saves';saves.mkdir();(saves/'save.dat').write_bytes(b'SAVE')
 launcher=roms/'Game.sh';launcher.write_text('#!/bin/bash\n# Entrée gérée par PartyDeck Wine\n'+shlex.join(['exec',str(old/'partydeck-test'),'profil','/roms/windows/Game.wsquashfs'])+'\n')
 custom=roms/'User.sh';custom.write_text('#!/bin/bash\necho custom\n');custom_before=custom.read_bytes()
 windows=roms.parent/'windows';windows.mkdir()
 (windows/'cover.png').write_bytes(b'COVER')
 (roms/'cover.png').symlink_to('../windows/cover.png')
 gamelist=ET.Element('gameList');game=ET.SubElement(gamelist,'game')
 ET.SubElement(game,'path').text=str(launcher)
 ET.SubElement(game,'image').text='../windows/cover.png'
 ET.SubElement(game,'video').text='./preview.mp4'
 ET.SubElement(game,'favorite').text='true'
 ET.ElementTree(gamelist).write(roms/'gamelist.xml')
 test=roms/'Test LAN NFS.sh';test.write_text('#!/bin/bash\nexport PARTYDECK_NFSMW_PRIVATE_LAN=1\n'+shlex.join(['exec',str(old/'partydeck-test'),'party','/roms/windows/NFS.wsquashfs','2','horizontal','auto'])+'\n')
 gui=ports/'PartyDeck - Test.sh';gui.write_text('#!/bin/bash\n# Entrée gérée par partydeck-test\n'+shlex.join(['exec',str(old/'partydeck-test'),'jouer','Game.exe'])+'\n')
 assert migrate_root(old,new)==new
 assert old.is_symlink() and (old/'profiles/game.json').read_bytes()==b'OPTIONS'
 (new/'windows-party').write_bytes(b'NEW PROGRAM')
 finalize(new,old,roms,ports)
 library=new.parent/LIBRARY_NAME
 migrated=ET.parse(library/'gamelist.xml')
 assert migrated.findtext('.//path')==str(library/launcher.name)
 assert migrated.findtext('.//image')==str(windows/'cover.png')
 assert migrated.findtext('.//video')=='./preview.mp4'
 assert migrated.findtext('.//favorite')=='true'
 assert (library/'cover.png').read_bytes()==b'COVER'
 assert ET.parse(roms/'gamelist.xml').findtext('.//path')==str(launcher)
 assert (new/'runtime/game/j1/state').read_bytes()==b'PLAYER'
 assert (old/'party/game/j1/state').read_bytes()==b'PLAYER'  # Absolute prefix paths remain usable.
 assert (new/'partydeck-test').resolve()==new/'windows-party'
 assert (new/'partydeck').resolve()==new/'windows-party'
 assert (new/'test.lock').resolve()==new/'session.lock'
 assert (new/'archive/legacy/jeux/Original.exe').read_bytes()==b'GAME'
 assert (new/'archive/legacy/coop/saved').read_bytes()==b'LEGACY DATA'
 assert (new/'archive/legacy/data/settings').read_bytes()==b'LEGACY SETTINGS'
 (new/'data').mkdir();(new/'data/settings').write_bytes(b'ACTIVE SETTINGS')
 assert (saves/'save.dat').read_bytes()==b'SAVE' and (library/custom.name).read_bytes()==custom_before
 assert test.exists() and not (library/test.name).exists() and (new/'archive/legacy/Test LAN NFS.sh').is_file()
 assert not gui.exists() and (new/'archive/legacy/PartyDeck - Test.sh').is_file()
 assert shlex.split((library/launcher.name).read_text().splitlines()[2])[1]==str(new/'windows-party')
 assert shlex.split(launcher.read_text().splitlines()[2])[1]==str(old/'partydeck-test')
 # Execute the installer's actual finalization command with its session lock
 # held. The migrator borrows fd 9; closing it here makes it lock itself out.
 scripts=Path(__file__).resolve().parents[1]/'scripts'
 for module in ('partydeck_migrate.py','partydeck_i18n.py'):
  (new/module).write_bytes((scripts/module).read_bytes())
 install_line=next(line.strip() for line in (scripts/'install-windows-party.sh').read_text().splitlines()
                   if line.strip().startswith('python3 "$base/partydeck_migrate.py" finalize'))
 install_line=install_line.replace('/userdata/system/partydeck-test','"$legacy"').replace('/userdata/roms/windows-party','"$roms"')
 subprocess.run(['bash','-c',
                 'base=$1; legacy=$2; roms=$3; ports_dir=$4; exec 9>"$base/session.lock"; flock -n 9 || exit 1; '+install_line,
                 'migration',str(new),str(old),str(roms),str(ports)],check=True,timeout=10,capture_output=True)
 (library/custom.name).write_bytes(b'EDITED AFTER MIGRATION')
 finalize(new,old,roms,ports);migrate_root(old,new)  # Re-running cannot clobber archives or data.
 assert (library/custom.name).read_bytes()==b'EDITED AFTER MIGRATION'
 assert (new/'archive/legacy/partydeck-test').read_bytes()==b'OLD PROGRAM'
 assert (new/'data/settings').read_bytes()==b'ACTIVE SETTINGS'
 # Refuse merges instead of picking one of two existing installations.
 other=root/'other';other.mkdir()
 try:migrate_root(other,new);raise AssertionError('conflicting roots merged')
 except ValueError:pass
with tempfile.TemporaryDirectory() as temp:
 root=Path(temp);old=root/'old';old.mkdir();new=root/'new'
 # A live legacy session blocks the move before any directory is renamed.
 import fcntl
 with (old/'test.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  try:migrate_root(old,new);raise AssertionError('live migration accepted')
  except RuntimeError:pass
 assert old.is_dir() and not old.is_symlink() and not new.exists()
from hashlib import sha256
import json
from unittest.mock import patch
import partydeck_bottles as bottles
import partydeck_storage as storage
from partydeck_migrate import retire_profile_traces, retire_hkmp_copies

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    base = root/'app'
    digest = '1234567890abcdef'
    normal = base/'runtime'/digest
    test = base/'borderlands-goty-test'/digest/'runtime'
    retired, kept = [], []
    for runtime in (normal, test):
        for index in range(1, 5):
            logs = runtime/f'j{index}'/'logs'
            logs.mkdir(parents=True)
            for name in ('borderlands-goty-exceptions.log', 'borderlands-goty-standard-exceptions.log'):
                retired.append(logs/name)
            retired.extend((logs.parent/'borderlands-goty-hip-aim.json', logs.parent/'borderlands-goty-hip-aim.tmp'))
            kept.extend((logs/'other.log', logs.parent/'borderlands-goty-lan.log',
                         logs.parent/'borderlands-goty-native-portrait-window-mode'))
    retired[:0] = [normal/'bl2-auto-lan.mode', normal/'j1'/'bl2-affichage.txt',
                   normal/'j2'/'bl2-native-trace.mode', normal/'j3'/'bl2-native-args.log']
    kept.extend((normal/'j2'/'bl2-lan.log', normal/'j2'/'logs/bl2-dlc.log', normal/'j2'/'logs/bl2-startup.log'))
    retired.insert(0, base/'runtime'/'fedcba0987654321'/'j1'/'borderlands-goty-hip-aim.json')
    kept.extend((base/'runtime'/'custom'/'j1'/'borderlands-goty-hip-aim.json',
                 test.parent/'saves'/'Save0001.sav'))
    for path in retired + kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'keep or retire')
    old_log = normal/'j2'/'borderlands-goty-lan.log'
    kept.remove(old_log)
    old_log.write_text('2026-12-05 00:04:04 Portrait hip-fire: player 257, raised shot by 10.64 degrees.\n')
    repair = base/'reparer-borderlands-partydeck.py'
    repair.write_bytes((Path(__file__).resolve().parent/'fixtures'/repair.name).read_bytes())
    generated = {
        normal/'j1'/'logs/bl2-dlc.log': 'prefetch files=91 bytes=13230653 ms=50\n',
        normal/'j1'/'logs/bl2-startup.log': '+0ms SDK\r\n+2040ms DoDlcEnumeration\r\n+14000ms Frontend viewport=1920x540\r\n',
        normal/'j1'/'bl2-lan.log': '2026-12-21 02:01:44 J1; host J1; port 7777.\r\nLAN module enabled.',
        normal/'j1'/'borderlands-goty-lan.log': '2026-12-21 02:01:44 J1; host J1; port 7777.\n',
        normal/'j1'/'logs/bo3-launch.txt': 'BlackOps3.exe PE=06531394\n./boiii.exe -launch -noupdate\n',
        base/'logs/bo3-last.txt': 'BO3 · BO3 Local Splitscreen 2.8.0 · date · end\n[PartyDeck] detected=2 selected=2\n',
    }
    kept.remove(normal/'j1'/'borderlands-goty-lan.log')
    for path, data in generated.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode())
    custom = normal/'j2'/'logs/bo3-launch.txt'
    custom.write_text('BlackOps3.exe PE=06531394\npersonal notes\n')
    tool = base/'partydeck_together_diagnostic.py'
    tool.write_bytes((Path(__file__).resolve().parent/tool.name).read_bytes())
    edited = base/'partydeck_dying_log.py'
    edited.write_text('custom')
    hardlinked = retired.pop(-4)
    os.link(hardlinked, root/'shared')
    linked, opened, mounted = retired[-3:]
    linked.unlink()
    linked.symlink_to(kept[-1])
    with opened.open('rb'), patch.object(storage, 'mounted_paths', return_value={mounted}):
        retire_profile_traces(base)
        assert not repair.exists() and not old_log.exists()
        assert all(not path.exists() for path in generated) and not tool.exists()
        assert edited.read_text() == 'custom' and 'personal notes' in custom.read_text()
        (base/'logs/bo3-last.txt').write_text('my notes')
        repair.write_text('custom repair')
        retire_profile_traces(base)
    assert (base/'logs/bo3-last.txt').read_text() == 'my notes'
    assert repair.read_text() == 'custom repair' and hardlinked.exists()
    assert all(not path.exists() for path in retired[:-3])
    assert linked.is_symlink() and all(path.read_bytes() == b'keep or retire' for path in kept + [opened,mounted])

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    base = root / 'app'
    rom = root / 'Hollow Knight.wine'
    digest, _ = storage.identity(rom)
    profile = base / 'profiles' / f'{digest}.json'
    profile.parent.mkdir(parents=True)
    profile.write_text(json.dumps({'rom': str(rom), 'adapter': 'hollowknight-hkmp'}))
    bottle_root = root / 'bottles'
    game = bottle_root / 'players' / digest
    relative = 'content/upper/drive_c/game/BepInEx/plugins/WindowsParty.HKMP.dll'
    owned, custom = game / 'j1' / relative, game / 'j2' / relative
    for path, content in ((owned, b'owned plugin'), (custom, b'custom plugin')):
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
    original = profile.read_bytes()
    with (patch.object(bottles, 'ROOT', bottle_root), patch.object(storage, 'SAVES', root / 'saves'),
          patch.object(storage, 'mounted_paths', return_value=set()), patch.object(storage, 'umu_mounts', return_value=set())):
        for _ in range(2):
            retire_hkmp_copies(base, sha256(b'owned plugin').hexdigest())
    assert not owned.exists() and owned.with_suffix('.dll.partydeck-retired').read_bytes() == b'owned plugin'
    assert custom.read_bytes() == b'custom plugin' and profile.read_bytes() == original

print('Migration : profils et sauvegardes conservés, lanceurs reconnus, archivage des anciens composants et idempotence vérifiés.')
