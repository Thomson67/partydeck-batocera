"""Player-local copy-on-write Proton distributions for nested Steam Runtime.

The distribution is read-only to the native UMU wrapper's protection pass.
UMU receives a separate writable alias before it builds Steam Runtime mounts.
No shared runner files are made writable or copied in full.
"""
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from textwrap import indent
from partydeck_i18n import tr


STEAM_RUNTIMES = ('steamrt2', 'steamrt3', 'steamrt4', 'steamrt4-arm64',
                  'soldier', 'sniper')
STEAM_RUNTIME_HOME = Path('home/.local/share/umu')
STEAM_RUNTIME_APPIDS = {'1391110': ('steamrt2', 'soldier'),
                        '1628350': ('steamrt3', 'sniper'),
                        '4183110': ('steamrt4',), '4185400': ('steamrt4-arm64',)}


def installed_steam_runtimes(home):
    root = home / STEAM_RUNTIME_HOME
    if root.resolve() != root:
        return ()
    return tuple(name for name in STEAM_RUNTIMES
                 if (root / name).is_dir() and not (root / name).is_symlink()
                 and all((root / name / entry).is_file()
                         for entry in ('_v2-entry-point', 'VERSIONS.txt', 'mtree.txt.gz'))
                 and (root / name / 'pressure-vessel').is_dir()
                 and any(path.is_dir() for path in (root / name).glob('*_platform_*')))


def use_shared_steam_runtime(proton, available):
    import re
    try:
        manifest = (Path(proton) / 'toolmanifest.vdf').read_text()
    except (OSError, UnicodeError):
        return False
    appid = re.search(r'"require_tool_appid"\s*"?(\d+)"?', manifest)
    return bool(appid and set(STEAM_RUNTIME_APPIDS.get(appid[1], ())).intersection(available))


def prepare_shared_steam_runtimes(home, game, runners=Path('/userdata/system/wine/custom')):
    """Bootstrap only runtimes already needed by this game's private cache."""
    available = installed_steam_runtimes(home)
    requested = {name for name in STEAM_RUNTIMES if name not in available
                 and any(game.glob(f'j*/umu/upper/{STEAM_RUNTIME_HOME}/{name}'))}
    runtime_root = home / STEAM_RUNTIME_HOME
    if not requested:
        return available
    if runtime_root.resolve() != runtime_root or not (home / 'umu-run').is_file():
        print(f"UMU Steam Runtime: shared bootstrap unavailable at {runtime_root}", flush=True)
        return available
    for runner in sorted(runners.glob('*-UMU')):
        bridge = runner / 'umu-batocera/umu-root-runner.py'
        matches = {name for name in requested if use_shared_steam_runtime(runner, (name,))}
        if not matches or not bridge.is_file():
            continue
        requested.difference_update(matches)
        environment = dict(os.environ, HOME=str(home / 'home'), XDG_CACHE_HOME=str(home / 'cache'),
                           PROTONPATH=str(runner))
        environment.pop('XDG_DATA_HOME', None)
        try:
            subprocess.run(['python3', str(bridge), str(home / 'umu-run'), '--prepare-runtime'],
                           env=environment, check=True, timeout=600)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"UMU Steam Runtime: {error}", flush=True)
        if not requested:
            break
    available = installed_steam_runtimes(home)
    print(f"UMU Steam Runtime: host variants = {', '.join(available) or 'none'}", flush=True)
    return available


def clean_shared_steam_runtimes(player, available):
    """Remove only private copies of runtime variants installed on the host."""
    from partydeck_storage import mounted_paths
    area = player / 'umu'
    scratch = area / 'runtime-cache' / 'upper'
    mounts = mounted_paths()
    for root in (area / 'upper' / STEAM_RUNTIME_HOME,
                 area / 'shared' / STEAM_RUNTIME_HOME, scratch):
        if root.resolve() != root:
            continue
        for name in available:
            path = root / name
            if path.is_dir() and not path.is_symlink() and not any(
                    mount == path or path in mount.parents for mount in mounts):
                shutil.rmtree(path)
    # Missing host variants can still use their existing private installation.
    legacy = area / 'upper' / STEAM_RUNTIME_HOME
    if legacy.resolve() == legacy and available:
        from partydeck_bottles import regular_directory
        for name in set(STEAM_RUNTIMES).difference(available):
            old, new = legacy / name, scratch / name
            if old.is_dir() and not old.is_symlink() and not (new.exists() or new.is_symlink()):
                if not any(mount == old or old in mount.parents for mount in mounts):
                    regular_directory(scratch)
                    old.rename(new)


