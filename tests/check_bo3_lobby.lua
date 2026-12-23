-- Isolated LobbyVM: no UI, no controllers removed by PartyDeck.
local f = assert(io.open("plugins/BO3/partydeck_lobby.lua"))
local back,finish,forward = assert((loadstring or load)(f:read("*a") .. "\nreturn pdBack,pdMatchEnd,pdForward"))()
f:close()
local zm,mp,menu = {id=2},{id=1},{id=5}
LobbyData = {UITargets={UI_ZMLOBBYLANGAME=zm,UI_MPLOBBYLANGAME=mp,UI_MODESELECT=menu}}
Enum = {LobbyNetworkMode={LOBBY_NETWORKMODE_LAN=1},LobbyModule={LOBBY_MODULE_HOST=2},
    LobbyClientType={LOBBY_CLIENT_TYPE_REMOTE=3},LobbyType={LOBBY_TYPE_GAME=1,LOBBY_TYPE_PRIVATE=0}}
LuaEnums = {LEAVE_WITH_PARTY={WITHOUT=0,WITH=1}}
for _,from in ipairs({zm,mp}) do
    for _,case in ipairs({"three","two","one","empty","remote","hidden","mixed","offline","guest",
                          "missing","wrongTarget","wrongController","unknown","inactive","mismatch"}) do
        local n = ({two=2,one=1,empty=0})[case] or 3
        local controller = case=="wrongController" and 1 or 0
        local to = case=="wrongTarget" and from or menu
        local calls = 0
        Engine = {
            GetPrimaryController=function() return 0 end,
            GetLobbyNetworkMode=function() return case=="offline" and 0 or 1 end,
            IsLobbyHost=function(t) return case~="guest" and (case~="inactive" or t~=0) end,
            GetLobbyClientCount=function(t,k,kind)
                if kind then return case=="remote" and k==1 and 1 or 0 end
                return case=="mismatch" and t==1 and 2 or n
            end,
            LobbyGetSessionClients=function(_,t)
                if case=="unknown" then error("unavailable") end
                if case=="missing" then return {} end
                local rows={}
                for i=1,n do rows[i]={isLocal=true} end
                if case=="mixed" and t==0 then rows[2].isLocal=false end
                if case=="hidden" and t==1 then rows[n]=nil end
                return {sessionClients=rows}
            end
        }
        local function leave(c,current,target,choice,mode)
            calls=calls+1
            assert(c==controller and current==from and to==target)
            if from==zm then assert(mode=="") else assert(mode==nil) end
            return choice
        end
        Lobby={ProcessNavigate={LeaveGameLobby=leave}}
        local function original(c,current,target,choice)
            if current==zm then return leave(c,current,target,0,"") end
            return leave(c,current,target,choice)
        end
        local expected=(case=="three" or case=="two") and 1 or 0
        assert(back(original,controller,from,to,0)==expected and calls==1,case)
    end
end
print("BO3 LobbyVM: local ZM/MP returns and native fallback passed.")

-- On a real 3+1 host the post-match self-join and explicit local creation
-- both finished at GAME 0/0. Exercise the exact UI -> menu -> ZM round trip
-- without ever running the destructive part of either native process.
local game,private,host=1,0,2
local status,screen,roster,mismatch,joins,remote,active,owner,network
local events = {}
local function action(fn) return {run=fn} end
local function run(q)
    local step = q.head
    while step do step.run();step=step.success end
