-- Mounted in the private BOIII UI only. PartyDeck supplies action, endpoint
-- and a new launch id. Authentication and content prompts stay inside BOIII.
if not Engine or not CoD or not LUI or not LUI.UITimer then return end
local guest = action == "friend"
local function frontend()
    local map = Engine.GetCurrentMap and Engine.GetCurrentMap()
    return not map or map == "" or map == "core_frontend"
end
if not frontend() or rawget(_G, "__partydeck_online") == launch then return end
local function currentRoot()
    return LUI.roots and (LUI.roots.UIRootFull or LUI.roots.UIRoot0)
end
local root = currentRoot()
if not LUI.UITimer.newElementTimer or (not guest and (not root or not root.addElement)) then return end

-- A new frontend VM can be created on return from a match. Keep a process
-- marker as well as a Lua guard. Never leave a second join queued.
local function consumed()
    if Engine.DvarString then
        local ok, value = pcall(Engine.DvarString, nil, "partydeck_online_done")
        if ok and value == launch then return true end
    end
    if Engine.GetGlobalModel and Engine.GetModel and Engine.GetModelValue then
        local model = Engine.GetModel(Engine.GetGlobalModel(), "partydeck.onlineDone")
        if model and Engine.GetModelValue(model) == launch then return true end
    end
    return false
end
local readable, done = pcall(consumed)
if readable and done then return end
rawset(_G, "__partydeck_online", launch)
local timer, restoreMenu, finished
local function finish()
    if finished then return end
    finished = true
    if timer and timer.close then pcall(timer.close, timer) end
    if restoreMenu then restoreMenu() end
    if Engine.SetDvar then pcall(Engine.SetDvar, "partydeck_online_done", launch) end
    if Engine.GetGlobalModel and Engine.CreateModel and Engine.SetModelValue then
        pcall(function()
            local marker = Engine.CreateModel(Engine.GetGlobalModel(), "partydeck.onlineDone")
            if marker then Engine.SetModelValue(marker, launch) end
        end)
    end
end

local function join(controller)
    if not endpoint:match("^%d+%.%d+%.%d+%.%d+:%d+$") then return end
    local function connect()
        Engine.Exec(controller, "connect " .. endpoint)
    end
    if action == "owner" then
        if not ownerKey or not Engine.SetDvar then return end
        Engine.SetDvar("password", ownerKey)
        Engine.SetDvar("live_steam_server_password", ownerKey)
        ownerKey = nil
    end
    if action ~= "locked" then connect(); return end
    if not ShowKeyboard or not Enum.KeyboardType or not Engine.SetDvar then return end
    local menu = root.Lobby or root
    if root.getMenu then
        local ok, lobby = pcall(root.getMenu, root, "Lobby")
        if ok and lobby then menu = lobby end
    end
    if not menu.registerEventHandler then return end
    local previous = menu.m_eventHandlers and menu.m_eventHandlers.ui_keyboard_input
    local waiting = true
    menu:registerEventHandler("ui_keyboard_input", function(element, event)
        if waiting and event.type == Enum.KeyboardType.KEYBOARD_TYPE_SERVER_PASSWORD then
            waiting = false
            if previous then menu:registerEventHandler("ui_keyboard_input", previous) end
            if not frontend() or LobbyData.GetLobbyNav() ~= LobbyData.UITargets.UI_MODESELECT.id then
                if previous then return previous(element, event) end
                return false
            end
            if not event.input or event.input == "" then return true end
            Engine.SetDvar("password", event.input)
            Engine.SetDvar("live_steam_server_password", event.input)
            connect()
            return true
        end
        if previous then return previous(element, event) end
        return false
    end)
    ShowKeyboard(menu, menu, controller, "KEYBOARD_TYPE_SERVER_PASSWORD")
end

local targets = {mp = "UI_MPLOBBYMAIN", zm = "UI_ZMLOBBYONLINE", cp = "UI_CPLOBBYONLINE"}
local hostMode = action:match("^host%-(%a+)$")
local startingHost = false
local function yes(value)
    return value == true or value == 1
