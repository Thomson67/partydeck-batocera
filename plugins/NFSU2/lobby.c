/* Optional LAN assistance for SPEED2.EXE 1.2 (North America).
 * Game addresses and calling conventions: th0mk/nfsu2-web, runtime/mprace.c,
 * runtime/autotest.c and win/roam_asi/roam_fp.h at 9e023021.
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <stdatomic.h>
#include <stdint.h>

#define BASE            0x00400000u
#define FRAME_CALL      0x00581475u
#define FRAME_RETURN    (FRAME_CALL + 5)
#define EMPTY_FUNCTION  0x004022c0u
#define MENU_ENGINE     0x008384c4u
#define DIALOG          0x00838974u
#define NAME_BUFFER     0x0083a8b0u
#define NAME_LENGTH     0x0083a9b0u
#define NAME_ACTIVE     0x0083a9c0u
#define NAME_RECORD     0x0083a9c4u
#define CHOSEN_CAR      0x0083aab8u
#define FE_SCREENS      0x008637b4u
#define GAME_FLOW       0x008654a4u
#define MAIN_PACKAGE    0x0078f530u
#define OPEN_MAIN_LAN   0x004aede0u
#define SEND_FE_MESSAGE 0x0055dda0u
#define PAD_ACCEPT      0x0c407210u
#define PAD_BUTTON1     0xc519bfc0u
#define GAME_MODE       0x00850078u
#define LAN_SETTINGS    0x00850080u
#define LAN_HOST        0x008500c7u
#define LAN_STATE       0x008500d0u
#define LAN_ADDRESS     0x007fbddcu
#define LAN_PORT        0x007fbe04u
#define LOBBY           0x0086a858u
#define ROOM_ID         0x0086a874u
#define LOBBY_CALLBACK  0x004d17f0u
#define ROOM_CALLBACK   0x004d2760u
#define LOBBY_VTABLE    0x00795fd0u
#define REFRESH         0x004bb0f0u
#define REQUEST_JOIN    0x0058d6b0u
#define JOIN_CALLBACK   0x0049eb10u
#define SET_LAN_STATE   0x005031b0u
#define SERVER_VTABLE   0x00796420u
#define NAME_VTABLE     0x00794fe8u
#define SERVER_PACKAGE  0x00790428u
#define NAME_PACKAGE    0x0079909cu
#define SWITCH_PACKAGE  0x00537980u
#define ACCEPT_NAME     0x0054c7f0u

enum { REFRESH_LIST = 1, JOIN_SERVER = 2, JOIN_RACE = 4, AUTO_LAN = 8 };
enum { MAX_PEERS = 5 };

#define U32(address) (*(volatile uint32_t *)(uintptr_t)(address))
#define U16(address) (*(volatile uint16_t *)(uintptr_t)(address))
#define U8(address)  (*(volatile uint8_t *)(uintptr_t)(address))

static int initialized;
static unsigned flags;
static char player_name[3];
static struct {
    char address[16];
    uint32_t ip;
} peers[MAX_PEERS];
static unsigned peer_count;
static const char *selected_address;
static DWORD last_tick, refreshed_at, name_requested_at;
static BOOL selected_server, waiting_for_name;
static FILETIME entered_host;
static uint32_t visited_room = UINT32_MAX, requested_room = UINT32_MAX;
static char requested_name[36];

static void report(const char *message)
{
    DWORD count;
    WriteFile(GetStdHandle(STD_ERROR_HANDLE), message, (DWORD)lstrlenA(message), &count, NULL);
}

static BOOL read_game(uint32_t address, void *dest, size_t bytes)
{
    return address >= 0x10000 &&
           ReadProcessMemory(GetCurrentProcess(), (void *)(uintptr_t)address, dest, bytes, NULL);
}

static uint32_t pointer_at(uint32_t address)
{
    uint32_t value;
    return read_game(address, &value, sizeof(value)) ? value : 0;
}

static uint32_t find_screen(uint32_t vtable)
{
    uint32_t node = U32(FE_SCREENS);
    for (unsigned index = 0; node && node != FE_SCREENS && index < 64; index++) {
        uint32_t screen = pointer_at(node + 0x10);
        if (screen && pointer_at(screen) == vtable)
            return screen;
        node = pointer_at(node);
    }
    return 0;
}

static BOOL package_active(const char *name);

static const char *listed_server(uint32_t screen)
{
    const char *address = NULL;
    uint32_t head = screen + 0x908;
    uint32_t node = pointer_at(head);
    for (unsigned index = 0; node && node != head && index < 128; index++) {
        uint32_t ip = pointer_at(node + 0x18);
        for (unsigned peer = 0; peer < peer_count; peer++) {
            if (peers[peer].ip != ip)
                continue;
            if (address && address != peers[peer].address)
                return NULL; /* Let the player pick between several servers. */
            address = peers[peer].address;
        }
        node = pointer_at(node);
    }
    return node && node != head ? NULL : address;
}

