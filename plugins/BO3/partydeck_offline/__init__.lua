-- Mounted only for PartyDeck's local session. Let the lobby VM finish
-- creating the primary player's lobby before requesting Play Offline.
if not Engine or not LUI or not LUI.roots or not Enum or not Enum.LobbyNetworkMode
    or not Engine.GetLobbyNetworkMode or not Engine.LobbyVM_CallFunc or not Engine.GetPrimaryController
    or (Engine.GetCurrentMap and Engine.GetCurrentMap() ~= "core_frontend")
    or rawget(_G, "__partydeck_offline") then return end

local root = LUI.roots.UIRoot0 or LUI.roots.UIRootFull
if not root or not root.addElement or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
rawset(_G, "__partydeck_offline", true)
local modes = Enum.LobbyNetworkMode
local timer
local attempts, delay = 0, 0

local function tick()
    if not LobbyData or not LobbyData.GetLobbyNav or not LobbyData.UITargets then return end
    local nav = LobbyData.GetLobbyNav()
    local targets = LobbyData.UITargets
    if not nav or not ((targets.UI_MODESELECT and nav == targets.UI_MODESELECT.id)
        or (targets.UI_MAIN and nav == targets.UI_MAIN.id)) then return end
    if Engine.IsInGame and Engine.IsInGame() then return end
    local controller = Engine.GetPrimaryController()
    if controller == nil or controller < 0 then return end
    local mode = Engine.GetLobbyNetworkMode()
    local button = CoD and CoD.LobbyButtons and CoD.LobbyButtons.PLAY_ONLINE
    if mode == modes.LOBBY_NETWORKMODE_LAN and button then
        button.visibleFunc = function() return false end
        timer:close()
        if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(controller) end
        return
    end
    if mode ~= modes.LOBBY_NETWORKMODE_LIVE or not modes.LOBBY_NETWORKMODE_LAN then return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
    local private = Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if private and Engine.IsLobbyActive and not Engine.IsLobbyActive(private) then return end
    -- Never disband an existing party or remove local guests.
    if private and Engine.GetLobbyClientCount and (Engine.GetLobbyClientCount(private) or 0) > 1 then
        timer:close()
        return
    end
    if delay > 0 then delay = delay - 1; return end
    if attempts >= 3 then timer:close(); return end
    attempts, delay = attempts + 1, 10
    Engine.LobbyVM_CallFunc("NetworkModeChanged", {
        controller = controller, networkMode = modes.LOBBY_NETWORKMODE_LAN
    })
end

timer = LUI.UITimer.newElementTimer(500, false, tick)
root:addElement(timer)
