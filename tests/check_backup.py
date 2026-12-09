"""Round-trip a complete local snapshot and reject unsafe member ordering."""
import fcntl
import io
import os
from pathlib import Path
import sys
import tarfile
import tempfile
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from partydeck_backup import Layout, export_archive, restore_archive


with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    layout = Layout(root/'userdata')
    for folder in (layout.base, layout.saves, layout.bottles, layout.roms):
        folder.mkdir(parents=True)
    (layout.base/'windows-party').write_text('#!/bin/sh\n')
    (layout.base/'windows-party').chmod(0o755)
    (layout.base/'dependencies').mkdir()
    (layout.base/'dependencies/mod.zip').write_bytes(b'package')
    (layout.saves/'hero').write_bytes(b'save')
    (layout.bottles/'z:').symlink_to('/')
    os.link(layout.saves/'hero', layout.saves/'hero-link')
    (layout.roms/'library.sh').write_text('game')
    archive = root/'copy.zip'
    with (layout.base/'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            export_archive(layout, archive)
        except RuntimeError:
            pass
        else:
            raise AssertionError('open session accepted')
    export_archive(layout, archive)
    (layout.saves/'hero').write_bytes(b'new')
    (layout.base/'dependencies/mod.zip').unlink()
    suffix = restore_archive(layout, archive)
    assert (layout.saves/'hero').read_bytes() == b'save'
    assert (layout.saves/'hero').samefile(layout.saves/'hero-link')
    assert (layout.saves.with_name(layout.saves.name + suffix)/'hero').read_bytes() == b'new'
    assert (layout.base/'dependencies/mod.zip').read_bytes() == b'package'
    assert (layout.bottles/'z:').readlink() == Path('/')
    assert (layout.roms/'library.sh').read_text() == 'game'
    # Simulate failure after a previous section was activated.
    original_rename = Path.rename
    def fail(source, target):
        if source.name.startswith('.partydeck-import-') and target == layout.saves:
            raise OSError('simulated restore failure')
        return original_rename(source, target)
    (layout.base/'sentinel').touch()
    try:
        with patch.object(Path, 'rename', fail):
            restore_archive(layout, archive)
    except OSError:
        pass
    assert (layout.base/'sentinel').exists() and layout.saves.is_dir()
    # Disallow a member beneath a symlink, including after a tar end marker.
    bad = root/'bad.zip'
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(bad,'w') as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == 'players.tar':
                buf = io.BytesIO()
                with tarfile.open(fileobj=buf, mode='w') as tar:
                    tar.addfile(tarfile.TarInfo('z:/unexpected'))
                data += buf.getvalue()
            dst.writestr(name,data)
    try:
        restore_archive(layout,bad)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid overlay accepted')
    assert (layout.base/'sentinel').exists()
print('Backup round trip, locks, rollback and unsafe archive checks passed.')