/* The launcher publishes a fresh marker when J1 is connected to its own
 * server. Guests see this session's directory read-only inside Wine. */
static BOOL host_ready(FILETIME *generation)
{
    WIN32_FILE_ATTRIBUTE_DATA data;
    if (!GetFileAttributesExW(L"Z:\\tmp\\partydeck-nfsu2-lan\\ready", GetFileExInfoStandard, &data))
        return FALSE;
    *generation = data.ftLastWriteTime;
    return TRUE;
}

/* The LAN menu callback may consume its five stack arguments. Restore the
 * caller's stack from a frame pointer across this game/UI boundary. */
static void __attribute__((noinline, force_align_arg_pointer)) enter_guest_lan(void)
{
    FILETIME generation;
    if (U32(GAME_FLOW) != 3 || U32(DIALOG) || !package_active("UI_Main.fng") ||
        !host_ready(&generation) || CompareFileTime(&entered_host, &generation) == 0)
        return;
    /* Once per host session. Backing out leaves the guest at the menu. */
    entered_host = generation;
    ((void (__cdecl *)(uint32_t, uint32_t, int, int, int))OPEN_MAIN_LAN)(MAIN_PACKAGE, PAD_ACCEPT, 0, 0, 0);
}

static void join_server(DWORD now)
{
    BOOL automatic = (flags & AUTO_LAN) != 0;
    BOOL hosting = automatic && player_name[1] == '1';
    if (waiting_for_name) {
        if (now - name_requested_at > 12000) {
            waiting_for_name = FALSE;
        } else if (!U32(DIALOG) && U8(NAME_ACTIVE) == 1 && find_screen(NAME_VTABLE) &&
                   (hosting || !lstrcmpA((const char *)LAN_ADDRESS, selected_address))) {
            uint32_t record = U32(NAME_RECORD);
            if (!pointer_at(record))
                return;
            lstrcpyA((char *)NAME_BUFFER, player_name);
            U32(NAME_LENGTH) = 2;
            waiting_for_name = FALSE;
            ((void (__thiscall *)(uint32_t))ACCEPT_NAME)(record);
        }
        return;
    }
    uint32_t screen = U32(LAN_STATE) == 2 ? find_screen(SERVER_VTABLE) : 0;
    if (!screen) {
        if (!automatic)
            selected_server = FALSE;
        return;
    }
    if (U32(DIALOG) || pointer_at(screen + 0x904)) /* Server discovery still in progress. */
        return;
    if (automatic && !hosting) {
        FILETIME generation;
        if (!host_ready(&generation) || (selected_server && CompareFileTime(&entered_host, &generation) == 0))
            return;
        entered_host = generation;
    } else if (selected_server) {
        return;
    }
    if (hosting) {
        ((void (__cdecl *)(uint32_t, uint32_t))SEND_FE_MESSAGE)(PAD_BUTTON1, SERVER_PACKAGE);
        report("PartyDeck NFSU2: hosting the LAN server as J1.\n");
    } else {
        /* For automatic hosting, the launcher puts J1 first for every guest. */
        selected_address = automatic ? peers[0].address : listed_server(screen);
        if (!selected_address)
            return;
        U8(LAN_HOST) = 0;
        U16(LAN_PORT) = 9900;
        lstrcpyA((char *)LAN_ADDRESS, selected_address);
        ((void (__cdecl *)(uint32_t, uint32_t, uint32_t))SWITCH_PACKAGE)(SERVER_PACKAGE, NAME_PACKAGE, 0);
        report("PartyDeck NFSU2: selecting the LAN server.\n");
    }
    selected_server = waiting_for_name = TRUE;
    name_requested_at = now;
}

