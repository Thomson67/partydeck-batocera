"""Migrate legacy Windows Party state and its EmulationStation catalogue."""
from hashlib import file_digest
from pathlib import Path
import fcntl,json,os,re,shlex,sys,time
import shutil
import tempfile
import xml.etree.ElementTree as ET
from partydeck_i18n import tr


LIBRARY_NAME = 'windows-party-library'
PARTY_ROMS = Path('/userdata/system') / LIBRARY_NAME
LEGACY_PARTY_ROMS = Path('/userdata/roms/windows-party')
MEDIA_FIELDS = {'image', 'video', 'thumbnail', 'marquee', 'fanart', 'titleshot', 'manual',
                'magazine', 'map', 'bezel', 'cartridge', 'boxart', 'boxback', 'wheel', 'mix'}


def relocate_reference(value, parent, source, target):
    if '://' in value:
        return value
    path = Path(value)
    if path.is_absolute():
        normalized = Path(os.path.normpath(path))
        if normalized.is_relative_to(source):
            return str(target / normalized.relative_to(source))
    elif '..' in path.parts:
        normalized = Path(os.path.normpath(parent / path))
        if not normalized.is_relative_to(source):
            return str(normalized)
    return value


def migrate_library(source, target):
    """Publish a complete library at the new ES path, retaining the original."""
    for folder in (source, target):
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError(tr('Migration refusée : destination inattendue ({p0}).', p0=folder))
    if target.exists() or not source.exists():
        return

    with tempfile.TemporaryDirectory(prefix='.windows-party-library-', dir=target.parent) as temporary:
        staged = Path(temporary) / target.name
        shutil.copytree(source, staged, symlinks=True)
        for link in staged.rglob('*'):
            if link.is_symlink():
                value = os.readlink(link)
                replacement = relocate_reference(value, source / link.parent.relative_to(staged), source, target)
                if replacement != value:
                    link.unlink()
                    link.symlink_to(replacement)
        for name in ('gamelist.xml', 'gamelist.xml.partydeck-before'):
            path = staged / name
            if path.is_symlink():
                raise ValueError(tr('Migration refusée : destination inattendue ({p0}).', p0=source / name))
            if not path.is_file():
                continue
            parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
            tree = ET.parse(path, parser=parser)
            changed = False
            for entry in tree.getroot():
                if entry.tag not in ('game', 'folder'):
                    continue
                for field in entry:
                    if field.text and (field.tag == 'path' or field.tag in MEDIA_FIELDS):
                        value = field.text.strip()
                        replacement = relocate_reference(value, source, source, target)
                        if replacement != value:
                            field.text = replacement
                            changed = True
            if changed:
                tree.write(path, encoding='utf-8', xml_declaration=True)
        staged.rename(target)


def lock_installation(base,inherited_fd=None):
    locks=[];seen=set()
    try:
        for name in ('storage.lock','test.lock','session.lock'):
            path=base/name
            stream=path.open('a')
            stat=os.fstat(stream.fileno());identity=(stat.st_dev,stat.st_ino)
            if identity in seen:
                stream.close();continue
            seen.add(identity)
            if inherited_fd is not None:
                try:
                    parent=os.fstat(inherited_fd)
                    if identity==(parent.st_dev,parent.st_ino):
                        stream.close();stream=os.fdopen(os.dup(inherited_fd),'a')
                except OSError:pass
            try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError:
                stream.close();raise
            locks.append(stream)
        return locks
    except (OSError,BlockingIOError):
        for stream in locks:stream.close()
        raise RuntimeError(tr('Fermez Windows Party avant la migration.')) from None


def migrate_root(legacy,current):
    legacy,current=Path(legacy),Path(current)
    current.parent.mkdir(parents=True,exist_ok=True)
    if current.is_symlink():raise ValueError(tr('Migration refusée : destination inattendue ({p0}).',p0=current))
    if legacy.is_symlink():
        if legacy.resolve()!=current.resolve():raise ValueError(tr('Migration refusée : destination inattendue ({p0}).',p0=legacy))
    elif legacy.exists():
        if current.exists():raise ValueError(tr('Migration refusée : deux installations existent.'))
        locks=lock_installation(legacy)
        try:
            legacy.rename(current)
            try:legacy.symlink_to(current,target_is_directory=True)
            except OSError:
                current.rename(legacy)
                raise
        finally:
            for stream in locks:stream.close()
    current.mkdir(parents=True,exist_ok=True)
    return current


