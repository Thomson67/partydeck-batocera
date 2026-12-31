"""Small non-interactive X11 name tags, independent from the mixer's focus."""

import ctypes as C
import re

DEFAULT_STYLE = "white"
STYLES = {
    "white": "Blanc sans fond",
    "black": "Noir sans fond",
    "dark": "Blanc sur fond sombre",
    "light": "Noir sur fond clair",
}
HIDDEN = "Masqué"


def style_label(cfg):
    return STYLES[cfg["badge_style"]] if cfg["badge"] else HIDDEN


def cycle_style(cfg, step):
    choices = (*STYLES, None)
    current = cfg["badge_style"] if cfg["badge"] else None
    choice = choices[(choices.index(current) + step) % len(choices)]
    cfg["badge"] = choice is not None
    if choice is not None:
        cfg["badge_style"] = choice


def speakers(status):
    if not status["local"].get("badge", True) or not status["connected"]:
        return ()
    return tuple(
        p["name"] for p in status["people"] if p["talking"] and not p["muted"] and p["volume"]
    )


def placement(screen, count):
    x, y, w, h = screen
    row = min(max(24, round(h * 0.034)), 56)
    width = min(round(w * 0.185), round(row * 7.7))
    return (x + round(w * 0.68), y + round(h * 0.024), width, row * min(3, count))


def render(pg, names, size, style=DEFAULT_STYLE):
    width, height = size
    row = height // min(3, len(names))
    image = pg.Surface(size, pg.SRCALPHA, 32)
    solid = style in ("dark", "light")
    white = style in ("white", "dark")
    ink, edge = ((255, 255, 255), (0, 0, 0)) if white else ((0, 0, 0), (255, 255, 255))
    accent = (88, 237, 196) if white else (0, 112, 99)
    if solid:
        image.fill((13, 25, 40) if white else (240, 246, 250))
    pg.font.init()
    font = pg.font.SysFont("DejaVu Sans", round(row * 0.52), bold=True)
    for i, name in enumerate(names[:3]):
        top = i * row
        if i and solid:
            divider = (51, 72, 88) if white else (188, 206, 214)
            pg.draw.line(image, divider, (0, top), (width - 1, top))
        for j, bar in enumerate([0.21, 0.51, 0.36, 0.15]):
            rect = pg.Rect(
                round(row * (0.26 + 0.12 * j)),
                top + round(row * (1 - bar) / 2),
                max(2, row // 14),
                round(row * bar),
            )
            if not solid:
                pg.draw.rect(image, edge, rect.inflate(2, 2), border_radius=2)
            pg.draw.rect(image, accent, rect, border_radius=2)
        if i == 2 and len(names) > 3:
            name += "  +" + str(len(names) - 3)
        text = font.render(name, True, ink)
        maxwidth = max(1, width - row)
        if text.get_width() > maxwidth:
            text = pg.transform.smoothscale(text, (maxwidth, text.get_height()))
        x, y = round(row * 0.8), top + (row - text.get_height()) // 2
        if not solid:
            stroke = font.render(name, True, edge)
            if stroke.get_size() != text.get_size():
                stroke = pg.transform.smoothscale(stroke, text.get_size())
            radius = max(1, round(row / 28))
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)):
                image.blit(stroke, (x + dx * radius, y + dy * radius))
        image.blit(text, (x, y))
    return image


class Rectangle(C.Structure):
    _fields_ = [("x", C.c_short), ("y", C.c_short), ("width", C.c_ushort), ("height", C.c_ushort)]


def bounds(raw, width, height):
    """X11 depth 24 ignores alpha. Clip to the visible runs, even without a compositor."""
    alpha = raw[3::4]
    if alpha.count(255) == width * height:
        return (Rectangle * 1)(Rectangle(0, 0, width, height))
    runs = [
        Rectangle(span.start(), y, span.end() - span.start(), 1)
        for y in range(height)
        for span in re.finditer(rb"[\x80-\xff]+", alpha[y * width : (y + 1) * width])
    ]
    return (Rectangle * len(runs))(*runs)


