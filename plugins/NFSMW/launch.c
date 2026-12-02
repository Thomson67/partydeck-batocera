/* Local split-screen compatibility for Most Wanted 2005 PC v1.3. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#define GAME_BASE          0x00400000u
#define GAME_FLOW          0x00925e90u
#define FRONTEND           0x0091cadcu
#define KEYBOARD_CAPTURE   0x0091d8c4u
#define GAME_WINDOW        0x00982bf4u

#define LAN_BEGIN_JOIN     0x00792bf0u
#define LAN_FIND_FIELD     0x0083a670u
#define LAN_ADDRESS_TAG    0x008c68c0u
#define LAN_PORT           9900

/* Official September 12 Widescreen Fix. The installer checks the file hash. */
#define WSF_SIZE           0x00235000u
#define WSF_MODE_LIST      0x001f3c94u
#define WSF_MODE_INDEX     0x001f29e0u

typedef void (__cdecl *Frame)(int);
typedef void (__cdecl *VideoDefaults)(void);
typedef bool (__thiscall *BeginJoin)(void *, const char *, uint16_t, uint32_t);
typedef const char *(__cdecl *FindField)(const char *, const char *);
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
static const char *local_lan_address, *joined_lan_address;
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

static const char *private_lan_address(const char *address)
{
    static const char addresses[][16] = {
        "192.168.247.11", "192.168.247.12", "192.168.247.13", "192.168.247.14",
    };
    char name[sizeof("192.168.247.11")];
    if (!read_memory((uintptr_t)address, name, sizeof(name)))
        return NULL;
    for (unsigned index = 0; index < ARRAYSIZE(addresses); index++) {
        if (!memcmp(name, addresses[index], sizeof(name)))
            return addresses[index];
    }
    return NULL;
}

static bool __thiscall begin_lan_join(void *session, const char *address, uint16_t port, uint32_t timeout)
{
    const char *peer = port == LAN_PORT ? private_lan_address(address) : NULL;
    joined_lan_address = peer == local_lan_address ? NULL : peer;
    return ((BeginJoin)LAN_BEGIN_JOIN)(session, address, port, timeout);
}

static BOOL is_loopback_address(const char *field)
{
    static const char loopback[] = "127.0.0.1";
    char text[sizeof(loopback) + 1];
    if (!read_memory((uintptr_t)field, text, sizeof(text)))
        return FALSE;
    unsigned offset = text[0] == '"' ? 1 : 0;
    char end = text[offset + sizeof(loopback) - 1];
    return !memcmp(text + offset, loopback, sizeof(loopback) - 1) &&
        (end == '\0' || end == '\r' || end == '\n' || end == '"' || end == ' ');
}

static const char *__cdecl read_lan_redirect(const char *record, const char *field)
{
    const char *address = ((FindField)LAN_FIND_FIELD)(record, field);
    if (joined_lan_address && is_loopback_address(address)) {
        report("PartyDeck NFSMW: using the original private LAN peer for the redirect.\n");
        return joined_lan_address;
    }
    return address;
}

static BOOL install_lan_redirect(void)
{
    const struct { uintptr_t site, stock, replacement; } calls[] = {
        {0x00553ab5u, LAN_BEGIN_JOIN, (uintptr_t)begin_lan_join},
        {0x00553afau, LAN_BEGIN_JOIN, (uintptr_t)begin_lan_join},
        {0x00841665u, LAN_FIND_FIELD, (uintptr_t)read_lan_redirect},
        {0x00841dd5u, LAN_FIND_FIELD, (uintptr_t)read_lan_redirect},
    };
    char tag[5];
    if (!read_memory(LAN_ADDRESS_TAG, tag, sizeof(tag)) || memcmp(tag, "ADDR", sizeof(tag)) ||
        !executable_address(LAN_BEGIN_JOIN) || !executable_address(LAN_FIND_FIELD))
        return FALSE;
    for (unsigned index = 0; index < ARRAYSIZE(calls); index++) {
        uintptr_t site = calls[index].site;
        unsigned char opcode;
        if (site > image_end - 5 || !read_memory(site, &opcode, sizeof(opcode)) ||
            opcode != 0xe8 || site + 5 + read_word(site + 1) != calls[index].stock)
            return FALSE;
    }
    for (unsigned index = 0; index < ARRAYSIZE(calls); index++) {
        if (!patch_branch(calls[index].site, 0xe8, calls[index].replacement)) {
            while (index) {
                --index;
                patch_branch(calls[index].site, 0xe8, calls[index].stock);
            }
            return FALSE;
        }
    }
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
    if (!site)
        return FALSE;
    game_video_defaults = (VideoDefaults)copy_prologue(site, 5);
    return game_video_defaults && patch_branch(site, 0xe9, (uintptr_t)apply_video_defaults);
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
    create_server = GetPrivateProfileIntW(L"MostWanted", L"HostLAN", 0, path) == 1;
    char address[16];
    if (GetEnvironmentVariableA("PARTYDECK_PRIVATE_LAN_IP", address, ARRAYSIZE(address)) == sizeof("192.168.247.11") - 1)
        local_lan_address = private_lan_address(address);
    if (!set_mode && !create_server && !local_lan_address)
        return;
    HMODULE pinned;
    if (!supported_game() || !GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                                               (const char *)(uintptr_t)InitializeASI, &pinned)) {
        report("PartyDeck NFSMW: startup assistance unavailable for this executable.\n");
        return;
    }
    if (set_mode && !install_resolution())
        report("PartyDeck NFSMW: split-screen startup hook unavailable.\n");
    if (local_lan_address && !install_lan_redirect())
        report("PartyDeck NFSMW: private LAN redirect hook unavailable.\n");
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
