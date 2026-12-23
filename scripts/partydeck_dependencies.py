"""Version-locked game dependencies shared by the launcher and portable packs."""
import argparse
from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

from partydeck_bottles import regular_directory
from partydeck_i18n import tr


MIRROR = 'https://github.com/Thomson67/partydeck-dependencies/releases/download'
SNAPSHOT = ('https://raw.githubusercontent.com/Thomson67/partydeck-batocera/'
            'bf9e7db93a7711906dfbc6b0a155f41e2c715469/archives')
NOTICE = 'Ultimate-ASI-Loader-LICENSE.txt'
DUALSENSE_NOTICE = 'DyingLightScePad-4.0-CREDITS.txt'


@dataclass(frozen=True)
class Asset:
    profile: str
    repo: str
    version: str
    filename: str
    cache_dir: str
    size: int
    sha256: str

    origin: str = ''
    fallback: str = ''
    mirror: str = ''
    parts: int = 1

    @property
    def tag(self):
        return f'{self.repo.split("/")[-1]}-v{self.version}'

    def urls(self):
        if self.origin:
            return tuple(filter(None, (f'{MIRROR}/{self.mirror}' if self.mirror else '', self.origin, self.fallback)))
        project = self.repo.split('/')[1]
        return (f'{MIRROR}/{self.tag}/{self.filename}',
                f'{SNAPSHOT}/{project}/{self.version}/{self.filename}',
                f'https://github.com/{self.repo}/releases/download/v{self.version}/{self.filename}')

    def path(self, base):
        return base / 'dependencies' / self.cache_dir / self.filename


# Share the verified x64 build and the original GOTY cache across private LAN profiles.
GOLDBERG_X64 = Asset('borderlands-goty', '', '', 'steam_api64.dll', 'goty-goldberg-release-2026_09_27',
                     11431336, '70d9826a402d3a78b0c07e9f7ea7c6832468a1113013f31ea570fccaa5445ea9',
                     MIRROR + '/goldberg-2026_09_27/steam_api64.dll')
FABLE = Asset('fable3', 'LunalFresh/Fable3-Coop', '2.5.1', 'Fable3-Coop-v2.5.1.zip', '',
              3444187, 'a22d4bab9de874ba7378c7c37e3336350d5024385f46f99f89937d5c13435eeb')
TOGETHER = Asset('nfsmw', 'StCost/nfs-most-wanted-together', '1.16.0', 'MWTogether.zip',
                 'nfsmw-together/1.16.0', 540688, 'ae2225ff62e117ea8c1f2086982c2d51de7b4487d2fde46e12b1703f255c869c',
                 origin='https://github.com/StCost/nfs-most-wanted-together/releases/download/v1.16.0/MWTogether.zip',
                 mirror='nfs-most-wanted-together-v1.16.0/MWTogether.zip')
LOADER = Asset('nfsmw', 'ThirteenAG/Ultimate-ASI-Loader', '10.0.4', 'Ultimate-ASI-Loader-NoPDB.zip',
               'nfsmw-together/1.13.0', 1098902, 'b329e2b1fec9a64e051f4bac4d5530c6092327a090564db2c25488c47a4865d6')
BASE = Path('/userdata/system/windows-party')


def plutonium_lock():
    return json.loads(Path(__file__).with_name('partydeck-plutonium-lock.json').read_text())


def read_resources():
    resources = {}
    for key, row in json.loads(Path(__file__).with_name('partydeck-resources.json').read_text()).items():
        cache = Path(row.get('cache', f"packages/{row['sha256']}/{key}"))
        resources[key] = Asset(row['profile'], '', '', cache.name, str(cache.parent), row['size'],
                               row['sha256'], row['url'], row.get('fallback', ''), row.get('mirror', ''),
                               row.get('parts', 1))
    lock = plutonium_lock()
    plutonium_lock_url = lock['baseUrl']
    for row in lock['files']:
        key = row['hash']
        resources[key] = Asset('plutonium', '', '', key, 'plutonium-files', row['size'],
                               row['sha256'], plutonium_lock_url + key)
    return resources


RESOURCES = read_resources()
BO3_LAN = RESOURCES['PartyDeck-BO3-LAN-1.0.0.zip']
HK_LEGACY = RESOURCES['HKMultiplayer-0.53.2.zip']
HK_MOD = RESOURCES['HKMultiplayer-PartyDeck-0.53.2.zip']
SCEPAD_LEGACY = RESOURCES['DyingLightScePad-4.0.zip']
CATALOG = (FABLE, TOGETHER, LOADER,
           *(a for a in RESOURCES.values() if a not in (HK_LEGACY, SCEPAD_LEGACY)))


