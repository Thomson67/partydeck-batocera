#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <D2RLPlugin/api.h>
#include <cstring>
#include <initializer_list>

namespace {
using namespace D2RL;

constexpr PluginInfo Info{
    .infoSize = PluginInfoSize,
    .abiVersion = D2RL_PLUGIN_ABI_VERSION,
    .id = "partydeck-lan",
    .name = "PartyDeck LAN",
    .version = "0.2.1",
    .author = "PartyDeck",
    .description = "Automate private LAN joining and apply the native camera zoom.",
    .flags = PluginFlags::Client,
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

WORD zoom_key;
WORD zoom_scan_code;
int zoom_steps;
int wheel_remaining;
DWORD process_id;
bool zoom_queued;
bool zoom_key_held;
uint64_t zoom_generation = UINT64_MAX;
ULONGLONG zoom_next, zoom_deadline;
enum class ZoomStep { Idle, Focus, Hold, Reset, Scroll, Release };
ZoomStep zoom_step = ZoomStep::Idle;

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

bool zoom_input(bool keyboard, DWORD flags, int data = 0) noexcept {
    INPUT input{};
    if (keyboard) {
        input.type = INPUT_KEYBOARD;
        input.ki.wScan = zoom_scan_code;
        input.ki.dwFlags = flags | KEYEVENTF_SCANCODE;
    } else {
        input.type = INPUT_MOUSE;
        input.mi.dwFlags = flags;
        input.mi.mouseData = static_cast<DWORD>(data);
        input.mi.dx = flags == MOUSEEVENTF_MOVE ? 12 : 0;
    }
    return SendInput(1, &input, sizeof(input)) == 1;
}

void stop_zoom() noexcept {
    if (zoom_key_held) {
        zoom_input(true, KEYEVENTF_KEYUP);
        zoom_key_held = false;
    }
    zoom_step = ZoomStep::Idle;
}

void zoom_tick(const PluginContext* ctx, void*) noexcept {
    zoom_queued = false;
    if (zoom_step == ZoomStep::Idle)
        return;
    const auto now = GetTickCount64();
    if (now >= zoom_next) {
        DWORD foreground{};
        GetWindowThreadProcessId(GetForegroundWindow(), &foreground);
        bool ok = true;
        zoom_next = now + 100;
        if (foreground != process_id) {
            if (zoom_step != ZoomStep::Focus || now >= zoom_deadline) {
                stop_zoom();
                ctx->LogWarn("PartyDeck zoom: game window lost focus or never became active.");
                return;
            }
        } else {
            switch (zoom_step) {
            case ZoomStep::Focus:
                // A mouse movement lets the game select mouse/keyboard input before Zoom.
                ok = zoom_input(false, MOUSEEVENTF_MOVE);
                zoom_step = ZoomStep::Hold;
                zoom_next = now + 200;
                break;
            case ZoomStep::Hold:
                if (GetAsyncKeyState(zoom_key) & 0x8000) {
                    stop_zoom();
                    return;
                }
                zoom_scan_code = static_cast<WORD>(MapVirtualKeyW(zoom_key, MAPVK_VK_TO_VSC));
                zoom_key_held = zoom_scan_code && zoom_input(true, 0);
                ok = zoom_key_held;
                zoom_step = ZoomStep::Reset;
                zoom_next = now + 200;
                wheel_remaining = 16;
                break;
            case ZoomStep::Reset:
                if (wheel_remaining == 16) {
                    if (!(GetAsyncKeyState(zoom_key) & 0x8000)) {
                        stop_zoom();
                        ctx->LogWarn("PartyDeck zoom: scan code sent but Zoom key is not held in Windows.");
                        return;
                    }
                    ctx->LogInfo("PartyDeck zoom: Zoom key held in Windows; sending wheel steps.");
                }
                ok = zoom_input(false, MOUSEEVENTF_WHEEL, -WHEEL_DELTA);
                if (--wheel_remaining == 0) {
                    wheel_remaining = zoom_steps;
                    zoom_step = ZoomStep::Scroll;
                }
                break;
            case ZoomStep::Scroll:
                ok = zoom_input(false, MOUSEEVENTF_WHEEL, WHEEL_DELTA);
                if (--wheel_remaining == 0)
                    zoom_step = ZoomStep::Release;
                break;
            case ZoomStep::Release:
                if (zoom_input(true, KEYEVENTF_KEYUP)) {
                    zoom_key_held = false;
                    zoom_step = ZoomStep::Idle;
                    ctx->LogInfo("PartyDeck zoom: key released; wheel steps sent to Windows.");
                    return;
                }
                ok = false;
                break;
            case ZoomStep::Idle:
                return;
            }
        }
        if (!ok) {
            stop_zoom();
            ctx->LogWarn("PartyDeck zoom: native input was rejected.");
            return;
        }
    }
    zoom_queued = threads->runOnUiThread(ctx, zoom_tick, nullptr) == Threads::Result::Success;
    if (!zoom_queued) {
        stop_zoom();
        ctx->LogWarn("PartyDeck zoom: could not queue the remaining inputs.");
    }
}

void gameplay(const PluginContext* ctx, const Lifecycle::GameplayEvent* event, void*) noexcept {
    if (event->kind == Lifecycle::GameplayEventKind::LocalPlayerReady) {
        if (!zoom_steps || zoom_generation == event->sessionGeneration)
            return;
        zoom_generation = event->sessionGeneration;
        stop_zoom();
        zoom_next = GetTickCount64() + 900;
        zoom_deadline = zoom_next + 8000;
        zoom_step = ZoomStep::Focus;
        if (!zoom_queued)
            zoom_tick(ctx, nullptr);
    } else {
        in_game = event->kind == Lifecycle::GameplayEventKind::GameJoined;
        step = Step::Idle;
        if (!in_game)
            stop_zoom();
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
    char zoom[2]{}, key[2]{};
    if ((automatic || same(mode, "manual"))
        && GetEnvironmentVariableA("PARTYDECK_D2R_ZOOM", zoom, sizeof(zoom)) == 1 && zoom[0] >= '1' && zoom[0] <= '8'
        && GetEnvironmentVariableA("PARTYDECK_D2R_ZOOM_KEY", key, sizeof(key)) == 1
        && (key[0] == 'F' || key[0] == 'Z')) {
        zoom_steps = zoom[0] - '0';
        zoom_key = static_cast<WORD>(key[0]);
        process_id = GetCurrentProcessId();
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
    if (!automatic)
        return true;
    SharedEvents::UiMessageListener listener{};
    listener.structSize = sizeof(listener);
    listener.callback = on_message;
    SharedEvents::ListenerHandle handle{};
    return events->registerUiMessageListener(ctx, &listener, &handle) == SharedEvents::Result::Success;
}

D2RL_PLUGIN_EXPORT void D2RLoaderUnloadPlugin() noexcept { stop_zoom(); }
