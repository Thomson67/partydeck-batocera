#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <xinput.h>
#include <D2RLPlugin/api.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <initializer_list>

namespace {
using namespace D2RL;

constexpr PluginInfo Info{
    .infoSize = PluginInfoSize,
    .abiVersion = D2RL_PLUGIN_ABI_VERSION,
    .id = "partydeck-lan",
    .name = "PartyDeck LAN",
    .version = "0.3.1",
    .author = "PartyDeck",
    .description = "Automate private LAN joining and apply the native camera zoom.",
    .flags = PluginFlags::Client | PluginFlags::NativeHooks,
    .reserved = {},
};
constexpr auto Panel = "D2RLoaderMultiplayerPanel";
constexpr auto Channel = "D2RLoaderMultiplayerPanelMessage";
constexpr auto WidgetSuccess = Widgets::Result::Success;

const ThreadService* threads;
const WidgetService* widgets;
bool host;
bool in_game;
bool queued;
char address[16];
wchar_t ready_path[1024];
ULONGLONG deadline;
ULONGLONG next_tick;

int zoom_steps;
using CameraFunction = void (*)(void*, float) noexcept;
CameraFunction camera_update;
CameraFunction camera_wheel;
const PluginContext* camera_context;
float zoom_duration, wheel_gain, wheel_unit;
struct ZoomRequest {
    ULONGLONG apply_at : 63;
    ULONGLONG restore_original : 1;
};
std::atomic<ZoomRequest> pending_zoom{};
std::atomic<float> original_zoom{-1.0f};
std::atomic<bool> configured_zoom_active{false};
ULONGLONG zoom_expires, next_pad_poll, chord_since;
bool zoom_queued, zoom_in_game, chord_used;
HMODULE xinput;
decltype(&XInputGetState) get_pad_state;
DWORD pad_index = XUSER_MAX_COUNT;
uint64_t zoom_generation = UINT64_MAX;

enum class Step { Idle, Opened, HostOptions, JoinOptions };
Step step = Step::Idle;

bool same(const char* lhs, const char* rhs) noexcept {
    return lhs && std::strcmp(lhs, rhs) == 0;
}

bool action(const PluginContext* ctx, const char* command) noexcept {
    const Widgets::UiAction message{
        .structSize = Widgets::UiActionSize,
        .flags = 0,
        .target = Channel,
        .command = command,
        .text = "",
    };
    return widgets->dispatchUiAction(ctx, &message) == WidgetSuccess;
}

void tick(const PluginContext*, void*) noexcept;

void queue(const PluginContext* ctx) noexcept {
    if (!queued && step != Step::Idle)
        queued = threads->runOnUiThread(ctx, tick, nullptr) == Threads::Result::Success;
}

void tick(const PluginContext* ctx, void*) noexcept {
    queued = false;
    if (step == Step::Idle || in_game)
        return;
    const ULONGLONG now = GetTickCount64();
    if (now < next_tick) {
        queue(ctx);
        return;
    }
    next_tick = now + 250;

    // Guests wait for PartyDeck to observe the actual host listening socket.
    if (step == Step::Opened && !host && GetFileAttributesW(ready_path) == INVALID_FILE_ATTRIBUTES) {
        queue(ctx);
        return;
    }
    Widgets::WidgetHandle panel{};
    if (widgets->findPanel(ctx, Panel, &panel) == WidgetSuccess) {
        if (step == Step::Opened) {
            step = host ? Step::HostOptions : Step::JoinOptions;
            deadline = now + 8000;
            if (action(ctx, host ? "ShowHost" : "OpenDirectJoin")) {
                queue(ctx);
                return;
            }
        } else if (step == Step::HostOptions) {
            step = Step::Idle;
            if (action(ctx, "CreateGame")) {
                ctx->LogInfo("PartyDeck LAN: requested a LAN Only game.");
                return;
            }
        } else {
            Widgets::WidgetHandle field{};
            char input[64]{};
            uint32_t size{};
            // The session's state.json pre-fills the address. Verify the
            // native dialog has loaded it before sending a join request.
            if (widgets->findWidget(ctx, panel, "DirectJoinAddressInput", &field) == WidgetSuccess
                && widgets->getInputText(ctx, field, input, sizeof(input), &size) == WidgetSuccess
                && same(input, address)) {
                step = Step::Idle;
                if (action(ctx, "JoinDirect")) {
                    ctx->LogInfo("PartyDeck LAN: requested to join P1.");
                    return;
                }
            } else if (now < deadline) {
                queue(ctx);
                return;
            }
        }
    } else if (now < deadline) {
        queue(ctx);
        return;
    }
    step = Step::Idle;
    ctx->LogWarn("PartyDeck LAN: the menu could not be automated. Continue manually.");
}

SharedEvents::UiMessageAction on_message(const PluginContext* ctx, const SharedEvents::UiMessageEvent* event,
                                         void*) noexcept {
    if (same(event->target, "PanelManager") && same(event->text, Panel)) {
        if (same(event->command, "OpenPanel") && !in_game && step == Step::Idle) {
            step = Step::Opened;
            next_tick = GetTickCount64() + 250;
            deadline = next_tick + 8000;
            queue(ctx);
        } else if (same(event->command, "ClosePanel")) {
            step = Step::Idle;
        }
    } else if (same(event->target, Channel)
               && (same(event->command, "Close") || same(event->command, "CloseDirectJoin")
                   || same(event->command, "CancelDirectJoin"))) {
        step = Step::Idle;
    }
    return SharedEvents::UiMessageAction::Continue;
}

// Locate the two small camera functions in the mapped game image. Compare
// instruction sequences on both sides of the RIP-relative constants, then
// require both functions to reference the same duration before hooking.
struct CameraCode {
    const uint8_t* update{};
    const uint8_t* wheel{};
};

bool find_camera_functions(const uint8_t* code, size_t size, CameraCode& result) noexcept {
    static constexpr uint8_t update_start[] = {
        0xf3, 0x0f, 0x10, 0x59, 0x0c, 0x0f, 0x57, 0xd2, 0xf3, 0x0f, 0x10, 0x41, 0x10, 0xf3, 0x0f, 0x5c, 0xc3,
    };
    static constexpr uint8_t update_end[] = {
        0xf3, 0x0f, 0x5c, 0xd1, 0xf3, 0x0f, 0x59, 0x49, 0x08, 0xf3, 0x0f, 0x59, 0x11, 0xf3, 0x0f, 0x58, 0xd1,
        0xf3, 0x0f, 0x11, 0x51, 0x04, 0xc3,
    };
    static constexpr uint8_t wheel_body[] = {
        0x0f, 0x57, 0xc0, 0xc6, 0x41, 0x18, 0x01, 0xf3, 0x0f, 0x58, 0x49, 0x0c, 0x0f, 0x2f, 0xc1,
        0xf3, 0x0f, 0x11, 0x4c, 0x24, 0x10, 0x77, 0x1b, 0x0f, 0x2f, 0x0d,
    };
    static constexpr uint8_t wheel_end[] = {
        0x48, 0x8d, 0x44, 0x24, 0x10, 0x48, 0x0f, 0x47, 0xc2, 0xf3, 0x0f, 0x10, 0x00,
        0xf3, 0x0f, 0x11, 0x41, 0x14, 0xf3, 0x0f, 0x11, 0x41, 0x10, 0xc3,
    };
    for (size_t i = 0; i + 0x45 <= size; ++i) {
        const auto* p = code + i;
        if (p[0] != 0xf3 || p[1] != 0x0f)
            continue;
        if (i + 0xc5 <= size && std::memcmp(p, update_start, sizeof(update_start)) == 0
            && std::memcmp(p + 0x6d, "\xf3\x0f\x5e\x0d", 4) == 0
            && std::memcmp(p + 0xae, update_end, sizeof(update_end)) == 0) {
            if (result.update)
                return false;
            result.update = p;
        } else if (std::memcmp(p + 2, "\x59\x0d", 2) == 0
                   && std::memcmp(p + 8, wheel_body, sizeof(wheel_body)) == 0
                   && std::memcmp(p + 0x26, "\x48\x8d\x15", 3) == 0
                   && std::memcmp(p + 0x2d, wheel_end, sizeof(wheel_end)) == 0) {
            if (result.wheel)
                return false;
            result.wheel = p;
        }
    }
    return true;
}

uintptr_t rip_target(const uint8_t* displacement) noexcept {
    int32_t offset{};
    std::memcpy(&offset, displacement, sizeof(offset));
    return reinterpret_cast<uintptr_t>(displacement + sizeof(offset)) + offset;
}

template <typename T>
bool read_image(uintptr_t address, T& value) noexcept {
    SIZE_T count{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address), &value, sizeof(T), &count)
        && count == sizeof(T);
}

