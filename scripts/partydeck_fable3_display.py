"""Private Fable III Patch 2 camera and HUD resources, built from the installed game."""
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zlib

from partydeck_borderlands2 import child

FOV = (0, *range(45, 101, 5))
TEXT_SCALE = (100, 110, 125, 140, 150)
# Index fingerprint, record position and SHA-256 of the unpacked target block.
# The camera defaults are in the first block of StringAndCageCamera.lua.
BANKS = {
    'gamescripts': ('97904d195e26ffc7ba3c67cad519d73cc545a06cfb35f5bd77089f9bab7b0f34',
                    7160, '029b419f5fb9438cf82d129c3a7b35cfaf1baccbd394b18df22f94db16a7e627'),
    'gamescripts_r': ('cbbe5efdfd0ec9ff20af530e020691439c93fc4a5240e88b27416314d9eb9b75',
                      7160, '20a1d698742e0bd5beddf5f0bdda5d80703bfb67ff50d80aa0b8312dc5b3664a'),
    'guiscripts': ('df9f45c70ce9ea642d946e52d27cd26fc203202f215899526f590e035e295d7a',
                   1044, 'f2fa99ebb3075be85420b4178ff6b3f5e9a5b56985b8d6bdaf90c021af449450'),
}


# Interior/exterior exploration and ordinary combat (controller and mouse).
# Special cameras such as hand-holding, vaulting and boss encounters retain
# their native profiles during scripted transitions.
GAMEPLAY_FOV_WRITES = (271, 286, 434, 449, 464, 479)


def gameplay_camera(original, value):
    # The two verified Patch 2 builds share the same root instructions and
    # constants. The shared 65-degree literal also drives ten other profiles.
    root = struct.pack('<3I', 942, 0x0c000100, 0x10010200)
    if value not in FOV[1:] or original.count(root) != 1:
        raise ValueError('SACCamera root')
    code = original.index(root) + 4
    pool = code + 942 * 4
    updated = bytearray(original)
    # Use existing literal slots whenever possible (100 degrees is K77).
    slot = {45: 151, 50: 14, 65: 160, 75: 190, 90: 193, 95: 213, 100: 77}.get(value)
    if slot is None:
        # SETFIELD can only address K0..K255. Move the class-name string K3
        # to K326. Its sole consumer is a LOADK with a full-width index.
        def string_record(name):
            return b'\x04' + struct.pack('<I', len(name) + 1) + name + b'\0'

        class_name = string_record(b'StringAndCageCamera')
        last = string_record(b'EnableMouseControl')
        if (struct.unpack_from('<I', original, pool)[0] != 326
                or struct.unpack_from('<I', original, code + 8)[0] != 0x32000302):
            raise ValueError('SACCamera constants')
        start = original.index(class_name, pool + 4)
        end = original.index(last, start) + len(last)
        updated[end:end] = class_name
        updated[start:start + len(class_name)] = b'\x03' + struct.pack('<f', value)
        struct.pack_into('<I', updated, pool, 327)
        struct.pack_into('<I', updated, code + 8, 0x32000002 | (326 << 8))
        slot = 3

    for instruction in GAMEPLAY_FOV_WRITES:
        offset = code + 4 * instruction
        if struct.unpack_from('<I', original, offset)[0] != 0x1f2da001:
            raise ValueError('SACCamera gameplay FOV')
        struct.pack_into('<I', updated, offset, 0x1f2d0001 | (slot << 8))
    return updated


