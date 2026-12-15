/* Per-seat XInput for Dying Light (Win64). No process or device enumeration. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <xinput.h>
#include <stddef.h>

typedef struct {
    DWORD magic;
    volatile DWORD sequence;
    volatile XINPUT_GAMEPAD pad[2];
    volatile LONG seen;
} Frame;
_Static_assert(offsetof(Frame, seen) == 32 && sizeof(Frame) == 36, "pad frame layout");

static HMODULE instance;
static INIT_ONCE once = INIT_ONCE_STATIC_INIT;
static Frame *frame;
static SRWLOCK key_lock = SRWLOCK_INIT;
static DWORD previous;

BOOL WINAPI DllMain(HINSTANCE dll, DWORD reason, LPVOID reserved)
{
    if (reason == DLL_PROCESS_ATTACH) instance = dll;
    if (reason == DLL_PROCESS_DETACH && !reserved && frame) UnmapViewOfFile(frame);
    return TRUE;
}

static BOOL CALLBACK open_frame(PINIT_ONCE init, void *arg, void **context)
{
    (void)init; (void)arg; (void)context;
    static const WCHAR name[] = L"partydeck-pad.bin";
    WCHAR path[1024];
    DWORD n = GetModuleFileNameW(instance, path, ARRAYSIZE(path));
    if (!n || n >= ARRAYSIZE(path)) return TRUE;
    while (n && path[n-1] != '\\' && path[n-1] != '/') --n;
    if (!n || n + ARRAYSIZE(name) > ARRAYSIZE(path)) return TRUE;
    for (unsigned i = 0; i < ARRAYSIZE(name); ++i) path[n+i] = name[i];

    HANDLE file = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ |
                              FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    if (file == INVALID_HANDLE_VALUE) return TRUE;
    HANDLE map = CreateFileMappingW(file, NULL, PAGE_READWRITE, 0, 0, NULL);
    CloseHandle(file);
    if (map) {
        Frame *p = MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(Frame));
        CloseHandle(map);
        if (p && p->magic == 0x31584450) { /* PDX1 */
            frame = p;
            InterlockedOr(&p->seen, 1);
        } else if (p) UnmapViewOfFile(p);
    }
    return TRUE;
}

static DWORD device(DWORD index)
{
    if (index >= 4) return ERROR_BAD_ARGUMENTS;
    InitOnceExecuteOnce(&once, open_frame, NULL, NULL);
    return index == 0 && frame ? ERROR_SUCCESS : ERROR_DEVICE_NOT_CONNECTED;
}

DWORD WINAPI XInputGetState(DWORD index, XINPUT_STATE *state)
{
    if (!state) return ERROR_BAD_ARGUMENTS;
    DWORD error = device(index);
    if (error) return error;
    /* The writer fills the inactive slot before publishing its number.
     * A paused writer always leaves a complete input frame available. */
    for (int retry = 0; retry < 8; ++retry) {
        DWORD seq = frame->sequence;
        MemoryBarrier();
        XINPUT_GAMEPAD pad = frame->pad[seq & 1];
        MemoryBarrier();
        if (seq != frame->sequence) continue;
        state->dwPacketNumber = seq;
        state->Gamepad = pad;
        LONG bits = pad.wButtons ? 6 : 2;
        if ((frame->seen & bits) != bits) InterlockedOr(&frame->seen, bits);
        return ERROR_SUCCESS;
    }
    return ERROR_DEVICE_NOT_CONNECTED;
}

DWORD WINAPI XInputGetStateEx(DWORD index, XINPUT_STATE *state)
{
    return XInputGetState(index, state);
}

DWORD WINAPI XInputGetCapabilities(DWORD index, DWORD flags, XINPUT_CAPABILITIES *caps)
{
    if (!caps || (flags & ~XINPUT_FLAG_GAMEPAD)) return ERROR_BAD_ARGUMENTS;
    DWORD error = device(index);
    if (error) return error;
    *caps = (XINPUT_CAPABILITIES){XINPUT_DEVTYPE_GAMEPAD, XINPUT_DEVSUBTYPE_GAMEPAD, 0,
        {0xf3ff, 255, 255, -1, -1, -1, -1}, {0, 0}};
    return ERROR_SUCCESS;
}

