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
import partydeck_fable3_speech as speech

FOV = (0, *range(45, 101, 5))
PORTRAIT_MENU_SCALE = (100, 120, 140)
TEXT_SCALE = (100, 110, 125, 140, 150)
LANGUAGES = {
    'auto': 'Réglage du jeu', 'fr-fr': 'Français', 'en-uk': 'Anglais', 'de-de': 'Allemand',
    'es-es': 'Espagnol', 'it-it': 'Italien', 'cs-cz': 'Tchèque', 'hu-hu': 'Hongrois',
    'ko-kr': 'Coréen', 'pl-pl': 'Polonais', 'ru-ru': 'Russe', 'zh-cht': 'Chinois traditionnel',
    'ja-jp': 'Japonais',
}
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
# Verify the complete scene before editing a transform or a text box.
PORTRAIT_TARGETS = (
    ('hud.lua', 1068, '1b2c79b57f92b67bfbda1b717587655805458cc3e135ae294beffa0b35505c93'),
    ('hud.bgf', 992, 'df922096d23cb31a387e045b21782fddb25baa1f947fe5d2eb62136e6bef54e4'),
    ('hud.bsg', 1020, '2c960e533244df0e5021c99d8e426a940f7fa3e934ab5db4d7070fc172458d53'),
    ('interactionmode.bgf', 1140, '2047db1bdc28ed103600dd0460081d3c2cd76e359ffa64dc72c478c102227de4'),
    ('interactionmode.bsg', 1172, 'bc6d231a1fb5b382a695d525fbb338d276b548aee731d16ef83bff51c575390b'),
    ('interactionmode.fac', 1196, '7965c5278614648a51cb286608fbc653ff43b495fca7ea10009954f535919918'),
)
PORTRAIT_OPTIONS = (
    ('hud.fac', *HUD_FONTS[1:]),
    # DisplayIntermissionScreenWithLifetime uses this centred caption for
    # both place names and creature introductions. Only its text style changes.
    ('intermissionbox.bgf', 1220, 'ce3eba565fb563500506ce46b830486bdbabdbdaa83a6ece807043f0e531d437'),
    ('intermissionbox.fac', 1268, 'c85da4209f3b47ab0cdbe2da58a75a568abd484664e6de3e3d20ee1edd7392dd'),
    ('options.bgf', 1964, '1308baa629d90a115a8e3123c068149d1b2d7f4b50d2b9cf7602b257fe672be1'),
    ('options.bsg', 1996, '666dcb3cf97164f55dfbf0fa810c4623e085e314d80efa0ce4b1892ad8359a48'),
    ('options.fac', 2020, 'ec7854a41f735b67db1e55d466c82c5cde78e8176a83c0f29a17be6ad1904c2a'),
    ('querybox.bgf', 2260, '924b2eeb7f7100314058cd9475c885fc712d8bf61e8eac393f6d90054285df16'),
    ('querybox.bsg', 2284, 'b8270c0ff24c57ca487bc5af09a8ecc9db1f8080786b26d2e635f2dcf4a02d59'),
    ('querybox.fac', 2308, '9136ca40d70b190b59a709020fdb06b0e28f882ebc0414fd5f6526eeacb91b7a'),
    ('messageboxmulti.bgf', 1436, 'f068fa18d90d8e812d7ea433eacb9347474a41c65556cff5c5f77d1e2ae78a51'),
    ('messageboxmulti.bsg', 1460, '87134e2754fc81f743259dd4d3a49940659e9ab95147b9fcd4ce20e00471ac25'),
    ('messageboxmulti.fac', 1484, '2993dbb4c863691209fcf725987338be6000d39d222280f577952fe0b5dc3c2c'),
)
MENU_FONT_COUNTS = {'hud': 105, 'interactionmode': 212, 'intermissionbox': 1,
                    'options': 245, 'querybox': 7, 'messageboxmulti': 6}