end
local function screenId(target)
    if type(target) == "table" then return target.id end
    return target
end

-- BOIII can boot directly into the selected lobby. Its native leader-only
-- button is a second signal when the stock UI and lobby VM change screens
-- on different ticks. Observe the button list without changing any action.
local offered, offeredTo
local function observeMenu()
    local menus = CoD.LobbyMenus
    if not hostMode or restoreMenu or not menus or not menus.AddButtonsForTarget then return end
    local build = menus.AddButtonsForTarget
    local function observe(controller, id)
        local buttons = build(controller, id)
        if type(buttons) == "table" then
            offered, offeredTo = nil, nil
            for _, button in pairs(buttons) do
                if type(button) == "table" and button.customId == "btnFriendsParty" and not yes(button.disabled) then
                    offered, offeredTo = screenId(id), controller
                    break
                end
            end
        end
        return buttons
    end
    menus.AddButtonsForTarget = observe
    restoreMenu = function()
        if menus.AddButtonsForTarget == observe then menus.AddButtonsForTarget = build end
    end
end
observeMenu()

local candidate, stable, attempts, retryAt = nil, 0, 0, 0
local function resetHost()
    candidate, stable = nil, 0
end
local function hostScreen(id, controller, menus)
    if not id or id == menus.UI_MODESELECT.id then return false end
    if offered == id and offeredTo == controller then return true end
    -- Some frontends expose UITargets via a metatable. pairs() alone
    -- cannot see these entries.
    for mode, name in pairs(targets) do
        if (hostMode == mode or hostMode == "menu") and screenId(menus[name]) == id then return true end
    end
    if (hostMode == "menu" or hostMode == "mp") and
        (screenId(menus.UI_MPLOBBYONLINE) == id or screenId(menus.UI_MPLOBBYONLINECUSTOMGAME) == id) then
        return true
    end
    if hostMode == "menu" then
        for key, value in pairs(menus) do
            if type(key) == "string" and screenId(value) == id and not key:match("LAN")
                and (key:match("^UI_CP") or key:match("^UI_DOA") or key:match("^UI_FREERUN")
                     or key:match("^UI_NIGHTMARE")) then return true end
        end
    end
    return false
end

local function leading(controller)
    local types = Enum.LobbyType
    if not types or not Engine.IsLobbyActive then return offeredTo == controller end
    local gameLobby = types.LOBBY_TYPE_GAME
    local inGameLobby = gameLobby and yes(Engine.IsLobbyActive(gameLobby))
    local kind = inGameLobby and gameLobby or types.LOBBY_TYPE_PRIVATE
    if not kind or not yes(Engine.IsLobbyActive(kind)) then return false end
    if Engine.IsLobbyHost and not yes(Engine.IsLobbyHost(kind)) then return false end
    if Engine.GetLobbyClientCount and (Engine.GetLobbyClientCount(kind) or 0) < 1 then return false end
    if Engine.LobbyJoinCount and (Engine.LobbyJoinCount() or 0) > 0 then return false end
    return Engine.IsLobbyHost ~= nil or offeredTo == controller
end

local function opened()
    if Engine.DvarBool then
        local value = Engine.DvarBool(nil, "friends_open")
        if yes(value) then return true end
        if value == false or value == 0 then return false end
    end
    if Engine.DvarString then
        local value = Engine.DvarString(nil, "friends_open")
        if value == "1" or value == "true" then return true end
        if value == "0" or value == "false" then return false end
    end
    return nil
end

local function openParty(controller, id, ticks)
    if not leading(controller) then resetHost(); return end
    if opened() == true then finish(); return end
    if candidate ~= id then candidate, stable = id, 0 end
    stable = stable + 1
    if stable < 4 or ticks < retryAt or not Engine.ExecNow then return end
    -- friends_open is a toggle. Read it immediately before and after the
    -- synchronous command. Never undo an open party or a later manual close.
    if opened() ~= false then return end
    attempts, retryAt = attempts + 1, ticks + 8
    Engine.ExecNow(controller, "friends_open")
    if opened() == true then
        finish()
        if ForceLobbyButtonUpdate then pcall(ForceLobbyButtonUpdate, controller) end
    elseif attempts >= 3 then
        finish()
    end
