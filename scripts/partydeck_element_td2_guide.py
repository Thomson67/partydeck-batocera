"""Two controller diagrams for the Element TD 2 profile, drawn on demand."""
import partydeck_element_td2 as pad
from partydeck_i18n import tr

SIZE = (1920, 1080)
INK = (9, 18, 33)
WHITE = (244, 249, 255)
MUTED = (171, 194, 215)
CYAN = (90, 229, 243)
GOLD = (255, 199, 98)
TABS = ((1130, 49, 350, 78), (1490, 49, 360, 78))
CLOSE = (1530, 971, 320, 80)
BUTTON_COLORS = {'A': (161, 231, 82), 'B': (255, 117, 109),
                 'X': (91, 195, 255), 'Y': (255, 219, 81)}


def _binding(button, shifted):
    return (pad.LB_BUTTONS if shifted else pad.BUTTONS)[getattr(pad, button)]


def tower_name(button, shifted):
    name = pad.BUILD_TOWERS.get(_binding(button, shifted).removeprefix('KEY_'))
    return tr(name) if name else None


def command(button, shifted):
    """Use the same physical button bindings as the Pad2Key event loop."""
    key = _binding(button, shifted)
    if key == 'BTN_LEFT':
        return tr('Clic gauche')
    if key == 'BTN_RIGHT':
        return tr('Clic droit')
    if key == 'KEY_SPACE':
        return tr('Espace')
    return tr('Touche {p0}', p0=key.removeprefix('KEY_'))


def view_symbol(pg, surface, center, unit, fill):
    """Xbox View (Select), shared by the controls diagram and in-game HUD."""
    x, y = center
    for dx, dy in ((-13, -10), (-5, -4)):
        box = pg.Rect(x + dx*unit, y + dy*unit, 18*unit, 14*unit)
        pg.draw.rect(surface, fill, box)
        pg.draw.rect(surface, INK, box, 3*unit, border_radius=2*unit)


