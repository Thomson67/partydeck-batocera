"""One-off BOIII startup comparison on Batocera x86_64, outside the installer.

No Wine debug settings, signals, process memory, game changes or log uploads.
Only sample instruction locations on the busiest BOIII thread for 3 seconds.
"""
from collections import Counter
import ctypes
import fcntl
import hashlib
import mmap
import os
from pathlib import Path
import re
import struct
import subprocess
import time

BASE = Path('/userdata/system/windows-party')
WINE = Path('/usr/wine/wine-proton')
GAME = {'boiii.exe', 'blackops3.exe'}
LIBS = {'ntdll.so', 'ntdll.dll', 'winewayland.drv', 'winex11.drv', 'dxgi.dll',
        'd3d11.dll', 'winevulkan.dll', 'libvulkan.so.1', 'libvulkan_radeon.so',
        'steam_api64.dll', 'bo3_local_splitscreen.dll', 'dsound.dll'}


def version(*argv, env=None):
    try:
        return subprocess.check_output(argv, env=env, stderr=subprocess.DEVNULL, timeout=4,
                                       text=True).strip().splitlines()[0][:120]
    except (OSError, subprocess.SubprocessError, IndexError):
        return '?'


def system():
    model = re.search(r'^model name\s*:\s*(.+)$', Path('/proc/cpuinfo').read_text(), re.M)
    print(os.uname().nodename, version('batocera-version'), os.uname().release)
    wine = next((p for p in (WINE/'bin/wine', WINE/'bin/wine64') if p.is_file()), WINE/'bin/wine')
    wine_env = dict(os.environ, LD_LIBRARY_PATH=f'{WINE}/lib64:{WINE}/lib')
    print('CPU', model[1] if model else '?', '· Wine-Proton', version(wine, '--version', env=wine_env))
    try:
        info = (BASE/'install-source').read_text().splitlines()
        print('PartyDeck', info[0][:48], info[1][:10])
    except (IndexError, OSError):
        pass
    logs = (BASE/'logs').glob('partydeck-*')
    for log in sorted(logs, key=lambda x: x.stat().st_mtime, reverse=True)[:8]:
        if not log.is_file():
            continue
        with log.open('rb') as stream:
            data = stream.read(32768).decode(errors='replace')
        session = re.search(r'^Session : (Wayland|Xorg)', data, re.M)
        if session and 'BO3' in data:
            x = re.search(r'^Xwayland .*? : (/.+)$', data, re.M)
            print('Dernier log BO3', session[1], x[1] if x else '')
            break


def mappings(proc):
    ranges = []
    for line in (proc/'maps').read_text(errors='replace').splitlines():
        span, flags, offset, _, inode, *rest = line.split(None, 5)
        lo, hi = (int(s, 16) for s in span.split('-'))
        ranges.append((lo, hi, int(offset, 16), rest[0] if rest else ''))
    return ranges


def processes():
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc/'comm').read_text().strip().lower() != 'boiii.exe':
                continue
            ranges = mappings(proc)
            if any(Path(name).name.lower() in GAME for _, _, _, name in ranges):
                yield proc, ranges
        except (OSError, ValueError):
            continue


def fingerprint(proc, ranges):
    found = {}
    for _, _, _, path in ranges:
        name = Path(path).name.lower()
        if name in GAME | LIBS:
            found[name] = path
    if not proc:
        for folder in (WINE/'lib/wine', WINE/'lib64/wine', Path('/usr/wine/dxvk')):
            for name in ('x86_64-unix/ntdll.so', 'x86_64-windows/ntdll.dll',
                         'x64/d3d11.dll', 'x64/dxgi.dll'):
                path = folder / name
                if path.is_file():
                    found[path.name] = str(path)
    for name in sorted(found):
        path = proc/'root'/found[name].lstrip('/') if proc else Path(found[name])
        digest = hashlib.sha256()
        try:
            size = path.stat().st_size
            if not (0 < size <= 160 * 1024**2) or not path.is_file():
                continue
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1024**2), b''):
                    digest.update(block)
            print(name, size, digest.hexdigest()[:12])
        except OSError:
            print(name, '?')


def ticks(proc):
    values = {}
    for task in (proc/'task').iterdir():
        try:
            fields = (task/'stat').read_text().rsplit(')', 1)[1].split()
            values[int(task.name)] = tuple(int(fields[i]) for i in (11, 12, 9))
        except (OSError, IndexError, ValueError):
            pass
    return values


def locate(ip, ranges):
    # Report offsets from the nearest mapped header, never absolute addresses.
    bases = {}
    for lo, hi, offset, path in ranges:
        if not offset:
            bases[path] = lo
        if lo <= ip < hi:
            name = Path(path).name if path else 'anonyme'
            base = bases.get(path, lo)
            return f'{name}+0x{ip-base:x}' if path and base <= ip else name
    return '?'


def decode(buf, ranges):
    head, tail, start, size = struct.unpack_from('=4Q', buf, 1024)
    if not (tail == 0 and head <= size and start + size <= len(buf)):
        raise ValueError('perf buffer')
    counts = Counter()
    while tail + 8 <= head:
        kind, _, length = struct.unpack_from('=IHH', buf, start + tail)
        if length < 8 or tail + length > head:
            raise ValueError('perf record')
        if kind == 9 and length >= 16:  # PERF_RECORD_SAMPLE, PERF_SAMPLE_IP
            ip, = struct.unpack_from('=Q', buf, start + tail + 8)
            counts[locate(ip, ranges)] += 1
        tail += length
    return counts


def sample(proc, tid):
    # Linux x86_64 perf_event_open, software CPU clock, user space only.
    attr = struct.pack('=IIQQQQQ16x', 1, 64, 0, 10000000, 1, 0, 1 | 32 | 64)
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.syscall(298, attr, tid, -1, -1, 8)
    if fd < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    try:
        with mmap.mmap(fd, 9 * mmap.PAGESIZE) as buf:
            fcntl.ioctl(fd, 0x2400, 0)
            time.sleep(1.5)
            fcntl.ioctl(fd, 0x2401, 0)
            return decode(buf, mappings(proc))
    finally:
        os.close(fd)


def main():
    if os.uname().machine != 'x86_64':
        raise SystemExit('Batocera x86_64 uniquement')
    system()
    matches = list(processes())
    if len(matches) != 1:
        print('BOIII actifs identifiés', len(matches))
        if not matches:
            print('Bibliothèques installées')
            fingerprint(None, [])
        return
    proc, ranges = matches[0]
    fingerprint(proc, ranges)
    before = ticks(proc)
    start = time.monotonic()
    time.sleep(1)
    after = ticks(proc)
    elapsed = (time.monotonic() - start) * os.sysconf('SC_CLK_TCK')
    busy = []
    for tid in before.keys() & after.keys():
        user, kernel, faults = (b-a for a, b in zip(before[tid], after[tid]))
        busy.append((user + kernel, tid, user, kernel, faults))
    print('PID', proc.name, '· threads', len(after))
    for _, tid, user, kernel, faults in sorted(busy, reverse=True)[:3]:
        print(f'TID {tid} · utilisateur {100*user/elapsed:.1f}% · noyau {100*kernel/elapsed:.1f}% · défauts majeurs {faults}')
    if not busy or max(busy)[0] < elapsed * .5:
        print('Aucun thread au-dessus de 50 % sur une seconde.')
        return
    tid = max(busy)[1]
    for index in (1, 2):
        counts = sample(proc, tid)
        print(f'CPU {index} ({sum(counts.values())})', *counts.most_common(5), flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(f'BOIII · {error}')
