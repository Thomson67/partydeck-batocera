-- Run from the repository root with Lua 5.1+.
local file = assert(io.open("plugins/BO3/partydeck_join.lua", "r"))
local template = file:read("*a")
file:close()
local function frontend(seats)
    __partydeck_join = nil
    local s = {map = "core_frontend", mode = 1, count = 1, nav = 0, calls = 0, checks = 0, idle = true, resets = 0, now = 0}
    Enum = {LobbyNetworkMode = {LOBBY_NETWORKMODE_LAN = 1}}
    Engine = {
        milliseconds = function() return s.now end,
        GetCurrentMap = function() return s.map end,
        GetLobbyNetworkMode = function() return s.mode end,
        GetPrimaryController = function() return 0 end,
        GetUsedControllerCount = function() return s.count end,
        IsInGame = function() return s.playing end,
        GetLobbyUIScreen = function() return s.nav end,
        LobbyVM_CallFunc = function(name, args)
            assert(name == "NetworkModeChanged" and args.controller == 0 and args.networkMode == 1)
            s.resets = s.resets + 1
        end,
        Exec = function(controller, command)
            assert(controller == 0)
            if command == "connect 192.168.247.11:27017" then
                s.calls = s.calls + 1
                return
            end
            local mode = string.match(command, "^exec gamesettings/partydeck/join_(%a+)%.cfg$")
            assert(mode == ({"mp", "zm", "cp", "cp", "resume"})[s.nav])
            s.checks = s.checks + 1
            if s.pending == mode then
                s.calls, s.pending = s.calls + 1, nil
            end
        end
    }
    FileIO = setmetatable({}, {__index = function() error("unsafe file API accessed") end})
    LobbyData = {GetLobbyNav = function() return s.nav end, UITargets = {
        UI_MPLOBBYLANGAME = {id=1}, UI_ZMLOBBYLANGAME = 2,
        UI_CPLOBBYLANGAME = {id=3}, UI_CPLOBBYLANCUSTOMGAME = {id=4}, UI_MODESELECT = {id=5}}}
    LuaUtils = {LobbyProcessQueueEmpty = function() return s.idle end}
    CoD = {LobbyMenus = {AddButtonsForTarget = function(_, _, buttons) return buttons end}}
    local function newRoot()
        return {addElement = function(_, timer)
            s.tick = function() s.now = s.now + 500; timer.tick() end
        end}
    end
    LUI = {roots = {UIRootFull = newRoot()}, UITimer = {newElementTimer = function(ms, once, tick)
        assert(ms == 500 and not once)
        return {tick = tick, close = function(self) self.closed = true end}
    end}}
    local header = 'local host, seats, label = "192.168.247.11:27017", ' .. seats .. ', "REJOINDRE J1"\n'
    header = header .. 'local resetLabel = "RECRÉER LE SALON LAN"\n'
    local run = assert((loadstring or load)(header .. template))
    function s.reload(keepRoot)
        if not keepRoot then LUI.roots.UIRootFull = newRoot() end
        run()
    end
    run()
    run()
    return s
end

