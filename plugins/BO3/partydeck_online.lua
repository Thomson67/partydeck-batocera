-- Mounted in the private BOIII UI only. PartyDeck supplies action, endpoint
-- and a new launch id. Authentication and content prompts stay inside BOIII.
if not Engine or not CoD or not LUI or not LUI.roots or not LUI.UITimer then return end
local function frontend()
    local map = Engine.GetCurrentMap and Engine.GetCurrentMap()
    return not map or map == "" or map == "core_frontend"
end
if not frontend() or rawget(_G, "__partydeck_online") == launch then return end
local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
if not root or not root.addElement or not LUI.UITimer.newElementTimer then return end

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
if consumed() then return end
rawset(_G, "__partydeck_online", launch)
local timer
local function finish()
    timer:close()
    if Engine.SetDvar then pcall(Engine.SetDvar, "partydeck_online_done", launch) end
    if Engine.GetGlobalModel and Engine.CreateModel and Engine.SetModelValue then
        local marker = Engine.CreateModel(Engine.GetGlobalModel(), "partydeck.onlineDone")
        if marker then Engine.SetModelValue(marker, launch) end
    end
end

local function join(controller)
    if not endpoint:match("^%d+%.%d+%.%d+%.%d+:%d+$") then return end
    local function connect()
        Engine.Exec(controller, "connect " .. endpoint)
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
local ticks, ready = 0, 0
local function tick()
    ticks = ticks + 1
    if ticks > 240 or not frontend() then finish(); return end
    preferOnline()
    if not LobbyData or not LobbyData.GetLobbyNav or not LobbyData.UITargets
        or not Engine.GetPrimaryController or not Engine.GetLobbyNetworkMode
        or not Enum or not Enum.LobbyNetworkMode then return end
    local nav, menus = LobbyData.GetLobbyNav(), LobbyData.UITargets
    if not menus.UI_MODESELECT or nav ~= menus.UI_MODESELECT.id then
        if ready > 0 then finish() end
        return
    end
    local controller = Engine.GetPrimaryController()
    if not controller or controller < 0 then return end
    if Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LIVE then return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
    local private = Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if private and Engine.IsLobbyActive and not Engine.IsLobbyActive(private) then return end
    ready = ready + 1
    if ready < 2 then return end
    finish()
    applyVoice(controller)
    if action == "connect" or action == "locked" then
        join(controller)
    elseif action == "quick" then
        Engine.Exec(controller, "quickmatch any 0")
    elseif targets[action] and Engine.LobbyVM_CallFunc then
        local target = menus[targets[action]]
        if target and target.name then
            Engine.LobbyVM_CallFunc("GoForward", {controller = controller,
                navToMenu = target.name, withParty = true, disbandParty = false})
        end
    end
end
timer = LUI.UITimer.newElementTimer(500, false, tick)
root:addElement(timer)
