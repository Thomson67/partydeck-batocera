-- Simulate ezz's loading and first-snapshot UI runs with native split screen.
local file = assert(io.open("plugins/BO3/partydeck_match.lua"))
local source = file:read("*a")
file:close()
local function session(host, count)
    __pd_loading = nil
    local s = {map="core_frontend", members=count, phase="", samples={}, count=count, timers={}}
    local init = assert((loadstring or load)("local hostPC, seats = " .. tostring(host) .. ", " .. count .. "\n" .. source))
    require = function(name)
        s.phase = assert(name:match("^pd_phase_(%a+)$"))
        s.samples[#s.samples+1] = s.phase
    end
    Enum = {LobbyType={LOBBY_TYPE_GAME=1}, UIVisibilityBit={BIT_HUD_VISIBLE=3}}
    Engine = {
        GetCurrentMap=function() return s.map end,
        GetPrimaryController=function() return 0 end,
        IsLobbyActive=function() return true end,
        IsLobbyHost=function() return host end,
        GetLobbyClientCount=function() return s.members end,
        IsInGame=function() return s.playing end,
        GetMaxLocalControllers=function() return 4 end,
        IsControllerBeingUsed=function(i) return i < s.count end,
        GetClientNum=function(i) return (s.duplicate and 0 or i) + (host and 0 or 2) end,
        IsVisibilityBitSet=function() return s.hud end,
        Exec=function() error("Match observation must never issue a game command") end
    }
    LUI = {roots={UIRoot0={addElement=function(_,timer) table.insert(s.timers,timer) end}},
        UITimer={newElementTimer=function(ms,once,cb)
            assert(ms==500 and not once)
            return {tick=cb, close=function(t) t.closed=true end}
        end}}
    function s.tick()
        for _,t in ipairs(s.timers) do if not t.closed then t.tick() end end
    end
    s.init = init
    s.init()
    return s
end

for _, host in ipairs({true,false}) do
    for seats=1,3 do
        local s=session(host,seats)
        assert(s.phase=="menu")
        s.tick()
        assert(s.phase==(host and "local" or "menu"))
        for game=1,2 do
            s.map="zm_zod"
            s.init()
            s.playing=true
            for i=1,70 do s.tick() end
            assert(s.phase=="loading")
            s.count=seats-1
            s.init()
            s.tick()
            assert(s.phase=="loading")
            s.count=seats
            if seats>1 then
                s.duplicate=true
                s.tick()
                assert(s.phase=="loading")
                s.duplicate=false
            end
            s.tick()
            assert(s.phase=="live")
            local n=#s.samples
            s.tick()
            assert(n==#s.samples)
            s.playing=false
            s.map="core_frontend"
            s.members=4
            s.init()
            s.tick()
            assert(s.phase==(host and "group" or "menu"))
            s.members=seats
            s.tick()
            assert(s.phase==(host and "local" or "menu"))
        end
    end
end
local s=session(true,2)
s.map="zm_castle"
s.init()
s.tick()
assert(s.phase=="loading")
s.playing,s.hud=true,true
s.tick()
assert(s.phase=="live")
print("BO3: menus, intact group, loading, first snapshot, incomplete pads, HUD and replay passed.")
