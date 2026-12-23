// Optional private BOIII v3.1.0 plugin for PartyDeck's native 2+2.
// No four-seat patches. Same controller callback and session layout as
// Local Splitscreen 2.8.0. All roster access stays on the game's thread.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <MinHook.h>
#include "native_routes.h"

_Static_assert(sizeof(PdRoute) == 16 && sizeof(void *) == 8, "BOIII x64");
enum {
    POOL = 0x155FD410, STRIDE = 0x66828, ACTIVE = 0x40,
    CLIENTS = 0xf8, ROW = 0x30, LIMIT = 18,
    ID = 0x410, PRIVATE = 0x4e0, GAME = 0x500, END = 0x520,
    CONTROLLER_UPDATE = 0x1e19ae0, NETWORK_MODE = 0x1edb7f0
};
static uint8_t *base;
static void (*update)(int);
static PdPlayer players[2];
static DWORD thread;

static int writable(uint8_t *ptr, size_t size)
{
    MEMORY_BASIC_INFORMATION region;
    if (!VirtualQuery(ptr, &region, sizeof(region)) || region.State != MEM_COMMIT ||
        (region.Protect & PAGE_GUARD) || !(region.Protect & (PAGE_READWRITE |
        PAGE_EXECUTE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_WRITECOPY))) return 0;
    size_t off = (uintptr_t)ptr - (uintptr_t)region.BaseAddress;
    return off < region.RegionSize && size <= region.RegionSize - off;
}

// Never infer a GAME route from its slot. Only the exact ActiveClient
// shared with our local PRIVATE can be updated by this PC.
static int in_game(uint8_t *client, uint64_t id)
{
    uint8_t *session = base + POOL + STRIDE;
    if (!*(uint32_t *)(session + ACTIVE)) return 0;
    int matches = 0;
    for (int j = 0; j < LIMIT; ++j) {
        uint64_t *row = (uint64_t *)(session + CLIENTS + j * ROW);
        if (row[0] == id && (uint8_t *)row[1] == client) ++matches;
    }
    return matches == 1;
}

static void check_pair(int controller)
{
    update(controller);
    if (controller != 0) return;
    if (!thread) thread = GetCurrentThreadId();
    if (thread != GetCurrentThreadId() || ((int (*)(void))(base + NETWORK_MODE))() != 1) return;
    uint8_t *session = base + POOL;
    if (!*(uint32_t *)(session + ACTIVE)) return;
    uint8_t *clients[2] = {0};
    PdPlayer pending[2] = {players[0], players[1]};
    for (int j = 0; j < LIMIT; ++j) {
        uint64_t *row = (uint64_t *)(session + CLIENTS + j * ROW);
        if (!row[0]) continue;
        uint8_t *p = (uint8_t *)row[1];
        if (!p || !writable(p + ID, END - ID) || *(uint64_t *)(p + ID) != row[0] ||
            p[PRIVATE] != 1) return;
        PdRoute route;
        memcpy(&route, p + PRIVATE + 4, sizeof(route));
        if (!pd_remember(pending, row[0], &route) || clients[route.slot]) return;
        clients[route.slot] = p;
    }
    if (!clients[0]) return;
    memcpy(players, pending, sizeof(players));
    for (int i = 0; i < 2; ++i) {
        uint8_t *p = clients[i];
        if (!p) continue;
        uint64_t id = *(uint64_t *)(p + ID);
        pd_restore(&players[i], id, p + PRIVATE);
        if (p[GAME] == 1 && in_game(p, id)) pd_restore(&players[i], id, p + GAME);
    }
}

__declspec(dllexport) const char *p_name(void) { return "PartyDeck LAN native pair"; }
__declspec(dllexport) void post_unpack(void)
{
    base = (uint8_t *)GetModuleHandleW(NULL);
    if (!base || ((IMAGE_DOS_HEADER *)base)->e_magic != IMAGE_DOS_SIGNATURE) return;
    const IMAGE_NT_HEADERS64 *nt = (const void *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC ||
        nt->OptionalHeader.CheckSum != 0x06531394 || nt->OptionalHeader.SizeOfImage < 0x156ce320) return;
    static const unsigned char mode[] = {0x8B,0x05,0x26,0x2B,0x7F,0x13,0xC3};
    static const unsigned char tick[] = {0x48,0x8B,0xC4,0x55,0x41,0x54};
    void *target = base + CONTROLLER_UPDATE;
    if (memcmp(base + NETWORK_MODE, mode, sizeof(mode)) || memcmp(target, tick, sizeof(tick))) return;
    HMODULE self;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,
                            (LPCSTR)&check_pair, &self)) return;
    if (MH_Initialize() != MH_OK ||
        MH_CreateHook(target, (void *)check_pair, (void **)&update) != MH_OK) return;
    MH_EnableHook(target);
}