static BOOL package_active(const char *name)
{
    uint32_t engine = U32(MENU_ENGINE);
    uint32_t manager = engine ? pointer_at(engine + 8) : 0;
    if (!manager)
        return FALSE;
    size_t size = lstrlenA(name) + 1;
    char actual[32];
    for (uint32_t offset = 0xe4; offset <= 0xf4; offset += 0x10) {
        uint32_t node = pointer_at(manager + offset);
        for (unsigned index = 0; node && index < 64; index++) {
            if (read_game(pointer_at(node + 0xc), actual, size) && actual[size - 1] == '\0' &&
                lstrcmpiA(actual, name) == 0)
                return TRUE;
            node = pointer_at(node + 4);
        }
    }
    return FALSE;
}

static BOOL join_race(uint32_t screen)
{
    uint32_t list = U32(LOBBY + 8);
    uint32_t count, entries;
    if (!list || !read_game(list + 0x14, &count, sizeof(count)) || count > 256 ||
        !(entries = pointer_at(list + 0x40)))
        return FALSE;

    /* Join a single visible room. Leave the choice to the player when there
     * are several rooms on the same server. */
    uint32_t room = UINT32_MAX;
    for (uint32_t index = 0; index < count; index++) {
        uint32_t entry = pointer_at(entries + 4 * index);
        uint32_t record = entry ? pointer_at(entry) : 0;
        if (!record)
            continue;
        if (room != UINT32_MAX || !read_game(record, &room, sizeof(room)) || room == UINT32_MAX ||
            !read_game(record + 4, requested_name, sizeof(requested_name)) || !requested_name[0])
            return FALSE;
        requested_name[sizeof(requested_name) - 1] = '\0';
    }
    if (room == UINT32_MAX || room == visited_room || room == requested_room)
        return FALSE;

    uint32_t previous_join = U32(LAN_SETTINGS + 4);
    uint8_t previous_password = U8(LAN_SETTINGS + 0x1b);
    U32(LAN_SETTINGS + 4) = 1;
    U8(LAN_SETTINGS + 0x1b) = 0;
    int result = ((int (__thiscall *)(uint32_t, const char *, const char *, uint32_t, uint32_t))REQUEST_JOIN)(
        LOBBY, requested_name, "", JOIN_CALLBACK, screen);
    if (result < 0) {
        U32(LAN_SETTINGS + 4) = previous_join;
        U8(LAN_SETTINGS + 0x1b) = previous_password;
        return FALSE;
    }
    requested_room = room;
    ((void (__thiscall *)(uint32_t, uint32_t))SET_LAN_STATE)(LAN_SETTINGS, 0x12);
    report("PartyDeck NFSU2: joining the race with the selected car.\n");
    return TRUE;
}

static BOOL session_server(void)
{
    if (U8(LAN_HOST))
        return TRUE;
    for (unsigned peer = 0; peer < peer_count; peer++) {
        if (!lstrcmpA((const char *)LAN_ADDRESS, peers[peer].address))
            return TRUE;
    }
    return FALSE;
}

