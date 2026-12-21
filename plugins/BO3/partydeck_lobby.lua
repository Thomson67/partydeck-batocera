-- Runs in the host LobbyVM, never in the frontend UI. ZM's LAN back
-- callback hardcodes WITHOUT even when GoBack received WITH. Select the
-- game's own keep-party path only for a confirmed, all-local return.
local function pdLocalReturn(controller, current, target)
    local targets = LobbyData.UITargets
    if controller ~= 0 or Engine.GetPrimaryController() ~= controller
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        or target.id ~= targets.UI_MODESELECT.id
        or (current.id ~= targets.UI_ZMLOBBYLANGAME.id and current.id ~= targets.UI_MPLOBBYLANGAME.id)
        or not LuaEnums.LEAVE_WITH_PARTY.WITH or not Lobby.ProcessNavigate.LeaveGameLobby then return end
    local host = Enum.LobbyModule.LOBBY_MODULE_HOST
    local private, game = Enum.LobbyType.LOBBY_TYPE_PRIVATE, Enum.LobbyType.LOBBY_TYPE_GAME
    local count = Engine.GetLobbyClientCount(private)
    if count ~= 2 and count ~= 3 then return end
    for _, kind in ipairs({private, game}) do
        if not Engine.IsLobbyHost(kind) or Engine.GetLobbyClientCount(kind) ~= count
            or Engine.GetLobbyClientCount(host, kind, Enum.LobbyClientType.LOBBY_CLIENT_TYPE_REMOTE) ~= 0 then return end
        local rows = Engine.LobbyGetSessionClients(host, kind).sessionClients
        if #rows ~= count then return end
        for _, row in ipairs(rows) do
            if row.isLocal ~= true and row.isLocal ~= 1 then return end
        end
    end
    return count
end

local function pdBack(original, controller, current, target, choice)
    if not pcall then return original(controller, current, target, choice) end
    local ok, count = pcall(pdLocalReturn, controller, current, target)
    if ok and count then
        if print then print("PD-BO3 LobbyVM keep PRIVATE local=" .. count) end
        if current.id == LobbyData.UITargets.UI_ZMLOBBYLANGAME.id then
            return Lobby.ProcessNavigate.LeaveGameLobby(controller, current, target, LuaEnums.LEAVE_WITH_PARTY.WITH, "")
        end
        return original(controller, current, target, LuaEnums.LEAVE_WITH_PARTY.WITH)
    end
    return original(controller, current, target, choice)
end
