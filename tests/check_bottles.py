"""Real-file migration, Windows deduplication and interrupted transition recovery."""
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_bottles as b
from partydeck_storage import clean_game, snapshot, identity


def check_named_bottles(root):
    base, saves = root/'app', root/'saves'
    with (patch.object(b, 'ROOT', root/'bottles'),
          patch('partydeck_storage.mounted_paths', return_value=set()),
          patch('partydeck_storage.umu_mounts', return_value=set())):
        players = b.ROOT/'players'
        original = root/'roms'/'Jeu déjà installé.wsquashfs'
        digest, saved = identity(original)
        area = players/digest
        prefix = area/'j1/prefixes/runner/game.wine'
        (prefix/'drive_c').mkdir(parents=True)
        registry = prefix/'user.reg'
        registry.write_text('private data')
        info = registry.stat()
        view = area/'j1/windows/slot/view'
        view.mkdir(parents=True)
        (prefix/'drive_c/windows').symlink_to(view)
        save_player = saves/saved/'j1'
        save_player.mkdir(parents=True)
        (save_player/'prefixes').symlink_to(area/'j1/prefixes')
        materialized = base/'runtime'/digest/'j1/umu-private/materialized-prefixes/pfx'
        materialized.mkdir(parents=True)
        (materialized/'windows').symlink_to(view)
        profile = base/'profiles'/f'{digest}.json'
        profile.parent.mkdir(parents=True)
        # A profile can still identify a bottle when the source has moved.
        profile.write_text(json.dumps({'rom': str(original)}))

        orphan = root/'roms'/'Ancien jeu.wine'
        orphan_id, save_name = identity(orphan)
        (players/orphan_id/'j1').mkdir(parents=True)
        (saves/save_name).mkdir(parents=True)
        (players/'ffffffffffffffff').symlink_to(area, target_is_directory=True)

        generation = [str(original), 1, 2, 3, 4, 5]
        key = b._seed_key(generation)
        seed = b.ROOT/'seeds'/key
        (seed/'windows').mkdir(parents=True)
        (seed/'windows/kernel.dll').write_text('Windows base')
        (seed/'complete.json').write_text(json.dumps(generation))

        with patch('partydeck_storage.mounted_paths', return_value={prefix}):
            b.name_existing_bottles(base, saves)
        assert area.is_dir()
        assert b._seed_path(seed/'windows').parent.name == f'{original.name} [{key[:16]}]'
        assert (b._seed_path(seed/'windows')/'kernel.dll').read_text() == 'Windows base'
        assert not seed.exists()

        # A restart repairs both kinds of links after a rename interrupted
        # before the new paths were installed.
        with patch.object(b, '_finish_game_move', side_effect=OSError('simulated interruption')):
            b.name_existing_bottles(base, saves)
        existing = players/original.name
        assert existing.is_dir() and not existing.is_symlink() and not area.exists()
        assert os.readlink(save_player/'prefixes') == str(area/'j1/prefixes')
        b.name_existing_bottles(base, saves)
        assert b.game_directory(digest) == existing
        assert b.game_directory(orphan_id) == players/orphan.stem
        assert (save_player/'prefixes').resolve() == existing/'j1/prefixes'
        new_view = existing/view.relative_to(area)
        assert (materialized/'windows').resolve() == new_view
        assert (existing/prefix.relative_to(area)/'drive_c/windows').resolve() == new_view
        assert (existing/registry.relative_to(area)).stat().st_ino == info.st_ino
        assert (existing/registry.relative_to(area)).read_text() == 'private data'
        assert json.loads((existing/b.GAME_RECEIPT).read_text()) == {'id': digest, 'rom': str(original)}
        (new_view.parent/'state.json').write_text(json.dumps({'seed': str(seed/'windows')}))
        with patch.object(b.subprocess, 'run') as mount:
            assert b.mount_windows(base/'runtime'/digest/'j1') == [new_view]
        assert any(str(b._seed_path(seed/'windows')) in arg for call in mount.call_args_list
                   for arg in call.args[0])
        row = next(row for row in snapshot(base, saves)['games'] if row['rom'] == str(original))
        assert row['bottles'] > 0

        fresh = root/'roms'/'Bottles'/'Nouveau jeu.wine'
        fresh_id, fresh_save = identity(fresh)
        fresh_bottle = b.prepare_game_directory(base, saves, fresh)
        assert fresh_bottle == players/fresh.name and fresh_bottle.is_dir()
        assert not fresh_bottle.is_symlink() and not (players/fresh_id).exists()
        assert json.loads((fresh_bottle/b.GAME_RECEIPT).read_text())['rom'] == str(fresh)

        duplicate = root/'autres jeux'/fresh.name
        duplicate_id, _ = identity(duplicate)
        duplicate_bottle = b.prepare_game_directory(base, saves, duplicate)
        assert duplicate_bottle == players/f'{fresh.name} [{duplicate_id}]'
        assert not duplicate_bottle.is_symlink() and b.game_directory(duplicate_id) == duplicate_bottle

        with patch('partydeck_storage.SAVES', saves):
            (saves/fresh_save/'j1'/'windows').mkdir(parents=True)
            assert clean_game(base, fresh)
        assert not fresh_bottle.exists()
        assert (saves/fresh_save/'j1'/'windows').is_dir()
        assert duplicate_bottle.is_dir() and existing.is_dir()

        shutil.rmtree(existing)
        recreated = b.prepare_game_directory(base, saves, original)
        assert recreated == existing
        runtime = base/'runtime'/digest/'j1'
        b.migrate(runtime, save_player)
        assert not (save_player/'prefixes').is_symlink()
        assert (recreated/'j1/prefixes').is_dir()


