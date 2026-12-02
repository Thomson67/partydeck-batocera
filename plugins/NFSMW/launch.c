/* Local split-screen compatibility for Most Wanted 2005 PC v1.3. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

#define GAME_BASE          0x00400000u
#define GAME_FLOW          0x00925e90u
#define FRONTEND           0x0091cadcu
#define KEYBOARD_CAPTURE   0x0091d8c4u
#define GAME_WINDOW        0x00982bf4u

/* Official September 12 Widescreen Fix. The installer checks the file hash. */
#define WSF_SIZE           0x00235000u
#define WSF_MODE_LIST      0x001f3c94u
#define WSF_MODE_INDEX     0x001f29e0u
#define WSF_GET_MODE       0x00066f00u

typedef void (__cdecl *Frame)(int);
typedef void (__stdcall *GetMode)(int *, int *);
typedef struct { int width, height, refresh; } Mode;

static uintptr_t code_start, code_end, image_end;
static uintptr_t widescreen;
static GetMode get_mode;
static Frame game_frame;
static const char server_list[] = "UI_PC_LAN_ServerSelect.fng";
static int requested_width, requested_height;
static BOOL create_server;
static DWORD last_poll, server_list_since, startup_mode_at;
static DWORD host_key_pressed_at;
static BOOL server_requested, host_key_down;
static int selected_mode;
static int *game_mode_index;
static BOOL mode_list_checked;
static BOOL startup_finished;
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

static void find_startup_mode(void)
{
    uintptr_t first = read_word(widescreen + WSF_MODE_LIST);
    uintptr_t last = read_word(widescreen + WSF_MODE_LIST + 4);
    if (!first || last <= first || (last - first) % sizeof(Mode) || last - first > 1024 * sizeof(Mode))
        return;
    uintptr_t value = read_word(widescreen + WSF_MODE_INDEX);
    if (!value)
        return;
    mode_list_checked = TRUE;
    MEMORY_BASIC_INFORMATION memory;
    if (value < GAME_BASE || value > image_end - sizeof(int) ||
        !VirtualQuery((void *)value, &memory, sizeof(memory)) || memory.State != MEM_COMMIT ||
        !(memory.Protect & (PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) ||
        (memory.Protect & PAGE_GUARD) ||
        value + sizeof(int) > (uintptr_t)memory.BaseAddress + memory.RegionSize) {
        report("PartyDeck NFSMW: Widescreen Fix mode index unavailable.\n");
        return;
    }
    for (uintptr_t current = first; current < last; current += sizeof(Mode)) {
        Mode mode;
        if (!read_memory(current, &mode, sizeof(mode)))
            break;
        if (mode.width == requested_width && mode.height == requested_height) {
            selected_mode = (int)((current - first) / sizeof(Mode));
            game_mode_index = (int *)value;
            startup_mode_at = GetTickCount();
            report("PartyDeck NFSMW: split-screen mode selected from Widescreen Fix.\n");
            return;
        }
    }
    report("PartyDeck NFSMW: split-screen mode unavailable in Widescreen Fix.\n");
}

static void __stdcall choose_startup_mode(int *width, int *height)
{
    if (game_mode_index && GetTickCount() - startup_mode_at >= 10000)
        startup_finished = TRUE;
    if (width && height && !startup_finished && !mode_list_checked) {
        /* The first stock call can resolve the mod's lazy GameRef. */
        if (!read_word(widescreen + WSF_MODE_INDEX)) {
            get_mode(width, height);
            find_startup_mode();
            if (game_mode_index) {
                *game_mode_index = selected_mode;
                get_mode(width, height);
            }
            return;
        }
        find_startup_mode();
    }
    /* Graphics defaults may reset the index again before the main menu. */
    if (width && height && !startup_finished && game_mode_index)
        *game_mode_index = selected_mode;
    get_mode(width, height);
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
            if (!memcmp(name, "MainMenu.fng", sizeof("MainMenu.fng"))) {
                server_requested = FALSE;
                startup_finished = TRUE;
            }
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

static BOOL install_resolution(const WCHAR *config_path)
{
    static const WCHAR name[] = L"NFSMostWanted.WidescreenFix.asi";
    widescreen = (uintptr_t)GetModuleHandleW(name);
    if (!widescreen) {
        /* The loader may scan this ASI before the Widescreen Fix. */
        WCHAR path[MAX_PATH];
        lstrcpyW(path, config_path);
        WCHAR *filename = path + lstrlenW(path);
        while (filename > path && filename[-1] != L'\\')
            --filename;
        if (filename == path || (size_t)(filename - path) + ARRAYSIZE(name) > ARRAYSIZE(path))
            return FALSE;
        lstrcpyW(filename, name);
        widescreen = (uintptr_t)LoadLibraryW(path);
    }
    if (!widescreen)
        return FALSE;
    const IMAGE_DOS_HEADER *dos = (const void *)widescreen;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew < (LONG)sizeof(*dos) || dos->e_lfanew > 4096)
        return FALSE;
    const IMAGE_NT_HEADERS32 *pe = (const void *)(widescreen + dos->e_lfanew);
    if (pe->Signature != IMAGE_NT_SIGNATURE || pe->OptionalHeader.SizeOfImage != WSF_SIZE ||
        pe->OptionalHeader.CheckSum != 0x0066fd6e)
        return FALSE;
    /* Its exported initializer is idempotent and can also be called by the ASI loader. */
    void (__cdecl *initialize)(void) = (void (__cdecl *)(void))GetProcAddress((HMODULE)widescreen, "InitializeASI");
    if (!initialize)
        return FALSE;
    initialize();
    uintptr_t site = widescreen + WSF_GET_MODE;
    const unsigned char expected[] = {0x55, 0x8b, 0xec, 0x83, 0xec, 0x0c};
    unsigned char head[sizeof(expected)];
    if (!read_memory(site, head, sizeof(head)) || memcmp(head, expected, sizeof(head)))
        return FALSE;
    get_mode = (GetMode)copy_prologue(site, sizeof(head));
    return get_mode && patch_branch(site, 0xe9, (uintptr_t)choose_startup_mode);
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
    if (!set_mode && !create_server)
        return;
    HMODULE pinned;
    if (!supported_game() || !GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                                               (const char *)(uintptr_t)InitializeASI, &pinned)) {
        report("PartyDeck NFSMW: startup assistance unavailable for this executable.\n");
        return;
    }
    BOOL active_frame = install_frame();
    if (set_mode && (!active_frame || !install_resolution(path)))
        report("PartyDeck NFSMW: split-screen startup hook unavailable.\n");
    if (create_server && !active_frame)
        report("PartyDeck NFSMW: native LAN host hook unavailable.\n");
    if (create_server && active_frame)
        report("PartyDeck NFSMW: native LAN host active on J1.\n");
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH)
        instance = self;
    return TRUE;
}