def retire_hkmp_copies(base, checksum):
    from partydeck_bottles import game_directory
    from partydeck_storage import SAVES, files, identity, mounted_paths, umu_mounts

    mounts = mounted_paths() | umu_mounts()
    for profile in (base / 'profiles').glob('*.json'):
        if profile.is_symlink() or not profile.is_file():
            continue
        try:
            data = json.loads(profile.read_text())
            if data['adapter'] != 'hollowknight-hkmp':
                continue
            rom = Path(data['rom'])
            digest, save_name = identity(rom)
            if not rom.is_absolute() or profile.stem != digest:
                continue
            bottle = game_directory(digest)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError):
            continue
        for game in (bottle, SAVES / save_name):
            for index in range(1, 9):
                player = game / f'j{index}'
                for root in (player / 'prefixes', player / 'content' / 'upper'):
                    for path, _ in files(root, mounts):
                        if tuple(part.casefold() for part in path.parts[-3:]) != (
                                'bepinex', 'plugins', 'windowsparty.hkmp.dll'):
                            continue
                        with path.open('rb') as binary:
                            if file_digest(binary, 'sha256').hexdigest() != checksum:
                                continue
                        # BepInEx only loads .dll files. Preserve the old copy
                        # without modifying mods, config or saves in this prefix.
                        backup = path.with_suffix('.dll.partydeck-retired')
                        if backup.exists() or backup.is_symlink():
                            backup = path.with_suffix(f'.dll.partydeck-retired-{time.time_ns()}')
                        path.rename(backup)


def retire_profile_traces(base):
    """Retire known PartyDeck artifacts only, never inspect a game or save directory."""
    names = ('logs/borderlands-goty-exceptions.log', 'logs/borderlands-goty-standard-exceptions.log',
             'borderlands-goty-hip-aim.json', 'borderlands-goty-hip-aim.tmp', 'borderlands-goty-lan.log')
    old_tools = {
        'partydeck_dying_log.py': '54eda6c738432dcea5881fb6e5abca5934b8fef8bb6eb30909e7b6a34f5e2fea',
        'partydeck_together_diagnostic.py': '5a1bd8295f177897059cb28edd9fcc252525bdc226d272611741fb682217fca3',
        'reparer-borderlands-partydeck.py': '7dc343e250633b1d8bbab9bb577ec3812f020348faf2f9cb033f5b7118fe218b',
        'partydeck-ajustement-visee-goty.py': 'cd45af7a837bced67a11607bb6d26a669e5427da6940e63d6f42aea965df4e2f',
    }
    candidates = [base/name for name in old_tools]
    candidates.append(base/'logs/bo3-last.txt')
    for pattern in ('runtime/*', 'borderlands-goty-test/*'):
        for game in base.glob(pattern):
            if not re.fullmatch('[0-9a-f]{16}', game.name):
                continue
            runtime = game if game.parent.name == 'runtime' else game/'runtime'
            if game.parent.name == 'runtime':
                candidates.append(runtime/'bl2-auto-lan.mode')
            for player in runtime.glob('j[1-8]'):
                candidates.extend(player/name for name in names)
                if game.parent.name == 'runtime':
                    candidates.extend(player/name for name in (
                    'logs/bl2-dlc.log', 'logs/bl2-startup.log',
                    'logs/bo3-launch.txt', 'bl2-lan.log', 'bl2-affichage.txt', 'bl2-native-trace.mode', 'bl2-native-trace.start',
                        'bl2-native-join.host', 'bl2-native-lan.log', 'bl2-native-args.log'))
    candidates = [path for path in candidates if path.is_file() and path.resolve() == path]
    if not candidates:
        return
    from partydeck_storage import mounted_paths, open_files
    mounts = {p for p in mounted_paths() if p != base and p.is_relative_to(base)}
    opened = open_files()
    probe = re.compile(rb'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d '
                       rb'(?:Portrait (?:ADS|hip-fire|scope|viewport)|Horizontal viewport|UE3 viewport|Game client)[: (]')
    lan_header = re.compile(rb'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d J[1-8]; host J[1-8]; port \d{1,5}\.\r?\n')
    for path in candidates:
        info = path.stat()
        if (info.st_nlink != 1 or (info.st_dev, info.st_ino) in opened
                or path in mounts or not mounts.isdisjoint(path.parents)):
            continue
        if path.name in old_tools:
            with path.open('rb') as binary:
                if file_digest(binary, 'sha256').hexdigest() != old_tools[path.name]:
                    continue
        elif path.name in ('bl2-dlc.log', 'bl2-startup.log'):
            if info.st_size > 1024:
                continue
            data = path.read_bytes()
            if path.name == 'bl2-dlc.log':
                if not re.fullmatch(rb'prefetch files=\d+ bytes=\d+ ms=\d+\r?\n', data):
                    continue
            elif not re.fullmatch(rb'\+\d+ms SDK\r?\n(?:\+\d+ms (?:DoDlcEnumeration|DownloadPatcherFiles|'
                                  rb'DoSparkAuthentication|DoStartupDeviceSelection|CreateSession|ContinueToMenu|'
                                  rb'Frontend(?: viewport=\d+x\d+)?)\r?\n){0,7}', data):
                continue
        elif path.name in ('bl2-lan.log', 'borderlands-goty-lan.log'):
            with path.open('rb') as log:
                if not lan_header.fullmatch(log.readline(96)):
                    if path.name != 'borderlands-goty-lan.log':
                        continue
                    log.seek(0)
                    if not any(probe.match(line) for line in log):
                        continue
        elif path.name in ('bo3-launch.txt', 'bo3-last.txt'):
            with path.open('rb') as log:
                first, second = log.readline(160), log.readline(160)
            if path.name == 'bo3-launch.txt':
                if not (re.fullmatch(rb'BlackOps3\.exe PE=[0-9A-F]{8}\r?\n', first)
                        and second.startswith((b'[PartyDeck] stage=', b'./boiii.exe -launch ', b'Wine-Proton '))):
                    continue
            elif not (first.startswith('BO3 · BO3 Local Splitscreen '.encode())
                      and second.startswith(b'[PartyDeck] detected=')):
                continue
        path.unlink()