def camera_page(updated, capacity):
    encoder = zlib.compressobj(9, memLevel=9)
    page = encoder.compress(updated) + encoder.flush(zlib.Z_SYNC_FLUSH)
    spare = capacity - len(page)
    # Complete, byte-aligned deflate blocks with no output. The six-byte form
    # adds a fixed-Huffman end-of-block before the empty stored block.
    sixes = spare % 5
    if spare < 6 * sixes:
        raise ValueError('SACCamera compressed page size')
    return (page + b'\x02\x00\x00\x00\xff\xff' * sixes
            + b'\x00\x00\x00\xff\xff' * ((spare - 6 * sixes) // 5))


def scale_fonts(original, value):
    # The fifth line of each TEXT record is its point size.
    pattern = rb'(?m)^(TEXT\r\n\d+\r\n[^\r\n]*\r\n[01]\r\n)(\d+)(?=\r\n)'
    result, count = re.subn(pattern, lambda m: m[1] + str((int(m[2])*value+50)//100).encode(), original)
    if count != 105 or value not in TEXT_SCALE:
        raise ValueError('hud.fac')
    return result


def patched_bank(name, header, data, value):
    fingerprint, record, block_hash = BANKS[name]
    if hashlib.sha256(header).hexdigest() != fingerprint:
        raise ValueError(name + '.bnk')
    # One streaming zlib context spans the framed 64 KiB index pages.
    decoder = zlib.decompressobj()
    index = bytearray()
    position = 9
    while position < len(header):
        size, length = struct.unpack_from('>2I', header, position)
        position += 8
        page = decoder.decompress(header[position:position+size])
        if len(page) != length:
            raise ValueError(name + '.bnk')
        index.extend(page)
        position += size

    offset, length, packed, blocks = struct.unpack_from('>4I', index, record+4)
    if not blocks or offset + packed > len(data):
        raise ValueError(name + '.bnk.dat')
    camera = name != 'guiscripts'
    start = offset if camera else offset + (blocks-1)*32768
    end = offset + min(32768, packed) if camera else offset + packed
    original = zlib.decompressobj().decompress(data[start:end], 131073)
    if hashlib.sha256(original).hexdigest() != block_hash:
        raise ValueError(name + '.bnk.dat')
    if camera:
        if value == 65:
            return header, data
        updated = gameplay_camera(original, value)
        page = camera_page(updated, end - start)
        result = data[:start] + page + data[end:]
        growth = len(updated) - len(original)
        if not growth:
            return header, result
        # The compressed slots and subsequent pages stay at their old offsets.
        struct.pack_into('>I', index, record+8, length + growth)
        struct.pack_into('>I', index, record+20, len(updated))
    else:
        updated = scale_fonts(original, value)
        compressor = zlib.compressobj(9)
        chunk = compressor.compress(updated) + compressor.flush(zlib.Z_SYNC_FLUSH)
        if len(chunk) > 32768:
            raise ValueError(name + ' (32 KiB)')
        # Append a replacement entry; every other entry retains its original offset.
        new_offset = (len(data)+15) & ~15
        replacement = data[offset:start] + chunk
        struct.pack_into('>3I', index, record+4, new_offset, length+len(updated)-len(original), len(replacement))
        struct.pack_into('>I', index, record+20+4*(blocks-1), len(updated))
        result = data.ljust(new_offset, b'\0') + replacement
    rebuilt = bytearray(header[:9])
    encoder = zlib.compressobj(9)
    for position in range(0, len(index), 65536):
        page = index[position:position+65536]
        packed_page = encoder.compress(page) + encoder.flush(zlib.Z_FULL_FLUSH)
        rebuilt.extend(struct.pack('>2I', len(packed_page), len(page)) + packed_page)
    struct.pack_into('>I', rebuilt, 0, len(rebuilt))
    return bytes(rebuilt), result


def mount_display(directory, fov, text_scale):
    selected = {}
    if fov not in (0, 65):
        selected.update(gamescripts=fov, gamescripts_r=fov)
    if text_scale != 100:
        selected['guiscripts'] = text_scale
    if not selected:
        return
    root = child(directory, 'data')
    mounts = []
    with tempfile.TemporaryDirectory(prefix='fable-display-') as tmp:
        for name, value in selected.items():
            paths = [child(root, name + extension) for extension in ('.bnk', '.bnk.dat')]
            for path, limit in zip(paths, (65536, 8*1024**2)):
                if not path.is_file() or path.is_symlink() or path.stat().st_size > limit:
                    raise ValueError(path.name)
            header = paths[0].read_bytes()
            contents = patched_bank(name, header, paths[1].read_bytes(), value)
            for path, blob in zip(paths, contents):
                if path == paths[0] and blob == header:
                    continue
                source = Path(tmp) / path.name
                source.write_bytes(blob)
                mounts.append((source, path))
        mounted = []
        try:
            for source, target in mounts:
                subprocess.run(['mount', '--bind', str(source), str(target)], check=True)
                mounted.append(target)
        except (OSError, subprocess.SubprocessError):
            for target in reversed(mounted):
                subprocess.run(['umount', '--', str(target)], check=True)
            raise
