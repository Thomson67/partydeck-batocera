/* Local split-screen compatibility for Most Wanted 2005 PC v1.3. */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <stdbool.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>

#define GAME_BASE          0x00400000u
#define GAME_FLOW          0x00925e90u
#define FRONTEND           0x0091cadcu
#define KEYBOARD_CAPTURE   0x0091d8c4u
#define GAME_WINDOW        0x00982bf4u

#define LAN_BEGIN_JOIN     0x00792bf0u
#define LAN_CONNECT_THUNK  0x00862176u
#define LAN_PORT           9900
#define RACE_PORT          3658

/* Official September 12 Widescreen Fix. The installer checks the file hash. */
#define WSF_SIZE           0x00235000u
#define WSF_MODE_LIST      0x001f3c94u
#define WSF_MODE_INDEX     0x001f29e0u
#define WSF_DIMENSIONS     0x001f39e8u

#define FE_SET_POSITION    0x005b8190u
#define MINIMAP_VTABLE     0x008a2040u
#define MINIMAP_UPDATE     0x0059db50u

typedef void (__cdecl *Frame)(int);
typedef void (__cdecl *VideoDefaults)(void);
typedef bool (__thiscall *BeginJoin)(void *, const char *, uint16_t, uint32_t);
typedef int (WSAAPI *Connect)(SOCKET, const struct sockaddr *, int);
typedef int (WSAAPI *SendTo)(SOCKET, const char *, int, int, const struct sockaddr *, int);
typedef int (WSAAPI *RecvFrom)(SOCKET, char *, int, int, struct sockaddr *, int *);
typedef void (__thiscall *SetPosition)(void *, const float *, bool);
typedef void (__thiscall *MinimapUpdate)(void *, void *);
typedef struct { int width, height, refresh; } Mode;

static uintptr_t code_start, code_end, image_end;
static VideoDefaults game_video_defaults;
static Frame game_frame;
static const char server_list[] = "UI_PC_LAN_ServerSelect.fng";
static int requested_width, requested_height;
static BOOL create_server;
static DWORD last_poll, server_list_since;
static DWORD host_key_pressed_at;
static BOOL server_requested, host_key_down;
static unsigned local_lan_player;
static atomic_uint joined_lan_player;
static Connect game_connect;
static SendTo game_sendto;
static RecvFrom game_recvfrom;
static atomic_uint race_socket = INVALID_SOCKET;
static atomic_bool race_reply;
static atomic_uint direct_links;
static MinimapUpdate game_minimap_update;
static uintptr_t widescreen_hud;
static HMODULE instance;

static void report(const char *message)
{
    DWORD written;
    WriteFile(GetStdHandle(STD_ERROR_HANDLE), message, lstrlenA(message), &written, NULL);
}

static BOOL read_memory(uintptr_t address, void *data, size_t size)
{
    return address >= 0x10000 &&
        ReadProcessMemory(GetCurrentProcess(), (void *)address, data, size, NULL);
}

static uintptr_t read_word(uintptr_t address)
{
    uint32_t value;
    return read_memory(address, &value, sizeof(value)) ? value : 0;
}

/* '?' stands for a relocation or an instruction's variable operand. */
static uintptr_t find_code(const char *bytes, const char *mask)
{
    size_t length = lstrlenA(mask);
    uintptr_t result = 0;
    for (uintptr_t address = code_start; address + length <= code_end; address++) {
        size_t offset = 0;
        while (offset < length && (mask[offset] == '?' ||
               ((const char *)address)[offset] == bytes[offset]))
            offset++;
        if (offset == length) {
            if (result)
                return 0;
            result = address;
        }
    }
    return result;
}

static BOOL patch_branch(uintptr_t address, unsigned char opcode, uintptr_t target)
{
    DWORD protection;
    if (!VirtualProtect((void *)address, 5, PAGE_EXECUTE_READWRITE, &protection))
        return FALSE;
    unsigned char *code = (void *)address;
    code[0] = opcode;
    uint32_t displacement = target - (address + 5);
    memcpy(code + 1, &displacement, sizeof(displacement));
    FlushInstructionCache(GetCurrentProcess(), code, 5);
    VirtualProtect(code, 5, protection, &protection);
    return TRUE;
}

static void *copy_prologue(uintptr_t address, size_t length)
{
    unsigned char *code = VirtualAlloc(NULL, length + 5, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!code)
        return NULL;
    memcpy(code, (const void *)address, length);
    code[length] = 0xe9;
    uint32_t displacement = address + length - ((uintptr_t)code + length + 5);
    memcpy(code + length + 1, &displacement, sizeof(displacement));
    DWORD protection;
    if (!VirtualProtect(code, length + 5, PAGE_EXECUTE_READ, &protection)) {
        VirtualFree(code, 0, MEM_RELEASE);
        return NULL;
    }
    FlushInstructionCache(GetCurrentProcess(), code, length + 5);
    return code;
}

