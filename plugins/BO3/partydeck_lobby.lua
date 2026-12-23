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
local pdPlayed, pdDuoCap
local function pdMode(id)
    local targets = LobbyData.UITargets
    if id == targets.UI_ZMLOBBYLANGAME.id then return "ZM" end
    if pdBothTrial and targets.UI_MPLOBBYLANGAME and id == targets.UI_MPLOBBYLANGAME.id then return "MP" end
end
local function pdCapacity()
    return pdPlayed == "MP" and 18 or 4
end
local function pdActive(value)
    return value == true or value == 1
end
local function pdRestoreCapacity(game)
    if pdActive(Engine.IsLobbyHost(game)) and Engine.GetLobbyMaxClients(game) == 2 then
        Engine.SetLobbyMaxClients(game, pdCapacity())
    end
end
local function pdMatchEnd(data)
    if data.lobbyModule == Enum.LobbyModule.LOBBY_MODULE_HOST
        and data.lobbyType == Enum.LobbyType.LOBBY_TYPE_GAME
        and Engine.GetLobbyNetworkMode() == Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        and pdMode(Engine.GetLobbyUIScreen()) then
        pdPlayed = pdMode(Engine.GetLobbyUIScreen())
        if pdDuoCap then
            pcall(pdRestoreCapacity, data.lobbyType)
            pdDuoCap = false
        end
        pdReport(pdPlayed .. " match ended")
    end
end

-- After a ZM match even a successful LobbyHostStart/AddPrimary/ClientStart
-- can leave the client at GAME 0/0. Its subsequent timeout also ends PRIVATE.
-- Defer LeaveGameLobby until a different mode is actually chosen. A trip to
-- mode selection and back then needs only the native UI navigation action.
local pdHeld, pdReserved, pdResetJoin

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
    local pads = pdSessionPads() or (pdReserved and pdReserved())
    if not pads or not LobbyVM.UpdateUI or not Lobby.Process.AppendProcess then return end
    return Lobby.Actions.ExecuteScript(function()
        -- Stay in the same game mode, with the original map, timer and
        -- local clients. UpdateUI sets both LobbyNav and the engine screen.
        LobbyVM.UpdateUI({controller=0, toTarget=target})
        pdHeld = hold and pdPlayed or nil
        pdReport((hold and "keep GAME pads=" or "resume GAME pads=") .. pads)
    end)
end