def convert_hk(original, destination):
    prefix = 'HKMultiplayer-0.53.2/'
    mod = prefix + 'files/hollow_knight_Data/Managed/Mods/HKMultiplayer/'
    members = [mod + 'HKMultiplayer.dll', mod + 'BouncyCastle.Cryptography.dll',
               prefix + 'LICENSE.txt', prefix + 'THIRD_PARTY_NOTICES.txt']
    with ZipFile(original) as src, ZipFile(destination, 'w') as dst:
        for member in members:
            info = ZipInfo(member)
            info.create_system = 3
            info.external_attr = 0o644 << 16
            dst.writestr(info, src.read(member))
    with destination.open('rb') as stream:
        checked_stream(HK_MOD, stream)



def package(name, base=None):
    return ensure(BASE if base is None else base, RESOURCES[name])


def checked_stream(asset, source, target=None):
    digest = hashlib.sha256()
    remaining = asset.size
    while remaining:
        block = source.read(min(remaining, 1024 * 1024))
        if not block:
            break
        remaining -= len(block)
        digest.update(block)
        if target is not None:
            target.write(block)
    if remaining or source.read(1) or digest.hexdigest() != asset.sha256:
        raise ValueError(tr('Archive invalide : {p0}', p0=asset.filename))


def ensure(base, asset, fetch=True):
    path = asset.path(base)
    regular_directory(path.parent)
    if path.is_file() and not path.is_symlink():
        try:
            with path.open('rb') as stream:
                checked_stream(asset, stream)
            return path
        except ValueError:
            pass
    if not fetch:
        raise ValueError(tr('Archive locale absente ou invalide : {p0}', p0=asset.filename))
    urls = asset.urls()
    if asset == HK_MOD and HK_LEGACY.path(base).is_file():
        try:
            ensure(base, HK_LEGACY, fetch=False)
            urls = ()
        except ValueError:
            pass
    errors = []
    for url in urls:
        print(tr('Téléchargement de {p0}', p0=url), flush=True, file=sys.stderr)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stage:
            temporary = Path(stage.name)
        try:
            if url == asset.origin and asset.parts > 1:
                # The test mirror stores the original archive in numbered chunks.
                # Never expose a part or an unchecked assembly to the game.
                with temporary.open('w+b') as out:
                    for part in range(asset.parts):
                        with urlopen(f'{url}.part{part:02}', timeout=40) as response:
                            while block := response.read(1024 * 1024):
                                if out.tell() + len(block) > asset.size:
                                    raise ValueError(tr('Archive invalide : {p0}', p0=asset.filename))
                                out.write(block)
                    out.seek(0)
                    checked_stream(asset, out)
            else:
                with urlopen(url, timeout=40) as response, temporary.open('wb') as out:
                    checked_stream(asset, response, out)
            os.replace(temporary, path)
            return path
        except (OSError, HTTPException, ValueError) as error:
            errors.append(f'{url}: {error}')
        finally:
            temporary.unlink(missing_ok=True)
    if asset == HK_MOD:
        original = ensure(base, HK_LEGACY)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stage:
            temporary = Path(stage.name)
        try:
            convert_hk(original, temporary)
            os.replace(temporary, path)
            return path
        finally:
            temporary.unlink(missing_ok=True)
    raise OSError('\n'.join(errors))


def prepare_goldberg(base, game):
    """Prepare the LAN library once, before the players lose Internet access."""
    target = GOLDBERG_X64.path(base)
    try:
        return ensure(base, GOLDBERG_X64, fetch=False)
    except ValueError:
        pass
    print(tr('Préparation de Goldberg pour le LAN privé de {p0}.', p0=game), flush=True)
    # A previously imported full archive can still supply the DLL without network access.
    if not RESOURCES['emu-win-release-vs22.7z'].path(base).is_file():
        try:
            return ensure(base, GOLDBERG_X64)
        except (ValueError, OSError) as exc:
            print(exc, flush=True)
    with TemporaryDirectory(dir=target.parent, prefix='.download-') as folder:
        work = Path(folder)
        archive = package('emu-win-release-vs22.7z', base)
        extractor = shutil.which('7zz') or shutil.which('7z')
        if extractor is None:
            extractor_archive = package('7z2501-linux-x64.tar.xz', base)
            executable = work / '7zz'
            with tarfile.open(extractor_archive, mode='r:xz') as archive_7z:
                with archive_7z.extractfile('7zz') as stream:
                    executable.write_bytes(stream.read())
            executable.chmod(0o700)
            extractor = str(executable)
        staged = work / GOLDBERG_X64.filename
        with staged.open('wb') as stream:
            subprocess.run([extractor, 'x', '-so', str(archive), 'release/regular/x64/' + GOLDBERG_X64.filename],
                           stdout=stream, timeout=45, check=True)
        with staged.open('rb') as stream:
            checked_stream(GOLDBERG_X64, stream)
        staged.replace(target)
    return target


def cached(base, asset, fetch=False):
    return ensure(base, asset, fetch).read_bytes()


