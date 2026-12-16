-- Mounted only for PartyDeck's local session. BO3's BeginPlay normally
-- consults lobby_forceOffline through ShouldBeginLAN on the title screen.
if not Engine or rawget(_G, "__partydeck_offline") then return end
if Engine.GetCurrentMap then
    local map = Engine.GetCurrentMap()
    if map and map ~= "" and map ~= "core_frontend" then return end
end

local function status(value)
    if print then print("PartyDeckBO3 offline " .. value) end
end

-- Keep the game's own profile loading, first-run setup and LAN navigation.
-- Do not depend on the presence of a UI root to make the initial choice.
local function chooseLAN()
    status("choose-lan")
    return true
end
local function install()
    local base = CoD and CoD.LobbyBase
    if base and base.ShouldBeginLAN and base.ShouldBeginLAN ~= chooseLAN then
        base.ShouldBeginLAN = chooseLAN
        status("ready")
    end
end
status("loaded")
install()

-- A fast boot can reach mode selection before ezz loads custom scripts.
-- Only switch an already-created live lobby on that screen. UI_MAIN is
-- the title screen and may still report a temporary local network mode.
if not LUI or not LUI.roots or not Enum or not Enum.LobbyNetworkMode
    or not Engine.GetLobbyNetworkMode or not Engine.GetPrimaryController then return end
local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
if not root or not root.addElement or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
rawset(_G, "__partydeck_offline", true)
local modes = Enum.LobbyNetworkMode
local timer
local attempts, delay = 0, 0

local function tick()
    install()
    if not LobbyData or not LobbyData.GetLobbyNav or not LobbyData.UITargets then return end
    local nav = LobbyData.GetLobbyNav()
    local target = LobbyData.UITargets.UI_MODESELECT
    if not target or nav ~= target.id then return end
    local playing = Engine.IsInGame and Engine.IsInGame()
    if playing and playing ~= 0 then return end
    local controller = Engine.GetPrimaryController()
    if controller == nil or controller < 0 then return end
    local mode = Engine.GetLobbyNetworkMode()
    local button = CoD and CoD.LobbyButtons and CoD.LobbyButtons.PLAY_ONLINE
    if mode ~= nil and (mode == modes.LOBBY_NETWORKMODE_LAN or mode == modes.LOBBY_NETWORKMODE_LOCAL) then
        status("confirmed")
        timer:close()
        if not button then return end
        button.visibleFunc = function() return false end
        if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(controller) end
        return
    end
    if mode ~= modes.LOBBY_NETWORKMODE_LIVE or not modes.LOBBY_NETWORKMODE_LAN
        or not Engine.LobbyVM_CallFunc then return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
    local private = Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if private and Engine.IsLobbyActive and not Engine.IsLobbyActive(private) then return end
    -- Never disband an existing party or remove local guests.
    if private and Engine.GetLobbyClientCount and (Engine.GetLobbyClientCount(private) or 0) > 1 then
        status("party-present")
        timer:close()
        return
    end
    if delay > 0 then delay = delay - 1; return end
    if attempts >= 3 then
        status("timeout")
        timer:close()
        return
    end
    attempts, delay = attempts + 1, 10
    status("retry")
    Engine.LobbyVM_CallFunc("NetworkModeChanged", {
        controller = controller, networkMode = modes.LOBBY_NETWORKMODE_LAN
    })
end

timer = LUI.UITimer.newElementTimer(500, false, tick)
root:addElement(timer)
