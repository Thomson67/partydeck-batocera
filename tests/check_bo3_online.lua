-- Exercise the mounted BOIII script on the same lobby APIs as local sessions.
local file = assert(io.open("plugins/BO3/partydeck_online.lua", "r"))
local code = file:read("*a")
file:close()
local marker, timer, nav, network, player, current, busy, keyboard
local commands, calls, dvars = {}, {}, {}
local function mount(action, id, voice, route, mode)
    local dest = action == "friend" and "18446744073709486079" or "93.184.216.34:27017"
    local header = string.format('local action, endpoint, launch = %q, %q, %q\n', action, dest, id)
    local social = 'local socialId = "FFFFFFFFFFFEFFFF"\n'
    if action == "owner" then social = 'local ownerKey = "Ab12"\nendpoint = "127.0.0.1:27018"\n' end
    if route then
        social = social .. string.format("local publicParty = %q\nlocal publicMode = %q\n",
            route, mode or "other")
    end
    return assert(loadstring(header .. social .. "local nativeVoice = " .. tostring(voice) .. "\n" .. code))()
end
local menu = {m_eventHandlers={}}
function menu:registerEventHandler(key, handler) self.m_eventHandlers[key] = handler end
local root = {Lobby = menu}
function root:addElement(element) timer = element end
LUI = {roots={UIRootFull=root}, UITimer={newElementTimer=function(ms, once, tick)
    assert(ms == 500 and not once)
    return {tick=tick,close=function(self) self.closed=true end}
end}}
function ShowKeyboard(widget, target, seat, kind)
    assert(widget == menu and target == menu and seat == 2 and kind == "KEYBOARD_TYPE_SERVER_PASSWORD")
    keyboard = true
end
CoD = {LobbyBase={ShouldBeginLAN=function() return true end}}
Enum = {LobbyNetworkMode={LOBBY_NETWORKMODE_LIVE=5}, KeyboardType={KEYBOARD_TYPE_SERVER_PASSWORD=3}}
LuaUtils = {LobbyProcessQueueEmpty=function() return not busy end}
LobbyData = {GetLobbyNav=function() return nav end, UITargets={
    UI_MODESELECT={id=4}, UI_MPLOBBYMAIN={name="multiplayer"},
    UI_CPLOBBYONLINE={name="campaign"}, UI_ZMLOBBYONLINE={name="zombies"}}}
Engine = {
    GetCurrentMap=function() return current end,
    GetPrimaryController=function() return player end,
    GetLobbyNetworkMode=function() return network end,
    DvarString=function(_,key) return dvars[key] end,
    SetDvar=function(key, value) dvars[key] = value end,
    GetGlobalModel=function() return {} end,
    GetModel=function() return marker end,
    CreateModel=function() marker = {}; return marker end,
    GetModelValue=function(m) return m.value end,
    SetModelValue=function(m,v) m.value=v end,
    Exec=function(seat, cmd) assert(seat == 2); table.insert(commands, cmd) end,
    LobbyVM_CallFunc=function(what, args)
        assert(what == "GoForward" and args.controller == 2 and args.withParty and not args.disbandParty)
        table.insert(calls, args.navToMenu)
    end
}
local function step(n)
    for i = 1, n do if timer and not timer.closed then timer.tick() end end
end
local function start(action, id, voice, route, mode)
    timer, keyboard = nil, false
    __partydeck_online = nil
    mount(action, id, voice, route, mode)
    assert(timer and not timer.closed)
