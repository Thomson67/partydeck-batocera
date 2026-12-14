"""Xbox shortcut graphics for the private Element TD 2 HUD."""
from struct import pack, pack_into, unpack_from
from typing import NamedTuple

import partydeck_element_td2 as pad
from partydeck_element_td2_guide import BUTTON_COLORS, CYAN, GOLD, INK, WHITE, view_symbol
from partydeck_element_td2_ui import ENTRY, MAX_SCENE, Rect, object_table, objects, scene_rects


BUILD_BUTTONS = {'Button', *(f'Button ({n})' for n in range(1, len(pad.BUILD_TOWERS)))}
ELEMENT_BUTTONS = {f'Button ({n})' for n in range(1, len(pad.ELEMENTS) + 1)}
UPGRADE_ACTIONS = {'ButtonSell': 'X', 'ButtonUpgrade': 'U'}


class Shortcut(NamedTuple):
    letter: str
    ident: int
    label: Rect
    x: int
    y: int


def _children(data, rect):
    n, = unpack_from('<I', data, rect.start + 52)
    if n > 64:
        raise ValueError('unexpected shortcut child count')
    children = []
    for i in range(n):
        file_id, child = unpack_from('<iq', data, rect.start + 56 + 12 * i)
        if file_id or not child or child in children:
            raise ValueError('invalid shortcut child')
        children.append(child)
    return children


def _shortcut(data, rects, ident, letter, y):
    """Locate only the shortcut text. The tower table uses a wide centred label."""
    labels = [i for i in _children(data, rects[ident])
              if i in rects and rects[i].name == 'ShortcutKey' and rects[i].parent == ident]
    if len(labels) != 1:
        raise ValueError('ambiguous tower shortcut')
    key = rects[labels[0]]
    box = unpack_from('<10f', data, key.box_start)
    if letter == 'SPACE':
        expected = (.5, 1., .5, 1., 0., -17., 70., 20., .5, .5)
        x = 0
    else:
        expected = (1., 1., 1., 1., -20., -20., 20., 20., .5, .5)
        x = -25
    if not all(abs(a - b) <= .01 for a, b in zip(box, expected)):
        raise ValueError('unsupported shortcut anchor')
    children = _children(data, key)
    texts = [rects[i] for i in children if i in rects and rects[i].name in ('Text (1)', 'Text')]
    if (len(texts) != 1 or texts[0].parent != labels[0] or not 0 < texts[0].sx <= 1.01
            or any(i not in rects or rects[i].name == 'PartyDeckPad' for i in children)):
        raise ValueError('unknown shortcut text')
    return Shortcut(letter, labels[0], texts[0], x, y)


def _upgrade_shortcuts(data, rects, group):
    # Unity's duplicate names do not identify elements. The selection panel
    # presents the same left-to-right sequence as the middle of the build bar.
    elements = []
    actions = {}
    for ident in _children(data, rects[group]):
        button = rects.get(ident)
        if not button or button.parent != group:
            continue
        if button.name in UPGRADE_ACTIONS:
            actions.setdefault(button.name, []).append(ident)
        elif button.name.startswith('Button ('):
            elements.append(ident)

    slots = [(ids[0], UPGRADE_ACTIONS[name]) for name, ids in actions.items() if len(ids) == 1]
    if len(elements) == len(pad.ELEMENTS) and {rects[i].name for i in elements} == ELEMENT_BUTTONS:
        # Layout groups store equal X positions and arrange children in
        # sibling order. For explicitly placed buttons use their X positions.
        positions = {rects[i].x for i in elements}
        if len(positions) == len(elements):
            elements.sort(key=lambda i: rects[i].x)
        if len(positions) in (1, len(elements)):
            slots.extend(zip(elements, pad.ELEMENTS))
    # If the row is incomplete or ambiguous, keep its original letters.
    # A missing shortcut must never shift the remaining element prompts.
    for ident, letter in slots:
        try:
            yield _shortcut(data, rects, ident, letter, 12)
        except ValueError:
            continue


