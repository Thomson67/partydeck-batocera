// The game's Bink decoder still handles every frame and every audio track.
// Only suppress P2's copy while P1 is playing the same movie with sound.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include <wchar.h>

enum { SLOTS = 8, EXPIRES_MS = 500 };
typedef struct {
    volatile LONG generation;
    uint32_t key_low, key_high, tick;
} Playback;
_Static_assert(sizeof(Playback) == 16, "shared playback layout");

typedef struct {
    void *handle;
    uint64_t key;
    BOOL enabled, paused, suppressed;
} Movie;

static INIT_ONCE once = INIT_ONCE_STATIC_INIT;
static SRWLOCK lock = SRWLOCK_INIT;
static Movie movies[SLOTS];
static Playback *shared;
static BOOL first_player;
static void *(WINAPI *open_movie)(const char *, DWORD);
static void (WINAPI *close_movie)(void *);
static int (WINAPI *decode_frame)(void *);
static int (WINAPI *set_sound)(void *, int);
static int (WINAPI *pause_movie)(void *, int);

static BOOL CALLBACK initialize(INIT_ONCE *init, void *arg, void **ctx) {
    (void)init; (void)arg; (void)ctx;
    HMODULE bink = GetModuleHandleW(L"binkw32.dll"); // other Bink imports forward here
    if (!bink) return FALSE;
    open_movie = (void *)GetProcAddress(bink, "_BinkOpen@8");
    close_movie = (void *)GetProcAddress(bink, "_BinkClose@4");
    decode_frame = (void *)GetProcAddress(bink, "_BinkDoFrame@4");
    set_sound = (void *)GetProcAddress(bink, "_BinkSetSoundOnOff@8");
    pause_movie = (void *)GetProcAddress(bink, "_BinkPause@8");
    if (!open_movie || !close_movie || !decode_frame || !set_sound || !pause_movie) return FALSE;

    WCHAR role[4], path[MAX_PATH];
    if (GetEnvironmentVariableW(L"PARTYDECK_FABLE3_MOVIE_ROLE", role, 4) != 2) return TRUE;
    first_player = wcscmp(role, L"j1") == 0;
    if (!first_player && wcscmp(role, L"j2") != 0) return TRUE;
    DWORD length = GetModuleFileNameW(GetModuleHandleW(L"pdmovie.dll"), path, MAX_PATH);
    if (length < 4 || length >= MAX_PATH) return TRUE;
    wcscpy(path + length - 4, L".dat");
    HANDLE file = CreateFileW(path, first_player ? GENERIC_READ | GENERIC_WRITE : GENERIC_READ,
                              FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                              OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return TRUE;
    if (GetFileSize(file, NULL) == sizeof(Playback) * SLOTS) {
        HANDLE map = CreateFileMappingW(file, NULL, first_player ? PAGE_READWRITE : PAGE_READONLY, 0, 0, NULL);
        if (map) {
            shared = MapViewOfFile(map, first_player ? FILE_MAP_WRITE : FILE_MAP_READ, 0, 0, 0);
            CloseHandle(map);
        }
    }
    CloseHandle(file);
    return TRUE;
}

static uint64_t movie_key(const char *source, DWORD flags) {
    // Compare the same header and initial frame index for filename-based
    // and memory-based playback. Do not rely on translated filenames.
    unsigned char sample[4096];
    DWORD count = 0;
    if (flags & 0x04000000) {
        uint32_t file_size_minus_eight;
        memcpy(&file_size_minus_eight, source + 4, sizeof file_size_minus_eight);
        uint64_t size = (uint64_t)file_size_minus_eight + 8;
        if (size < 44) return 0;
        count = size < sizeof sample ? (DWORD)size : sizeof sample;
        memcpy(sample, source, count);
    } else {
        HANDLE file = CreateFileA(source, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                  NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (file == INVALID_HANDLE_VALUE) return 0;
        BOOL ok = ReadFile(file, sample, sizeof sample, &count, NULL);
        CloseHandle(file);
        if (!ok || count < 44) return 0;
    }
    if (memcmp(sample, "BIK", 3) && memcmp(sample, "KB2", 3)) return 0;
    if (!sample[40] && !sample[41] && !sample[42] && !sample[43]) return 0;
    uint64_t key = UINT64_C(14695981039346656037);
    for (DWORD i = 0; i < count; i++) key = (key ^ sample[i]) * UINT64_C(1099511628211);
    return key;
}

static DWORD now_ms(void) {
    FILETIME time;
    GetSystemTimeAsFileTime(&time); // one clock for both Wine prefixes
    ULARGE_INTEGER stamp;
    stamp.LowPart = time.dwLowDateTime;
    stamp.HighPart = time.dwHighDateTime;
    return (DWORD)(stamp.QuadPart / 10000);
}

static void publish(int slot, uint64_t key, DWORD now) {
    Playback *p = &shared[slot];
    InterlockedIncrement(&p->generation);
    p->key_low = (uint32_t)key;
    p->key_high = (uint32_t)(key >> 32);
    p->tick = now;
    InterlockedIncrement(&p->generation);
}

static BOOL playing(uint64_t key, DWORD now) {
    for (int i = 0; i < SLOTS; i++) {
        const volatile Playback *p = &shared[i];
        LONG before = p->generation;
        MemoryBarrier();
        uint64_t id = ((uint64_t)p->key_high << 32) | p->key_low;
        DWORD tick = p->tick;
        MemoryBarrier();
        if (!(before & 1) && before == p->generation && id == key && (DWORD)(now - tick) <= EXPIRES_MS)
            return TRUE;
    }
    return FALSE;
}

static int find_movie(void *handle) {
    for (int i = 0; i < SLOTS; i++) if (movies[i].handle == handle) return i;
    return -1;
}

void *WINAPI movie_open(const char *source, DWORD flags) {
    if (!InitOnceExecuteOnce(&once, initialize, NULL, NULL)) return NULL;
    void *handle = open_movie(source, flags);
    if (!shared || !handle) return handle;
    uint64_t key = movie_key(source, flags);
    if (!key) return handle;
    AcquireSRWLockExclusive(&lock);
    int i = find_movie(NULL);
    if (i >= 0) movies[i] = (Movie){ .handle = handle, .key = key, .enabled = TRUE };
    ReleaseSRWLockExclusive(&lock);
    return handle;
}

int WINAPI movie_frame(void *handle) {
    if (!InitOnceExecuteOnce(&once, initialize, NULL, NULL)) return 0;
    if (shared) {
        AcquireSRWLockExclusive(&lock);
        int i = find_movie(handle);
        if (handle && i >= 0) {
            Movie *m = &movies[i];
            DWORD now = now_ms();
            if (first_player) {
                if (m->enabled && !m->paused) publish(i, m->key, now);
            } else {
                BOOL suppress = playing(m->key, now);
                if (suppress != m->suppressed) {
                    if (m->enabled) set_sound(handle, !suppress);
                    m->suppressed = suppress;
                }
            }
        }
        ReleaseSRWLockExclusive(&lock);
    }
    return decode_frame(handle);
}

int WINAPI movie_sound(void *handle, int enabled) {
    if (!InitOnceExecuteOnce(&once, initialize, NULL, NULL)) return 0;
    AcquireSRWLockExclusive(&lock);
    int i = find_movie(handle);
    if (handle && i >= 0) {
        movies[i].enabled = enabled != 0;
        if (first_player && !enabled) publish(i, 0, 0);
        if (!first_player && movies[i].suppressed) enabled = 0;
    }
    int result = set_sound(handle, enabled);
    ReleaseSRWLockExclusive(&lock);
    return result;
}

int WINAPI movie_pause(void *handle, int paused) {
    if (!InitOnceExecuteOnce(&once, initialize, NULL, NULL)) return 0;
    AcquireSRWLockExclusive(&lock);
    int i = find_movie(handle);
    if (handle && i >= 0) {
        movies[i].paused = paused != 0;
        if (first_player && paused) publish(i, 0, 0);
    }
    int result = pause_movie(handle, paused);
    ReleaseSRWLockExclusive(&lock);
    return result;
}

void WINAPI movie_close(void *handle) {
    if (!InitOnceExecuteOnce(&once, initialize, NULL, NULL)) return;
    AcquireSRWLockExclusive(&lock);
    int i = find_movie(handle);
    if (handle && i >= 0) {
        if (first_player) publish(i, 0, 0);
        movies[i] = (Movie){0};
    }
    ReleaseSRWLockExclusive(&lock);
    close_movie(handle);
}
