/* Optional LAN menu actions for SPEED2.EXE 1.2 (North America).
 * Game addresses and calling conventions: th0mk/nfsu2-web, runtime/mprace.c,
 * runtime/autotest.c and win/roam_asi/roam_fp.h at 9e023021.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>

#define BASE            0x00400000u
#define FRAME_CALL      0x00581475u
#define FRAME_RETURN    (FRAME_CALL + 5)
#define EMPTY_FUNCTION  0x004022c0u
#define MENU_ENGINE     0x008384c4u
#define DIALOG          0x00838974u
#define NAME_BUFFER     0x0083a8b0u
#define NAME_ACTIVE     0x0083a9c0u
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
#define JOIN            0x0058d6b0u
#define JOINED          0x0049eb10u
#define SET_LAN_STATE   0x005031b0u
#define SEND_MENU       0x0055dda0u
#define PAD_ACCEPT      0x406415e3u

#define U32(address) (*(volatile uint32_t *)(uintptr_t)(address))
#define U16(address) (*(volatile uint16_t *)(uintptr_t)(address))
#define U8(address)  (*(volatile uint8_t *)(uintptr_t)(address))

static int mode, initialized;
static char host_address[16];
static char join_name[36];
static DWORD last_tick, refreshed_at, create_at;
static uint32_t last_room = UINT32_MAX, attempted_room = UINT32_MAX;
static int create_step, name_armed;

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

static BOOL screen_is(const char *name)
{
    uint32_t engine = U32(MENU_ENGINE);
    uint32_t manager = engine ? pointer_at(engine + 8) : 0;
    uint32_t top = manager ? pointer_at(manager + 0xe4) : 0;
    uint32_t string = top ? pointer_at(top + 0xc) : 0;
    char actual[32];
    size_t size = lstrlenA(name) + 1;
    return read_game(string, actual, size) && actual[size - 1] == '\0' && lstrcmpiA(actual, name) == 0;
}

static void send_accept(const char *screen)
{
    ((void (__cdecl *)(uint32_t, const char *))SEND_MENU)(PAD_ACCEPT, screen);
}

static void open_create(DWORD now)
{
    if (U8(NAME_ACTIVE) == 1 && (U32(LAN_STATE) == 2 || screen_is("UI_PC_LAN.fng"))) {
        if (!name_armed &&
            U8(NAME_BUFFER) == 'J' && U8(NAME_BUFFER + 1) == '1' && !U8(NAME_BUFFER + 2)) {
            name_armed = 1;
            create_step = 1;
            create_at = now;
        }
        return;
    }
    name_armed = 0;
    if (!create_step || !U8(LAN_HOST) || now - create_at > 25000) {
        create_step = 0;
        return;
    }
    if (U32(LAN_STATE) != 0x11 || U32(DIALOG))
        return;
    if (create_step == 1 && screen_is("UI_OLMAIN.fng")) {
        create_step = 2;
        send_accept("UI_OLMAIN.fng");
    } else if (screen_is("PC_OL_Lobby.fng") && U32(LOBBY + 0xc) == LOBBY_CALLBACK) {
        create_step = 0;
        send_accept("PC_OL_Lobby.fng");
        report("PartyDeck NFSU2: requested the host's race setup.\n");
    }
}

static BOOL join_host(uint32_t screen)
{
    uint32_t list = U32(LOBBY + 8);
    uint32_t count, entries;
    if (!list || !read_game(list + 0x14, &count, sizeof(count)) || count > 256 ||
        !(entries = pointer_at(list + 0x40)))
        return FALSE;

    /* The native record starts with the room ID, followed by its name.
     * HOST is a separate field. Select a single room belonging to J1. */
    uint32_t room = UINT32_MAX;
    for (uint32_t index = 0; index < count; index++) {
        uint32_t entry = pointer_at(entries + 4 * index);
        uint32_t record = entry ? pointer_at(entry) : 0;
        char host[sizeof("J1")];
        if (!record || !read_game(record + 0x38, host, sizeof(host)) ||
            (host[0] != 'J' && host[0] != 'j') || host[1] != '1' || host[2] != '\0')
            continue;
        if (room != UINT32_MAX)
            return FALSE;
        if (!read_game(record, &room, sizeof(room)) || room == UINT32_MAX ||
            !read_game(record + 4, join_name, sizeof(join_name)) || !join_name[0])
            return FALSE;
        join_name[sizeof(join_name) - 1] = '\0';
    }
    if (room == UINT32_MAX || room == last_room || room == attempted_room)
        return FALSE;

    uint32_t previous_join = U32(LAN_SETTINGS + 4);
    uint8_t previous_password = U8(LAN_SETTINGS + 0x1b);
    U32(LAN_SETTINGS + 4) = 1;
    U8(LAN_SETTINGS + 0x1b) = 0;
    int result = ((int (__thiscall *)(uint32_t, const char *, const char *, uint32_t, uint32_t))JOIN)(
        LOBBY, join_name, "", JOINED, screen);
    if (result < 0) {
        U32(LAN_SETTINGS + 4) = previous_join;
        U8(LAN_SETTINGS + 0x1b) = previous_password;
        return FALSE;
    }
    attempted_room = room;
    ((void (__thiscall *)(uint32_t, uint32_t))SET_LAN_STATE)(LAN_SETTINGS, 0x12);
    report("PartyDeck NFSU2: joining J1's race.\n");
    return TRUE;
}

