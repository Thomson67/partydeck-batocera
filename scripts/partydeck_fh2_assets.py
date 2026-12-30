"""Install the exact navigation data and Vulkan layer used by FH2 v48."""
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from partydeck_bottles import regular_directory
from partydeck_dependencies import package
from partydeck_fh2 import PD_NAV_HASHES, PD_ROAD_HASHES
from partydeck_i18n import tr


PACKAGE = 'PartyDeck-FH2-v48.zip'
LAYER = '1.4.2-pd13-amd-v48/leger48/compat'
FILES = {
    LAYER + '/sonde47.so': 'b4b2bb5bbe7a63bf5ec23ce1f52a24262d4ac339098a0937c5414a8eb503474d',
    LAYER + '/sonde47.json': '15f8e3414ea1fe23d96b2d77ebc9edd070666756644cb4874c6bcd25c90eb580',
}
for track, digest in PD_NAV_HASHES.items():
    folder = 'ruines-v15' if track in (913, 915, 916, 917) else 'arenes-v16'
    FILES[f'1.4.2-pd13-{folder}/pd-{track}.nav'] = digest
for track, digest in PD_ROAD_HASHES.items():
    FILES[f'1.4.2-pd13-courses-v10/pd-road-{track}.pdr'] = digest


def _check_path(target):
    if target.is_symlink() or target.resolve() != target or (target.exists() and not target.is_file()):
        raise ValueError(tr('FH2 · Chemin privé invalide ou redirigé.'))


def _valid(data, name):
    return sha256(data).hexdigest() == FILES[name]


def prepare(base):
    """Reuse a complete offline install. Repair only missing or damaged members."""
    root = regular_directory(Path(base) / 'dependencies' / 'fh2')
    pending = {}
    for name in FILES:
        target = root / name
        _check_path(target)
        if not (target.is_file() and target.stat().st_size <= 2500000 and _valid(target.read_bytes(), name)):
            pending[name] = target
    if not pending:
        return
    with ZipFile(package(PACKAGE, base)) as archive:
        members = archive.infolist()
        if (len(members) != len(FILES) or set(archive.namelist()) != FILES.keys()
                or any(info.file_size > 2500000 for info in members)):
            raise ValueError(tr('Archive invalide : {p0}', p0=PACKAGE))
        payload = {name: archive.read(name) for name in pending}
        if not all(_valid(data, name) for name, data in payload.items()):
            raise ValueError(tr('Archive invalide : {p0}', p0=PACKAGE))
    for name, target in pending.items():
        parent = regular_directory(target.parent)
        _check_path(target)
        temp = NamedTemporaryFile(dir=parent, delete=False)
        try:
            with temp:
                temp.write(payload[name])
            Path(temp.name).replace(target)
        finally:
            Path(temp.name).unlink(missing_ok=True)
