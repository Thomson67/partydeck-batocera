// XLiveLessNess v2.5.1 module for the two private PartyDeck instances.
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#pragma pack(push, 1)
typedef struct {
    uint64_t xuid;
    char name[16];
    DWORD state;
    BYTE session[8];
    DWORD title;
    FILETIME seen;
    BYTE invited_session[8];
    FILETIME invited;
    DWORD length;
    WCHAR presence[22];
} Friend;
#pragma pack(pop)
_Static_assert(sizeof(Friend) == 112, "XONLINE_FRIEND layout");

static HANDLE stop, worker;
static DWORD (WINAPI *signin)(DWORD);
static DWORD (WINAPI *enumerator)(DWORD, size_t, size_t, size_t *, HANDLE *);
static DWORD (WINAPI *enumerate)(HANDLE, void *, size_t, size_t *, void *);
static BOOL (WINAPI *close_handle)(HANDLE);
static DWORD (WINAPI *invite)(DWORD, size_t, const uint64_t *, const WCHAR *, void *);
static char peer_ip[16];
static BOOL host;

// The upstream friends file binds the current LAN address to the authenticated
// XUID. A newly discovered friend is saved before its first invite.
static uint64_t peer_id(const char *file) {
    UINT count = GetPrivateProfileIntA("Friends", "Count", 0, file);
    for (UINT i = 0; i < count && i < 256; i++) {
        char section[24], ip[32], id[24];
        snprintf(section, sizeof section, "Friend%u", i);
        GetPrivateProfileStringA(section, "IP", "", ip, sizeof ip, file);
        if (strcmp(ip, peer_ip)) continue;
        GetPrivateProfileStringA(section, "XUID", "", id, sizeof id, file);
        return strtoull(id, NULL, 16);
    }
    return 0;
}

static BOOL find_ready(uint64_t id, Friend *result) {
    Friend list[100];
    HANDLE h;
    size_t bytes = 0, count = 0;
    if (enumerator(0, 0, 100, &bytes, &h)) return FALSE;
    DWORD error = ERROR_INVALID_DATA;
    if (bytes == sizeof list) error = enumerate(h, list, bytes, &count, NULL);
    close_handle(h);
    for (size_t i = 0; !error && i < count && i < 100; i++) {
        if (list[i].xuid == id && list[i].title == 0x4D53090A &&
            (list[i].state & 0x11) == 0x11) {
            *result = list[i];
            return TRUE;
        }
    }
    return FALSE;
}

static HWND own_window(const wchar_t *cls, HWND owner) {
    HWND h = NULL;
    while ((h = FindWindowExW(NULL, h, cls, NULL))) {
        DWORD pid;
        GetWindowThreadProcessId(h, &pid);
        if (pid == GetCurrentProcessId() && (!owner || GetWindow(h, GW_OWNER) == owner)) return h;
    }
    return NULL;
}

static BOOL accept_invite(const Friend *f) {
    HWND main = own_window(L"XLLNDLLWindowClass", NULL);
    if (!main) return FALSE;
    // The pinned mod exposes Accept in its native Friends window (control 7).
    // Open without taking focus, target the exact invitation, then dismiss it.
    HWND friends = own_window(L"XLLNFriendsV1", main);
    BOOL was_visible = friends && IsWindowVisible(friends);
    DWORD_PTR unused;
    if (!SendMessageTimeoutW(main, WM_APP + 711, 0, 1, SMTO_ABORTIFHUNG, 1000, &unused)) return FALSE;
    friends = own_window(L"XLLNFriendsV1", main);
    if (!friends) return FALSE;
    HWND list = GetDlgItem(friends, 1);
    char label[120];
    snprintf(label, sizeof label, "%.15s  [%s]  Joinable - Invitation received", f->name, peer_ip);
    DWORD_PTR row, selected;
    BOOL sent = list && SendMessageTimeoutA(list, LB_FINDSTRINGEXACT, (WPARAM)-1, (LPARAM)label,
                                            SMTO_ABORTIFHUNG, 1000, &row) && (LRESULT)row != LB_ERR &&
                SendMessageTimeoutW(list, LB_SETCURSEL, row, 0, SMTO_ABORTIFHUNG, 1000, &selected) && selected == row &&
                PostMessageW(friends, WM_COMMAND, 7, 0);
    if (!was_visible) PostMessageW(friends, WM_CLOSE, 0, 0);
    return sent;
}

static DWORD WINAPI run(void *unused) {
    (void)unused;
    char file[MAX_PATH];
    DWORD len = GetModuleFileNameA(GetModuleHandleW(L"xlive.dll"), file, sizeof file);
    if (!len || len >= sizeof file) return 0;
    char *tail = strrchr(file, '\\');
    const char suffix[] = "XLiveLessNess\\friends.ini";
    if (!tail || (size_t)(tail + 1 - file) + sizeof suffix > sizeof file) return 0;
    memcpy(tail + 1, suffix, sizeof suffix);
    while (WaitForSingleObject(stop, 2500) == WAIT_TIMEOUT) {
        if (signin(0) != 2) continue;
        uint64_t id = peer_id(file);
        Friend f;
        if (!id || !find_ready(id, &f)) continue;
        // XInviteSend also verifies that the local host has an available slot.
        if (host) {
            if (invite(0, 1, &id, NULL, NULL) == ERROR_SUCCESS) break;
        } else if ((f.state & 0x08000000) && !memcmp(f.session, f.invited_session, 8)) {
            if (accept_invite(&f)) break;
        }
    }
    return 0;
}

DWORD WINAPI XLLNModulePostInit(void) {
    char role[8];
    DWORD n = GetEnvironmentVariableA("PARTYDECK_FABLE3_AUTOJOIN", role, sizeof role);
    if (!n || n >= sizeof role || (strcmp(role,"j1") && strcmp(role,"j2"))) return 0;
    host = !strcmp(role, "j1");
    n = GetEnvironmentVariableA("PARTYDECK_FABLE3_PEER", peer_ip, sizeof peer_ip);
    if (!n || n >= sizeof peer_ip) return 0;
    HMODULE xl = GetModuleHandleW(L"xlive.dll");
    if (!xl) return ERROR_MOD_NOT_FOUND;
    signin = (void *)GetProcAddress(xl, MAKEINTRESOURCEA(5262));
    enumerator = (void *)GetProcAddress(xl, MAKEINTRESOURCEA(5312));
    enumerate = (void *)GetProcAddress(xl, MAKEINTRESOURCEA(5256));
    close_handle = (void *)GetProcAddress(xl, MAKEINTRESOURCEA(5251));
    invite = (void *)GetProcAddress(xl, MAKEINTRESOURCEA(5316));
    if (!signin || !enumerator || !enumerate || !close_handle || !invite) return ERROR_PROC_NOT_FOUND;
    stop = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (!stop) return GetLastError();
    worker = CreateThread(NULL, 0, run, NULL, 0, NULL);
    return worker ? 0 : GetLastError();
}

DWORD WINAPI XLLNModulePreUninit(void) {
    if (stop) SetEvent(stop);
    if (worker) { WaitForSingleObject(worker, INFINITE); CloseHandle(worker); worker = NULL; }
    if (stop) { CloseHandle(stop); stop = NULL; }
    return 0;
}