def _shortcuts(data):
    """Resolve the construction bar and the optional selected tower panel."""
    rects = scene_rects(data)
    strips = []
    upgrades = []
    for ident, rect in rects.items():
        if rect.name not in ('BuildButtonList', 'UpgradeButtonList'):
            continue
        bg = rects.get(rect.parent)
        root = bg and rects.get(bg.parent)
        if not root or bg.name != 'BG':
            continue
        if (root.name, bg.width, rect.name) == ('UIBuildButton', 1230, 'BuildButtonList'):
            strips.append(ident)
        elif (root.name, rect.name) == ('UITowerSelect', 'UpgradeButtonList'):
            upgrades.append(ident)
    if len(strips) != 1:
        raise ValueError('unknown build bar')
    strip = strips[0]
    towers = {}
    tables = []
    for ident in _children(data, rects[strip]):
        button = rects.get(ident)
        if not button or button.parent != strip:
            raise ValueError('invalid build slot')
        if button.name == 'Button_TowerTable':
            tables.append(ident)
            continue
        if button.name not in BUILD_BUTTONS:
            continue
        if not all(abs(v - 90.) <= .01 for v in unpack_from('<2f', data, button.box_start + 24)):
            raise ValueError('unexpected tower dimensions')
        if button.name in towers:
            raise ValueError('duplicate build slot')
        towers[button.name] = ident
    if towers.keys() != BUILD_BUTTONS:
        raise ValueError('unexpected tower shortcuts')
    slots = [_shortcut(data, rects, ident, letter, 20)
             for letter, ident in zip(pad.BUILD_TOWERS, towers.values())]
    if len(tables) == 1:
        try:
            slots.append(_shortcut(data, rects, tables[0], 'SPACE', 17))
        except ValueError:
            print('PartyDeck Element TD 2: original tower table shortcut', flush=True)
    if len(upgrades) == 1:
        try:
            slots.extend(_upgrade_shortcuts(data, rects, upgrades[0]))
        except ValueError:
            print('PartyDeck Element TD 2: original tower selection shortcuts', flush=True)
    return slots


def bindings():
    """Match HUD letters to the same tower shortcuts as Pad2Key."""
    shortcuts = {}
    for label in ('A', 'B', 'X', 'Y', 'RB', 'L3', 'R3', 'SELECT'):
        for layer, prefix in ((pad.BUTTONS, ()), (pad.LB_BUTTONS, ('LB',))):
            key = layer.get(getattr(pad, label), '')
            if key.startswith('KEY_'):
                shortcuts[key[4:]] = prefix + (label,)
    return shortcuts