class Attributes(C.Structure):
    _fields_ = [(f"a{i}", C.c_ulong) for i in range(4)] + [
        ("bit_gravity", C.c_int),
        ("win_gravity", C.c_int),
        ("backing_store", C.c_int),
        ("backing_planes", C.c_ulong),
        ("backing_pixel", C.c_ulong),
        ("save_under", C.c_int),
        ("event_mask", C.c_long),
        ("do_not_propagate_mask", C.c_long),
        ("override_redirect", C.c_int),
        ("colormap", C.c_ulong),
        ("cursor", C.c_ulong),
    ]


class Tags:
    """Override-redirect avoids activation. The empty input shape passes clicks through."""

    def __init__(self, screen):
        self.screen = screen
        self.names = ()
        self.style = DEFAULT_STYLE
        self.wid = 0
        self.display = None

    def init(self):
        x = self.x = C.CDLL("libX11.so.6")
        shape = self.shape = C.CDLL("libXext.so.6")
        self.libc = C.CDLL(None)
        p, w, i = C.c_void_p, C.c_ulong, C.c_int
        for lib, name, result, *args in [
            (x, "XOpenDisplay", p, C.c_char_p),
            (x, "XCloseDisplay", i, p),
            (x, "XDefaultRootWindow", w, p),
            (x, "XDefaultScreen", i, p),
            (x, "XDefaultVisual", p, p, i),
            (x, "XDefaultDepth", i, p, i),
            (x, "XCreateSimpleWindow", w, p, w, i, i, i, i, i, w, w),
            (x, "XChangeWindowAttributes", i, p, w, w, p),
            (x, "XStoreName", i, p, w, C.c_char_p),
            (x, "XMapRaised", i, p, w),
            (x, "XUnmapWindow", i, p, w),
            (x, "XResizeWindow", i, p, w, i, i),
            (x, "XCreateImage", p, p, p, i, i, i, p, i, i, i, i),
            (x, "XDefaultGC", p, p, i),
            (x, "XPutImage", i, p, w, p, p, i, i, i, i, i, i),
            (x, "XDestroyImage", i, p),
            (x, "XFlush", i, p),
            (shape, "XShapeCombineRectangles", None, p, w, i, i, i, p, i, i, i),
            (self.libc, "malloc", p, C.c_size_t),
            (self.libc, "free", None, p),
        ]:
            fn = getattr(lib, name)
            fn.argtypes, fn.restype = args, result
        d = self.display = x.XOpenDisplay(None)
        if not d:
            raise OSError("no X11 display")
        n = self.number = x.XDefaultScreen(d)
        if x.XDefaultDepth(d, n) != 24:
            raise OSError("unsupported X11 depth")
        left, top, width, height = placement(self.screen, 1)
        self.wid = x.XCreateSimpleWindow(
            d, x.XDefaultRootWindow(d), left, top, width, height, 0, 0, 0x0D1928
        )
        x.XChangeWindowAttributes(d, self.wid, 1 << 9, C.byref(Attributes(override_redirect=1)))
        x.XStoreName(d, self.wid, b"PartyDeck Speakers")
        shape.XShapeCombineRectangles(d, self.wid, 2, 0, 0, None, 0, 0, 0)

    def update(self, names, style=DEFAULT_STYLE):
        if names == self.names and (not names or self.style == style):
            return
        self.names, self.style = names, style
        if not names:
            self.x.XUnmapWindow(self.display, self.wid)
            self.x.XFlush(self.display)
            return
        if not self.display:
            self.init()
        import pygame as pg

        x, d, n = self.x, self.display, self.number
        _, _, w, h = placement(self.screen, len(names))
        raw = pg.image.tostring(render(pg, names, (w, h), style), "BGRA")
        rects = bounds(raw, w, h)
        data = self.libc.malloc(len(raw))
        if not data:
            raise MemoryError
        C.memmove(data, raw, len(raw))
        image = x.XCreateImage(d, x.XDefaultVisual(d, n), 24, 2, 0, data, w, h, 32, w * 4)
        if not image:
            self.libc.free(data)
            raise OSError("no X11 image")
        try:
            x.XResizeWindow(d, self.wid, w, h)
            # ShapeBounding clips pixels. ShapeInput stays empty for every style.
            self.shape.XShapeCombineRectangles(d, self.wid, 0, 0, 0, rects, len(rects), 0, 0)
            x.XMapRaised(d, self.wid)
            x.XPutImage(d, self.wid, x.XDefaultGC(d, n), image, 0, 0, 0, 0, w, h)
            x.XFlush(d)
        finally:
            x.XDestroyImage(image)

    def close(self):
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None
