"""Portable snapshots of PartyDeck-owned directories on Batocera."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile
from uuid import uuid4
import zipfile

from partydeck_i18n import tr
from partydeck_storage import ensure_idle, maintenance_lock, mounted_paths
from partydeck_uninstall import Layout

FORMAT = 'partydeck-backup-v1'
LOCKS = ('session.lock', 'storage.lock')
TAR_ATTRS = ['--xattrs', '--xattrs-include=user.*', '--xattrs-include=trusted.overlay.*']


def roots(layout):
    return {'installation': layout.base, 'library': layout.roms,
            'players': layout.bottles, 'saves': layout.saves}


def default_dir(layout):
    return layout.userdata / 'backups/partydeck'


def locations(layout, archive):
    mounts = mounted_paths()
    for path in roots(layout).values():
        if path.resolve() != path or (path.exists() and not path.is_dir()):
            raise ValueError(tr('Dossier PartyDeck redirigé ou invalide : {p0}', p0=path))
        if any(m == path or path in m.parents for m in mounts):
            raise ValueError(tr('Dossier PartyDeck encore monté : {p0}', p0=path))
        if archive.resolve().is_relative_to(path):
            raise ValueError(tr('Placez l’archive en dehors des dossiers PartyDeck.'))


def export_archive(layout, archive):
    archive = Path(archive).absolute()
    locations(layout, archive)
    with maintenance_lock(layout.base):
        ensure_idle(layout.base)
        if os.path.lexists(archive):
            raise FileExistsError(archive)
        sources = {k: v for k, v in roots(layout).items() if v.is_dir()}
        archive.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=archive.parent, prefix='.partydeck-', delete=False) as tmp:
            temporary = Path(tmp.name)
        try:
            with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as out:
                out.writestr('manifest.json', json.dumps(dict(format=FORMAT, sections=list(sources))))
                for key, path in sources.items():
                    exclude = ['--exclude=./' + name for name in LOCKS] if key == 'installation' else []
                    cmd = ['tar', *TAR_ATTRS, '--sparse', '--one-file-system', *exclude, '-cf', '-', '-C', str(path), '.']
                    with out.open(key + '.tar', 'w', force_zip64=True) as member:
                        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
                            try:
                                shutil.copyfileobj(proc.stdout, member, 1024 * 1024)
                            finally:
                                proc.stdout.close()
                            if proc.wait():
                                raise RuntimeError(tr('Échec de la lecture de {p0}.', p0=path))
            # Reserve the final name on FAT/exFAT too. Only expose complete archive data.
            fd = os.open(archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            try:
                os.replace(temporary, archive)
            except BaseException:
                archive.unlink()
                raise
        finally:
            temporary.unlink(missing_ok=True)
    return archive


def invalid():
    return ValueError(tr('Archive PartyDeck invalide ou incompatible.'))


def validate(member, section):
    """External Wine symlink targets are valid, extracting through one is not."""
    entries = {}
    hardlinks = {}
    with tarfile.open(fileobj=member, mode='r|', ignore_zeros=True) as tar:
        for item in tar:
            path = PurePosixPath(item.name)
            if path.is_absolute() or '..' in path.parts or path in entries:
                raise invalid()
            if section == 'installation' and path.parts[:1] in [(name,) for name in LOCKS]:
                raise invalid()
            if item.islnk():
                hardlinks[path] = PurePosixPath(item.linkname)
            elif not (item.isfile() or item.isdir() or item.issym() or item.isfifo() or
                      (item.ischr() and item.devmajor == 0 and item.devminor == 0)):
                raise invalid()
            entries[path] = item.type
    if entries.get(PurePosixPath('.')) != tarfile.DIRTYPE:
        raise invalid()
    for path in entries:
        if path.parts and entries.get(path.parent) != tarfile.DIRTYPE:
            raise invalid()
    for target in hardlinks.values():
        if entries.get(target) not in tarfile.REGULAR_TYPES:
            raise invalid()
    # Read through ZIP's end-of-member CRC check before extracting.
    while member.read(1024 * 1024):
        pass


def restore_archive(layout, archive):
    archive = Path(archive)
    locations(layout, archive)
    destinations = roots(layout)
    with maintenance_lock(layout.base), ExitStack() as cleanup, zipfile.ZipFile(archive) as source:
        ensure_idle(layout.base)
        if source.getinfo('manifest.json').file_size > 8192:
            raise invalid()
        manifest = json.loads(source.read('manifest.json'))
        keys = manifest.get('sections') if isinstance(manifest, dict) else None
        if not isinstance(keys, list) or not all(isinstance(k, str) and k in destinations for k in keys):
            raise invalid()
        if (manifest.get('format') != FORMAT or 'installation' not in keys or len(set(keys)) != len(keys)
                or sorted(source.namelist()) != sorted(['manifest.json', *(k + '.tar' for k in keys)])):
            raise invalid()
        staged = {}
        for key in keys:
            dest = destinations[key]
            dest.parent.mkdir(parents=True, exist_ok=True)
            folder = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix='.partydeck-import-', dir=dest.parent)))
            with source.open(key + '.tar') as member:
                validate(member, key)
            with source.open(key + '.tar') as member:
                with subprocess.Popen(['tar', *TAR_ATTRS, '--no-same-owner', '--ignore-zeros', '-xpf', '-', '-C', str(folder)],
                                      stdin=subprocess.PIPE) as proc:
                    try:
                        shutil.copyfileobj(member, proc.stdin, 1024 * 1024)
                    finally:
                        proc.stdin.close()
                    if proc.wait():
                        raise invalid()
            staged[key] = folder
        launcher = staged['installation'] / 'windows-party'
        if launcher.is_symlink() or not launcher.is_file() or not os.access(launcher, os.X_OK):
            raise invalid()
        for name in LOCKS:
            os.link(layout.base / name, staged['installation'] / name)
        suffix = '.before-import-' + uuid4().hex[:12]
        moved = []
        try:
            for key, folder in staged.items():
                dest = destinations[key]
                old = dest.with_name(dest.name + suffix) if dest.exists() else None
                if old:
                    dest.rename(old)
                moved.append((dest, old, folder))
                folder.rename(dest)
        except BaseException:
            for dest, old, folder in reversed(moved):
                if not folder.exists():
                    dest.rename(folder)
                if old:
                    old.rename(dest)
            raise
    return suffix


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('exporter', 'importer'))
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    layout = Layout()
    if args.action == 'exporter':
        print(export_archive(layout, args.archive))
    else:
        suffix = restore_archive(layout, args.archive)
        print(tr('Restauration terminée. Anciens dossiers conservés avec le suffixe {p0}.', p0=suffix))


if __name__ == '__main__':
    try:
        main()
    except (OSError, EOFError, ValueError, RuntimeError, tarfile.TarError, zipfile.BadZipFile, KeyError) as error:
        raise SystemExit(str(error))