def selection(profiles, *, importing=False):
    # ScePad is no longer needed, but older offline packs can include it alongside other games.
    catalog = (*CATALOG, SCEPAD_LEGACY) if importing else CATALOG
    if not profiles or set(profiles) - {asset.profile for asset in catalog}:
        raise ValueError(tr('Sélection de profils invalide.'))
    return [asset for asset in catalog if asset.profile in profiles]


def manifest(assets):
    return {'format': 1, 'profiles': sorted({a.profile for a in assets}),
            'archives': {a.filename: a.sha256 for a in assets}}


def pack_notices(assets):
    if LOADER in assets:
        yield NOTICE
    if SCEPAD_LEGACY in assets:
        yield DUALSENSE_NOTICE


def export_pack(base, target, profiles):
    assets = selection(profiles)
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with ZipFile(staging, 'w', compression=ZIP_STORED) as pack:
            pack.writestr('manifest.json', json.dumps(manifest(assets), indent=2))
            for filename in pack_notices(assets):
                pack.write(Path(__file__).with_name(filename), filename)
            for asset in assets:
                pack.write(ensure(base, asset), asset.filename)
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
    parent = next(path for path in (base, *base.parents) if path.is_dir())
    regular_directory(parent)
    with TemporaryDirectory(dir=parent, prefix='.import-') as stage, ZipFile(source) as pack:
        index = pack.getinfo('manifest.json')
        if index.file_size > 262144:
            raise ValueError(invalid)
        descriptor = json.loads(pack.read(index))
        if not isinstance(descriptor, dict) or not isinstance(descriptor.get('profiles'), list):
            raise ValueError(invalid)
        profiles = descriptor['profiles']
        if not all(isinstance(p, str) for p in profiles):
            raise ValueError(invalid)
        assets = selection(profiles, importing=True)
        # Older BO3 packs only carried boiii.exe. Keep verifying the entire old manifest.
        if BO3_LAN in assets and BO3_LAN.filename not in pack.namelist():
            assets.remove(BO3_LAN)
        if HK_MOD in assets and descriptor != manifest(assets):
            assets = [HK_LEGACY if a == HK_MOD else a for a in assets]
        if descriptor != manifest(assets):
            raise ValueError(invalid)
        expected = ['manifest.json', *(a.filename for a in assets)]
        notices = list(pack_notices(assets))
        # Early test builds exported the same upstream ZIP without the credits file.
        if DUALSENSE_NOTICE in notices and DUALSENSE_NOTICE not in pack.namelist():
            notices.remove(DUALSENSE_NOTICE)
        if sorted(pack.namelist()) != sorted(expected + notices):
            raise ValueError(invalid)
        for filename in notices:
            notice = Path(__file__).with_name(filename).read_bytes()
            if pack.getinfo(filename).file_size != len(notice) or pack.read(filename) != notice:
                raise ValueError(invalid)
        checked = []
        for asset in assets:
            if pack.getinfo(asset.filename).file_size != asset.size:
                raise ValueError(invalid)
            temporary = Path(stage) / asset.filename
            with pack.open(asset.filename) as src, temporary.open('xb') as out:
                checked_stream(asset, src, out)
            if asset == HK_LEGACY:
                filtered = Path(stage) / HK_MOD.filename
                convert_hk(temporary, filtered)
                checked.append((HK_MOD.path(base), filtered))
            checked.append((asset.path(base), temporary))
        for path, temporary in checked:
            regular_directory(path.parent)
            os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('base', type=Path)
    actions = parser.add_subparsers(dest='action', required=True)
    export = actions.add_parser('exporter')
    export.add_argument('archive', type=Path)
    export.add_argument('profiles', nargs='*', metavar='PROFIL')
    actions.add_parser('auditer').add_argument('source', nargs='?', type=Path, default=Path('/userdata/roms/windows'))
    actions.add_parser('lister')
    actions.add_parser('fichier').add_argument('nom')
    actions.add_parser('verifier-maj')
    actions.add_parser('preparer').add_argument('profiles', nargs='+')
    actions.add_parser('importer').add_argument('archive', type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'auditer':
            from partydeck_mod_inventory import audit
            audit(args.source)
            return
        if args.action == 'fichier':
            print(package(args.nom, args.base))
            return
        if args.action == 'lister':
            print(' '.join(sorted({a.profile for a in CATALOG})))
            return
        if args.action == 'verifier-maj':
            from partydeck_dependency_updates import report
            raise SystemExit(report(args.base))
        if args.action == 'preparer':
            for asset in selection(args.profiles):
                ensure(args.base, asset)
            return
        if args.action == 'exporter':
            export_pack(args.base, args.archive, args.profiles or sorted({a.profile for a in CATALOG}))
        else:
            import_pack(args.base, args.archive)
    except (OSError, KeyError, ValueError, BadZipFile, RuntimeError) as error:
        parser.exit(1, f'{error}\n')
    print(tr('Pack vérifié : {p0}', p0=args.archive))


if __name__ == '__main__':
    main()
