"""Scale the stock Enhanced gameplay HUD and anchor it inside each player viewport.

The cooked UE3 package is supplied by the player's game. Only the Scaleform
movie's stage and placement matrices change. No game assets are shipped.
"""
import hashlib
import struct
import subprocess

from partydeck_borderlands2 import child, safe_path, write_bytes
from partydeck_i18n import tr

STOCK_SHA256 = '07db64f4853cd8d38f9de04cc46e0c95976156983da52002ca26f42bc66e6cb7'
# Layout of the verified uncompressed package. The HUD export contains an
# inline RawData byte array followed by ordinary properties, no bulk offsets.
HUD_EXPORT = 4783
RAWDATA = 32
STAGE_WIDTH, STAGE_HEIGHT = 1280 * 20, 720 * 20  # Flash twips
TOP = set('map quest echo training coop1 coop2 coop3 dying2 dying3 dying4'.split())
LEFT = set('coop1 coop2 coop3 dying2 dying3 dying4 health shield health_icon character '
           'bleedout training chat'.split())
RIGHT = set('map quest echo bullets bullet_icon bullet_c instinct instinctbar protean goldenKey '
            'outerequip slotmachine'.split())
BOTTOM = set('health shield health_icon character bleedout bearing level comm lvdisp xpbar '
             'bullets bullet_icon bullet_c instinct instinctbar protean goldenKey'.split())


def signed_fields(values):
    width = max(v.bit_length() + 1 for v in values)
    mask = (1 << width) - 1
    return f'{width:05b}' + ''.join(format(v & mask, f'0{width}b') for v in values)


def pack_bits(bits):
    bits += '0' * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, 'big')


def signed(bits):
    return int(bits, 2) - (1 << len(bits) if bits[0] == '1' else 0)


def move_placement(code, data, dx, dy, root):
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
            contents = bytearray(data[:4])
            for kind, body, long_child in tags(data[4:]):
                if kind in (26, 70):
                    body = move_placement(kind, body, dx, dy, root=False)
                contents.extend(pack_tag(kind, body, long_child))
            data = contents
        output.extend(pack_tag(code, data, long_header))
    struct.pack_into('<I', output, 4, len(output))
    return output


def gameplay_package(stock, width, height, scale):
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
        return None
    size, start = struct.unpack_from('<II', stock, HUD_EXPORT + 32)
    export = stock[start:start + size]
    length = struct.unpack_from('<I', export, RAWDATA - 4)[0]
    movie = gameplay_movie(export[RAWDATA:RAWDATA + length], width, height, scale)
    updated = bytearray(export[:RAWDATA] + movie + export[RAWDATA + length:])
    struct.pack_into('<I', updated, 20, len(movie) + 4)  # ArrayProperty byte size
    struct.pack_into('<I', updated, 28, len(movie))  # array element count
    # Append only this export. The game's texture bulk offsets are absolute.
    package = bytearray(stock)
    struct.pack_into('<II', package, HUD_EXPORT + 32, len(updated), len(package))
    package.extend(updated)
    return package


def bind_gameplay_hud(game, player, allowed, width, height, scale):
    path = game
    for name in ('WillowGame', 'CookedPC', 'Packages', 'Interface', 'GfxHUD.upk'):
        path = child(path, name)
    path = safe_path(path, allowed)
    if not path.is_file():
        return
    if path.stat().st_size != 1532694:
        data = None
    else:
        data = gameplay_package(path.read_bytes(), width, height, scale)
    if data is None:
        print(tr('HUD Borderlands personnalisé détecté, placement du jeu conservé.'), flush=True)
        return
    private = safe_path(player/'goty-display'/'GfxHUD.upk', (player,))
    write_bytes(private, data)
    subprocess.run(['mount', '--bind', str(private), str(path)], check=True)
