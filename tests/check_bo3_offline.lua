-- Run from the repository root with Lua 5.1 or later.
local script = "plugins/BO3/partydeck_offline/__init__.lua"
local function frontend()
    __partydeck_offline = nil
    local state = {nav = 12, mode = 2, count = 1, ready = true, calls = 0, refreshed = 0}
    Enum = {LobbyNetworkMode = {LOBBY_NETWORKMODE_LAN = 1, LOBBY_NETWORKMODE_LIVE = 2},
            LobbyType = {LOBBY_TYPE_PRIVATE = 0}}
    Engine = {
        GetCurrentMap = function() return "core_frontend" end,
        GetPrimaryController = function() return 3 end,
        GetLobbyClientCount = function() return state.count end,
        GetLobbyNetworkMode = function() return state.mode end,
        IsInGame = function() return state.playing end,
        IsLobbyActive = function() return not state.inactive end,
        LobbyVM_CallFunc = function(name, event)
            assert(name == "NetworkModeChanged" and event.controller == 3 and event.networkMode == 1)
            state.calls = state.calls + 1
        end
    }
    LUI = {roots = {UIRoot0 = {addElement = function(_, timer)
        assert(not state.timer)
        state.timer = timer
    end}}, UITimer = {newElementTimer = function(ms, once, callback)
        assert(ms == 500 and not once)
        return {tick = callback, close = function() state.closed = true end}
    end}}
    LuaUtils = {LobbyProcessQueueEmpty = function() return state.ready end}
    LobbyData = {UITargets = {UI_MODESELECT = {id = 12}}, GetLobbyNav = function() return state.nav end}
    CoD = {LobbyButtons = {PLAY_ONLINE = {}, PLAY_LOCAL = {}}}
    ForceLobbyButtonUpdate = function(id)
        assert(id == 3)
        state.refreshed = state.refreshed + 1
    end
    dofile(script)
    dofile(script)
    return state
end

local s = frontend()
s.ready = false
s.timer.tick()
s.ready, s.nav = true, 44
s.timer.tick()
s.nav, s.inactive = 12, true
s.timer.tick()
s.inactive, s.playing = false, true
s.timer.tick()
assert(s.calls == 0)
s.playing = false
s.timer.tick()
s.timer.tick()
assert(s.calls == 1)
s.mode = 1
s.timer.tick()
assert(s.closed and s.refreshed == 1 and not CoD.LobbyButtons.PLAY_ONLINE.visibleFunc())
assert(not CoD.LobbyButtons.PLAY_LOCAL.visibleFunc)

s = frontend()
s.mode = 1
s.timer.tick()
assert(s.closed and s.calls == 0)
s = frontend()
s.count = 2
s.timer.tick()
assert(s.closed and s.calls == 0)
s = frontend()
for i = 1, 50 do if not s.closed then s.timer.tick() end end
assert(s.closed and s.calls == 3 and not CoD.LobbyButtons.PLAY_ONLINE.visibleFunc)
print("BO3 offline: menu, queue, primary controller, LAN switch, guests and retry limit verified")