def badge(pg, buttons):
    """Draw a high-contrast prompt in a single 90-unit slot, without a display."""
    unit = 3
    width = 90 * unit
    height = 38 * unit
    canvas = pg.Surface((width, height), pg.SRCALPHA)
    if buttons == ('SELECT',):
        area = pg.Rect(21*unit, 2*unit, 48*unit, 34*unit)
        pg.draw.rect(canvas, INK, area, border_radius=8*unit)
        pg.draw.rect(canvas, CYAN, area.inflate(-4*unit, -4*unit), border_radius=6*unit)
        view_symbol(pg, canvas, area.center, unit, CYAN)
        return canvas
    if len(buttons) == 2:
        pg.draw.rect(canvas, INK, (27*unit, 11*unit, 36*unit, 16*unit))
        pg.draw.rect(canvas, WHITE, (40*unit, 18*unit, 10*unit, 2*unit))
        pg.draw.rect(canvas, WHITE, (44*unit, 14*unit, 2*unit, 10*unit))
    centers = (19, 71) if len(buttons) == 2 else (45,)
    for button, center in zip(buttons, centers):
        face = button in BUTTON_COLORS
        fill = BUTTON_COLORS.get(button, GOLD if button == 'LB' else WHITE)
        edge = pg.Rect(0, 0, 38*unit, (38 if face else 31)*unit)
        edge.center = (center*unit, height // 2)
        for margin, color in ((0, INK), (2, fill)):
            box = edge.inflate(-2*margin*unit, -2*margin*unit)
            pg.draw.rect(canvas, color, box, border_radius=(20 if face else 7)*unit)
        font = pg.font.SysFont('DejaVu Sans', (26 if face else 19)*unit, bold=True)
        glyph = font.render(button, True, INK)
        bounds = glyph.get_bounding_rect()
        canvas.blit(glyph, (edge.centerx - bounds.w // 2, edge.centery - bounds.h // 2), bounds)
    return canvas


def _texture(pg, surface):
    """Unity 2021.3 Texture2D. Embed one bottom-up RGBA32 level in the copy."""
    w, h = surface.get_size()
    pixels = pg.image.tostring(surface, 'RGBA', True)
    return (pack('<I12s', 12, b'PartyDeckPad') +
            pack('<iI6i', -1, 0, w, h, len(pixels), 0, 4, 1) +
            pack('<4i', 0, 0, 1, 2) +                  # 2D, no streaming
            pack('<2if3i', 1, 1, 0., 1, 1, 1) +        # bilinear, clamp
            pack('<4I', 0, 1, 0, len(pixels)) +        # sRGB
            pixels + bytes(16))                        # empty StreamingInfo


def _graphics(data, records):
    # Prefer RawImage with an ordinary UV rectangle. Some builds only use
    # uGUI Image. Identify that class by local Sprite links and its fill
    # fields. Never reuse callbacks, materials or sprites from the game.
    raw, images = set(), set()
    for row, start, length, kind in records.values():
        if (kind != 114 or length not in (116, 132) or data[start+28:start+32] != bytes(4)
                or data[start+84:start+88] != bytes(4) or data[start+16:start+28] == bytes(12)):
            continue
        signature = ENTRY.unpack_from(data, row)[3], bytes(data[start+16:start+28])
        external, asset = unpack_from('<iq', data, start + 88)
        if length == 116 and data[start+100:start+116] == pack('<4f', 0, 0, 1, 1):
            if external or not asset or (asset in records and records[asset][3] in (28, 84)):
                raw.add(signature)
        elif (length == 132 and not external and asset in records and records[asset][3] == 213
              and data[start+108:start+116] == pack('<If', 4, 1.)):
            images.add(signature)
    if len(raw) == 1:
        return (*raw.pop(), True)
    if len(images) == 1:
        return (*images.pop(), False)
    raise ValueError('unknown HUD image template')


def _image(owner, script, resource, uv):
    # Graphic.m_RaycastTarget = false. No material override, no callbacks.
    graphic = (pack('<iqI', 0, owner, 1) + script + bytes(16) +
               pack('<4f', 1, 1, 1, 1) + bytes(20) + pack('<IIiq', 1, 0, 0, resource))
    if uv:
        return graphic + pack('<4f', *uv)
    return graphic + pack('<IBB2xIfIIIf', 0, 0, 1, 4, 1., 1, 0, 0, 1.)


def _sprite(atlas, uv, width):
    """Full-rect Sprite with a single quad and no packing, bones or collision."""
    x, y, w, h = uv
    area = (x * width, y * 128, w * width, h * 128)
    a, b = area[2] / 200, area[3] / 200
    header = (pack('<I12s4f', 12, b'PartyDeckPad', *area) + bytes(24)
              + pack('<3fII', 100, .5, .5, 0, 0) + bytes(40))
    mesh = (_ptr(atlas) + _ptr(0) + pack('<II', 0, 1)
            + pack('<6I6f', 0, 6, 0, 0, 0, 4, 0, 0, 0, a, b, 0)
            + pack('<I6H', 12, 0, 1, 2, 2, 1, 3))
    # Four vertices with float XYZ and UV0. No other vertex channels.
    channels = bytes((0, 0, 0, 3)) + bytes(12) + bytes((0, 12, 0, 2)) + bytes(36)
    vertices = pack('<2I', 4, 14) + channels + pack('<I', 80)
    for s, t in ((0, 0), (0, 1), (1, 0), (1, 1)):
        vertices += pack('<5f', a if s else -a, b if t else -b, 0., x + s*w, y + t*h)
    uv_transform = (100., area[0] + area[2]/2, 100., area[1] + area[3]/2)
    return (header + mesh + vertices + pack('<I4f', 0, *area) + bytes(16)
            + pack('<I5fII', 0, *uv_transform, 1., 0, 0))


def _atlas(keys):
    import pygame as pg
    try:
        pg.font.init()
        controls = bindings()
        atlas = pg.Surface((288 * len(keys), 128), pg.SRCALPHA)
        regions = {}
        for i, key in enumerate(keys):
            slot = badge(pg, controls[key])
            x = i * 288 + 9
            atlas.blit(slot, (x, 7))
            regions[key] = (x / atlas.get_width(), 7/128, slot.get_width()/atlas.get_width(), 114/128)
        return _texture(pg, atlas), regions, atlas.get_width()
    except pg.error as error:
        raise ValueError('could not draw controller prompts') from error


def _append(data, entries, replacements):
    """Append local assets, retaining every original path ID and body offset."""
    types, count_at, count, table, base = object_table(data)
    split = table + count * ENTRY.size
    metadata, = unpack_from('>I', data, 20)
    if not split <= metadata + 48 <= base:
        raise ValueError('invalid asset metadata')
    # Keep the byte alignment of the body and every field after the table.
    extra = len(entries) * ENTRY.size
    shift = (extra + 15) & ~15
    out = bytearray(data[:split])
    out.extend(bytes(extra))
    out.extend(data[split:base])
    out.extend(bytes(shift - extra))
    out.extend(data[base:])
    last = max(ident for ident, *_ in objects(data))
    for row, blob in replacements:
        # A parent RectTransform grows by one child reference. Relocate just
        # its record, leaving the IDs in scripts and prefab references intact.
        out.extend(bytes(-len(out) % 8))
        pack_into('<qI', out, row + 8, len(out) - base - shift, len(blob))
        out.extend(blob)
    for index, (ident, type_index, blob) in enumerate(entries):
        if not last < ident < 2**63 or not 0 <= type_index < len(types):
            raise ValueError('invalid local asset')
        last = ident
        out.extend(bytes(-len(out) % 8))
        ENTRY.pack_into(out, split + index * ENTRY.size, ident, len(out) - base - shift,
                        len(blob), type_index)
        out.extend(blob)
    if len(out) > MAX_SCENE:
        raise ValueError('HUD size limit exceeded')
    pack_into('>IQQ', out, 20, metadata + extra, len(out), base + shift)
    pack_into('<I', out, count_at, count + len(entries))
    return out


def _ptr(ident):
    return pack('<iq', 0, ident)


def controller_hud(data):
    """Create non-interactive graphics inside the existing shortcut objects."""
    slots = _shortcuts(data)
    records = {ident: rec for ident, *rec in objects(data)}
    types = object_table(data)[0]
    image_type, script, raw = _graphics(data, records)
    texture_type, go_type, rect_type, renderer_type = (types.index(t) for t in (28, 1, 224, 222))
    renderers = {length for _, _, length, kind in records.values() if kind == 222}
    if renderers not in ({13}, {16}):
        raise ValueError('unknown CanvasRenderer')
    renderer_flags = bytes([1]) + bytes(renderers.pop() - 13)
    # Construction and upgrades share the same six element graphics.
    texture, regions, width = _atlas(dict.fromkeys(slot.letter for slot in slots))
    atlas = max(records) + 1
    entries = [(atlas, texture_type, texture)]
    replacements = []
    sprites = {}
    for letter, ident, _, x, y in slots:
        uv = regions[letter]
        resource = atlas
        if not raw:
            if letter not in sprites:
                sprites[letter] = atlas + len(entries)
                entries.append((sprites[letter], types.index(213), _sprite(atlas, uv, width)))
            resource = sprites[letter]
        # Centre on the upper edge. Keep the gameplay icon and click area.
        owner = atlas + len(entries)
        transform, renderer, graphic = owner + 1, owner + 2, owner + 3
        go = (pack('<I', 3) + _ptr(transform) + _ptr(renderer) + _ptr(graphic)
              + pack('<II12sHB', 5, 12, b'PartyDeckPad', 0, 1))
        icon = (_ptr(owner) + pack('<4f3f3fI', 0, 0, 0, 1, x, y, 0, 1, 1, 1, 0)
                + _ptr(ident) + pack('<10f', .5, .5, .5, .5, x, y, 90, 38, .5, .5))
        entries.extend(((owner, go_type, go), (transform, rect_type, icon),
                        (renderer, renderer_type, _ptr(owner) + renderer_flags),
                        (graphic, image_type, _image(owner, script, resource, uv if raw else None))))
        # Preserve text objects for the game's own shortcut refresh logic.
        # Only the transform of the original letter is hidden.
        row, start, size, _ = records[ident]
        end_children = start + size - 52
        n, = unpack_from('<I', data, start + 52)
        parent = (data[start:start+52] + pack('<I', n + 1) + data[start+56:end_children]
                  + _ptr(transform) + data[end_children:start+size])
        replacements.append((row, parent))
    out = _append(data, entries, replacements)
    shift = object_table(out)[4] - object_table(data)[4]
    for slot in slots:
        pack_into('<2f', out, slot.label.start + 40 + shift, 0, 0)
    return out, len(slots)