def render(pg, controller, shifted, back=None):
    """Draw at 16:9 so the callouts and their targets always scale together."""
    surface = pg.Surface(SIZE, depth=32)
    surface.fill(INK)
    draw = pg.draw
    accent = GOLD if shifted else CYAN
    fonts = {}

    def text(label, x, y, size=34, color=WHITE, align='midleft', bold=False):
        if (size, bold) not in fonts:
            fonts[size, bold] = pg.font.SysFont('DejaVu Sans', size, bold=bold)
        glyph = fonts[size, bold].render(label, True, color)
        surface.blit(glyph, glyph.get_rect(**{align: (x, y)}))

    def badge(label, rect, color, size=28):
        area = pg.Rect(rect)
        draw.rect(surface, color, area, border_radius=area.h//2 if len(label) == 1 else 12)
        if label == 'SELECT':
            view_symbol(pg, surface, (area.x + 23, area.centery), 1, color)
            area.x += 38
            area.width -= 38
            size = 22
        text(label, *area.center, size, INK, 'center', True)

    text('PARTYDECK    /    PAD2KEY', 70, 53, 24, accent, bold=True)
    text('Element TD 2', 66, 111, 58, bold=True)
    for index, (area, title) in enumerate(zip(TABS, (tr('Commandes'), tr('Avec LB')))):
        active = index == shifted
        draw.rect(surface, accent if active else (26, 43, 62), area, border_radius=16)
        text(f'0{index+1}   {title}', *pg.Rect(area).center, 32, INK if active else MUTED, 'center', True)
    draw.line(surface, (49, 73, 97), (70, 169), (1850, 169), 2)
    draw.line(surface, accent, (70, 169), (252, 169), 4)

    # Keep the 1536x1024 controller artwork aligned with the line endpoints.
    surface.blit(pg.transform.smoothscale(controller, (1056, 704)), (432, 203))

    def callout(label, action, y, route, right=False, detail=None, click_action=None):
        color = BUTTON_COLORS.get(label, GOLD if label == 'LB' else accent)
        points = [(1504 if right else 416, y), *route]
        draw.lines(surface, INK, False, points, 7)
        draw.lines(surface, accent, False, points, 3)
        draw.circle(surface, INK, points[-1], 11)
        draw.circle(surface, accent, points[-1], 8)
        draw.circle(surface, INK, points[-1], 3)
        x = 1530 if right else 70
        width = 60 if len(label) == 1 else 134 if label == 'SELECT' else 94
        if shifted and right:
            badge('LB', (x, y-28, 69, 56), GOLD)
            text('+', x+91, y, 32, WHITE, 'center', True)
            x += 112
            width = 66
        badge(label, (x, y-29, width, 58), color, 25 if len(label) > 2 else 31)
        text(action, x+width+18, y-14 if detail else y, 30, bold=True)
        if detail:
            text(detail, x+width+18, y+24, 26, MUTED)
        if click_action:
            text(click_action, x+width+18, y+62, 26, accent, bold=True)

    if shifted:
        callout('LB', tr('Maintenir'), 308, [(530, 308), (569, 295), (647, 295)])
        text(tr('Maintenez LB'), 70, 492, 35, GOLD, bold=True)
        text(tr('et appuyez sur un'), 70, 550, 34)
        text(tr('bouton à droite.'), 70, 600, 34)
        callout('R3', tower_name('R3', True), 828, [(1282, 828), (1140, 686)], True,
                command('R3', True))
    else:
        callout('LT', tr('Dézoomer'), 220, [(538, 220), (562, 242), (635, 242)])
        callout('LB', tr('Raccourcis'), 308, [(530, 308), (569, 295), (647, 295)])
        callout('START', tr('Échap'), 398,
                [(527, 398), (587, 338), (1006, 338), (1031, 363), (1031, 428)])
        callout('SELECT', command('SELECT', False), 496,
                [(508, 496), (642, 362), (864, 362), (889, 387), (889, 428)],
                detail=tr('Table des tours'))
        callout('L3', tr('Curseur'), 610, [(480, 610), (623, 467)],
                detail=tr('Clic') + ' → ' + command('L3', False), click_action=tr('Vendre'))
        callout('✚', tr('Flèches'), 754, [(513, 754), (643, 624), (741, 624)])
        callout('RT', tr('Zoomer'), 220, [(1382, 220), (1358, 242), (1284, 242)], True)
        callout('R3', tr('Curseur'), 828, [(1282, 828), (1140, 686)], True,
                tr('Clic') + ' → ' + command('R3', False), click_action=tr('Améliorer'))

    # Order the labels by their physical positions so the lines never cross.
    for button, y, route in (
            ('RB', 308, [(1390, 308), (1351, 295), (1274, 295)]),
            ('Y', 406, [(1380, 406), (1363, 389), (1273, 389)]),
            ('B', 504, [(1415, 504), (1371, 460), (1341, 460)]),
            ('A', 602, [(1371, 602), (1300, 531), (1273, 531)]),
            ('X', 700, [(1325, 700), (1160, 535), (1160, 507)])):
        name = tower_name(button, shifted)
        key = command(button, shifted)
        callout(button, name or key, y, route, True, detail=key if name else None)

    draw.line(surface, (49, 73, 97), (70, 952), (1850, 952), 2)
    if back:
        text('←   →', 70, 1011, 32, accent, bold=True)
        text(tr('Changer de page'), 202, 1011, 30)
        draw.rect(surface, (26, 43, 62), CLOSE, border_radius=16)
        text(back + '   ·   ' + tr('Retour'), *pg.Rect(CLOSE).center, 30, WHITE, 'center', True)
    else:
        text(tr('Repères Xbox'), 70, 1011, 30, MUTED)
        text('02 / 02' if shifted else '01 / 02', 1850, 1011, 30, accent, 'midright', True)
    return surface


class Guide:
    def __init__(self, pg, base):
        self.pg = pg
        self.pad = pg.image.load(str(base / 'assets/element-td2-pad.png')).convert_alpha()
        self.shifted = False

    def draw(self, screen, back):
        frame = render(self.pg, self.pad, self.shifted, back)
        area = frame.get_rect().fit(screen.get_rect())
        screen.fill(INK)
        screen.blit(self.pg.transform.smoothscale(frame, area.size), area)

    def click(self, screen, position):
        area = self.pg.Rect((0, 0), SIZE).fit(screen.get_rect())
        point = tuple((v - start) * size // length
                      for v, start, size, length in zip(position, area.topleft, SIZE, area.size))
        for index, tab in enumerate(TABS):
            if self.pg.Rect(tab).collidepoint(point):
                self.shifted = bool(index)
        return self.pg.Rect(CLOSE).collidepoint(point)
