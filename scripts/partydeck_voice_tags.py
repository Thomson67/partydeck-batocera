"""Small non-interactive X11 name tags, independent from the mixer's focus."""

import ctypes as C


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


def render(pg, names, size):
    width, height = size
    row = height // min(3, len(names))
    image = pg.Surface(size)
    image.fill((13, 25, 40))
    pg.font.init()
    font = pg.font.SysFont("DejaVu Sans", round(row * 0.52), bold=True)
    for i, name in enumerate(names[:3]):
        top = i * row
        if i:
            pg.draw.line(image, (51, 72, 88), (0, top), (width - 1, top))
        for j, bar in enumerate([0.21, 0.51, 0.36, 0.15]):
            pg.draw.rect(
                image,
                (88, 237, 196),
                (
                    round(row * (0.28 + 0.11 * j)),
                    top + round(row * (1 - bar) / 2),
                    max(2, row // 14),
                    round(row * bar),
                ),
                border_radius=2,
            )
        if i == 2 and len(names) > 3:
            name += "  +" + str(len(names) - 3)
        text = font.render(name, True, (245, 250, 255))
        maxwidth = max(1, width - row)
        if text.get_width() > maxwidth:
            text = pg.transform.smoothscale(text, (maxwidth, text.get_height()))
        image.blit(text, (round(row * 0.8), top + (row - text.get_height()) // 2))
    return image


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

    def update(self, names):
        if names == self.names:
            return
        self.names = names
        if not names:
            self.x.XUnmapWindow(self.display, self.wid)
            self.x.XFlush(self.display)
            return
        if not self.display:
            self.init()
        import pygame as pg

        x, d, n = self.x, self.display, self.number
        _, _, w, h = placement(self.screen, len(names))
        raw = pg.image.tostring(render(pg, names, (w, h)), "BGRA")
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
            x.XMapRaised(d, self.wid)
            x.XPutImage(d, self.wid, x.XDefaultGC(d, n), image, 0, 0, 0, 0, w, h)
            x.XFlush(d)
        finally:
            x.XDestroyImage(image)

    def close(self):
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None