static BOOL executable_address(uintptr_t address)
{
    MEMORY_BASIC_INFORMATION memory;
    return VirtualQuery((void *)address, &memory, sizeof(memory)) && memory.State == MEM_COMMIT &&
        (memory.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) &&
        !(memory.Protect & PAGE_GUARD);
}

static unsigned private_lan_player(const char *address)
{
    static const char prefix[] = "192.168.247.1";
    char name[sizeof("192.168.247.11")];
    if (!read_memory((uintptr_t)address, name, sizeof(name)) ||
        memcmp(name, prefix, sizeof(prefix) - 1) || name[sizeof(name) - 1] != '\0')
        return 0;
    char player = name[sizeof(prefix) - 1];
    return player >= '1' && player <= '8' ? 10 + (unsigned)(player - '0') : 0;
}

static bool __thiscall begin_lan_join(void *session, const char *address, uint16_t port, uint32_t timeout)
{
    unsigned peer = port == LAN_PORT ? private_lan_player(address) : 0;
    atomic_store(&race_socket, INVALID_SOCKET);
    atomic_store(&race_reply, false);
    atomic_store(&direct_links, 0);
    atomic_store_explicit(&joined_lan_player, peer == local_lan_player ? 0 : peer, memory_order_relaxed);
    return ((BeginJoin)LAN_BEGIN_JOIN)(session, address, port, timeout);
}

static int WSAAPI connect_lan_peer(SOCKET socket, const struct sockaddr *address, int size)
{
    static const unsigned char loopback[4] = {127, 0, 0, 1};
    static const unsigned char port[2] = {LAN_PORT >> 8, LAN_PORT & 255};
    struct sockaddr_in target;
    unsigned peer = atomic_load_explicit(&joined_lan_player, memory_order_relaxed);
    /* Make the local driver join the same TCP listener through its private
     * IPv4 address, so the lobby can publish a routable endpoint to peers.
     * The remote race target stays unset for a local join. */
    unsigned destination = peer ? peer : local_lan_player;
    if (!destination || size != sizeof(target) ||
        !read_memory((uintptr_t)address, &target, sizeof(target)) || target.sin_family != AF_INET ||
        memcmp(&target.sin_port, port, sizeof(port)) || memcmp(&target.sin_addr, loopback, sizeof(loopback)))
        return game_connect(socket, address, size);

    int type, length = sizeof(type);
    if (getsockopt(socket, SOL_SOCKET, SO_TYPE, (char *)&type, &length) != 0 ||
        length != sizeof(type) || type != SOCK_STREAM)
        return game_connect(socket, address, size);
    unsigned char private_address[4] = {192, 168, 247, (unsigned char)destination};
    memcpy(&target.sin_addr, private_address, sizeof(private_address));
    report(peer ? "PartyDeck NFSMW: using the original private LAN peer for the redirect.\n"
                : "PartyDeck NFSMW: host joining TCP 9900 on its private LAN address.\n");
    return game_connect(socket, (const struct sockaddr *)&target, size);
}

static void report_race(unsigned peer, BOOL reply, BOOL direct)
{
    static const char prefix[] = "PartyDeck NFSMW: race UDP 3658 ";
    char route[] = "J? -> J?. Direct.\n";
    route[1] = '0' + local_lan_player - 10;
    route[7] = '0' + peer - 10;
    if (reply)
        memcpy(route + 3, "<-", 2);
    if (!direct)
        memcpy(route + 9, "\n", 2);
    char message[sizeof(prefix) - 1 + sizeof(route)];
    memcpy(message, prefix, sizeof(prefix) - 1);
    memcpy(message + sizeof(prefix) - 1, route, sizeof(route));
    report(message);
}

/* Report each direction once, including direct guest-to-guest links. */
static void report_direct(uint32_t address, BOOL reply)
{
    unsigned index = ntohl(address) - 0xc0a8f70bu;
    if (index >= 8 || index + 11 == local_lan_player)
        return;
    unsigned bit = 1u << (index + (reply ? 8 : 0));
    if (!(atomic_load(&direct_links) & bit) && !(atomic_fetch_or(&direct_links, bit) & bit))
        report_race(index + 11, reply, TRUE);
}

/* PC 1.3 sends the race host's traffic to localhost even after a remote
 * lobby join. Translate only this game's UDP 3658 socket. Keep the port,
 * payload, other players' addresses and Together's sockets unchanged. */