void update_zoom(void* camera, float elapsed) noexcept {
    camera_update(camera, elapsed);
    auto request = pending_zoom.load();
    if (!camera || !request.apply_at || GetTickCount64() < request.apply_at)
        return;

    // The native wheel function adds a delta to the current zoom transition
    // time and clamps the result. Resolve an absolute level from that state.
    float current{};
    std::memcpy(&current, static_cast<const uint8_t*>(camera) + 0x0c, sizeof(current));
    if (!(current >= 0.0f && current <= zoom_duration + 0.001f)
        || !pending_zoom.compare_exchange_strong(request, {}))
        return;
    float initial = original_zoom.load();
    if (initial < 0.0f) {
        original_zoom.store(current);
        initial = current;
    }
    const float target = request.restore_original ? initial
        : std::min(zoom_duration, zoom_steps * wheel_unit * wheel_gain);
    camera_wheel(camera, (target - current) / wheel_gain);
    configured_zoom_active.store(!request.restore_original);
    camera_context->LogInfo(request.restore_original
        ? "PartyDeck zoom: original camera level restored."
        : "PartyDeck zoom: configured camera level applied.");
}

bool install_camera_zoom(const PluginContext* ctx) noexcept {
    const uintptr_t base = ctx->exeBase;
    IMAGE_DOS_HEADER dos{};
    IMAGE_NT_HEADERS64 nt{};
    IMAGE_SECTION_HEADER text{};
    if (!base || !read_image(base, dos) || dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < 0
        || dos.e_lfanew > 4096 || !read_image(base + dos.e_lfanew, nt) || nt.Signature != IMAGE_NT_SIGNATURE
        || nt.OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC
        || !nt.FileHeader.NumberOfSections || nt.FileHeader.SizeOfOptionalHeader != sizeof(IMAGE_OPTIONAL_HEADER64)
        || !read_image(base + dos.e_lfanew + sizeof(nt), text) || std::memcmp(text.Name, ".text", 6) != 0)
        return false;
    const auto image_size = nt.OptionalHeader.SizeOfImage;
    if (text.VirtualAddress >= image_size || text.Misc.VirtualSize > image_size - text.VirtualAddress)
        return false;

    CameraCode found;
    const auto begin = base + text.VirtualAddress;
    const auto end = begin + text.Misc.VirtualSize;
    for (auto cursor = begin; cursor < end;) {
        MEMORY_BASIC_INFORMATION region{};
        if (!VirtualQuery(reinterpret_cast<const void*>(cursor), &region, sizeof(region)))
            return false;
        const auto next = std::min(end, reinterpret_cast<uintptr_t>(region.BaseAddress) + region.RegionSize);
        if (next <= cursor)
            return false;
        if (region.State == MEM_COMMIT
            && (region.Protect == PAGE_EXECUTE_READ || region.Protect == PAGE_EXECUTE_READWRITE
                || region.Protect == PAGE_EXECUTE_WRITECOPY)) {
            if (!find_camera_functions(reinterpret_cast<const uint8_t*>(cursor), next - cursor, found))
                return false;
        }
        cursor = next;
    }
    if (!found.update || !found.wheel || image_size < sizeof(float))
        return false;
    const auto duration = rip_target(found.update + 0x71);
    const auto gain = rip_target(found.wheel + 4);
    if (duration != rip_target(found.wheel + 0x22) || duration != rip_target(found.wheel + 0x29)
        || duration < base || duration - base > image_size - sizeof(float)
        || gain < base || gain - base > image_size - sizeof(float)
        || !read_image(duration, zoom_duration) || !read_image(gain, wheel_gain)
        || !std::isfinite(zoom_duration) || !std::isfinite(wheel_gain)
        || zoom_duration <= 0.0f || wheel_gain <= 0.0f)
        return false;

    // Builds can pass wheel notches or Win32 wheel units to the camera.
    const float range = zoom_duration / wheel_gain;
    if (range >= 3.0f && range <= 24.0f)
        wheel_unit = 1.0f;
    else if (range >= 3.0f * WHEEL_DELTA && range <= 24.0f * WHEEL_DELTA)
        wheel_unit = WHEEL_DELTA;
    else
        return false;

    camera_context = ctx;
    camera_wheel = reinterpret_cast<CameraFunction>(reinterpret_cast<uintptr_t>(found.wheel));
    uint8_t expected[32];
    std::memcpy(expected, found.update, sizeof(expected));
    return ctx->InstallInlineHook(reinterpret_cast<uintptr_t>(found.update) - base, expected,
                                  sizeof(expected), update_zoom, &camera_update);
}

