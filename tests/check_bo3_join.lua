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
            assert((name == "GoBack" and args.controller == 0 and args.withParty == true)
                or (name == "StartPartyLobby" and next(args) == nil))
            s.action = name
            s.resets = s.resets + 1
        end,
        Exec = function(controller, command)
            assert(controller == 0)
            if command == "connect 192.168.247.11:27017" then
                s.calls = s.calls + 1
                return
            end
            if command == "lua_exec boiii/ui_scripts/partydeck_join/ready_exit.lua" then
                s.exits = (s.exits or 0) + 1
                return
            end
            local mode = string.match(command, "^lua_exec boiii/ui_scripts/partydeck_join/ready_(%a+)%.lua$")
            assert(s.cached)
            assert(mode == ({"mp", "zm", "cp", "cp", "resume"})[s.nav])
            s.loader = mode
        end
    }
    s.attempt = 0
    require = function(name)
        local mode = string.match(name, "^partydeck_(%a+)$")
        s.checks = s.checks + 1
        if s.cached then return true end
        if s.pending == mode then
            s.attempt, s.pending = s.attempt + 1, nil
            __partydeck_join.notify(mode, s.attempt)
        else
            __partydeck_join.notify(mode, 0)
        end
        -- ezz need not forward the module's return value.
    end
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
    header = header .. 'local totalSeats = 4\n'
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
        for i = 1, 4 do s.tick() end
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
        s.now = s.now + 5100
        buttons[2].action()
        buttons[2].action()
        assert(s.calls == 3)
    end
