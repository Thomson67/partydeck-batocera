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
# Index fingerprint, record position and SHA-256 of the unpacked last block.
# Both script builds contain SACCamera:FrameUpdate. The GUI entry is hud.fac.
BANKS = {
    'gamescripts': ('97904d195e26ffc7ba3c67cad519d73cc545a06cfb35f5bd77089f9bab7b0f34',
                    7160, 'c8581b132a66987458a3d8d92b404ef1ac4893636f3899e805605fc26d3bc7eb'),
    'gamescripts_r': ('cbbe5efdfd0ec9ff20af530e020691439c93fc4a5240e88b27416314d9eb9b75',
                      7160, '20a1d698742e0bd5beddf5f0bdda5d80703bfb67ff50d80aa0b8312dc5b3664a'),
    'guiscripts': ('df9f45c70ce9ea642d946e52d27cd26fc203202f215899526f590e035e295d7a',
                   1044, 'f2fa99ebb3075be85420b4178ff6b3f5e9a5b56985b8d6bdaf90c021af449450'),
}

UI_CONTRACT = (2840, 'efbf4cd168859e0b932f12c8a5785d172074cd536a20da7af291868c2bab3346')

# Gameface's own screenPoint() projects relative to the UI camera and the
# presentation height. Fit the 4:3 interface by width on a narrower viewport.
PORTRAIT_INTERFACE = b"""
local function fitPortraitInterface(gui)
    if gui.partyDeckInterfaceInstalled then return end
    gui.partyDeckInterfaceInstalled = true
    local originals = {}
    local lastWidth, lastHeight
    local function fit()
        local w, h = getScreenInfo()
        if type(w) ~= 'number' or type(h) ~= 'number' or w <= 0 or h <= 0 then return end
        if w == lastWidth and h == lastHeight then return end
        local factor = math.min(1, 3 * w / (4 * h))
        if factor < 1 or next(originals) then
            local cameras = gui:GetDescendantObjectsOfType(getElement('Scene'), 'camera')
            for _, camera in ipairs(cameras) do
                local base = originals[camera]
                if not base then
                    if getAttribute(camera, 'orthographic') then
                        base = { x = getAttribute(camera, 'scale.x'), y = getAttribute(camera, 'scale.y') }
                    else
                        base = { fov = getAttribute(camera, 'fov') }
                    end
                    originals[camera] = base
                end
                if base.fov and base.fov > 0 and base.fov < 180 then
                    local halfAngle = base.fov * math.pi / 360
                    setAttribute(camera, 'fov', math.atan(math.tan(halfAngle) / factor) * 360 / math.pi)
                elseif base.x and base.y then
                    setAttribute(camera, 'scale.x', base.x / factor)
                    setAttribute(camera, 'scale.y', base.y / factor)
                end
            end
            if #cameras == 0 then return end
        end
        lastWidth, lastHeight = w, h
    end
    local update = gui.onUpdate
    local enabled = true
    gui.onUpdate = function(self, ...)
        if update then update(self, ...) end
        if enabled then enabled = pcall(fit) end
    end
    pcall(fit)
end
"""


def display_block(name, original, value):
    if name == 'uicontract':
        start = b'function self:onInitialize( )'
        ready = b'GUI:Initialize()'
        if original.count(start) != 1 or original.count(ready) != 1:
            raise ValueError('uicontract.lua')
        return original.replace(start, PORTRAIT_INTERFACE + start).replace(
            ready, ready + b'\r\n\tfitPortraitInterface(self)')
    if name == 'guiscripts':
        # The fifth line of each TEXT record is its point size.
        pattern = rb'(?m)^(TEXT\r\n\d+\r\n[^\r\n]*\r\n[01]\r\n)(\d+)(?=\r\n)'
        result, count = re.subn(pattern, lambda m: m[1] + str((int(m[2])*value+50)//100).encode(), original)
        if count != 105 or value not in TEXT_SCALE:
            raise ValueError('hud.fac')
        return result

    # In FrameUpdate the normal camera calls SetDesiredFOV(self, angle, damping).
    # Load the chosen angle into its argument register (R15) and keep the damping.
    # Appending a Lua number preserves every existing constant index and branch.
    move, count, end = (4643, 4843, 7299) if name == 'gamescripts' else (66304, 66504, 68960)
    if value not in FOV[1:] or original[move:move+4] != bytes.fromhex('0f00180e'):
        raise ValueError('SACCamera:FrameUpdate')
    result = bytearray(original)
    constants, = struct.unpack_from('<I', result, count)
    if constants != 111:
        raise ValueError('SACCamera:FrameUpdate constants')
    result[move:move+4] = bytes((15, constants, 0, 0x32))  # LOADK R15, K111
    struct.pack_into('<I', result, count, constants+1)
    result[end:end] = b'\x03' + struct.pack('<f', value)
    return bytes(result)


def patched_bank(name, header, data, value, portrait=False):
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

    entries = [(name, record, block_hash)] if name != 'guiscripts' or value != 100 else []
    if name == 'guiscripts' and portrait:
        entries.append(('uicontract', *UI_CONTRACT))
    for kind, position, digest in entries:
        data = replace_bank_entry(index, data, kind, position, digest, value)
    rebuilt = bytearray(header[:9])
    encoder = zlib.compressobj(9)
    for position in range(0, len(index), 65536):
        page = index[position:position+65536]
        packed_page = encoder.compress(page) + encoder.flush(zlib.Z_FULL_FLUSH)
        rebuilt.extend(struct.pack('>2I', len(packed_page), len(page)) + packed_page)
    struct.pack_into('>I', rebuilt, 0, len(rebuilt))
    return bytes(rebuilt), data


def replace_bank_entry(index, data, name, record, block_hash, value):
    offset, length, packed, blocks = struct.unpack_from('>4I', index, record+4)
    last = offset + (blocks-1)*32768
    if offset + packed > len(data):
        raise ValueError(name + '.bnk.dat')
    original = zlib.decompressobj().decompress(data[last:offset+packed], 131073)
    if hashlib.sha256(original).hexdigest() != block_hash:
        raise ValueError(name + '.bnk.dat')
    updated = display_block(name, original, value)
    compressor = zlib.compressobj(9)
    chunk = compressor.compress(updated) + compressor.flush(zlib.Z_SYNC_FLUSH)
    if len(chunk) > 32768:
        raise ValueError(name + ' (32 KiB)')
    # Append a replacement entry; every other entry retains its original offset.
    new_offset = (len(data)+15) & ~15
    replacement = data[offset:last] + chunk
    struct.pack_into('>3I', index, record+4, new_offset, length+len(updated)-len(original), len(replacement))
    struct.pack_into('>I', index, record+20+4*(blocks-1), len(updated))
    return data.ljust(new_offset, b'\0') + replacement


def mount_display(directory, fov, text_scale, portrait=False):
    selected = {}
    if fov:
        selected.update(gamescripts=fov, gamescripts_r=fov)
    if text_scale != 100 or portrait:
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
            contents = patched_bank(name, paths[0].read_bytes(), paths[1].read_bytes(), value, portrait)
            for path, blob in zip(paths, contents):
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
