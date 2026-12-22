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

-- Reproduce the 3+1 mode-select -> Zombies queue. Before a map the stock
-- self-join succeeds. After the map it times out and its interrupt ends
-- PRIVATE. Local actions must keep the original timer and map selection.
local private,game,host = 0,1,2
Enum.LobbyClientType.LOBBY_CLIENT_TYPE_ALL=4
Enum.JoinType={JOIN_TYPE_PARTY=7}
Enum.SessionStatus={SESSION_STATUS_IDLE=9}
local function link(a,nextAction,onFailure,onError)
    a.success,a.failure,a.error=nextAction,onFailure,onError
    if nextAction then nextAction.parent=a end
end
local function action(name,fn) return {name=name,run=fn} end
local function hosting() end
local a={}
Lobby={Actions=a,Timer={HostingLobby=hosting},
    Process={AddActions=link,ForceAction=function(x,y) link(x,y,y,y) end}}
local roster,active,owner,joins,remote,network,server,status,started,attached,fail
local function reset(pads)
    roster,active,owner,joins,remote,network,server,status,started,attached,fail={},{},true,0,0,1,false,nil,false,"",nil
    for _,pad in ipairs(pads) do
        roster[#roster+1]={localController=pad,isLocal=true}
        active[pad]=true
    end
end
Engine={
    GetPrimaryController=function() return 0 end,
    GetXUID64=function(c) assert(c==0);return 123 end,
    LobbyHostAddPrimary=true,LobbyHostAddLocal=true,LobbyClientStart=true,
    GetLobbyNetworkMode=function() return network end,
    GetLobbyUIScreen=function() return zm.id end,
    GetLobbyTypeName=function(t) assert(t==game);return "GAME" end,
    IsLobbyHost=function(t) return t==private and owner end,
    IsLobbyActive=function(t) return t==private or started end,
    IsLobbyHostActive=function(t) assert(t==game);return server end,
    LobbyJoinCount=function() return joins end,
    IsControllerBeingUsed=function(pad) return active[pad] or false end,
    LobbyGetSessionClients=function(m,t) assert(m==host and t==private);return {sessionClients=roster} end,
    GetLobbyClientCount=function(m,t,filter)
        if not t then assert(m==private);return #roster end
        assert(m==host)
        if t==private then assert(filter==3);return remote end
        assert(t==game and filter==4);return #attached
    end,
    SetSessionStatus=function(t,value) assert(t==private and value==9) end,
    GetGlobalModel=function() return 1 end,
    CreateModel=function(_,key) assert(key=="lobbyRoot.pdTrio");return 2 end,
    SetModelValue=function(_,value) status=value end,
    Localize=function(k) return k end
}
a.ExecuteScript=function(fn) return action("script",fn) end
a.EvaluateFunction=function(fn) return action("check",fn) end
a.LobbyHostAddPrimary=function(t)
    assert(t==game)
    return action("primary",function() assert(server);attached="0" end)
end
a.LobbyHostAddLocal=function(pad,t)
    assert(t==game and pad~=0 and pad~=3)
    return action("add"..pad,function() assert(active[pad]);attached=attached..pad end)
end
a.LobbyClientStart=function(t) assert(t==game);return action("client",function() started=true end) end
a.LobbyClientEnd=function(t) assert(t==game);return action("clientEnd",function() started=false end) end
a.LobbyHostEnd=function(t) assert(t==game);return action("hostEnd",function() server=false end) end
a.LobbySettings=function(c,t) assert(c==0 and t==menu);return action("settings") end
a.UpdateUI=function(c,t) assert(c==0 and t==menu);return action("menu") end
a.CloseSpinner=function() return action("close") end
a.ErrorPopupMsg=function(k) assert(k=="MENU_FAILED_TO_HOST_LOBBY");return action("error") end
local function create()
    local start=action("LobbyHostStart(GAME)",function() server=true end)
    start.lobbyType,start.controller=game,0
    local ui,probe,join=action("UpdateUI"),action("InfoProbe"),action("LobbyJoinXUID")
    ui.toTarget,probe.controller,join.controller,join.joinType=zm,0,0,7
    probe.info,join.info={xuid=123},{xuid=123}
    local timer=action("timer")
    timer.lobbyVMFunc,timer.data=hosting,{lobbyType=game}
    local interrupt=action("interrupt",function() owner=false end)
    link(start,ui,interrupt,interrupt);link(ui,probe,interrupt,interrupt)
    link(probe,join,interrupt,interrupt);link(join,timer,interrupt,interrupt)
    link(timer,action("map"))
    return {head=start},ui,probe
end
local function run(q)
    local node,path=q.head,{}
    while node do
        assert(#path<24)
        path[#path+1]=node.name
        if node.name==fail then node=node.error
        elseif node.run and node.run()==false then node=node.failure
        else node=node.success end
    end
    return table.concat(path,",")
end
reset({0,1,2})
finish({lobbyModule=3,lobbyType=game})
finish({lobbyModule=host,lobbyType=private})
local q,ui,probe=create()
forward(q,0,menu,zm,false)
assert(ui.success==probe and not status)
finish({lobbyModule=host,lobbyType=game})
assert(status=="ZM match ended")
for _,pads in ipairs({{0,1,2},{2,0,1},{0,2},{0,1},{0}}) do
    reset(pads)
    q,ui,probe=create()
    forward(q,0,menu,zm,false)
    fail="LobbyJoinXUID"
    local path=run(q)
    local expected="0"..(active[1] and "1" or "")..(active[2] and "2" or "")
    assert(started and owner and attached==expected and path:find("client,timer,map$"),path)
    assert(status=="recreate GAME pads="..expected)
end
for _,name in ipairs({"primary","add1","add2","client"}) do
    reset({0,1,2})
    q=create()
    forward(q,0,menu,zm,nil)
    fail=name
    local path=run(q)
    assert(owner and not started and not server and path:find("clientEnd,hostEnd,settings,menu,close,error$"),path)
end
for _,case in ipairs({"empty","remote","inactive","otherHost","disband","mp","joins","extra","otherXuid",
                       "duplicate","notLocal","live","unknown","missing","reordered","busy","noPrimary","otherPad"}) do
    reset({0,1,2})
    q,ui,probe=create()
    if case=="empty" then reset({})
    elseif case=="remote" then remote=1
    elseif case=="inactive" then active[2]=false
    elseif case=="otherHost" then owner=false
    elseif case=="joins" then joins=1
    elseif case=="extra" then active[3]=true
    elseif case=="duplicate" then roster[3].localController=1
    elseif case=="notLocal" then roster[2].isLocal=false
    elseif case=="live" then network=2
    elseif case=="unknown" then probe.name="unrecognized"
    elseif case=="otherXuid" then probe.success.info.xuid=999
    elseif case=="missing" then probe.success=nil
    elseif case=="reordered" then probe.success.joinType=8
    elseif case=="busy" then server=true
    elseif case=="noPrimary" then reset({1,2}) end
    forward(q,case=="otherPad" and 1 or 0,menu,case=="mp" and mp or zm,case=="disband")
    assert(ui.success==probe,case)
end
-- The queued action must recheck the roster rather than attach a pad
-- that left while the mode was switching, or push out a late arrival.
for _,case in ipairs({"roster","incoming","occupied"}) do
    reset({0,1,2})
    q=create()
    forward(q,0,menu,zm,false)
    if case=="roster" then reset({0,2})
    elseif case=="incoming" then joins=1
    else attached="R" end
    local path=run(q)
    assert(path:find("check,InfoProbe,LobbyJoinXUID,timer,map$") and not started,path)
end
print("BO3 LobbyVM: post-match local GAME, sparse pads, failure cleanup and native joins passed.")