static int WSAAPI send_race(SOCKET s, const char *data, int length, int flags,
                            const struct sockaddr *address, int size)
{
    struct sockaddr_in target, local;
    unsigned peer = atomic_load(&joined_lan_player);
    if (size != sizeof(target) || !read_memory((uintptr_t)address, &target, sizeof(target)) ||
        target.sin_family != AF_INET || target.sin_port != htons(RACE_PORT))
        return game_sendto(s, data, length, flags, address, size);

    /* A direct probe may be sent before the loopback probe's reply.
     * It must not invalidate a pending translation on this socket. */
    if (!peer || target.sin_addr.s_addr != htonl(INADDR_LOOPBACK)) {
        int sent = game_sendto(s, data, length, flags, address, size);
        if (sent != SOCKET_ERROR)
            report_direct(target.sin_addr.s_addr, FALSE);
        return sent;
    }

    int n = sizeof(local), type, type_size = sizeof(type);
    if (getsockname(s, (struct sockaddr *)&local, &n) || n != sizeof(local) ||
        local.sin_family != AF_INET || local.sin_port != htons(RACE_PORT) ||
        getsockopt(s, SOL_SOCKET, SO_TYPE, (char *)&type, &type_size) ||
        type_size != sizeof(type) || type != SOCK_DGRAM)
        return game_sendto(s, data, length, flags, address, size);

    target.sin_addr.s_addr = htonl(0xc0a8f700u | peer);
    int result = game_sendto(s, data, length, flags, (const struct sockaddr *)&target, size);
    if (result != SOCKET_ERROR && atomic_load(&joined_lan_player) == peer && atomic_exchange(&race_socket, s) != s) {
        atomic_store(&race_reply, false);
        report_race(peer, FALSE, FALSE);
    }
    return result;
}

static int WSAAPI receive_race(SOCKET s, char *data, int length, int flags,
                               struct sockaddr *address, int *size)
{
    int result = game_recvfrom(s, data, length, flags, address, size);
    if (result == SOCKET_ERROR || !address || !size || *size < (int)sizeof(struct sockaddr_in))
        return result;

    struct sockaddr_in *source = (struct sockaddr_in *)address;
    if (source->sin_family != AF_INET || source->sin_port != htons(RACE_PORT))
        return result;
    unsigned peer = atomic_load(&joined_lan_player);
    if (peer && atomic_load(&race_socket) == s &&
        source->sin_addr.s_addr == htonl(0xc0a8f700u | peer)) {
        source->sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (!atomic_exchange(&race_reply, true))
            report_race(peer, TRUE, FALSE);
    } else {
        report_direct(source->sin_addr.s_addr, TRUE);
    }
    return result;
}

/* Only accept unique, resolved imports in the same contiguous Winsock
 * import table as the verified connect slot. Works with ordinal imports. */
static BOOL install_race_redirect(uintptr_t slot, HMODULE winsock)
{
    uintptr_t send = (uintptr_t)GetProcAddress(winsock, "sendto");
    uintptr_t receive = (uintptr_t)GetProcAddress(winsock, "recvfrom");
    uintptr_t tx = 0, rx = 0;
    if (!send || !receive || send == receive)
        return FALSE;
    for (int step = -1; step <= 1; step += 2) {
        for (int i = 1; i <= 128; i++) {
            uintptr_t at = slot + step * i * sizeof(slot);
            if (at < GAME_BASE || at > image_end - sizeof(slot))
                break;
            uintptr_t value = read_word(at);
            if (!value)
                break;
            if (value == send) {
                if (tx)
                    return FALSE;
                tx = at;
            } else if (value == receive) {
                if (rx)
                    return FALSE;
                rx = at;
            }
        }
    }
    if (!tx || !rx)
        return FALSE;
    DWORD tx_protection, rx_protection, unused;
    if (!VirtualProtect((void *)tx, sizeof(tx), PAGE_READWRITE, &tx_protection))
        return FALSE;
    BOOL ready = VirtualProtect((void *)rx, sizeof(rx), PAGE_READWRITE, &rx_protection);
    if (ready) {
        game_sendto = (SendTo)send;
        game_recvfrom = (RecvFrom)receive;
        *(uintptr_t *)rx = (uintptr_t)receive_race;
        *(uintptr_t *)tx = (uintptr_t)send_race;
        VirtualProtect((void *)rx, sizeof(rx), rx_protection, &unused);
    }
    VirtualProtect((void *)tx, sizeof(tx), tx_protection, &unused);
    return ready;
}