static void browse(DWORD now)
{
    if (U16(LAN_PORT) != 9900 || U32(LAN_STATE) == 2 || !session_server()) {
        visited_room = requested_room = UINT32_MAX;
        return;
    }
    if ((flags & JOIN_RACE) && U32(LOBBY + 0xc) == ROOM_CALLBACK && U32(ROOM_ID) != UINT32_MAX)
        visited_room = U32(ROOM_ID);
    /* The game can report GarageMain.fng as its top package while the race
     * browser is open. Its registered callback and screen identify the list. */
    if (U32(LOBBY + 0xc) != LOBBY_CALLBACK || U32(ROOM_ID) != UINT32_MAX ||
        U32(LAN_STATE) != 0x11 || U32(DIALOG))
        return;
    uint32_t screen = U32(LOBBY + 0x10);
    uint8_t asking;
    if (pointer_at(screen) != LOBBY_VTABLE || !read_game(screen + 0x1cd, &asking, 1) || asking)
        return;
    if (package_active("UI_OLCarSelect.fng") || package_active("UI_OLCarLot.fng"))
        return;
    /* The player's current car can come from an earlier selection. Opening
     * the race browser with a valid car is enough to use it. */
    uint32_t car = U32(CHOSEN_CAR);
    BOOL can_join = (flags & JOIN_RACE) && car && car != UINT32_MAX;
    if (can_join && join_race(screen))
        return;
    if (((flags & REFRESH_LIST) || can_join) && now - refreshed_at >= 3000) {
        if (!refreshed_at)
            report("PartyDeck NFSU2: automatic lobby refresh started.\n");
        refreshed_at = now;
        U32(screen + 0x100) = 0;
        ((void (__thiscall *)(uint32_t, uint32_t))REFRESH)(screen, 0);
    }
}

/* North American 1.2 FNG layout: yugecin/nfsu2-re a_structs.c. Move
 * editor markers instead of disabling Event Handler's menu callbacks. */
static BOOL portrait_markers;
/* Numbered FE image names from HUD_SingleRace.fng (nfsu2-re hashes.txt).
 * Single-digit slot suffixes have consecutive bStringHash values. The same
 * images can be used on the live map, so match their parked position too. */
static BOOL map_indicator(uint32_t hash)
{
    static const uint32_t first_slot[] = {
        0x2c225880, 0x6e8333ab, 0xe24c8386, 0xf7ec30ad, /* circuit, drag, drift, sprint */
        0x19ef4e84, 0x9e59fceb, 0x79498f00, 0x024c6808, /* street, SUV, URL, showcase */
        0x62451570, 0x409c6eeb, 0xa71e35f6, 0xc11804c1, /* dealer, safe house, ICE, paint */
        0x84c55e0f, 0xb65634b7, 0xeb24e162, 0x7af1ca61, /* parts, performance, rivals, start */
    };
    if (hash == 0x1b259972 || hash - 0xc1347e2eu < 8u)
        return TRUE; /* StartLineIndicator and PlayerCarIndicator_0..7 */
    for (unsigned i = 0; i < sizeof(first_slot) / sizeof(*first_slot); ++i)
        if (hash - first_slot[i] < 10u)
            return TRUE;
    return FALSE;
}

/* Root-level spare artwork in the 640x480 FE canvas. These three short
 * columns sit below its lower edge (+240); child coordinates are local
 * and must never be treated as screen positions. */
static BOOL spare_map_column(float x, float y)
{
    if (y < 310.0f || y > 490.0f)
        return FALSE;
    return (x >= -304.0f && x <= -277.0f) ||
           (x >= -255.0f && x <= -225.0f) ||
           (x >= -116.0f && x <= -88.0f);
}

static void move_markers(uint32_t node, unsigned depth, unsigned *remaining, BOOL race_hud)
{
    while (node && *remaining && depth < 16) {
        --*remaining;
        unsigned type = U32(node + 0x18);
        BOOL marker = (type == 2 && (U32(node + 0x10) == 0x47ff4e7c ||
                                     U32(node + 0x60) == 0xe79a53f8)) ||
                      (type == 1 && U32(node + 0x24) == 0x74ce8c0b);
        BOOL bank = race_hud && type == 1 && map_indicator(U32(node + 0x10));
        BOOL root_image = race_hud && depth == 0 && type == 1;
        if (marker || bank || root_image) {
            uint32_t pos = U32(node + 0x2c);
            if (pos) {
                volatile float *y = (volatile float *)(uintptr_t)(pos + 0x20);
                if ((marker && (*y < -240.0f || *y > 240.0f) && *y > -2048.0f) ||
                    (bank && *y >= 300.0f) ||
                    (root_image && spare_map_column(*(float *)(uintptr_t)(pos + 0x1c), *y))) {
                    *y = -2048.0f;
                    U32(node + 0x1c) |= 0x01000000u; /* dirty transform */
                }
            }
        } else if (type == 5) {
            move_markers(U32(node + 0x64), depth + 1, remaining, race_hud);
        }
        node = U32(node + 4);
    }
}