def compact_steam_runtime(player):
    """Share large Steam Runtime files, keeping the rest of UMU's home private."""
    from functools import lru_cache
    from partydeck_bottles import ROOT, compact_tree

    area = player / 'umu'
    upper, shared = area / 'upper', area / 'shared'
    relative = Path('home/.local/share/umu')

    @lru_cache(maxsize=None)
    def visible_lower(directory):
        # After an upper file is removed its lower copy must be visible.
        # A previous Steam Runtime update may have hidden or redirected a
        # parent directory in OverlayFS. Leave that generation alone.
        if any(key in ('trusted.overlay.opaque', 'trusted.overlay.redirect',
                       'user.overlay.opaque', 'user.overlay.redirect')
               for key in os.listxattr(directory, follow_symlinks=False)):
            return False
        return directory == upper or visible_lower(directory.parent)

    def eligible(path, info):
        return info.st_size >= 256 * 1024 and visible_lower(path.parent)

    size = 0
    for name in STEAM_RUNTIMES:
        path = relative / name
        source = upper / path
        if source.is_dir() and source.resolve() == source:
            result = compact_tree(source, shared / path, ROOT / 'objects', eligible=eligible)
            size += result['shared']
    if size:
        print(f"UMU {player.name.upper()}: Steam Runtime shared bytes={size}", flush=True)


GAME_STAGE = 'PARTYDECK_UMU_GAME_STAGE'


def game_stage(player):
    """Return the private runner workspace while its launcher owns the files."""
    value = os.environ.get(GAME_STAGE)
    if not value:
        return None
    area = Path(value)
    if (str(area.parent) != os.environ.get('PARTYDECK_PRIVATE_PLAYER')
            or (player is not None and area.parent != player)
            or not area.name.startswith('.proton-') or area.resolve(strict=True) != area):
        raise ValueError(tr('Montages de jeu UMU invalides.'))
    return area


def staged_directory(prefix, player=None):
    # A recursive mount survives unlink, but Steam Runtime then asks bwrap
    # to bind each file again by name. Keep the names until UMU exits.
    area = game_stage(player)
    if area is not None:
        return nullcontext(tempfile.mkdtemp(dir=area, prefix=prefix))
    return tempfile.TemporaryDirectory(dir=player, prefix=prefix)


def staged_file(prefix, player):
    area = game_stage(player)
    return tempfile.NamedTemporaryFile(dir=area or player, prefix=prefix, delete=area is None)