with tempfile.TemporaryDirectory() as folder:
    check_named_bottles(Path(folder))


def check_copy_verification(case):
    """Reproduce a successful cp with unchanged metadata but wrong DLL bytes."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        upper, lower, objects = root/'upper', root/'lower', root/'objects'
        src = upper/'system32/d3d12core.dll'
        dest = lower/src.relative_to(upper)
        src.parent.mkdir(parents=True)
        payload = b'Windows runtime' * 8192
        src.write_bytes(payload)
        src.chmod(0o775)
        before = src.stat()
        key = b._key(src, before, b._attributes(src))
        obj = objects/key[:2]/key
        if case == 'existing':
            obj.parent.mkdir(parents=True)
            obj.write_bytes(b'bad object')
        attempts = []
        real_run = subprocess.run

        def copy(command, **kwargs):
            if command[0] != 'cp':
                return real_run(command, **kwargs)
            mode = next(arg.split('=')[1] for arg in command if arg.startswith('--reflink='))
            tmp = Path(command[-1])
            assert list(tmp.parent.glob('.object-*')) == [tmp]
            attempts.append(mode)
            if case == 'io':
                raise subprocess.CalledProcessError(1, command)
            result = real_run(command, **kwargs)
            if case == 'changed':
                src.write_bytes(b'updated')
            elif case == 'both' or (case == 'retry' and mode == 'auto'):
                with tmp.open('r+b') as out:
                    out.write(b'X')
                os.utime(tmp, ns=(before.st_atime_ns, before.st_mtime_ns))
                assert b.copy_metadata(tmp.stat()) == b.copy_metadata(before)
            return result

        with patch.object(b.subprocess, 'run', side_effect=copy):
            if case in ('normal', 'retry'):
                assert b.compact_tree(upper, lower, objects, copy_up_origin=True)['files'] == 1
                assert not src.exists() and dest.samefile(obj) and obj.read_bytes() == payload
                assert b.copy_metadata(dest.stat()) == b.copy_metadata(before)
                # Wine can restore this same DLL on the next launch.
                shutil.copy2(dest, src)
                assert b.compact_tree(upper, lower, objects, copy_up_origin=True)['files'] == 1
                assert not src.exists() and dest.samefile(obj) and dest.read_bytes() == payload
                assert obj.stat().st_nlink == 2 and list(dest.parent.iterdir()) == [dest]
            else:
                try:
                    b.compact_tree(upper, lower, objects, copy_up_origin=True)
                except (RuntimeError, subprocess.CalledProcessError) as error:
                    assert isinstance(error, subprocess.CalledProcessError) == (case == 'io')
                else:
                    raise AssertionError(f'Unverified copy accepted: {case}')
                assert src.read_bytes() == (b'updated' if case == 'changed' else payload)
                assert not dest.exists()
                if case == 'existing':
                    assert obj.read_bytes() == b'bad object'
                else:
                    assert not obj.exists()
        assert not list(objects.rglob('.object-*'))
        assert attempts == ([] if case == 'existing' else
                            ['auto', 'never'] if case in ('retry', 'both') else ['auto'])


for case in ('normal', 'retry', 'both', 'changed', 'existing', 'io'):
    check_copy_verification(case)
print('Bottles: verified fallback, unchanged source, I/O errors and damaged objects checked.')


def fixture(root, count=2):
    original=root/'Game.wine'
    windows=original/'drive_c/windows'
    windows.mkdir(parents=True)
    (windows/'system32').mkdir()
    (windows/'system32/shared.dll').write_bytes(b'Windows runtime'*8192)
    (windows/'inherited.txt').write_text('original Windows file')
    players=[]
    digest,name=identity(original)
    for i in range(1,count+1):
        player=root/'app/runtime'/digest/f'j{i}';player.mkdir(parents=True)
        saves=root/'saves'/name/f'j{i}';saves.mkdir(parents=True)
        prefix=saves/'prefixes/Runner/Game.wine'
        (prefix/'drive_c').mkdir(parents=True)
        shutil.copytree(windows,prefix/'drive_c/windows')
        users=prefix/'drive_c/users/root/AppData'
        users.mkdir(parents=True)
        (users/'progress.dat').write_text(f'private save J{i}')
        (prefix/'user.reg').write_text(f'private registry J{i}')
        (saves/'windows').mkdir();(saves/'windows/slot.sav').write_text(f'external J{i}')
        players.append((player,saves))
    return original,players


def run():
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        with patch.object(b,'ROOT',root/'bottles'):
            original,players=fixture(root)
            before={}
            for player,saves in players:
                before[player.name]=(saves/'prefixes/Runner/Game.wine/drive_c/users/root/AppData/progress.dat').read_bytes()
                b.prepare(player,saves,original,original)
                area=b.location(player)
                assert saves.joinpath('prefixes').is_symlink()
                assert (area/'prefixes/Runner/Game.wine').is_dir()
                assert not (area/'prefixes/Runner/Game.wine').is_symlink()
                assert (area/'prefixes/Runner/Game.wine/drive_c/users/root/AppData/progress.dat').read_bytes()==before[player.name]
                assert (area/'prefixes/Runner/Game.wine/user.reg').read_text()==f'private registry {player.name.upper()}'
                assert (saves/'windows/slot.sav').read_text()==f'external {player.name.upper()}'
                slot=next((area/'windows').iterdir())
                assert not (slot/'upper/system32/shared.dll').exists()
                assert (slot/'lower/system32/shared.dll').read_bytes()==(original/'drive_c/windows/system32/shared.dll').read_bytes()
            objects=list((b.ROOT/'objects').glob('[a-f0-9][a-f0-9]/'+'[a-f0-9]'*64))
            assert len(objects)==2
            assert all(p.stat().st_nlink==3 for p in objects) # one store + two private manifests
            # Repeated preparation is idempotent and retains all private files.
            for player,saves in players:b.prepare(player,saves,original,original)
            # A newly created player gets no technical compatibility entry in saves.
            fresh=root/'app/runtime'/players[0][0].parent.name/'j3';fresh.mkdir()
            save3=players[0][1].parent/'j3';save3.mkdir()
            b.prepare(fresh,save3,original,original)
            assert not (save3/'prefixes').exists()
            assert not (save3/'content').exists()
            # Recover rename interrupted before creation of the old absolute alias.
            player,saves=players[0];area=b.location(player)
            (saves/'prefixes').unlink()
            b.atomic_json(area/'.migrate-prefixes.json',str((saves/'prefixes').absolute()))
            b.migrate(player,saves)
            assert (saves/'prefixes').resolve()==area/'prefixes'
            # Conflicting source and destination must never be merged or deleted.
            (saves/'prefixes').unlink();(saves/'prefixes').mkdir()
            (saves/'prefixes/precious').write_text('keep')
            try:b.migrate(player,saves);raise AssertionError('conflict accepted')
            except RuntimeError:pass
            assert (saves/'prefixes/precious').read_text()=='keep'
            # Global report counts shared inode allocations only once.
            report=snapshot(root/'app',root/'saves')
            assert report['categories']['bottles']>0
            assert report['total']==sum(report['categories'].values())
            # Garbage collection never removes any referenced object or unknown file.
            assert b.collect_objects()==0
            loose=b.ROOT/'objects/aa'/('a'*64);loose.parent.mkdir(exist_ok=True);loose.write_text('unreferenced')
            unknown=loose.parent/'do-not-delete';unknown.write_text('user')
            assert b.collect_objects()>0 and not loose.exists() and unknown.exists()
    # Failure to hardlink/cross-device compaction leaves the private data intact.
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder);upper=root/'upper';upper.mkdir();(upper/'data.dll').write_bytes(b'keep')
        with patch.object(b.os,'link',side_effect=OSError(errno.EXDEV,'cross-device')):
            assert b.compact_tree(upper,root/'lower',root/'objects')['files']==0
        assert (upper/'data.dll').read_bytes()==b'keep'

    # Compressed Windows extraction is cached per archive generation. The
    # extraction process is stubbed here; actual OverlayFS is tested separately.
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        original,players=fixture(root)
        archive=root/'Game.wsquashfs';archive.write_bytes(b'archive generation 1')
        real_run=b.subprocess.run
        extractions=[]
        def extract(command,**kwargs):
            if command[0]=='unsquashfs':
                destination=Path(command[command.index('-d')+1])
                shutil.copytree(original/'drive_c/windows',destination/'drive_c/windows',symlinks=True)
                extractions.append(command)
                return type('Result',(),dict(returncode=0,stderr=''))()
            return real_run(command,**kwargs)
        with patch.object(b,'ROOT',root/'bottles'),patch.object(b.subprocess,'run',side_effect=extract):
            seed=b.seed_windows(archive,archive)
            assert (seed/'system32/shared.dll').read_bytes()==(original/'drive_c/windows/system32/shared.dll').read_bytes()
            assert b.seed_windows(archive,archive)==seed and len(extractions)==1
            archive.write_bytes(b'archive generation 2 changed')
            assert b.seed_windows(archive,archive)!=seed and len(extractions)==2
        # A small game-only WSquashFS is valid, and a failed extraction still
        # stops instead of being treated as an empty Windows tree.
        bare = root/'Game only.wsquashfs'
        bare.write_bytes(b'no Windows directory')
        with patch.object(b, 'ROOT', root/'bottles'), patch.object(b.subprocess, 'run') as run:
            run.return_value.returncode = 0
            assert b.seed_windows(bare, bare) is None
            run.return_value.returncode = 2
            try:
                b.seed_windows(bare, bare)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Failed extraction was ignored')
    print('Bottles: private saves/registries, shared Windows inodes, migration recovery/conflicts, safe hardlink fallback and accounting verified.')


def test_retire():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        rom = root/'Left 4 Dead 2.wsquashfs'
        player = root/'runtime'/'0123456789abcdef'/'j1'
        with patch.object(b, 'ROOT', root/'bottles'), patch('partydeck_storage.umu_mounts', return_value=set()):
            area = b.location(player)
            prior, current = (area/'prefixes'/runner/(rom.name + '.wine')
                              for runner in ('wine-proton', 'modern-UMU'))
            for prefix in (prior, current):
                prefix.mkdir(parents=True)
            from hashlib import sha256
            slot = area/'windows'/sha256(os.fsencode(prior.relative_to(area)/'drive_c/windows')).hexdigest()[:24]
            slot.mkdir(parents=True)
            exports = root/'saves'
            exports.mkdir()
            other = prior.parent/'other.wine'
            other.mkdir()
            report = '/userdata/system/wine-bottles/windows/modern-UMU/' + current.name
            assert b.retire_runner_bottles(player, rom, str(current)) == 0
            assert b.retire_runner_bottles(player, rom, report) == 1
            assert current.is_dir() and other.is_dir() and exports.is_dir()
            assert not prior.exists() and not slot.exists()


if __name__=='__main__':run()
if __name__=='__main__':test_retire()

# UMU authorization remains confined to this player's known Windows views.
with tempfile.TemporaryDirectory() as folder:
    import hashlib
    root=Path(folder);runner=root/'Runner-UMU'
    helper=runner/'umu-batocera/prefix-isolation.py';helper.parent.mkdir(parents=True)
    source='''from pathlib import Path

def isolate(prefix, windows, path):
    if not windows.resolve().is_relative_to(prefix):
        raise ValueError('Windows directory escapes the prefix')
    shared = not path.is_symlink() and path.stat().st_nlink > 1
    return shared
'''
    helper.write_text(source)
    manifest=helper.with_name('integrity.sha256')
    manifest.write_text(hashlib.sha256(source.encode()).hexdigest()+'  umu-batocera/prefix-isolation.py\n')
    windows=root/'private-view';windows.mkdir();file=windows/'file';file.write_bytes(b'Windows')
    os.link(file,windows/'other-link')
    b.adapt_prefix_isolation([runner],[windows])
    assert manifest.read_text().split()[0]==hashlib.sha256(helper.read_bytes()).hexdigest()
    scope={};exec(helper.read_text(),scope)
    assert scope['isolate'](root/'prefix',windows,file) is False
    try:scope['isolate'](root/'prefix',root/'other-player',file);raise AssertionError('other player accepted')
    except ValueError:pass
    helper.write_text(source)
    manifest.write_text('0'*64+'  umu-batocera/prefix-isolation.py\n')
    try:b.adapt_prefix_isolation([runner],[windows]);raise AssertionError('invalid integrity accepted')
    except RuntimeError:pass
    assert helper.read_text()==source
print('Private UMU adapter: exact view authorization, other-player rejection and original integrity verification pass.')

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    rom = root/'Diablo II Resurrected.wine'
    relative = Path('drive_c/Diablo II Resurrected/data/data')
    archives = rom/relative
    archives.mkdir(parents=True)
    (rom/'autorun.cmd').write_text('DIR=drive_c/Diablo II Resurrected\nCMD=D2RLoader.exe\n')
    backing = root/'physical'
    backing.mkdir()
    for name in ('data.000', 'data.001', 'data.002', 'data.003', 'archive.idx'):
        (archives/name).write_bytes(b'original')
        shutil.copy2(archives/name, backing/name)

    getxattr = os.getxattr

    def find_backing(path, key, **options):
        if key == 'user.mergerfs.fullpath':
            return os.fsencode(backing/path.name)
        if key == 'user.mergerfs.allpaths':
            physical = os.fsencode(backing/path.name)
            return physical if path.name != 'data.003' else physical + b'\0/another/branch/data.003'
        return getxattr(path, key, **options)

    commands = []

    def clone(command, **options):
        assert command[:4] == ['cp', '--reflink=always', '--preserve=all', '--']
        source = Path(command[-2])
        assert source.parent == backing
        commands.append(source.name)
        if source.name == 'data.002':
            return subprocess.CompletedProcess(command, 1)
        shutil.copy2(source, command[-1])
        return subprocess.CompletedProcess(command, 0)

    area = root/'bottle'
    with patch.object(os, 'getxattr', side_effect=find_backing), patch.object(b.subprocess, 'run', side_effect=clone):
        prepared = b.stage_d2r_archives(area, rom)
    assert commands == ['data.000', 'data.001', 'data.002']
    assert set(prepared) == {relative/'data.000', relative/'data.001'}
    upper = area/'content/upper'/relative
    assert not (upper/'archive.idx').exists()
    assert not (upper/'data.002').exists() and not (upper/'data.003').exists()
    modified = upper/'data.001'
    modified.write_bytes(b'modified')
    source_stat = (archives/'data.001').stat()
    os.utime(modified, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
    compare = b.filecmp.cmp
    with patch.object(b.filecmp, 'cmp', wraps=compare) as checked:
        assert b.prune_d2r_archives(area, rom, prepared=prepared) == 0
        checked.assert_called_once_with(modified, archives/'data.001', shallow=False)
    assert not (upper/'data.000').exists()
    assert modified.read_bytes() == b'modified'
    assert (archives/'data.001').read_bytes() == b'original'
    # Simulate a filesystem where even restored mtime and ctime match. The
    # private bytes must survive an inconclusive staging clock check.
    key = relative/'data.001'
    same = {key: (b.file_identity(source_stat), b.file_identity(modified.stat()))}
    with patch.object(os, 'utime', side_effect=OSError('clock unavailable')):
        ambiguous = b._settle_d2r_clones(root, same)
    with patch.object(b.filecmp, 'cmp', wraps=compare) as checked:
        assert b.prune_d2r_archives(area, rom, prepared=ambiguous) == 0
        checked.assert_called_once_with(modified, archives/'data.001', shallow=False)
    assert modified.read_bytes() == b'modified'
print('Diablo II: reflink-only staging, mergerfs branch selection and safe archive cleanup verified.')

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    rom = root/'Game[Tkg].wsquashfs'
    rom.touch()
    area = root/'players'/rom.name/'j1'
    upper = area/'prefixes/TKG-v41'/(rom.name + '.wine')
    relative = Path('drive_c/Game/data/data')
    lower = root/'lower'
    data = lower/relative
    data.mkdir(parents=True)
    for name in ('data.000', 'data.001', 'data.002', 'config.idx'):
        (data/name).write_bytes(b'original')
    shutil.copytree(lower, upper)
    changed = upper/relative/'data.001'
    changed.write_bytes(b'modified')
    shutil.copystat(data/changed.name, changed)
    (data/'data.002').unlink()
    def mock_mount(cmd, **kwargs):
        mount = Path(cmd[-1])
        if cmd[0] == 'mount':
            assert cmd[-2] == str(rom) and 'ro' in cmd[4].split(',')
            shutil.copytree(lower, mount, dirs_exist_ok=True)
        else:
            assert cmd[0] == 'umount'
            shutil.rmtree(mount/'drive_c')
    with patch.object(b.subprocess, 'run', side_effect=mock_mount), patch('partydeck_storage.umu_mounts', return_value=set()):
        assert b.prune_d2r_archives(area, rom) > 0
    assert not (upper/relative/'data.000').exists()
    assert changed.read_bytes() == b'modified'
    assert (upper/relative/'data.002').is_file() and (upper/relative/'config.idx').is_file()
print('D2R wsquashfs: only verified identical CASC copy-ups reclaimed.')

for subdir in (Path('.'), Path('Diablo II')):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        rom = root/'Game.pc'
        area = root/'player'
        data = subdir/'Data/data'
        (rom/data).mkdir(parents=True)
        if subdir.parts:
            (rom/'autorun.cmd').write_text(f'DIR={subdir}\n')
        (rom/data/'data.000').write_bytes(b'original')
        (rom/data/'data.001').write_bytes(b'original')
        (rom/data/'saves.dat').touch()
        (area/'content/upper').mkdir(parents=True)
        def mock_clone(cmd, **kwargs):
            assert cmd[1] == '--reflink=always'
            shutil.copy2(*cmd[-2:])
            return subprocess.CompletedProcess(cmd, 0)
        with patch.object(b.subprocess, 'run', side_effect=mock_clone):
            clones = b.stage_d2r_archives(area, rom)
        assert set(clones) == {data/'data.000', data/'data.001'}
        private = area/'content/upper'/data
        (private/'data.001').write_bytes(b'modified')
        shutil.copystat(rom/data/'data.001', private/'data.001')
        b.prune_d2r_archives(area, rom, prepared=clones)
        assert not (private/'data.000').exists()
        assert (private/'data.001').read_bytes() == b'modified'
print('D2R .pc: root and nested CASC directories verified.')