for seats = 1, 4 do
    for nav, mode in ipairs({"mp", "zm", "cp", "cp"}) do
        local s = frontend(seats)
        local function wait() for i = 1, 12 do s.tick() end end
        local menu = CoD.LobbyMenus.AddButtonsForTarget
        assert(#menu(0, 0, {}) == 0)
        s.count = seats
        local buttons = menu(0, nav, {{customId = "stock"}})
        assert(#menu(0, nav, buttons) == 3 and buttons[2].optionDisplay == "REJOINDRE J1")
        assert(buttons[3].customId == "partydeckReset")
        s.nav, s.count = (mode == "mp" and 2 or 1), seats
        s.pending = mode
        wait()
        assert(s.calls == 0 and s.pending == mode)
        local checks = s.checks
        s.nav, s.mode = nav, 2
        assert(#menu(0, nav, {}) == 0)
        wait()
        s.mode, s.count = 1, seats - 1
        buttons[2].action()
        wait()
        s.count, s.idle = seats, false
        wait()
        s.idle, s.playing = true, true
        wait()
        s.playing, s.nav = false, 0
        wait()
        s.nav = nav
        s.tick()
        assert(s.calls == 0 and s.checks == checks)
        s.tick()
        assert(s.calls == 1 and not s.pending)
        wait()
        assert(s.calls == 1)
        s.pending, s.map = mode, "loading"
        wait()
        assert(s.calls == 1)
        s.map = "core_frontend"
        wait()
        assert(s.calls == 2)
        buttons[2].action()
        buttons[2].action()
        assert(s.calls == 3)
    end
end
local parallel = frontend(2)
parallel.nav, parallel.count = 2, 2
LobbyData.GetLobbyNav = nil
for i = 1, 800 do parallel.tick() end
assert(parallel.calls == 0 and parallel.checks == 200)
parallel.pending = "zm"
for i = 1, 12 do parallel.tick() end
assert(parallel.calls == 1)
-- BOIII may keep globals while rebuilding the menu and its timers.
local s = frontend(2)
local function wait() for i = 1, 12 do s.tick() end end
s.nav, s.count, s.pending = 2, 2, "zm"
wait()
assert(s.calls == 1)
s.map = "zm_zod"
local old = s.tick
s.reload()
wait()
s.map, s.nav, s.pending = "core_frontend", 5, "resume"
local previousTick = s.tick
s.reload(true)
assert(s.tick ~= previousTick)
local menu = CoD.LobbyMenus.AddButtonsForTarget
local reset = menu(0, 5, {})
assert(#reset == 2 and reset[2].optionDisplay == "RECRÉER LE SALON LAN")
assert(#menu(0, 5, reset) == 2 and #menu(0, 2, {}) == 2)
local checks = s.checks
for i = 1, 12 do old(); previousTick() end
assert(s.checks == checks)
wait()
assert(s.calls == 2 and not s.pending)
-- The guest lost a pad. No partial connection, even from the mode menu.
s.count, s.pending = 1, "resume"
wait()
assert(menu(0, 5, reset)[1].optionDisplay == "REJOINDRE J1 (1/2)")
reset[1].action()
assert(s.calls == 2)
s.mode = 2
assert(#menu(0, 5, {}) == 0)
reset[2].action()
s.mode, s.playing = 1, true
reset[2].action()
assert(s.resets == 0)
s.playing, s.idle, s.nav = false, false, 0
reset[2].action()
reset[2].action()
assert(s.resets == 1)
-- The visible button must recover without a single UI timer tick, even
-- when the previous lobby left a stale queue or navigation target.
s.count = 2
assert(menu(0, 5, reset)[1].optionDisplay == "REJOINDRE J1")
reset[1].action()
assert(s.calls == 2)
s.now = s.now + 5100
reset[1].action()
reset[1].action()
assert(s.calls == 3)
s.now = s.now + 5100
s.map = "zm_zod"
reset[1].action()
assert(s.calls == 3)
s.map, s.idle = "core_frontend", true
wait()
s.nav, s.count, s.pending = 2, 2, "zm"
wait()
assert(s.calls == 4 and not s.pending)

-- Local Splitscreen wraps AddButtonsForTarget whenever its identity changes.
-- Replacing its wrapper every tick would force an endless refresh loop.
local wrapped, replacements, refreshes = nil, 0, 0
ForceLobbyButtonUpdate = function() refreshes = refreshes + 1 end
local function splitTick()
    local original = CoD.LobbyMenus.AddButtonsForTarget
    if original == wrapped then return end
    wrapped = function(...) return original(...) end
    CoD.LobbyMenus.AddButtonsForTarget = wrapped
    replacements = replacements + 1
end
s = frontend(2)
s.nav, s.count = 2, 2
Engine.ExecNow = Engine.Exec
Engine.Exec = function() error("expected immediate cfg execution") end
LobbyData.GetLobbyNav = function() return 5 end
for i = 1, 240 do
    splitTick()
    s.tick()
    assert(#CoD.LobbyMenus.AddButtonsForTarget(0, 2, {}) == 2)
end
assert(replacements == 1 and refreshes == 1 and s.checks == 60)
s.count = 1
s.tick()
assert(refreshes == 2)
CoD.LobbyMenus = {AddButtonsForTarget = function() return {} end}
s.tick()
assert(CoD.LobbyMenus.AddButtonsForTarget(0, 2)[1].optionDisplay == "REJOINDRE J1 (1/2)")
print("BO3: guest lobby, roster, frontend rebuild, mode selection, LAN reset and manual retry passed.")