static BOOL install_lan_redirect(void)
{
    static const uintptr_t calls[] = {0x00553ab5u, 0x00553afau};
    unsigned char thunk[6];
    if (!read_memory(LAN_CONNECT_THUNK, thunk, sizeof(thunk)) || thunk[0] != 0xff || thunk[1] != 0x25 ||
        !executable_address(LAN_BEGIN_JOIN))
        return FALSE;
    uintptr_t slot;
    memcpy(&slot, thunk + 2, sizeof(slot));
    if (slot < GAME_BASE || slot > image_end - sizeof(slot) || slot % sizeof(slot))
        return FALSE;
    uintptr_t connect_address = read_word(slot);
    HMODULE ws2 = GetModuleHandleA("ws2_32.dll");
    HMODULE wsock = GetModuleHandleA("wsock32.dll");
    if (!connect_address || ((!ws2 || connect_address != (uintptr_t)GetProcAddress(ws2, "connect")) &&
                             (!wsock || connect_address != (uintptr_t)GetProcAddress(wsock, "connect"))))
        return FALSE;
    game_connect = (Connect)connect_address;

    for (unsigned index = 0; index < ARRAYSIZE(calls); index++) {
        uintptr_t site = calls[index];
        unsigned char opcode;
        if (site > image_end - 5 || !read_memory(site, &opcode, sizeof(opcode)) ||
            opcode != 0xe8 || site + 5 + read_word(site + 1) != LAN_BEGIN_JOIN)
            return FALSE;
    }
    DWORD protection;
    if (!VirtualProtect((void *)slot, sizeof(slot), PAGE_READWRITE, &protection))
        return FALSE;
    for (unsigned index = 0; index < ARRAYSIZE(calls); index++) {
        if (!patch_branch(calls[index], 0xe8, (uintptr_t)begin_lan_join)) {
            while (index) {
                --index;
                patch_branch(calls[index], 0xe8, LAN_BEGIN_JOIN);
            }
            VirtualProtect((void *)slot, sizeof(slot), protection, &protection);
            return FALSE;
        }
    }
    *(uintptr_t *)slot = (uintptr_t)connect_lan_peer;
    VirtualProtect((void *)slot, sizeof(slot), protection, &protection);
    if ((wsock && install_race_redirect(slot, wsock)) || (ws2 && install_race_redirect(slot, ws2)))
        report("PartyDeck NFSMW: race UDP 3658 redirect active.\n");
    else
        report("PartyDeck NFSMW: race UDP 3658 redirect unavailable.\n");
    return TRUE;
}

static BOOL supported_widescreen(uintptr_t image)
{
    IMAGE_DOS_HEADER dos;
    IMAGE_NT_HEADERS32 pe;
    return read_memory(image, &dos, sizeof(dos)) && dos.e_magic == IMAGE_DOS_SIGNATURE &&
        dos.e_lfanew >= (LONG)sizeof(dos) && dos.e_lfanew <= 4096 &&
        read_memory(image + dos.e_lfanew, &pe, sizeof(pe)) && pe.Signature == IMAGE_NT_SIGNATURE &&
        pe.OptionalHeader.SizeOfImage == WSF_SIZE && pe.OptionalHeader.CheckSum == 0x0066fd6e;
}

static uintptr_t find_race_hud(void)
{
    static const char race_hud[] = "HUD_SingleRace.fng";
    uintptr_t package = read_word(read_word(read_word(FRONTEND)) + 0xe4);
    for (unsigned i = 0; package && i < 64; i++, package = read_word(package + 8)) {
        char name[sizeof(race_hud)];
        if (read_memory(read_word(package + 0xc), name, sizeof(name)) &&
            !memcmp(name, race_hud, sizeof(name)))
            return package;
    }
    return 0;
}

static uintptr_t find_hud_object(uintptr_t object, uint32_t hash, unsigned type)
{
    for (unsigned i = 0; object && i < 64; i++, object = read_word(object + 4)) {
        if (read_word(object + 0x10) == hash && read_word(object + 0x18) == type)
            return object;
    }
    return 0;
}

static float race_hud_offset(void)
{
    uint32_t dimensions[2];
    if (!widescreen_hud) {
        uintptr_t module = (uintptr_t)GetModuleHandleW(L"NFSMostWanted.WidescreenFix.asi");
        if (!supported_widescreen(module))
            return 0.0f;
        widescreen_hud = module;
    }
    if (!read_memory(widescreen_hud + WSF_DIMENSIONS, dimensions, sizeof(dimensions)) ||
        dimensions[0] < 64 || dimensions[0] > 16384 || dimensions[1] < 64 || dimensions[1] > 16384)
        return 0.0f;
    unsigned width = dimensions[0], height = dimensions[1];
    if (width * 3 >= height * 4)
        return 0.0f;

    /* AutoFitFE scales around the center of the 480-unit canvas. Recover
       the top and bottom margins without changing that scale or the X positions. */
    float offset = 240.0f * ((height * 4.0f) / (width * 3.0f) - 1.0f);
    return offset < 240.0f ? offset : 240.0f;
}

