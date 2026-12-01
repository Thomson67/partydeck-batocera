/*
 * Compatibility fix for PartyDeck's Gamescope 55626e9 with wlroots 0.20.
 * Build with wlroots d783533489e1f75d6886c2ab5c5960090ef268f8 and the Wayland
 * and Pixman headers:
 * cc -O2 -Wall -Wextra -Werror -fPIC -shared -fvisibility=hidden \
 *    -DWLR_USE_UNSTABLE <include flags> cursor-release.c -o cursor-release.so
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <wlr/types/wlr_compositor.h>

_Static_assert(offsetof(struct wlr_surface, role) == 0x2b8,
               "wlr_surface role offset must match the bundled runtime");

static struct wlr_texture *(*next_get_texture)(struct wlr_surface *);
static void (*send_frame_done)(struct wlr_surface *, const struct timespec *);
static pthread_once_t resolve_symbols = PTHREAD_ONCE_INIT;
static pthread_once_t report_active = PTHREAD_ONCE_INIT;

static void resolve(void)
{
    next_get_texture = dlsym(RTLD_NEXT, "wlr_surface_get_texture");
    send_frame_done = dlsym(RTLD_NEXT, "wlr_surface_send_frame_done");
}

static void log_active(void)
{
    fputs("[PartyDeck Gamescope] Cursor buffer queue bypass active.\n", stderr);
}

__attribute__((visibility("default")))
struct wlr_texture *wlr_surface_get_texture(struct wlr_surface *surface)
{
    pthread_once(&resolve_symbols, resolve);
    if (!next_get_texture)
        return NULL;

    if (surface->role && send_frame_done &&
            strcmp(surface->role->name, "wl_pointer-cursor") == 0) {
        Dl_info caller;
        if (dladdr(__builtin_return_address(0), &caller)) {
            const char *basename = strrchr(caller.dli_fname, '/');
            basename = basename ? basename + 1 : caller.dli_fname;
            if (strcmp(basename, "gamescope-kbm") == 0) {
                /*
                 * This Gamescope reads the X11 cursor with XFixes. Its only
                 * call here is from xwayland_surface_commit, which would
                 * retain the Wayland cursor buffer in the unassociated queue.
                 * Keep wlroots' regular ownership and complete frame callbacks.
                 */
                struct timespec now;
                if (clock_gettime(CLOCK_MONOTONIC, &now) == 0)
                    send_frame_done(surface, &now);
                pthread_once(&report_active, log_active);
                return NULL;
            }
        }
    }

    return next_get_texture(surface);
}
