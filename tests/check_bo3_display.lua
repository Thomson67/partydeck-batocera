-- Run from the repository root with Lua 5.1+.
local file = assert(io.open("plugins/BO3/partydeck_display.lua", "r"))
local template = file:read("*a")
file:close()
local function session(settings)
    __partydeck_view = nil
    local state = {count = 1, mode = 2, writes = 0, map = "core_frontend", playing = 0}
    local vars = {splitscreen_horizontal = 0, cg_splitscreen_letterbox = 1}
    Engine = {
        GetCurrentMap = function() return state.map end,
        GetUsedControllerCount = function() return state.count end,
        GetLobbyNetworkMode = function() return state.mode end,
        IsInGame = function() return state.playing end,
        DvarInt = function(_, name) return vars[name] end,
        SetDvar = function(name, value)
            assert(vars[name] ~= nil and (value == 1 or value == 0))
            vars[name] = value
            state.writes = state.writes + 1
        end
    }
    LUI = {roots = {UIRoot0 = {addElement = function(_, timer)
        assert(not state.tick)
        state.tick = timer
    end}}, UITimer = {newElementTimer = function(ms, once, callback)
        assert(ms == 250 and not once)
        return callback
    end}}
    local run = assert((loadstring or load)("local overrides = {" .. settings .. "}\n" .. template))
    run()
    run()
    return state, vars
end

local s, v = session("splitscreen_horizontal = 1, cg_splitscreen_letterbox = 0")
s.count = 2
s.tick()
assert(s.writes == 0)
s.mode = 1
s.tick()
s.tick()
assert(s.writes == 2 and v.splitscreen_horizontal == 1 and v.cg_splitscreen_letterbox == 0)
s.playing, s.count = true, 1
s.tick()
s.playing, s.map = false, "zm_test"
s.tick()
assert(s.writes == 2)
s.map, s.count = "core_frontend", 3
s.tick()
assert(s.writes == 4 and v.splitscreen_horizontal == 0 and v.cg_splitscreen_letterbox == 1)
s.count = 4
s.tick()
assert(s.writes == 4)
s.count, s.mode = 2, 0
s.tick()
assert(s.writes == 6)
v.splitscreen_horizontal = 0
s.count = 1
s.tick()
assert(s.writes == 7 and v.splitscreen_horizontal == 0 and v.cg_splitscreen_letterbox == 1)
s, v = session("cg_splitscreen_letterbox = 1")
s.count, s.mode, v.splitscreen_horizontal, v.cg_splitscreen_letterbox = 2, 1, 1, 0
s.tick()
assert(s.writes == 1 and v.splitscreen_horizontal == 1 and v.cg_splitscreen_letterbox == 1)
s, v = session("splitscreen_horizontal = 0")
s.count, s.mode, v.splitscreen_horizontal, v.cg_splitscreen_letterbox = 2, 1, 1, 0
s.tick()
assert(s.writes == 1 and v.splitscreen_horizontal == 0 and v.cg_splitscreen_letterbox == 0)
print("BO3 display: manual offline, joined guests, roster transitions and individual overrides passed")
