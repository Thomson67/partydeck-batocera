/* Driving camera angle store in CubicCameraMover::Update, identified by
 * ThirteenAG/WidescreenFixesPack, NFSUnderground2.FusionFix/Rendering.ixx.
 * The frontend, rear-view mirror and cinematic cameras use separate paths. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

static uint16_t angle __attribute__((used));

static __attribute__((naked)) void store_angle(void)
{
    __asm__ volatile ("pushl %eax; movw _angle, %ax; movw %ax, 0xc4(%ecx); popl %eax; ret");
}

static BYTE *camera_store(void)
{
    static const BYTE signature[] = {0x75,0x0a,0x8b,0x4e,0x1c,0x66,0x89,0x81,0xc4,0,0,0};
    BYTE *base = (BYTE *)GetModuleHandleW(NULL);
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)base;
    IMAGE_NT_HEADERS32 *nt = (IMAGE_NT_HEADERS32 *)(base + dos->e_lfanew);
    if (nt->FileHeader.Machine != IMAGE_FILE_MACHINE_I386 ||
        nt->OptionalHeader.AddressOfEntryPoint != 0x35bcc7)
        return NULL;
    IMAGE_SECTION_HEADER *section = IMAGE_FIRST_SECTION(nt);
    BYTE *found = NULL;
    for (unsigned i = 0; i < nt->FileHeader.NumberOfSections; ++i, ++section) {
        if (!(section->Characteristics & IMAGE_SCN_CNT_CODE) ||
            !(section->Characteristics & IMAGE_SCN_MEM_READ))
            continue;
        BYTE *start = base + section->VirtualAddress;
        for (size_t j = 0; j + sizeof(signature) <= section->Misc.VirtualSize; ++j) {
            if (start[j] != signature[0] || memcmp(start+j, signature, sizeof(signature)))
                continue;
            if (found)
                return NULL;
            found = start+j+5;
        }
    }
    return found;
}

static BOOL configure(HMODULE self)
{
    WCHAR path[MAX_PATH];
    DWORD length = GetModuleFileNameW(self, path, MAX_PATH);
    if (length < 4 || length >= MAX_PATH)
        return FALSE;
    lstrcpyW(path + length - 4, L".ini");
    UINT degrees = GetPrivateProfileIntW(L"Camera", L"Degrees", 0, path);
    if (degrees < 40 || degrees > 110)
        return FALSE;
    BYTE *site = camera_store();
    HMODULE pinned;
    DWORD protection;
    if (!site || !GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,
                                     (LPCWSTR)(uintptr_t)store_angle, &pinned) ||
        !VirtualProtect(site, 7, PAGE_EXECUTE_READWRITE, &protection))
        return FALSE;
    angle = (uint16_t)((degrees * 65536u + 180u) / 360u);
    BYTE call[7] = {0xe8,0,0,0,0,0x90,0x90};
    uint32_t relative = (uint32_t)(uintptr_t)store_angle - (uint32_t)(uintptr_t)(site+5);
    memcpy(call+1, &relative, sizeof(relative));
    memcpy(site, call, sizeof(call));
    FlushInstructionCache(GetCurrentProcess(), site, sizeof(call));
    VirtualProtect(site, sizeof(call), protection, &protection);
    return TRUE;
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        const char *status = configure(self) ? "PartyDeck NFSU2: driving FOV active.\n"
                                             : "PartyDeck NFSU2: driving FOV unavailable.\n";
        DWORD written;
        WriteFile(GetStdHandle(STD_ERROR_HANDLE), status, lstrlenA(status), &written, NULL);
    }
    return TRUE;
}
