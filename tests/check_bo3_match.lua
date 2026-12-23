-- Simulate ezz's loading and first-snapshot UI runs with native split screen.
local file = assert(io.open("plugins/BO3/partydeck_match.lua"))
local source = file:read("*a")
file:close()
local function session(host, count, total, extra, pairTrial)
    __pd_phase_repeats = nil
    __pd_loading = nil
    __pd_offered = nil
    local s = {map="core_frontend", members=count, phase="", samples={}, count=count, timers={}, toggles=0}
    local init = assert((loadstring or load)("local hostPC, seats, lanSeats = "
        .. tostring(host) .. ", " .. count .. ", " .. tostring(total) .. "\n"
        .. (not host and total and "local totalSeats = "..total.."\n" or "")
        .. (pairTrial and "local pdPairTrial = true\n" or "")
        .. ((pairTrial == "parked" or pairTrial == "both") and "local pdParkTrial = true\n" or "")
        .. (pairTrial == "both" and "local pdBothTrial = true\n" or "") .. source .. (extra or "")))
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

-- BO3 reports a video name and a sound event. Only an active stock
-- mission movie can produce the fixed local marker, once per load.
for _, host in ipairs({true,false}) do
    local s=session(host,1,2)
    local found=0
    pdMovies={cp_prologue_load_loadingmovie="movie_prologue"}
    require=function(key)
        if key=="pd_phase_movie_prologue" then found=found+1
        else assert(key=="pd_phase_loading" or key=="pd_phase_menu") end
    end
    CoD={GetMapValue=function(map,field)
        assert(field=="introMovie" and map==s.map)
        return s.asset
    end}
    Engine.IsCinematicPlaying=function() return s.playingMovie end
    Engine.IsCinematicMp4=function() return true end
    Engine.IsCampaignModeZombies=function() return s.nightmares end
    Engine.DvarBool=function() return s.skip end
    local function loadMap(map)
        __pd_loading=nil
        s.map=map
        s.init()
    end
    s.asset="CP_prologue_load_loadingmovie:bik_cp_prologue_load_loadingmovie"
    loadMap("cp_mi_eth_prologue")
    s.playingMovie=true
    loadMap("zm_temple")
    loadMap("mp_sector")
    s.skip=true; loadMap("cp_mi_eth_prologue")
    s.skip,s.nightmares=false,true; loadMap("cp_mi_eth_prologue")
    s.nightmares=false; s.asset="../prologue"; loadMap("cp_mi_eth_prologue")
    assert(found==0)
    s.asset="CP_prologue_load_loadingmovie:bik_cp_prologue_load_loadingmovie"
    loadMap("cp_mi_eth_prologue")
    s.init()
    assert(found==1)
    pdMovies,CoD=nil,nil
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
LobbyData={GetLobbyNav=function() return s.nav end,
    UITargets={UI_MODESELECT={id=5}, UI_ZMLOBBYLANGAME={id=2}, UI_MPLOBBYLANGAME={id=1}, UI_CPLOBBYLANGAME={id=3}}}
s.nav=2
local function advance(n) for i=1,n do s.tick() end end
Engine.LobbyGetSessionClients=function(module, game)
    assert(module == 2 and game == 1)
    local rows = {}
    for i=1,s.members do rows[i] = {isLocal=i<=(s.locals or 2), gamertag="secret"} end
    return {sessionClients=rows}