end

local function notice(key)
    -- Never print friend codes, server addresses or raw API errors.
    if print then pcall(print, "PartyDeck BOIII · " .. key) end
    local message = guestText and guestText[key]
    if message and CoD.OverlayUtility and CoD.OverlayUtility.ShowToast then
        pcall(CoD.OverlayUtility.ShowToast, "DefaultState", "PartyDeck", message, "t7_icon_info_overlays_bkg")
    end
end
local function selectedFriend()
    -- Use the same exact lookup as Social > Friends. The indexed list can
    -- still be empty or reordered while BOIII updates presence.
    if socialId and game.getsocialplayer and game.connectsocialfriend then
        local ok, entry = pcall(game.getsocialplayer, socialId)
        if ok and entry and entry.steam_id == endpoint and yes(entry.friend) then
            return entry, game.connectsocialfriend, socialId
        end
    end
    if game.getfriendcount and game.getfriend and game.connecttofriend then
        for i = 0, game.getfriendcount() - 1 do
            local entry = game.getfriend(i)
            if entry and entry.steam_id == endpoint then return entry, game.connecttofriend, endpoint end
        end
    end
end
-- Half-second UI ticks. Only the guest can wait indefinitely. Refresh the
-- native friends list, never the public directory or a different invitation.
local ticks, ready, away = 0, 0, 0
local announced, lastStatus, nextNotice
local nextRefresh, retryJoin, backoff, connecting = 0, 0, 20, false
local function waitingFor(key)
    if not announced or lastStatus == key or ticks < nextNotice then return end
    lastStatus, nextNotice = key, ticks + 60
    notice(key)
end
local preparing
local modeLabels = {cp = "campaign", zm = "zombies", mp = "multiplayer"}
local function joinParty(controller)
    if Engine.LobbyJoinCount and (Engine.LobbyJoinCount() or 0) > 0 then return end
    if ticks >= nextRefresh then
        if Engine.StringToXUIDDecimal and Engine.GetXUID64 then
            local own = Engine.GetXUID64(controller)
            if own and own == Engine.StringToXUIDDecimal(endpoint) then
                finish()
                notice("same")
                return
            end
        end
    end
    -- Let the requested Online mode finish creating its own lobby before the
    -- native connect. Connecting from the title menu races the mode switch.
    if publicParty and targets[publicMode] and not preparing and Engine.LobbyVM_CallFunc then
        local target = LobbyData.UITargets[targets[publicMode]]
        if target and target.id and target.name then
            preparing = {id = target.id, seat = controller, started = ticks, ready = 0}
            local ok = pcall(Engine.LobbyVM_CallFunc, "GoForward", {controller = controller,
                navToMenu = target.name, withParty = true, disbandParty = false})
            if ok then
                if print then pcall(print, "PartyDeck BOIII · " .. modeLabels[publicMode]) end
                return
            end
            preparing = nil
        end
    end
    -- Public endpoint verified by the launcher against the selected host.
    -- Keep BOIII's native connect flow, including its own lobby checks.
    if publicParty and Engine.Exec and publicParty:match("^%d+%.%d+%.%d+%.%d+:%d+$") then
        connecting = true
        local ok = pcall(Engine.Exec, controller, "connect " .. publicParty)
        connecting = false
        publicParty = nil
        if ok then
            finish()
            if print then pcall(print, "PartyDeck BOIII · public") end
            notice("joining")
            return
        end
    end
    if not game or not game.refreshfriends
        or not ((socialId and game.getsocialplayer and game.connectsocialfriend)
            or (game.getfriendcount and game.getfriend and game.connecttofriend)) then
        waitingFor("social")
        return
    end
    if ticks >= nextRefresh then
        nextRefresh = ticks + (ticks - announced < 60 and 10 or 20)
        game.refreshfriends()
    end
    if ticks < retryJoin then return end
    local entry, connect, target = selectedFriend()
    if not entry then waitingFor("missing"); return end
    if type(entry.server) ~= "string" or entry.server == "" then
        waitingFor(entry.status == 1 and "closed" or "offline")
        return
    end
    -- The API can rebuild the UI synchronously. A successful handoff leaves
    -- BOIII in charge of all native retries. Never queue another one.
    connecting = true
    local ok, accepted = pcall(connect, target)
    connecting = false
    if ok and accepted ~= false and accepted ~= 0 then
        finish()
        notice("joining")
    else
        -- Presence can disappear between lookup and dispatch. Check it
        -- again before retrying after 10, 20, then at most every 30 seconds.
        retryJoin, backoff = ticks + backoff, math.min(60, backoff * 2)
        if lastStatus ~= "refused" then
            lastStatus, nextNotice = "refused", ticks + 60
            notice("refused")
        end
    end
