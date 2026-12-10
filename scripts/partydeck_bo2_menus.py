"""Fit Plutonium T6 frontend menus in a private portrait tile."""
import ctypes
import ctypes.util
import hashlib
import os
import struct
import sys
import zlib

from partydeck_borderlands2 import write_bytes

# PC T6 XChunk parameters, as documented by OpenAssetTools (ZoneConstantsT6).
PC_KEY = bytes.fromhex('641d8a2fe31d3aa63622bbc9ce8587229d42b0f8ed9b924130bf88b65edc50be')
ZONES = {
    'mp': '771b36d5446660806f14c031f3cc517d4b95c6489d8925dcb7bb12c80ab08311',
    'zm': '75080ace75c0250a646facfe7be577441570fa45d8f764a333c10571de0708e3',
}
MENUS = {
    'ui_mp/t6/mainmenu.lua': b'local self = CoD.Menu.New( "MainMenu" )',
    'ui/t6/mainlobby.lua': b'local MainLobbyWidget = CoD.Lobby.New("MainLobby", LocalClientIndex, nil, MainLobbyName)',
    'ui/t6/partylobby.lua': b'local PartyLobbyWidget = CoD.Lobby.New(f29_arg1, f29_arg0, nil, f29_arg2, Engine.Localize("MENU_PARTY_CAPS"), true)',
}
MARK = b'-- PartyDeck T6 frontend\n'


def menu_sources(zone, mode, scale):
    packed = zone.read_bytes()
    if hashlib.sha256(packed).hexdigest() != ZONES[mode]:
        raise ValueError('unknown T6 zone')
    lib = ctypes.util.find_library('sodium')
    for soname in filter(None, (lib, 'libsodium.so', 'libsodium.so.26', 'libsodium.so.23')):
        try:
            sodium = ctypes.CDLL(soname)
            break
        except OSError:
            continue
    else:
        raise OSError('libsodium')
    xor = sodium.crypto_stream_salsa20_xor
    xor.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_ulonglong, ctypes.c_char_p, ctypes.c_char_p]
    # The four interleaved streams derive their nonce from the zone name
    # and the preceding compressed chunk in the same stream.
    name = zone.stem.encode('ascii')
    hashes = bytearray(name[i // 4 % len(name)] for i in range(4 * 200 * 20))
    pos, chunk = 12, 0
    data = bytearray()
    while pos + 4 <= len(packed):
        size, = struct.unpack_from('<I', packed, pos)
        if not size:
            break
        pos += 4
        decoded = ctypes.create_string_buffer(size)
        start = chunk * 20
        xor(decoded, packed[pos:pos + size], size, bytes(hashes[start:start + 8]), PC_KEY)
        data.extend(zlib.decompress(decoded.raw, -15))
        for index, value in enumerate(hashlib.sha1(decoded.raw).digest(), start=start + 80):
            hashes[index] ^= value
        chunk += 1
        pos += size
    result = {}
    for path, anchor in MENUS.items():
        key = path.encode() + b'\0'
        offset = data.index(key)
        length, = struct.unpack_from('<I', data, offset - 8)
        begin = offset + len(key)
        source = bytes(data[begin:begin + length])
        if source.count(anchor) != 1:
            raise ValueError(path)
        widget = anchor.split()[1]
        fit = widget + b':setScale(' + f'{scale:.6f}'.encode() + b')'
        result[path] = MARK + source.replace(anchor, anchor + b'\r\n\t' + fit)
    return result


def configure(runtime, mode, private_child):
    t6 = private_child(private_child(runtime, 'storage'), 't6')
    raw = private_child(t6, 'raw')
    wanted = {}
    width, height = map(int, os.environ.get('PARTYDECK_BO2_RESOLUTION', '1280x720').split('x'))
    if (os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical'
            and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2' and 0 < width < height):
        zone = private_child(private_child(t6, 'zone'), f'plutonium_{mode}.ff')
        if zone.is_file():
            try:
                wanted = menu_sources(zone, mode, width * 9 / (height * 16))
            except (OSError, ValueError) as exc:
                print(f'PartyDeck T6 LUI: {exc} ({zone.name})', file=sys.stderr, flush=True)
    for relative in MENUS:
        path = raw
        for part in relative.split('/'):
            path = private_child(path, part)
        current = path.read_bytes() if path.is_file() else b''
        if path.exists() and not current.startswith(MARK):
            continue
        if relative in wanted:
            if current != wanted[relative]:
                path.parent.mkdir(parents=True, exist_ok=True)
                write_bytes(path, wanted[relative])
        elif current.startswith(MARK):
            path.unlink()
