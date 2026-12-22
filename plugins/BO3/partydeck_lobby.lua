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

-- After a ZM match even a successful LobbyHostStart/AddPrimary/ClientStart
-- can leave the client at GAME 0/0. Its subsequent timeout also ends PRIVATE.
-- Defer LeaveGameLobby until a different mode is actually chosen. A trip to
-- mode selection and back then needs only the native UI navigation action.
local pdHeld = false

local function pdSessionPads()
    local host = Enum.LobbyModule.LOBBY_MODULE_HOST
    local game, private = Enum.LobbyType.LOBBY_TYPE_GAME, Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if Engine.GetPrimaryController() ~= 0
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        or Engine.LobbyJoinCount() ~= 0 then return end
    local count = Engine.GetLobbyClientCount(private)
    if count ~= 1 and count ~= 2 and count ~= 3 then return end
    local pads
    for _, kind in ipairs({private, game}) do
        if not pdActive(Engine.IsLobbyActive(kind)) or not pdActive(Engine.IsLobbyHost(kind))
            or Engine.GetLobbyClientCount(kind) ~= count
            or Engine.GetLobbyClientCount(host, kind, Enum.LobbyClientType.LOBBY_CLIENT_TYPE_REMOTE) ~= 0 then return end
        local rows = Engine.LobbyGetSessionClients(host, kind).sessionClients
        if #rows ~= count then return end
        local seen = {}
        for _, row in ipairs(rows) do
            local pad = row.localController
            if not pdActive(row.isLocal) or (pad ~= 0 and pad ~= 1 and pad ~= 2) or seen[pad] then return end
            seen[pad] = true
        end
        if not seen[0] then return end
        local ids = "0" .. (seen[1] and "1" or "") .. (seen[2] and "2" or "")
        if pads and pads ~= ids then return end
        pads = ids
    end
    return pads
end

local function pdShow(target, hold)
    local pads = pdSessionPads()
    if not pads or not LobbyVM.UpdateUI or not Lobby.Process.AppendProcess then return end
    return Lobby.Actions.ExecuteScript(function()
        -- Stay in the same game mode, with the original map, timer and
        -- local clients. UpdateUI sets both LobbyNav and the engine screen.
        LobbyVM.UpdateUI({controller=0, toTarget=target})
        pdHeld = hold
        pdReport((hold and "keep GAME pads=" or "resume GAME pads=") .. pads)
    end)
end

local function pdLeaveHeld(process)
    local targets = LobbyData.UITargets
    pdHeld = false
    if not pdActive(Engine.IsLobbyActive(Enum.LobbyType.LOBBY_TYPE_GAME)) then return end
    local leave = Lobby.ProcessNavigate.LeaveGameLobby(0, targets.UI_ZMLOBBYLANGAME,
        targets.UI_MODESELECT, LuaEnums.LEAVE_WITH_PARTY.WITH, "")
    Lobby.Process.AppendProcess(leave, process)
    process.head = leave.head
    pdReport("leave retained GAME")
end

local function pdBack(original, controller, current, target, choice)
    if not pcall then return original(controller, current, target, choice) end
    local targets = LobbyData.UITargets
    if pdHeld and current.id == targets.UI_MODESELECT.id then
        local process = original(controller, current, target, choice)
        if process then pdLeaveHeld(process) end
        return process
    end
    if pdPlayed and controller == 0 and current.id == targets.UI_ZMLOBBYLANGAME.id
        and target.id == targets.UI_MODESELECT.id then
        local ok, action = pcall(pdShow, target, true)
        if ok and action then
            return {head=action, interrupt=Lobby.Interrupt.NONE, force=false, cancellable=false}
        end
    end
    local ok, count = pcall(pdLocalReturn, controller, current, target)
    if ok and count then
        pdReport("keep PRIVATE local=" .. count)
        if current.id == targets.UI_ZMLOBBYLANGAME.id then
            return Lobby.ProcessNavigate.LeaveGameLobby(controller, current, target, LuaEnums.LEAVE_WITH_PARTY.WITH, "")
        end
        return original(controller, current, target, LuaEnums.LEAVE_WITH_PARTY.WITH)
    end
    return original(controller, current, target, choice)
end

local function pdForward(process, controller, current, target, disband)
    if not pdHeld or not process or current.id ~= LobbyData.UITargets.UI_MODESELECT.id then return end
    if controller == 0 and disband ~= true and target.id == LobbyData.UITargets.UI_ZMLOBBYLANGAME.id then
        local ok, action = pcall(pdShow, target, false)
        if ok and action then
            process.head = action
            return
        end
    end
    -- A different mode needs BO3's normal teardown before its own creation.
    pdLeaveHeld(process)
end
