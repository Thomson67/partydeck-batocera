"""Private writable bottles over deduplicated, immutable Windows file layers.

Only byte-identical regular files below drive_c/windows are shared. Registry,
users, game directories, whiteouts and unknown entries stay player-private.
Run migration/compaction on the host under the session/storage locks, never
against live mounts. OverlayFS supplies copy-on-write, even on ext4/mergerfs.
"""
from collections import Counter, defaultdict
import filecmp
from functools import lru_cache
from glob import escape as glob_escape
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

from partydeck_i18n import tr

def atomic_json(path, data):
    from partydeck_profiles import atomic_write
    atomic_write(path, json.dumps(data) + "\n")
    with path.open("rb") as stream:
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


ROOT = Path('/userdata/system/wine-bottles/windows-party')
GAME_ID = re.compile(r'[0-9a-f]{16}')
GAME_RECEIPT = 'partydeck-game.json'


def location(player, root=None):
    player = Path(player)
    if player.name not in ('j1', 'j2', 'j3', 'j4') or not GAME_ID.fullmatch(player.parent.name):
        raise ValueError(tr('Identité de bottle Windows Party invalide.'))
    return game_directory(player.parent.name, root) / player.name


def regular_directory(path):
    path = Path(path).absolute()
    if path.resolve() != path:
        raise RuntimeError(tr('Dossier technique redirigé : {p0}', p0=path))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _bottle_rom(path, digest):
    from partydeck_storage import identity

    try:
        if path.is_symlink() or not path.is_file():
            return None
        rom = Path(json.loads(path.read_text(encoding='utf-8'))['rom'])
        if rom.is_absolute() and identity(rom)[0] == digest:
            return rom
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def _game_receipt(folder):
    marker = folder / GAME_RECEIPT
    try:
        if not folder.is_symlink() and not marker.is_symlink() and marker.is_file():
            data = json.loads(marker.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def game_directory(digest, root=None):
    if not GAME_ID.fullmatch(digest):
        raise ValueError(tr('Identité de bottle Windows Party invalide.'))
    players = (ROOT if root is None else Path(root)) / 'players'
    legacy = players / digest
    if players.resolve() != players.absolute():
        raise RuntimeError(tr('Dossier technique redirigé : {p0}', p0=players))
    if legacy.exists() or legacy.is_symlink() or not players.is_dir():
        return legacy
    matches = [folder for folder in players.iterdir()
               if not folder.name.startswith('.') and not folder.is_symlink()
               and folder.is_dir() and _game_receipt(folder).get('id') == digest]
    if len(matches) > 1:
        raise RuntimeError(tr('Plusieurs dossiers de bottle ont le même identifiant : {p0}', p0=digest))
    return matches[0] if matches else legacy


def _visible_name(name):
    # Keep names accessible from SMB and valid in OverlayFS mount options.
    name = re.sub(r'[\x00-\x1f\x7f,<>:"/\\|?*]', '_', name).strip(' .')
    return name.encode('utf-8', errors='replace')[:180].decode('utf-8', errors='ignore')


def _named_game(players, name, digest):
    name = _visible_name(name) or 'Game'
    occupied = {folder.name.casefold() for folder in players.iterdir()}
    if name.casefold() not in occupied and not GAME_ID.fullmatch(name):
        return players / name
    fallback = players / f'{name} [{digest}]'
    if fallback.name.casefold() in occupied:
        raise FileExistsError(fallback)
    return fallback


def _check_unmounted(roots, mounts):
    # A mount source from a foreign namespace can be relative to /userdata.
    for root in roots:
        paths = (root, Path('/') / root.relative_to('/userdata')) if root.is_relative_to('/userdata') else (root,)
        if any(mount.is_relative_to(path) for path in paths for mount in mounts):
            raise RuntimeError(tr('Bottle encore montée : {p0}', p0=root))


def _retarget_link(link, old, target):
    if not link.is_symlink():
        return
    raw = os.readlink(link)
    original = Path(os.path.normpath(link.parent / raw))
    if not original.is_relative_to(old):
        return
    destination = target / original.relative_to(old)
    updated = destination if Path(raw).is_absolute() else os.path.relpath(destination, link.parent)
    temporary = link.with_name('.partydeck-repath-' + uuid.uuid4().hex)
    try:
        temporary.symlink_to(updated)
        if link.is_symlink() and os.readlink(link) == raw:
            temporary.replace(link)
    finally:
        temporary.unlink(missing_ok=True)


def _finish_game_move(base, saves, folder, data, mounts):
    digest, save_name = data['id'], data['move_save']
    if (not isinstance(save_name, str) or Path(save_name).name != save_name
            or not save_name.endswith(f' [{digest[:10]}]')):
        raise ValueError(tr('Identité de bottle Windows Party invalide.'))
    saved = saves / save_name
    old = folder.parent / digest
    runtime = base / 'runtime' / digest
    _check_unmounted((folder, old, saved, runtime), mounts)

    def propagate(error):
        raise error

    # Old Windows views can be linked from both the private bottle and a
    # retained UMU prefix. Neither tree is traversed through symlinks.
    for root in (folder, *(runtime/f'j{i}'/'umu-private' for i in range(1, 5))):
        if not root.is_dir() or root.resolve() != root.absolute():
            continue
        for directory, dirs, files in os.walk(root, onerror=propagate):
            for name in (*dirs, *files):
                _retarget_link(Path(directory)/name, old, folder)
    for i in range(1, 5):
        player = saved / f'j{i}'
        if player.resolve() == player.absolute():
            for name in ('prefixes', 'content'):
                _retarget_link(player/name, old, folder)
    atomic_json(folder/GAME_RECEIPT, {key: value for key, value in data.items() if key != 'move_save'})


def _move_game(base, saves, old, name, save_name, rom, mounts):
    if not old.is_dir() or old.resolve() != old:
        raise RuntimeError(tr('Dossier technique redirigé : {p0}', p0=old))
    _check_unmounted((old, saves/save_name, base/'runtime'/old.name), mounts)
    target = _named_game(old.parent, name, old.name)
    data = {'id': old.name, 'rom': str(rom) if rom else None, 'move_save': save_name}
    atomic_json(old/GAME_RECEIPT, data)
    old.rename(target)
    _finish_game_move(base, saves, target, data, mounts)
    return target


def prepare_game_directory(base, saves, rom):
    from partydeck_storage import ensure_idle, identity, mounted_paths, umu_mounts

    digest, save_name = identity(rom)
    path = game_directory(digest)
    data = _game_receipt(path)
    if path.name != digest and 'move_save' not in data:
        return path
    if path.exists() or path.is_symlink():
        ensure_idle(base)
        mounts = mounted_paths() | umu_mounts()
        if path.name == digest:
            return _move_game(base, saves, path, rom.name, save_name, rom, mounts)
        _finish_game_move(base, saves, path, data, mounts)
        return path
    players = regular_directory(path.parent)
    target = _named_game(players, rom.name, digest)
    with tempfile.TemporaryDirectory(prefix='.bottle-', dir=players) as stage:
        staging = regular_directory(Path(stage)/'game')
        atomic_json(staging/GAME_RECEIPT, {'id': digest, 'rom': str(rom)})
        staging.rename(target)
    return target


def name_existing_bottles(base, saves):
    from partydeck_storage import ensure_idle, identity, mounted_paths, umu_mounts

    base, saves = Path(base).absolute(), Path(saves)
    ensure_idle(base)
    mounts = mounted_paths() | umu_mounts()
    players = ROOT / 'players'
    if players.is_dir() and players.resolve() == players:
        games = [game for game in players.iterdir()
                 if not game.name.startswith('.') and not game.is_symlink() and game.is_dir()]
        ids = [game.name if GAME_ID.fullmatch(game.name) else _game_receipt(game).get('id') for game in games]
        short_ids = Counter(digest[:10] for digest in ids if isinstance(digest, str) and GAME_ID.fullmatch(digest))
        legacy_saves = defaultdict(list)
        if saves.is_dir() and saves.resolve() == saves:
            for folder in saves.iterdir():
                match = re.fullmatch(r'(.+) \[([0-9a-f]{10})\]', folder.name)
                if match and not folder.is_symlink() and folder.is_dir():
                    legacy_saves[match[2]].append((match[1], folder.name))
        for game in sorted(games):
            try:
                if GAME_ID.fullmatch(game.name):
                    rom = _bottle_rom(base/'profiles'/f'{game.name}.json', game.name)
                    rom = rom or _bottle_rom(game/GAME_RECEIPT, game.name)
                    if rom is not None:
                        name, save_name = rom.name, identity(rom)[1]
                    else:
                        found = legacy_saves[game.name[:10]]
                        if short_ids[game.name[:10]] != 1 or len(found) != 1:
                            continue
                        name, save_name = found[0]
                    _move_game(base, saves, game, name, save_name, rom, mounts)
                else:
                    data = _game_receipt(game)
                    if 'move_save' in data and GAME_ID.fullmatch(str(data.get('id', ''))):
                        _finish_game_move(base, saves, game, data, mounts)
            except (OSError, RuntimeError, ValueError) as error:
                print(tr('Renommage de bottle différé : {p0}', p0=error), file=sys.stderr, flush=True)
    seeds = ROOT / 'seeds'
    if seeds.is_dir() and seeds.resolve() == seeds:
        for seed in sorted(seeds.iterdir()):
            if not SEED_ID.fullmatch(seed.name) or seed.is_symlink() or not seed.is_dir():
                continue
            data = _seed_identity(seed)
            if data is None or _seed_key(data) != seed.name or not (seed/'windows').is_dir():
                continue
            try:
                _check_unmounted((seed,), mounts)
                target = _named_seed(Path(data[0]).name, seed.name)
                if target.exists() or target.is_symlink():
                    raise FileExistsError(target)
                seed.rename(target)
            except (OSError, RuntimeError, ValueError) as error:
                print(tr('Renommage de bottle différé : {p0}', p0=error), file=sys.stderr, flush=True)


def migrate(player, saves):
    """Same-filesystem renames; a crash never leaves an incomplete directory copy.

    Retain old absolute paths as links for existing Wine registries/recovery.
    New players do not get these compatibility links in their save directory.
    """
    area = regular_directory(location(player))
    from partydeck_storage import mounted_paths
    mounts = mounted_paths()
    pairs = [(Path(saves)/'prefixes', area/'prefixes'),
             (Path(saves)/'content', area/'content')]
    for source, target in pairs:
        # Recover a rename interrupted before compatibility-link creation.
        marker = area / ('.migrate-' + source.name + '.json')
        if marker.exists():
            if json.loads(marker.read_text()) != str(source.absolute()):
                raise RuntimeError(tr('Migration de bottle incohérente : {p0}', p0=source))
            if not source.exists() and not source.is_symlink() and target.is_dir():
                source.symlink_to(target, target_is_directory=True)
                marker.unlink()
        if source.is_symlink():
            destination = Path(os.path.normpath(source.parent / os.readlink(source)))
            if destination != target:
                raise RuntimeError(tr('Ancien dossier de bottle redirigé : {p0}', p0=source))
            if not target.exists() and not target.is_symlink():
                # The user removed the physical bottle while the game was closed.
                source.unlink()
            elif not target.is_dir() or target.is_symlink():
                raise RuntimeError(tr('Bottle migrée absente : {p0}', p0=target))
            marker.unlink(missing_ok=True)
        elif source.exists():
            if source.resolve() != source.absolute() or not source.is_dir():
                raise RuntimeError(tr('Dossier de bottle invalide : {p0}', p0=source))
            if any(m == source or source in m.parents for m in mounts):
                raise RuntimeError(tr('Bottle encore montée : {p0}', p0=source))
            if target.exists():
                raise RuntimeError(tr('Deux dossiers de bottle existent ; fusion automatique refusée : {p0}', p0=source))
            atomic_json(marker, str(source.absolute()))
            try:
                source.rename(target)
            except OSError as error:
                raise RuntimeError(tr('Déplacement de bottle impossible ; données conservées : {p0}', p0=source)) from error
            source.symlink_to(target, target_is_directory=True)
            marker.unlink()
        # Do not precreate content/upper: the existing overlay helper does it.
    regular_directory(area/'prefixes')
    regular_directory(area/'prefixes-lower')
    return area


OVERLAY_PREFIXES = ('trusted.overlay.', 'user.overlay.')
OVERLAY_ORIGINS = tuple(prefix + 'origin' for prefix in OVERLAY_PREFIXES)


def _attributes(path, *, ignore_origin=False, rejected=None):
    attrs = {key: os.getxattr(path, key, follow_symlinks=False)
             for key in os.listxattr(path, follow_symlinks=False)}
    if ignore_origin:
        for key in OVERLAY_ORIGINS:
            attrs.pop(key, None)
    overlay = {key for key in attrs if key.startswith(OVERLAY_PREFIXES)}
    if overlay:
        if rejected is not None:
            rejected.update(overlay)
        return None
    return attrs


def inherits_lower(root):
    """Check that moving a file to the lower layer leaves it visible."""
    @lru_cache(maxsize=None)
    def inherits(directory):
        attrs = os.listxattr(directory, follow_symlinks=False)
        for prefix in OVERLAY_PREFIXES:
            if prefix + 'redirect' in attrs:
                return False
            # 'x' speeds up whiteout lookup without hiding the lower directory.
            if prefix + 'opaque' in attrs and os.getxattr(directory, prefix + 'opaque',
                                                         follow_symlinks=False) != b'x':
                return False
        return directory == root or inherits(directory.parent)
    return inherits


def _key(path, info, attrs):
    key = hashlib.sha256()
    key.update(json.dumps([stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid,
                           info.st_size, info.st_mtime_ns,
                           [(k, v.hex()) for k, v in sorted(attrs.items())]], separators=(',', ':')).encode())
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            key.update(chunk)
    return key.hexdigest()


def compact_tree(upper, lower, objects, *, eligible=None, retained=None,
                 copy_up_origin=False, rejected_attributes=None):
    """Publish a lower hardlink BEFORE unlinking its identical private upper.

    Objects are never writable through a bottle: only OverlayFS can expose
    them, and every write copies up. Never hardlink two writable prefixes.
    """
    upper, lower, objects = map(Path, (upper, lower, objects))
    if not upper.is_dir():
        return dict(shared=0, files=0)
    regular_directory(lower)
    regular_directory(objects)
    # Hardlinks need one filesystem. Disable compaction, not player isolation,
    # on an unsuitable placement (including different mergerfs branches).
    from partydeck_storage import mounted_paths
    mounts = mounted_paths()
    if any(m == upper or upper in m.parents for m in mounts):
        raise RuntimeError(tr('Bottle encore montée : {p0}', p0=upper))
    result = dict(shared=0, files=0)
    measured = set()
    inherits = inherits_lower(upper) if copy_up_origin else None

    def account(reason, info):
        inode = (info.st_dev, info.st_ino)
        if retained is not None and inode not in measured:
            measured.add(inode)
            retained[reason] = retained.get(reason, 0) + info.st_blocks*512

    from partydeck_storage import files
    for path, info in files(upper):
        if not info.st_size:
            continue
        if eligible is not None and not eligible(path, info):
            account('filtered', info)
            continue
        if info.st_nlink != 1:
            account('hardlinked', info)
            continue
        if info.st_size > 512*1024**2:
            account('large', info)
            continue
        if inherits is not None and not inherits(path.parent):
            account('filtered', info)
            continue
        # A regular copy-up with origin alone has complete local data. Other
        # OverlayFS metadata may encode hidden data or link/redirect semantics.
        attrs = _attributes(path, ignore_origin=copy_up_origin, rejected=rejected_attributes)
        if attrs is None:
            account('overlay', info)
            continue
        digest = _key(path, info, attrs)
        obj = objects/digest[:2]/digest
        obj.parent.mkdir(exist_ok=True)
        if not obj.exists():
            fd, name = tempfile.mkstemp(prefix='.object-', dir=obj.parent)
            os.close(fd)
            tmp = Path(name)
            try:
                subprocess.run(['cp', '--preserve=all', '--reflink=auto', '--sparse=always', '--', str(path), str(tmp)], check=True)
                if copy_up_origin:
                    for key in set(os.listxattr(tmp, follow_symlinks=False)).intersection(OVERLAY_ORIGINS):
                        os.removexattr(tmp, key, follow_symlinks=False)
                os.chown(tmp, info.st_uid, info.st_gid)
                # Publish only complete, verified bytes and metadata.
                copied_attrs = _attributes(tmp)
                if copied_attrs is None or _key(tmp, tmp.stat(), copied_attrs) != digest:
                    raise RuntimeError(tr('Vérification de bottle échouée : {p0}', p0=path))
                with tmp.open('rb') as stream:
                    os.fsync(stream.fileno())
                tmp.replace(obj)
            finally:
                tmp.unlink(missing_ok=True)
        elif obj.is_symlink() or not obj.is_file() or _key(obj, obj.stat(), _attributes(obj)) != digest:
            raise RuntimeError(tr('Fichier commun de bottle altéré : {p0}', p0=obj))
        dest = lower/path.relative_to(upper)
        regular_directory(dest.parent)
        # A whiteout or opaque parent in the upper always takes precedence.
        # The manifest only represents this player's own compacted entries.
        candidate = dest.with_name('.link-' + uuid.uuid4().hex)
        try:
            os.link(obj, candidate)
            os.replace(candidate, dest)
        except OSError:
            candidate.unlink(missing_ok=True)
            # No original removed if hardlinking is unsupported/cross-device.
            account('link_error', info)
            continue
        current = path.lstat()
        if (current.st_ino, current.st_dev, current.st_size, current.st_mtime_ns, current.st_ctime_ns) != (info.st_ino, info.st_dev, info.st_size, info.st_mtime_ns, info.st_ctime_ns):
            raise RuntimeError(tr('Bottle modifiée pendant la mutualisation : {p0}', p0=path))
        # Ensure the lower directory entry survives an interrupted operation.
        fd = os.open(dest.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        path.unlink()
        result['shared'] += info.st_blocks*512
        result['files'] += 1
    return result


def _safe_path(path):
    if any(c in str(path) for c in ',:\\\n\r'):
        raise RuntimeError(tr('Chemin incompatible avec la bottle privée.'))


SEED_ID = re.compile(r'[0-9a-f]{64}')


def _seed_key(identity):
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _seed_identity(seed):
    marker = seed / 'complete.json'
    try:
        if not marker.is_symlink() and marker.is_file():
            data = json.loads(marker.read_text(encoding='utf-8'))
            if (isinstance(data, list) and len(data) == 6 and isinstance(data[0], str)
                    and Path(data[0]).is_absolute() and all(type(value) is int for value in data[1:])):
                return data
    except (OSError, ValueError):
        pass
    return None


def _named_seed(name, key):
    return ROOT/'seeds'/f'{_visible_name(name) or "Windows"} [{key[:16]}]'


def _find_seed(key):
    seeds = ROOT / 'seeds'
    if seeds.resolve() != seeds:
        raise RuntimeError(tr('Dossier technique redirigé : {p0}', p0=seeds))
    legacy = seeds / key
    if legacy.exists() or legacy.is_symlink():
        return legacy
    suffix = glob_escape(f' [{key[:16]}]')
    for seed in seeds.glob(f'*{suffix}'):
        if not seed.is_symlink() and seed.is_dir() and (data := _seed_identity(seed)) and _seed_key(data) == key:
            return seed
    return None


def _seed_path(path):
    if path.parent.parent == ROOT/'seeds' and path.name == 'windows' and SEED_ID.fullmatch(path.parent.name):
        renamed = _find_seed(path.parent.name)
        if renamed is not None:
            return renamed / 'windows'
    return path


def seed_windows(original, target):
    """One immutable Windows seed per source generation, never a player's data."""
    info = target.stat()
    identity = [str(target), info.st_dev, info.st_ino, info.st_mtime_ns,
                info.st_ctime_ns, info.st_size]
    if target.is_dir():
        # A directory mtime alone cannot identify edits to nested files. Use
        # the existing read-only ROM as the seed instead of caching a copy.
        windows = target/'drive_c/windows'
        return windows if windows.is_dir() and not windows.is_symlink() else None
    if original.suffix.lower() != '.wsquashfs':
        return None
    key = _seed_key(identity)
    seed = _find_seed(key)
    if seed is not None:
        if seed.is_symlink() or _seed_identity(seed) != identity:
            raise RuntimeError(tr('Base Windows incohérente : {p0}', p0=seed))
        return seed/'windows'
    seed = _named_seed(original.name, key)
    if seed.exists() or seed.is_symlink():
        raise FileExistsError(seed)
    regular_directory(seed.parent)
    staging = Path(tempfile.mkdtemp(prefix='.seed-', dir=seed.parent))
    try:
        result = subprocess.run(['unsquashfs', '-no-progress', '-d', str(staging/'extract'),
                                 str(target), 'drive_c/windows'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        extracted = staging/'extract/drive_c/windows'
        if result.returncode or extracted.is_symlink() or (extracted.exists() and not extracted.is_dir()):
            raise RuntimeError(tr('Extraction de la base Windows impossible : {p0}', p0=target))
        # A valid archive may contain only the game's files. Wine boots the
        # Windows tree into each player's writable prefix on the first run.
        if not extracted.exists():
            return None
        # A seed is a complete original tree. Keep links/empty files/directories
        # in it, while deduplicating its regular files through the same objects.
        # Build directory metadata first; do not duplicate the full seed on a
        # nearly full userdata disk. Only the current object needs a temporary
        # copy. Non-eligible files/links remain intact via the final pass.
        shutil.copytree(extracted, staging/'windows', symlinks=True,
                        ignore=lambda directory,names: [name for name in names
                            if (Path(directory)/name).is_symlink() or not (Path(directory)/name).is_dir()])
        compact_tree(extracted, staging/'windows', ROOT/'objects')
        shutil.copytree(extracted, staging/'windows', symlinks=True,
                        dirs_exist_ok=True, copy_function=os.link)
        # compact_tree leaves empty directory scaffolding in extract.
        shutil.rmtree(staging/'extract')
        atomic_json(staging/'complete.json', identity)
        current = target.stat()
        if [str(target),current.st_dev,current.st_ino,current.st_mtime_ns,current.st_ctime_ns,current.st_size] != identity:
            raise RuntimeError(tr('Archive modifiée pendant la préparation : {p0}',p0=target))
        staging.rename(seed)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return seed/'windows'


def window_directories(root):
    """Physical prefix trees only. Never inspect mounted views or user links."""
    if not root.is_dir() or root.is_symlink():
        return
    for directory, names, _ in os.walk(root, followlinks=False):
        names[:] = [name for name in names if not (Path(directory)/name).is_symlink()]
        parent = Path(directory)
        if parent.name == 'drive_c' and 'windows' in names:
            yield parent/'windows'
            names.remove('windows')


def prepare_windows(player, original, target):
    """Host-only, idle: relocate existing Windows uppers and compact them.

    Only the Windows subtree becomes a link to a stable private COW view.
    Bottle roots remain real directories: Batocera needs physical upperdirs
    when constructing its own wsquashfs overlay.
    """
    area = location(player)
    roots = (area/'prefixes', area/'content/upper')
    candidates = [p for root in roots for p in window_directories(root)]
    records = regular_directory(area/'windows')
    # Do not extract a seed until a prefix actually exists.
    existing = list(records.glob('*/state.json'))
    if not candidates and not existing:
        return
    seed = seed_windows(original, target)
    if seed is None:
        # Unknown source layout: preserve the physical private prefix.
        return
    for path in candidates:
        relative = path.relative_to(area)
        key = hashlib.sha256(os.fsencode(relative)).hexdigest()[:24]
        slot = regular_directory(records/key)
        state = slot/'state.json'
        data = dict(version=1, path=str(relative), seed=str(seed))
        if state.exists() and json.loads(state.read_text())['path'] != str(relative):
            raise RuntimeError(tr('Vue Windows incohérente : {p0}', p0=path))
        if (slot/'upper').exists():
            raise RuntimeError(tr('Deux dossiers Windows existent ; données conservées : {p0}', p0=path))
        # State precedes rename: interruption is recoverable on next launch.
        atomic_json(state, data)
        path.rename(slot/'upper')
        path.symlink_to(slot/'view', target_is_directory=True)
    for state in records.glob('*/state.json'):
        data = json.loads(state.read_text())
        relative = Path(data['path'])
        if relative.is_absolute() or '..' in relative.parts or relative.parts[-2:] != ('drive_c', 'windows'):
            raise RuntimeError(tr('Vue Windows incohérente : {p0}', p0=state))
        slot = state.parent
        path = area/relative
        # Finish an interrupted rename/link operation. Refuse divergent trees.
        if not (slot/'upper').is_dir():
            if path.is_dir() and not path.is_symlink():
                path.rename(slot/'upper')
            else:
                raise RuntimeError(tr('Dossier Windows privé absent : {p0}', p0=path))
        if not path.exists() and not path.is_symlink():
            path.symlink_to(slot/'view', target_is_directory=True)
        if not path.is_symlink() or os.readlink(path) != str(slot/'view'):
            raise RuntimeError(tr('Vue Windows incohérente : {p0}', p0=path))
        # Keep this player's previous Windows changes above the new ROM
        # generation, exactly as a normal persistent WSquashFS upper would.
        if data['seed'] != str(seed):
            data['seed']=str(seed)
            atomic_json(state,data)
        for name in ('lower', 'work', 'view'):
            regular_directory(slot/name)
        retained, rejected = {}, set()
        result = compact_tree(slot/'upper', slot/'lower', ROOT/'objects', retained=retained,
                              copy_up_origin=True, rejected_attributes=rejected)
        if retained or result['shared']:
            sizes = ' '.join(f'{key}={size}' for key, size in sorted(retained.items()) if size)
            if rejected:
                sizes += ' overlay_attributes=' + ','.join(sorted(rejected))
            print(f"Windows Party {player.name.upper()}: Windows layer {relative} "
                  f"shared={result['shared']} {sizes}".rstrip(), flush=True)


def mount_windows(player):
    """Inside bwrap; expose private views to Wine/Pressure Vessel as RW paths."""
    area = location(player)
    views = []
    for state in sorted((area/'windows').glob('*/state.json')):
        slot = state.parent
        data = json.loads(state.read_text())
        seed = _seed_path(Path(data['seed']))
        if not seed.is_dir():
            raise RuntimeError(tr('Base Windows absente : {p0}', p0=seed))
        lower, upper, work, view = (slot/name for name in ('lower', 'upper', 'work', 'view'))
        for path in (lower, upper, work, view):
            path.mkdir(exist_ok=True)
            _safe_path(path)
        _safe_path(seed)
        for path in (lower, seed):
            subprocess.run(['mount', '--bind', str(path), str(path)], check=True)
            subprocess.run(['mount', '-o', 'remount,bind,ro', str(path)], check=True)
        options = f'lowerdir={lower}:{seed},upperdir={upper},workdir={work},index=off,redirect_dir=on'
        try:
            subprocess.run(['mount', '-t', 'overlay', '-o', options, 'overlay', str(view)], check=True)
        except subprocess.CalledProcessError as error:
            if error.returncode != 32:
                raise
            # The new mount API can accept lower layers individually. Use
            # simple option values even when a game name contains delimiters.
            with tempfile.TemporaryDirectory(prefix='partydeck-layers-', dir='/tmp') as tmp:
                aliases = Path(tmp)
                for name, path in (('lower', lower), ('seed', seed), ('upper', upper), ('work', work)):
                    (aliases/name).symlink_to(path, target_is_directory=True)
                options = (f'lowerdir+={aliases}/lower,lowerdir+={aliases}/seed,'
                           f'upperdir={aliases}/upper,workdir={aliases}/work,index=off,redirect_dir=on')
                subprocess.run(['mount', '-t', 'overlay', '-o', options, 'overlay', str(view)], check=True)
        views.append(view)
    return views


def private_windows_paths(player):
    """Authorize only mounted COW Windows views owned by this player.

    Native game hooks normally permit prefix-contained paths only. A Windows
    view lives outside the materialized prefix, without granting access to
    another player's bottle or to the global shared object store.
    """
    try:
        area=location(player)
    except ValueError:
        return ()
    from partydeck_storage import mounted_paths
    mounts=mounted_paths()
    return tuple(state.parent/'view' for state in sorted((area/'windows').glob('*/state.json'))
                 if state.parent/'view' in mounts)


def collect_objects():
    """Only unreferenced content objects, never prefixes, manifests or seeds."""
    removed = 0
    root = ROOT/'objects'
    if root.resolve() != root.absolute():
        raise RuntimeError(tr('Dossier technique redirigé : {p0}', p0=root))
    for directory in root.glob('*'):
        if directory.is_symlink() or not re.fullmatch('[a-f0-9]{2}', directory.name):
            continue
        for path in directory.iterdir():
            if path.is_symlink() or not re.fullmatch('[a-f0-9]{64}', path.name):
                continue
            info = path.stat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                removed += info.st_blocks*512
                path.unlink()
    return removed


def retire_runner_bottles(player, original, report):
    """Retire only archive prefixes for this game after a verified replacement."""
    from partydeck_storage import umu_mounts
    expected = Path('/userdata/system/wine-bottles/windows')
    active = Path(report)
    name = original.name + '.wine'
    if (original.suffix.lower() != '.wsquashfs' or active.parent.parent != expected
            or active.name != name or active.parent.name in ('', '.', '..')):
        return 0
    area = location(player)
    prefixes = area/'prefixes'
    current = prefixes/active.parent.name/name
    if current.resolve() != current or not current.is_dir():
        return 0
    mounts = umu_mounts()
    if any(area.parts[-3:] == parent.parts[-3:] for mount in mounts
           for parent in (mount, *mount.parents)):
        return 0
    previous = [candidate for candidate in prefixes.glob(f'*/{glob_escape(name)}')
                if candidate != current and candidate.is_dir() and candidate.resolve() == candidate]
    if not previous:
        return 0
    stage = regular_directory(area/'.retired-runner-bottles')
    for candidate in previous:
        relative = candidate.relative_to(area)/'drive_c/windows'
        slot = area/'windows'/hashlib.sha256(os.fsencode(relative)).hexdigest()[:24]
        if slot.resolve() == slot and slot.is_dir():
            slot.rename(stage/uuid.uuid4().hex)
        candidate.rename(stage/uuid.uuid4().hex)
    shutil.rmtree(stage)
    return len(previous)


def prune_inherited_dependencies(area, target):
    """Drop legacy copy-up files when the original .wine already supplies them."""
    return prune_inherited_files(area, target, tuple(Path('drive_c') / directory for directory in (
        'Program Files/dotnet', 'Program Files (x86)/dotnet', 'ProgramData/Package Cache',
    )))


def d2r_archive(relative):
    return (len(relative.parts) >= 3
            and tuple(part.casefold() for part in relative.parts[-3:-1]) == ('data', 'data')
            and re.fullmatch(r'data\.\d{3}', relative.name, re.IGNORECASE) is not None)


def copy_metadata(info):
    return info.st_mode, info.st_uid, info.st_gid, info.st_size, info.st_mtime_ns


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_ctime_ns


def physical_archive(source):
    try:
        path = Path(os.fsdecode(os.getxattr(source, 'user.mergerfs.fullpath')).rstrip('\0'))
    except OSError:
        return source
    paths = {Path(os.fsdecode(entry)) for entry in os.getxattr(source, 'user.mergerfs.allpaths').split(b'\0')
             if entry}
    # getattr and open can pick different mergerfs branches for duplicate names.
    return path if paths == {path} and path.is_absolute() and path.resolve() == path else None


def build_d2r_casc_seed(rom, cache):
    """Expand only the packed CASC segments, once for the current session."""
    from partydeck_borderlands2 import child

    with tempfile.TemporaryDirectory(prefix='partydeck-casc-source-') as tmp:
        lower = Path(tmp)
        subprocess.run(['mount', '-t', 'squashfs', '-o', 'loop,ro,nodev,nosuid,noexec',
                        str(rom), str(lower)], check=True)
        try:
            files = []
            for folder, dirs, names in os.walk(lower/'drive_c'):
                if not any(n.casefold() == 'd2r.exe' for n in names):
                    continue
                game = Path(folder)
                archives = child(child(game, 'data'), 'data')
                if archives.resolve() == archives and archives.is_dir():
                    files.extend(p for p in archives.iterdir() if d2r_archive(p)
                                 and not p.is_symlink() and p.is_file())
                dirs.clear()
            if not files:
                raise RuntimeError(tr('Archives CASC de Diablo II introuvables dans le WSquashFS.'))
            required = sum(p.stat().st_size for p in files)
            if shutil.disk_usage(cache).free < required:
                raise RuntimeError(tr('Espace libre insuffisant pour la base CASC partagée ({p0} Gio).',
                                      p0=round(required / 2**30, 1)))
            for source in files:
                dest = cache/source.relative_to(lower)
                dest.parent.mkdir(parents=True, exist_ok=True)
                info = source.stat()
                shutil.copyfile(source, dest)
                os.chown(dest, info.st_uid, info.st_gid)
                shutil.copystat(source, dest)
        finally:
            subprocess.run(['umount', str(lower)], check=True)


def clone_d2r_casc_seed(player, cache, lower, upper):
    """Populate the actual runner upper before OverlayFS is mounted."""
    prefixes = location(player)/'prefixes'
    if (upper.parent.parent != Path('/userdata/system/wine-bottles/windows')
            or not upper.parent.parent.samefile(prefixes) or upper.resolve() != upper):
        raise RuntimeError(tr('D2RLoader : espace privé du joueur requis.'))
    clone_d2r_segments(cache, lower, upper)


def clone_d2r_segments(cache, lower, upper):
    inherits = inherits_lower(upper)
    for source in cache.rglob('*'):
        rel = source.relative_to(cache)
        if not d2r_archive(rel) or not source.is_file():
            continue
        dest = upper/rel
        if os.path.lexists(dest) or dest.resolve() != dest:
            continue
        ancestor = next(p for p in dest.parents if os.path.lexists(p))
        if not ancestor.is_dir() or not inherits(ancestor):
            continue
        for parent in reversed(dest.parents):
            if parent == ancestor or not parent.is_relative_to(ancestor):
                continue
            parent.mkdir()
            shutil.copystat(lower/parent.relative_to(upper), parent)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            clone = Path(tmp)/'segment'
            subprocess.run(['cp', '--reflink=always', '--preserve=all', '--', str(source), str(clone)],
                           check=True)
            os.link(clone, dest)


def stage_d2r_archives(area, target, *, original=None):
    """Create writable CASC files with shared blocks, never with a full copy."""
    from partydeck_borderlands2 import child
    from partydeck_storage import mounted_paths

    fmt = (original or target).suffix.casefold()
    if fmt not in ('.pc', '.wine') or not target.is_dir():
        return {}
    autorun = target/'autorun.cmd'
    entry = None
    if autorun.is_file() and not autorun.is_symlink():
        entry = re.search(r'^DIR=([^\r\n]*)', autorun.read_text(encoding='utf-8-sig', errors='surrogateescape'), re.M)
    if not entry and fmt == '.wine':
        return {}
    relative_game = Path(entry[1].strip().replace('\\', '/') if entry else '.')
    if relative_game.is_absolute() or '..' in relative_game.parts:
        return {}
    game = target/relative_game
    if game.resolve() != game or (fmt == '.wine' and not game.is_relative_to(target/'drive_c')):
        return {}
    archives = child(child(game, 'data'), 'data')
    if not archives.is_dir() or archives.resolve() != archives:
        return {}
    upper = regular_directory(area/'content/upper')
    if any(mount == upper or upper in mount.parents for mount in mounted_paths()):
        return {}
    directory = upper/archives.relative_to(target)
    ancestor = next(parent for parent in (directory, *directory.parents) if parent.exists())
    if directory.resolve() != directory or not ancestor.is_dir() or not inherits_lower(upper)(ancestor):
        return {}
    for parent in reversed((directory, *directory.parents)):
        if parent.is_relative_to(ancestor) and parent != ancestor:
            lower = target/parent.relative_to(upper)
            info = lower.stat()
            parent.mkdir()
            os.chown(parent, info.st_uid, info.st_gid)
            shutil.copystat(lower, parent)
    prepared = {}
    with tempfile.TemporaryDirectory(prefix='.d2r-reflink-', dir=upper.parent) as staging:
        clone = Path(staging)/'archive'
        for source in sorted(archives.iterdir()):
            relative = source.relative_to(target)
            destination = upper/relative
            if not d2r_archive(relative) or os.path.lexists(destination) or source.is_symlink():
                continue
            try:
                info = source.lstat()
                if not stat.S_ISREG(info.st_mode):
                    continue
                backing = physical_archive(source)
                if backing is None:
                    continue
                backing_info = backing.lstat()
                if copy_metadata(info) != copy_metadata(backing_info):
                    continue
                result = subprocess.run(['cp', '--reflink=always', '--preserve=all', '--', str(backing), str(clone)],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if result.returncode:
                    continue
                attrs = _attributes(source)
                if (file_identity(source.lstat()) != file_identity(info)
                        or file_identity(backing.lstat()) != file_identity(backing_info)
                        or copy_metadata(clone.lstat()) != copy_metadata(info)
                        or attrs is None or _attributes(clone) != attrs):
                    continue
                os.link(clone, destination)
                clone.unlink()
                prepared[relative] = (file_identity(info), file_identity(destination.lstat()))
            except OSError:
                # Retain the normal OverlayFS route for archives that cannot be cloned.
                continue
            finally:
                clone.unlink(missing_ok=True)
    return prepared


def prune_d2r_archives(area, target, *, prepared=None, original=None):
    """Recover private CASC copies after Diablo II closes its writable handles."""
    rom = original or target
    if rom.suffix.lower() == '.wsquashfs':
        from partydeck_storage import mounted_paths, umu_mounts

        if not target.is_file() or rom.resolve() != target:
            return 0
        prefixes = area/'prefixes'
        if prefixes.resolve() != prefixes or not prefixes.is_dir():
            return 0
        mounts = mounted_paths()
        if any(m == prefixes or prefixes in m.parents for m in mounts):
            return 0
        # A surviving namespace can still be using this player's bind-mounted prefixes.
        if any(area.parts[-3:] == parent.parts[-3:] for mount in umu_mounts()
               for parent in (mount, *mount.parents)):
            return 0
        uppers = [upper for upper in prefixes.glob('*/' + glob_escape(rom.name + '.wine'))
                  if upper.resolve() == upper and upper.is_dir()]
        if not uppers:
            return 0
        # Mount Batocera's actual immutable lower layer without extracting it.
        lower = Path(tempfile.mkdtemp(prefix='partydeck-d2r-lower-'))
        try:
            subprocess.run(['mount', '-t', 'squashfs', '-o', 'loop,ro,nodev,nosuid,noexec',
                            str(target), str(lower)], check=True)
            try:
                return sum(_prune_upper(upper, lower, (Path('drive_c'),), eligible=d2r_archive,
                                        copy_up_origin=True) for upper in uppers)
            finally:
                subprocess.run(['umount', str(lower)], check=True)
        finally:
            # Never recursively remove a still-mounted tree if unmount fails.
            if not os.path.ismount(lower):
                lower.rmdir()
    fmt = rom.suffix.casefold()
    if fmt not in ('.pc', '.wine') or not target.is_dir():
        return 0
    root = Path('.') if fmt == '.pc' else Path('drive_c')
    return _prune_upper(area/'content/upper', target, (root,), eligible=d2r_archive,
                        copy_up_origin=True, prepared=prepared)


def prune_inherited_files(area, target, roots, *, eligible=None, copy_up_origin=False, prepared=None):
    if target.suffix.lower() != '.wine' or not target.is_dir():
        return 0
    return _prune_upper(area/'content/upper', target, roots, eligible=eligible,
                        copy_up_origin=copy_up_origin, prepared=prepared)


def _prune_upper(upper, target, roots, *, eligible, copy_up_origin, prepared=None):
    from partydeck_storage import files, mounted_paths

    mounts = mounted_paths()
    if upper.resolve() != upper or any(m == upper or upper in m.parents for m in mounts):
        return 0

    inherits = inherits_lower(upper)
    prepared = prepared or {}

    # An open for writing can create a new copy with the same size and mtime.
    # Don't reuse comparisons cached during a previous cleanup.
    filecmp.clear_cache()
    freed = 0
    for relative in roots:
        if not (target/relative).is_dir():
            continue
        for path, info in files(upper/relative, mounts):
            lower_path = path.relative_to(upper)
            if eligible is not None and not eligible(lower_path):
                continue
            original = target/lower_path
            if info.st_nlink != 1 or original.resolve() != original or not inherits(path.parent):
                continue
            try:
                original_info = original.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(original_info.st_mode) or copy_metadata(info) != copy_metadata(original_info):
                continue
            attrs = _attributes(path, ignore_origin=copy_up_origin)
            if attrs is None or attrs != _attributes(original):
                continue
            snapshot = prepared.get(lower_path)
            unchanged_clone = snapshot == (file_identity(original_info), file_identity(info))
            if not unchanged_clone and not filecmp.cmp(path, original, shallow=False):
                continue
            if file_identity(path.lstat()) == file_identity(info) and file_identity(original.lstat()) == file_identity(original_info):
                path.unlink()
                if snapshot is None or snapshot[1][:2] != file_identity(info)[:2]:
                    freed += info.st_blocks*512
    return freed


def prepare(player, saves, original, target):
    area = migrate(player, saves)
    retired = area/'.retired-runner-bottles'
    if retired.is_dir() and retired.resolve() == retired:
        from partydeck_storage import mounted_paths
        if not any(m == retired or retired in m.parents for m in mounted_paths()):
            shutil.rmtree(retired)
    prepare_windows(player, original, target)
    return area


def probe_filesystem():
    """Called in a throwaway bwrap mount namespace BEFORE any migration."""
    regular_directory(ROOT)
    with tempfile.TemporaryDirectory(prefix='.bottles-probe-', dir=ROOT) as folder:
        area=Path(folder)
        for name in ('lower','upper','work','view'):
            (area/name).mkdir()
        (area/'lower/check').write_text('lower')
        options=f'lowerdir={area}/lower,upperdir={area}/upper,workdir={area}/work,index=off,redirect_dir=on'
        mounted=False
        try:
            subprocess.run(['mount','-t','overlay','-o',options,'overlay',str(area/'view')],check=True)
            mounted=True
            (area/'view/check').write_text('private')
            if (area/'lower/check').read_text()!='lower':
                raise RuntimeError(tr('La copie privée des bottles n’est pas isolée.'))
        finally:
            if mounted:
                subprocess.run(['umount','--',str(area/'view')],check=True)


def adapt_prefix_isolation(runners, windows):
    """Authorize only this player's mounted Windows views in private runners.

    Keep the real UMU distribution untouched. Its usual escape rejection is
    retained for every other directory; runner DLL link repair is unchanged.
    OverlayFS lower hardlinks are already isolated by copy-up.
    """
    if not windows:
        return
    allowed=repr(tuple(str(Path(path).resolve()) for path in windows))
    guard='    if not windows.resolve().is_relative_to(prefix):'
    shared='shared = not path.is_symlink() and path.stat().st_nlink > 1'
    for runner in runners:
        runner=Path(runner)
        path=runner/'umu-batocera/prefix-isolation.py'
        if not path.exists():
            continue
        if path.is_symlink() or path.resolve()!=path.absolute():
            raise RuntimeError(tr('Protection de préfixe redirigée : {p0}',p0=path))
        source=path.read_text()
        if source.count(guard)!=1 or source.count(shared)!=1:
            raise RuntimeError(tr('Version de protection UMU non reconnue : {p0}',p0=path))
        updated=source.replace(guard,
            f'    private_windows = str(windows.resolve()) in {allowed}\n'
            '    if not private_windows and not windows.resolve().is_relative_to(prefix):')
        updated=updated.replace(shared,'shared = not private_windows and not path.is_symlink() and path.stat().st_nlink > 1')
        manifest=runner/'umu-batocera/integrity.sha256'
        manifest_text=None
        if manifest.exists():
            old=hashlib.sha256(source.encode()).hexdigest()
            manifest_text=manifest.read_text()
            pattern=re.compile(r'(?m)^([a-fA-F0-9]{64})([ \t]+[* ]?(?:\./)?umu-batocera/prefix-isolation\.py)$')
            matches=list(pattern.finditer(manifest_text))
            if len(matches)!=1 or matches[0][1].lower()!=old:
                raise RuntimeError(tr('Intégrité de la protection UMU invalide : {p0}',p0=path))
            manifest_text=pattern.sub(lambda m:hashlib.sha256(updated.encode()).hexdigest()+m[2],manifest_text)
        from partydeck_profiles import atomic_write
        atomic_write(path,updated,stat.S_IMODE(path.stat().st_mode))
        if manifest_text is not None:
            atomic_write(manifest,manifest_text,stat.S_IMODE(manifest.stat().st_mode))

if __name__=='__main__':
    if sys.argv[1:]==['_probe']:
        probe_filesystem()
    elif len(sys.argv) == 5 and sys.argv[1] == '_casc':
        clone_d2r_casc_seed(Path(os.environ['PARTYDECK_PRIVATE_PLAYER']), *map(Path, sys.argv[2:]))
    elif len(sys.argv) == 3 and sys.argv[1] == '_name-bottles':
        from partydeck_storage import SAVES
        try:
            name_existing_bottles(sys.argv[2], SAVES)
        except (OSError, RuntimeError, ValueError) as error:
            print(tr('Renommage de bottle différé : {p0}', p0=error), file=sys.stderr, flush=True)
    else:
        raise SystemExit('Private helper: _probe or _name-bottles BASE')