static void position_race_hud(uintptr_t minimap)
{
    static const struct { unsigned parent; uint32_t hash; unsigned type; int direction; } widgets[] = {
        /* Heat indicator and map frames. SetupMinimap positions the tiles. */
        {0, 0xc46a80a9, 5, 1}, {0, 0x382d2fc9, 5, 1}, {0, 0xb0f63386, 5, 1},
        /* Speed, tachometer, nitrous and their surrounding artwork. */
        {1, 0x5164d4ea, 5, 1}, {1, 0x87c38e97, 5, 1},
        {1, 0xedfb6d37, 12, 1}, {1, 0xc5d551b7, 5, 1},
        {1, 0x5df2f5b4, 12, 1}, {1, 0x8991bd54, 5, 1}, {1, 0x941fff09, 5, 1},
        /* Race timing/classification and Speedbreaker. */
        {1, 0x5ed609a1, 5, -1}, {1, 0xb1c5ed0d, 5, -1},
        {1, 0x9afce2b8, 1, -1}, {1, 0x2269d232, 5, -1},
        {2, 0x062743f5, 5, -1}, {2, 0x839e7d77, 1, -1},
    };
    static uintptr_t last_package, last_tiles_data, last_minimap;
    static float applied, base_y[2], positioned_y[2];
    static BOOL reported;

    uintptr_t package = find_race_hud();
    if (!package)
        return;
    uintptr_t root = read_word(package + 0x4c);
    uintptr_t tiles = read_word(minimap + 0x38);
    if (!tiles || read_word(tiles + 0x10) != 0x0f365871 || read_word(tiles + 0x18) != 5)
        return;

    uintptr_t tiles_data = read_word(tiles + 0x2c);
    BOOL same_hud = package == last_package && tiles_data == last_tiles_data;
    float offset = race_hud_offset();
    float previous = same_hud ? applied : 0.0f;
    if (!tiles_data || (offset == 0.0f && previous == 0.0f))
        return;

    /* mMapDefaultPos.y is used for the scrolling tiles. mTrackMapCentre.y
       is the separate origin used when the game places dynamic markers. */
    float *map_y[] = {(float *)(minimap + 0xa0), (float *)(minimap + 0xbc)};
    float current_y[ARRAYSIZE(map_y)];
    for (unsigned i = 0; i < ARRAYSIZE(map_y); i++) {
        if (!read_memory((uintptr_t)map_y[i], &current_y[i], sizeof(float)))
            return;
        if (!same_hud || minimap != last_minimap || current_y[i] != positioned_y[i])
            base_y[i] = current_y[i];
        if (!(base_y[i] > 0.0f && base_y[i] <= 240.0f))
            return;
    }
    uintptr_t arrow = read_word(minimap + 0x90);
    uintptr_t arrow_data = read_word(arrow + 0x2c);
    float arrow_y;
    if (read_word(arrow + 0x10) != 0xdd9ef5ff || read_word(arrow + 0x18) != 1 ||
        read_word(arrow + 0x30) < 0x24 || !read_memory(arrow_data + 0x20, &arrow_y, sizeof(float)))
        return;

    if (offset != previous) {
        uintptr_t left = find_hud_object(root, 0x157c5b37, 5);
        uintptr_t right = find_hud_object(root, 0x5d0101f1, 5);
        uintptr_t middle = find_hud_object(root, 0xab9c1d4d, 5);
        uintptr_t lists[] = {
            read_word(find_hud_object(read_word(left + 0x64), 0x1603009e, 5) + 0x64),
            read_word(find_hud_object(read_word(right + 0x64), 0x5c7a5c8a, 5) + 0x64),
            read_word(middle + 0x64),
        };
        uintptr_t objects[ARRAYSIZE(widgets)];
        for (unsigned i = 0; i < ARRAYSIZE(widgets); i++) {
            uintptr_t object = find_hud_object(lists[widgets[i].parent], widgets[i].hash, widgets[i].type);
            if (!object || !read_word(object + 0x2c) || read_word(object + 0x30) < 0x24)
                return;
            objects[i] = object;
        }
        for (unsigned i = 0; i < ARRAYSIZE(widgets); i++) {
            float delta[3] = {0.0f, (offset - previous) * widgets[i].direction, 0.0f};
            ((SetPosition)FE_SET_POSITION)((void *)objects[i], delta, true);
        }
        if (offset > 0.0f && !reported) {
            report("PartyDeck NFSMW: race HUD anchored for narrow split-screen.\n");
            reported = TRUE;
        }
    }

    for (unsigned i = 0; i < ARRAYSIZE(map_y); i++) {
        positioned_y[i] = base_y[i] + offset;
        if (current_y[i] != positioned_y[i])
            *map_y[i] = positioned_y[i];
    }
    /* Rotation updates leave the local arrow at its authored position. */
    if (arrow_y != positioned_y[1]) {
        *(float *)(arrow_data + 0x20) = positioned_y[1];
        *(uint32_t *)(arrow + 0x1c) |= 0x400000u; /* FE transform dirty */
    }
    last_package = package;
    last_tiles_data = tiles_data;
    last_minimap = minimap;
    applied = offset;
}

