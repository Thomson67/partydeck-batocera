#!/usr/bin/env python3
"""Rebuild private PartyDeck bottles for the affected Borderlands .wine game."""

import argparse
from pathlib import Path
import shutil
import sys
import tempfile


BASE = Path("/userdata/system/windows-party")
PLAYERS = ("j1", "j2", "j3", "j4")
SAVE_FOLDER = ("my games", "borderlands game of the year", "binaries", "savedata")


def save_files(upper, mounts, files):
    for path, _ in files(upper / "drive_c/users", mounts):
        relative = path.relative_to(upper)
        parts = tuple(part.casefold() for part in relative.parts)
        if (len(parts) >= 9 and parts[3] in ("documents", "my documents")
                and parts[4:8] == SAVE_FOLDER and path.suffix.casefold() in (".sav", ".bin")):
            yield relative, path


def repair(base, rom, bottles_root=None, saves_root=None):
    from partydeck_borderlands2 import matches_goty
    from partydeck_bottles import GAME_RECEIPT, atomic_json, game_directory, _check_unmounted
    from partydeck_storage import SAVES, ensure_idle, files, identity, maintenance_lock, mounted_paths, umu_mounts

    if not rom.is_dir() or rom.suffix.lower() != ".wine" or not matches_goty(rom):
        raise ValueError(f"Jeu Borderlands GOTY Enhanced .wine introuvable ({rom}).")
    digest, save_name = identity(rom)
    saves = (saves_root or SAVES) / save_name
    runtime = base / "runtime" / digest
    with maintenance_lock(base):
        ensure_idle(base)
        bottles = game_directory(digest, bottles_root)
        if not bottles.is_dir() or bottles.resolve() != bottles:
            raise RuntimeError(f"Préfixes privés introuvables ({bottles}).")
        mounts = mounted_paths() | umu_mounts()
        targets = {"bottles": bottles, "runtime": runtime}
        for player in PLAYERS:
            for name in ("content", "prefixes"):
                targets[f"{player}-{name}-ancien"] = saves / player / name
        targets = {label: path for label, path in targets.items() if path.exists() or path.is_symlink()}
        _check_unmounted(targets.values(), mounts)
        for path in targets.values():
            if path.parent.resolve() != path.parent or (not path.is_dir() and not path.is_symlink()):
                raise RuntimeError(f"Chemin de données inattendu ({path}).")
        if runtime.is_symlink() or any(path.parent.stat().st_dev != base.stat().st_dev for path in targets.values()):
            raise RuntimeError("Les dossiers techniques et la sauvegarde doivent être sur le même système de fichiers.")

        archive = Path(tempfile.mkdtemp(prefix="borderlands-goty-avant-reparation-", dir=base))
        stage = archive / "nouveaux-prefixes"
        stage.mkdir()
        atomic_json(stage / GAME_RECEIPT, {"id": digest, "rom": str(rom)})
        count = 0
        for player in PLAYERS:
            copied = set()
            for upper in (bottles / player / "content/upper", saves / player / "content/upper"):
                for relative, source in save_files(upper, mounts, files):
                    key = str(relative).casefold()
                    if key in copied:
                        continue
                    destination = stage / player / "content/upper" / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination, follow_symlinks=False)
                    copied.add(key)
                    count += 1

        atomic_json(archive / "emplacements.json", {label: str(path) for label, path in targets.items()})
        moved = []
        try:
            for label, path in targets.items():
                destination = archive / label
                path.rename(destination)
                moved.append((destination, path))
            stage.rename(bottles)
        except Exception:
            for destination, path in reversed(moved):
                destination.rename(path)
            raise

    print(f"Anciens préfixes conservés dans {archive}")
    print(f"Fichiers de sauvegarde .sav et .bin recopiés dans les nouveaux préfixes : {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(BASE))
    try:
        repair(BASE, args.rom.absolute())
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))