bool read_zoom_chord() noexcept {
    constexpr WORD chord = XINPUT_GAMEPAD_LEFT_THUMB | XINPUT_GAMEPAD_RIGHT_THUMB;
    XINPUT_STATE pad{};
    if (pad_index < XUSER_MAX_COUNT && get_pad_state(pad_index, &pad) == ERROR_SUCCESS)
        return (pad.Gamepad.wButtons & chord) == chord;
    for (pad_index = 0; pad_index < XUSER_MAX_COUNT; ++pad_index) {
        if (get_pad_state(pad_index, &pad) == ERROR_SUCCESS)
            return (pad.Gamepad.wButtons & chord) == chord;
    }
    return false;
}

void request_zoom(ULONGLONG now, bool restore_original, ULONGLONG delay = 0) noexcept {
    zoom_expires = now + delay + 8000;
    pending_zoom.store({now + delay, restore_original});
}

void zoom_tick(const PluginContext* ctx, void*) noexcept {
    zoom_queued = false;
    if (!zoom_in_game)
        return;
    const auto now = GetTickCount64();
    if (now >= zoom_expires && pending_zoom.exchange({}).apply_at)
        ctx->LogWarn("PartyDeck zoom: camera did not accept the requested zoom.");
    if (get_pad_state && now >= next_pad_poll) {
        const bool held = read_zoom_chord();
        next_pad_poll = now + (pad_index < XUSER_MAX_COUNT ? 50 : 1000);
        if (!held) {
            chord_since = 0;
            chord_used = false;
        } else if (!chord_since) {
            chord_since = now;
        } else if (!chord_used && now - chord_since >= 500) {
            chord_used = true;
            request_zoom(now, configured_zoom_active.load());
        }
    }
    if (get_pad_state || pending_zoom.load().apply_at) {
        zoom_queued = threads->runOnUiThread(ctx, zoom_tick, nullptr) == Threads::Result::Success;
        if (!zoom_queued)
            ctx->LogWarn("PartyDeck zoom: controller polling could not be queued.");
    }
}