end
-- BOIII exposes cl_voice separately from open mic / push-to-talk, device and volume.
-- Leave all four untouched when the launcher follows the game preference.
local function applyVoice(controller)
    if nativeVoice == nil then return end
    if Engine.SetDvar then
        local ok = pcall(Engine.SetDvar, "cl_voice", nativeVoice)
        if ok and Engine.DvarBool then
            local read, value = pcall(Engine.DvarBool, controller, "cl_voice")
            if read and (value == nativeVoice or value == (nativeVoice == 1)) then return end
        end
    end
    if Engine.GetProfileVarInt and Engine.SetProfileVar then
        local read, value = pcall(Engine.GetProfileVarInt, controller, "cl_voice")
        if read and (value == 0 or value == 1) and value ~= nativeVoice then
            pcall(Engine.SetProfileVar, controller, "cl_voice", nativeVoice)
        end
    end
end
local function preferOnline()
    if CoD.LobbyBase and CoD.LobbyBase.ShouldBeginLAN then
        CoD.LobbyBase.ShouldBeginLAN = function() return false end
    end
end
preferOnline()
local function tick()
    ticks = ticks + 1
    if not frontend() then finish(); return end
    if not guest and ticks > 240 then finish(); return end
    preferOnline()
    observeMenu()
    if not LobbyData or not LobbyData.UITargets or (not LobbyData.GetLobbyNav and not guest)
        or not Engine.GetPrimaryController or not Engine.GetLobbyNetworkMode
        or not Enum or not Enum.LobbyNetworkMode then return end
    local nav, menus = LobbyData.GetLobbyNav and screenId(LobbyData.GetLobbyNav()), LobbyData.UITargets
    if not menus.UI_MODESELECT then return end
    if preparing then
        local screen = Engine.GetLobbyUIScreen and screenId(Engine.GetLobbyUIScreen()) or nav
        local controller = Engine.GetPrimaryController()
        if controller ~= preparing.seat or ticks - preparing.started > 60 then finish(); return end
        for _, name in pairs(targets) do
            local id = screenId(menus[name])
            if id and id ~= preparing.id and (screen == id or nav == id) then finish(); return end
        end
        if screen ~= preparing.id and nav ~= preparing.id then
            if preparing.entered then finish() end
            return
        end
        preparing.entered = true
        if Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LIVE
            or (LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not yes(LuaUtils.LobbyProcessQueueEmpty()))
            or not leading(controller) then preparing.ready = 0; return end
        preparing.ready = preparing.ready + 1
        if preparing.ready >= 6 then joinParty(controller) end
        return
    end
    if guest then
        -- During sign-in and after profile loading the lobby VM can lag
        -- behind the actual screen. Ignore brief transitions but respect a
        -- deliberate move to a different menu before connecting.
        local screen = Engine.GetLobbyUIScreen and screenId(Engine.GetLobbyUIScreen()) or nav
        local selectId = screenId(menus.UI_MODESELECT)
        -- Either API can be missing at sign-in, but a known mode lobby
        -- wins over a stale mode-selection ID from the other API.
        local changedMode = false
        for _, name in pairs(targets) do
            local id = screenId(menus[name])
            if id and (screen == id or nav == id) then changedMode = true; break end
        end
        if not selectId or changedMode or (screen ~= selectId and nav ~= selectId) then
            if announced and (screen or nav) then
                away = away + 1
                if away >= 4 then finish() end
            end
            return
        end
        away = 0
        if not announced then
            announced, nextNotice = ticks, ticks + 60
            notice("waiting")
        end
        if ready < 2 then waitingFor("menu") end
    elseif not hostMode and nav ~= menus.UI_MODESELECT.id then
        if ready > 0 then finish() end
        return
    end
    local controller = Engine.GetPrimaryController()
    if not controller or controller < 0 then resetHost(); return end
    if Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LIVE then resetHost(); return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not yes(LuaUtils.LobbyProcessQueueEmpty()) then resetHost(); return end
    if hostMode then
        local screen = Engine.GetLobbyUIScreen and screenId(Engine.GetLobbyUIScreen()) or nav
        local visible = offered and offeredTo == controller and (offered == screen or offered == nav)
        local id = visible and offered or screen
        if hostScreen(id, controller, menus) then
            if not startingHost then applyVoice(controller) end
            startingHost = true
            openParty(controller, id, ticks)
            return
        end
        resetHost()
        if startingHost or nav ~= menus.UI_MODESELECT.id then return end
    end
    local private = Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if private and Engine.IsLobbyActive and not yes(Engine.IsLobbyActive(private)) then return end
    if guest and private and Engine.IsLobbyHost and not yes(Engine.IsLobbyHost(private)) then return end
    ready = ready + 1
    if ready < 2 then return end
    if ready == 2 then pcall(applyVoice, controller) end
    -- On an empty dedicated Zombies server the first client can be displaced
    -- while loading. Let the owner enter first. Keep the normal navigation
    -- guards running and never hold a password during this interval.
    if startupNotice and (action == "connect" or action == "locked") and ready < 62 then
        if ready == 2 and CoD.OverlayUtility and CoD.OverlayUtility.ShowToast then
            pcall(CoD.OverlayUtility.ShowToast, "DefaultState", "PartyDeck", startupNotice, "t7_icon_info_overlays_bkg")
        end
        return
    end
    if guest then joinParty(controller); return end
    if hostMode then startingHost = true else finish() end
    if action == "connect" or action == "locked" or action == "owner" then
        join(controller)
    elseif action == "quick" then
        Engine.Exec(controller, "quickmatch any 0")
    elseif targets[hostMode or action] and Engine.LobbyVM_CallFunc then
        local target = menus[targets[hostMode or action]]
        if target and target.name then
            Engine.LobbyVM_CallFunc("GoForward", {controller = controller,
                navToMenu = target.name, withParty = true, disbandParty = false})
        end
    end
end
local errors = 0
local function attach()
    local nextRoot = currentRoot()
    if finished or not nextRoot or not nextRoot.addElement then return end
    if timer and root == nextRoot then return end
    if timer and timer.close then pcall(timer.close, timer) end
    root = nextRoot
    local instance
    instance = LUI.UITimer.newElementTimer(500, false, function()
        if finished or connecting or timer ~= instance then return end
        if not guest then tick(); return end
        local ok = pcall(tick)
        errors = ok and 0 or errors + 1
        if errors >= 6 and not finished then waitingFor("social") end
    end)
    timer = instance
    root:addElement(timer)
end
if guest and CoD.LobbyMenus and CoD.LobbyMenus.AddButtonsForTarget then
    -- The title root can be replaced when the local player signs in.
    local menus = CoD.LobbyMenus
    local build = menus.AddButtonsForTarget
    local function observe(controller, id)
        local buttons = build(controller, id)
        pcall(attach)
        return buttons
    end
    menus.AddButtonsForTarget = observe
    restoreMenu = function()
        if menus.AddButtonsForTarget == observe then menus.AddButtonsForTarget = build end
    end
end
attach()
