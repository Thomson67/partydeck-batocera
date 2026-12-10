"""Private HUD adjustments for the pinned Story Co-op Windows client."""
import hashlib
from pathlib import Path
import struct

from partydeck_i18n import tr

SCALES = (100, 85, 75, 65, 55)
ORIGINAL = (100, 100)
PRESETS = {'recommended': 'Par défaut (PartyDeck)', 'custom': 'Personnalisé', 'original': 'Tailles d’origine du jeu'}
RECOMMENDED = {'pause_scale': 75, 'button_scale': 65, 'map_scale': 65}
LEGACY_DEFAULTS = {'pause_scale': 0, 'button_scale': 100, 'map_scale': 100}


def migrate_preset(options):
    if 'vertical_hud_mode' in options:
        return options
    old = {key: options.get(key, default) for key, default in LEGACY_DEFAULTS.items()}
    if old == LEGACY_DEFAULTS or old == RECOMMENDED:
        return options | RECOMMENDED | {'vertical_hud_mode': 'recommended'}
    return options | old | {'vertical_hud_mode': 'custom'}


def effective_scale(options, key):
    mode = options.get('vertical_hud_mode', 'recommended')
    if mode == 'custom':
        return options.get(key, RECOMMENDED[key])
    return 100 if mode == 'original' else RECOMMENDED[key]
# Final 496 bytes of alignment space inside the original .text raw section.
PAYLOAD = 0x1AFF610
TEXT_SIZE = 0x240
ORIGINAL_TEXT_SIZE = 0x1AFF20C
HOOKS = (
    (0x10FB3F1, '488b8c2450070000'),  # before Minimap_Draw
    (0x10FB3FE, 'b802000000'),        # after Minimap_Draw
    (0x10FB57F, '0fb6442468'),        # before the button group
    (0x10FDF8E, '488b4c2460'),        # after the A-button text
    (0x15FAFC1, 'f3420f111499'),      # GfxSpTri1 vertex buffer W store
)


def vertical_session(env):
    return env.get('PARTYDECK_SESSION_SPLIT') == 'vertical' and env.get('PARTYDECK_SCREEN_PLAYERS') == '2'


def hud_settings(options, env):
    if vertical_session(env):
        return effective_scale(options, 'map_scale'), effective_scale(options, 'button_scale')
    return ORIGINAL


def hud_edits(scales):
    base = Path(__file__).resolve().parent
    if base.name == 'scripts':
        base = base.parent
    path = base / 'plugins/StoryCoop/hud.bin'
    code = bytearray(path.read_bytes())
    if hashlib.sha256(code).hexdigest() != '6cbf83e28b9e19c3893d10d2fae7099a90c5440ee38aba08833e0378a04bc794':
        raise ValueError(tr('Story Co-op : impossible de vérifier les correctifs de soh.exe.'))
    struct.pack_into('<ff', code, 40, *(value / 100 for value in scales))
    edits = [(PAYLOAD, bytes(len(code)), code),
             (TEXT_SIZE, struct.pack('<I', ORIGINAL_TEXT_SIZE),
              struct.pack('<I', PAYLOAD - 0x400 + len(code)))]
    for index, (offset, original_hex) in enumerate(HOOKS):
        original = bytes.fromhex(original_hex)
        target = PAYLOAD + index * 8
        call = b'\xe8' + struct.pack('<i', target - offset - 5)
        edits.append((offset, original, call.ljust(len(original), b'\x90')))
    return edits


def restore_hud(binary):
    if binary[PAYLOAD:PAYLOAD + 1] in (b'', b'\0'):
        return ORIGINAL
    values = struct.unpack_from('<ff', binary, PAYLOAD + 40)
    scales = tuple(round(value * 100) for value in values if 0 < value <= 1)
    if len(scales) != 2 or any(value not in SCALES for value in scales):
        raise ValueError(tr('Story Co-op : impossible de vérifier les correctifs de soh.exe.'))
    update_hud(binary, scales, restore=True)
    return scales


def update_hud(binary, scales, restore=False):
    for offset, original, modified in hud_edits(scales):
        before, after = (modified, original) if restore else (original, modified)
        area = slice(offset, offset + len(before))
        if binary[area] != before:
            raise ValueError(tr('Story Co-op : impossible de vérifier les correctifs de soh.exe.'))
        binary[area] = after
