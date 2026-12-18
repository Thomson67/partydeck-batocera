"""Preserve asynchronous connections to the Element TD 2 LAN host on GE-Proton 10-25."""
from hashlib import sha256
import mmap
import os
from pathlib import Path
import shutil
import struct

from partydeck_borderlands2 import child
from partydeck_managed_mods import activate, private_directory

PLUGIN = Path(__file__).resolve().parent/'plugins/ElementTD2'
MODULE_HASH = '58f24830a6d5571aeb2ee3bcd988b25e7f2fbee81a33c9a5955704635a97c2bf'
EXPORT_HASH = 'c564d29a0dbdc959f05fca6f2e2e92a45c16558abec3dbb182cf88afc0ff13f4'
RUNNER = 'GE-Proton-10-25'
WINSOCK = b'ws2_32.dll'
MODULE = b'td2lan.dll'


def bundled(name, digest):
    path = PLUGIN/name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024**2:
        raise ValueError(f'invalid {name}')
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f'unexpected {name} checksum')
    return data


def winsock_import(data, definitions):
    """Check all Winsock names/ordinals before redirecting the one DLL name."""
    names, ordinals = set(), {}
    for line in definitions.decode('ascii').splitlines():
        if '=' in line:
            name = line.split('=', 1)[0]
            names.add(name)
            if ' @' in line:
                ordinals[int(line.split(' @')[1])] = name

    def u16(i):
        return struct.unpack_from('<H', data, i)[0]

    def u32(i):
        return struct.unpack_from('<I', data, i)[0]

    pe = u32(60)
    if (data[:2] != b'MZ' or data[pe:pe+4] != b'PE\0\0' or u16(pe+4) != 0x8664
            or u16(pe+24) != 0x20b or not u16(pe+22) & 0x2000
            or not 1 <= u16(pe+6) <= 96 or u16(pe+20) < 128 or u32(pe+24+108) < 2):
        raise ValueError('expected an x64 GameAssembly DLL')
    sections = pe + 24 + u16(pe+20)
    end = sections + 40 * u16(pe+6)

    def position(rva, size):
        for i in range(sections, end, 40):
            relative = rva - u32(i+12)
            if 0 <= relative and relative + size <= u32(i+16):
                offset = u32(i+20) + relative
                if end <= offset and offset + size <= len(data):
                    return offset
        raise ValueError('invalid GameAssembly import offset')

    def name_at(rva):
        start = position(rva, 1)
        stop = data.find(b'\0', start, start + 192)
        if stop < 0 or position(rva, stop-start+1) != start:
            raise ValueError('invalid GameAssembly import name')
        return data[start:stop]

    base = pe + 24 + 120
    start, size = u32(base), u32(base+4)
    if not start or not 20 <= size <= 1024**2:
        raise ValueError('missing GameAssembly import table')
    found = None
    for i in range(min(512, size // 20)):
        desc = position(start + 20*i, 20)
        table, stamp, _, library, iat = struct.unpack_from('<IIIII', data, desc)
        if not library:
            break
        if name_at(library).lower() != WINSOCK:
            continue
        if found is not None or stamp or not iat:
            raise ValueError('ambiguous or bound Winsock import')
        imports = set()
        for index in range(512):
            offset = position((table or iat) + 8*index, 8)
            token = struct.unpack_from('<Q', data, offset)[0]
            if not token:
                break
            if token >> 63:
                name = ordinals.get(token & 65535)
            else:
                name = name_at(token + 2).decode('ascii')
            if name not in names:
                raise ValueError('unsupported Winsock import')
            imports.add(name)
        else:
            raise ValueError('unterminated Winsock import list')
        if not {'connect', 'WSAGetLastError'} <= imports:
            raise ValueError('unexpected GameAssembly socket functions')
        found = position(library, len(WINSOCK)+1), len(imports)
    else:
        raise ValueError('unterminated GameAssembly imports')
    if found is None:
        raise ValueError('missing Winsock import')
    return found


def prepare_host_connection(player, directory, wine):
    # Use the runner Batocera actually selected, including per-game overrides.
    runner = Path(wine)
    players = os.environ.get('PARTYDECK_SESSION_PLAYERS')
    if (players not in ('2', '3', '4', '5', '6', '7', '8')
            or player.name not in {f'j{i}' for i in range(1, int(players)+1)}
            or os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player)
            or os.environ.get('PARTYDECK_PRIVATE_LAN_IP') != f'192.168.247.1{player.name[1]}'
            or not runner.is_absolute() or not any(runner.match(f'{RUNNER}/{suffix}') for suffix in
                ('bin/wine', 'bin/wine64', 'lib/wine/i386-unix/wine', 'lib/wine/x86_64-unix/wine64'))):
        return
    assembly = child(directory, 'GameAssembly.dll')
    unity = child(directory, 'UnityPlayer.dll')
    existing = child(directory, MODULE.decode())
    if (not unity.is_file() or unity.is_symlink() or not assembly.is_file()
            or assembly.is_symlink() or existing.exists() or existing.is_symlink()
            or not 4096 <= assembly.stat().st_size <= 1024**3):
        raise ValueError('unrecognized game layout or local td2lan.dll already present')

    module = bundled('td2lan.dll', MODULE_HASH)
    definitions = bundled('td2lan.def', EXPORT_HASH)
    # The original assembly stays read-only even with a writable .wine ROM.
    # Publish both files together in this player's namespace after validation.
    with assembly.open('rb') as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
        offset, count = winsock_import(data, definitions)
        view = private_directory(player, 'element-td2-host', directory, {assembly.name},
                                 size_mb=len(data) // (1024**2) + 32)
        with (view/assembly.name).open('xb') as copy:
            shutil.copyfileobj(source, copy, length=1024**2)
            if copy.tell() != len(data):
                raise ValueError('incomplete GameAssembly copy')
            copy.seek(offset)
            copy.write(MODULE)
        with (view/MODULE.decode()).open('xb') as target:
            target.write(module)
    activate(view, directory)
    print(f'PartyDeck Element TD 2 {player.name.upper()}: {RUNNER} LAN 8080 ready ({count} Winsock imports)', flush=True)