static void check_packages(void)
{
    /* Inspect each package only on entry or when its root is replaced. */
    static struct { uint32_t package, root, hash; } seen[32];
    uint32_t engine = U32(MENU_ENGINE);
    uint32_t manager = engine ? U32(engine + 8) : 0;
    uint32_t pkg = manager ? U32(manager + 0xe4) : 0;
    unsigned i = 0;
    for (; pkg && i < 32; ++i) {
        uint32_t root = U32(pkg + 0x4c), hash = U32(pkg + 0x10);
        if (seen[i].package != pkg || seen[i].root != root || seen[i].hash != hash) {
            unsigned remaining = 4096;
            const char *name = (const char *)(uintptr_t)U32(pkg + 0xc);
            move_markers(root, 0, &remaining, name && !lstrcmpiA(name, "HUD_SingleRace.fng"));
            seen[i].package = pkg;
            seen[i].root = root;
            seen[i].hash = hash;
        }
        pkg = U32(pkg + 4);
    }
    while (i < 32 && seen[i].package)
        seen[i++].package = 0;
}

static void __attribute__((used, noinline)) frame(void)
{
    DWORD now = GetTickCount();
    if (now - last_tick < 200)
        return;
    last_tick = now;
    if (portrait_markers)
        check_packages();
    if (!flags)
        return;
    if (U32(GAME_MODE) != 0x200) {
        selected_server = waiting_for_name = FALSE;
        visited_room = requested_room = UINT32_MAX;
        if ((flags & AUTO_LAN) && player_name[1] != '1')
            enter_guest_lan();
        return;
    }
    if (flags & (JOIN_SERVER | AUTO_LAN))
        join_server(now);
    if (flags & (REFRESH_LIST | JOIN_RACE))
        browse(now);
}

/* The original call targets a single RET. Preserve its lack of side effects
 * on the main loop's registers, flags and floating point state. */
static void __attribute__((naked)) frame_hook(void)
{
    __asm__ volatile (
        "pushfl; pushal; movl %esp, %ebp; andl $-16, %esp; subl $512, %esp;"
        "fxsave (%esp); cld; call _frame; fxrstor (%esp);"
        "movl %ebp, %esp; popal; popfl; ret");
}

static uint32_t crc32(uint32_t address, size_t size)
{
    uint8_t bytes[32];
    if (size > sizeof(bytes) || !read_game(address, bytes, size))
        return 0;
    uint32_t crc = UINT32_MAX;
    for (size_t index = 0; index < size; index++) {
        crc ^= bytes[index];
        for (unsigned bit = 0; bit < 8; bit++)
            crc = (crc >> 1) ^ (crc & 1 ? 0xedb88320u : 0);
    }
    return ~crc;
}

static BOOL compatible(void)
{
    IMAGE_DOS_HEADER *dos = (void *)GetModuleHandleA(NULL);
    if ((uintptr_t)dos != BASE || dos->e_magic != IMAGE_DOS_SIGNATURE ||
        dos->e_lfanew < (LONG)sizeof(*dos) || dos->e_lfanew > 4096)
        return FALSE;
    IMAGE_NT_HEADERS32 *pe = (void *)((char *)dos + dos->e_lfanew);
    return pe->Signature == IMAGE_NT_SIGNATURE && pe->FileHeader.Machine == IMAGE_FILE_MACHINE_I386 &&
           pe->OptionalHeader.AddressOfEntryPoint == 0x0035bcc7u &&
           pe->OptionalHeader.SizeOfImage >= 0x00470000u &&
           crc32(0x0049d951u, 5) == 0x84d840beu && /* front end manager */
           crc32(0x004594ecu, 7) == 0xb5478d1eu && /* game mode */
           crc32(FRAME_RETURN, 8) == 0x7dd439fau &&
           U8(FRAME_CALL) == 0xe8 && FRAME_RETURN + U32(FRAME_CALL + 1) == EMPTY_FUNCTION &&
           U8(EMPTY_FUNCTION) == 0xc3;
}