end
local parallel = frontend(2)
parallel.nav, parallel.count = 2, 2
LobbyData.GetLobbyNav = nil
for i = 1, 800 do parallel.tick() end
assert(parallel.calls == 0 and parallel.checks == 199)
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
assert(s.resets == 0)
s.idle, s.nav = true, 5
Enum.LobbyType = {LOBBY_TYPE_PRIVATE = 0, LOBBY_TYPE_GAME = 1}
Engine.IsLobbyActive = function() return false end
reset[2].action()
reset[2].action()
assert(s.resets == 1 and s.action == "StartPartyLobby")
Engine.IsLobbyActive = nil
s.idle, s.nav = false, 0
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
Engine.ExecNow = function() error("no cfg execution") end
LobbyData.GetLobbyNav = function() return 5 end
for i = 1, 240 do
    splitTick()
    s.tick()
    assert(#CoD.LobbyMenus.AddButtonsForTarget(0, 2, {}) == 2)
end
assert(replacements == 1 and refreshes == 1 and s.checks == 59)
s.count = 1
s.tick()
assert(refreshes == 2)
CoD.LobbyMenus = {AddButtonsForTarget = function() return {} end}
s.tick()
assert(CoD.LobbyMenus.AddButtonsForTarget(0, 2)[1].optionDisplay == "REJOINDRE J1 (1/2)")
-- A cached module never calls back. The ezz loader delivers an asynchronous
-- notification, which must check the actual lobby and roster once more.
s = frontend(2)
s.nav, s.count, s.cached = 2, 2, true
for i = 1, 4 do s.tick() end
assert(not s.loader)
s.tick()
assert(s.loader == "zm" and s.calls == 0)
s.count = 1
__partydeck_join.notify("zm", 1)
s.count, s.nav = 2, 1
__partydeck_join.notify("zm", 1)
assert(s.calls == 0)
s.nav = 2
__partydeck_join.notify("zm", 1)
assert(s.calls == 1)
s.now = s.now + 6000
__partydeck_join.notify("zm", 1)
assert(s.calls == 1)
__partydeck_join.notify("zm", 2)
assert(s.calls == 2)

-- Returning from a 2+2 game can show three rows but report four used
-- controllers. Only the launcher can confirm that P1 actually ended it.
local function returning()
    local r = frontend(2)
    r.nav, r.count = 2, 4
    r.rows = {{isLocal = false}, {isLocal = 0},
              {isLocal = true, localController = 1, gamertag = "private-name"}}
    CoD.LobbyUtility = {GetClientList = function() return r.rows end}
    Enum.LobbyType = {LOBBY_TYPE_PRIVATE = 0, LOBBY_TYPE_GAME = 1}
    Engine.IsLobbyActive = function() return true end
    Engine.IsLobbyHost = function(t) return t == 0 or r.host == true end
    Engine.GetLobbyClientCount = function(t) return t == 0 and 2 or #r.rows end
    Engine.IsControllerBeingUsed = function(i) return i < 4 end
    function r.advance(n) for i = 1, n do r.tick() end end
    return r
end
local out, lines = print, {}
print = function(line) lines[#lines+1] = line end
local r = returning()
lines = {}
r.advance(6)
assert(not r.exits and r.calls == 0 and #lines == 1)
assert(lines[1] == "PD-BO3 zm used=4/2 pads=1111 private=2/1 game=3/0 rows=RRL1")
r.advance(20)
assert(r.exits == 2 and r.resets == 0 and r.calls == 0)
__partydeck_join.notify("exit", 1)
r.advance(20)
__partydeck_join.notify("exit", 1)
assert(r.resets == 1 and r.action == "GoBack" and r.calls == 0)
r.count, r.pending = 1, "zm"
r.advance(10)
assert(r.calls == 0)
r.count, r.host = 2, true
r.rows = {{isLocal = true, localController = 0}, {isLocal = true, localController = 1}}
r.advance(10)
assert(r.calls == 1 and r.resets == 1)

-- One authorized return can also drop the private party during GoBack.
-- Rebuild the missing party only once, without another host signal.
r = returning()
r.advance(7)
__partydeck_join.notify("exit", 1)
assert(r.action == "GoBack")
r.nav, r.rows, r.pending = 5, {}, "resume"
Engine.IsLobbyActive = function() return false end
r.advance(14)
assert(r.resets == 1 and r.calls == 0)
r.advance(40)
assert(r.action == "StartPartyLobby" and r.resets == 2 and r.calls == 0)

-- Returning to mode selection may leave the old game screen id and four
-- used slots, even though the private party is now exactly the two locals.
r = returning()
r.advance(7)
__partydeck_join.notify("exit", 1)
assert(r.action == "GoBack")
r.nav, r.pending = 5, "resume"
Engine.GetLobbyUIScreen = function() return 2 end
Engine.IsLobbyActive = function(t) return t == 0 end
r.rows = {{isLocal = true, localController = 0}, {isLocal = 1, localController = 0}}
r.advance(24)
assert(r.calls == 0)
r.rows[2].localController = 1
Engine.IsControllerBeingUsed = function(i) return i == 0 end
r.advance(12)
assert(r.calls == 0)
Engine.IsControllerBeingUsed = function() return true end
r.advance(20)
assert(r.calls == 1 and r.resets == 1 and not r.pending)
assert(CoD.LobbyMenus.AddButtonsForTarget(0, 5, {})[1].optionDisplay == "REJOINDRE J1")

-- A manual exit can leave an empty private party and greyed out modes.
-- Do not reconnect until the new party includes the second local player.
r = returning()
r.nav, r.rows, r.pending = 2, {}, "zm"
Engine.IsLobbyActive = function(t) return t == 0 end
Engine.IsLobbyHost = function() return #r.rows > 0 end
Engine.GetLobbyClientCount = function() return #r.rows end
r.advance(7)
assert(r.exits == 1 and r.resets == 0)
__partydeck_join.notify("exit", 1)
r.count = 2
r.advance(24)
assert(r.calls == 0 and r.resets == 1 and r.action == "StartPartyLobby")
r.rows[1] = {isLocal = 1, localController = 0}
r.advance(12)
assert(r.calls == 0 and CoD.LobbyMenus.AddButtonsForTarget(0, 5, {})[1].optionDisplay == "REJOINDRE J1 (1/2)")
r.rows[2] = {isLocal = 1, localController = 1}
r.advance(12)
assert(r.calls == 1 and r.resets == 1)
for _, key in ipairs({"playing", "loading", "busy", "online", "recovered"}) do
    r = returning()
    r.advance(7)
    assert(r.exits == 1)
    if key == "playing" then r.playing = true
    elseif key == "loading" then r.map = "loading"
    elseif key == "busy" then r.idle = false
    elseif key == "online" then r.mode = 2
    else r.count = 2 end
    __partydeck_join.notify("exit", 1)
    r.advance(12)
    assert(r.resets == 0 and r.calls == 0)
end
r = returning()
r.rows = {{isLocal = true, localController = 0}, {isLocal = true, localController = 1},
          {isLocal = false}, {isLocal = false}}
r.advance(24)
assert(not r.exits and r.resets == 0)
CoD.LobbyMenus.AddButtonsForTarget(0, 2, {})[2].action()
assert(r.resets == 0)
r.count, r.pending = 2, "zm"
r.advance(16)
assert(r.calls == 0 and not r.exits and r.pending == "zm")
r.count, r.host = 4, true
r.rows = {{isLocal = true, localController = 0}, {isLocal = true, localController = 1},
          {isLocal = true, localController = 2}, {isLocal = true, localController = 3}}
r.advance(20)
assert(not r.exits and r.calls == 0 and r.resets == 0)
Engine.GetLobbyClientCount = function() error("unavailable") end
CoD.LobbyUtility.GetClientList = function() error("unavailable") end
r.count, r.pending = 2, "zm"
r.advance(20)
assert(r.calls == 1 and not r.exits)
print = out
print("BO3: guest lobby, roster, frontend rebuild, mode selection, LAN reset and manual retry passed.")
