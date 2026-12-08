"""Private Fable III Patch 2 camera and HUD resources, built from the installed game."""
import hashlib
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import zlib

from partydeck_borderlands2 import child
from partydeck_i18n import tr

FOV = (0, *range(45, 101, 5))
TEXT_SCALE = (100, 110, 125, 140, 150)
# Index and decompressed resource fingerprints for the two Patch 2 builds.
BANKS = {
    'gamescripts': '97904d195e26ffc7ba3c67cad519d73cc545a06cfb35f5bd77089f9bab7b0f34',
    'gamescripts_r': 'cbbe5efdfd0ec9ff20af530e020691439c93fc4a5240e88b27416314d9eb9b75',
    'guiscripts': 'df9f45c70ce9ea642d946e52d27cd26fc203202f215899526f590e035e295d7a',
}
# The camera base handles gameplay, first person and directed cameras. The
# debug setter and the Aurora sequence also call Camera.SetFOV directly.
CAMERA_ENTRIES = {
    'gamescripts': (
        ('base', 6680, '6c56254bb4369fb28b404018bd6ec89ae2495c6e79a269a3ed2a7c422fed6a7f'),
        ('debug', 4256, 'f7bc666cc7194720afa37acd07a3d84c129af71334e160f0bb2f825b8bf52b5e'),
        ('aurora', 15300, 'b9ad8dfc36cf0be8b04e9758091592d6d99008010e15b08cba6577767b16859c'),
    ),
    'gamescripts_r': (
        ('base', 6680, '0f0a4f2ebdb5aaa2d39f0d413fce1dce695b07d29060f9635d50f944cd65d5dc'),
        ('debug', 4256, 'b6dbf2a09d9a1f53c070a99f4350c4f539e1b9f1b7f43f486b79e2854f95d981'),
        ('aurora', 14472, '70ea59c0f81960de7b1f3feb4b305158ce2854b41238b3fbc485c4cdc115949f'),
    ),
}
HUD_FONTS = ('fonts', 1044, 'f2fa99ebb3075be85420b4178ff6b3f5e9a5b56985b8d6bdaf90c021af449450')
# Gameface ships authored transforms (BGF) and their compiled scene (BSG).
# A fingerprint covers the complete first page containing each transform.
PORTRAIT_TARGETS = (
    ('hud.bgf', 992, 'fa15a8db62e1b1c73efea093381678d9f82da83a82bc212af4aa821ee1ebdd4c'),
    ('hud.bsg', 1020, '2c960e533244df0e5021c99d8e426a940f7fa3e934ab5db4d7070fc172458d53'),
)
PORTRAIT_OPTIONS = (
    ('options.bgf', 1964, '7399c831ec106f275c29a7336efe0259dd71ce7c47bd5bcf5f33abaaf6e20e7b'),
    ('options.bsg', 1996, '666dcb3cf97164f55dfbf0fa810c4623e085e314d80efa0ce4b1892ad8359a48'),
    ('options.fac', 2020, 'ec7854a41f735b67db1e55d466c82c5cde78e8176a83c0f29a17be6ad1904c2a'),
)
PORTRAIT_TRANSFORMS = {
    # Y of the two inactive target markers (hero and henchman).
    'hud.bgf': ((0x12013, -418.), (0x136ae, -417.)),
    'hud.bsg': ((0x4480, -418.), (0x4d20, -417.)),
    # Local X/Y scale of Scene.Layer.Options.
    'options.bgf': ((0xfe1e, 1.), (0xfe26, 1.)),
    'options.bsg': ((0x1d4, 1.), (0x1d8, 1.)),
}
# Patch 2's Gameface render engine reads this vertical lens angle (degrees)
# from .rdata. Its projection multiplies tan(angle / 2) by the viewport
# aspect for the horizontal extent. The world camera has a separate lens.
GAME_HASH = 'aac98798e77ca32282d663af54fc185c3b5256b5317ed8568d7f12a0ef42da42'
GUI_LENS_OFFSET = 0x1729e34
GUI_LENS = 10.2
# The GUI text primitive positions each run with the projection above, then
# sizes and advances its glyphs in pixels using viewport_height / 720.
# Other renderers use the same 1/720 constant. Give only this operand its
# own aligned float at the end of .rdata, keeping its existing PE relocation.
RDATA_SIZE_OFFSET = 0x290
RDATA_SIZE = 0x1ad8d2
GLYPH_SCALE_OFFSET = 0x1880ad4
GLYPH_SCALE_ADDRESS = 0x1c828d4
GLYPH_OPERAND_OFFSET = 0x15890b6
# Inline keyboard captions (RETURN, ESC, etc.) have two separate measurements:
# the three-piece frame, then the centred caption. Both read the point size
# from the same Gameface text style. This Patch 2-only arithmetic routine
# fits in alignment padding following a return within the original .text.
KEYCAP_POINT_SIZE = bytes.fromhex('f3 0f 2a 86 b4 00 00 00')  # cvtsi2ss xmm0,[esi+0xb4]
KEYCAP_SIZE_SITES = (0xfa80db, 0xfa852c)
KEYCAP_SIZE_ROUTINE = 0xf5b3c5
# Cap width is also used as vertical padding. The float below is referenced
# by an existing, relocatable absolute operand. The other widths are immediates.
KEYCAP_MARGIN_OPERAND = 0xfa8184
KEYCAP_MARGIN_BYTES = ((0xfa811d, 6), (0xfa8131, 12), (0xfa825a, 12), (0xfa83c5, 12))
# The startup playlist contains microsoft_logo.bik and lionhead_logo.bik.
# Falling through the play-next test takes its normal end-of-list path.
STARTUP_PLAY_NEXT_OFFSET = 0x31e4d0

