local menu, mp, zm = {id=1}, {id=390}, {id=410}
LobbyData = {UITargets={UI_MODESELECT=menu, UI_MPLOBBYLANGAME=mp, UI_ZMLOBBYLANGAME=zm}}
Enum = {LobbyNetworkMode={LOBBY_NETWORKMODE_LAN=1}, LobbyModule={LOBBY_MODULE_HOST=0},
    LobbyType={LOBBY_TYPE_GAME=1, LOBBY_TYPE_PRIVATE=0}, errorCode={ERROR_DROP=2}}
LuaEnums = {LEAVE_WITH_PARTY={WITH=1}}
for _,case in ipairs({"solo","pair","zm","cp","remote","empty","duplicate","missing","primary","offline",
        "auto","host","wrong","error","fail","change","late","active","shutdown","unrelated","ordinary"}) do
    local old, queued, clear, shown, normal = 0,0,0,0,0
    local screen = case=="cp" and 110 or case=="zm" and zm.id or mp.id
    local n = case=="solo" and 1 or case=="empty" and 0 or 2
    local ticks=1000
    local event={controller=0, lobbyType=case=="wrong" and 0 or 1}
    Engine = {
        GetLobbyUIScreen=function() return screen end,
        GetPrimaryController=function() return case=="primary" and 1 or 0 end,
        GetLobbyNetworkMode=function() return case=="offline" and 0 or 1 end,
        IsLobbyHost=function(k) return k==0 or case=="host" end,
        IsLobbyActive=function(k) assert(k==1) return case=="active" end,
        milliseconds=function() return ticks end,
        GetLobbyClientCount=function(k) assert(k==0) return n end,
        LobbyGetSessionClients=function(m,k)
            assert(m==0 and k==0)
            local rows={}
            for i=1,n do
                rows[i]={localController=i-1, isLocal=case~="remote",
                    xuid=case=="duplicate" and 100 or i+(case=="change" and screen==1 and 10 or 0)}
            end
            if case=="missing" then rows[1]=nil end
            return {sessionClients=rows}
        end,
        LobbyLaunchClear=function() clear=clear+1 end,
    }
    LobbyVM = {AutoJoin={data=case=="auto" and {} or nil},
        LobbyClientLeftEvent=function(e) assert(e==event) old=old+1 end,
        OnComErrorCleanup=function(data) normal=normal+1 end}
    Lobby = {ProcessNavigate={LeaveGameLobby=function(c,source,target,choice,s)
        assert(c==0 and source.id==screen and target==menu and choice==1 and s=="")
        if case=="error" then error("unavailable") end
        if case~="fail" then return {head=true} end
    end}, ProcessQueue={AddToQueue=function(name,p)
        assert(name=="LobbyClientLeft" and p.head) queued=queued+1
    end}}
    LuaUtils={UI_ShowErrorMessageDialog=function(c,s) assert(c==0 and s:find("MISMATCH3")) shown=shown+1 end}
    dofile("plugins/BO3/partydeck_guest_lobby.lua")
    LobbyVM.LobbyClientLeftEvent(event)
    local accepted=({solo=true,pair=true,zm=true,change=true,late=true,active=true,shutdown=true,
                     unrelated=true,ordinary=true})[case]
    assert(old+queued==1 and queued==(accepted and 1 or 0),case)
    screen=1
    ticks=case=="late" and 60000 or 8000
    local data={controller=0,errorCode=case=="ordinary" and 16 or 2,errorShutdown=case=="shutdown",
        errorMsg=case=="unrelated" and "OTHER" or "Error: EXE_CONFIGSTRINGMISMATCH3"}
    LobbyVM.OnComErrorCleanup(data)
    LobbyVM.OnComErrorCleanup(data)
    assert(normal+shown==2 and clear==shown and shown==((case=="solo" or case=="pair") and 1 or 0),case)
end
print("BO3 LobbyVM: guest leaves and late drops passed.")