# Authored text.pointsize and the following text colour property (big-endian).
POINT_SIZE = bytes.fromhex('9c f2 c8 1f')
TEXT_RED = bytes.fromhex('1c e9 f1 86')
PORTRAIT_TRANSFORMS = {
    # Y of the two inactive target markers (hero and henchman).
    'hud.bgf': ((0x12013, -418.), (0x136ae, -417.)),
    'hud.bsg': ((0x4480, -418.), (0x4d20, -417.)),
    'interactionmode.bgf': (),
    'interactionmode.bsg': (),
    'intermissionbox.bgf': (),
    # Local X/Y scale of Scene.Layer.Options.
    'options.bgf': ((0xfe1e, 1.), (0xfe26, 1.)),
    'options.bsg': ((0x1d4, 1.), (0x1d8, 1.)),
    'querybox.bgf': ((0x1040, 1.), (0x1048, 1.), (0x3382, 1.), (0x338a, 1.)),
    'querybox.bsg': ((0x1d4, 1.), (0x1d8, 1.), (0x1074, 1.), (0x1078, 1.)),
    'messageboxmulti.bgf': ((0x1a67, 1.), (0x1a6f, 1.)),
    'messageboxmulti.bsg': ((0x1d4, 1.), (0x1d8, 1.)),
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
# The native splash lays out StartKey separately from inline Gameface keys.
# Keep the draw point size. Scale its two string measurements, padding, caps
# and registered button rectangle together to match the portrait glyph pass.
SPLASH_MEASURE_OPERANDS = (0xad0846, 0xad0870, 0xad0932, 0xad0988)
SPLASH_CAP_OPERANDS = (0xad06f1, 0xad08fa, 0xad0997, 0xad0ab4, 0xad0b08)
SPLASH_NARROW_MARGIN = 0xad072d
# CWorldIcon3D and its expression variant measure captions outside Gameface,
# then submit their text to its glyph pass. Each tuple lists the stock float
# address, stock and portrait points, and the separate measure/draw operands.
WORLD_CAPTIONS = (
    (0x1b63a60, 14, 20, (0xf40bb7, 0xf4143e, 0xf41a98), (0xf42b6d, 0xf430ef)),
    (0x1b63a58, 16, 22, (0xf40bdd, 0xf40c6f), (0xf4325e,)),
)
# Point-to-pixel operands in the font measurement, line layout and Gameface
# glyph routines. The original 4/3 float is also used outside text rendering.
FONT_PIXEL_OPERANDS = (
    0x14e89a9, 0x14e8aaf, 0x14e9a6d, 0x14e9b36, 0x14e9b56, 0x14e9b76,
    0x14e9c2a, 0x14e9c51, 0x14e9dd2, 0x158927c, 0x15897ec, 0x15899a9,
    0x1611b84, 0x1612047, 0x16125d1, 0x162cc11, 0x162d044,
)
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


def font_operand(image, slot, value, stock_address, sites):
    replace_image_bytes(image, GLYPH_SCALE_OFFSET + slot, bytes(4), struct.pack('<f', value))
    for site in sites:
        replace_image_bytes(image, site, struct.pack('<I', stock_address),
                            struct.pack('<I', GLYPH_SCALE_ADDRESS + slot))


# Built from plugins/Fable3/movie-fit.S. Only the three fullscreen Bink
# callers use this routine. Movies rendered onto world surfaces keep their UVs.
MOVIE_FIT_CODE = bytes.fromhex(
    '60 8b 71 28 85 f6 74 71 8b 2e 8b 76 04 85 ed 7e 68 85 f6 7e 64 8b 7c 24 '
    '24 83 ec 08 54 e8 41 c7 e1 ff 83 c4 04 5b 59 85 db 7e 4e 85 c9 7e 4a 89 '
    'd8 f7 e6 39 ea 73 22 f7 f5 39 c8 77 1c 85 c0 75 01 40 29 c1 d1 e9 c7 07 '
    '00 00 00 00 89 4f 04 89 5f 08 01 c1 89 4f 0c eb 20 89 c8 f7 e5 f7 f6 85 '
    'c0 75 01 40 29 c3 d1 eb 89 1f c7 47 04 00 00 00 00 01 c3 89 5f 08 89 4f '
    '0c 61 e9 b4 af f0 ff '
)


def fit_fullscreen_movies(image):
    # The original .text has 163 unused bytes before the next section.
    # All branches are PC-relative so the image can be rebased by Wine.
    text_size = 0x16d2b5d
    code_offset = 0x400 + text_size
    replace_image_bytes(image, 0x240, struct.pack('<I', text_size),
                        struct.pack('<I', text_size + len(MOVIE_FIT_CODE)))
    replace_image_bytes(image, code_offset, bytes(len(MOVIE_FIT_CODE)), MOVIE_FIT_CODE)
    set_rect = 0x19deb90 - 0x400c00
    for site_va in (0x67da75, 0x7319e0, 0x731b00):
        site = site_va - 0x400c00
        replace_image_bytes(image, site, speech.relative_call(site, set_rect),
                            speech.relative_call(site, code_offset))


def skip_invalid_offer_text(image):
    # Patch 2 copies three length/pointer pairs from Marketplace results.
    # Older LAN providers can return a non-empty name with a low, invalid
    # address. Take the existing "skip this offer" path before the copy.
    site, stock_lookup, guard = 0xf59eda, 0xf59bd0, 0x3f9e35
    code = bytearray()
    invalid_jumps = []
    for length, pointer in ((0x10, 0x14), (0x40, 0x44), (0x54, 0x58)):
        code += bytes((0x83, 0x7e, length, 0, 0x74, 9))  # empty field is valid
        code += bytes((0x81, 0x7e, pointer)) + struct.pack('<I', 0x10000)
        code += bytes((0x72, 0))  # unsigned address below the first user page
        invalid_jumps.append(len(code) - 1)
    code += speech.relative_call(guard + len(code), stock_lookup, 0xe9)
    for position in invalid_jumps:
        code[position] = len(code) - position - 1
    code += bytes.fromhex('b0 01 c2 08 00')  # AL=true, same callee stack cleanup
    replace_image_bytes(image, guard, b'\xcc' * len(code), code)
    replace_image_bytes(image, site, speech.relative_call(site, stock_lookup),
                        speech.relative_call(site, guard))


def set_game_language(image, language):
    # Patch 2's language selector passes the same culture to XLip for all seven
    # asset groups. Both startup and profile sign-in call it. Populate its local
    # culture buffer directly and retain the game's per-component fallbacks.
    culture = (language.encode('ascii') + b'\0').ljust(8, b'\0')
    stock = bytes.fromhex('e8 6e762e01 50 8d8424 a1000000 6a55 50 e8 35abe000 83c40c')
    # lea eax,[esp+0x9d]; mov [eax],first4; mov [eax+4],last4
    write = bytes.fromhex('8d8424 9d000000 c700') + culture[:4] + bytes.fromhex('c74004') + culture[4:]
    replace_image_bytes(image, 0x3189ad, stock, write.ljust(len(stock), b'\x90'))


def mount_game_image(directory, player, scale, skip_intro, text_scale=100, menu_scale=100, nearby_voice=False,
                     split_movies=False, coop=False, movie_audio=False, language='auto'):
    if text_scale not in TEXT_SCALE or menu_scale not in PORTRAIT_MENU_SCALE:
        raise ValueError('Gameface text scale')
    if language not in LANGUAGES:
        raise ValueError(language)
    if language != 'auto':
        pack = child(child(child(directory, 'data'), 'language'), language)
        if not child(child(pack, 'text'), 'book.babel').is_file():
            print(tr('Fable III : pack {code} absent, langue du jeu conservée.', code=language), flush=True)
            language = 'auto'
    if (scale == 1 and not skip_intro and text_scale == 100 and not nearby_voice
            and not split_movies and not coop and not movie_audio and language == 'auto'):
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
            if language != 'auto':
                set_game_language(image, language)
            if scale != 1 or text_scale != 100:
                aligned_end = (RDATA_SIZE + 3) // 4 * 4
                replace_image_bytes(image, RDATA_SIZE_OFFSET, struct.pack('<I', RDATA_SIZE),
                                    struct.pack('<I', aligned_end + (40 if scale != 1 else 24)))
            if text_scale != 100:
                # Scene points already include the menu zoom. Reserve the same
                # maximum glyph budget when both accessibility sliders are raised.
                extra = min(text_scale / 100, max(TEXT_SCALE) / menu_scale)
                font_operand(image, 16, (4 / 3) * extra, 0x1d9e200, FONT_PIXEL_OPERANDS)
            if scale != 1:
                angle = 2 * math.atan(math.tan(math.radians(GUI_LENS / 2)) / scale)
                replace_image_bytes(image, GUI_LENS_OFFSET, struct.pack('<f', GUI_LENS),
                                    struct.pack('<f', math.degrees(angle)))
                replace_image_bytes(image, GLYPH_SCALE_OFFSET, bytes(4), struct.pack('<f', scale / 720))
                replace_image_bytes(image, GLYPH_OPERAND_OFFSET, struct.pack('<I', 0x1bf97dc),
                                    struct.pack('<I', GLYPH_SCALE_ADDRESS))
                scale_keycaps(image, scale)
                font_operand(image, 8, 16 * scale, 0x1b3791c, SPLASH_MEASURE_OPERANDS)
                font_operand(image, 12, 32 * scale, 0x1b37914, SPLASH_CAP_OPERANDS)
                font_operand(image, 20, (128 / 3) * scale, 0x1b37974, (SPLASH_NARROW_MARGIN,))
                for index, (address, stock, points, measure, draw) in enumerate(WORLD_CAPTIONS):
                    # Retain the game's frame-width budget and use the rendered
                    # width for centring both boxed and floating interactions.
                    visible = min(points * menu_scale / 100 * scale, stock)
                    slot = 24 + 8 * index
                    font_operand(image, slot, visible, address, measure)
                    font_operand(image, slot + 4, visible / scale, address, draw)
            if coop:
                skip_invalid_offer_text(image)
                replace_image_bytes(image, 0x187e658, b'xlive.dll\0', b'pdnet.dll\0')
            if movie_audio:
                speech.patch_guild_reader(image, replace_image_bytes)
                speech.patch_shop_reader(image, replace_image_bytes)
                replace_image_bytes(image, 0x187e7b2, b'binkw32.dll\0', b'pdmovie.dll\0')
            if split_movies:
                fit_fullscreen_movies(image)
            if nearby_voice:
                speech.patch_mixer(image, replace_image_bytes)
            if skip_intro:
                replace_image_bytes(image, STARTUP_PLAY_NEXT_OFFSET, b'\x72\x05', b'\x90\x90')
        staged.chmod(0o555)
        subprocess.run(['mount', '--bind', str(staged), str(game)], check=True)
    if scale != 1:
        print(f'Fable III {player.name.upper()} · Gameface · {scale:.0%}', flush=True)


def scale_fonts(original, value, expected=105, text_bounds=None):
    # FAC TEXT records store ID, string, type, points, width, height, then
    # horizontal alignment. Width is a fraction of the design canvas.
    pattern = (rb'(?m)^TEXT\r\n(\d+)\r\n[^\r\n]*\r\n[01]\r\n'
               rb'(\d+)(?:\r\n([.\d]+)\r\n[.\d]+\r\n([012])(?=\r\n))?')

    def replace(match):
        points = str((int(match[2])*value + 50)//100).encode()
        record = match[0]
        if text_bounds and match[3] and int(match[1]) in text_bounds:
            width = float(match[3])
            limit = text_bounds[int(match[1])][int(match[4])]
            if width > limit:
                lo, hi = match.span(3)
                record = record[:lo-match.start()] + f'{limit:.6f}'.encode() + record[hi-match.start():]
        lo, hi = match.span(2)
        return record[:lo-match.start()] + points + record[hi-match.start():]

    result, count = re.subn(pattern, replace, original)
    if count != expected:
        raise ValueError('Gameface TEXT')
    return result


# BSG node index, BGF position.x offset, absolute pivot and the edges of the
# widget relative to that pivot. Do not zoom the entire HUD layer: it also
# contains the camera, projected world markers and full-width tutorial bars.
# Animated alerts parked off-screen at rest keep their native placement.
HUD_WIDGETS = {
    'hud': (
        (237, 0x1556a, 17, 0, -30, 652, -284, 0),        # corner notification
        (293, 0x184cd, 0, 0, -82, 82, -287, 0),           # look-at prompts
        (298, 0x189e1, 0, 0, -82, 82, -287, 0),
        (316, 0x1993f, 0, 0, -100, 100, -69, 313),       # abilities
        (327, 0x1a545, -190, 0, -520, -220, -321, 41),   # objective list
        (364, 0x1c690, 0, -35, -392, -136, 110, 142),    # received item
        (371, 0x1ce64, -12, 3, -555, 3, -402, 5),        # directional pad
        (509, 0x25430, 0, -54, -256, 256, -252, -203),   # relationship
        (536, 0x26f9c, 0, -309, -256, 256, -16, 16),     # target name
        (541, 0x2741f, 0, 0, -446, 446, -330, -266),     # judgement
        (609, 0x2be96, -409, 164, -16, 64, -16, 16),     # followers
        (670, 0x2fb16, -387, 208, -75, 75, -91, 91),
        (749, 0x348a5, 345, -52, -59, 53, -265, -185),   # combat
    ),
    'interactionmode': (
        (11, 0xee05, -441, -217, -125, 488, -240, 75),   # interaction list
        (60, 0x11cad, 364, -195, -117, 156, -331, -167),
        (119, 0x155de, -1, -255, -261, 251, -129, 151),
        (446, 0x2c7e7, 19, -19, -538, 512, -256, 256),   # ruler panel
        (580, 0x35465, 119, 31, -512, 512, -542, 482),   # weapon panel
        (982, 0x4e9b8, 0, 400, -365, 365, -36, 36),      # crowd interest
        (1000, 0x4fc56, 300, 510, -16, 86, -188, 75),
        (1014, 0x5099d, 0, 400, -256, 256, -16, 88),
        (1050, 0x52a12, 0, 400, -256, 256, -16, 129),
        (1086, 0x54a7f, 0, 400, -16, 126, -36, 105),
        (1168, 0x59ba2, 0, -264, -512, 512, -64, 135),
    ),
}


def fit_widget(zoom, x, y, left, right, bottom, top):
    # The 1280-unit square fits any portrait tile with the margin reserved
    # by portrait_scale. Move an edge widget inward before reducing its zoom.
    half = 638  # also allow for rounding of the asset coordinates above
    zoom = min(zoom, 2 * half / (right - left), 2 * half / (top - bottom))
    fitted_x = min(max(x, -half - left * zoom), half - right * zoom)
    fitted_y = min(max(y, -half - bottom * zoom), half - top * zoom)
    return fitted_x - x, fitted_y - y, zoom


def fit_hud_widgets(updated, scene, extension, menu_scale):
    if scene == 'hud':
        # The tutorial and subtitle bars already span the tile. Give bigger
        # type and wrapped lines extra height without widening either bar.
        for index, bgf_position in ((286, 0x17eed), (687, 0x30c93)):
            sy_at = bgf_position+56 if extension == 'bgf' else 0x30+index*0x60+40
            sy, = struct.unpack_from('>f', updated, sy_at)
            struct.pack_into('>f', updated, sy_at, sy * menu_scale/100)
    gauge_top = None
    for index, position, *bounds in HUD_WIDGETS.get(scene, ()):
        dx, dy, zoom = fit_widget(menu_scale / 100, *bounds)
        if scene == 'hud' and index == 509:
            # The slider is 220 units below the relationship pivot and its
            # artwork extends 16 units above its centre.
            gauge_top = bounds[1] + dy + (-220 + 16) * zoom
        if scene == 'hud' and index == 536:
            # SingleBox has its own pivot. Keep the whole nameplate above the
            # slider, with an 8-unit gutter; the disposition stays underneath.
            name_bottom = bounds[1] + dy + bounds[4] * zoom
            dy += max(0, gauge_top + 8 * zoom - name_bottom)
        if extension == 'bgf':
            offsets = (position, position + 8, position + 48, position + 56)
        else:
            base = 0x30 + index * 0x60
            offsets = (base + 12, base + 16, base + 36, base + 40)
        x, y, sx, sy = [struct.unpack_from('>f', updated, off)[0] for off in offsets]
        for off, value in zip(offsets, (x + dx, y + dy, sx * zoom, sy * zoom)):
            struct.pack_into('>f', updated, off, value)


def scene_nodes(scene):
    """Yield the planar world transform of each compiled Gameface object."""
    tree = []
    count, = struct.unpack_from('>I', scene, 36)
    for index in range(count):
        base = 0x30 + index * 0x60
        parent, object_id, kind = struct.unpack_from('>iIB', scene, base)
        x, y = struct.unpack_from('>2f', scene, base+12)
        angle, sx, sy = struct.unpack_from('>3f', scene, base+32)
        # Propagate the planar transform through nested groups and rotated icons.
        a, b, c, d, px, py = tree[parent] if parent >= 0 else (1, 0, 0, 1, 0, 0)
        px, py = px + a*x + c*y, py + b*x + d*y
        co, si = math.cos(angle), math.sin(angle)
        ax, ay = sx*(a*co+c*si), sx*(b*co+d*si)
        bx, by = sy*(c*co-a*si), sy*(d*co-b*si)
        tree.append((ax, ay, bx, by, px, py))
        yield base, object_id, kind, tree[-1]


def menu_frame_limits(scene, zoom):
    # Adjust only quads reaching a viewport edge. Controls keep their zoom.
    changes = {}
    for base, object_id, kind, transform in scene_nodes(scene):
        ax, ay, bx, by, px, py = transform
        sx, sy = struct.unpack_from('>2f', scene, base+36)
        if kind != 2:
            continue
        x1, y1, _, x2, y2, _ = struct.unpack_from('>6f', scene, base+60)
        # Keep the original pivot. A symmetric envelope also covers mirrored
        # quads and backgrounds whose light or shadow is offset from centre.
        edge = 638 / zoom
        if abs(px) >= edge or abs(py) >= edge:
            continue  # animated off-stage objects keep their native placement
        half_x = max(abs(x1), abs(x2))
        half_y = max(abs(y1), abs(y2))
        width, height = abs(ax)*half_x + abs(bx)*half_y, abs(ay)*half_x + abs(by)*half_y
        fit_x = min(1., (edge-abs(px))/width) if width else 1.
        fit_y = min(1., (edge-abs(py))/height) if height else 1.
        if fit_x < 1 or fit_y < 1:
            if abs(ay) + abs(bx) > 0.0001:
                fit_x = fit_y = min(fit_x, fit_y)
            changes[object_id] = (base + 36, sx*fit_x, sy*fit_y)
    return changes


def fit_menu_frames(updated, extension, changes):
    for object_id, (offset, sx, sy) in changes.items():
        if extension == 'bsg':
            struct.pack_into('>2f', updated, offset, sx, sy)
            continue
        # Mesh identifier, BGF kind and number of key/value properties.
        prefix = struct.pack('>IBB', object_id, 1, 1)
        for match in re.finditer(re.escape(prefix), updated):
            start = match.end()
            count, = struct.unpack_from('>I', updated, start)
            if not 10 <= count <= 32:
                continue
            props = {key: start+8+j*8 for j, (key, _) in enumerate(
                struct.iter_unpack('>2I', updated[start+4:start+4+8*count]))}
            if 0x9c65440c in props and 0x9c66444b in props:
                struct.pack_into('>f', updated, props[0x9c65440c], sx)
                struct.pack_into('>f', updated, props[0x9c66444b], sy)
                break
        else:
            raise ValueError('Gameface menu mesh')


def text_width_limits(compiled):
    limits = {}
    for _, object_id, kind, transform in scene_nodes(compiled):
        if kind != 5:
            continue
        ax, ay, _, _, x, y = transform
        if abs(x) >= 638 or abs(y) >= 638:
            continue  # inactive world markers and animated alerts
        unit = 1280 * max(1., math.hypot(ax, ay))
        left, right = 638 + x, 638 - x
        widths = (right/unit, 2*min(left, right)/unit, left/unit)
        # Round inward on the same grid in both scene formats.
        limits[object_id] = tuple(math.floor(w*256)/256 if w >= 1/256 else w for w in widths)
    return limits


def bound_text_boxes(updated, text_bounds):
    # Update the authored version of the same text width and enable wrapping
    # where a cell has to be narrowed. Localised text is measured by the game.
    for match in re.finditer(rb'(.{4})\x04\x01\0\0\0([\x20-\x50])', updated, re.DOTALL):
        object_id = int.from_bytes(match[1], 'big')
        if object_id not in text_bounds:
            continue
        pos = match.end()
        props = {key: pos + 8*i + 4 for i, (key, _) in enumerate(
            struct.iter_unpack('>2I', updated[pos:pos+8*match[2][0]]))}
        if 0x996b7105 not in props or 0x88ba002a not in props or 0x2134b04c not in props:
            continue
        alignment, = struct.unpack_from('>I', updated, props[0x88ba002a])
        width, = struct.unpack_from('>f', updated, props[0x996b7105])
        limit = text_bounds[object_id][alignment]
        if width > limit:
            struct.pack_into('>f', updated, props[0x996b7105], limit)
            struct.pack_into('>I', updated, props[0x2134b04c], 1)


# LowerElements.InteractionMenuScrollableList reuses three Title fields and
# a fourth while scrolling. The stock single-line fields abbreviate at 160
# design pixels (200 on the outgoing row), even on a wide enough viewport.
DIALOGUE_TITLES = {19: 0xf01c, 21: 0xf265, 39: 0xf82e, 60: 0xff0d}  # BGF boxwidth
# The rounded cap is painted inside the button mesh. Reserve its inset at
# the start of every line and keep the existing right edge for wrapping.
DIALOGUE_TEXT_INSET = 32
DIALOGUE_WIDTH = (320 - DIALOGUE_TEXT_INSET) / 1280
DIALOGUE_ROW_HEIGHT = 1.75


def wrap_dialogue_fonts(data):
    pattern = (rb'(?m)^TEXT\r\n(\d+)\r\n[^\r\n]*\r\n'
               rb'([01])\r\n(\d+)\r\n[.\d]+\r\n([.\d]+)\r\n[012](?=\r\n)')

    def replace(match):
        if int(match[1]) not in DIALOGUE_TITLES:
            return match[0]
        # All rows start at the same left margin, including the outgoing one.
        return (match[0][:match.start(2)-match.start()] + b'1\r\n' + match[3] +
                f'\r\n{DIALOGUE_WIDTH}\r\n'.encode() + match[4] + b'\r\n0')

    return re.sub(pattern, replace, data)


def fit_dialogue_rows(data, extension):
    # Stock row meshes and click regions are 100 units wide before scaling.
    # Extend them towards Quit, keeping the original left edge and a gutter.
    def adjust(index, bgf_offset, bsg_field, *, add=0., scale=1.):
        offset = bgf_offset if extension == 'bgf' else 0x30 + index*0x60 + bsg_field
        old, = struct.unpack_from('>f', data, offset)
        struct.pack_into('>f', data, offset, old*scale + add)

    # Increase row spacing and the height of the artwork together. Keep the
    # native text aspect and give the Select prompt some room above row one.
    adjust(12, 0xef03, 16, add=-18)
    adjust(12, 0xef33, 40, scale=DIALOGUE_ROW_HEIGHT)
    for index, position in ((14, 0xf07c), (16, 0xf2c5), (22, 0xf88e), (29, 0xff6d)):
        adjust(index, position+0x80, 40, scale=1/DIALOGUE_ROW_HEIGHT)
        if index != 14:
            adjust(index, position, 12, add=DIALOGUE_TEXT_INSET)
    # ButtonMask is anchored at the left edge of its 100-unit quad. Its
    # authored position places that edge; the compiled +50 compensates the
    # -50 mesh pivot. Moving either as a centred quad clips the first words.
    # The outgoing Title has the same two-stage placement (pivot -37).
    if extension == 'bgf':
        struct.pack_into('>f', data, 0xf07c, -107. + DIALOGUE_TEXT_INSET)
        struct.pack_into('>f', data, 0xf084, 3.)
        struct.pack_into('>f', data, 0x10575, -48.)  # before all three row backings
        # Apply the Buttons group's vertical stretch about its original y=-10.
        adjust(35, 0x1057d, 16, scale=DIALOGUE_ROW_HEIGHT,
               add=-18 + 10*(DIALOGUE_ROW_HEIGHT-1))
    adjust(35, 0x105a5, 36, add=2.08)  # grow to the right from the left anchor
    adjust(35, 0x105ad, 40, scale=DIALOGUE_ROW_HEIGHT)
    for index, position, extra in ((18, 0xf4a1, 160), (20, 0xf671, 160),
                                   (24, 0xfa6a, 160), (25, 0xfb88, 160), (27, 0xfd50, 160),
                                   (31, 0x10151, 160), (32, 0x1027f, 160), (34, 0x10447, 160),
                                   (37, 0x10735, 208)):
        adjust(index, position, 12, add=extra/2)
        adjust(index, position+48, 36, add=extra/100)
    # The scroll hit region uses an ordinary centred quad.
    adjust(37, 0x1073d, 16, add=-55*(DIALOGUE_ROW_HEIGHT-1))
    adjust(37, 0x1076d, 40, scale=DIALOGUE_ROW_HEIGHT)
    if extension == 'bgf':
        for width_at in DIALOGUE_TITLES.values():
            struct.pack_into('>f', data, width_at, DIALOGUE_WIDTH)
            struct.pack_into('>I', data, width_at+0x18, 0)    # left alignment
            struct.pack_into('>I', data, width_at+0x120, 1)   # paragraph mode
            struct.pack_into('>I', data, width_at+0x170, 0)   # truncate


def portrait_scene(original, kind, menu_scale, frames=None, text_bounds=None):
    updated = bytearray(original)
    for position, stock in PORTRAIT_TRANSFORMS[kind]:
        if struct.unpack_from('>f', original, position)[0] != stock:
            raise ValueError(kind)
        value = -8192.0 if kind.startswith('hud.') else menu_scale / 100
        struct.pack_into('>f', updated, position, value)
    scene, extension = kind.split('.')
    if scene == 'interactionmode':
        fit_dialogue_rows(updated, extension)
    if menu_scale > 100:
        fit_hud_widgets(updated, scene, extension, menu_scale)
        if frames:
            fit_menu_frames(updated, extension, frames)
    if menu_scale > 100 and extension == 'bgf' and scene in MENU_FONT_COUNTS:
        count = 0
        for match in re.finditer(POINT_SIZE, original):
            offset = match.end()
            if original[offset+4:offset+8] != TEXT_RED:
                raise ValueError(kind + ' point size')
            points, = struct.unpack_from('>f', original, offset)
            struct.pack_into('>f', updated, offset, (points * menu_scale + 50) // 100)
            count += 1
        if text_bounds:
            bound_text_boxes(updated, text_bounds)
        if count != MENU_FONT_COUNTS[scene]:
            raise ValueError(kind + ' text records')
    return updated


def pack_page(page, fixed_size):
    encoder = zlib.compressobj(9)
    chunk = encoder.compress(page) + encoder.flush(zlib.Z_SYNC_FLUSH)
    spare = 32768 - len(chunk)
    if spare < 0:
        raise ValueError('Fable III (32 KiB)')
    if fixed_size:
        # Non-final pages start at fixed physical boundaries. Pad their
        # sync-flush with empty DEFLATE blocks, as in the original archive.
        sixes = spare % 5
        if spare < 6 * sixes:
            raise ValueError('Fable III (32 KiB)')
        chunk += bytes.fromhex('02000000ffff') * sixes
        chunk += bytes.fromhex('000000ffff') * ((spare - 6*sixes) // 5)
    return chunk


def patched_bank(name, header, data, value, menu_scale=0, nearby_voice=False):
    if hashlib.sha256(header).hexdigest() != BANKS[name]:
        raise ValueError(name + '.bnk')
    if name == 'guiscripts':
        if value not in TEXT_SCALE or menu_scale not in (0, *PORTRAIT_MENU_SCALE):
            raise ValueError('Gameface scale')
        entries = [HUD_FONTS] if value != 100 and not menu_scale else []
        if menu_scale:
            entries.extend(PORTRAIT_TARGETS)
        if menu_scale > 100:
            entries.extend(PORTRAIT_OPTIONS)
    else:
        entries = list(CAMERA_ENTRIES[name]) if value else []
        if nearby_voice:
            entries.append(speech.MANAGERS[name])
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
    # Compiled meshes supply the local bounds for both scene formats.
    frames = {}
    text_bounds = {}
    for kind, record, digest in entries:
        if menu_scale <= 100 or not kind.endswith('.bsg'):
            continue
        offset, length, packed, blocks = struct.unpack_from('>4I', index, record+4)
        if blocks != 1 or length > 256*1024 or offset + packed > len(data):
            raise ValueError(kind)
        scene = zlib.decompressobj().decompress(data[offset:offset+packed], length+1)
        if len(scene) != length or hashlib.sha256(scene).hexdigest() != digest:
            raise ValueError(kind)
        scene_name = kind.split('.')[0]
        if scene_name not in HUD_WIDGETS:
            frames[scene_name] = menu_frame_limits(scene, menu_scale/100)
        layout = portrait_scene(scene, kind, menu_scale, frames.get(scene_name))
        text_bounds[scene_name] = text_width_limits(layout)
    for kind, record, digest in entries:
        offset, length, packed, blocks, page_length = struct.unpack_from('>5I', index, record+4)
        if not (blocks and (blocks - 1)*32768 < packed <= blocks*32768
                and offset + packed <= len(data) and 0 < page_length <= length):
            raise ValueError(name + '.bnk.dat')
        chunks = [data[start:min(start+32768, offset+packed)]
                  for start in range(offset, offset+packed, 32768)]
        sizes = struct.unpack_from('>' + 'I'*blocks, index, record+20)
        if sum(sizes) != length:
            raise ValueError(name + '.bnk')
        # Menu point sizes also occur on later pages. Verify the complete
        # scene, including properties that straddle a compression boundary.
        whole_scene = kind.endswith('.bgf') and kind.split('.')[0] in MENU_FONT_COUNTS
        count = blocks if whole_scene else 1
        pages = [zlib.decompressobj().decompress(chunk, size+1)
                 for chunk, size in zip(chunks[:count], sizes)]
        original = b''.join(pages)
        if (tuple(map(len, pages)) != sizes[:count]
                or hashlib.sha256(original).hexdigest() != digest):
            raise ValueError(name + '.bnk.dat')
        if kind == 'nearby-speech':
            updated = speech.script_manager(original, name == 'gamescripts_r')
        elif kind == 'hud.lua':
            updated = original + b'\n' + Path(__file__).with_name('fable3-corner-panel.lua').read_bytes()
        elif kind == 'fonts':
            updated = scale_fonts(original, value)
        elif kind.endswith('.fac'):
            scene_name = kind.split('.')[0]
            updated = scale_fonts(original, menu_scale, MENU_FONT_COUNTS[scene_name], text_bounds.get(scene_name))
            if scene_name == 'interactionmode':
                updated = wrap_dialogue_fonts(updated)
        elif kind in PORTRAIT_TRANSFORMS:
            scene_name = kind.split('.')[0]
            updated = portrait_scene(original, kind, menu_scale, frames.get(scene_name), text_bounds.get(scene_name))
        else:
            updated = camera_fov(original, kind, value, name == 'gamescripts_r')
        if blocks == 1:
            chunks[0] = pack_page(updated, False)
            struct.pack_into('>I', index, record+20, len(updated))
            length = len(updated)
        else:
            if len(updated) != len(original):
                raise ValueError(name + ' (page size)')
            cursor = 0
            for number, page in enumerate(pages):
                end = sum(sizes[:number+1])
                fixed_size = number < blocks-1
                if updated[cursor:end] != page:
                    while True:
                        try:
                            chunks[number] = pack_page(updated[cursor:end], fixed_size)
                            break
                        except ValueError:
                            # A wider range of font widths can make a full
                            # scene page less compressible than the original.
                            if not whole_scene or not fixed_size or end-cursor <= 1024:
                                raise
                            end -= 1024
                struct.pack_into('>I', index, record+20+4*number, end-cursor)
                cursor = end
        result.extend(bytes(-len(result) % 16))
        struct.pack_into('>3I', index, record+4, len(result), length, sum(map(len, chunks)))
        result.extend(b''.join(chunks))
    rebuilt = bytearray(header[:9])
    encoder = zlib.compressobj(9)
    for position in range(0, len(index), 65536):
        page = index[position:position+65536]
        packed_page = encoder.compress(page) + encoder.flush(zlib.Z_FULL_FLUSH)
        rebuilt.extend(struct.pack('>2I', len(packed_page), len(page)) + packed_page)
    struct.pack_into('>I', rebuilt, 0, len(rebuilt))
    return bytes(rebuilt), bytes(result)


def mount_display(directory, fov, text_scale, menu_scale=0, nearby_voice=False):
    # Keep both camera builds in one transaction. An unavailable camera bank
    # must not disable custom fonts, or vice versa.
    groups = []
    if fov or nearby_voice:
        groups.append({'gamescripts': fov, 'gamescripts_r': fov})
    if text_scale != 100 or menu_scale:
        groups.append({'guiscripts': text_scale})
    for banks in groups:
        try:
            mount_banks(directory, banks, menu_scale, nearby_voice)
        except (OSError, ValueError, subprocess.SubprocessError, zlib.error) as error:
            print(tr('Fable III : archive {p0} ignorée ({p1}).',
                     p0=', '.join(banks), p1=error), flush=True)


def mount_banks(directory, selected, menu_scale=0, nearby_voice=False):
    root = child(directory, 'data')
    mounts = []
    with tempfile.TemporaryDirectory(prefix='fable-display-') as tmp:
        for name, value in selected.items():
            paths = [child(root, name + extension) for extension in ('.bnk', '.bnk.dat')]
            for path, limit in zip(paths, (65536, 8*1024**2)):
                if not path.is_file() or path.is_symlink() or path.stat().st_size > limit:
                    raise ValueError(path.name)
            header = paths[0].read_bytes()
            contents = patched_bank(name, header, paths[1].read_bytes(), value, menu_scale, nearby_voice)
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