# Per function: code start (debug, release), constant count and end offsets
# relative to code, followed by (instruction number, stock instruction).
CAMERA_FUNCTIONS = {
    'base': (
        # Override the angle passed to the renderer. The camera controller
        # still stores the game's current/desired values through world changes.
        ((12247, 6621), 568, 1413, ((111, 0x00001e03),)),  # FrameUpdate
        ((15177, 8457), 368, 1001, ((61, 0x00001603),)),  # PureFrameUpdate
    ),
    'debug': (((15907, 8688), 44, 127, ((8, 0x0e000003),)),),
    'aurora': (((65335, 40840), 1408, 2311, ((251, 0x0e020004),)),),
}


def camera_fov(original, kind, value, release):
    if value not in FOV[1:]:
        raise ValueError('Fable III FOV')
    updated = bytearray(original)
    # Insert from the last function backwards to retain the original offsets.
    for starts, count_at, end_at, writes in reversed(CAMERA_FUNCTIONS[kind]):
        code = starts[int(release)]
        slot, = struct.unpack_from('<I', original, code + count_at)
        if slot >= 256:
            raise ValueError('Fable III camera constant')
        for instruction, stock in writes:
            offset = code + 4 * instruction
            if struct.unpack_from('<I', original, offset)[0] != stock:
                raise ValueError('Fable III camera instruction')
            # LOADK in the existing FOV argument register.
            word = 0x32000000 | (slot << 8) | (stock & 255)
            struct.pack_into('<I', updated, offset, word)
        struct.pack_into('<I', updated, code + count_at, slot + 1)
        updated[code + end_at:code + end_at] = struct.pack('<Bf', 3, value)
    return bytes(updated)


def portrait_scale(width, height, vertical_split):
    if vertical_split and 0 < width < height:
        # Fit a 1280x720 Gameface presentation with a small lateral margin.
        return 0.96 * width / height * 720 / 1280
    return 1.0


def replace_image_bytes(image, offset, stock, replacement):
    image.seek(offset)
    if image.read(len(stock)) != stock:
        raise ValueError(f'Fable III Patch 2 (0x{offset:x})')
    image.seek(offset)
    image.write(replacement)


