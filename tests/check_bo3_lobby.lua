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
