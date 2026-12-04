"""Scale the stock Enhanced gameplay HUD and anchor it inside each player viewport.

The cooked UE3 package is supplied by the player's game. Only the Scaleform
movie's stage and placement matrices change. No game assets are shipped.
"""
import ctypes
import hashlib
import struct
import subprocess

from partydeck_borderlands2 import child, safe_path, write_bytes
from partydeck_i18n import tr

STOCK_SHA256 = '07db64f4853cd8d38f9de04cc46e0c95976156983da52002ca26f42bc66e6cb7'
# Layout of the verified uncompressed package. The HUD export contains an
# inline RawData byte array followed by ordinary properties, no bulk offsets.
HUD_EXPORT = 4783
WILLOW_SHA256 = '726f2f78c77fd52f5b3f560d1b2ec6f611a6dfe5bd838c719732118ab6e553bc'
WILLOW_HUD_ENTRY = 3890506  # export table entry for GfxHUD.FlashMovie.HUD
RAWDATA = 32
STAGE_WIDTH, STAGE_HEIGHT = 1280 * 20, 720 * 20  # Flash twips
TOP = set('map quest echo training coop1 coop2 coop3 dying2 dying3 dying4'.split())
LEFT = set('coop1 coop2 coop3 dying2 dying3 dying4 health shield health_icon character '
           'bleedout training chat'.split())
RIGHT = set('map quest echo bullets bullet_icon bullet_c instinct instinctbar protean goldenKey '
            'outerequip slotmachine'.split())
BOTTOM = set('health shield health_icon character bleedout bearing level comm lvdisp xpbar '
             'bullets bullet_icon bullet_c instinct instinctbar protean goldenKey'.split())

# The two stock single-player timelines place the health icon 81 and 112
# logical pixels from the left. Align their edge groups before adjusting the bars.
PORTRAIT_EDGE_SHIFT = {933: 50 * 20, 949: 82 * 20}
HEALTH_GROUP = {'health', 'shield', 'health_icon', 'character', 'bleedout'}
AMMO_GROUP = {'bullets', 'bullet_icon', 'bullet_c'}
BAR_EXTRA_SHIFT = 16 * 20  # 16 logical pixels outward, independently of the minimap.


def signed_fields(values):
    width = max(v.bit_length() + 1 for v in values)
    mask = (1 << width) - 1
    return f'{width:05b}' + ''.join(format(v & mask, f'0{width}b') for v in values)


def pack_bits(bits):
    bits += '0' * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, 'big')


def signed(bits):
    return int(bits, 2) - (1 << len(bits) if bits[0] == '1' else 0)


def move_placement(code, data, dx, dy, root, edge_shift=0):
    # PlaceObject2 / PlaceObject3. Preserve scale, rotation, colour and effects.
    flags = data[0]
    if not flags & 4:
        return data
    start = 4 if code == 70 else 3
    if code == 70 and (data[1] & 8 or data[1] & 16 and flags & 2):
        start = data.index(0, start) + 1  # optional class name before CharacterId
    if flags & 2:
        start += 2
    bits = ''.join(f'{v:08b}' for v in data[start:start + 32])
    pos = 0
    for _ in range(2):  # optional scale and skew pairs
        present = bits[pos] == '1'
        pos += 1
        if present:
            pos += 5 + 2 * int(bits[pos:pos + 5], 2)
    prefix = bits[:pos]
    width = int(bits[pos:pos + 5], 2)
    pos += 5
    x = signed(bits[pos:pos + width]) if width else 0
    y = signed(bits[pos + width:pos + 2 * width]) if width else 0
    end = start + (pos + 2 * width + 7) // 8
    if not root:
        if not flags & 32:  # no instance name
            return data
        name_pos = end
        if flags & 8:  # CXFORMWITHALPHA
            header = data[name_pos]
            count = ((header >> 7) + ((header >> 6) & 1)) * 4
            name_pos += (6 + count * ((header >> 2) & 15) + 7) // 8
        if flags & 16:
            name_pos += 2
        name = data[name_pos:data.index(0, name_pos)].decode('ascii')
        check = name.startswith('check')
        grenade = name.startswith('grenade')
        if name in LEFT:
            dx = -dx
        elif name not in RIGHT and not (check or grenade):
            dx = 0
        if edge_shift:
            if name in HEALTH_GROUP:
                dx -= edge_shift + BAR_EXTRA_SHIFT
            elif name in AMMO_GROUP or grenade:
                dx += edge_shift + BAR_EXTRA_SHIFT
            elif name in ('coop1', 'coop2', 'coop3', 'dying2', 'dying3', 'dying4'):
                dx -= edge_shift
            elif name in ('map', 'quest') or check:
                dx += edge_shift
        if name in TOP or check:
            dy = -dy
        elif name not in BOTTOM and not grenade:
            dy = 0
    if not (dx or dy):
        return data
    matrix = pack_bits(prefix + signed_fields((x + dx, y + dy)))
    return data[:start] + matrix + data[end:]