static uint32_t parse_address(const char *read)
{
    uint32_t ip = 0;
    for (unsigned part = 0; part < 4; part++) {
        unsigned value = 0, digits = 0;
        while (*read >= '0' && *read <= '9' && digits < 3) {
            value = value * 10 + (*read++ - '0');
            digits++;
        }
        if (!digits || value > 255 || *read++ != (part == 3 ? '\0' : '.'))
            return 0;
        ip = (ip << 8) | value;
    }
    return ip;
}

#include "network.h"

static BOOL load_settings(HMODULE self)
{
    char path[MAX_PATH];
    DWORD length = GetModuleFileNameA(self, path, sizeof(path));
    if (length < 4 || length >= sizeof(path))
        return FALSE;
    lstrcpyA(path + length - 4, ".cfg");
    HANDLE file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return FALSE;
    char line[2 + 3 + MAX_PEERS * 16 + 1]; /* flags, player name, peer addresses */
    DWORD size = 0;
    BOOL ok = ReadFile(file, line, sizeof(line), &size, NULL);
    CloseHandle(file);
    if (!ok || size <= 5 || size >= sizeof(line) ||
        line[1] != '\n' || line[2] != 'J' || line[3] < '1' || line[3] > '6' ||
        line[4] != '\n' || line[size - 1] != '\n')
        return FALSE;
    player_name[0] = line[2];
    player_name[1] = line[3];
    if (line[0] >= '0' && line[0] <= '9')
        flags = line[0] - '0';
    else if (line[0] >= 'A' && line[0] <= 'F')
        flags = line[0] - 'A' + 10;
    else
        return FALSE;
    for (char *address = line + 5; address < line + size;) {
        char *end = address;
        while (*end != '\n')
            end++;
        if (peer_count == MAX_PEERS || (size_t)(end - address) >= sizeof(peers[0].address))
            return FALSE;
        *end = '\0';
        uint32_t ip = parse_address(address);
        if (!ip)
            return FALSE;
        lstrcpyA(peers[peer_count].address, address);
        peers[peer_count++].ip = ip;
        address = end + 1;
    }
    return peer_count != 0;
}

static void init(HMODULE self)
{
    if (initialized)
        return;
    initialized = 1;
    char path[MAX_PATH];
    DWORD length = GetModuleFileNameA(self, path, sizeof(path));
    if (length >= 4 && length < sizeof(path)) {
        lstrcpyA(path + length - 4, ".hud");
        portrait_markers = GetFileAttributesA(path) != INVALID_FILE_ATTRIBUTES;
    }
    BOOL configured = load_settings(self);
    if (!configured) {
        flags = 0;
        if (!portrait_markers)
            return;
    }
    if (!compatible()) {
        report("PartyDeck NFSU2: LAN assistance disabled (unsupported SPEED2.EXE or frame hook in use).\n");
        return;
    }
    HMODULE pinned;
    DWORD protection;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            (LPCSTR)(uintptr_t)frame_hook, &pinned) ||
        !VirtualProtect((void *)FRAME_CALL, 5, PAGE_EXECUTE_READWRITE, &protection)) {
        report("PartyDeck NFSU2: could not enable LAN assistance.\n");
        return;
    }
    if (configured && length >= 4 && length < sizeof(path)) {
        lstrcpyA(path + length - 4, ".net");
        HANDLE file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (file != INVALID_HANDLE_VALUE) {
            DWORD bytes = 0;
            BOOL ok = GetFileSize(file, NULL) == sizeof(relay_ports) &&
                      ReadFile(file, relay_ports, sizeof(relay_ports), &bytes, NULL);
            CloseHandle(file);
            report(ok && bytes == sizeof(relay_ports) && install_network()
                   ? "PartyDeck NFSU2: private LAN TCP 9900 / UDP 3658 active (no NAT).\n"
                   : "PartyDeck NFSU2: private LAN redirect unavailable.\n");
        }
    }
    U32(FRAME_CALL + 1) = (uint32_t)(uintptr_t)frame_hook - FRAME_RETURN;
    FlushInstructionCache(GetCurrentProcess(), (void *)FRAME_CALL, 5);
    VirtualProtect((void *)FRAME_CALL, 5, protection, &protection);
    report("PartyDeck NFSU2: LAN assistance active.\n");
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH)
        init(self);
    return TRUE;
}
