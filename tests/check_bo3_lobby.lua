-- Isolated LobbyVM: no UI, no controllers removed by PartyDeck.
local f = assert(io.open("plugins/BO3/partydeck_lobby.lua"))
local back = assert((loadstring or load)(f:read("*a") .. "\nreturn pdBack"))()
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