static void __fastcall update_minimap(void *minimap, void *unused, void *player)
{
    (void)unused;
    if (read_word(GAME_FLOW) == 6)
        position_race_hud((uintptr_t)minimap);
    game_minimap_update(minimap, player);
}

static BOOL install_race_hud(void)
{
    const uintptr_t slot = MINIMAP_VTABLE + sizeof(uint32_t);
    uintptr_t update = read_word(slot);
    if (slot > image_end - sizeof(uint32_t) || FE_SET_POSITION < code_start || FE_SET_POSITION >= code_end ||
        update != MINIMAP_UPDATE || update < code_start || update >= code_end)
        return FALSE;
    DWORD protection;
    if (!VirtualProtect((void *)slot, sizeof(uint32_t), PAGE_READWRITE, &protection))
        return FALSE;
    game_minimap_update = (MinimapUpdate)update;
    *(uintptr_t *)slot = (uintptr_t)update_minimap;
    VirtualProtect((void *)slot, sizeof(uint32_t), protection, &protection);
    return TRUE;
}

static int *writable_game_index(uintptr_t widescreen)
{
    uintptr_t address = read_word(widescreen + WSF_MODE_INDEX);
    MEMORY_BASIC_INFORMATION memory;
    if (address < GAME_BASE || address > image_end - sizeof(int) ||
        !VirtualQuery((void *)address, &memory, sizeof(memory)) || memory.State != MEM_COMMIT ||
        !(memory.Protect & (PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) ||
        (memory.Protect & PAGE_GUARD) ||
        address + sizeof(int) > (uintptr_t)memory.BaseAddress + memory.RegionSize)
        return NULL;
    return (int *)address;
}

static void __cdecl apply_video_defaults(void)
{
    BOOL starting = read_word(GAME_FLOW) < 3;
    game_video_defaults();
    if (!starting)
        return;

    uintptr_t widescreen = (uintptr_t)GetModuleHandleW(L"NFSMostWanted.WidescreenFix.asi");
    if (!supported_widescreen(widescreen))
        return;
    uintptr_t first = read_word(widescreen + WSF_MODE_LIST);
    uintptr_t last = read_word(widescreen + WSF_MODE_LIST + 4);
    int *index = writable_game_index(widescreen);
    if (!index || !first || last <= first || (last - first) % sizeof(Mode) ||
        last - first > 1024 * sizeof(Mode))
        return;

    /* Graphics detection can replace the loaded preference with mode zero.
       Restore the player mode before the caller applies the video settings. */
    for (uintptr_t current = first; current < last; current += sizeof(Mode)) {
        Mode mode;
        if (!read_memory(current, &mode, sizeof(mode)))
            break;
        if (mode.width == requested_width && mode.height == requested_height) {
            int selected = (int)((current - first) / sizeof(Mode));
            if (*index != selected) {
                *index = selected;
                report("PartyDeck NFSMW: split-screen mode restored after graphics detection.\n");
            }
            return;
        }
    }
    report("PartyDeck NFSMW: split-screen mode unavailable in Widescreen Fix.\n");
}

static BOOL send_host_key(DWORD flags)
{
    INPUT input = {.type = INPUT_KEYBOARD, .ki = {.wVk = '1', .dwFlags = flags}};
    return SendInput(1, &input, sizeof(input)) == 1;
}

static void watch_lan(void)
{
    DWORD now = GetTickCount();
    if (now - last_poll < 100)
        return;
    last_poll = now;
    uintptr_t frontend = read_word(FRONTEND);
    uintptr_t node = read_word(read_word(frontend) + 0xe4);
    char name[sizeof(server_list)];
    for (unsigned index = 0; node && index < 32; index++, node = read_word(node + 8)) {
        if (!read_word(node + 0x20))
            continue;
        if (read_memory(read_word(node + 0xc), name, sizeof(name))) {
            if (!memcmp(name, "MainMenu.fng", sizeof("MainMenu.fng")))
                server_requested = FALSE;
            if (create_server && !memcmp(name, server_list, sizeof(name)) && !read_word(KEYBOARD_CAPTURE)) {
                if (!server_list_since)
                    server_list_since = now;
                if (!server_requested && now - server_list_since >= 5000) {
                    HWND window = (HWND)read_word(GAME_WINDOW);
                    if (window && GetForegroundWindow() == window) {
                        server_requested = TRUE;
                        host_key_pressed_at = now;
                        host_key_down = send_host_key(0);
                        if (host_key_down)
                            report("PartyDeck NFSMW: pressed the LAN host key (1) on J1.\n");
                    }
                }
                return;
            }
        }
        break;
    }
    server_list_since = 0;
}

static void __cdecl frame(int ticker_difference)
{
    game_frame(ticker_difference);
    if (host_key_down && GetTickCount() - host_key_pressed_at >= 180) {
        send_host_key(KEYEVENTF_KEYUP);
        host_key_down = FALSE;
    }
    if (read_word(GAME_FLOW) == 3)
        watch_lan();
    else
        server_list_since = 0;
}

static BOOL install_frame(void)
{
    /* The main-loop call used by Widescreen Fix. Chain its existing target. */
    uintptr_t site = find_code("\xe8\0\0\0\0\xa0\0\0\0\0\x83\xc4\x04\x84\xc0\x74\0\xc6\x05",
                               "x????x????xxxxxx?xx");
    if (!site)
        return FALSE;
    uintptr_t target = site + 5 + read_word(site + 1);
    if (!executable_address(target))
        return FALSE;
    game_frame = (Frame)target;
    return patch_branch(site, 0xe8, (uintptr_t)frame);
}

static BOOL install_resolution(void)
{
    /* SetDefaultVideoOptions begins with a five-byte absolute load. This
       leaves both Widescreen Fix's resolution getter and Direct3D untouched. */
    uintptr_t site = find_code("\xa1\0\0\0\0\x83\xec\x40\x53\x56\xbe\x01\0\0\0\x57\x33\xff\x3b\xc6\x89\x3d",
                               "x????xxxxxxxxxxxxxxxxx");
    /* The September ASI can load first. It replaces the first six-byte
       store with NOPs. Require the exact replacement and following store. */
    if (!site && supported_widescreen((uintptr_t)GetModuleHandleW(L"NFSMostWanted.WidescreenFix.asi")))
        site = find_code("\xa1\0\0\0\0\x83\xec\x40\x53\x56\xbe\x01\0\0\0\x57\x33\xff\x3b\xc6"
                         "\x90\x90\x90\x90\x90\x90\x89\x3d", "x????xxxxxxxxxxxxxxxxxxxxxxx");
    if (!site)
        return FALSE;
    game_video_defaults = (VideoDefaults)copy_prologue(site, 5);
    return game_video_defaults && patch_branch(site, 0xe9, (uintptr_t)apply_video_defaults);
}

static BOOL video_matches(HKEY key, const WCHAR *name, DWORD expected)
{
    DWORD type, value, size = sizeof(value);
    return RegQueryValueExW(key, name, NULL, &type, (BYTE *)&value, &size) == ERROR_SUCCESS &&
           type == REG_DWORD && size == sizeof(value) && value == expected;
}

static BOOL ensure_video_value(HKEY key, const WCHAR *name, DWORD value, BOOL *changed)
{
    if (video_matches(key, name, value))
        return TRUE;
    *changed = TRUE;
    return RegSetValueExW(key, name, 0, REG_DWORD, (const BYTE *)&value, sizeof(value)) == ERROR_SUCCESS &&
           video_matches(key, name, value);
}

/* The launcher supplies this section only for the verified, non-portable
   Widescreen Fix. Use speed.exe's own Wine server before it loads options. */
static void check_video_settings(const WCHAR *path)
{
    static const struct { const WCHAR *name; UINT maximum; } choices[] = {
        {L"g_PerformanceLevel", 5}, {L"g_WorldLodLevel", 3}, {L"g_CarLodLevel", 1},
        {L"g_ShadowDetail", 2}, {L"g_RoadReflectionEnable", 3}, {L"g_CarEnvironmentMapEnable", 3},
        {L"g_TextureFiltering", 2}, {L"g_VisualTreatment", 1}, {L"g_VSyncOn", 1},
        {L"g_FSAALevel", 3}
    };
    if (GetPrivateProfileIntW(L"Video", L"ApplyHKCU", 0, path) != 1)
        return;
    HKEY key;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, L"Software\\EA Games\\Need for Speed Most Wanted",
                        0, NULL, 0, KEY_QUERY_VALUE | KEY_SET_VALUE, NULL, &key, NULL) != ERROR_SUCCESS) {
        report("PartyDeck NFSMW: HKCU video settings inaccessible.\n");
        return;
    }
    BOOL changed = FALSE;
    DWORD packed = 0x80000000u | ((DWORD)requested_width << 16) | (DWORD)requested_height;
    BOOL ok = ensure_video_value(key, L"g_RacingResolution", packed, &changed);
    for (unsigned i = 0; i < ARRAYSIZE(choices); i++) {
        const WCHAR *name = choices[i].name;
        UINT value = GetPrivateProfileIntW(L"Video", name, -1, path);
        if (value <= choices[i].maximum && !ensure_video_value(key, name, value, &changed))
            ok = FALSE;
    }
    if (ok)
        ok = ensure_video_value(key, L"FirstTime", 0, &changed);
    RegCloseKey(key);
    if (!ok)
        report("PartyDeck NFSMW: HKCU video settings verification failed.\n");
    else if (changed)
        report("PartyDeck NFSMW: HKCU video settings repaired and verified.\n");
    else
        report("PartyDeck NFSMW: HKCU video settings verified.\n");
}