def retire_theme_overrides(base):
    """Undo the old artwork override once, leaving custom files in place."""
    art = base / 'assets/animatics'
    # A previous update may already have removed the bundled images, leaving
    # their reference in a theme that was restored later from a backup.
    if not art.is_dir() and not (base / 'install-source').is_file():
        return

    from partydeck_profiles import atomic_write
    path = '"${themePath}/art/figurines/" + {system:theme} + ".png"'
    override = f'<path>firstfile("{art}/figurines/" + {{system:name}} + ".png", {path})</path>'.encode()
    themes = base.parent.parent / 'themes'
    for layout in themes.glob('*/config/system/systemview/figurines.xml'):
        if layout.resolve() != layout or not layout.is_file():
            continue
        before = layout.read_bytes()
        if override in before:
            restored = before.replace(override, f'<path>{path}</path>'.encode())
            atomic_write(layout, restored.decode('utf-8'), layout.stat().st_mode & 0o777)

    if not art.is_dir() or art.resolve() != art:
        return
    bundled = {
        'avatar.png': '5cff155207bd7e0b5f24688b830944728ba7268052d703a3934dab2cf1298252',
        'background.jpg': '7a70fa9bff3a86c464611b91c5fc28b16d0a73e2264f0a0fef476faf39a4c919',
        'claptrap-wave.glsl': 'edd7fff2955a0ad650ab91521f6ddb761cc33e6d33d85178d83fb1c7e316e60d',
        'figurines/windows-party.png': '04ca63f5c7fee14cf3478b9ec5d5337372db75eab78c1fc9fccd1c31eb9935a2',
    }
    for name, digest in bundled.items():
        asset = art / name
        if asset.resolve() == asset and asset.is_file():
            with asset.open('rb') as stream:
                if file_digest(stream, 'sha256').hexdigest() == digest:
                    asset.unlink()
    for folder in (art / 'figurines', art):
        if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
            folder.rmdir()