end
s.inactive=true; s.tick()
s.inactive,s.remote=false,true; s.tick()
s.remote,s.network=false,2; s.tick()
s.network,s.members=1,1; s.tick()
s.members,s.count=2,1; s.tick()
s.count,s.busy=2,true; s.tick()
assert(s.toggles==0)
s.busy=false
s.nav=5; advance(8)
s.nav,s.locals=2,1; advance(8)
s.locals=2; advance(4)
s.busy=true; s.tick()
s.busy=false; advance(4)
assert(s.phase=="menu" and s.toggles==0)
s.tick()
assert(s.phase=="zombies" and not s.open and s.toggles==0)
s.busy=true; s.tick()
assert(s.phase=="menu")
s.busy=false; advance(5)
assert(s.phase=="zombies" and s.toggles==0)
s.members=3; s.tick()
assert(s.phase=="partial" and not s.open)
-- The first full count is provisional. Neither a 4 -> 3 transition two
-- seconds later nor the fourth player coming back should toggle the lobby.
local output, lines = print, {}
print = function(line) lines[#lines+1] = line end
s.members=4
for i=1,4 do s.tick() end
assert(s.phase=="group" and not s.open and s.toggles==0)
assert(#lines==2 and lines[1]:match("rows=LLRR$"))
s.members=3; s.tick()
assert(s.phase=="partial" and not s.open and s.toggles==0)
assert(#lines==4 and lines[3]:match("rows=LLR$"))
assert(not table.concat(lines):find("secret"))
print=output
s.members=4
for i=1,20 do s.tick() end
assert(s.phase=="group" and not s.open and s.toggles==0)
s.members=2; s.tick()
s.inactive=true; s.tick()
assert(s.phase=="menu" and not s.open and s.toggles==0)
-- The native lobby briefly keeps remote players, then loses them after
-- EXE_DISCONNECTED. Keep the Zombies lobby local throughout.
s.map="zm_zod"; s.init(); s.tick()
s.map,s.inactive,s.members,s.open="core_frontend",false,4,false
s.init(); s.tick()
s.members=3; s.tick()
assert(s.phase=="partial" and not s.open and s.toggles==0)
s.members=2; advance(5)
assert(s.phase=="zombies" and not s.open and s.toggles==0)
s.nav=1; advance(5)
assert(s.phase=="multiplayer" and not s.open and s.toggles==0)
s.nav=3; advance(5)
assert(s.phase=="local" and s.toggles==1)
s.open=false; s.tick(); s.tick()
assert(s.toggles==1 and not s.open)
-- A first campaign entry may still show the guest's mission overview
-- despite owning both lobbies. Never change roles on a partial transition.
do
    s=session(true,1,2)
    s.nav=3
    local game, private, update, changes, notices = {value=false}, {value=1}, {}, 0, 0
    local root={["gameClient.isHost"]=game, ["privateClient.isHost"]=private, lobbyButtonUpdate=update}
    DataSources={LobbyRoot={getModel=function(controller) if controller==0 then return root end end}}
    Enum.LobbyModule.LOBBY_MODULE_CLIENT=1
    Engine.LobbyJoinCount=function() return s.joins or 0 end
    Engine.LobbyGetSessionClients=function(module)
        if module==1 then return {sessionClients=s.clientRows or {}} end
        return {sessionClients={{isLocal=not s.away}}}
    end
    Engine.GetModel=function(r,key) return r[key] end
    Engine.GetModelValue=function(m) return m.value end
    Engine.SetModelValue=function(m,v) changes=changes+1; m.value=v end
    Engine.GetUsedControllerCount=function() return 1 end
    Engine.GetLobbyUIScreen=function() return s.screen or s.nav end
    Engine.ForceNotifyModelSubscriptions=function(m) if m==update then notices=notices+1 end end
    s.away=true; advance(6)
    s.away,s.remote=false,true; advance(6)
    s.remote,s.busy=false,true; advance(6)
    s.busy,s.nav=false,2; advance(6)
    s.nav,s.screen=3,5; advance(6)
    assert(changes==0 and s.toggles==0)
    s.screen,s.nav=nil,5; s.tick()
    s.nav=3; advance(4)
    assert(changes==0)
    s.tick()
    assert(s.phase=="local" and s.toggles==0 and changes==1 and game.value==1 and notices==1)
    s.clientRows={{isLocal=false}}; advance(5)
    s.clientRows={{isLocal=true},{isLocal=false}}; advance(5)
    s.clientRows,s.joins={{isLocal=true}},1; advance(5)
    assert(s.toggles==0)
    LobbyData.UITargets.UI_CPLOBBYLANCUSTOMGAME={id=4}
    s.joins,s.nav=0,4; advance(8)
    assert(s.phase=="menu" and s.toggles==0)
    s.nav=3; advance(10)
    assert(s.toggles==1 and s.open)
    s.nav=5; s.tick(); s.nav=3; advance(6)
    assert(changes==1 and notices==1 and s.toggles==1)
    private.value,game.value=0,0
    s.nav=5; s.tick(); s.nav=3; advance(6)
    assert(changes==1 and game.value==0)
    DataSources=nil
end
s=session(true,2,4)
s.open=true; s.tick()
s.members=4; s.tick()
assert(s.open and s.toggles==0)
s=session(false,2,4)
s.tick()
assert(s.toggles==0)
-- Never open the private party while P1 is choosing a mode, even if
-- four seats appear there, or if both hosts use identically sized groups.
for _,layout in ipairs({{2,4}, {1,4}, {2,3}, {2,nil}}) do
    s=session(true,layout[1],layout[2])
    LobbyData={GetLobbyNav=function() return 5 end, UITargets={UI_MODESELECT={id=5}}}
    Engine.IsLobbyActive=function(t) return t==0 end
    advance(12)
    s.count=4
    advance(12)
    assert(s.phase=="menu" and not s.open and s.toggles==0)
end
-- Each supported host size must report its actual mode, on both
-- sides of a leave/rejoin, without opening the private pre-game party.
for n=1,4 do
    s=session(true,n,n+1)
    s.nav=1
    LobbyData={GetLobbyNav=function() return s.nav end,
        UITargets={UI_ZMLOBBYLANGAME={id=2}, UI_MPLOBBYLANGAME={id=1}}}
    Engine.LobbyGetSessionClients=function()
        local rows = {}
        for i=1,s.members do rows[i] = {isLocal=i<=s.count} end
        return {sessionClients=rows}
    end
    advance(5)
    assert(s.phase=="multiplayer" and not s.open)
    if n > 1 then
        s.members,s.count=n-1,n-1
        advance(8)
        assert(s.phase=="partial")
        s.members,s.count=n,n
        advance(5)
        assert(s.phase=="multiplayer")
    end
    s.members=n+1; advance(1)
    assert(s.phase=="group")
    s.members=n; s.nav=2; advance(5)
    assert(s.phase=="zombies" and s.toggles==0)
end

-- Only a previously seated second pad may retry a failed native join.
-- Test the host and guest, including a replacement ButtonBits model.
for _,host in ipairs({true,false}) do
    __pd_local_pads = nil
    s=session(host,2,4)
    local added, removed, model = 0, 0, {}
    Enum.LUIButton, Enum.LUIButtonFlags = {LUI_KEY_XBA_PSCROSS=9}, {FLAG_DOWN=1}
    CoD={BitUtility={IsBitwiseAndNonZero=function(v,flag) return v==flag end}}
    Engine.IsLobbyHost=function(t) return t==0 or host end
    Engine.GetModelForController=function(c) assert(c==1); return c end
    Engine.GetUsedControllerCount=function() return s.count end
    Engine.CreateModel=function(c,key) assert(c==1 and key=="ButtonBits.9"); return model end
    Engine.GetModelValue=function(m) return m.value end
    local menu={subscribeToModel=function(_,m,f) m.callback=f end}
    LobbyRemoveLocalClientFromLobby=function(m,pad)
        assert(m==menu and pad==1)
        removed,s.count,s.members=removed+1,1,1
        return "removed"
    end
    LobbyAddLocalClient=function(m,pad)
        assert(m==menu and pad==1 and s.count==1)
        added,s.count,s.members=added+1,2,2
    end
    local function press(m)
        m.value=1; m.callback(m)
        m.value=0; m.callback(m)
    end
    if host then s.init() else s.tick() end
    local wrapper=LobbyRemoveLocalClientFromLobby
    s.init()
    assert(LobbyRemoveLocalClientFromLobby==wrapper)
    assert(wrapper(menu,1)=="removed")
    advance(8)
    local old=model
    model={}; advance(1)
    press(old); advance(3)
    s.busy=true; press(model); advance(3)
    s.busy=false; menu.occludedBy={}; press(model); advance(3)
    menu.occludedBy=nil
    s.nav=2; press(model); s.nav=1; advance(4)
    assert(added==0 and removed==1)
    press(model); advance(4)
    assert(added==1 and s.count==2)
    wrapper(menu,1); advance(1)
    press(model); s.count=2; advance(4)
    assert(added==1 and removed==2)
    wrapper(menu,1); advance(1)
    press(model); s.map="zm_zod"; advance(4)
    assert(added==1 and removed==3)
    -- A replacement lobby did not call the global remove hook. Drop
    -- the previous menu and require a fresh A on the new model.
    s.map,s.count,s.members="core_frontend",2,2
    s.init(); advance(2)
    local replacement={menuName="Lobby",subscribeToModel=menu.subscribeToModel}
    LUI.roots.UIRoot0.getFirstChild=function() return replacement end
    menu.getParent=function() return nil end
    local tries=0
    Engine.AreLocalFilesReady=function(pad) return pad==1 end
    LobbyAddLocalClient=function(m,pad)
        assert(m==replacement and pad==1)
        tries=tries+1
    end
    s.count,s.members,model=1,1,{}
    advance(6)
    assert(tries==0 and model.callback)
    press(model); advance(18)
    assert(tries==(host and 2 or 1))
    LobbyAddLocalClient, LobbyRemoveLocalClientFromLobby=nil,nil
end
-- Local Splitscreen owns the removal hook and its six-tick A reservation.
-- Wait for it, then retry only the pad that left, even with holes in the roster.
for n=3,4 do
    for pad=1,n-1 do
        __pd_local_pads=nil
        s=session(true,n,n+1)
        local models, used, retries = {}, {}, {}
        for i=0,n-1 do used[i],models[i]=true,{} end
        local menu={menuName="Lobby",subscribeToModel=function(_,m,f) m.callback=f end}
        LUI.roots.UIRoot0.getFirstChild=function() return menu end
        Enum.LUIButton, Enum.LUIButtonFlags = {LUI_KEY_XBA_PSCROSS=9}, {FLAG_DOWN=1}
        CoD={BitUtility={IsBitwiseAndNonZero=function(v,flag) return v==flag end}}
        Engine.GetModelForController=function(c) return c end
        Engine.GetUsedControllerCount=function() return s.count end
        Engine.IsControllerBeingUsed=function(i) return used[i] end
        Engine.CreateModel=function(c,key) return models[c] end
        Engine.GetModelValue=function(m) return m.value end
        local function press()
            local m=models[pad]
            m.value=1; m.callback(m)
            m.value=0; m.callback(m)
        end
        local function modHook() error("must leave native mod hooks alone") end
        LobbyRemoveLocalClientFromLobby,LobbyAddLocalClient=modHook,modHook
        __pd_host_party={retryPad=function(lobby,c)
            assert(c==pad and lobby==menu)
            retries[#retries+1]=c
        end}
        s.init(); advance(3)
        assert(LobbyRemoveLocalClientFromLobby==modHook and LobbyAddLocalClient==modHook)
        s.count,s.members,used[pad]=n-1,n-1,false
        advance(10)
        assert(#retries==0)
        press();advance(7);assert(#retries==0)
        advance(12);assert(#retries==1)
        press();advance(2);s.nav=3;advance(10);assert(#retries==1)
        press();advance(2)
        s.count,s.members,used[pad]=n,n,true
        advance(12);assert(#retries==1)
        LobbyRemoveLocalClientFromLobby,LobbyAddLocalClient,__pd_host_party=nil,nil,nil
    end
end
-- Reproduce the post-match 3+1 trace with both production scripts. The
-- fourth used bit is absent from PRIVATE and GAME, even after B (1101).
local shared = assert(io.open("plugins/BO3/partydeck_party.lua"))
local party = '\nlocal rebuildLabel,busyLabel,addLabel,retryLabel="REBUILD","BUSY","ADD","AGAIN"\n' .. shared:read("*a")
shared:close()
for _,nav in ipairs({1,2}) do
    for _,pad in ipairs({1,2}) do
        __pd_local_pads,__pd_host_party=nil,nil
        s=session(true,3,4,party)
        local used,models,added,cleared,reloads={[0]=true,true,true,false},{[1]={},[2]={}},0,0,0
        local menu={menuName="Lobby",subscribeToModel=function(_,m,f) m.callback=f end}
        LUI.roots.UIRoot0.getFirstChild=function() return menu end
        Enum.LUIButton,Enum.LUIButtonFlags={LUI_KEY_XBA_PSCROSS=9},{FLAG_DOWN=1}
        LobbyData={GetLobbyNav=function() return s.nav end,
            UITargets={UI_MPLOBBYLANGAME={id=1},UI_ZMLOBBYLANGAME={id=2},UI_MODESELECT={id=5}}}
        local function rows(private)
            local list={}
            if not s.empty then
                for i=0,2 do
                    if used[i] and (not s.primaryOnly or i==0) then
                        list[#list+1]={isLocal=true, localController=i}
                    end
                end
                if s.extra and not private then list[#list+1]={isLocal=false} end
                if s.real and private then list[#list].localController=3 end
            end
            return list
        end
        CoD={BitUtility={IsBitwiseAndNonZero=function(v,f) return v==f end},
            LobbyUtility={GetClientList=function() return rows(false) end}}
        Engine.GetModelForController=function(c) return c end
        Engine.CreateModel=function(c) return models[c] end
        Engine.GetModelValue=function(m) return m.value end
        Engine.IsControllerBeingUsed=function(i) return used[i] end
        Engine.GetUsedControllerCount=function()
            local n=0
            for i=0,3 do if used[i] then n=n+1 end end
            return n
        end
        Engine.LobbyGetSessionClients=function(_,t) return {sessionClients=rows(t==0)} end
        Engine.GetLobbyClientCount=function(t) return #rows(t==0) end
        Engine.IsLobbyHost=function() return not s.empty end
        Engine.IsLobbyActive=function(t) return t==0 or s.nav~=5 end
        Engine.LobbyJoinCount=function() return s.incoming and 1 or 0 end
        Engine.SetLocalClientToInactive=function(i)
            cleared=cleared+1
            assert(i==3 and used[3] and not s.extra and not s.real and not s.busy and not s.incoming)
            assert(s.map=="core_frontend" and not s.playing)
            if not s.held then used[3]=false end
        end
        Engine.LobbyVM_CallFunc=function(action,args)
            reloads=reloads+1
            assert(action=="NetworkModeChanged" and args.controller==0 and args.networkMode==1)
            assert(s.nav==5 and s.empty)
        end
        local removed={}
        LobbyRemoveLocalClientFromLobby=function(_,i)
            removed[#removed+1]=i
            used[i]=false
        end
        LobbyAddLocalClient=function(m,i)
            added=added+1
            assert(m==menu and i==pad and not used[i] and not used[3])
            used[i]=true
        end
        s.nav=nav
        s.init();advance(6)
        assert(cleared==0 and not __pd_host_party.title())
        -- LobbyVM can have no usable print. Relay the model once per change.
        local root, events = {}, {}
        Engine.GetGlobalModel=function() return root end
        Engine.GetModel=function(parent, key)
            if parent==root and key=="lobbyRoot.pdTrio" then return root end
        end
        print=function(line)
            if line:find("PD-BO3 LobbyVM",1,true) then events[#events+1]=line end
        end
        root.value="ZM match ended";advance(3)
        root.value="resume GAME pads=012";advance(3)
        print=output
        assert(#events==2 and events[2]=="PD-BO3 LobbyVM resume GAME pads=012")
        Engine.GetGlobalModel,Engine.GetModel=nil,nil
        s.map=nav==2 and "zm_temple" or "mp_havoc"
        s.init();s.playing=true;s.init();advance(3)
        assert(s.phase=="live")
        s.playing,s.map,used[3]=false,"core_frontend",true
        s.init()
        s.extra=true;advance(10);s.extra=false
        s.real=true;advance(10);s.real=false
        s.incoming=true;advance(10);s.incoming=false
        s.busy=true;advance(10);s.busy=false
        advance(1)
        assert(cleared==0)
        used[pad]=false
        local model=models[pad]
        model.value=1;model.callback(model)
        model.value=0;model.callback(model)
        advance(12)
        assert(cleared==1 and not used[3] and added==1 and used[pad] and #rows(false)==3)
        assert(reloads==0 and not __pd_host_party.title())
        -- Return to mode selection with an active but empty PRIVATE (0/0).
        used[pad],used[3],s.held=false,true,true
        advance(15)
        assert(cleared==2 and not used[pad] and used[3])
        s.empty,s.nav=true,5
        advance(4);assert(reloads==0)
        advance(12);assert(reloads==1 and added==1)
        -- A LAN reload can restore only the primary, leaving both an
        -- out-of-range slot and a configured secondary without a row.
        s.empty,s.primaryOnly=false,true
        advance(12)
        assert(#removed==0 and __pd_host_party.title()=="REBUILD")
        __pd_host_party.manual(menu)
        advance(21)
        assert(#removed==2 and removed[1]==3 and removed[2]==3-pad)
        assert(used[0] and Engine.GetUsedControllerCount()==1 and __pd_host_party.title()=="ADD 2")
        -- Never remove a controller from an empty group, even after
        -- repeated refreshes or a cached action from the previous screen.
        Engine.GetLocalClientNum=function(i) return i==2 and not used[1] and 1 or i end
        CoD.LobbyMenus={AddButtonsForTarget=function() return {} end}
        s.init()
        for _,trio in ipairs({true,false}) do
            s.nav,s.primaryOnly,s.empty=nav,false,false
            used[1],used[2],reloads=true,true,0
            advance(5)
            if not trio then used[pad]=false;advance(3) end
            s.nav,s.empty=5,true
            advance(5);assert(reloads==1)
            local button=CoD.LobbyMenus.AddButtonsForTarget(0,5)[1]
            assert(button and button.optionDisplay=="REBUILD")
            button.action(nil,nil,0,nil,menu)
            advance(40)
            assert(reloads==3 and not __pd_host_party.repair and #removed==2)
            button.action(nil,nil,0,nil,menu)
            assert(reloads==4)
            s.nav=nav
            Engine.IsLobbyActive=function(t) return t==0 end
            advance(2)
            assert(not __pd_host_party.repair and not CoD.LobbyMenus.AddButtonsForTarget(0,nav)[1])
            button.action(nil,nil,0,nil,menu)
            advance(35)
            assert(reloads==4 and #removed==2 and added==1 and cleared==2 and used[0])
            Engine.IsLobbyActive=function(t) return t==0 or s.nav~=5 end
        end
        LobbyRemoveLocalClientFromLobby,LobbyAddLocalClient=nil,nil
    end
end
-- Once a complete local trio returns from ZM, even one native B/A
-- can cost a second seat after the engine timeout. Test the actual
-- mod removal hook, A listener, launch path and advertised phases.
for _,count in ipairs({2,3}) do
    __pd_host_party,__pd_local_pads=nil,nil
    s=session(true,count,4,party)
    s.nav=2
    local models,root,leaves,starts={[1]={},[2]={}},{},0,0
    local consumed=0
    local menu={menuName="Lobby",subscribeToModel=function(_,m,f) m.callback=f end}
    LUI.roots.UIRoot0.getFirstChild=function() return menu end
    Enum.LUIButton,Enum.LUIButtonFlags={LUI_KEY_XBA_PSCROSS=9},{FLAG_DOWN=1}
    LobbyData={GetLobbyNav=function() return s.nav end,
        UITargets={UI_MPLOBBYLANGAME={id=1},UI_ZMLOBBYLANGAME={id=2},UI_MODESELECT={id=5}}}
    local function rows(private)
        local list={}
        for i=0,count-1 do list[#list+1]={isLocal=true,localController=i} end
        if private and s.mismatch then list[count].localController=0 end
        if s.extra and not private then list[count+1]={isLocal=false} end
        return list
    end
    local function leave() leaves=leaves+1 end
    local function launch() starts=starts+1 end
    local function quit() return "native" end
    OpenPCQuit=function(parent,child,pad)
        assert(parent==menu and child==menu and pad==0)
        return "confirm"
    end
    local base={RemoveLocalPlayerFromTheLobby=leave,LobbyGoBack=quit,LaunchGame=launch,LobbyQuitOrLeaveParty=quit}
    CoD={LobbyBase=base,perController={[0]={}},BitUtility={IsBitwiseAndNonZero=function(v,f) return v==f end},
        LobbyUtility={GetClientList=function() return rows(false) end}}
    Engine.GetModelForController=function(c) return c end
    Engine.CreateModel=function(c) return models[c] end
    Engine.GetModelValue=function(m) return m.value end
    Engine.GetGlobalModel=function() return root end
    Engine.GetModel=function(parent, key)
        if parent==root and key=="lobbyRoot.pdTrio" then return root end
    end
    Engine.GetUsedControllerCount=function() return count end
    Enum.LobbyModule.LOBBY_MODULE_CLIENT=1
    Engine.LobbyGetSessionClients=function(module,t)
        local clients=rows(t==0)
        if module==1 then
            if (t==0 and s.privateLag) or (t==1 and s.gameLag) then table.remove(clients,count) end
            if t==0 and s.duplicateClient then clients[count].localController=0 end
        end
        return {sessionClients=clients}
    end
    Engine.GetLobbyClientCount=function(t) return #rows(t==0) end
    Engine.LobbyJoinCount=function() return s.joining and 1 or 0 end
    Engine.SetModelValue=function(m,v)
        assert(v==0 and m.value==1)
        consumed=consumed+1
        m.value=v;m.callback(m)
    end
    LobbyRemoveLocalClientFromLobby,LobbyAddLocalClient=leave,function() error("duplicate join") end
    s.init();advance(6)
    assert(s.phase=="zombies")
    s.nav=5;assert(base.LobbyQuitOrLeaveParty(menu,0)=="native");s.nav=2
    root.value="ZM match ended";advance(4)
    local remove=base.RemoveLocalPlayerFromTheLobby
    -- Actual return: HOST lists 012, both CLIENT views still show 01.
    -- Suppress both the ready marker and the launch, including a late
    -- press after the usual 45-second eviction window. Never drop a pad.
    s.privateLag,s.gameLag=true,true
    advance(100)
    if count==2 then
        assert(s.phase=="zombies")
        assert(remove==leave and base.LaunchGame==launch and base.LobbyQuitOrLeaveParty==quit and base.LobbyGoBack==quit)
        remove(menu,1);base.LaunchGame()
        assert(leaves==1 and starts==1 and not __pd_host_party.paused)
    else
        base.LaunchGame()
        assert(s.phase=="partial" and starts==0 and leaves==0)
        s.privateLag,s.duplicateClient=nil,true
        advance(8);base.LaunchGame()
        assert(s.phase=="partial" and starts==0 and leaves==0)
        s.duplicateClient=nil
        advance(6)
        assert(s.phase=="zombies" and starts==0 and leaves==0)
        -- Recheck on the actual gesture, before the next phase sample.
        s.privateLag=true
        base.LaunchGame();assert(starts==0 and leaves==0)
        s.privateLag=nil
        s.gameLag=nil
        local function press(i)
            models[i].value=1;models[i].callback(models[i])
            models[i].value=0;models[i].callback(models[i])
        end
        for _,first in ipairs({1,2}) do
            local second=3-first
            CoD.perController[0].localClientChanged=false
            remove(menu,first);remove(menu,second);advance(1)
            assert(s.phase=="menu" and __pd_host_party.title():find("P2 P3",1,true))
            assert(CoD.perController[0].localClientChanged)
            base.LaunchGame();assert(starts==first-1)
            menu.occludedBy=true;press(first);menu.occludedBy=nil
            assert(__pd_host_party.paused[first])
            press(first);s.busy=true;remove(menu,first);s.busy=false;advance(2)
            assert(not __pd_host_party.paused[first] and __pd_host_party.paused[second])
            s.nav=5;root.value="keep GAME pads=012";advance(3)
            assert(base.LobbyQuitOrLeaveParty(menu,0)=="confirm" and base.LobbyGoBack(menu,0)=="confirm")
            assert(base.LobbyQuitOrLeaveParty(menu,1)=="native")
            s.extra=true;assert(base.LobbyQuitOrLeaveParty(menu,0)=="native");s.extra=nil
            s.joining=true;assert(base.LobbyGoBack(menu,0)=="native");s.joining=nil
            s.mismatch=true;assert(base.LobbyGoBack(menu,0)=="native");s.mismatch=nil
            CoD.perController[0].localClientChanged=false
            press(second)
            assert(consumed==2*first)
            s.nav=2;root.value="resume GAME pads=012"
            -- One A must never resume and also start a game.
            base.LaunchGame();assert(starts==first-1)
            advance(100)
            assert(base.LobbyGoBack(menu,0)=="native")
            assert(CoD.perController[0].localClientChanged)
            assert(not __pd_host_party.paused and s.phase=="zombies" and leaves==0)
            base.LaunchGame();assert(starts==first)
        end
        remove(menu,2);advance(4)
        assert(__pd_host_party.title():find("PAUSE P3",1,true))
        base.LaunchGame();advance(8)
        assert(starts==2 and leaves==0 and s.phase=="menu")
        __pd_host_party.manual(menu);advance(8)
        assert(not __pd_host_party.paused and s.phase=="zombies" and leaves==0)
        s.extra=true;remove(menu,1);assert(leaves==1 and not __pd_host_party.paused)
        s.extra=nil;s.nav=1;advance(2);remove(menu,1)
        assert(leaves==2 and not __pd_host_party.paused)
    end
    LobbyRemoveLocalClientFromLobby,LobbyAddLocalClient,OpenPCQuit=nil,nil,nil
end
-- Play a map with one secondary opted out, then restore it on the next
-- Start. Simulate a fresh frontend, including the two surplus used bits.
local function checkReturn(absent,mp)
    local phase,pairPhase = mp and "multiplayer" or "zombies",mp and "pairmp" or "pair"
    local capacity,ended = mp and 18 or 4,mp and "MP match ended" or "ZM match ended"
    local cases = mp and {"parked","repeat","dropped","inactive"}
        or {false,true,"legacy","parked","repeat","dropped","inactive"}
    for _,remote in ipairs(cases) do
        local park = type(remote)=="string"
        __pd_host_party,__pd_local_pads=nil,nil
        s=session(true,3,4,party,remote=="legacy" and "parked" or park and "both" or true)
        local models,root,started,added,removed={[1]={},[2]={}},{value=ended},0,0,0
        local used={[0]=true,true,true,false}
        local menu={menuName="Lobby",subscribeToModel=function(_,model,cb) model.cb=cb end}
        LUI.roots.UIRoot0.getFirstChild=function() return menu end
        Enum.LobbyModule.LOBBY_MODULE_CLIENT=1
        Enum.LUIButton,Enum.LUIButtonFlags={LUI_KEY_XBA_PSCROSS=9},{FLAG_DOWN=1}
        LobbyData={GetLobbyNav=function() return mp and 1 or 2 end,UITargets={UI_ZMLOBBYLANGAME={id=2},UI_MPLOBBYLANGAME={id=1}}}
        local function rows(kind,module)
            local list={}
            if kind==1 and s.extra then list[1]={isLocal=false} end
            for i=0,2 do
                if i~=s.out or (park and kind==0) then
                    list[#list+1]={isLocal=true,localController=i,xuid=10+i}
                end
            end
            if module==1 and s.mismatch then list[#list].localController=0 end
            if module==1 and kind==1 and s.transient then
                list[3]={isLocal=true,localController=absent,xuid=10+absent}
            end
            if module==1 and kind==0 and s.lag then
                for i,row in ipairs(list) do
                    if row.localController==absent then table.remove(list,i);break end
                end
            end
            return list
        end
        local base={LobbyGoBack=function() end,LaunchGame=function(...)
            assert(select("#",...)==3 and select(3,...)=="start")
            started=started+1
        end,RemoveLocalPlayerFromTheLobby=function(m,p)
            assert(m==menu and p==absent and not s.out)
            removed,s.out,used[p]=removed+1,p,false
        end}
        CoD={LobbyBase=base,perController={[0]={}},BitUtility={IsBitwiseAndNonZero=function(v,f) return v==f end},
            LobbyUtility={GetClientList=function() return rows(1) end}}
        Engine.GetModelForController=function(c) return c end
        Engine.CreateModel=function(c) return models[c] end
        Engine.GetModelValue=function(m) return m.value end
        Engine.GetGlobalModel=function() return root end
        Engine.GetModel=function(parent,key) if parent==root and key=="lobbyRoot.pdTrio" then return root end end
        Engine.SetModelValue=function(m,v) m.value=v;m.cb(m) end
        Engine.GetUsedControllerCount=function()
            local n=0
            for i=0,3 do if used[i] then n=n+1 end end
            return n
        end
        Engine.IsControllerBeingUsed=function(i) return used[i] end
        Engine.LobbyGetSessionClients=function(m,t) return {sessionClients=rows(t,m)} end
        local countClients=function(t) return #rows(t) end
        Engine.GetLobbyClientCount=countClients
        Engine.GetLobbyMaxClients=function() return s.cap or capacity end
        Engine.LobbyVM_CallFunc=function(op)
            assert(op=="PDPairLimit" and countClients(1)==2 and countClients(0)==2)
            s.cap=2
        end
        Engine.LobbyJoinCount=function() return s.incoming and 1 or 0 end
        Engine.SetLocalClientToInactive=function(p)
            assert(p==3 or p==s.out)
            used[p]=false
        end
        LobbyRemoveLocalClientFromLobby=base.RemoveLocalPlayerFromTheLobby
        LobbyAddLocalClient=function(m,p)
            assert(m==menu and p==absent and not used[p] and Engine.GetLobbyClientCount(1)==2)
            if s.refuse then error("native add refused") end
            added,s.out,used[p]=added+1,nil,true
        end
        local commands=0
        if park then
            Engine.LobbyVM_CallFunc=function(action)
                if action=="PDPairLimit" then
                    assert(s.out==absent and #rows(1)==2 and #rows(0)==3)
                    s.cap=2
                    return
                end
                commands=commands+1
                if action==(absent==1 and "PDGameOnlyP2" or "PDGameOnly") then s.out=absent
                elseif action=="PDRestoreGame" then root.value="restore GAME done" end
            end
        end
        s.init();advance(7)
        if remote=="parked" then
            -- A can arrive before both GAME copies reflect B. Consume
            -- it once, with no automatic Start and no change to PRIVATE.
            base.RemoveLocalPlayerFromTheLobby(menu,absent)
            local m=models[absent]
            m.value=1;m.cb(m)
            assert(m.value==0 and commands==1 and started==0)
            base.LaunchGame(menu,nil,"start");advance(6)
            assert(commands==2 and started==0 and s.out==absent)
            s.out=nil;advance(12)
            assert(s.phase==phase and not __pd_host_party.paused)
            assert(removed==0 and added==0 and not s.cap)
            commands=0
        end
        base.RemoveLocalPlayerFromTheLobby(menu,absent);advance(1)
        local expectedTitle = remote=="legacy" and absent==1 and "PAUSE P2" or "2+1"
        assert(__pd_host_party.title():find(expectedTitle,1,true) and removed==0)
        if park then
            if remote~="legacy" then
                advance(6)
                assert(commands==1 and started==0 and s.out==absent and s.phase=="parked")
                assert(#rows(1)==2 and #rows(0)==3 and used[3-absent] and not s.cap)
                -- Another B must not evict the leader or start an empty team.
                local other=3-absent
                base.RemoveLocalPlayerFromTheLobby(menu,other)
                advance(8)
                base.LaunchGame(menu,nil,"start")
                assert(commands==1 and started==0 and s.out==absent and not s.cap)
                local m=models[other]
                m.value=1;m.cb(m);advance(4)
                assert(not __pd_host_party.paused[other] and __pd_host_party.paused[absent])
            end
            base.LaunchGame(menu,nil,"start");advance(14)
            if absent==1 and remote=="legacy" then
                assert(commands==0 and started==0)
            else
                assert(commands==1 and started==1 and used[absent] and removed==0 and s.cap==2)
                assert(s.phase==pairPhase and #rows(1)==2 and #rows(0)==3)
                s.map=mp and "mp_kung_fu" or "zm_temple";s.init()
                __pd_host_party,__pd_local_pads=nil,nil
                root.value=ended
                s.map,s.mismatch,used[3],s.cap="core_frontend",true,true,capacity
                CoD.LobbyBase={RemoveLocalPlayerFromTheLobby=LobbyRemoveLocalClientFromLobby,
                    LobbyGoBack=function() end,LaunchGame=function() started=started+1 end}
                s.init();advance(14)
                assert(used[3] and not __pd_host_party.parkReturn)
                s.mismatch,s.cap=nil,2;advance(15)
                assert(not used[3] and used[absent] and not __pd_host_party.parkReturn)
                if remote=="inactive" then used[absent]=false end
                s.cap=capacity;advance(8)
                assert(not used[3] and __pd_host_party.parkReturn and s.phase=="parked")
                if remote=="inactive" then
                    assert(not used[absent] and __pd_host_party.title():find("P"..(absent+1).." INDISPONIBLE",1,true))
                    local m=models[absent];m.value=1;m.cb(m)
                    assert(m.value==0 and commands==1 and not used[absent])
                    s.mismatch=true;CoD.LobbyBase.LaunchGame();advance(12)
                    assert(started==1 and commands==1 and s.cap==capacity)
                    s.mismatch=nil
                    CoD.LobbyBase.LaunchGame();advance(15)
                    assert(started==2 and commands==1 and s.cap==2 and s.phase==pairPhase)
                    assert(removed==0 and added==0 and not used[absent])
                elseif remote=="dropped" then
                    local m=models[absent]
                    m.value=1;m.cb(m)
                    advance(10)
                    assert(__pd_host_party.title()=="P"..(absent+1).." EN ATTENTE")
                    root.value="restore GAME dropped"
                    advance(5)
                    CoD.LobbyBase.LaunchGame()
                    assert(not __pd_host_party.probeSent and started==1)
                    s.mismatch=true;advance(8)
                    s.mismatch=nil;advance(5)
                    CoD.LobbyBase.LaunchGame()
                    assert(not __pd_host_party.probeSent)
                    advance(2)
                    assert(commands==3 and started==1 and s.cap==capacity)
                    root.value="restore GAME dropped"
                    advance(10)
                    assert(__pd_host_party.title():find("P"..(absent+1).." INDISPONIBLE",1,true))
                    m.value=0;m.cb(m);m.value=1;m.cb(m)
                    assert(commands==3 and started==1 and s.cap==capacity)
                    s.incoming=true;CoD.LobbyBase.LaunchGame()
                    assert(not __pd_host_party.probeSent)
                    s.incoming=nil
                    CoD.LobbyBase.LaunchGame();CoD.LobbyBase.LaunchGame();advance(15)
                    assert(started==2 and commands==3 and s.cap==2 and s.phase==pairPhase)
                    assert(removed==0 and added==0 and used[absent])
                elseif remote=="repeat" then
                    s.mismatch=true;CoD.LobbyBase.LaunchGame();advance(15)
                    assert(started==1 and commands==1 and s.cap==capacity)
                    s.mismatch=nil
                    CoD.LobbyBase.LaunchGame();CoD.LobbyBase.LaunchGame();advance(15)
                    assert(started==2 and commands==1 and s.cap==2 and s.phase==pairPhase)
                    assert(removed==0 and added==0 and used[absent])
                else
                    local m=models[absent]
                    m.value=1;m.cb(m)
                    s.transient=true;advance(1);s.transient=nil
                    assert(__pd_host_party.parkReturn and s.phase~=phase)
                    s.out=nil;advance(1);s.out=absent
                    assert(__pd_host_party.parkReturn and s.phase~=phase)
                    -- A queue completion is not a new GAME row. Keep waiting
                    -- through the normal timeout and ignore a second Start.
                    advance(105)
                    CoD.LobbyBase.LaunchGame()
                    assert(commands==2 and #rows(1)==2 and started==1 and __pd_host_party.paused[absent])
                    s.out=nil
                    advance(12)
                    assert(commands==2 and #rows(1)==3 and #rows(0)==3 and s.phase==phase)
                    assert(added==0 and removed==0)
                end
            end
        else
            base.LaunchGame(menu,nil,"start");advance(8)
            assert(removed==1 and started==1 and s.phase==pairPhase)
            s.map=mp and "mp_kung_fu" or "zm_temple";s.init()
            s.playing=true;s.init();advance(5)
            assert(s.phase=="pairlive")
            used[absent],s.out=true,nil
            advance(2);assert(s.phase=="live")
            s.out=absent
            s.map,s.playing,s.extra,s.mismatch="core_frontend",false,remote,true
            used[3],used[absent]=true,true
            __pd_host_party,__pd_local_pads=nil,nil
            -- New LUI objects like those created on a map change.
            CoD.LobbyBase={RemoveLocalPlayerFromTheLobby=LobbyRemoveLocalClientFromLobby,
                LobbyGoBack=function() end,LaunchGame=function() started=started+1 end}
            base=CoD.LobbyBase
            s.init();advance(9)
            base.LaunchGame()
            assert(started==1)
            assert(used[3] and not __pd_host_party.duo)
            s.mismatch,s.incoming=nil,true;advance(6)
            assert(used[3])
            s.incoming=nil;advance(12)
            assert(not used[3] and used[absent] and __pd_host_party.duo==absent)
            local function press()
                local m=models[absent]
                m.value=1;m.cb(m)
                m.value=0;m.cb(m)
            end
            press();base.LaunchGame();advance(110)
            assert(started==1 and added==0 and __pd_host_party.title():find("3+1",1,true))
            base.RemoveLocalPlayerFromTheLobby(menu,absent);advance(9)
            assert(__pd_host_party.paused[absent] and removed==1)
            press();advance(5)
            s.mismatch=true;base.LaunchGame();advance(2)
            assert(added==0 and started==1 and used[absent])
            s.mismatch=nil
            if remote then
                base.LaunchGame();advance(18)
                assert(used[absent] and started==1 and added==0)
                assert(Engine.GetLobbyClientCount==countClients)
                s.extra=false;advance(7)
                s.refuse=true;base.LaunchGame();advance(18)
                assert(Engine.GetLobbyClientCount==countClients and started==1 and added==0)
                assert(__pd_host_party.paused[absent])
                s.refuse=nil;press();advance(5)
            end
            -- Real return from a pair: HOST has all three immediately, but
            -- CLIENT PRIVATE can remain at L0L1 until both secondaries expire.
            base.LaunchGame();advance(6)
            assert(added==0 and started==1)
            s.lag=true;advance(1)
            assert(added==1 and started==1)
            if remote then
                -- A persistent split between HOST and CLIENT must not be
                -- considered a success, even on a second explicit Start.
                advance(100);base.LaunchGame();advance(6)
                assert(added==1 and started==1 and removed==1)
                assert(s.phase=="partial")
                assert(Engine.GetLobbyClientCount==countClients)
            else
                s.lag=false;advance(3)
                assert(added==1 and started==2 and removed==1 and Engine.GetLobbyClientCount==countClients)
                -- The five-sample menu observation starts only after CP agrees.
                assert(s.phase=="menu")
                advance(4)
                assert(s.phase==phase)
                -- A controller can report used even after its lobby row is lost.
                s.out=absent
                base.LaunchGame()
                assert(started==2)
            end
        end
        LobbyRemoveLocalClientFromLobby,LobbyAddLocalClient=nil,nil
    end
end
for _,absent in ipairs({1,2}) do
    checkReturn(absent,false)
    checkReturn(absent,true)
end
-- Two B requests can reach LobbyBase before the first removal is
-- visible in PRIVATE. J1's own back action must use the stock prompt.
for _,nav in ipairs({1,2}) do
    for _,first in ipairs({1,2}) do
        __pd_local_pads,__pd_host_party=nil,nil
        s=session(true,3,4,party)
        local used,actions,menu={[0]=true,true,true},{},{menuName="Lobby"}
        local detached={getParent=function() return nil end}
        LUI.roots.UIRoot0.getFirstChild=function() return menu end
        local function rows()
            local result={}
            for i=0,2 do
                if used[i] then result[#result+1]={isLocal=true,localController=i} end
            end
            if s.extra then result[#result+1]={isLocal=false} end
            return result
        end
        local base={
            RemoveLocalPlayerFromTheLobby=function(m,p)
                assert(m==menu and p~=0 and used[p])
                actions[#actions+1]=p
            end,
            LobbyGoBack=function(m,p) assert(m==menu and p==0);actions[#actions+1]=0 end}
        CoD={LobbyBase=base,LobbyUtility={GetClientList=rows}}
        LobbyData={GetLobbyNav=function() return s.nav end,
            UITargets={UI_MPLOBBYLANGAME={id=1},UI_ZMLOBBYLANGAME={id=2},UI_MODESELECT={id=5}}}
        Engine.GetUsedControllerCount=function() return #rows()-(s.extra and 1 or 0) end
        Engine.IsControllerBeingUsed=function(i) return used[i] or false end
        Engine.GetLobbyClientCount=function(t)
            if t==0 then return s.private or Engine.GetUsedControllerCount() end
            return #rows()
        end
        Engine.LobbyGetSessionClients=function() return {sessionClients=rows()} end
        s.nav=nav
        s.init();advance(5)
        local remove,back=base.RemoveLocalPlayerFromTheLobby,base.LobbyGoBack
        s.map="zm_temple";s.init()
        s.map="core_frontend";s.init();advance(5)
        assert(remove==base.RemoveLocalPlayerFromTheLobby and back==base.LobbyGoBack)
        local second=3-first
        remove(detached,first);remove(menu,second);remove(menu,first);remove(detached,second)
        back(menu,0);back(menu,0)
        advance(2)
        assert(#actions==1 and actions[1]==first)
        used[first],s.private=false,3
        advance(3);assert(#actions==1)
        s.private,s.busy=nil,true
        advance(3);assert(#actions==1)
        s.busy=false;advance(2)
        assert(#actions==2 and actions[2]==second)
        used[second]=false
        advance(5)
        assert(#actions==3 and actions[3]==0 and used[0])
        -- No delayed departure after navigation, timeout, or a roster change.
        for _,why in ipairs({"navigation","timeout","remote","rejoin"}) do
            used[1],used[2],s.nav,s.extra,actions=true,true,nav,false,{}
            remove(menu,1);remove(menu,2);back(menu,0)
            if why=="navigation" then s.nav=5
            elseif why=="timeout" then s.busy=true
            elseif why=="remote" then s.extra=true end
            used[1]=false
            if why=="rejoin" then advance(1);used[1]=true end
            advance(16)
            s.nav,s.extra,s.busy=nav,false,false
            advance(5)
            assert(#actions==1 and actions[1]==1 and not __pd_host_party.leave)
        end
    end
end
-- The native leave path can remove both rows before either pad turns
-- inactive. Reproduce 1110 -> L0 -> 1100, including an early A press.
for _,nav in ipairs({1,2}) do
    __pd_host_party,__pd_local_pads=nil,nil
    s=session(true,3,4,party)
    local models,removed,added={},{},{}
    local present,used={[0]=true,true,true},{[0]=true,true,true}
    local menu={menuName="Lobby",subscribeToModel=function(_,model,callback)
        table.insert(model,callback)
    end}
    LUI.roots.UIRoot0.getFirstChild=function() return menu end
    local function rows()
        local list={}
        for i=0,2 do if present[i] then list[#list+1]={isLocal=true,localController=i} end end
        return list
    end
    for i=0,2 do models[i]={["ButtonBits.8"]={},["ButtonBits.9"]={}} end
    Enum.LUIButton,Enum.LUIButtonFlags={LUI_KEY_XBA_PSCROSS=9,LUI_KEY_XBB_PSCIRCLE=8},{FLAG_DOWN=1}
    CoD={BitUtility={IsBitwiseAndNonZero=function(v,f) return v==f end},LobbyUtility={GetClientList=rows}}
    Engine.GetModelForController=function(p) return p end
    Engine.GetModel=function(p,k) return models[p][k] end
    Engine.CreateModel=Engine.GetModel
    Engine.GetModelValue=function(m) return m.value end
    Engine.GamepadsConnectedPort=function(p) return p end
    Engine.GetUsedControllerCount=function() return 1+(used[1] and 1 or 0)+(used[2] and 1 or 0) end
    Engine.IsControllerBeingUsed=function(p) return used[p] or false end
    Engine.LobbyJoinCount=function() return s.joining and 1 or 0 end
    Engine.GetLobbyClientCount=function() return #rows() end
    Engine.LobbyGetSessionClients=function(module,t)
        local list=rows()
        if t==0 and s.wrong then list[1].localController=1 end
        if t==0 and module==1 and s.staleCP then list[#list+1]={isLocal=true,localController=1} end
        return {sessionClients=list}
    end
    LobbyRemoveLocalClientFromLobby=function(m,p)
        assert(m==menu and p>0 and used[p] and not present[p] and not s.busy and not s.wrong)
        removed[#removed+1]=p
        used[p]=false
    end
    LobbyAddLocalClient=function(m,p)
        assert(m==menu and not used[p] and not present[p])
        added[#added+1]=p
        used[p],present[p]=true,true
    end
    local function press(pad,key)
        local model=models[pad]["ButtonBits."..key]
        for _,value in ipairs({1,0}) do
            model.value=value
            for _,cb in ipairs(model) do cb(model) end
        end
    end
    s.nav=nav
    s.init();advance(7)
    lines={};print=function(line) lines[#lines+1]=line end
    local old=models[2]["ButtonBits.8"]
    models[2]["ButtonBits.8"]=nil;advance(2)
    models[2]["ButtonBits.8"]=old;advance(2)
    assert(#old==1)
    press(2,8);present[2]=false;advance(1)
    press(1,8);present[1]=false
    s.busy=true;advance(8);s.busy=false
    s.joining=true;advance(8);s.joining=false
    s.wrong=true;advance(8);s.wrong=false
    if nav==2 then
        Enum.LobbyModule.LOBBY_MODULE_CLIENT=1
        s.staleCP=true;advance(100)
        assert(#removed==0 and not __pd_host_party.stalePad(1))
        s.staleCP=false
    end
    advance(3);assert(#removed==0)
    used[2]=false
    press(1,9);advance(15)
    print=output
    local trace=table.concat(lines,"\n")
    assert(trace:find("pad2=A%-") and trace:find("pad2=AB"))
    assert(trace:find("pad=2 port=2 B down") and trace:find("pad=1 port=1 A up"))
    assert(trace:find("A waiting for released pad=1") and trace:find("release stale local pad=1"))
    assert(#removed==1 and removed[1]==1 and #added==1 and added[1]==1 and used[0] and not used[2])
    -- No automatic re-add of J3 and no automatic eviction of an incoming pad.
    used[2]=true;advance(14);assert(#removed==1 and #added==1)
    used[2]=false;press(2,9);advance(12)
    assert(#added==2 and added[2]==2 and #rows()==3)
    -- The mod can lose pad 2's row while B is blocked on pad 1.
    -- Return with PRIVATE still alive and never retry via the mod.
    local cleared=0
    CoD.LobbyBase={LobbyGoBack=function() end,RemoveLocalPlayerFromTheLobby=function(m,p)
        assert(m==menu and p==2 and #rows()==2 and used[2] and not menu.m_inputDisabled)
        used[p]=false
        cleared=cleared+1
    end}
    Engine.IsLobbyActive=function(t) return t==0 or s.nav~=5 end
    advance(3)
    menu.m_inputDisabled=true
    press(1,8);present[2]=false;advance(10)
    assert(cleared==0 and used[2])
    s.nav=5;advance(10)
    assert(cleared==0 and used[2])
    menu.m_inputDisabled=false
    if nav==2 then press(2,9) end
    advance(15)
    assert(cleared==1 and #removed==1 and used[0] and used[1])
    if nav==1 then
        assert(not used[2])
        s.nav=nav;advance(4);press(2,9);advance(14)
    end
    assert(#added==3 and #rows()==3 and cleared==1)
    LobbyAddLocalClient,LobbyRemoveLocalClientFromLobby=nil,nil
end
-- Repeated ZM markers in a single frontend VM must reach the watcher,
-- even if HKS never executes a previously loaded module again.
for _,opaque in ipairs({false,true}) do
    __pd_host_party=nil
    s=session(true,3,4)
    s.nav=2
    local cache,reads,commands={},0,0
    local marker="pd_phase_zombies"
    local function read(name)
        if name:find(marker,1,true) then reads=reads+1 end
        rawset(_G,"__pd_phase_read",true)
    end
    require=function(name)
        if not (opaque and cache[name]) then
            read(name)
            cache[name]=true
        end
    end
    Engine.ExecNow=function() commands=commands+1 end
    Engine.LobbyGetSessionClients=function()
        local list={}
        for i=1,s.members do list[i]={isLocal=true,localController=i-1} end
        return {sessionClients=list}
    end
    advance(6)
    for i=1,10 do
        s.members=2;advance(2)
        s.members=3;advance(6)
        if opaque then assert(cache[marker.."_"..i]) end
    end
    assert(reads==11 and commands==0)
end
-- Capture the mode at load time without exposing arbitrary dvar strings.
s=session(true,2,4)
lines={}
print = function(line) lines[#lines+1] = line end
Engine.DvarString=function(_,key)
    if key=="ui_gametype" then return "zclassic" end
    if key=="g_gametype" then return "frontend" end
    return "private value"
end
s.map="zm_temple"
s.init()
assert(s.phase=="loading" and lines[2]=="PD-BO3 loading map=zm_temple ui=zclassic game=frontend server=?")
s.init()
s.playing=true
s.tick()
assert(s.phase=="live")
print=output

-- A controller and a lobby slot are different indices. Trace a gap without
-- disclosing an XUID, repeating indefinitely or advancing a stalled load.
do
    local events={}
    print=function(line) events[#events+1]=line end
    local trial=session(true,3,4,nil,"parked")
    Enum.LobbyModule.LOBBY_MODULE_CLIENT=1
    Engine.LobbyGetSessionClients=function(module)
        return {sessionClients={{isLocal=true,localController=0,isHost=true,xuid="hidden0"},
            {isLocal=true,localController=2,xuid="hidden2"}}}
    end
    Engine.GetLobbyClientNumByXUID=function(module,kind,id)
        if id=="hidden0" then return 0 end
        return module==2 and 3 or -1
    end
    Engine.GetLocalClientNum=function(pad) return pad end
    Engine.GetClientNum=function() return -1 end
    trial.map="zm_temple";trial.init();trial.init();trial.playing=true
    for i=1,130 do trial.tick() end
    local seen=0
    for _,line in ipairs(events) do
        assert(not line:find("hidden"))
        if line:find("PD-BO3 seats tick",1,true) then
            seen=seen+1
            assert(line:find("local=0/0/-,1/1/-,2/2/- HG=0/0*,2/3 CG=0/0*,2/-",1,true))
        end
    end
    assert(seen==3 and trial.phase=="loading")
    print=output
end

-- A solo guest (3+1) can have a valid client number but still see the
-- loading menu. Observation must never reconnect, toggle UI or dismiss it.
do
    local guest=session(false,1)
    local events={}
    print=function(line) events[#events+1]=line end
    local loading={id="Loading",getNextSibling=function() end}
    local parent={getFirstChild=function() return loading end,getNextSibling=function() end}
    LUI.roots.UIRoot0.getFirstChild=function() return parent end
    Enum.UIVisibilityBit={BIT_HUD_VISIBLE=0, BIT_WEAPON_HUD_VISIBLE=1, BIT_UI_ACTIVE=26,
        BIT_SPECTATING_CLIENT=27, BIT_TEAM_SPECTATOR=42, BIT_PLAYER_DEAD=55, BIT_HIDE_FOR_FULLSCREEN_MENU=61}
    local visible={[26]=true,[61]=true}
    Engine.IsVisibilityBitSet=function(pad, which) assert(pad==0); return visible[which] or false end
    Engine.IsCinematicPlaying=function() return false end
    local timer, notify=LUI.UITimer.newElementTimer,{}
    Engine.GetModelForController=function(p) return p end
    Engine.GetModel=function(p,k) if p==0 and k=="scriptNotify" then return notify end end
    Engine.GetModelValue=function(m) return m.value end
    LUI.UITimer.newElementTimer=function(...)
        local t=timer(...)
        function t:subscribeToModel(m,fn,initial)
            assert(m==notify and initial==false)
            m.callback=fn
        end
        return t
    end
    __boiiiLoadingCancelUiActive={[0]=true}
    guest.map="zm_temple";guest.init();guest.init()
    guest.playing=true;guest.tick()
    assert(guest.phase=="live" and events[#events]:find("loading=1 cancelUI=1 movie=0 hud=0"))
    assert(events[#events]:find("spawnSeen=0"))
    local markers=#guest.samples
    for i=1,12 do guest.tick() end
    assert(events[#events]:find("loading=1") and #guest.samples==markers)
    loading=nil;__boiiiLoadingCancelUiActive={}
    visible={[0]=true,[27]=true,[42]=true}
    for i=1,10 do guest.tick() end
    assert(events[#events]:find("loading=0") and events[#events]:find("spectating=1 spectatorTeam=1"))
    notify.value="player_spawned";notify.callback(notify)
    notify.value="prematch_timer_ended";notify.callback(notify)
    visible={[0]=true,[1]=true}
    for i=1,22 do guest.tick() end
    local done=#events
    assert(events[done]:find("hud=1 weapon=1") and events[done]:find("spectating=0"))
    assert(events[done]:find("spawnSeen=1 startSeen=1"))
    for i=1,124 do guest.tick() end
    assert(#events==done and #guest.samples==markers)
    -- If the overlay never goes away, the timer is still bounded.
    guest.map="core_frontend";guest.init()
    guest.map="zm_temple";guest.init();visible={};guest.init()
    local initial=#events
    for i=1,180 do guest.tick() end
    assert(#events==initial+6 and events[#events]:find("tick=120"))
    guest.map="core_frontend";guest.init()
    guest.map="mp_test";guest.init();guest.init()
    guest.map="core_frontend";guest.init()
    local count=#events
    for i=1,22 do guest.tick() end
    assert(#events==count)
    __boiiiLoadingCancelUiActive=nil
    print=output
end
-- A solo MP guest on the spectator team may request auto-assign once
-- before first spawn, without choosing a class or changing an active player.
for _,case in ipairs({"solo","playing","menu","dead","spawn","zombies","other","stock","two","one","leader","story"}) do
    local small=case=="one" or case=="leader" or case=="story"
    local guest=session(case=="leader",case=="two" and 2 or 1,small and 2 or 4,nil,not small and case~="stock")
    local requests,notify=0,{}
    LUI.roots.UIRoot0.getFirstChild=function() end
    Enum.UIVisibilityBit={BIT_HUD_VISIBLE=0, BIT_WEAPON_HUD_VISIBLE=1, BIT_UI_ACTIVE=26,
        BIT_SPECTATING_CLIENT=27, BIT_TEAM_SPECTATOR=42, BIT_PLAYER_DEAD=55, BIT_HIDE_FOR_FULLSCREEN_MENU=61}
    local bits={[0]=true,[1]=true,[27]=true,[42]=case~="playing",[26]=case=="menu",[55]=case=="dead"}
    Engine.IsVisibilityBitSet=function(_,key) return bits[key] or false end
    Engine.IsCinematicPlaying=function() return false end
    Engine.GetModelForController=function(p) return p end
    Engine.GetModel=function() return notify end
    Engine.GetModelValue=function() return "player_spawned" end
    local timer=LUI.UITimer.newElementTimer
    LUI.UITimer.newElementTimer=function(...)
        local t=timer(...)
        function t:subscribeToModel(m,fn) m.callback=fn end
        return t
    end
    Engine.DvarString=function() return case=="other" and "dm" or "tdm" end
    Engine.SendMenuResponse=function(p,menu,key)
        assert(p==0 and menu=="ChangeTeam" and key=="autoassign")
        requests=requests+1
    end
    guest.map=case=="zombies" and "zm_temple" or case=="story" and "cp_mi_eth_prologue" or "mp_sector"
    guest.init();guest.init();guest.playing=true;guest.tick()
    if case=="spawn" then notify.callback(notify) end
    for i=1,125 do guest.tick() end
    assert(requests==((case=="solo" or case=="one") and 1 or 0),case)
end
print("BO3: menus, intact group, loading, first snapshot, incomplete pads, HUD and replay passed.")