static BOOL read_option(const WCHAR *path, const WCHAR *name, int min, int max, int *value)
{
    UINT number = GetPrivateProfileIntW(L"MostWanted", name, 0, path);
    if (number < (UINT)min || number > (UINT)max)
        return FALSE;
    *value = (int)number;
    return TRUE;
}

static BOOL supported_game(void)
{
    const IMAGE_DOS_HEADER *dos = (const void *)GetModuleHandleA(NULL);
    if ((uintptr_t)dos != GAME_BASE || dos->e_magic != IMAGE_DOS_SIGNATURE ||
        dos->e_lfanew < (LONG)sizeof(*dos) || dos->e_lfanew > 4096)
        return FALSE;
    const IMAGE_NT_HEADERS32 *pe = (const void *)(GAME_BASE + dos->e_lfanew);
    if (pe->Signature != IMAGE_NT_SIGNATURE || pe->FileHeader.Machine != IMAGE_FILE_MACHINE_I386 ||
        pe->OptionalHeader.AddressOfEntryPoint != 0x3c4040 || pe->OptionalHeader.SizeOfImage <= GAME_FLOW - GAME_BASE)
        return FALSE;
    image_end = GAME_BASE + pe->OptionalHeader.SizeOfImage;
    const IMAGE_SECTION_HEADER *section = IMAGE_FIRST_SECTION(pe);
    for (unsigned i = 0; i < pe->FileHeader.NumberOfSections; i++) {
        if (section[i].Characteristics & IMAGE_SCN_CNT_CODE) {
            code_start = GAME_BASE + section[i].VirtualAddress;
            code_end = code_start + section[i].Misc.VirtualSize;
            return code_end > code_start && code_end <= image_end;
        }
    }
    return FALSE;
}

