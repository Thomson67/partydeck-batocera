-- Run from the repository root with Lua 5.1+.
local file = assert(io.open("plugins/BO3/partydeck_join.lua", "r"))
local template = file:read("*a")
file:close()
local function frontend(seats)
    __partydeck_join = nil
    local s = {map = "core_frontend", mode = 1, count = 1, nav = 0, calls = 0, checks = 0, idle = true}
    Engine = {
        GetCurrentMap = function() return s.map end,
        GetLobbyNetworkMode = function() return s.mode end,
        GetPrimaryController = function() return 0 end,
        GetUsedControllerCount = function() return s.count end,
        IsInGame = function() return s.playing end,
        GetLobbyUIScreen = function() return s.nav end,
        Exec = function(controller, command)
            assert(controller == 0)
            if command == "connect 192.168.247.11:27017" then
                s.calls = s.calls + 1
                return
            end
            local mode = string.match(command, "^exec gamesettings/partydeck/join_(%a%a)%.cfg$")
            assert(mode == ({"mp", "zm", "cp", "cp"})[s.nav])
            s.checks = s.checks + 1
            if s.pending == mode then
                s.calls, s.pending = s.calls + 1, nil
            end
        end
    }
    FileIO = setmetatable({}, {__index = function() error("unsafe file API accessed") end})
    LobbyData = {GetLobbyNav = function() return s.nav end, UITargets = {
        UI_MPLOBBYLANGAME = {id=1}, UI_ZMLOBBYLANGAME = 2,
        UI_CPLOBBYLANGAME = {id=3}, UI_CPLOBBYLANCUSTOMGAME = {id=4}}}
    LuaUtils = {LobbyProcessQueueEmpty = function() return s.idle end}
    CoD = {LobbyMenus = {AddButtonsForTarget = function(_, _, buttons) return buttons end}}
    LUI = {roots = {UIRootFull = {addElement = function(_, watcher)
        assert(not s.tick)
        s.tick = watcher.timer
    end}}, UIElement = {new = function()
        return {addElement = function(self, tick) self.timer = tick end}
    end}, UITimer = {newElementTimer = function(ms, once, tick)
        assert(ms == 500 and not once)
        return tick
    end}}
    local header = 'local host, seats, label = "192.168.247.11:27017", ' .. seats .. ', "REJOINDRE J1"\n'
    local run = assert((loadstring or load)(header .. template))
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
        local buttons = menu(0, nav, {{customId = "stock"}})
        assert(#menu(0, nav, buttons) == 2 and buttons[2].optionDisplay == "REJOINDRE J1")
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
print("BO3: guest lobby, roster, separate mode configs, delayed start, new match and manual retry passed.")