void gameplay(const PluginContext* ctx, const Lifecycle::GameplayEvent* event, void*) noexcept {
    if (event->kind == Lifecycle::GameplayEventKind::LocalPlayerReady) {
        if (!zoom_steps || zoom_generation == event->sessionGeneration)
            return;
        zoom_generation = event->sessionGeneration;
        zoom_in_game = true;
        chord_since = 0;
        chord_used = false;
        next_pad_poll = 0;
        original_zoom.store(-1.0f);
        configured_zoom_active.store(false);
        request_zoom(GetTickCount64(), false, 900);
        if (!zoom_queued)
            zoom_tick(ctx, nullptr);
    } else {
        in_game = event->kind == Lifecycle::GameplayEventKind::GameJoined;
        step = Step::Idle;
        if (!in_game) {
            zoom_in_game = false;
            pending_zoom.store({});
        }
    }
}
} // namespace

D2RL_PLUGIN_EXPORT auto D2RLoaderGetPluginInfo() noexcept -> const D2RL::PluginInfo* {
    return &Info;
}

D2RL_PLUGIN_EXPORT bool D2RLoaderLoadPlugin(const D2RL::PluginContext* ctx) noexcept {
    char mode[16]{};
    const DWORD mode_length = GetEnvironmentVariableA("PARTYDECK_D2R", mode, sizeof(mode));
    if (!mode_length || mode_length >= sizeof(mode))
        return false;
    const bool automatic = same(mode, "automatic");
    if (automatic) {
        char local[16]{};
        DWORD length = GetEnvironmentVariableA("PARTYDECK_D2R_HOST", address, sizeof(address));
        if (!length || length >= sizeof(address))
            return false;
        length = GetEnvironmentVariableA("PARTYDECK_PRIVATE_LAN_IP", local, sizeof(local));
        if (!length || length >= sizeof(local))
            return false;
        host = same(local, address);
        if (!host) {
            length = GetEnvironmentVariableW(L"PARTYDECK_D2R_READY", ready_path, 1024);
            if (!length || length >= 1024)
                return false;
        }
    }
    char zoom[2]{};
    if ((automatic || same(mode, "manual"))
        && GetEnvironmentVariableA("PARTYDECK_D2R_ZOOM", zoom, sizeof(zoom)) == 1 && zoom[0] >= '1' && zoom[0] <= '8') {
        zoom_steps = zoom[0] - '0';
    }
    if (!automatic && !zoom_steps)
        return false;

    const LifecycleService* lifecycle{};
    const SharedEventService* events{};
    if (ctx->QueryService(&threads) != ServiceQueryResult::Success
        || ctx->QueryService(&lifecycle) != ServiceQueryResult::Success
        || !HasThreadServiceField(threads, ThreadServiceRequiredSize)
        || !HasLifecycleServiceField(lifecycle, LifecycleServiceRequiredSize)
        || (automatic && (ctx->QueryService(&widgets) != ServiceQueryResult::Success
                          || ctx->QueryService(&events) != ServiceQueryResult::Success
                          || !HasWidgetServiceField(widgets, WidgetServiceRequiredSize)
                          || !HasSharedEventServiceField(events, SharedEventServiceRequiredSize)))) {
        ctx->LogWarn("PartyDeck LAN: required SDK services are unavailable.");
        return false;
    }
    using Kind = Lifecycle::GameplayEventKind;
    for (const auto kind : {Kind::GameJoined, Kind::GameLeft, Kind::LocalPlayerReady}) {
        if ((kind == Kind::LocalPlayerReady && !zoom_steps) || (kind == Kind::GameJoined && !automatic))
            continue;
        Lifecycle::GameplayEventListener listener{};
        listener.structSize = sizeof(listener);
        listener.kind = kind;
        listener.callback = gameplay;
        Lifecycle::ListenerHandle handle{};
        if (lifecycle->registerGameplayEventListener(ctx, &listener, &handle) != Lifecycle::Result::Success)
            return false;
    }
    if (automatic) {
        SharedEvents::UiMessageListener listener{};
        listener.structSize = sizeof(listener);
        listener.callback = on_message;
        SharedEvents::ListenerHandle handle{};
        if (events->registerUiMessageListener(ctx, &listener, &handle) != SharedEvents::Result::Success)
            return false;
    }
    if (zoom_steps && !install_camera_zoom(ctx)) {
        ctx->LogWarn("PartyDeck zoom: this game build's camera functions could not be verified.");
        zoom_steps = 0;
    }
    if (zoom_steps) {
        xinput = LoadLibraryExW(L"xinput9_1_0.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (xinput)
            get_pad_state = reinterpret_cast<decltype(get_pad_state)>(
                reinterpret_cast<uintptr_t>(GetProcAddress(xinput, "XInputGetState")));
        ctx->LogInfo(get_pad_state
            ? "PartyDeck zoom: native camera available; hold L3 + R3 to toggle."
            : "PartyDeck zoom: native camera available; XInput shortcut unavailable.");
    }
    return automatic || zoom_steps;
}

D2RL_PLUGIN_EXPORT void D2RLoaderUnloadPlugin() noexcept {
    zoom_in_game = false;
    pending_zoom.store({});
    if (xinput)
        FreeLibrary(xinput);
}
