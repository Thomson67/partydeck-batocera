-- Run from the repository root with Lua 5.1+.
local file = assert(io.open("plugins/BO3/partydeck_join.lua", "r"))
local template = file:read("*a")
file:close()
file = assert(io.open("plugins/BO3/partydeck_party.lua", "r"))
local shared = file:read("*a")
template = shared .. "\n" .. template
file:close()
local function frontend(seats, total, pairTrial, nativePair)
    __partydeck_join = nil
    local s = {map = "core_frontend", mode = 1, count = 1, nav = 0, calls = 0, checks = 0, idle = true, now = 0}
    Enum = {LobbyNetworkMode = {LOBBY_NETWORKMODE_LAN = 1}}
    Engine = {
        milliseconds = function() return s.now end,
        GetCurrentMap = function() return s.map end,
        GetLobbyNetworkMode = function() return s.mode end,
        GetPrimaryController = function() return 0 end,
        GetUsedControllerCount = function() return s.count end,
        IsInGame = function() return s.playing end,
        GetLobbyUIScreen = function() return s.nav end,
        LobbyVM_CallFunc = function() error("Guest must never dismantle its private party") end,
        Exec = function(controller, command)
            assert(controller == 0)
            if command == "connect 192.168.247.11:27017" then
                s.calls = s.calls + 1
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
        if name == "pd_rejoin" then
            if not s.managed then error("marker unavailable") end
            s.requests = (s.requests or 0) + 1
            return false
        end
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
    header = header .. 'local totalSeats = ' .. (total or 4) .. '\n'
    if pairTrial then header = header .. 'local pdPairTrial = true\n' end
    if nativePair then header = header .. 'local pdNativePair = true\n' end
    local run = assert((loadstring or load)(header .. template))
    function s.reload(keepRoot)
        if not keepRoot then LUI.roots.UIRootFull = newRoot() end
        run()
    end
    run()
    run()
    return s
end

-- The host first has to confirm that J4 is absent from both GAME lists.
for _, seats in ipairs({1, 2}) do
    for _, trial in ipairs({true, false}) do
        local s = frontend(seats, 4, trial)
        local me = {isLocal=true, localController=0, xuid=21}
        local allow, calls, count = false, 0, 0
        s.nav = 2
        Enum.LobbyModule = {LOBBY_MODULE_HOST=0}
        Enum.LobbyType = {LOBBY_TYPE_PRIVATE=0, LOBBY_TYPE_GAME=1}
        LuaEnums = {LEAVE_WITH_PARTY={WITH=2}}
        Engine.IsLobbyActive = function() return true end
        Engine.LobbyJoinCount = function() return 0 end
        Engine.IsControllerBeingUsed = function(i) return i == 0 end
        Engine.IsLobbyHost = function(k) return k == 0 end
        Engine.GetLobbyClientCount = function(k) return k == 0 and count or 3 end
        Engine.LobbyGetSessionClients = function() return {sessionClients={me}} end
        CoD.LobbyUtility = {GetClientList=function() return {{isLocal=false},me,{isLocal=false}} end}
        Engine.LobbyVM_CallFunc = function(key, data)
            assert(key == "GoBack" and data.withParty == 2 and data.controller == 0)
            calls = calls+1
        end
        require = function(name)
            if name == "pd_detach" and allow then __partydeck_join.finishPair() end
        end
        for i=1,10 do s.tick() end
        count = 1
        for i=1,10 do s.tick() end
        assert(calls == 0)
        allow = true
        for i=1,22 do s.tick() end
        assert(calls == ((seats == 1 and trial) and 1 or 0))
        if calls==1 then
            -- After the return to mode select, J4 keeps its solo PRIVATE
            -- and only consumes a real map offer. No intermediate GAME.
            s.nav=5
            Engine.IsLobbyActive=function(kind) return kind==0 end
            CoD.LobbyUtility.GetClientList=function() return {me} end
            LobbyData.UITargets.UI_ZMLOBBYLANGAME={id=2,name="zm"}
            local reads=0
            require=function(name)
                assert(name=="partydeck_resume")
                reads=reads+1
                if reads==1 then
                    __partydeck_join.prepareMode("resume",1,"zm")
                else
                    __partydeck_join.notify("resume",2)
                end
            end
            for i=1,6 do s.tick() end
            assert(reads==2 and calls==1 and s.calls==1)
        end
    end
end
LuaEnums = nil
-- A cross-mode preparation can only switch the solo fourth player
-- from a confirmed, single-member local game. It never issues connect.
for _,nav in ipairs({1,2}) do
    local s=frontend(1,4,true)
    s.nav=nav
    LobbyData.UITargets.UI_ZMLOBBYLANGAME={id=2}
    local here,nextMode=nav==1 and "mp" or "zm",nav==1 and "zm" or "mp"
    local calls,owner,joins=0,true,0
    local me={isLocal=true,localController=0,xuid=18}
    Enum.LobbyType={LOBBY_TYPE_PRIVATE=0,LOBBY_TYPE_GAME=1}
    LuaEnums={LEAVE_WITH_PARTY={WITH=2}}
    Engine.IsLobbyActive=function() return true end
    Engine.IsLobbyHost=function(k) return k==0 or owner end
    Engine.LobbyJoinCount=function() return joins end
    Engine.GetLobbyClientCount=function() return 1 end
    Engine.IsControllerBeingUsed=function(p) return p==0 end
    CoD.LobbyUtility={GetClientList=function() return {me} end}
    Engine.LobbyVM_CallFunc=function(action,p)
        assert(action==(calls==0 and "LobbySettings" or "UpdateUI") and p.controller==0 and p.toTarget==3-nav)
        calls=calls+1
    end
    for i=1,8 do s.tick() end
    local prepare=__partydeck_join.prepareMode
    prepare(here,1,here)
    owner=false;prepare(here,2,nextMode)
    owner,joins=true,1;prepare(here,3,nextMode)
    assert(calls==0)
    joins=0;prepare(here,4,nextMode);prepare(here,4,nextMode)
    assert(calls==2 and s.calls==0)
end

-- After a replay there may be no prepareMode. A solo J4 must see a
-- short offer before the first snapshot, even just after a poll.
for _,trial in ipairs({true,false}) do
    local s=frontend(1,4,trial)
    s.nav=2
    for i=1,5 do s.tick() end
    assert(s.checks==1 and s.calls==0)
    s.pending="zm"
    s.tick()
    if not trial then
        assert(s.checks==1 and s.calls==0)
        for i=1,3 do s.tick() end
    end
    assert(s.checks==2 and s.calls==1)
end
for seats = 1, 4 do
    for nav, mode in ipairs({"mp", "zm", "cp", "cp"}) do
        local s = frontend(seats)
        local function wait() for i = 1, 12 do s.tick() end end
        local menu = CoD.LobbyMenus.AddButtonsForTarget
        assert(#menu(0, 0, {}) == 0)
        s.count = seats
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

-- A mode change must keep both split players, and must not consume the
-- one-shot offer before the guest Zombies roster is complete and stable.
local z = frontend(2)
z.nav, z.count, z.forwards = 5, 2, 0
z.rows = {{isLocal=true, localController=0}, {isLocal=true, localController=1}}
Enum.LobbyType = {LOBBY_TYPE_PRIVATE=0, LOBBY_TYPE_GAME=1}
LobbyData.UITargets.UI_ZMLOBBYLANGAME = {id=2, name="ZMLAN"}
CoD.LobbyUtility = {GetClientList=function() return z.rows end}
Engine.IsControllerBeingUsed = function(i) return i < 2 end
Engine.IsLobbyActive = function(t) return t == 0 or z.active == true end
Engine.IsLobbyHost = function(t) return t == 0 or not z.remote end
Engine.GetLobbyClientCount = function(t) return t == 0 and 2 or #z.rows end
Engine.LobbyVM_CallFunc = function(action, args)
    assert(action == "GoForward" and args.controller == 0 and args.navToMenu == "ZMLAN")
    assert(args.withParty == true and args.disbandParty == false)
    z.forwards = z.forwards + 1
end
local function advance(n) for i = 1, n do z.tick() end end
advance(6)
local prepare = __partydeck_join.prepareMode
z.mode = 2
prepare("resume", 1, "zm")
z.mode, z.idle = 1, false
prepare("resume", 1, "zm")
z.idle, z.rows[2].localController = true, 0
prepare("resume", 1, "zm")
assert(z.forwards == 0)
z.rows[2].localController = 1
prepare("resume", 1, "zm")
prepare("resume", 1, "zm")
assert(z.forwards == 1 and z.calls == 0)
z.nav, z.pending = 2, "zm"
advance(8)
z.active, z.remote = true, true
advance(8)
z.remote, z.rows[2].isLocal = false, false
advance(8)
z.rows[2].isLocal, z.rows[2].localController = true, 0
advance(8)
assert(z.pending == "zm" and z.calls == 0)
z.rows[2].localController = 1
advance(4)
assert(z.calls == 0)
advance(12)
assert(z.calls == 1 and not z.pending and z.forwards == 1)
-- After returning from the map, the next offer has a new attempt number.
z.map = "zm_zod"
advance(12)
z.map, z.nav, z.active = "core_frontend", 5, false
z.reload()
advance(6)
__partydeck_join.prepareMode("resume", 1, "zm")
assert(z.forwards == 1)
__partydeck_join.prepareMode("resume", 2, "zm")
assert(z.forwards == 2 and z.calls == 1)
z.nav, z.active, z.pending = 2, true, "zm"
advance(12)
assert(z.calls == 2 and not z.pending)

-- A 2+2 preparation can sit in the local Zombies lobby indefinitely.
-- Only a separate invitation for the live map may issue connect.
z.nav, z.active = 5, false
advance(12)
__partydeck_join.prepareMode("resume", 3, "zm")
assert(z.forwards == 3 and z.calls == 2)
z.nav, z.active = 2, true
advance(120)
assert(z.calls == 2 and z.forwards == 3)
z.pending = "zm"
advance(8)
assert(z.calls == 3 and not z.pending)

-- The local mod can need its own mode lobby to seat pads 3/4. The
-- preparation key must never consume the invitation while a pad is missing.
for _, mode in ipairs({"zm", "mp", "cp"}) do
    for seats=1,(mode=="cp" and 1 or mode=="zm" and 3 or 4) do
        local t=frontend(seats,seats+1)
        local nav = mode=="cp" and 3 or mode=="zm" and 2 or 1
        t.nav, t.count = 5, seats>2 and 1 or seats
        local function spin(n) for _=1,n do t.tick() end end
        Enum.LobbyType={LOBBY_TYPE_PRIVATE=0,LOBBY_TYPE_GAME=1}
        LobbyData.UITargets.UI_ZMLOBBYLANGAME={id=2,name="ZMLAN"}
        LobbyData.UITargets.UI_MPLOBBYLANGAME={id=1,name="MPLAN"}
        LobbyData.UITargets.UI_CPLOBBYLANGAME={id=3,name="CPLAN"}
        CoD.LobbyUtility={GetClientList=function()
            local rows={}
            for i=1,t.count do rows[i]={isLocal=true, localController=i-1} end
            return rows
        end}
        Engine.IsControllerBeingUsed=function(i) return i<t.count end
        Engine.IsLobbyActive=function(i) return i==0 or t.nav==nav end
        Engine.IsLobbyHost=function(i) return i==0 or not t.remote end
        Engine.GetLobbyClientCount=function(i) return t.count+(i==1 and t.remote and 1 or 0) end
        Engine.LobbyVM_CallFunc=function(action, args)
            assert(action=="GoForward" and args.navToMenu==mode:upper().."LAN")
            assert(args.withParty and not args.disbandParty)
            t.nav=nav
        end
        spin(7)
        __partydeck_join.prepareMode(seats>2 and "prepare" or "resume", 1, mode)
        assert(t.nav==nav and t.calls==0)
        t.pending=mode
        if mode=="cp" then
            local view={sessionClients={}}
            Enum.LobbyModule={LOBBY_MODULE_CLIENT=1}
            Engine.LobbyGetSessionClients=function(mod, kind)
                if mod==1 and kind==1 then return view end
            end
            spin(16)
            assert(t.pending==mode and t.calls==0 and not __partydeck_join.title())
            view.sessionClients={{isLocal=false}}
            spin(8)
            assert(t.pending==mode and t.calls==0)
            view.sessionClients={{isLocal=true, localController=0}}
        end
        t.count=seats-1
        spin(20)
        assert(t.pending==mode and t.calls==0)
        t.count=seats
        spin(10)
        assert(t.calls==1 and not t.pending)
        -- The mod and native lobbies both use the same replay guard.
        local delay=500
        Engine.DvarInt=function(_,k) return k=="lobbyLaunch_gameLaunchDelay" and delay or 1000 end
        Engine.SetDvar=function(k,v) assert(k=="lobbyLaunch_gameLaunchDelay"); delay=v end
        t.remote=true
        spin(12)
        if mode=="cp" then
            assert(not __partydeck_join.title() and #CoD.LobbyMenus.AddButtonsForTarget(0, nav, {})==0)
            __partydeck_join.manual()
            assert(t.calls==1 and not t.requests)
            t.remote=false
            spin(10)
            assert(__partydeck_join.title()=="REJOINDRE J1" and t.calls==1)
            t.remote=true
        end
        assert(delay==(mode=='cp' and 500 or 2000))
        t.count=seats-1; spin(1)
        assert(delay==500)
        t.count=seats; spin(1)
        assert(delay==(mode=='cp' and 500 or 2000))
    end
end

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
local buttons = menu(0, 5, {})
assert(#buttons == 1 and buttons[1].customId == "partydeckJoin")
assert(#menu(0, 5, buttons) == 1 and #menu(0, 2, {}) == 1)
local checks = s.checks
for i = 1, 12 do old(); previousTick() end
assert(s.checks == checks)
wait()
assert(s.calls == 2 and not s.pending)
-- The guest lost a pad. No partial connection, even from the mode menu.
s.count, s.pending = 1, "resume"
wait()
assert(menu(0, 5, buttons)[1].optionDisplay == "REJOINDRE J1 (1/2)")
buttons[1].action()
assert(s.calls == 2)
s.mode = 2
assert(#menu(0, 5, {}) == 0)
s.count = 2
buttons[1].action()
s.mode, s.playing = 1, true
buttons[1].action()
assert(s.calls==2)
s.playing, s.idle, s.nav = false, false, 0
-- The visible button must recover without a single UI timer tick, even
-- when the previous lobby left a stale queue or navigation target.
s.count = 2
assert(menu(0, 5, buttons)[1].optionDisplay == "REJOINDRE J1")
s.now = s.now + 5100
buttons[1].action()
buttons[1].action()
assert(s.calls == 3)
s.now = s.now + 5100
s.map = "zm_zod"
buttons[1].action()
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
    assert(#CoD.LobbyMenus.AddButtonsForTarget(0, 2, {}) == 1)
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
local function returning(nativePair)
    local r = frontend(2, 4, false, nativePair)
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
-- A remote lobby briefly has both split seats and then only one. Log
-- changes even before the cooldown expires, without sending a second join.
r.count, r.host, r.pending = 2, true, "zm"
r.rows = {{isLocal=true, localController=0}, {isLocal=true, localController=1}}
r.advance(5)
assert(r.calls == 1)
r.host = false
r.rows = {{isLocal=false}, {isLocal=false}, r.rows[1], r.rows[2]}
lines = {}
r.advance(4)
assert(#lines==1 and lines[1]:find("game=4/0 rows=RRL0L1 +500ms", 1, true))
table.remove(r.rows,3)
r.advance(1)
assert(#lines==2 and lines[2]:find("game=3/0 rows=RRL1 +2500ms", 1, true))
r.advance(12)
assert(r.calls == 1 and #lines==2)
r = returning()
lines = {}
r.advance(6)
assert(r.calls == 0 and #lines == 1)
assert(lines[1] == "PD-BO3 zm used=4/2 pads=1111 private=2/1 game=3/0 rows=RRL1")
r.advance(40)
assert(r.calls == 0)
r.pending = "zm"
r.advance(20)
assert(r.calls == 1 and not r.pending)
-- Both variants observed on BATO-THOM must preserve the private 2/1 party.
r = returning()
r.rows = {{isLocal=true, localController=0}, {isLocal=false}, {isLocal=false}}
r.advance(20)
assert(lines[#lines] == "PD-BO3 zm used=4/2 pads=1111 private=2/1 game=3/0 rows=L0RR")
assert(r.calls == 0)
r.pending = "zm"
r.advance(24)
assert(r.calls == 1 and not r.pending)
-- The old game screen can linger over an intact local party.
r = returning()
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
assert(r.calls == 1 and not r.pending)
assert(CoD.LobbyMenus.AddButtonsForTarget(0, 5, {})[1].optionDisplay == "REJOINDRE J1")

-- A manual exit can leave an empty private party and greyed out modes.
-- Do not reconnect until the new party includes the second local player.
r = returning()
r.nav, r.rows, r.pending = 2, {}, "zm"
Engine.IsLobbyActive = function(t) return t == 0 end
Engine.IsLobbyHost = function() return #r.rows > 0 end
Engine.GetLobbyClientCount = function() return #r.rows end
r.count = 2
r.advance(24)
assert(r.calls == 0)
r.rows[1] = {isLocal = 1, localController = 0}
r.count=1
r.advance(12)
assert(r.calls == 0 and CoD.LobbyMenus.AddButtonsForTarget(0, 5, {})[1].optionDisplay == "REJOINDRE J1 (1/2)")
r.rows[2] = {isLocal = 1, localController = 1}
r.count=2
r.advance(12)
assert(r.calls == 1)
for _, key in ipairs({"playing", "loading", "busy", "online", "recovered"}) do
    r = returning()
    r.advance(7)
    if key == "playing" then r.playing = true
    elseif key == "loading" then r.map = "loading"
    elseif key == "busy" then r.idle = false
    elseif key == "online" then r.mode = 2
    else r.count = 2 end
    __partydeck_join.notify("zm", 1)
    r.advance(12)
    assert(r.calls == 0)
end
r = returning()
r.rows = {{isLocal = true, localController = 0}, {isLocal = true, localController = 1},
          {isLocal = false}, {isLocal = false}}
r.advance(24)
assert(r.calls == 0)
r.count, r.pending = 2, "zm"
r.advance(16)
assert(r.calls == 0 and r.pending == "zm")
r.count, r.host = 4, true
r.rows = {{isLocal = true, localController = 0}, {isLocal = true, localController = 1},
          {isLocal = true, localController = 2}, {isLocal = true, localController = 3}}
r.advance(20)
assert(r.calls == 0)
Engine.GetLobbyClientCount = function() error("unavailable") end
CoD.LobbyUtility.GetClientList = function() error("unavailable") end
r.count, r.pending = 2, "zm"
r.advance(20)
assert(r.calls == 1)
-- Join P1 re-arms a departed guest only on explicit input. If leaving
-- destroyed the private party, restore it once and wait for the other pad.
r = returning()
r.managed, r.count, r.nav, r.rows = true, 2, 5, {}
Engine.GetLobbyClientCount=function() return #r.rows end
Engine.IsLobbyHost=function() return #r.rows>0 end
Engine.IsLobbyActive=function(t) return t==0 or r.active end
local restores=0
Engine.LobbyVM_CallFunc=function(action,args)
    assert(action=="NetworkModeChanged" and args.controller==0 and args.networkMode==1)
    restores=restores+1
end
r.advance(15)
r.active=true; __partydeck_join.manual()
r.active=false; r.idle=false; __partydeck_join.manual()
r.idle=true; r.mode=2; __partydeck_join.manual()
assert(restores==0 and not r.requests)
r.mode=1; __partydeck_join.manual(); __partydeck_join.manual()
assert(restores==1 and not r.requests)
r.rows[1]={isLocal=true, localController=0}
r.count=1
r.pending="resume"; r.advance(18)
assert(r.calls==0 and r.pending and restores==1 and not r.requests)
r.count=2
r.rows[2]={isLocal=true, localController=1}; r.advance(10)
assert(r.calls==1 and not r.pending and r.requests==1)
r.advance(12); __partydeck_join.manual()
assert(r.requests==2 and restores==1 and r.calls==1)
r.pending="resume"; r.advance(12)
assert(r.calls==2)
-- With the optional native plugin a refused A can bring the pair back
-- to the mode picker once. No connection before a confirmed map offer.
for _, nav in ipairs({1,2}) do
    for _, case in ipairs({"ok","changed","timeout","reject"}) do
        local p=returning(true)
        local menu,backs,adds={menuName="Lobby"},0,0
        LUI.roots.UIRootFull.getFirstChild=function() return menu end
        p.nav,p.game,p.count=nav,true,1
        local row={isLocal=true, localController=0, xuid=99}
        p.rows={row,{isLocal=false},{isLocal=false}}
        Enum.LobbyModule={LOBBY_MODULE_HOST=0,LOBBY_MODULE_CLIENT=1}
        LuaEnums={LEAVE_WITH_PARTY={WITH=2}}
        Engine.IsControllerBeingUsed=function(i) return i<p.count end
        Engine.IsLobbyActive=function(t) return t==0 or p.game end
        Engine.GetLobbyClientCount=function(t) return t==0 and p.count or #p.rows end
        Engine.LobbyJoinCount=function() return 0 end
        Engine.LobbyGetSessionClients=function(m,t)
            if t==1 then return {sessionClients=p.rows} end
            return {sessionClients=m==1 and p.stale and {} or {row}}
        end
        Engine.LobbyVM_CallFunc=function(op,args)
            assert(op=="GoBack" and args.controller==0 and args.withParty==2)
            backs=backs+1
            return case~="reject"
        end
        LobbyAddLocalClient=function(m,pad)
            assert(m==menu and pad==1 and not p.game and p.nav==5)
            adds=adds+1
            p.rows[2]={isLocal=true,localController=1,xuid=98}
            p.count=2
        end
        local retry=__partydeck_join.retrySplit
        p.advance(8)
        retry(0)
        p.stale=true;retry(1);p.stale=false
        p.idle=false;retry(1);p.idle=true
        p.mode=0;retry(1);p.mode=1
        assert(backs==0 and adds==0)
        retry(1)
        assert(backs==1)
        if case=="timeout" then p.advance(24) end
        if case=="changed" then row.xuid=55 end
        p.nav,p.game,p.rows=5,false,{row}
        p.advance(12)
        assert(backs==1 and adds==(case=="ok" and 1 or 0) and p.calls==0)
        if case=="ok" then
            __partydeck_join.prepareMode("resume",8,nav==1 and "mp" or "zm")
            assert(backs==1 and not __partydeck_join.preparing)
            p.pending="resume";p.advance(10)
            assert(p.calls==1)
        end
        LobbyAddLocalClient,LuaEnums=nil,nil
    end
end
-- Without the plugin, keep the primary's manual action.
for _, nav in ipairs({1,2}) do
    r = returning()
    r.nav, r.managed, r.count, r.game, r.private = nav, true, 1, true, 1
    r.rows={{isLocal=true,localController=0},{isLocal=false},{isLocal=false}}
    Engine.IsControllerBeingUsed=function(i) return i<r.count end
    Engine.GetLobbyClientCount=function(t) return t==0 and r.private or #r.rows end
    Engine.IsLobbyHost=function(t) return t==0 and r.private>0 end
    Engine.IsLobbyActive=function(t) return t==0 or r.game end
    local back, reloads, removed=0,0,0
    local currentMenu={}
    LobbyRemoveLocalClientFromLobby=function(m,pad)
        assert(m==currentMenu and pad==1 and r.count==2 and not r.game)
        removed=removed+1
        r.count=1
    end
    Engine.LobbyVM_CallFunc=function(action,args)
        assert(args.controller==0)
        if action=="GoBack" then
            assert(args.withParty and r.game)
            back=back+1
        else
            assert(action=="NetworkModeChanged" and args.networkMode==1 and not r.game)
            reloads=reloads+1
        end
    end
    local button=CoD.LobbyMenus.AddButtonsForTarget(0,nav,{})[1]
    r.advance(20)
    button.action(nil,nil,1,nil,currentMenu)
    assert(back==0 and reloads==0 and r.calls==0)
    button.action(nil,nil,0,nil,currentMenu)
    button.action(nil,nil,0,nil,currentMenu)
    r.advance(3)
    assert(back==1 and reloads==0 and not r.requests)
    r.game,r.nav,r.rows=false,5,{{isLocal=true,localController=0}}
    if nav==2 then
        -- Recorded failure: two active pads, no private members. The
        -- first LAN refresh is accepted but does not restore any rows.
        r.private,r.count,r.rows=0,2,{}
        r.advance(14)
        assert(reloads==2 and removed==0 and not r.requests and r.calls==0)
        r.private,r.rows=1,{{isLocal=true,localController=0}}
        r.advance(4)
        assert(removed==1 and r.count==1)
    end
    r.advance(4)
    assert(not r.requests and r.calls==0 and __partydeck_join.awaitPads)
    -- Used slots and the private count can lead the visible rows.
    r.count,r.private,r.pending=2,2,"resume"
    r.advance(10)
    assert(not r.requests and r.calls==0 and r.pending)
    r.rows[2]={isLocal=true,localController=1}
    r.advance(14)
    assert(r.requests==1 and r.calls==1 and not r.pending)
    LobbyRemoveLocalClientFromLobby=nil
end
-- No acknowledgement or permanent zero-member state: stop, never
-- loop or re-arm an invitation. Abort immediately at map change.
for _, loading in ipairs({false,true}) do
    r=returning()
    r.managed,r.nav,r.rows,r.count=true,5,{},2
    Engine.IsLobbyActive=function(t) return t==0 end
    Engine.GetLobbyClientCount=function() return 0 end
    Engine.IsLobbyHost=function() return false end
    local tries=0
    Engine.LobbyVM_CallFunc=function(action)
        assert(action=="NetworkModeChanged")
        tries=tries+1
    end
    __partydeck_join.manual()
    if loading then r.map="zm_temple" end
    r.advance(80)
    assert(not r.requests and r.calls==0 and not __partydeck_join.repair)
    assert(tries==(loading and 1 or 2))
end
-- Exercise the actual menu on both machines. In particular P1 can also
-- end up with two occupied slots and zero players after leaving the lobby.
for _,hostPC in ipairs({true,false}) do
    r=returning()
    r.count,r.nav,r.rows,r.managed=2,5,{},true
    __pd_host_party, __partydeck_join = nil,nil
    CoD.LobbyMenus={AddButtonsForTarget=function(_,_,buttons) return buttons end}
    local labels='local rebuildLabel,busyLabel,addLabel,retryLabel,waitLabel="REBUILD","BUSY","ADD","RETRY","WAIT"\n'
    local header='local seats,totalSeats,label,hostPC,host=2,4,"JOIN",'..tostring(hostPC)..',"192.168.247.11:27017"\n'
    local launch = assert((loadstring or load)(header .. labels .. (hostPC and shared or template)))
    local restores, adds, removes=0,0,0
    local visible={getParent=function() return true end}
    local first={isLocal=true, localController=0}
    local second={isLocal=true, localController=1}
    Engine.IsLobbyActive=function(t) return t==0 or r.active==true end
    Engine.IsLobbyHost=function(t) return t==0 and #r.rows>0 end
    Engine.GetLobbyClientCount=function() return #r.rows end
    Engine.IsControllerBeingUsed=function(i) return i<r.count end
    Engine.LobbyVM_CallFunc=function(action,args)
        assert(action=="NetworkModeChanged" and args.controller==0 and args.networkMode==1)
        restores=restores+1
    end
    LobbyRemoveLocalClientFromLobby=function(m,pad)
        assert(m==visible and pad==1 and #r.rows==1 and r.rows[1]==first)
        removes,r.count=removes+1,1
    end
    LobbyAddLocalClient=function(m,pad)
        assert(pad==1 and m==visible and #r.rows==1 and r.count==1)
        adds,r.count,r.rows[2]=adds+1,2,second
    end
    launch()
    local function button()
        return CoD.LobbyMenus.AddButtonsForTarget(0,5,{})[1]
    end
    local function press(pad)
        button().action(nil,nil,pad,nil,visible)
    end
    r.advance(18)
    assert(button().optionDisplay=="REBUILD" and restores==0)
    press(1)
    r.idle=false; press(0)
    r.idle=true; r.active=true
    if hostPC then assert(not button()) end
    r.active=false
    assert(restores==0)
    press(0); press(0)
    assert(restores==1 and button().optionDisplay=="BUSY")
    r.rows={first}
    r.advance(11)
    assert(removes==1 and not r.requests and button().optionDisplay:find("ADD 2",1,true))
    press(0)
    r.advance(8)
    assert(restores==1 and removes==1 and adds==1 and r.count==2 and #r.rows==2)
    if hostPC then
        assert(not button() and not r.requests and r.calls==0)
    else
        assert(button().optionDisplay=="WAIT" and r.requests==1)
    end
    LobbyAddLocalClient,LobbyRemoveLocalClientFromLobby=nil,nil
end
-- 3+1 on the host: LLL -> LL -> empty, PRIVATE inactive, pads still 111.
-- Cover every non-primary controller on both modded layouts. Model a
-- slow, asynchronous LAN refresh which restores only the primary.
for seats=3,4 do
    for vacancy=1,seats-1 do
        r=frontend(seats)
        r.nav, r.count, r.game, r.active=2, seats, true, true
        local used, present, reloads, removed, added={}, {}, 0, {}, {}
        for i=0,seats-1 do used[i],present[i]=true,true end
        local function rows()
            local list={}
            for i=seats-1,0,-1 do
                if present[i] then list[#list+1]={isLocal=true, localController=i} end
            end
            return list
        end
        Enum.LobbyType={LOBBY_TYPE_PRIVATE=0,LOBBY_TYPE_GAME=1}
        CoD.LobbyMenus={AddButtonsForTarget=function() return {} end}
        CoD.LobbyUtility={GetClientList=rows}
        Engine.IsControllerBeingUsed=function(i) return used[i]==true end
        Engine.IsLobbyActive=function(t) return (t==0 and r.active) or (t==1 and r.game) end
        Engine.IsLobbyHost=function() return true end
        Engine.GetLobbyClientCount=function() return #rows() end
        Engine.LobbyVM_CallFunc=function(action,args)
            assert(action=="NetworkModeChanged" and args.controller==0 and args.networkMode==1)
            assert(not r.game and not r.active and #rows()==0)
            reloads=reloads+1
        end
        local visible={getParent=function() return true end}
        LobbyRemoveLocalClientFromLobby=function(m,pad)
            assert(m==visible and pad>0 and used[pad] and not present[pad])
            assert(not removed[pad])
            removed[pad], used[pad], r.count=true,false,r.count-1
        end
        LobbyAddLocalClient=function(m,pad)
            assert(m==visible and pad>0 and not used[pad] and not present[pad])
            added[#added+1]=pad
            used[pad],present[pad],r.count=true,true,r.count+1
        end
        __pd_host_party=nil
        local header='local seats,hostPC='..seats..',true\nlocal rebuildLabel,busyLabel,addLabel,retryLabel="REBUILD","BUSY","ADD","AGAIN"\n'
        assert((loadstring or load)(header..shared))()
        local function spin(n) for _=1,n do r.tick() end end
        local function button() return CoD.LobbyMenus.AddButtonsForTarget(0,r.nav,{})[1] end
        local function press() button().action(nil,nil,0,nil,visible) end
        spin(6);assert(not button())
        present[vacancy],used[vacancy],r.count=false,false,seats-1
        spin(2)
        assert(button().optionDisplay=="ADD "..(vacancy+1))
        press();spin(3)
        assert(#added==1 and added[1]==vacancy and r.count==seats and not button())
        present[vacancy]=false
        spin(6)
        assert(not next(removed) and button().optionDisplay=="REBUILD")
        r.nav,r.game,r.active,present=5,false,false,{}
        spin(4);assert(reloads==0)
        r.idle=false;spin(10);r.idle=true
        spin(12)
        assert(reloads==1 and not next(removed))
        r.active,present[0]=true,true
        spin(10)
        assert(not next(removed) and button().optionDisplay=="REBUILD")
        press();spin(7*(seats-1)+4)
        assert(reloads==1 and used[0] and r.count==1 and #rows()==1)
        for i=1,seats-1 do assert(removed[i]) end
        r.nav,r.game=2,true
        for pad=1,seats-1 do
            assert(button().optionDisplay=="ADD "..(pad+1))
            press();spin(3)
        end
        assert(r.count==seats and #rows()==seats and not button() and r.calls==0)
        LobbyAddLocalClient,LobbyRemoveLocalClientFromLobby=nil,nil
    end
end
-- A packed native lobby can launch on the guest before the host has
-- finished waiting for acknowledgements. Never delay a fresh connection.
local key = "lobbyLaunch_gameLaunchDelay"
local dvars = {[key]=1000, lobbyLaunch_waitForClientAckDelay=1200,
               lobbyLaunch_fadeToBlackDelay=500, lobbyLaunch_gameLaunchDelayOnConnect=100}
local function fullLobby()
    local t = returning()
    t.count = 2
    table.insert(t.rows, {isLocal=true, localController=0})
    Engine.DvarInt = function(_, k) return dvars[k] end
    Engine.SetDvar = function(k, v) assert(k == key); dvars[k] = v end
    return t
end
r = fullLobby()
r.host = true
r.advance(5)
assert(dvars[key] == 1000)
r.host = false
for i, map in ipairs({"zm_stalingrad", "zm_castle", "zm_moon", "zm_temple"}) do
    r.advance(10)
    assert(r.calls == 0 and dvars[key] == 2400 and dvars.lobbyLaunch_gameLaunchDelayOnConnect == 100)
    r.map = map
    r.reload()
    assert(dvars[key] == 1000)
    r.map = "core_frontend"
    r.reload()
end
r.advance(2)
r.nav = 1
r.advance(2)
assert(dvars[key] == 2400)
r.nav = 3
r.advance(2)
assert(dvars[key] == 1000)
r.nav = 2
r.advance(2)
dvars[key] = 2700  -- external change during the session
r.nav = 5
r.advance(2)
assert(dvars[key] == 2700)
r.nav = 2
r.advance(2)
assert(dvars[key] == 2700)
dvars[key] = 300
r = fullLobby()
r.advance(3)
assert(dvars[key] == 1800)
table.remove(r.rows)
r.advance(2)
assert(dvars[key] == 300)
r = fullLobby()
Engine.SetDvar = function() error("read-only") end
r.advance(4)
assert(dvars[key] == 300 and r.calls == 0)
-- The optional guest probe follows one snapshot, including the loss of
-- clients 0 and 1 while the local client still sees the map.
for _, config in ipairs({{1, true}, {1, false}, {2, true}}) do
    local s = frontend(config[1], 4, config[2])
    s.map = "zm_temple"
    local timer, count, ids = nil, 0, {3, 0, 2, 1}
    Enum.team_t = {TEAM_FREE=0, TEAM_ALLIES=1, TEAM_AXIS=2}
    Enum.scoreBoardColumns_e = {SCOREBOARD_COLUMN_CLIENTNUM=7}
    Engine.GetScoreboardTeamClientCount = function(team) return team == 1 and #ids or 0 end
    Engine.GetScoreboardPlayerData = function(row, team, column)
        assert(team == 1 and column == 7)
        return tostring(ids[row+1])
    end
    Engine.GetClientNum = function() return 3 end
    LUI.UITimer.newElementTimer = function(ms, once, tick)
        assert(ms == 1000 and not once)
        count = count+1
        timer = {tick=tick, close=function(self) self.closed=true end}
        return timer
    end
    __pd_loading = {map=s.map}
    s.reload()
    assert(count == 0)
    __pd_loading.snapshot = true
    s.reload()
    s.reload()
    if config[1] == 1 and config[2] then
        assert(count == 1)
        local before = #lines
        for i = 1, 30 do
            if i == 19 then ids = {3, 2} end
            assert(not timer.closed)
            timer.tick()
        end
        assert(timer.closed and #lines == before+3)
        assert(lines[before+1] == "PD-BO3 trial guest seat=3 scores=0123 seconds=4")
        assert(lines[before+3] == "PD-BO3 trial guest seat=3 scores=--23 seconds=30")
        __pd_loading = {map=s.map, snapshot=true}
        s.reload()
        assert(count == 2)
        __pd_loading = nil
        timer.tick()
        assert(timer.closed)
    else
        assert(count == 0)
    end
    __pd_loading = nil
    assert(s.calls == 0)
end
print = out
print("BO3: guest lobby, roster, frontend rebuild, mode selection, private party preservation and manual retry passed.")