static void browse(DWORD now)
{
    if (U8(LAN_HOST) || U16(LAN_PORT) != 9900 ||
        lstrcmpA((const char *)LAN_ADDRESS, host_address))
        return;
    uint32_t current = U32(ROOM_ID);
    if (current != UINT32_MAX && U32(LOBBY + 0xc) == ROOM_CALLBACK) {
        last_room = current;
        return;
    }
    if (U32(LOBBY + 0xc) != LOBBY_CALLBACK || current != UINT32_MAX ||
        U32(LAN_STATE) != 0x11 || U32(DIALOG) || !screen_is("PC_OL_Lobby.fng"))
        return;
    uint32_t screen = U32(LOBBY + 0x10);
    uint8_t asking;
    if (pointer_at(screen) != LOBBY_VTABLE || !read_game(screen + 0x1cd, &asking, 1) || asking)
        return;
    if (mode == 2 && join_host(screen))
        return;
    if (now - refreshed_at >= 3000) {
        if (!refreshed_at)
            report("PartyDeck NFSU2: automatic lobby refresh started.\n");
        refreshed_at = now;
        U32(screen + 0x100) = 0;
        ((void (__thiscall *)(uint32_t, uint32_t))REFRESH)(screen, 0);
    }
}

static void __attribute__((used, noinline)) frame(void)
{
    if (U32(GAME_MODE) != 0x200) {
        create_step = name_armed = 0;
        last_room = attempted_room = UINT32_MAX;
        return;
    }
    DWORD now = GetTickCount();
    if (mode == 3) {
        open_create(now);
    } else if (now - last_tick >= 200) {
        last_tick = now;
        browse(now);
    }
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
    char line[19]; /* mode, newline, up to 15 IPv4 characters, newline */
    DWORD size = 0;
    BOOL ok = ReadFile(file, line, sizeof(line), &size, NULL);
    CloseHandle(file);
    if (!ok || size < 4 || size >= sizeof(line) || line[0] < '1' || line[0] > '3' ||
        line[1] != '\n' || line[size - 1] != '\n')
        return FALSE;
    line[size - 1] = '\0';
    lstrcpyA(host_address, line + 2);
    mode = line[0] - '0';
    return TRUE;
}

static void init(HMODULE self)
{
    if (initialized)
        return;
    initialized = 1;
    if (!load_settings(self))
        return;
    if (!compatible()) {
        report("PartyDeck NFSU2: LAN menu automation disabled (unsupported SPEED2.EXE or frame hook in use).\n");
        return;
    }
    HMODULE pinned;
    DWORD protection;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            (LPCSTR)(uintptr_t)frame_hook, &pinned) ||
        !VirtualProtect((void *)FRAME_CALL, 5, PAGE_EXECUTE_READWRITE, &protection)) {
        report("PartyDeck NFSU2: could not enable LAN menu automation.\n");
        return;
    }
    U32(FRAME_CALL + 1) = (uint32_t)(uintptr_t)frame_hook - FRAME_RETURN;
    FlushInstructionCache(GetCurrentProcess(), (void *)FRAME_CALL, 5);
    VirtualProtect((void *)FRAME_CALL, 5, protection, &protection);
    report("PartyDeck NFSU2: LAN menu automation active.\n");
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH)
        init(self);
    return TRUE;
}
