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


def salsa20():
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
    return xor


class ChunkStream:
    """Independent Salsa20 nonce history for a read or write pass."""

    def __init__(self, name, xor):
        self.xor = xor
        self.hashes = bytearray(name[i // 4 % len(name)] for i in range(4 * 200 * 20))

    def process(self, chunk, data, *, decrypt):
        start = (chunk % 800) * 20
        nonce = bytes(self.hashes[start:start + 8])
        output = ctypes.create_string_buffer(len(data))
        self.xor(output, data, len(data), nonce, PC_KEY)
        compressed = output.raw if decrypt else data
        next_start = ((chunk + 4) % 800) * 20
        for offset, value in enumerate(hashlib.sha1(compressed).digest()):
            self.hashes[next_start + offset] ^= value
        return output.raw


def menu_replacements(scale):
    # The stock map picker and top-level Options screen are built outside
    # Plutonium's zones. Fit their finished widgets when navigation opens them.
    factor = f'{scale:.6f}'.encode()
    scale_call = b':setScale(' + factor + b')'
    frontend = b"""
local function fit(m)
    if not m or m.partyDeckFitted then return end
    m.partyDeckFitted = true
    m:setScale(SCALE)
    local function follow(key)
        local open = m[key]
        if not open then return end
        m[key] = function(owner, ...)
            local child = open(owner, ...)
            fit(child)
            return child
        end
    end
    follow("openMenu")
    follow("openPopup")
end
fit(self)
""".replace(b'SCALE', factor)

    def before_return(widget):
        anchor = b'return ' + widget
        return anchor, widget + scale_call + b'; ' + anchor

    edits = {path: [(anchor, anchor + b'; ' + anchor.split()[1] + scale_call)]
             for path, anchor in MENUS.items()}
    path = 'ui_mp/t6/mainmenu.lua'
    edits[path] = [(b'return self', frontend + b'return self')]
    private = b'CoD.PrivateGameLobby.RegisterEventHandler_Project = function (PrivateGameLobbyWidget)'
    location = b'f27_local0:setPreviousMenu("SelectMapZM")'
    edits['ui_mp/t6/menus/privategamelobby_project.lua'] = [
        (private, private + b'\nPrivateGameLobbyWidget' + scale_call),
        (location, location + b'; f27_local0' + scale_call),
    ]
    open_options = b'IngameMenuWidget:openMenu("OptionsMenu", ClientInstance.controller)'
    edits['ui_mp/t6/hud/class.lua'] = [
        before_return(b'IngameMenuWidget'),
        (open_options, b'local options = ' + open_options + b'; if options then options' + scale_call + b' end'),
    ]
    for path, widget in (
        ('ui/t6/menus/optionssettings.lua', b'OptionsSettingsWidget'),
        ('ui/t6/menus/optionscontrols.lua', b'controlsWidget'),
        ('ui_mp/t6/hud/loading.lua', b'LoadingWidget'),
    ):
        edits[path] = [before_return(widget)]
    return edits


def startup_replacements():
    main = b"""
if UIExpression.DvarInt(0,"partydeck_zm_start")==1 then
    Engine.SetDvar("partydeck_zm_start",2)
    self:addElement(LUI.UITimer.new(1500,{name="open_main_lobby_requested",controller=localClientNumber or 0},true,self))
end
"""
    lobby = b"""
if UIExpression.DvarInt(0,"partydeck_zm_start")==2 then
    Engine.SetDvar("partydeck_zm_start",0)
    local attempts = 0
    local function schedule(m)
        m:addElement(LUI.UITimer.new(500,"partydeck_custom",true,m))
    end
    MainLobbyWidget:registerEventHandler("partydeck_custom",function(m)
        attempts = attempts + 1
        if not CoD.MainLobby.ShouldPreventCreateLobby() then
            m:processEvent({name="open_custom_games_lobby",controller=LocalClientIndex or 0})
        elseif attempts < 40 then
            schedule(m)
        end
    end)
    schedule(MainLobbyWidget)
end
"""
    return {
        'ui_mp/t6/mainmenu.lua': (b'return self', main + b'return self'),
        'ui/t6/mainlobby.lua': (b'return MainLobbyWidget', lobby + b'return MainLobbyWidget'),
    }


def fitted_zone(packed, name, scale, open_lobby=False):
    xor = salsa20()
    reader = ChunkStream(name, xor)
    writer = ChunkStream(name, xor)
    data = bytearray()
    lengths = []
    pos = 12
    while pos + 4 <= len(packed):
        size, = struct.unpack_from('<I', packed, pos)
        if not size:
            break
        pos += 4
        compressed = reader.process(len(lengths), packed[pos:pos + size], decrypt=True)
        block = zlib.decompress(compressed, -15)
        data.extend(block)
        lengths.append(len(block))
        pos += size

    edits = menu_replacements(scale) if scale is not None else {}
    if open_lobby:
        for path, replacement in startup_replacements().items():
            edits.setdefault(path, []).append(replacement)
    for path, changes in edits.items():
        key = path.encode() + b'\0'
        offset = data.index(key)
        length, = struct.unpack_from('<I', data, offset - 8)
        begin = offset + len(key)
        source = bytes(data[begin:begin + length])
        modified = source
        for anchor, replacement in changes:
            if modified.count(anchor) != 1:
                raise ValueError(path)
            modified = modified.replace(anchor, replacement)
        # Reclaim existing CRLF and indentation from the pinned plaintext
        # chunks, keeping the serialized sizes and following assets intact.
        excess = len(modified) - length
        compact = modified.replace(b'\r\n', b'\n', excess)
        if len(compact) > length:
            compact = b'\n'.join(line.lstrip(b'\t') for line in compact.split(b'\n'))
        modified = compact.ljust(length, b' ')
        if len(modified) != length:
            raise ValueError(path)
        data[begin:begin + length] = modified

    result = bytearray(packed[:12])
    start = 0
    for chunk, length in enumerate(lengths):
        compressor = zlib.compressobj(wbits=-15)
        compressed = compressor.compress(data[start:start + length]) + compressor.flush()
        result.extend(struct.pack('<I', len(compressed)))
        result.extend(writer.process(chunk, compressed, decrypt=False))
        start += length
    result.extend(bytes(64 + (-len(result) % 64)))
    return bytes(result)


def configure(runtime, storage, mode, private_child, open_lobby=False):
    t6 = private_child(private_child(runtime, 'storage'), 't6')
    raw = private_child(t6, 'raw')
    for relative in MENUS:
        path = raw
        for part in relative.split('/'):
            path = private_child(path, part)
        if path.is_file() and path.read_bytes().startswith(MARK):
            path.unlink()

    filename = f'plutonium_{mode}.ff'
    zone = private_child(private_child(t6, 'zone'), filename)
    original = private_child(private_child(private_child(storage, 't6'), 'zone'), filename)
    if not zone.is_file() or not original.is_file():
        return
    marker = private_child(zone.parent, f'.partydeck-{mode}-menu.sha256')
    current = zone.read_bytes()
    digest = hashlib.sha256(current).hexdigest()
    owned = marker.is_file() and digest in marker.read_text().splitlines()
    packed = original.read_bytes()
    if current != packed and not owned:
        return
    width, height = map(int, os.environ.get('PARTYDECK_BO2_RESOLUTION', '1280x720').split('x'))
    portrait = (os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical'
                and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2' and 0 < width < height)
    open_lobby = open_lobby and mode == 'zm'
    if (portrait or open_lobby) and hashlib.sha256(packed).hexdigest() == ZONES[mode]:
        result = fitted_zone(packed, original.stem.encode('ascii'), width * 9 / (height * 16) if portrait else None, open_lobby)
        if current != result:
            updated = hashlib.sha256(result).hexdigest().encode()
            write_bytes(marker, digest.encode() + b"\n" + updated)
            write_bytes(zone, result)
            write_bytes(marker, updated)
        print(f'PartyDeck T6 LUI: {filename} ({width}x{height})', file=sys.stderr, flush=True)
        return open_lobby
    else:
        if owned and current != packed:
            write_bytes(zone, packed)
        marker.unlink(missing_ok=True)