local function pdLeaveHeld(process)
    local targets = LobbyData.UITargets
    local source = pdHeld == "MP" and targets.UI_MPLOBBYLANGAME or targets.UI_ZMLOBBYLANGAME
    pdHeld = nil
    if pdResetJoin then pdResetJoin() end
    if not pdActive(Engine.IsLobbyActive(Enum.LobbyType.LOBBY_TYPE_GAME)) then return end
    local leave = Lobby.ProcessNavigate.LeaveGameLobby(0, source,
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
    if pdPlayed and controller == 0 and pdMode(current.id) == pdPlayed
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

-- Both LAN modes share a local GAME. Apply the destination's normal
-- settings and timer without ending the client session after a map.
local pdChoices = {}
local function pdSwitch(target)
    local pads = pdSessionPads() or (pdReserved and pdReserved())
    if not pads or pdDuoCap or not LobbyVM.UpdateUI then return end
    local game = Enum.LobbyType.LOBBY_TYPE_GAME
    local mode = pdMode(target.id)
    local map, rules = Dvar.ui_mapname:get(), Dvar.ui_gametype:get()
    if type(map) == "string" and map:match(pdHeld == "MP" and "^mp_[%w_]+$" or "^zm_[%w_]+$")
        and type(rules) == "string" and rules:match("^[%w_]+$") then
        pdChoices[pdHeld] = {map=map, rules=rules}
    end
    local choice = pdChoices[mode] or (mode == "MP" and {map="mp_sector", rules="tdm"}
        or {map="zm_zod", rules="zclassic"})
    local first = Lobby.Actions.SwitchMode(0, Lobby.Core.GetMainModeStr(target.mainMode))
    local settings = Lobby.Actions.LobbySettings(0, target)
    local timer = Lobby.Actions.LobbyVMCall(Lobby.Timer.HostingLobby, {
        controller=0, lobbyType=game, mainMode=target.mainMode, lobbyTimerType=target.lobbyTimerType})
    local show = Lobby.Actions.ExecuteScript(function()
        Engine.SetLobbyMaxClients(game, target.maxClients)
        Engine.SetGametype(choice.rules)
        Engine.GameLobbySetMap(choice.map)
        Dvar.ui_gametype:set(choice.rules)
        Dvar.ui_mapname:set(choice.map)
        Engine.SetModelValue(Engine.CreateModel(Engine.GetGlobalModel(), "lobbyRoot.selectedMapId"), choice.map)
        LobbyVM.UpdateUI({controller=0, toTarget=target})
        pdHeld, pdPlayed = nil, mode
        pdReport("switch GAME " .. mode .. " pads=" .. pads .. " max=" .. tostring(target.maxClients)
            .. " map=" .. choice.map .. " rules=" .. choice.rules .. " mode=" .. tostring(Engine.GetLobbyMainMode()))
    end)
    Lobby.Process.AddActions(first, settings)
    Lobby.Process.AddActions(settings, timer)
    Lobby.Process.AddActions(timer, show)
    return first
end

local function pdForward(process, controller, current, target, disband)
    if not pdHeld or not process or current.id ~= LobbyData.UITargets.UI_MODESELECT.id then return end
    if controller == 0 and disband ~= true and pdMode(target.id) then
        local ok, action = pcall(pdHeld == pdMode(target.id) and pdShow or pdSwitch, target, false)
        if ok and action then
            process.head = action
            return
        end
    end
    -- A different mode needs BO3's normal teardown before its own creation.
    pdLeaveHeld(process)
end

-- The trio host can keep a signed-in local in PRIVATE across a two-screen
-- match. Only a separate, explicit A can add that same XUID to GAME.
local function pdInstallPairActions()
    local held, pending, rejoin
    pdResetJoin = function() rejoin, held = nil, nil end
    local function verify(size, navigating)
        if not pdPlayed or pdActive(Engine.IsInGame())
            or (not navigating and (not Lobby.ProcessQueue.IsQueueEmpty()
                or pdMode(Engine.GetLobbyUIScreen()) ~= pdPlayed))
            or Engine.GetPrimaryController() ~= 0 or Engine.LobbyJoinCount() ~= 0
            or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN then return end
        local m, t = Enum.LobbyModule, Enum.LobbyType
        local ids = {}
        for _, kind in ipairs({t.LOBBY_TYPE_PRIVATE, t.LOBBY_TYPE_GAME}) do
            local n = pdParkTrial and kind == t.LOBBY_TYPE_PRIVATE and 3 or size
            if not pdActive(Engine.IsLobbyActive(kind)) or not pdActive(Engine.IsLobbyHost(kind))
                or Engine.GetLobbyClientCount(kind) ~= n
                or Engine.GetLobbyClientCount(m.LOBBY_MODULE_HOST, kind, Enum.LobbyClientType.LOBBY_CLIENT_TYPE_REMOTE) ~= 0 then return end
            for _, module in ipairs({m.LOBBY_MODULE_HOST, m.LOBBY_MODULE_CLIENT}) do
                local list = Engine.LobbyGetSessionClients(module, kind).sessionClients
                if type(list) ~= "table" or #list ~= n then return end
                local seen = {}
                for _, row in ipairs(list) do
                    local pad = row.localController
                    if not pdActive(row.isLocal) or (pad ~= 0 and pad ~= 1 and pad ~= 2)
                        or seen[pad] or not row.xuid or (ids[pad] and ids[pad] ~= row.xuid) then return end
                    ids[pad], seen[pad] = row.xuid, true
                end
                if n == 2 then
                    local absent = held and held.absent or 2
                    if not seen[0] or not seen[3-absent] then return end
                end
            end
        end
        if ids[0] and ids[1] and ids[0] ~= ids[1] and ids[1] ~= ids[2] and ids[0] ~= ids[2] then return ids end
    end

    local function sameTrio(ids)
        if not held or not ids then return false end
        for pad=0,2 do if held[pad] ~= ids[pad] then return false end end
        return true
    end

    -- Stay in the same LAN group on a trip to mode select, including
    -- when one verified player is still reserved in PRIVATE.
    if pdParkTrial then
        pdReserved = function()
            if held and not pending and sameTrio(verify(2, true)) then return "012" end
        end
    end

    -- On an opt-out, keep GAME local during the map. J4 uses
    -- BOIII's normal map connection and returns to a solo Zombies lobby.
    LobbyVM.PDPairLimit = function()
        local ok = pcall(function()
            if pending or pdDuoCap then return end
            local ids = verify(2)
            if not ids or (pdParkTrial and not sameTrio(ids)) then return end
            local game = Enum.LobbyType.LOBBY_TYPE_GAME
            if Engine.GetLobbyMaxClients(game) ~= pdCapacity() then return end
            rejoin = nil
            Engine.SetLobbyMaxClients(game, 2)
            pdDuoCap = Engine.GetLobbyMaxClients(game) == 2
            pdReport("duo limit=" .. tostring(pdDuoCap))
        end)
        if not ok then pdReport("duo limit error") end
    end
    if not pdParkTrial then return end

    -- Keep native notifications even when an add and a drop both occur
    -- between UI ticks. Only labels relative to our verified trio leave VM.
    local watched, events, serial = nil, {}, 0
    local function record(sign, data)
        if not watched then return end
        local m, t = Enum.LobbyModule, Enum.LobbyType
        local module = data.lobbyModule == m.LOBBY_MODULE_HOST and "H"
            or data.lobbyModule == m.LOBBY_MODULE_CLIENT and "C"
        local kind = data.lobbyType == t.LOBBY_TYPE_GAME and "G"
            or data.lobbyType == t.LOBBY_TYPE_PRIVATE and "P"
        if not module or not kind then return end
        local seat = "?"
        for pad=0,2 do
            if watched[pad] == data.xuid then seat = tostring(pad) end
        end
        if seat == "?" and Engine.IsLocalClient and data.xuid then
            seat = pdActive(Engine.IsLocalClient(data.xuid)) and "L" or "R"
        end
        local ms = Engine.milliseconds and Engine.milliseconds()
        -- BOIII can report success and drop the very same local one frame
        -- later. Retain the verified PRIVATE identities only on that path.
        if rejoin and ms and module == "H" and kind == "G" and seat == tostring(rejoin.ids.absent)
            and ms >= rejoin.start and (ms - rejoin.start <= 1000 or pdBothTrial) then
            if sign == "+" then
                rejoin.added = true
            elseif rejoin.added then
                rejoin.dropped = true
                if rejoin.done then
                    held = rejoin.ids
                    pdReport("restore GAME dropped")
                end
            end
        end
        serial = serial + 1
        events[#events+1] = module .. kind .. sign .. seat .. "@" .. tostring(ms or "?")
        if #events > 10 then table.remove(events, 1) end
        local model = Engine.CreateModel(Engine.GetGlobalModel(), "lobbyRoot.pdSeatEvents")
        Engine.SetModelValue(model, tostring(serial) .. " " .. table.concat(events, " "))
    end
    local function observe(name, sign)
        local original = LobbyVM[name]
        if type(original) ~= "function" then return end
        LobbyVM[name] = function(data, ...)
            pcall(record, sign, data)
            return original(data, ...)
        end
    end
    observe("OnClientAdded", "+")
    observe("OnClientRemoved", "-")

    local function change(restore, pad)
        if pending or (held ~= nil) ~= restore then return end
        local label = restore and "restore GAME" or "GAME only"
        local ok, reason = pcall(function()
            local ids = verify(restore and 2 or 3)
            if not ids then return "skip" end
            ids.absent = restore and held.absent or pad
            local game = Enum.LobbyType.LOBBY_TYPE_GAME
            local action
            if restore then
                pad = held.absent
                if not sameTrio(ids) then return "changed" end
                if pdDuoCap or Engine.GetLobbyMaxClients(game) ~= pdCapacity() then return "capacity" end
                action = Lobby.Actions.LobbyHostAddLocal(pad, game)
                local ms = Engine.milliseconds and Engine.milliseconds()
                rejoin = ms and {ids=ids, start=ms} or nil
            else
                rejoin = nil
                watched, events = ids, {}
                action = Lobby.Actions.LobbyLocalClientLeave(game, pad, ids[pad])
            end
            local done = Lobby.Actions.ExecuteScript(function()
                pending = nil
                if restore and rejoin then
                    rejoin.done = true
                    if rejoin.dropped then
                        held = rejoin.ids
                        pdReport("restore GAME dropped")
                        return
                    end
                end
                if restore then held = nil else held = ids end
                pdReport(label .. " done")
            end)
            local fail = Lobby.Actions.ExecuteScript(function()
                pending = nil
                rejoin = nil
                pdReport(label .. " fail")
            end)
            Lobby.Process.AddActions(action, done, fail, fail)
            pending = true
            pdReport(label .. " requested")
            Lobby.ProcessQueue.AddToQueue(restore and "PDRestoreGame" or "PDGameOnly",
                {head=action, interrupt=Lobby.Interrupt.NONE, force=false, cancellable=false})
        end)
        if not ok then pdReport(label .. " error")
        elseif reason then pdReport(label .. " " .. reason) end
    end
    LobbyVM.PDGameOnly = function() change(false, 2) end
    if pdBothTrial then LobbyVM.PDGameOnlyP2 = function() change(false, 1) end end
    LobbyVM.PDRestoreGame = function() change(true) end
end
if pdParkTrial or pdPairTrial then pdInstallPairActions() end
