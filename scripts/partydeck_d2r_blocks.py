"""Private, block-granular writable views of packed Diablo II CASC segments."""

import errno
import fcntl
import hashlib
import json
import logging
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from partydeck_borderlands2 import child
from partydeck_bottles import d2r_archive, location, regular_directory

WHEEL = "mfusepy-3.2.0-py3-none-any.whl"
BLOCK = 65536


class Segments:
    """One immutable backing fd per file; SQLite commits data and EOF together."""

    def __init__(self, directory, store, generation):
        self.store = store
        self.fds = {}
        self.ids = {}
        self.db = sqlite3.connect(store / "blocks.sqlite", check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY, size INTEGER, base_end INTEGER, mtime INTEGER)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS blocks(id TEXT, n INTEGER, data BLOB, PRIMARY KEY(id,n)) WITHOUT ROWID"
        )
        with self.db:
            for file in sorted(directory.iterdir()):
                if not d2r_archive(file):
                    continue
                fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode):
                    os.close(fd)
                    raise ValueError(f"Invalid CASC file: {file}")
                name = "/" + file.name
                key = hashlib.sha256(
                    json.dumps([generation, name, info.st_size, info.st_mtime_ns]).encode()
                ).hexdigest()
                self.ids[name] = key
                self.fds[name] = fd
                self.db.execute(
                    "INSERT OR IGNORE INTO files VALUES(?,?,?,?)",
                    (key, info.st_size, info.st_size, info.st_mtime_ns),
                )
        if not self.fds:
            raise ValueError(f"No CASC segments: {directory}")

    def state(self, path):
        if path not in self.ids:
            raise FileNotFoundError(errno.ENOENT, path)
        return self.db.execute(
            "SELECT size,base_end,mtime FROM files WHERE id=?", (self.ids[path],)
        ).fetchone()

    def base(self, path, size, offset, end):
        count = max(0, min(size, end - offset))
        data = os.pread(self.fds[path], count, offset) if count else b""
        if len(data) != count:
            raise OSError(errno.EIO, "Short CASC read")
        return data.ljust(size, b"\0")

    def read(self, path, size, offset, fh=0):
        length, end, _ = self.state(path)
        size = min(size, length - offset)
        if size <= 0:
            return b""
        data = bytearray(self.base(path, size, offset, end))
        for n, block in self.db.execute(
            "SELECT n,data FROM blocks WHERE id=? AND n BETWEEN ? AND ?",
            (self.ids[path], offset // BLOCK, (offset + size - 1) // BLOCK),
        ):
            start = n * BLOCK
            lo, hi = max(start, offset), min(start + BLOCK, offset + size)
            data[lo - offset : hi - offset] = block[lo - start : hi - start]
        return bytes(data)

    def write(self, path, payload, offset, fh=0):
        length, end, _ = self.state(path)
        key = self.ids[path]
        with self.db:
            pos = 0
            while pos < len(payload):
                start = (offset + pos) // BLOCK * BLOCK
                within = offset + pos - start
                count = min(BLOCK - within, len(payload) - pos)
                original = self.base(path, BLOCK, start, end)
                row = self.db.execute(
                    "SELECT data FROM blocks WHERE id=? AND n=?", (key, start // BLOCK)
                ).fetchone()
                block = bytearray(row[0] if row else original)
                block[within : within + count] = payload[pos : pos + count]
                if block != original:
                    self.db.execute(
                        "INSERT OR REPLACE INTO blocks VALUES(?,?,?)", (key, start // BLOCK, block)
                    )
                elif row:
                    self.db.execute("DELETE FROM blocks WHERE id=? AND n=?", (key, start // BLOCK))
                pos += count
            if payload:
                self.db.execute(
                    "UPDATE files SET size=?,mtime=? WHERE id=?",
                    (max(length, offset + len(payload)), time.time_ns(), key),
                )
        return len(payload)

    def truncate(self, path, length, fh=None):
        old, end, _ = self.state(path)
        key = self.ids[path]
        with self.db:
            if length < old:
                n, tail = divmod(length, BLOCK)
                self.db.execute("DELETE FROM blocks WHERE id=? AND n>=?", (key, n + bool(tail)))
                if tail:
                    row = self.db.execute(
                        "SELECT data FROM blocks WHERE id=? AND n=?", (key, n)
                    ).fetchone()
                    if row:
                        self.db.execute(
                            "UPDATE blocks SET data=? WHERE id=? AND n=?",
                            (row[0][:tail].ljust(BLOCK, b"\0"), key, n),
                        )
            self.db.execute(
                "UPDATE files SET size=?,base_end=?,mtime=? WHERE id=?",
                (length, min(end, length), time.time_ns(), key),
            )
        return 0


def serve(directory, store, generation, view, wheel):
    sys.path.insert(0, str(wheel))
    from mfusepy import FUSE, Operations

    class Files(Segments, Operations):
        use_ns = True

        def getattr(self, path, fh=None):
            if path == "/":
                return {"st_mode": stat.S_IFDIR | 0o755, "st_nlink": 2}
            size, _, stamp = self.state(path)
            return {
                "st_mode": stat.S_IFREG | 0o666,
                "st_nlink": 1,
                "st_size": size,
                "st_mtime": stamp,
                "st_ctime": stamp,
                "st_atime": stamp,
            }

        def readdir(self, path, fh):
            return [".", "..", *(p[1:] for p in self.ids)]

        def open(self, path, flags):
            self.state(path)
            return 0

        def flush(self, path, fh):
            return 0

        def fsync(self, path, datasync, fh):
            return 0  # Each write has already committed with synchronous=FULL.

        def utimens(self, path, times=None):
            with self.db:
                self.db.execute(
                    "UPDATE files SET mtime=? WHERE id=?",
                    ((times or (0, time.time_ns()))[1], self.ids[path]),
                )
            return 0

        def statfs(self, path):
            info = os.statvfs(self.store)
            return {
                k: getattr(info, k)
                for k in (
                    "f_bsize",
                    "f_frsize",
                    "f_blocks",
                    "f_bfree",
                    "f_bavail",
                    "f_files",
                    "f_ffree",
                    "f_namemax",
                )
            }

    with (store / "lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        logging.basicConfig(level=logging.WARNING)
        fs = Files(directory, store, generation)
        fs.db.execute("PRAGMA synchronous=FULL")
        FUSE(fs, str(view), foreground=True, nothreads=True, allow_other=True, fsname="partydeck-casc")


def mount_segments(game, player, rom, wheel):
    directory = child(child(game, "data"), "data")
    if directory.resolve() != directory or os.environ.get("PARTYDECK_PRIVATE_PLAYER") != str(player):
        raise ValueError(f"Invalid CASC directory: {directory}")
    files = sorted(p for p in directory.iterdir() if d2r_archive(p))
    if not files or any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError(f"Invalid CASC segments: {directory}")
    store = regular_directory(location(player) / "d2r-casc-blocks")
    info = rom.stat()
    generation = json.dumps([str(rom.resolve()), info.st_size, info.st_mtime_ns])
    view = Path(tempfile.mkdtemp(prefix="partydeck-casc-blocks-"))
    log = store / "mount.log"
    with log.open("wb") as out:
        daemon = subprocess.Popen(
            [sys.executable, __file__, str(directory), str(store), generation, str(view), str(wheel)],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            start_new_session=True,
        )
    mounted = []
    try:
        until = time.monotonic() + 15
        while not os.path.ismount(view):
            if daemon.poll() is not None or time.monotonic() >= until:
                raise RuntimeError(f"CASC FUSE: {log.read_text(errors='replace')[-1400:]} ({log})")
            time.sleep(0.05)
        # Verify the exported file accepts a read/write open before starting Wine.
        with (view / files[0].name).open("r+b"):
            pass
        for file in files:
            subprocess.run(["mount", "--bind", str(view / file.name), str(file)], check=True)
            mounted.append(file)
        print(
            f"Diablo II {player.name.upper()}: CASC block COW ({len(files)} segments)",
            file=sys.stderr,
            flush=True,
        )
    except BaseException:
        for file in reversed(mounted):
            subprocess.run(["umount", "-l", str(file)], check=False)
        daemon.terminate()
        daemon.wait(timeout=10)
        raise


if __name__ == "__main__":
    directory, store, generation, view, wheel = sys.argv[1:]
    serve(Path(directory), Path(store), generation, Path(view), Path(wheel))