def scale_keycaps(image, scale):
    # Return the style's original point size multiplied by the portrait
    # factor. Preserve general registers and flags in both measurement paths.
    routine = (KEYCAP_POINT_SIZE + b'\x68' + struct.pack('<f', scale)
               + bytes.fromhex('f3 0f 59 04 24 8d 64 24 04 c3'))  # mulss xmm0,[esp]; lea esp,[esp+4]; ret
    replace_image_bytes(image, KEYCAP_SIZE_ROUTINE, b'\xcc' * len(routine), routine)
    for position in KEYCAP_SIZE_SITES:
        relative = KEYCAP_SIZE_ROUTINE - (position + 5)
        replace_image_bytes(image, position, KEYCAP_POINT_SIZE,
                            b'\xe8' + struct.pack('<i', relative) + b'\x90' * 3)
    margin = max(1, round(12 * scale))
    replace_image_bytes(image, GLYPH_SCALE_OFFSET + 4, bytes(4), struct.pack('<f', margin))
    replace_image_bytes(image, KEYCAP_MARGIN_OPERAND, struct.pack('<I', 0x1b683dc),
                        struct.pack('<I', GLYPH_SCALE_ADDRESS + 4))
    for position, stock in KEYCAP_MARGIN_BYTES:
        replace_image_bytes(image, position, bytes([stock]), bytes([max(1, round(stock * scale))]))


def mount_game_image(directory, player, scale, skip_intro):
    if scale == 1 and not skip_intro:
        return
    if not 0 < scale <= 1:
        raise ValueError('Gameface scale')
    game = child(directory, 'Fable3.exe')
    if game.is_symlink() or not game.is_file() or game.stat().st_size > 32 * 1024**2:
        raise ValueError(game.name)
    # Put the image on the player's executable filesystem. Once the mount is
    # established it holds the file until the private launch namespace exits.
    with tempfile.TemporaryDirectory(prefix='fable-image-', dir=player) as tmp:
        staged = Path(tmp) / game.name
        with game.open('rb') as original, staged.open('w+b') as image:
            shutil.copyfileobj(original, image)
            image.seek(0)
            if hashlib.file_digest(image, 'sha256').hexdigest() != GAME_HASH:
                raise ValueError(game.name + ' (Patch 2)')
            if scale != 1:
                angle = 2 * math.atan(math.tan(math.radians(GUI_LENS / 2)) / scale)
                replace_image_bytes(image, GUI_LENS_OFFSET, struct.pack('<f', GUI_LENS),
                                    struct.pack('<f', math.degrees(angle)))
                aligned_end = (RDATA_SIZE + 3) // 4 * 4
                replace_image_bytes(image, RDATA_SIZE_OFFSET, struct.pack('<I', RDATA_SIZE),
                                    struct.pack('<I', aligned_end + 8))
                replace_image_bytes(image, GLYPH_SCALE_OFFSET, bytes(4), struct.pack('<f', scale / 720))
                replace_image_bytes(image, GLYPH_OPERAND_OFFSET, struct.pack('<I', 0x1bf97dc),
                                    struct.pack('<I', GLYPH_SCALE_ADDRESS))
                scale_keycaps(image, scale)
            if skip_intro:
                replace_image_bytes(image, STARTUP_PLAY_NEXT_OFFSET, b'\x72\x05', b'\x90\x90')
        staged.chmod(0o555)
        subprocess.run(['mount', '--bind', str(staged), str(game)], check=True)
    if scale != 1:
        print(f'Fable III {player.name.upper()} · Gameface · {scale:.0%}', flush=True)


