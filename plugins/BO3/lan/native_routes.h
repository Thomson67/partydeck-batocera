// Native BOIII LAN. PRIVATE is local even when GAME belongs to the other PC.
// In particular, both PCs can have a player with network slot 1.
#pragma once
#include <stdint.h>
#include <string.h>

enum { PD_LOOPBACK = 2, PD_RAWIP = 3 };
typedef struct {
    uint32_t address;
    uint16_t port, padding;
    int32_t type, slot;
} PdRoute;
typedef struct {
    uint64_t id;
    PdRoute local;
} PdPlayer;

// Learn from a known-good PRIVATE entry only. Never infer the address from
// an array index or another seat, including after a sign-out or a new ID.
static int pd_remember(PdPlayer saved[2], uint64_t id, const PdRoute *route)
{
    int i = route->slot;
    if (!id || (i != 0 && i != 1) || id == saved[1 - i].id) return 0;
    if (!saved[i].id) {
        if (route->type != PD_LOOPBACK || route->port != i) return 0;
        saved[i].id = id;
        saved[i].local = *route;
    }
    return saved[i].id == id && (route->type == PD_RAWIP ||
        (route->type == PD_LOOPBACK && route->port == i));
}

static int pd_restore(const PdPlayer *saved, uint64_t id, uint8_t *info)
{
    if (!id || saved->id != id || info[0] != 1) return 0;
    PdRoute route;
    memcpy(&route, info + 4, sizeof(route));
    if (route.type != PD_RAWIP || route.slot != saved->local.slot) return 0;
    memcpy(info + 4, &saved->local, sizeof(route));
    return 1;
}