def tags(data):
    pos = 0
    while pos < len(data):
        code, size = divmod(struct.unpack_from('<H', data, pos)[0], 64)
        pos += 2
        long_header = size == 63
        if long_header:
            size = struct.unpack_from('<I', data, pos)[0]
            pos += 4
        yield code, data[pos:pos + size], long_header
        pos += size


def pack_tag(code, data, long_header):
    size = len(data)
    if long_header or size >= 63:
        return struct.pack('<HI', (code << 6) | 63, size) + data
    return struct.pack('<H', (code << 6) | size) + data


def gameplay_movie(movie, width, height, scale):
    # Scaleform ShowAll fits this logical stage uniformly. A smaller stage
    # enlarges text and icons together, keeping their original proportions.
    base_height = STAGE_WIDTH * height / width if width < height else STAGE_HEIGHT
    logical_width = round(STAGE_WIDTH * 100 / scale)
    logical_height = round(base_height * 100 / scale)
    dx = (logical_width - STAGE_WIDTH) // 2
    dy = (logical_height - STAGE_HEIGHT) // 2
    stage = pack_bits(signed_fields((0, logical_width, 0, logical_height)))
    old_stage_size = (5 + 4 * (movie[8] >> 3) + 7) // 8
    frame_info = 8 + old_stage_size
    output = bytearray(movie[:8] + stage + movie[frame_info:frame_info + 4])
    for code, data, long_header in tags(movie[frame_info + 4:]):
        if code in (26, 70):  # center the original timeline in the new stage
            data = move_placement(code, data, dx, dy, root=True)
        elif code == 39 and struct.unpack_from('<H', data)[0] in (933, 949, 999, 1000):
            # Single-local-player normal, 4:3 and alternate HUD timelines;
            # each PartyDeck instance has one local player, including guests.
            layout = struct.unpack_from('<H', data)[0]
            edge_shift = PORTRAIT_EDGE_SHIFT.get(layout, 0) if width < height else 0
            contents = bytearray(data[:4])
            for kind, body, long_child in tags(data[4:]):
                if kind in (26, 70):
                    body = move_placement(kind, body, dx, dy, root=False, edge_shift=edge_shift)
                contents.extend(pack_tag(kind, body, long_child))
            data = contents
        # These ordinary SWF records allow short headers for <63 bytes.
        # Reclaim their redundant long headers so the movie fits its original
        # cooked export at every supported tile size, even with wider matrices.
        output.extend(pack_tag(code, data, long_header and code not in (26, 43, 56)))
    struct.pack_into('<I', output, 4, len(output))
    return output


def resize_export(export, width, height, scale):
    length = struct.unpack_from('<I', export, RAWDATA - 4)[0]
    movie = gameplay_movie(export[RAWDATA:RAWDATA + length], width, height, scale)
    updated = bytearray(export[:RAWDATA] + movie + export[RAWDATA + length:])
    struct.pack_into('<I', updated, 20, len(movie) + 4)  # ArrayProperty byte size
    struct.pack_into('<I', updated, 28, len(movie))  # array element count
    if len(updated) > len(export):
        raise ValueError('GfxHUD.FlashMovie.HUD')
    return updated


def gameplay_package(stock, width, height, scale):
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
        return None
    size, start = struct.unpack_from('<II', stock, HUD_EXPORT + 32)
    updated = resize_export(stock[start:start + size], width, height, scale)
    package = bytearray(stock)
    struct.pack_into('<I', package, HUD_EXPORT + 32, len(updated))
    package[start:start + len(updated)] = updated
    return package


