"""Proximity gain for the local Fable III Patch 2 dialogue mix."""
from pathlib import Path
import os
import struct

MOVIE_ROLE = 'PARTYDECK_FABLE3_MOVIE_ROLE'

MANAGERS = {
    'gamescripts': ('nearby-speech', 11176, 'b53c156032df6444d1f31704a7e08d5b0d75c17f582ca9d8f494c10b441a3f55'),
    'gamescripts_r': ('nearby-speech', 10376, '191a5ce9b6f7af62da9ae23a5441d179e4571780cb0b00ded5ddae8737470597'),
}


def script_manager(original, release):
    # The pinned LuaPlus chunks differ in debug metadata. Before the native
    # manager caches Update, install the wrapper, preserving register 0 (the
    # script counter captured by AddScript). Original registration still runs
    # if this build disables the source compiler or the option fails to load.
    code = 36 if release else 153
    constants_end = 441 if release else 558
    first = code + 32 * 4
    count_at = code + 36 * 4
    if (original[code-5:code] != bytes.fromhex('03 24000000')
            or struct.unpack_from('<4I', original, first) != (0x0c000d01, 0x0c000002, 0x04040101, 0x12020000)
            or struct.unpack_from('<I', original, count_at)[0] != 14):
        raise ValueError('Fable III script manager')
    script = Path(__file__).with_name('fable3-nearby-speech.lua').read_bytes()
    publisher = b'true' if os.environ.get(MOVIE_ROLE) == 'j1' else b'false'
    script = b'local partydeckSpeechPublisher = ' + publisher + b'\n' + script
    strings = b''.join(struct.pack('<BI', 4, len(s)+1) + s + b'\0' for s in (b'pcall', b'loadstring', script))
    # pcall(loadstring, source) leaves the compiled function in R2; pcall(R2)
    # runs it. R1..R3 are dead before the game's SetGeneralScriptManager call.
    setup = struct.pack('<6I', 0x0c000e01, 0x0c000f02, 0x32001003, 0x04060301, 0x0c000e01, 0x04040101)
    result = bytearray(original)
    if not release:
        # Root line table and the last live PC of its one local, script_number.
        if struct.unpack_from('<I', result, 8106)[0] != 36 or struct.unpack_from('<I', result, len(result)-8)[0] != 35:
            raise ValueError('Fable III script manager debug info')
        struct.pack_into('<I', result, len(result)-8, 41)
        struct.pack_into('<I', result, 8106, 42)
        line = 8110 + 32*4
        result[line:line] = result[line:line+4] * 6
    result[constants_end:constants_end] = strings
    struct.pack_into('<I', result, count_at, 17)
    result[first:first] = setup
    result[code-5:code] = bytes.fromhex('04 2a000000')
    return bytes(result)


def relative_call(site, target, opcode=0xe8):
    return bytes([opcode]) + struct.pack('<i', target - (site+5))


def patch_guild_reader(image, replace):
    # Build of plugins/Fable3/guild-line.S. The executable .orpc section has
    # 160 unused bytes from offset 0x160 to its next file boundary. The stock
    # message field setter leaves the Guild table on the Lua stack here.
    reader = bytes.fromhex(
        'e8000000005b8b461c8938c740040200000083461c086a018d834a0000005056e88b91b2fe83'
        'c40c8d9b8c00000053568d4c2414e8a783bafe536afe56e82e3593fe83c40c836e1c085be9d4'
        '0e10ff8b5424048b42208b40f88b480c8b41080fb7c8c1e810f30f2ac0f30f2ac98b421cf30f'
        '1100c7400403000000f30f114808c7400c0300000083421c10b802000000c350617274794465'
        '636b4c696e6500'
    )
    replace(image, 0x268, struct.pack('<I', 0x156), struct.pack('<I', 0x160 + len(reader)))
    replace(image, 0x16d3160, bytes(len(reader)), reader)
    replace(image, 0x7d447e, bytes.fromhex('83 46 1c f8 5b'),
            relative_call(0xbd507e, 0x1ad4160, 0xe9))


def patch_shop_reader(image, replace):
    # Two vacant .text alignment gaps; all references in shop-line.S are relative.
    body = bytes.fromhex(
        'e87aa8d90031c08379340074138b4110807c2408007406c1e810c208000fb7c0c20800e848a8d900'
        '50617274794465636b4c696e6548616c6600'
    )
    replace(image, 0x511e43, b'\xcc' * len(body), body)
    body = bytes.fromhex(
        '5589e5506affe9b35726ff8d4dfce8054a35006a00e9815726ff50ff750cff7508e8924a13ff83c4'
        '148d4dfce847403500c9e9814a13ff'
    )
    replace(image, 0x12ac6a8, b'\xcc' * len(body), body)
    site = 0x7dc839
    replace(image, site - 0x400c00, relative_call(site, 0x7e1d60), relative_call(site, 0x16ad2a8))


def patch_mixer(image, replace):
    # Patch 2's Sound.SetSoundEffectVolume scalar defaults to unity and its
    # stock setter has no readers. Use it as a third, transient factor AFTER
    # the user's speech level and the game's own fade. No profile writes.
    setter, mix_call, refresh, apply_gain = 0x546470, 0x14f9d59, 0x6d230b, 0x6d2330
    mixer_get, speech_mix, handle_init = 0x14f97e0, 0x14f9cc0, 0x105cbc0
    replace(image, setter, bytes.fromhex('f3 0f 10 44 24 04'), relative_call(setter, refresh, 0xe9) + b'\x90')
    # Use the stock relocated store at setter+6, then recompute speech on the
    # game thread. The mixer takes its own lock and expects the mixer in ESI.
    body = bytearray.fromhex('f3 0f 10 44 24 04')
    body += relative_call(refresh + len(body), setter+6)
    body += b'\x56'  # push esi
    body += relative_call(refresh + len(body), mixer_get)
    body += bytes.fromhex('8b f0')  # mov esi,eax
    body += relative_call(refresh + len(body), speech_mix)
    body += bytes.fromhex('5e c3')
    replace(image, refresh, b'\xcc' * len(body), body)

    # The original call returns ECX in EAX. Its caller holds the linear voice
    # gain at [ESP+8]. Address the scalar relative to this call's return PC so
    # Wine can rebase the image, including when ASLR is enabled.
    replace(image, mix_call, relative_call(mix_call, handle_init), relative_call(mix_call, apply_gain))
    gain_va = 0x1ccddf8
    return_va = mix_call + 0x400c00 + 5
    body = (bytes.fromhex('8b 04 24 d9 44 24 0c d8 88') + struct.pack('<i', gain_va - return_va)
            + bytes.fromhex('d9 5c 24 0c 8b c1 c3'))
    replace(image, apply_gain, b'\xcc' * len(body), body)