@contextmanager
def runner_views(player,runners=Path('/userdata/system/wine/custom'),
                 umu=Path('/userdata/system/umu/umu-run'), shared_runtimes=()):
    candidates=sorted(path.resolve() for path in runners.glob('*-UMU')
                      if path.is_dir() and (path/'proton').is_file())
    candidates=list(dict.fromkeys(candidates))
    if not candidates:
        yield []
        return
    player=player.resolve()
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER')!=str(player):
        raise RuntimeError(tr('Contexte privé UMU absent.'))
    # OverlayFS path separators cannot be escaped by string interpolation.
    if any(any(c in str(path) for c in ',:\\\n\r') for path in [player,*candidates]):
        raise RuntimeError(tr('Chemin incompatible avec la vue privée UMU.'))
    area=Path(tempfile.mkdtemp(prefix='.proton-',dir=player))
    previous_stage = os.environ.pop(GAME_STAGE, None)
    mounted=[]
    aliases={}
    try:
        for index,runner in enumerate(candidates):
            slot=area/str(index)
            upper,work=(slot/name for name in ('upper','work'))
            # Proton may persist links into its distribution in the prefix.
            # Recreate a stable alias each launch, independent of runner order
            # and temporary upper names; never persist random .proton-* paths.
            view=player/'proton-runners'/runner.name
            for path in (upper,work,view):path.mkdir(parents=True,exist_ok=True)
            options=f'lowerdir={runner},upperdir={upper},workdir={work},redirect_dir=on'
            subprocess.run(['mount','-t','overlay','-o',options,'overlay',str(view)],check=True)
            mounted.append(view)
            aliases[str(runner)]=str(view)
            subprocess.run(['mount','--bind',str(view),str(runner)],check=True)
            mounted.append(runner)
            # Existing UMU protection refuses writable runner mountpoints.
            # Its integrity check sees the unmodified lower distribution.
            subprocess.run(['mount','-o','remount,bind,ro',str(runner)],check=True)
        # A RW export does not clear a source bind's read-only flag. Preserve
        # that bind for the wrapper but pass the writable alias to UMU itself.
        # This runs inside the player's mount namespace and private UMU home.
        if umu.is_file():
            original=area/'umu-original.pyz'
            original.touch()
            subprocess.run(['mount','--bind',str(umu),str(original)],check=True)
            mounted.append(original)
            relay=area/'umu-relay.py'
            relay.write_text(launcher_relay(original, aliases, player, shared_runtimes))
            subprocess.run(['mount','--bind',str(relay),str(umu)],check=True)
            mounted.append(umu)
            # Native adapters run in child processes that exit before UMU.
            # Their executable and data files belong to this launch instead.
            os.environ[GAME_STAGE] = str(area)
        print(tr('UMU : vues privées temporaires des runners préparées ({p0}).',p0=len(candidates)),flush=True)
        yield list(aliases.values())
    finally:
        if previous_stage is None:
            os.environ.pop(GAME_STAGE, None)
        else:
            os.environ[GAME_STAGE] = previous_stage
        clean=True
        for path in reversed(mounted):
            try:
                result=subprocess.run(['umount','--',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                if result.returncode:
                    # A lazy detach can still be held by a descendant. Retain
                    # its upper layer instead of deleting in-use files.
                    clean=False
                    subprocess.run(['umount','-l','--',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except OSError:clean=False
        if clean:shutil.rmtree(area)
        else:print(tr('UMU : nettoyage différé de {p0}.',p0=area),flush=True)


def pressure_vessel_environment(paths, environ=None, *, writable=True):
    env=dict(os.environ if environ is None else environ)
    key = 'PRESSURE_VESSEL_FILESYSTEMS_RW' if writable else 'PRESSURE_VESSEL_FILESYSTEMS_RO'
    entries=[entry for entry in env.get(key, '').split(':') if entry]
    entries.extend(str(path) for path in paths if str(path) not in entries)
    if paths:env[key]=':'.join(entries)
    return env


# /tmp is a separate tmpfs in each player's Wine mount namespace.
GAME_MOUNTS = Path('/tmp/partydeck-umu-game-mounts.json')


@contextmanager
def private_game_file(player, target):
    """Keep the backing name in the seat's /tmp until UMU has rebound it."""
    # A bind survives unlink, but a second bind to the Proton view can fail
    # with ENOENT on that deleted inode. The seat tmpfs dies with the session.
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player):
        raise ValueError(tr('Montages de jeu UMU invalides.'))
    tmp = tempfile.NamedTemporaryFile(dir=GAME_MOUNTS.parent, prefix='.partydeck-mod-', delete=False)
    mounted = False
    try:
        with tmp:
            yield tmp
        subprocess.run(['mount', '--bind', tmp.name, str(target)], check=True)
        mounted = True
    finally:
        if not mounted:
            Path(tmp.name).unlink(missing_ok=True)


# Only these adapters can replace the game directory itself, including files
# which do not exist at all in the underlying game (e.g. pdnet.dll).
ROOT_VIEWS = {'fable3.exe', 'dyinglightgame.exe', 'element td 2.exe'}
GAME_VIEWS = ROOT_VIEWS | {'speed.exe', 'speed2.exe', 'd2r.exe', 'boiii.exe',
                            'celeste.exe', 'hollow_knight.exe', 'soh.exe', 'borderlandsgoty.exe',
                            'dontstarve_steam.exe'}


def directory_id(path):
    info = path.stat()
    return [info.st_dev, info.st_ino]


@contextmanager
def remember_game_mounts(directory, player, executable):
    """Record mounts created in the native game view, before UMU aliases it."""
    from partydeck_profiles import atomic_write
    from partydeck_storage import mounted_paths

    directory = directory.resolve(strict=True)
    identity = directory_id(directory)
    record = dict(player=str(player), directory=str(directory), executable=executable)
    # GOTY runs two native hooks (display and matchmaking) in either order.
    previous = set()
    if executable.casefold() == 'borderlandsgoty.exe' and GAME_MOUNTS.is_file() and not GAME_MOUNTS.is_symlink():
        old = json.loads(GAME_MOUNTS.read_text())
        if all(old.get(key) == value for key, value in record.items()) and old.get('view') == identity:
            previous = {directory / path for path in old['paths']}
    GAME_MOUNTS.unlink(missing_ok=True)
    before = mounted_paths()
    # A private mod view can already bind a path that the game adapter covers
    # with a second mount. A set of mount paths alone misses that replacement.
    remounted = set()
    yield remounted
    after = mounted_paths()
    view = directory_id(directory)
    if directory in after and identity != view:
        # A plain prefix bind loses the overlay/tmpfs itself. One recursive
        # bind restores both the new files and every mount below it.
        paths = ['.']
    else:
        changes = (after - before) | (after & (remounted | previous))
        paths = sorted(str(path.relative_to(directory)) for path in changes if directory in path.parents)
    if paths:
        atomic_write(GAME_MOUNTS, json.dumps(dict(record, native=identity, view=view, paths=paths)))


def game_directories(original, record):
    """Match the native directory or its underlying inode, never just a game name."""
    cwd = Path.cwd()
    if (original.resolve() != original or original == original.parent
            or directory_id(original) != record['view']):
        raise ValueError(tr('Montages de jeu UMU invalides.'))
    identities = (record['native'], record['view'])
    # Some launchers start below the game root (e.g. Binaries/Win64).
    directory = next((p for p in (cwd, *cwd.parents) if directory_id(p) in identities), None)
    if directory is None:
        executable = record['executable']
        # Older split prefixes can share just the executable. Never use
        # that fallback to replace an entire directory or a staged EXE.
        if not (cwd / executable).is_file():
            return ()  # Wine utility, not the game.
        if '.' in record['paths'] or not (original / executable).samefile(cwd / executable):
            raise ValueError(tr('Montages de jeu UMU invalides.'))
        directory = cwd
    # UMU_DIRECT_GAME retains the alias as cwd but also creates a C: view
    # for games which use absolute paths. Restore both when they match.
    prefix = Path(os.environ.get('WINEPREFIX', ''))
    if prefix.is_absolute():
        drive = (prefix / 'pfx' / 'drive_c').resolve()
        source_drive = next((p for p in directory.parents if p.name == 'drive_c'), directory.parent)
        other = drive / directory.relative_to(source_drive)
        if (other != directory and other.resolve() == other and other.is_dir()
                and directory_id(other) in identities):
            return directory, other
    return (directory,)


def restore_game_view(original, directory, paths, visible, mounts):
    """Rebind only top-level changes, exporting their nested mounts as well."""
    targets = set()
    for relative in sorted(map(Path, paths), key=lambda path: (len(path.parts), path)):
        source, target = original / relative, directory / relative
        if (relative.is_absolute() or '..' in relative.parts or source not in visible
                or source.resolve() != source or target.resolve() != target
                or any(c in str(target) for c in ':\n\r')):
            raise ValueError(tr('Montages de jeu UMU invalides.'))
        if target in targets:
            continue
        if source != target:
            if source in target.parents or target in source.parents:
                raise ValueError(tr('Montages de jeu UMU invalides.'))
            option = '--rbind' if source.is_dir() else '--bind'
            subprocess.run(['mount', option, str(source), str(target)], check=True)
            mounts.append(target)
        targets.update(target / path.relative_to(source) for path in visible
                       if source == path or source in path.parents)
    return targets


def writable_mount(exe, relative, target):
    # Preserve private settings, movie synchronization and writable mod
    # directories. The guest signal and individual mod files stay read-only.
    if exe == 'fable3.exe':
        return str(relative) in ('.', 'pdmovie.dat', 'pdguild.dat')
    if exe in ('celeste.exe', 'hollow_knight.exe', 'soh.exe'):
        return target.is_dir()
    if exe == 'd2r.exe' and os.environ.get('PARTYDECK_D2R_BLOCK_WHEEL'):
        from partydeck_bottles import d2r_archive
        return d2r_archive(relative)
    return False


def prepare_game_mounts(player):
    """Restore adapter mounts in the working directory Proton will actually use."""
    from partydeck_celestenet import unmount_variant
    from partydeck_storage import mounted_paths

    if (os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player) or
            not GAME_MOUNTS.is_file() or GAME_MOUNTS.is_symlink()):
        return ()
    record = json.loads(GAME_MOUNTS.read_text())
    if record['player'] != str(player):
        return ()
    original = Path(record['directory'])
    exe = record['executable'].casefold()
    paths = record['paths']
    if exe not in GAME_VIEWS or not paths:
        raise ValueError(tr('Montages de jeu UMU invalides.'))
    root_view = any(Path(p) == Path('.') for p in paths)
    if root_view and (paths != ['.'] or exe not in ROOT_VIEWS or record['native'] == record['view']):
        raise ValueError(tr('Montages de jeu UMU invalides.'))
    directories = game_directories(original, record)
    if not directories:
        return ()
    visible = mounted_paths()
    mounts, targets, writable = [], set(), set()
    cwd = Path.cwd()
    try:
        for directory in directories:
            restored = restore_game_view(original, directory, paths, visible, mounts)
            for target in restored:
                relative = target.relative_to(directory)
                if any(c in str(target) for c in ':\n\r'):
                    raise ValueError(tr('Montages de jeu UMU invalides.'))
                if not target.samefile(original / relative):
                    raise ValueError(tr('Montages de jeu UMU invalides.'))
                if writable_mount(exe, relative, target):
                    writable.add(target)
            targets.update(restored)
        # Replacing a directory does not move the inherited cwd handle.
        if any(cwd == p or p in cwd.parents for p in mounts):
            os.chdir(cwd)
        for entries, rw in ((writable, True), (targets - writable, False)):
            if entries:
                key = 'PRESSURE_VESSEL_FILESYSTEMS_RW' if rw else 'PRESSURE_VESSEL_FILESYSTEMS_RO'
                os.environ[key] = pressure_vessel_environment(sorted(entries), writable=rw)[key]
    except (OSError, ValueError, subprocess.SubprocessError):
        unmount_variant(mounts)
        raise
    print(tr('UMU {p0} : montages du profil transmis au jeu ({p1}).',
             p0=player.name.upper(), p1=len(targets)), flush=True)
    return tuple(mounts)


def launcher_relay(original, aliases, player=None, shared_runtimes=()):
    """Prepare the selected private runner, then run the original UMU launcher.

    The original zipapp is pinned by a private bind before covering its normal
    path. Neither the installed runner nor the host UMU launcher is rewritten.
    """
    hook = ''
    if player is not None:
        base = Path(__file__).resolve().parent
        if shared_runtimes:
            hook = (
                f"    sys.path.insert(0,{str(base)!r})\n"
                "    from partydeck_umu import use_shared_steam_runtime\n"
                f"    if use_shared_steam_runtime(selected,{tuple(shared_runtimes)!r}):\n"
                "        os.environ['UMU_RUNTIME_UPDATE']='0'\n"
                "        print('Windows Party: using the host Steam Runtime',flush=True)\n"
                "    sys.path.pop(0)\n"
            )
        hook += (
            f"    if os.path.isfile({str(GAME_MOUNTS)!r}):\n"
            f"        sys.path.insert(0,{str(base)!r})\n"
            "        from pathlib import Path\n"
            "        from partydeck_umu import prepare_game_mounts\n"
            "        from partydeck_celestenet import unmount_variant\n"
            f"        mounted=prepare_game_mounts(Path({str(player)!r}))\n"
            "        sys.path.pop(0)\n"
            "    if os.environ.get('PARTYDECK_CELESTENET') == '1':\n"
            "        from pathlib import Path\n"
            f"        sys.path.insert(0,{str(base)!r})\n"
            "        from partydeck_celestenet import prepare_umu_viewport,unmount_variant\n"
            f"        mounted=(*mounted, *(prepare_umu_viewport(Path({str(player)!r})) or ()))\n"
            "        sys.path.pop(0)\n"
            "    if os.environ.get('PARTYDECK_DST') == '1':\n"
            "        from pathlib import Path\n"
            f"        sys.path.insert(0,{str(base)!r})\n"
            "        from partydeck_celestenet import unmount_variant\n"
            "        from partydeck_dst import prepare_umu\n"
            f"        mounted=(*mounted, *prepare_umu(Path({str(player)!r})))\n"
            "        sys.path.pop(0)\n"
        )
    return ("import os,runpy,sys\n"
            f"aliases={aliases!r}\n"
            "mounted=()\n"
            "selected=os.path.realpath(os.environ.get('PROTONPATH',''))\n"
            "try:\n"
            "    if selected in aliases:\n"
            "        os.environ['PROTONPATH']=aliases[selected]\n"
            "        print('Windows Party UMU PROTONPATH='+aliases[selected],flush=True)\n"
            + indent(hook, '    ') +
            f"    sys.argv[0]={str(original)!r}\n"
            "    runpy.run_path(sys.argv[0],run_name='__main__')\n"
            "finally:\n"
            "    if mounted:\n"
            "        unmount_variant(mounted)\n")