__declspec(dllexport) void __cdecl InitializeASI(void)
{
    static BOOL initialized;
    if (initialized)
        return;
    initialized = TRUE;
    WCHAR path[MAX_PATH];
    DWORD length = GetModuleFileNameW(instance, path, ARRAYSIZE(path));
    if (length < 4 || length >= ARRAYSIZE(path))
        return;
    memcpy(path + length - 4, L".ini", sizeof(L".ini"));
    BOOL set_mode = read_option(path, L"Width", 64, 16384, &requested_width) &&
                    read_option(path, L"Height", 64, 16384, &requested_height);
    BOOL anchor_hud = set_mode && GetPrivateProfileIntW(L"MostWanted", L"AnchorRaceHUD", 0, path) == 1;
    create_server = GetPrivateProfileIntW(L"MostWanted", L"HostLAN", 0, path) == 1;
    char address[16];
    if (GetEnvironmentVariableA("PARTYDECK_PRIVATE_LAN_IP", address, ARRAYSIZE(address)) == sizeof("192.168.247.11") - 1)
        local_lan_player = private_lan_player(address);
    if (!set_mode && !create_server && !local_lan_player)
        return;
    HMODULE pinned;
    if (!supported_game() || !GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                                               (const char *)(uintptr_t)InitializeASI, &pinned)) {
        report("PartyDeck NFSMW: startup assistance unavailable for this executable.\n");
        return;
    }
    if (set_mode) {
        check_video_settings(path);
        if (!install_resolution())
            report("PartyDeck NFSMW: split-screen startup hook unavailable.\n");
        else
            report("PartyDeck NFSMW: split-screen startup hook active.\n");
    }
    if (anchor_hud && !install_race_hud())
        report("PartyDeck NFSMW: narrow race HUD hook unavailable.\n");
    if (local_lan_player) {
        if (install_lan_redirect())
            report("PartyDeck NFSMW: private LAN socket redirect active.\n");
        else
            report("PartyDeck NFSMW: private LAN socket redirect unavailable.\n");
    }
    if (create_server) {
        if (install_frame())
            report("PartyDeck NFSMW: native LAN host active on J1.\n");
        else
            report("PartyDeck NFSMW: native LAN host hook unavailable.\n");
    }
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH)
        instance = self;
    return TRUE;
}