class CookedLZO:
    """UE3 chunk framing with the LZO1X codec used by this edition."""

    def __init__(self):
        lib = ctypes.CDLL('liblzo2.so.2')
        self.compress = lib.lzo1x_1_compress
        self.decompress = lib.lzo1x_decompress_safe
        for function in (self.compress, self.decompress):
            function.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p,
                                 ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p]
            function.restype = ctypes.c_int
        self.work = ctypes.create_string_buffer(16384 * ctypes.sizeof(ctypes.c_void_p))

    def unpack(self, data):
        tag, block_size, _, total = struct.unpack_from('<4I', data)
        count = (total + block_size - 1) // block_size
        descriptors = data[16:16 + count * 8]
        pos = 16 + len(descriptors)
        result = bytearray()
        for packed, size in struct.iter_unpack('<II', descriptors):
            output = ctypes.create_string_buffer(size)
            used = ctypes.c_size_t(size)
            status = self.decompress(data[pos:pos + packed], packed, output, ctypes.byref(used), None)
            if status or used.value != size:
                raise ValueError(f'LZO1X ({status})')
            result.extend(output.raw)
            pos += packed
        return tag, block_size, result

    def pack(self, tag, block_size, raw):
        descriptors = bytearray()
        blocks = bytearray()
        for pos in range(0, len(raw), block_size):
            block = bytes(raw[pos:pos + block_size])
            output = ctypes.create_string_buffer(len(block) + len(block) // 16 + 64 + 3)
            used = ctypes.c_size_t(len(output))
            status = self.compress(block, len(block), output, ctypes.byref(used), self.work)
            if status:
                raise ValueError(f'LZO1X ({status})')
            descriptors.extend(struct.pack('<II', used.value, len(block)))
            blocks.extend(output.raw[:used.value])
        return struct.pack('<4I', tag, block_size, len(blocks), len(raw)) + descriptors + blocks


def embedded_gameplay_package(stock, width, height, scale):
    # This cooked package force-exports the HUD alongside the game's scripts.
    # All offsets below belong to this verified build. Other builds are left alone.
    if hashlib.sha256(stock).hexdigest() != WILLOW_SHA256:
        return None
    codec = CookedLZO()
    count = struct.unpack_from('<I', stock, 101)[0]
    chunks = list(struct.iter_unpack('<4I', stock[105:105 + 16 * count]))

    def unpack(index):
        _, _, pos, size = chunks[index]
        return codec.unpack(stock[pos:pos + size])

    # The export table is in chunk 0. Read the movie from the chunk containing
    # its payload; the remaining properties reference objects in this package.
    tag, block_size, table = unpack(0)
    entry = WILLOW_HUD_ENTRY + 32 - chunks[0][0]
    size, start = struct.unpack_from('<II', table, entry)
    index = next(i for i, (offset, length, _, _) in enumerate(chunks)
                 if offset <= start and start + size <= offset + length)
    movie_tag, movie_block_size, movie_chunk = unpack(index)
    offset = start - chunks[index][0]
    updated = resize_export(movie_chunk[offset:offset + size], width, height, scale)

    # Keep every logical offset, including this HUD, at its shipped position.
    # Only the two touched chunks need recompression. Texture bulk pointers,
    # seek-free loading order and every other export stay valid.
    struct.pack_into('<I', table, entry, len(updated))
    movie_chunk[offset:offset + len(updated)] = updated
    replacements = {0: codec.pack(tag, block_size, table),
                    index: codec.pack(movie_tag, movie_block_size, movie_chunk)}
    output = bytearray(stock[:chunks[0][2]])
    for i, (offset, length, pos, packed) in enumerate(chunks):
        data = replacements[i] if i in replacements else stock[pos:pos + packed]
        struct.pack_into('<4I', output, 105 + 16 * i, offset, length, len(output), len(data))
        output.extend(data)
    return output


def bind_player_copy(original, player, data):
    private = safe_path(player/'goty-display'/original.name, (player,))
    if not private.is_file() or private.read_bytes() != data:
        write_bytes(private, data)
    subprocess.run(['mount', '--bind', str(private), str(original)], check=True)


def bind_gameplay_hud(game, player, allowed, width, height, scale):
    cooked = child(child(game, 'WillowGame'), 'CookedPC')
    path = cooked
    for name in ('Packages', 'Interface', 'GfxHUD.upk'):
        path = child(path, name)
    path = safe_path(path, allowed)
    if path.is_file():
        data = gameplay_package(path.read_bytes(), width, height, scale) if path.stat().st_size == 1532694 else None
        if data is None:
            print(tr('HUD Borderlands personnalisé détecté, placement du jeu conservé.'), flush=True)
            return
        bind_player_copy(path, player, data)

    embedded = safe_path(child(cooked, 'WillowGame.u'), allowed)
    if not embedded.is_file():
        return
    try:
        data = embedded_gameplay_package(embedded.read_bytes(), width, height, scale) if embedded.stat().st_size == 10488667 else None
    except (OSError, ValueError) as error:
        print(tr('Borderlands GOTY Enhanced : HUD intégré au jeu conservé ({p0}).', p0=error), flush=True)
        return
    if data is None:
        print(tr('HUD Borderlands personnalisé détecté, placement du jeu conservé.'), flush=True)
        return
    bind_player_copy(embedded, player, data)