typedef struct {
    XINPUT_CAPABILITIES caps;
    WORD vendor, product, version, reserved;
    DWORD unknown;
} ExtendedCaps;

DWORD WINAPI XInputGetCapabilitiesEx(DWORD kind, DWORD index, DWORD flags, ExtendedCaps *out)
{
    (void)kind;
    if (!out) return ERROR_BAD_ARGUMENTS;
    DWORD error = XInputGetCapabilities(index, flags, &out->caps);
    if (!error) {
        out->vendor = 0x045e;
        out->product = 0x028e;
        out->version = 0x0114;
        out->reserved = 0;
        out->unknown = 0;
    }
    return error;
}

/* Each sandbox has its own pad even when the other screen has desktop focus. */
void WINAPI XInputEnable(BOOL enable) { (void)enable; }

DWORD WINAPI XInputSetState(DWORD index, XINPUT_VIBRATION *motors)
{
    return motors ? device(index) : ERROR_BAD_ARGUMENTS;
}

DWORD WINAPI XInputGetBatteryInformation(DWORD index, BYTE type, XINPUT_BATTERY_INFORMATION *battery)
{
    if (!battery) return ERROR_BAD_ARGUMENTS;
    DWORD error = device(index);
    if (error) return error;
    *battery = (XINPUT_BATTERY_INFORMATION){type ? BATTERY_TYPE_DISCONNECTED : BATTERY_TYPE_WIRED, 0};
    return ERROR_SUCCESS;
}

DWORD WINAPI XInputGetKeystroke(DWORD index, DWORD flags, XINPUT_KEYSTROKE *key)
{
    static const WORD codes[] = {VK_PAD_DPAD_UP, VK_PAD_DPAD_DOWN, VK_PAD_DPAD_LEFT,
        VK_PAD_DPAD_RIGHT, VK_PAD_START, VK_PAD_BACK, VK_PAD_LTHUMB_PRESS, VK_PAD_RTHUMB_PRESS,
        VK_PAD_LSHOULDER, VK_PAD_RSHOULDER, VK_PAD_LTRIGGER, VK_PAD_RTRIGGER,
        VK_PAD_A, VK_PAD_B, VK_PAD_X, VK_PAD_Y};
    XINPUT_STATE state;
    if (flags || !key) return ERROR_BAD_ARGUMENTS;
    DWORD error = XInputGetState(index == 255 ? 0 : index, &state);
    if (error) return error;
    DWORD down = state.Gamepad.wButtons;
    if (state.Gamepad.bLeftTrigger > XINPUT_GAMEPAD_TRIGGER_THRESHOLD) down |= 0x400;
    if (state.Gamepad.bRightTrigger > XINPUT_GAMEPAD_TRIGGER_THRESHOLD) down |= 0x800;
    AcquireSRWLockExclusive(&key_lock);
    error = ERROR_EMPTY;
    for (DWORD i = 0; i < ARRAYSIZE(codes); ++i) {
        DWORD bit = 1u << i;
        if (!((down ^ previous) & bit)) continue;
        previous ^= bit;
        *key = (XINPUT_KEYSTROKE){codes[i], 0, (down & bit) ? XINPUT_KEYSTROKE_KEYDOWN :
                                 XINPUT_KEYSTROKE_KEYUP, 0, 0};
        error = ERROR_SUCCESS;
        break;
    }
    ReleaseSRWLockExclusive(&key_lock);
    return error;
}

DWORD WINAPI XInputGetDSoundAudioDeviceGuids(DWORD index, GUID *render, GUID *capture)
{
    (void)render; (void)capture;
    DWORD error = device(index);
    return error ? error : ERROR_NOT_SUPPORTED;
}

DWORD WINAPI XInputGetAudioDeviceIds(DWORD index, WCHAR *render, UINT *rlen, WCHAR *capture, UINT *clen)
{
    (void)render; (void)rlen; (void)capture; (void)clen;
    DWORD error = device(index);
    return error ? error : ERROR_NOT_SUPPORTED;
}
