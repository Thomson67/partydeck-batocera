-- Simulate ezz's loading and first-snapshot UI runs with native split screen.
local file = assert(io.open("plugins/BO3/partydeck_match.lua"))
local source = file:read("*a")
file:close()
local function session(host, count, total)
    __pd_loading = nil
    __pd_offered = nil
    local s = {map="core_frontend", members=count, phase="", samples={}, count=count, timers={}, toggles=0}
    local init = assert((loadstring or load)("local hostPC, seats, lanSeats = "
        .. tostring(host) .. ", " .. count .. ", " .. tostring(total) .. "\n" .. source))
    require = function(name)
        s.phase = assert(name:match("^pd_phase_(%a+)$"))
        s.samples[#s.samples+1] = s.phase
    end
    Enum = {LobbyType={LOBBY_TYPE_GAME=1, LOBBY_TYPE_PRIVATE=0}, LobbyModule={LOBBY_MODULE_HOST=2},
        UIVisibilityBit={BIT_HUD_VISIBLE=3},
        LobbyNetworkMode={LOBBY_NETWORKMODE_LAN=1}}
    LuaUtils = {LobbyProcessQueueEmpty=function() return not s.busy end}
    Engine = {
        GetCurrentMap=function() return s.map end,
        GetPrimaryController=function() return 0 end,
        IsLobbyActive=function() return not s.inactive end,
        IsLobbyHost=function(t) return host and (t == 1 or not s.remote) end,
        GetLobbyClientCount=function(t) return t == 1 and s.members or s.count end,
        GetLobbyNetworkMode=function() return s.network or 1 end,
        DvarBool=function(_,key) assert(key=="friends_open"); return s.open == true end,
        ExecNow=function(controller, cmd)
            assert(host and total and controller==0 and cmd=="friends_open")
            s.toggles, s.open = s.toggles+1, not s.open
        end,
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
-- Only an isolated host, with both local seats in its own LAN lobby.
s=session(true,2,4)
s.inactive=true; s.tick()
s.inactive,s.remote=false,true; s.tick()
s.remote,s.network=false,2; s.tick()
s.network,s.members=1,1; s.tick()
s.members,s.count=2,1; s.tick()
s.count,s.busy=2,true; s.tick()
assert(s.toggles==0)
s.busy=false
for i=1,20 do s.tick() end
assert(s.phase=="local" and s.open and s.toggles==1)
s.members=3; s.tick()
assert(s.phase=="partial" and s.open)
-- The first full count is provisional. Neither a 4 -> 3 transition two
-- seconds later nor the fourth player coming back should toggle the lobby.
local output, lines = print, {}
print = function(line) lines[#lines+1] = line end
Engine.LobbyGetSessionClients=function(module, game)
    assert(module == 2 and game == 1)
    local rows = {}
    for i=1,s.members do rows[i] = {isLocal=i<=2, gamertag="secret"} end
    return {sessionClients=rows}
end
s.members=4
for i=1,4 do s.tick() end
assert(s.phase=="group" and s.open and s.toggles==1)
assert(#lines==2 and lines[1]:match("rows=LLRR$"))
s.members=3; s.tick()
assert(s.phase=="partial" and s.open and s.toggles==1)
assert(#lines==4 and lines[3]:match("rows=LLR$"))
assert(not table.concat(lines):find("secret"))
print=output
s.members=4
for i=1,20 do s.tick() end
assert(s.phase=="group" and s.open and s.toggles==1)
s.members=2; s.tick()
s.inactive=true; s.tick()
assert(s.phase=="menu" and s.open and s.toggles==1)
-- The native lobby briefly keeps remote players, then loses them after
-- EXE_DISCONNECTED. Do not reopen until only the host's players remain.
s.map="zm_zod"; s.init(); s.tick()
s.map,s.inactive,s.members,s.open="core_frontend",false,4,false
s.init(); s.tick()
s.members=3; s.tick()
assert(s.phase=="partial" and not s.open and s.toggles==1)
s.members=2; s.tick()
assert(s.phase=="local" and s.open and s.toggles==2)
s.open=false; s.tick(); s.tick()
assert(s.toggles==2 and not s.open)
s=session(true,2,4)
s.open=true; s.tick()
s.members=4; s.tick()
assert(s.open and s.toggles==0)
s=session(false,2,4)
s.tick()
assert(s.toggles==0)
-- 2+2 can assemble a native party before anyone chooses Zombies. A GAME
-- lobby always takes precedence, even when both counts are identical.
for _,layout in ipairs({{2,4}, {1,4}, {2,3}, {2,nil}}) do
    s=session(true,layout[1],layout[2])
    LobbyData={GetLobbyNav=function() return s.nav end, UITargets={UI_MODESELECT={id=5}}}
    Engine.IsLobbyActive=function(t) return t==0 or s.game==true end
    s.nav=3; s.tick()
    s.network,s.nav=2,5; s.tick()
    s.network,s.remote=1,true; s.tick()
    assert(s.phase=="menu" and s.toggles==0)
    s.remote=false; s.tick()
    if layout[1]==2 and layout[2]==4 then
        assert(s.phase=="party" and s.open and s.toggles==1)
        s.game=true; s.tick()
        assert(s.phase=="local")
        s.game=false; s.tick()
        assert(s.phase=="party")
        s.count=3; s.tick()
        assert(s.phase=="partial")
        s.count=4; s.tick()
        assert(s.phase=="group")
        s.game,s.members=true,4; s.tick()
        assert(s.phase=="group" and s.toggles==1)
    else
        assert(s.phase=="menu" and s.toggles==0)
    end
end
print("BO3: menus, intact group, loading, first snapshot, incomplete pads, HUD and replay passed.")