end
current = "core_frontend"
start("connect", "first")
step(3)
nav, network, player = 4, 1, 2
step(4)
network, player = 5, -1
step(3)
player, busy = 2, true
step(3)
assert(#commands == 0 and not CoD.LobbyBase.ShouldBeginLAN())
busy = false
step(8)
assert(timer.closed and #commands == 1 and commands[1] == "connect 93.184.216.34:27017")
timer, __partydeck_online = nil, nil
mount("connect","first")
assert(not timer)
dvars = {}
mount("connect","first")
assert(not timer)
start("locked","second")
step(5)
assert(timer.closed and keyboard and #commands == 1)
local function reply(text)
    menu.m_eventHandlers.ui_keyboard_input(menu, {type=3, input=text})
end
reply("example")
reply("again")
assert(#commands == 2 and dvars.password == "example" and commands[2] == commands[1])
start("locked","cancel")
step(3)
reply("")
assert(#commands == 2)
start("locked","manual")
step(3)
nav = 81
reply("another")
assert(#commands == 2 and dvars.password == "example")
nav = 4
for action, target in pairs({mp="multiplayer",zm="zombies",cp="campaign"}) do
    start(action,action)
    step(5)
    assert(timer.closed and calls[#calls] == target)
end
start("quick","quick")
step(5)
assert(commands[3] == "quickmatch any 0")
start("menu","menu")
step(4)
assert(timer.closed and #commands == 3 and #calls == 3)
assert(dvars.cl_voice == nil)
Engine.DvarBool = function(seat, key) assert(seat == 2); return dvars[key] == 1 end
dvars.snd_voicechat_open_mic = 1
start("menu","enable",1)
step(4)
assert(dvars.cl_voice == 1)
start("menu","follow")
step(4)
assert(dvars.cl_voice == 1)
start("menu","disable",0)
step(4)
assert(dvars.cl_voice == 0 and dvars.snd_voicechat_open_mic == 1)
print("BOIII Online · native chat on/off and existing push-to-talk preference OK")
start("connect","timeout")
network = 0
step(250)
assert(timer.closed and #commands == 3)
start("connect","transition")
network = 5
step(1)
current = "zm_temple"
step(3)
assert(timer.closed and #commands == 3)
print("BOIII Online · readiness, controller, one-shot join, password, cancellation and all menu actions OK")

local opened = 0
current = "core_frontend"
Enum.LobbyType = {LOBBY_TYPE_PRIVATE=1,LOBBY_TYPE_GAME=2}
local active, leader, members, joining = 2,true,1,0
Engine.IsLobbyActive = function(kind) return kind == active or kind == 1 end
Engine.IsLobbyHost = function(kind) return kind == active and leader end
Engine.GetLobbyClientCount = function() return members end
Engine.LobbyJoinCount = function() return joining end
Engine.DvarBool = function(_, key) return dvars[key] == 1 end
Engine.ExecNow = function(seat, cmd)
    assert(seat == 2 and cmd == "friends_open" and dvars.friends_open ~= 1)
    opened = opened + 1
    dvars.friends_open = 1
end
local menus = LobbyData.UITargets
menus.UI_MPLOBBYMAIN.id, menus.UI_CPLOBBYONLINE.id, menus.UI_ZMLOBBYONLINE.id = 10, 11, 12
menus.UI_DOALOBBYONLINE = {id=13}
for i, mode in ipairs({"mp","cp","zm","menu"}) do
    nav, dvars.friends_open = 4, 0
    start("host-"..mode, "host"..i)
    step(4)
    assert(not timer.closed and opened == i-1)
    nav, busy = 9+i, true
    step(4)
    assert(opened == i-1)
    busy = false
    step(4)
    assert(timer.closed and opened == i)
end
nav = 4
start("host-cp", "already-open")
step(3)
nav = 11
step(3)
assert(timer.closed and opened == 4)
-- The game can skip UI_MODESELECT entirely. The script must wait until
-- the real campaign lobby, including its leader, is ready.
nav, dvars.friends_open, leader = menus.UI_CPLOBBYONLINE, 0, false
local frozenCalls = #calls
start("host-cp", "direct-cp")
step(6)
assert(not timer.closed and opened == 4)
leader, members = true, 0
step(6)
members, joining = 1, 1
step(6)
assert(opened == 4)
joining = 0
step(4)
assert(timer.closed and opened == 5 and #calls == frozenCalls)
dvars.friends_open = 0
step(30)
assert(opened == 5)
local realExec = Engine.ExecNow
local attempts = 0
Engine.ExecNow = function(seat, cmd)
    attempts = attempts + 1
    if attempts > 1 then realExec(seat, cmd) end
end
nav = 11
start("host-cp", "rejected-early-toggle")
step(10)
assert(not timer.closed and attempts == 1 and opened == 5)
step(4)
assert(timer.closed and attempts == 2 and opened == 6)
Engine.ExecNow = realExec
local buttons = {{customId="btnFriendsParty",disabled=false}}
local builder = function() return buttons end
CoD.LobbyMenus = {AddButtonsForTarget=builder}
nav, dvars.friends_open = 70, 0
Engine.GetLobbyUIScreen = function() return 71 end
start("host-cp", "native-button")
assert(CoD.LobbyMenus.AddButtonsForTarget(2,71) == buttons)
step(5)
assert(timer.closed and opened == 7 and CoD.LobbyMenus.AddButtonsForTarget == builder)
Engine.GetLobbyUIScreen = nil
nav,dvars.friends_open,network = 11,0,1
start("host-cp", "no-lan")
step(250)
assert(timer.closed and opened == 7)
network = 5
start("cp", "unlisted-cp")
step(250)
assert(timer.closed and opened == 7 and CoD.LobbyMenus.AddButtonsForTarget == builder)
print("BOIII Online · immediate Campaign, delayed leader, native button, declined toggle, manual close and LAN OK")
local wanted,refresh,joins = "18446744073709486079",0,0
local lastToast, toastCount = nil, 0
guestText = setmetatable({}, { __index = function(_, key) return key end })
CoD.OverlayUtility = {ShowToast=function(_, title, message)
    assert(title == "PartyDeck")
    lastToast = message
    toastCount = toastCount + 1
end}
game = {
    getfriendcount=function() return 2 end,
    refreshfriends=function() refresh = refresh+1 end,
    getfriend=function(i)
        if i ~= refresh%2 then return {steam_id="9999999999",server="other"} end
        return {steam_id=wanted,server=refresh>=3 and "present" or ""}
    end,
    connecttofriend=function(id) assert(id == wanted); joins = joins+1; return true end
}
nav = 4
active = 1
start("friend","guest",1)
step(20)
assert(joins==0 and refresh==2 and dvars.cl_voice==1 and lastToast=="waiting")
step(200)
assert(timer.closed and joins==1 and refresh==3 and lastToast=="joining")
timer, __partydeck_online = nil,nil
mount("friend","guest")
assert(not timer)
refresh=0
start("friend","cancelled")
step(3)
nav = 11
step(100)
assert(timer.closed and joins==1)
nav = 4
local function cancelGuest()
    nav = 11
    step(6)
    assert(timer.closed and CoD.LobbyMenus.AddButtonsForTarget==builder)
    nav = 4
end
game.getfriendcount=function() return 0 end
start("friend","offline")
step(80)
assert(not timer.closed and joins==1 and lastToast=="missing")
cancelGuest()
print("BOIII Online · friends reordered, delayed presence, cancellation and missing host OK")

-- The native Social menu addresses the host by exact 64-bit hex text.
-- No indexed friends list is needed, even if it is still rebuilding.
local online, correct, accepted, status = false,true,true,0
local social = {
    refreshfriends=function() refresh = refresh+1 end,
    getsocialplayer=function(id)
        assert(id=="FFFFFFFFFFFEFFFF")
        return {friend=true,status=status,steam_id=correct and wanted or "9999999999",server=online and "present" or ""}
    end,
    connectsocialfriend=function(id)
        assert(id=="FFFFFFFFFFFEFFFF")
        joins=joins+1
        return accepted
    end
}
game = nil
start("friend","late-apis")
step(6)
assert(not timer.closed and lastToast=="waiting")
game = social
step(5)
nav = nil
step(5)
Engine.GetLobbyUIScreen=function() return 4 end
online = true
step(6)
assert(joins==2 and timer.closed and lastToast=="joining")
Engine.GetLobbyUIScreen=nil
nav = 4
start("friend","root-changed")
step(1)
local old = timer
local replacement={addElement=root.addElement}
LUI.roots.UIRootFull = replacement
CoD.LobbyMenus.AddButtonsForTarget(2,4)
assert(timer~=old and old.closed)
old.tick()
step(6)
assert(timer.closed and joins==3 and CoD.LobbyMenus.AddButtonsForTarget==builder)
LUI.roots.UIRootFull = nil
timer=nil
mount("friend","late-root")
assert(not timer)
LUI.roots.UIRootFull=root
CoD.LobbyMenus.AddButtonsForTarget(2,4)
step(6)
assert(timer.closed and joins==4)
online = false
start("friend","unavailable")
step(80)
assert(not timer.closed and joins==4 and lastToast=="offline")
local silence, requests = toastCount, refresh
step(7200) -- One hour, including the previous two-minute watchdog.
assert(not timer.closed and joins==4 and toastCount==silence)
assert(refresh > requests and refresh - requests <= 361)
status=1
step(100)
assert(not timer.closed and lastToast=="closed" and joins==4)
cancelGuest()
online, correct = true, false
start("friend","wrong-host")
step(320)
assert(not timer.closed and joins==4 and lastToast=="missing")
cancelGuest()
correct, accepted = true, false
start("friend","declined")
step(15)
assert(not timer.closed and joins==5 and lastToast=="refused")
accepted=true
step(300)
assert(timer.closed and joins==6 and lastToast=="joining")
Engine.GetXUID64=function() return wanted end
Engine.StringToXUIDDecimal=function(v) return v end
start("friend","same-identity")
step(10)
assert(timer.closed and joins==6 and lastToast=="same")
Engine.GetXUID64=nil
busy=true
start("friend","busy-menu")
step(360)
assert(not timer.closed and joins==6 and lastToast=="menu")
busy=false
step(10)
assert(timer.closed and joins==7 and lastToast=="joining")
game=nil
start("friend","no-api")
step(360)
assert(not timer.closed and joins==7 and lastToast=="social")
game={refreshfriends=function() error("temporary") end,connectsocialfriend=social.connectsocialfriend}
step(360)
assert(not timer.closed and joins==7)
game=social
step(80)
assert(timer.closed and joins==8 and lastToast=="joining")
-- A fresh launch with BOIII's guest identity can join that same host, once.
game, accepted = social, true
Engine.GetXUID64=function() return "18446744073709486078" end
start("friend","guest-alias")
step(80)
assert(timer.closed and joins==9 and lastToast=="joining")
-- An open party may only become visible well after the title/menu loads.
nav, online, status = 0, false, 1
start("friend","long-wait")
step(500)
nav=4
step(1500)
assert(not timer.closed and joins==9 and lastToast=="closed")
joining, online, status = 1, true, 2
step(30)
assert(joins==9 and not timer.closed)
joining=0
step(600)
assert(timer.closed and joins==10 and lastToast=="joining")
accepted=false
start("friend","cooldown")
step(21)
assert(joins==11 and not timer.closed)
step(40)
assert(joins==12)
step(60)
assert(joins==13)
accepted=true
step(60)
assert(timer.closed and joins==14)
-- The native menu moves before GetLobbyNav catches up. Do not join
-- another party behind the player's back.
online=false
start("friend","stale-mode-select")
step(10)
Engine.GetLobbyUIScreen=function() return 11 end
online=true
step(10)
assert(timer.closed and joins==14)
Engine.GetLobbyUIScreen=nil
online=false
start("friend","map-cancels")
step(350)
current, online = "zm_temple", true
step(5)
assert(timer.closed and joins==14)
print("BOIII Online · persistent guest search, late host, cooldown, cancellation and single handoff OK")
print("BOIII Online · native Social join, exact host, UI rebuild, identity and visible errors OK")

-- A verified public group can be joined while Social still shows it offline.
local before, address = #commands, "93.184.216.34:27017"
current, nav, active, online, joining = "core_frontend", 4, 1, false, 1
start("friend","public-route",nil,address)
step(120)
assert(#commands == before and not timer.closed)
joining=0
step(200)
assert(timer.closed and #commands == before+1 and commands[#commands]=="connect "..address)
assert(joins==14 and lastToast=="joining")
Engine.GetXUID64=function() return wanted end
start("friend","public-self",nil,address)
step(100)
assert(timer.closed and #commands==before+1 and lastToast=="same")
Engine.GetXUID64=nil
start("friend","public-cancel",nil,address)
step(1)
nav=11
step(100)
assert(timer.closed and #commands==before+1)
print("BOIII Online · single public handoff, busy lobby, self and cancellation OK")
for mode, target in pairs({cp="campaign",zm="zombies",mp="multiplayer"}) do
    local id = ({cp=11,zm=12,mp=10})[mode]
    local count, moves = #commands, #calls
    nav, active = 4, 1
    start("friend",mode.."-ready",nil,address,mode)
    step(6)
    assert(calls[#calls]==target and #calls==moves+1 and #commands==count)
    nav, active, busy = id, mode=="mp" and 1 or 2, true
    step(10)
    busy=false
    step(5)
    assert(not timer.closed and #commands==count)
    step(80)
    assert(timer.closed and #commands==count+1 and commands[#commands]=="connect "..address)
    assert(#calls==moves+1)
    nav,active=4,1
    start("friend",mode.."-change",nil,address,mode)
    step(6)
    nav=id==12 and 11 or 12
    step(30)
    assert(timer.closed and #commands==count+1)
    nav=4
    start("friend",mode.."-leave",nil,address,mode)
    step(3)
    nav=id
    step(3)
    nav=4
    step(30)
    assert(timer.closed and #commands==count+1)
end
print("BOIII Online · Campaign, Zombies, Multiplayer, stable lobby and cancelled mode changes OK")
nav, network, player, current, busy = 4, 5, 2, "core_frontend", false
local beforeOwner = #commands
start("owner", "self-hosted")
step(12)
assert(#commands == beforeOwner + 1 and commands[#commands] == "connect 127.0.0.1:27018")
assert(dvars.password == "Ab12" and dvars.live_steam_server_password == "Ab12")
print("BOIII dedicated · automatic local join OK")
local alerts, before = 0, #commands
CoD.OverlayUtility = {ShowToast=function(_, _, message)
    assert(message == "wait")
    alerts = alerts + 1
end}
startupNotice = "wait"
start("locked", "empty-zm")
step(61)
assert(alerts == 1 and not keyboard and not timer.closed and #commands == before)
step(1)
assert(keyboard and timer.closed)
reply("example")
reply("again")
assert(#commands == before+1 and commands[#commands] == commands[1])
start("connect", "empty-zm-public")
step(61)
assert(alerts == 2 and #commands == before+1)
step(4)
assert(timer.closed and #commands == before+2 and commands[#commands] == commands[1])
start("locked", "empty-zm-cancel")
step(15)
nav = 81
step(60)
assert(timer.closed and not keyboard and #commands == before+2)
nav = 4
startupNotice = nil
print("BOIII Zombies · staggered join, one password prompt and cancellation OK")

-- Returning to the frontend reloads the browser, but must never repeat
-- the consumed join, display the password prompt or reopen the lobby.
local joined, moves, requests, builds = #commands, #calls, {}, 0
local tab, raw, ready, updating, hidden = 100, 134, 0, true, false
local count = {value=0}
Enum.SteamServerRequestType = {STEAM_SERVER_REQUEST_TYPE_INTERNET=7}
Engine.SteamServerBrowser_GetCurrentServerRequestType = function() return tab end
Engine.SteamServerBrowser_RequestServers = function(id) requests[#requests+1] = id end
Engine.GetModel = function(_, key)
    if key == 'serverBrowser.serverListCount' then return count end
    return marker
end
Engine.SetModelValue = function(model, n)
    assert(model == count and n == raw)
    builds = builds + 1
    count.value = hidden and 0 or ready  -- Ezz applies its existing filters.
end
game = {
    isserverlistrefreshing=function() return updating end,
    getrawservercount=function() return raw end,
    getrawserverinfo=function(index)
        if index < ready then return {name="Test", gametype="zclassic"} end
        return {name="Test", gametype=""}
    end
}
local function browser()
    return {addElement=function(self, t) assert(not self.timer); self.timer=t end}
end
LUI.createMenu = {LobbyServerBrowserOnline=browser}
LUI.OverrideFunction_CallOriginalSecond = function(self, key, hook) self[key]=hook end
timer, __partydeck_online = nil, nil
mount("locked", "empty-zm-cancel")
local open = LUI.createMenu.LobbyServerBrowserOnline
mount("locked", "empty-zm-cancel")
assert(open ~= browser and open == LUI.createMenu.LobbyServerBrowserOnline and not timer)
local screen = open()
timer = screen.timer
step(6)
assert(builds == 0 and #requests == 0)
updating, ready = false, 134
step(50)
assert(count.value == 134 and builds == 1 and #requests == 0)
-- No additional requests for a valid list hidden by a filter.
count.value, tab, hidden = 0, 102, true
step(80)
assert(builds == 2 and #requests == 0 and count.value == 0)
raw, ready, hidden = 0, 0, false
for _, other in ipairs({1,2,3,4}) do tab = other; step(50) end
assert(#requests == 0 and builds == 2)
tab = 101
step(7)
assert(#requests == 0)
step(1)
assert(#requests == 1 and requests[1] == 101)
tab, raw = 7, 134
step(15)
assert(#requests == 1)
step(80)
assert(#requests == 2 and requests[2] == 7)
screen:close()
assert(timer.closed)
-- A newer menu must not be affected by an old timer or an unfinished query.
screen = open()
local old = timer
timer, tab, updating = screen.timer, 102, true
step(11)
assert(#requests == 2)
step(1)
assert(#requests == 3 and requests[3] == 102)
updating, ready = false, 20
for i=1,20 do old.tick() end
assert(builds == 2)
step(5)
assert(builds == 3 and count.value == 20)
current = "zm_castle"
step(1)
assert(timer.closed and not keyboard and #commands == joined and #calls == moves)
print("BOIII Ezz · late results, preserved filters, bounded retries, tab changes and menu close OK")

-- A timeout can leave the old global count behind, or the new UI can
-- subscribe after the count changed. Rebuild only the active grid.
current, tab, raw, ready = "core_frontend", 100, 134, 134
local live, prior, messages = {}, {}, {}
local datasource = {
    prepare=function(_, list) list.serverBrowserRootModel = {}; list.serverCount = 0 end,
    cleanup=function(list) list.serverBrowserRootModel = nil end
}
DataSources = {LobbyServer=datasource}
browserText = {empty='no addresses', details='no details'}
CoD.OverlayUtility = {ShowToast=function(_, _, message) table.insert(messages, message) end}
screen = open()
timer = screen.timer
datasource.prepare(0, prior)
datasource.prepare(0, live)
datasource.cleanup(prior)
count.value = raw
local readFailed = false
Engine.GetModel = function(root, key)
    if not readFailed then readFailed = true; error('model being replaced') end
    if root == live.serverBrowserRootModel and key == 'serverListCount' then return count end
end
Engine.SetModelValue = function(model, n)
    assert(model == count and n ~= model.value)
    builds = builds + 1
    live.serverCount, model.value = ready, ready
end
step(30)
assert(live.serverCount == 134 and builds == 4 and #requests == 3 and not timer.closed)
-- The original model and its subscribers are not changed on a healthy list.
step(60)
assert(builds == 4 and #requests == 3)
datasource.cleanup(live)
assert(not datasource.partydeckActive)
screen:close()
for i, entries in ipairs({0, 134}) do
    screen = open()
    timer = screen.timer
    datasource.prepare(0, live)
    count.value, raw, ready = 0, entries, 0
    step(170)
    assert(#requests == 3 + 2*i and #messages == i)
    assert(messages[i] == (entries == 0 and 'no addresses' or 'no details'))
    -- A manual search or late response can complete long after automatic retries.
    raw, ready = 134, 115
    step(26)
    assert(live.serverCount == 115 and builds == 4+i and #requests == 3 + 2*i)
    datasource.cleanup(live)
    screen:close()
end
assert(timer.closed and not keyboard and #commands == joined and #calls == moves)
print("BOIII Ezz · stale count, transient model error, late recovery and single notice OK")

-- A new search with the same number of replies can now match the map
-- filter. Neither a positive counter nor an unchanged raw count is enough.
screen = open()
timer = screen.timer
datasource.prepare(0, live)
local row = {value=""}
live.servers = {{model=row}}
count.value, live.serverCount, raw, ready = 12, 12, 12, 12
Engine.GetModel = function(root, key)
    if root == live.serverBrowserRootModel and key == 'serverListCount' then return count end
    if root == row and key == 'name' then return row end
end
local refreshes = 0
Engine.SetModelValue = function(model, n)
    assert(model == count and n ~= model.value)
    refreshes = refreshes + 1
    local shown = hidden and 0 or ready
    live.serverCount, model.value = shown, shown
    row.value = hidden and "" or "Test"
end
hidden = true
step(45)
assert(refreshes == 1 and live.serverCount == 0 and #requests == 7)
Engine.SteamServerBrowser_RequestServers(100)
hidden = false
step(60)
assert(refreshes == 2 and live.serverCount == 12 and #requests == 8 and #messages == 2)
datasource.cleanup(live)
screen:close()
assert(timer.closed and not keyboard and #commands == joined and #calls == moves)
print("BOIII Ezz · blank rows, unchanged totals and manual refresh OK")
