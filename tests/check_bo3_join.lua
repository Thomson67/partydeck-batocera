-- Run from the repository root with Lua 5.1+.
local file = assert(io.open("plugins/BO3/partydeck_join.lua", "r"))
local template = file:read("*a")
file:close()
local path = "boiii/ui_scripts/partydeck_join/"
local function frontend(seats, files)
    __partydeck_join = nil
    local s = {map = "core_frontend", mode = 1, count = 1, nav = 0, calls = 0, idle = true}
    Engine = {
        GetCurrentMap = function() return s.map end,
        GetLobbyNetworkMode = function() return s.mode end,
        GetPrimaryController = function() return 0 end,
        GetUsedControllerCount = function() return s.count end,
        IsInGame = function() return s.playing end,
        Exec = function(controller, command)
            assert(controller == 0 and command == "connect 192.168.247.11:27017")
            s.calls = s.calls + 1
        end
    }
    FileIO = files and {
        ReadFile = function(name) return files[name] or "" end,
        FileExists = function(name) return files[name] ~= nil end,
        WriteFile = function(name, value) files[name] = value end
    }
    LobbyData = {GetLobbyNav = function() return s.nav end, UITargets = {
        UI_MPLOBBYLANGAME = {id=1}, UI_ZMLOBBYLANGAME = 2,
        UI_CPLOBBYLANGAME = {id=3}, UI_CPLOBBYLANCUSTOMGAME = {id=4}}}
    LuaUtils = {LobbyProcessQueueEmpty = function() return s.idle end}
    CoD = {LobbyMenus = {AddButtonsForTarget = function(_, _, buttons) return buttons end}}
    LUI = {roots = {UIRootFull = {addElement = function(_, tick)
        assert(not s.tick)
        s.tick = tick
    end}}, UITimer = {newElementTimer = function(ms, once, tick)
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
        local files = {}
        local s = frontend(seats, files)
        local function wait() for i = 1, 12 do s.tick() end end
        local menu = CoD.LobbyMenus.AddButtonsForTarget
        assert(#menu(0, 0, {}) == 0)
        local buttons = menu(0, nav, {{customId = "stock"}})
        assert(#menu(0, nav, buttons) == 2 and buttons[2].optionDisplay == "REJOINDRE J1")
        s.nav, s.count = nav, seats
        wait() -- host in menus
        files[path.."ready"] = "other"
        wait()
        files[path.."ready"], s.mode = mode, 2
        assert(#menu(0, nav, {}) == 0)
        wait() -- online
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
        assert(s.calls == 0)
        s.tick()
        buttons[2].action() -- ignore a duplicate during connection
        assert(s.calls == 1 and files[path.."sent"] == "1")
        wait()
        assert(s.calls == 1)
        buttons[2].action()
        assert(s.calls == 2)
        s = frontend(seats, files)
        s.nav, s.count = nav, seats
        wait()
        assert(s.calls == 0)
    end
end
local manual = frontend(2, nil)
manual.nav, manual.count = 1, 2
manual.tick()
CoD.LobbyMenus.AddButtonsForTarget(0, 1, {})[1].action()
assert(manual.calls == 1)
print("BO3: guest lobby, roster, auto-join, retry and frontend reload passed.")
