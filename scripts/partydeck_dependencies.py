"""Version-locked game dependencies shared by the launcher and portable packs."""
import argparse
from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile, ZIP_STORED

from partydeck_bottles import regular_directory
from partydeck_borderlands2 import write_bytes
from partydeck_i18n import tr


MIRROR = 'https://github.com/Thomson67/partydeck-dependencies/releases/download'
SNAPSHOT = ('https://raw.githubusercontent.com/Thomson67/partydeck-batocera/'
            'bf9e7db93a7711906dfbc6b0a155f41e2c715469/archives')
NOTICE = 'Ultimate-ASI-Loader-LICENSE.txt'


@dataclass(frozen=True)
class Asset:
    profile: str
    repo: str
    version: str
    filename: str
    cache_dir: str
    size: int
    sha256: str

    @property
    def tag(self):
        return f'{self.repo.split("/")[-1]}-v{self.version}'

    def urls(self):
        project = self.repo.split('/')[1]
        return (f'{MIRROR}/{self.tag}/{self.filename}',
                f'{SNAPSHOT}/{project}/{self.version}/{self.filename}',
                f'https://github.com/{self.repo}/releases/download/v{self.version}/{self.filename}')

    def path(self, base):
        return base / 'dependencies' / self.cache_dir / self.filename


FABLE = Asset('fable3', 'LunalFresh/Fable3-Coop', '2.5.1', 'Fable3-Coop-v2.5.1.zip', '',
              3444187, 'a22d4bab9de874ba7378c7c37e3336350d5024385f46f99f89937d5c13435eeb')
TOGETHER = Asset('nfsmw', 'StCost/nfs-most-wanted-together', '1.13.0', 'MWTogether.zip',
                 'nfsmw-together/1.13.0', 526943, '7a5c4a3f9d9cf6cfb18180565fe5d9287b4c6f5b43aa05058c94d443794fe3a0')
LOADER = Asset('nfsmw', 'ThirteenAG/Ultimate-ASI-Loader', '10.0.4', 'Ultimate-ASI-Loader-NoPDB.zip',
               'nfsmw-together/1.13.0', 1098902, 'b329e2b1fec9a64e051f4bac4d5530c6092327a090564db2c25488c47a4865d6')
CATALOG = (FABLE, TOGETHER, LOADER)


def validate(asset, data):
    if len(data) != asset.size or hashlib.sha256(data).hexdigest() != asset.sha256:
        raise ValueError(tr('Archive invalide : {p0}', p0=asset.filename))


def cached(base, asset, fetch=False):
    path = asset.path(base)
    regular_directory(path.parent)
    if path.is_file() and not path.is_symlink():
        with path.open('rb') as stream:
            data = stream.read(asset.size + 1)
        try:
            validate(asset, data)
            return data
        except ValueError:
            pass
    if not fetch:
        raise ValueError(tr('Archive locale absente ou invalide : {p0}', p0=asset.filename))
    errors = []
    for url in asset.urls():
        print(tr('Téléchargement de {p0}', p0=url), flush=True)
        try:
            with urlopen(url, timeout=30) as response:
                data = response.read(asset.size + 1)
            validate(asset, data)
        except (OSError, HTTPException, ValueError) as error:
            errors.append(f'{url}: {error}')
            continue
        write_bytes(path, data)
        return data
    raise OSError('\n'.join(errors))


def selection(profiles):
    if not profiles or set(profiles) - {asset.profile for asset in CATALOG}:
        raise ValueError(tr('Sélection de profils invalide.'))
    return [asset for asset in CATALOG if asset.profile in profiles]


def manifest(assets):
    return {'format': 1, 'profiles': sorted({a.profile for a in assets}),
            'archives': {a.filename: a.sha256 for a in assets}}


def export_pack(base, target, profiles):
    assets = selection(profiles)
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with ZipFile(staging, 'w', compression=ZIP_STORED) as pack:
            pack.writestr('manifest.json', json.dumps(manifest(assets), indent=2))
            if LOADER in assets:
                pack.write(Path(__file__).with_name(NOTICE), NOTICE)
            for asset in assets:
                pack.writestr(asset.filename, cached(base, asset, fetch=True))
        # Reserve the name without replacing an existing backup, including on FAT/exFAT.
        with target.open('xb'):
            pass
        try:
            os.replace(staging, target)
        except OSError:
            target.unlink(missing_ok=True)
            raise
    finally:
        staging.unlink(missing_ok=True)


def import_pack(base, source):
    invalid = tr('Pack incompatible ou incomplet.')
    with ZipFile(source) as pack:
        index = pack.getinfo('manifest.json')
        if index.file_size > 8192:
            raise ValueError(invalid)
        descriptor = json.loads(pack.read(index))
        if not isinstance(descriptor, dict) or not isinstance(descriptor.get('profiles'), list):
            raise ValueError(invalid)
        profiles = descriptor['profiles']
        if not all(isinstance(p, str) for p in profiles):
            raise ValueError(invalid)
        assets = selection(profiles)
        if descriptor != manifest(assets):
            raise ValueError(invalid)
        expected = ['manifest.json', *(a.filename for a in assets)]
        if LOADER in assets:
            expected.append(NOTICE)
        if sorted(pack.namelist()) != sorted(expected):
            raise ValueError(invalid)
        if LOADER in assets:
            notice = Path(__file__).with_name(NOTICE).read_bytes()
            if pack.getinfo(NOTICE).file_size != len(notice) or pack.read(NOTICE) != notice:
                raise ValueError(invalid)
        checked = []
        for asset in assets:
            if pack.getinfo(asset.filename).file_size != asset.size:
                raise ValueError(invalid)
            data = pack.read(asset.filename)
            validate(asset, data)
            checked.append((asset.path(base), data))
    for path, data in checked:
        regular_directory(path.parent)
        write_bytes(path, data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('base', type=Path)
    actions = parser.add_subparsers(dest='action', required=True)
    export = actions.add_parser('exporter')
    export.add_argument('archive', type=Path)
    export.add_argument('profiles', nargs='*', metavar='fable3|nfsmw')
    actions.add_parser('importer').add_argument('archive', type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'exporter':
            export_pack(args.base, args.archive, args.profiles or sorted({a.profile for a in CATALOG}))
        else:
            import_pack(args.base, args.archive)
    except (OSError, KeyError, ValueError, BadZipFile, RuntimeError) as error:
        parser.exit(1, f'{error}\n')
    print(tr('Pack vérifié : {p0}', p0=args.archive))


if __name__ == '__main__':
    main()