end
local function native()
    return {head=action(function() events[#events+1]="native" end)}
end
LobbyVM={UpdateUI=function(p) assert(p.controller==0);screen=p.toTarget end}
Lobby={Actions={ExecuteScript=action},Interrupt={NONE=0},
    Process={AppendProcess=function(first,last) first.head.success=last.head end},
    ProcessNavigate={LeaveGameLobby=function(c,from,to,choice)
        assert(c==0 and from==zm and to==menu and choice==LuaEnums.LEAVE_WITH_PARTY.WITH)
        return {head=action(function() events[#events+1]="leave" end)}
    end}}
Engine={
    GetPrimaryController=function() return 0 end,
    GetLobbyNetworkMode=function() return network end,
    GetLobbyUIScreen=function() return screen.id end,
    IsLobbyHost=function(t) return owner end,
    IsLobbyActive=function(t) return t==private or active end,
    LobbyJoinCount=function() return joins end,
    LobbyGetSessionClients=function(m,t)
        assert(m==host)
        local rows={}
        for i,pad in ipairs(roster) do
            rows[i]={localController=(mismatch and t==game and i==2) and 1 or pad,isLocal=true}
        end
        return {sessionClients=rows}
    end,
    GetLobbyClientCount=function(m,t,filter)
        if not t then return #roster end
        assert(m==host and filter==3)
        return t==game and remote or 0
    end,
    GetGlobalModel=function() return 1 end,
    CreateModel=function(_,key) assert(key=="lobbyRoot.pdTrio");return 2 end,
    SetModelValue=function(_,value) status=value end
}
local function reset()
    screen,roster,mismatch,joins,remote,active,owner,network=zm,{0,1,2},false,0,0,true,true,1
    events,status={},nil
end
local function leave()
    run(back(native,0,zm,menu,0))
end
local function enter(t,disband)
    local q=native()
    forward(q,0,menu,t,disband)
    run(q)
end
reset()
finish({lobbyModule=3,lobbyType=game})
finish({lobbyModule=host,lobbyType=private})
leave()
assert(status=="keep PRIVATE local=3" and events[1]=="leave")
reset()
finish({lobbyModule=host,lobbyType=game})
assert(status=="ZM match ended")
for _,pads in ipairs({{0,1,2},{2,0,1},{0,2},{0,1},{0}}) do
    reset()
    roster=pads
    leave()
    assert(screen==menu and status:find("keep GAME pads="))
    enter(zm)
    assert(screen==zm and status:find("resume GAME pads=") and #events==0)
    enter(zm)
    assert(events[1]=="native")
end
for _,case in ipairs({"guest","live","empty","remote","inactive","incoming","mismatch","noPrimary","duplicate","extra"}) do
    reset()
    if case=="guest" then owner=false
    elseif case=="live" then network=2
    elseif case=="empty" then roster={}
    elseif case=="remote" then remote=1
    elseif case=="inactive" then active=false
    elseif case=="incoming" then joins=1
    elseif case=="mismatch" then roster={0,2};mismatch=true
    elseif case=="noPrimary" then roster={1,2}
    elseif case=="duplicate" then roster={0,1,1}
    elseif case=="extra" then roster={0,1,3} end
    leave()
    assert(screen==zm and #events==1,case)
end
reset()
leave()
roster={0,2}
enter(zm)
assert(status=="resume GAME pads=02" and #events==0)
for _,case in ipairs({"mp","exit","disband","gone"}) do
    reset()
    leave()
    if case=="exit" then run(back(native,0,menu,mp,0))
    elseif case=="mp" then enter(mp)
    elseif case=="disband" then enter(zm,true)
    else active=false;enter(zm) end
    assert(table.concat(events,",")==(case=="gone" and "native" or "leave,native"),case)
end
print("BO3 LobbyVM: local post-match GAME retained, menu round trip and native teardown passed.")

-- With the two-pad plugin, change the settings of the retained local
-- session instead of dropping GAME. A different mode needs its own map.
do
    reset()
    local file=assert(io.open("plugins/BO3/partydeck_lobby.lua"))
    local src=file:read("*a")
    file:close()
    local map,rules,capacity,timer="zm_temple","zclassic",4
    local function dvar(value)
        return {get=function() return value end,set=function(_,v) value=v end}
    end
    Dvar={ui_mapname=dvar(map),ui_gametype=dvar(rules)}
    zm.maxClients,mp.maxClients,zm.mainMode,mp.mainMode=4,18,2,1
    Engine.GetLobbyMainMode=function() return screen.mainMode end
    Engine.SetLobbyMaxClients=function(kind,n) assert(kind==game);capacity=n end
    Engine.SetGametype=function(v) rules=v end
    Engine.GameLobbySetMap=function(v) map=v end
    Engine.CreateModel=function(_,key) return key end
    Engine.SetModelValue=function(key,v)
        if key=="lobbyRoot.pdTrio" then status=v else assert(key=="lobbyRoot.selectedMapId" and v==map) end
    end
    Lobby.Core={GetMainModeStr=function(id) return id==1 and "mp" or "zm" end}
    Lobby.Timer={HostingLobby=function(p) timer=p.mainMode end}
    Lobby.Actions.SwitchMode=function(c,m) return action(function() assert(c==0 and (m=="mp" or m=="zm")) end) end
    Lobby.Actions.LobbySettings=function(_,t) return action(function() assert(t==zm or t==mp) end) end
    Lobby.Actions.LobbyVMCall=function(fn,p) return action(function() fn(p) end) end
    Lobby.Process.AddActions=function(a,b) a.success=b end
    local goBack,finish,goForward=assert((loadstring or load)(
        "local pdBothTrial=true\n"..src.."\nreturn pdBack,pdMatchEnd,pdForward"))()
    finish({lobbyModule=host,lobbyType=game})
    local function change(from,to)
        run(goBack(native,0,from,menu,0))
        assert(screen==menu)
        local q=native()
        goForward(q,0,menu,to,false)
        run(q)
        assert(screen==to and #events==0 and timer==to.mainMode)
        assert(capacity==to.maxClients and Dvar.ui_mapname:get()==map and Dvar.ui_gametype:get()==rules)
    end
    change(zm,mp)
    assert(map=="mp_sector" and rules=="tdm")
    Dvar.ui_mapname:set("mp_kung_fu")
    change(mp,zm)
    assert(map=="zm_temple" and rules=="zclassic")
    change(zm,mp)
    assert(map=="mp_kung_fu" and rules=="tdm")
    remote=1
    run(goBack(native,0,mp,menu,0))
    assert(events[1]=="native" and screen==mp)
    Dvar=nil
end


-- A GAME-only change must never touch PRIVATE, accept partial identities,
-- or start a second request while the queue is still executing.
for _,absent in ipairs({1,2}) do
    local file = assert(io.open("plugins/BO3/partydeck_lobby.lua"))
    local src = file:read("*a")
    file:close()
    LobbyVM = {}
    Enum.LobbyModule.LOBBY_MODULE_CLIENT=1
    local size, calls, wrong, changed, empty, busy = 3, 0
    Engine = {
        GetLobbyNetworkMode=function() return 1 end,
        GetLobbyUIScreen=function() return zm.id end,
        GetPrimaryController=function() return 0 end,
        LobbyJoinCount=function() return 0 end,
        IsLobbyHost=function() return true end, IsLobbyActive=function() return true end,
        IsInGame=function() return false end,
        GetLobbyClientCount=function(kind, _, filter)
            if filter then return 0 end
            return empty and 0 or kind==private and 3 or size
        end,
        LobbyGetSessionClients=function(module,kind)
            local list={}
            for i=0,Engine.GetLobbyClientCount(kind)-1 do
                local pad=(i==1 and kind==game and size==2) and 3-absent or i
                local id=10+pad
                if pad==2 and (changed or (wrong and module==1)) then id=17 end
                list[#list+1]={localController=pad,isLocal=true,xuid=id}
            end
            return {sessionClients=list}
        end
    }
    Lobby={Interrupt={NONE=0},Actions={
        LobbyLocalClientLeave=function(kind,pad,id)
            assert(kind==game and pad==absent and id==10+pad and size==3)
            return {size=2}
        end,
        LobbyHostAddLocal=function(pad,kind)
            assert(kind==game and pad==absent and size==2)
            return {size=3}
        end,
        ExecuteScript=function(fn) return fn end
    },Process={AddActions=function(op,done) op.done=done end},
    ProcessQueue={IsQueueEmpty=function() return not busy end,
        AddToQueue=function(_,job)
            assert(not job.force)
            size,calls=job.head.size,calls+1
            job.head.done()
        end}}
    local cap = 4
    Engine.GetLobbyMaxClients=function(kind) assert(kind==game);return cap end
    Engine.SetLobbyMaxClients=function(kind,n) assert(kind==game);cap=n end
    local history, status
    Engine.GetGlobalModel=function() return 1 end
    Engine.CreateModel=function(_, name) return name end
    Engine.SetModelValue=function(name, value)
        if name=="lobbyRoot.pdSeatEvents" then history=value end
        if name=="lobbyRoot.pdTrio" then status=value end
    end
    Engine.milliseconds=function() return 100 end
    LobbyVM.OnClientAdded=function(data, token) return data.xuid,token end
    LobbyVM.OnClientRemoved=function() return true end
    local config = "local pdParkTrial=true\n" .. (absent==1 and "local pdBothTrial=true\n" or "")
    local matchEnd,back=assert((loadstring or load)(config..src.."\nreturn pdMatchEnd,pdBack"))()
    assert((LobbyVM.PDGameOnlyP2~=nil)==(absent==1))
    local leave = absent==1 and LobbyVM.PDGameOnlyP2 or LobbyVM.PDGameOnly
    local ev={lobbyModule=1,lobbyType=game,xuid=12}
    assert(LobbyVM.OnClientAdded(ev)==12 and not history)
    leave()
    matchEnd({lobbyModule=host,lobbyType=game})
    empty=true;leave();empty=false
    wrong=true;leave();wrong=false
    busy=true;leave();busy=false
    assert(calls==0)
    for pass=1,2 do
        LobbyVM.PDPairLimit()
        assert(cap==4)
        leave()
        leave()
        local id, token=LobbyVM.OnClientAdded(ev, 77)
        assert(id==12 and token==77 and LobbyVM.OnClientRemoved(ev))
        assert(history==tostring(pass*2).." CG+2@100 CG-2@100")
        wrong=true;LobbyVM.PDPairLimit();wrong=false
        changed=true;LobbyVM.PDPairLimit();changed=false
        busy=true;LobbyVM.PDPairLimit();busy=false
        assert(cap==4)
        Lobby.Process.AppendProcess=function() end
        local target
        LobbyVM.UpdateUI=function(data) target=data.toTarget end
        local result = back(function() error("stock back would disband") end,0,zm,LobbyData.UITargets.UI_MODESELECT)
        result.head()
        assert(target==LobbyData.UITargets.UI_MODESELECT and size==2)
        LobbyVM.PDPairLimit()
        assert(cap==2)
        LobbyVM.PDRestoreGame()
        assert(calls==2*pass-1 and size==2)
        matchEnd({lobbyModule=host,lobbyType=private})
        assert(cap==2)
        matchEnd({lobbyModule=host,lobbyType=game})
        assert(cap==4)
        changed=true;LobbyVM.PDRestoreGame();changed=false
        assert(calls==2*pass-1 and size==2)
        LobbyVM.PDRestoreGame()
        LobbyVM.PDRestoreGame()
        assert(calls==2*pass and size==3)
    end
    -- A client notification or an unrelated seat cannot rearm the pair.
    LobbyVM.OnClientAdded(ev);LobbyVM.OnClientRemoved(ev)
    local localDrop={lobbyModule=host,lobbyType=game,xuid=10+absent}
    LobbyVM.OnClientRemoved(localDrop)
    assert(status=="restore GAME done")
    LobbyVM.OnClientAdded(localDrop)
    size=2
    Engine.milliseconds=function() return 115 end
    LobbyVM.OnClientRemoved(localDrop)
    assert(status=="restore GAME dropped")
    changed=true;LobbyVM.PDPairLimit();changed=false
    assert(cap==4)
    LobbyVM.PDPairLimit()
    assert(cap==2 and size==2 and calls==4)
    matchEnd({lobbyModule=host,lobbyType=game})
    assert(cap==4)
    -- Some runs report both native events before the queue completes.
    Lobby.ProcessQueue.AddToQueue=function(_,job)
        local timer=115
        Engine.milliseconds=function() return timer end
        size=3
        LobbyVM.OnClientAdded(localDrop)
        timer=130
        size=2
        LobbyVM.OnClientRemoved(localDrop)
        job.head.done()
    end
    LobbyVM.PDRestoreGame()
    assert(status=="restore GAME dropped" and size==2)
    LobbyVM.PDPairLimit()
    assert(cap==2)
    matchEnd({lobbyModule=host,lobbyType=game})
    -- A late expiry can only be recovered in the new build and only
    -- after a fresh request checked against both copies of both lobbies.
    Lobby.ProcessQueue.AddToQueue=function(_,job) size=3;job.head.done() end
    LobbyVM.PDRestoreGame()
    LobbyVM.OnClientAdded(localDrop)
    Engine.milliseconds=function() return 46711 end
    size=2;LobbyVM.OnClientRemoved(localDrop)
    if absent==1 then
        assert(status=="restore GAME dropped")
        LobbyVM.PDRestoreGame()
        assert(size==3)
    else
        assert(status=="restore GAME done")
        LobbyVM.PDPairLimit()
        assert(cap==4)
    end
    LobbyVM = {}
    local finish=assert((loadstring or load)("local pdPairTrial=true\n"..src.."\nreturn pdMatchEnd"))()
    assert(not LobbyVM.PDGameOnly and not LobbyVM.PDRestoreGame)
    finish({lobbyModule=host,lobbyType=game})
    LobbyVM.PDPairLimit()
    assert(cap==4)
    Engine.GetLobbyClientCount=function(kind,_,filter) return filter and 0 or 2 end
    busy=true;LobbyVM.PDPairLimit();busy=false
    assert(cap==4)
    LobbyVM.PDPairLimit()
    assert(cap==2)
    finish({lobbyModule=1,lobbyType=game})
    assert(cap==2)
    finish({lobbyModule=host,lobbyType=game})
    assert(cap==4)
end