def finalize(base,legacy,roms,ports):
    base,legacy,roms,ports=map(Path,(base,legacy,roms,ports))
    locks=lock_installation(base,inherited_fd=9)
    try:
        archive=base/'archive'/'legacy'
        if not archive.resolve().is_relative_to(base.resolve()):
            raise ValueError(tr('Migration refusée : destination inattendue ({p0}).',p0=archive))
        library = base.parent / LIBRARY_NAME
        migrate_library(roms, library)
        def aside(source):
            if not source.exists() or source.is_symlink():return
            archive.mkdir(parents=True,exist_ok=True)
            dest=archive/source.name
            if dest.exists():dest=archive/(source.name+'-'+str(time.time_ns()))
            source.rename(dest)
        companion = base / 'plugins' / 'WindowsParty.HKMP.dll'
        if companion.resolve() == companion and companion.is_file():
            try:
                retire_hkmp_copies(base, '25554912731f01057710158d9dce6e66507d4597a06c3ec2205bf01b2f82f825')
            except (OSError, RuntimeError) as error:
                print(tr('Nettoyage différé : {p0}', p0=error), file=sys.stderr, flush=True)
            else:
                aside(companion)
        aside(base / 'partydeck_hkmp.py')
        old=base/'party';runtime=base/'runtime'
        if old.exists() and not old.is_symlink():
            if runtime.exists():raise ValueError(tr('Migration refusée : destination inattendue ({p0}).',p0=runtime))
            old.rename(runtime)
            old.symlink_to('runtime',target_is_directory=True)
        for cleanup in (retire_profile_traces, retire_theme_overrides):
            try:
                cleanup(base)
            except (OSError, RuntimeError, ValueError) as error:
                print(tr('Nettoyage différé : {p0}', p0=error), file=sys.stderr, flush=True)
        old_lock=base/'test.lock'
        already_migrated = old_lock.is_symlink() and old_lock.resolve() == (base/'session.lock').resolve()
        if old_lock.is_symlink():old_lock.unlink()
        elif old_lock.exists():old_lock.unlink()
        old_lock.symlink_to('session.lock')
        # Old exploratory game data is archived, never discarded as cache.
        for name in ('coop', 'jeux'):
            aside(base/name)
        # After migration, data is the active XDG_DATA_HOME of Windows Party.
        if not already_migrated:
            aside(base/'data')
        for name in ('partydeck-test','partydeck'):
            path=base/name
            if path.is_symlink():path.unlink()
            elif path.exists():aside(path)
            path.symlink_to('windows-party')
        # Rewrite only a fully recognised generated shell command. User-authored
        # scripts and custom additions remain byte-for-byte intact.
        for folder in (library,ports):
            if not folder.is_dir():continue
            for entry in folder.glob('*.sh'):
                if entry.is_symlink():continue
                text=entry.read_text(errors='replace');lines=text.splitlines()
                if (entry.name=='Test LAN NFS.sh' and len(lines)==3
                    and lines[0]=='#!/bin/bash' and lines[1]=='export PARTYDECK_NFSMW_PRIVATE_LAN=1'):
                    command=shlex.split(lines[2])
                    if (len(command)==7 and command[0]=='exec' and command[2]=='party'
                        and command[1] in (str(legacy/'partydeck-test'),str(base/'partydeck-test'))
                        and command[4:]==['2','horizontal','auto']):
                        aside(entry)
                        continue
                if folder==ports and len(lines)==3 and lines[1] in ('# Entrée gérée par partydeck-test','# Entrée gérée par PartyDeck Wine'):
                    try:command=shlex.split(lines[2])
                    except ValueError:command=[]
                    if (len(command)>=3 and command[0]=='exec' and command[2] in ('jouer','coop')
                        and command[1] in (str(legacy/'partydeck-test'),str(base/'partydeck-test'))):
                        aside(entry)
                        continue
                if len(lines)!=3 or lines[1] not in ('# Entrée gérée par PartyDeck Wine','# Configuration gérée par Windows Party'):
                    continue
                try:args=shlex.split(lines[2])
                except ValueError:continue
                if len(args)<3 or args[0]!='exec':continue
                old_commands={str(root/name) for root in (base,legacy) for name in ('partydeck-test','partydeck','windows-party')}
                if args[1] not in old_commands:continue
                if args[2] not in ('profil','party','configurer','online','coop'):continue
                args[1]=str(base/'windows-party')
                after='\n'.join([*lines[:2],shlex.join(args)])+'\n'
                if after!=text:
                    archive.mkdir(parents=True,exist_ok=True)
                    backup=archive/('launchers-'+folder.name);backup.mkdir(exist_ok=True)
                    original=backup/entry.name
                    if not original.exists():original.write_bytes(entry.read_bytes())
                    entry.write_text(after);entry.chmod(0o755)
        print(tr('Migration Windows Party terminée ; anciennes données conservées dans archive.'),flush=True)
    finally:
        for stream in locks:stream.close()


if __name__=='__main__':
    try:
        if sys.argv[1]=='prepare':migrate_root(Path(sys.argv[2]),Path(sys.argv[3]))
        elif sys.argv[1]=='finalize':finalize(*sys.argv[2:6])
        else:raise ValueError('prepare|finalize')
    except (OSError,ValueError,RuntimeError,ET.ParseError) as error:
        print(str(error),file=sys.stderr);raise SystemExit(1)
