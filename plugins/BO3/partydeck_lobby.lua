-- Runs only in the isolated 3+1 host LobbyVM, never in the frontend UI.
local function pdReport(status)
    -- LobbyVM's print isn't always routed to the LUI log. Share only a
    -- short status, never a player name, XUID or a command.
    if pcall and Engine.GetGlobalModel and Engine.CreateModel and Engine.SetModelValue then
        pcall(function()
            Engine.SetModelValue(Engine.CreateModel(Engine.GetGlobalModel(), "lobbyRoot.pdTrio"), status)
        end)
    elseif print then
        print("PD-BO3 LobbyVM " .. status)
    end
end

-- ZM's LAN back callback hardcodes WITHOUT even when GoBack received WITH.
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
        pdReport("keep PRIVATE local=" .. count)
        if current.id == LobbyData.UITargets.UI_ZMLOBBYLANGAME.id then
            return Lobby.ProcessNavigate.LeaveGameLobby(controller, current, target, LuaEnums.LEAVE_WITH_PARTY.WITH, "")
        end
        return original(controller, current, target, LuaEnums.LEAVE_WITH_PARTY.WITH)
    end
    return original(controller, current, target, choice)
end

-- A fresh frontend after a map has new LUI state, but the lobby VM
-- receives the match end. Keep the first entry into Zombies stock.
local pdPlayed = false
local function pdMatchEnd(data)
    if data.lobbyModule == Enum.LobbyModule.LOBBY_MODULE_HOST
        and data.lobbyType == Enum.LobbyType.LOBBY_TYPE_GAME
        and Engine.GetLobbyNetworkMode() == Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        and Engine.GetLobbyUIScreen() == LobbyData.UITargets.UI_ZMLOBBYLANGAME.id then
        pdPlayed = true
        pdReport("ZM match ended")
    end
end

local function pdActive(value)
    return value == true or value == 1
end

-- Read the actual PRIVATE controller IDs. After B on pad 1 a two-player
-- party can be 0,2. Never fill gaps from the count or the old GAME list.
local function pdLocalPads()
    local host = Enum.LobbyModule.LOBBY_MODULE_HOST
    local private = Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if Engine.GetPrimaryController() ~= 0
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        or not pdActive(Engine.IsLobbyHost(private))
        or Engine.GetLobbyClientCount(host, private, Enum.LobbyClientType.LOBBY_CLIENT_TYPE_REMOTE) ~= 0
        or (Engine.LobbyJoinCount and Engine.LobbyJoinCount() ~= 0) then return end
    local n = Engine.GetLobbyClientCount(private)
    if n ~= 1 and n ~= 2 and n ~= 3 then return end
    local session = Engine.LobbyGetSessionClients(host, private)
    local rows = session and session.sessionClients
    if not rows or #rows ~= n then return end
    local seen = {}
    for _, row in ipairs(rows) do
        local pad = row.localController
        if not pdActive(row.isLocal) or (pad ~= 0 and pad ~= 1 and pad ~= 2) or seen[pad] then return end
        seen[pad] = true
    end
    if not seen[0] then return end
    if Engine.GetUsedControllerCount and Engine.GetUsedControllerCount() ~= n then return end
    if Engine.IsControllerBeingUsed then
        for pad = 0, 3 do
            if pdActive(Engine.IsControllerBeingUsed(pad)) ~= (seen[pad] == true) then return end
        end
    end
    return "0" .. (seen[1] and "1" or "") .. (seen[2] and "2" or "")
end

-- The stock GameLobbyInterrupt also ends PRIVATE. If a local add fails,
-- unwind only the newly hosted GAME, restore mode selection and report
-- the error. No local player removals and no automatic second attempt.
local function pdAbortGame(menu, game)
    local a = Lobby.Actions
    local steps = {
        a.ExecuteScript(function()
            pdReport("GAME failed, keeping PRIVATE")
            Engine.SetSessionStatus(Enum.LobbyType.LOBBY_TYPE_PRIVATE, Enum.SessionStatus.SESSION_STATUS_IDLE)
        end),
        a.LobbyClientEnd(game), a.LobbyHostEnd(game),
        a.LobbySettings(0, menu), a.UpdateUI(0, menu), a.CloseSpinner(),
        a.ErrorPopupMsg(Engine.Localize("MENU_FAILED_TO_HOST_LOBBY"))
    }
    for i = 1, #steps - 1 do Lobby.Process.ForceAction(steps[i], steps[i+1]) end
    return steps[1]