def scale_fonts(original, value, expected=105):
    # The fifth line of each TEXT record is its point size.
    pattern = rb'(?m)^(TEXT\r\n\d+\r\n[^\r\n]*\r\n[01]\r\n)(\d+)(?=\r\n)'
    result, count = re.subn(pattern, lambda m: m[1] + str((int(m[2])*value+50)//100).encode(), original)
    if count != expected:
        raise ValueError('Gameface TEXT')
    return result


def portrait_scene(original, kind, menu_scale):
    updated = bytearray(original)
    for position, stock in PORTRAIT_TRANSFORMS[kind]:
        if struct.unpack_from('>f', original, position)[0] != stock:
            raise ValueError(kind)
        value = -8192.0 if kind.startswith('hud.') else menu_scale / 100
        struct.pack_into('>f', updated, position, value)
    return updated


def patched_bank(name, header, data, value, menu_scale=0):
    if hashlib.sha256(header).hexdigest() != BANKS[name]:
        raise ValueError(name + '.bnk')
    if name == 'guiscripts':
        if value not in TEXT_SCALE or menu_scale not in (0, 100, 120):
            raise ValueError('Gameface scale')
        entries = [HUD_FONTS] if value != 100 else []
        if menu_scale:
            entries.extend(PORTRAIT_TARGETS)
        if menu_scale > 100:
            entries.extend(PORTRAIT_OPTIONS)
    else:
        entries = CAMERA_ENTRIES[name] if value else ()
    if not entries:
        return header, data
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

    result = bytearray(data)
    for kind, record, digest in entries:
        offset, length, packed, blocks, page_length = struct.unpack_from('>5I', index, record+4)
        if not (blocks and (blocks - 1)*32768 < packed <= blocks*32768
                and offset + packed <= len(data) and 0 < page_length <= length):
            raise ValueError(name + '.bnk.dat')
        first = data[offset:offset + min(packed, 32768)]
        original = zlib.decompressobj().decompress(first, page_length+1)
        if len(original) != page_length or hashlib.sha256(original).hexdigest() != digest:
            raise ValueError(name + '.bnk.dat')
        if kind == 'fonts':
            updated = scale_fonts(original, value)
        elif kind == 'options.fac':
            updated = scale_fonts(original, menu_scale, expected=245)
        elif kind in PORTRAIT_TRANSFORMS:
            updated = portrait_scene(original, kind, menu_scale)
        else:
            updated = camera_fov(original, kind, value, name == 'gamescripts_r')
        compressor = zlib.compressobj(9)
        chunk = compressor.compress(updated) + compressor.flush(zlib.Z_SYNC_FLUSH)
        if len(chunk) > 32768:
            raise ValueError(name + ' (32 KiB)')
        if blocks > 1:
            # Keep the original continuation pages at their fixed boundaries.
            # Empty DEFLATE blocks fill the remainder of the first sync flush.
            spare = 32768 - len(chunk)
            sixes = spare % 5
            if len(updated) != page_length or spare < 6*sixes:
                raise ValueError(name + ' (32 KiB)')
            chunk += bytes.fromhex('02000000ffff') * sixes
            chunk += bytes.fromhex('000000ffff') * ((spare - 6*sixes) // 5)
            result[offset:offset+32768] = chunk
            continue
        # Append each complete replacement with its actual compressed length.
        # All unrelated assets retain their disk offsets.
        result.extend(bytes(-len(result) % 16))
        struct.pack_into('>5I', index, record+4, len(result), len(updated), len(chunk), 1, len(updated))
        result.extend(chunk)
    rebuilt = bytearray(header[:9])
    encoder = zlib.compressobj(9)
    for position in range(0, len(index), 65536):
        page = index[position:position+65536]
        packed_page = encoder.compress(page) + encoder.flush(zlib.Z_FULL_FLUSH)
        rebuilt.extend(struct.pack('>2I', len(packed_page), len(page)) + packed_page)
    struct.pack_into('>I', rebuilt, 0, len(rebuilt))
    return bytes(rebuilt), bytes(result)


def mount_display(directory, fov, text_scale, menu_scale=0):
    # Keep both camera builds in one transaction. An unavailable camera bank
    # must not disable custom fonts, or vice versa.
    groups = []
    if fov:
        groups.append({'gamescripts': fov, 'gamescripts_r': fov})
    if text_scale != 100 or menu_scale:
        groups.append({'guiscripts': text_scale})
    for banks in groups:
        try:
            mount_banks(directory, banks, menu_scale)
        except (OSError, ValueError, subprocess.SubprocessError, zlib.error) as error:
            print(tr('Fable III : archive {p0} ignorée ({p1}).',
                     p0=', '.join(banks), p1=error), flush=True)


def mount_banks(directory, selected, menu_scale=0):
    root = child(directory, 'data')
    mounts = []
    with tempfile.TemporaryDirectory(prefix='fable-display-') as tmp:
        for name, value in selected.items():
            paths = [child(root, name + extension) for extension in ('.bnk', '.bnk.dat')]
            for path, limit in zip(paths, (65536, 8*1024**2)):
                if not path.is_file() or path.is_symlink() or path.stat().st_size > limit:
                    raise ValueError(path.name)
            header = paths[0].read_bytes()
            contents = patched_bank(name, header, paths[1].read_bytes(), value, menu_scale)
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