end

local function pdAttachLocals(process, menu, target)
    local game = Enum.LobbyType.LOBBY_TYPE_GAME
    if pdActive(Engine.IsLobbyActive(game)) or pdActive(Engine.IsLobbyHostActive(game)) then
        return "GAME already active"
    end
    local pads = pdLocalPads()
    if not pads then return "GAME native: PRIVATE not ready" end
    if not Engine.LobbyHostAddPrimary or not Engine.LobbyClientStart
        or (#pads > 1 and not Engine.LobbyHostAddLocal) then return "GAME native: missing LAN actions" end

    -- Only splice the known CreateGameLobby self-join. Keep the original
    -- host start, UI update, timer, saved map and session status actions.
    local start = process.head
    local name = "LobbyHostStart(" .. Engine.GetLobbyTypeName(game) .. ")"
    for i = 1, 16 do
        if not start or start.name == name then break end
        start = start.success
    end
    local ui = start and start.success
    local probe = ui and ui.success
    local join = probe and probe.success
    local timer = join and join.success
    local self = Engine.GetXUID64(0)
    if not timer or start.name ~= name or start.lobbyType ~= game or start.controller ~= 0
        or ui.name ~= "UpdateUI" or ui.toTarget ~= target
        or probe.name ~= "InfoProbe" or probe.controller ~= 0
        or join.name ~= "LobbyJoinXUID" or join.controller ~= 0 or join.joinType ~= Enum.JoinType.JOIN_TYPE_PARTY
        or not self or probe.info.xuid ~= self or join.info.xuid ~= self
        or timer.lobbyVMFunc ~= Lobby.Timer.HostingLobby or timer.data.lobbyType ~= game then
        return "GAME native: different process"
    end

    local a = Lobby.Actions
    local failed = pdAbortGame(menu, game)
    local ready = a.EvaluateFunction(function()
        -- WaitForJoiningClients and SwitchMode ran since the initial read.
        -- If anything changed, leave the original join in charge.
        local ok, same = pcall(function()
            return pdLocalPads() == pads and pdActive(Engine.IsLobbyHostActive(game))
                and Engine.GetLobbyClientCount(Enum.LobbyModule.LOBBY_MODULE_HOST, game,
                    Enum.LobbyClientType.LOBBY_CLIENT_TYPE_ALL) == 0
        end)
        pdReport(ok and same and "recreate GAME pads=" .. pads or "GAME native: session changed")
        return ok and same
    end)
    -- Same local sequence as BO3 LAN Devmap, on the ordinary ZM lobby.
    local primary = a.LobbyHostAddPrimary(game)
    local last = primary
    for i = 2, #pads do
        local add = a.LobbyHostAddLocal(tonumber(string.sub(pads, i, i)), game)
        Lobby.Process.AddActions(last, add, failed, failed)
        last = add
    end
    local client = a.LobbyClientStart(game)
    Lobby.Process.AddActions(last, client, failed, failed)
    Lobby.Process.AddActions(client, timer, failed, failed)
    Lobby.Process.AddActions(ready, primary, probe, probe)
    Lobby.Process.AddActions(ui, ready, ui.failure, ui.error)
end

local function pdForward(process, controller, current, target, disband)
    if not pdPlayed or not process or controller ~= 0 or disband == true
        or current.id ~= LobbyData.UITargets.UI_MODESELECT.id
        or target.id ~= LobbyData.UITargets.UI_ZMLOBBYLANGAME.id then return end
    if not pcall then return end
    local ok, reason = pcall(pdAttachLocals, process, current, target)
    if not ok then pdReport("GAME native: incompatible VM")
    elseif reason then pdReport(reason) end
end
