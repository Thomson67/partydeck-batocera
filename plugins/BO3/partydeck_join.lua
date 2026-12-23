-- Only installed on the guest PC. BOIII may keep the Lua globals across maps.
local launchDelay = "lobbyLaunch_gameLaunchDelay"
local function restoreDelay()
    local prior = state.replayDelay
    state.replayDelay = nil
    if prior and prior.applied and Engine.DvarInt(nil, launchDelay) == prior.applied then
        Engine.SetDvar(launchDelay, prior.original)
    end
end
local map = Engine.GetCurrentMap()
if map and map ~= "" and map ~= "core_frontend" then
    pcall(restoreDelay)
    -- The HUD may show fewer active players than the scoreboard. Observe
    -- client numbers only, never names, and never use this to trigger a join.
    if pdPairTrial == true and totalSeats == 4 and seats == 1 and map:match("^zm_") then
        pcall(function()
            local load = rawget(_G, "__pd_loading")
            local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
            if not root or not load or not load.snapshot or load.map ~= map or load.pdScores then return end
            local function sample(t)
                local ids, teams = {}, Enum.team_t
                local column = Enum.scoreBoardColumns_e.SCOREBOARD_COLUMN_CLIENTNUM
                if not column then return end
                for _, team in ipairs({teams.TEAM_FREE, teams.TEAM_ALLIES, teams.TEAM_AXIS}) do
                    local n = Engine.GetScoreboardTeamClientCount(team)
                    if type(n) == "number" and n >= 1 and n <= 4 then
                        for i = 0, n-1 do
                            local id = tonumber(Engine.GetScoreboardPlayerData(i, team, column))
                            if id and id >= 0 and id < 4 then ids[id] = true end
                        end
                    end
                end
                local visible = ""
                for i = 0, 3 do visible = visible .. (ids[i] and tostring(i) or "-") end
                local me = Engine.GetClientNum(0)
                if type(me) ~= "number" or me < 0 or me >= 4 then me = "?" end
                print("PD-BO3 trial guest seat=" .. me .. " scores=" .. visible .. " seconds=" .. t)
            end
            local timer, t = nil, 0
            timer = LUI.UITimer.newElementTimer(1000, false, function()
                t = t + 1
                if rawget(_G, "__pd_loading") ~= load or query(Engine.GetCurrentMap) ~= map then
                    timer:close()
                    return
                end
                if t == 4 or t == 18 or t == 30 then
                    if not pcall(sample, t) or t == 30 then timer:close() end
                end
            end)
            root:addElement(timer)
            load.pdScores = true
        end)
    end
    state.rejoining, state.repair, state.repairFailed, state.awaitPads = nil, nil, nil, nil
    state.splitReturn = nil
    return
end

-- Keep manual actions independent of the auto-join timer and any stale
-- navigation/queue state after returning from a remote game.
local function coolingDown()
    if not state.pressed or not Engine.milliseconds then return false end
    local elapsed = Engine.milliseconds() - state.pressed
    return elapsed >= 0 and elapsed < 5000
end
local function count()
    local used = rawCount()
    if used <= 1 then return used end
    local private = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if not private or flag(query(Engine.IsLobbyActive, private)) ~= "1"
        or flag(query(Engine.IsLobbyHost, private)) ~= "1" then return used end
    local n = query(Engine.GetLobbyClientCount, private)
    if type(n) ~= "number" or n < 1 or n > seats or used <= n then return used end
    -- Slots belonging to the former host can stay marked as used. Trust
    -- the private party only when every row confirms a distinct local pad.
    return localRows(n) and n or used
end
local function localParty(confirmed, expected)
    local private = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if not private then return not confirmed end
    local info, owner, n = lobbyInfo(private)
    if confirmed then return owner == "1" and n == (expected or seats) end
    return info ~= "-" and owner ~= "0" and (type(n) ~= "number" or n == seats)
end

-- On a native replay BOIII's HostLaunchPump waits for client acknowledgements,
-- but ClientLaunchPump can already be loading the map with the menu gametype.
-- Give the host a short lead only when all players are already in the lobby.
-- Never touch the separate ...OnConnect timer used for the initial join.
local function replayTiming(mode)
    if not totalSeats or not Engine.DvarInt or not Engine.SetDvar then return end
    local types = Enum and Enum.LobbyType
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    local _, owner, members = lobbyInfo(types and types.LOBBY_TYPE_GAME)
    if (mode ~= "zm" and mode ~= "mp") or not lan or Engine.GetLobbyNetworkMode() ~= lan or coolingDown()
        or owner ~= "0" or members ~= totalSeats or count() ~= seats or not localParty(true) then
        if state.replayDelay then restoreDelay() end
        return
    end
    if state.replayDelay or not idle() then return end
    local delay = Engine.DvarInt(nil, launchDelay)
    local ack = Engine.DvarInt(nil, "lobbyLaunch_waitForClientAckDelay")
    local fade = Engine.DvarInt(nil, "lobbyLaunch_fadeToBlackDelay")
    if type(delay) ~= "number" or type(ack) ~= "number" or type(fade) ~= "number"
        or delay < 0 or ack < 0 or fade < 0 then return end
    -- Keep a longer existing delay. Cap the extra wait at 1.5 seconds.
    local target = math.min(delay + 1500, math.max(ack, fade) + 1200)
    state.replayDelay = {original = delay}
    if delay < target then
        Engine.SetDvar(launchDelay, target)
        local actual = Engine.DvarInt(nil, launchDelay)
        if actual ~= delay then state.replayDelay.applied = actual end
    end
    print("PD-BO3 replay delay=" .. delay .. " ack=" .. ack .. " fade=" .. fade
        .. " effective=" .. tostring(state.replayDelay.applied or delay))
end

-- BOIII joins from the PRIVATE lobby. After a disconnect its GAME lobby
-- can still show L0RR or RRL1 and count remote slots as local controllers.
-- Preserve an intact private party even when the displayed game is stale.
local function incompleteGame()
    local types = Enum and Enum.LobbyType
    if not types or not totalSeats or not localParty(true) then return false end
    if rawCount() <= seats and not state.rejoining then return false end
    local _, owner, n = lobbyInfo(types.LOBBY_TYPE_GAME)
    if owner ~= "0" or type(n) ~= "number" or n >= totalSeats or n <= 0 then return false end
    local list = clients()
    if type(list) ~= "table" or #list ~= n then return false end
    local here = 0
    for _, row in ipairs(list) do
        if type(row) ~= "table" or flag(row.isLocal) == "?" then return false end
        if flag(row.isLocal) == "1" then here = here + 1 end
    end
    return here < seats and here < n
end

local function join(automatic)
    local controller = controllerInMenu()
    if not controller or state.repair or state.awaitPads or coolingDown() or not localParty() then return end
    if count() ~= seats and not (idle() and incompleteGame()) then return end
    state.preparing, state.rejoining = nil, nil
    state.pressed = Engine.milliseconds and Engine.milliseconds()
    print(automatic and "PD-BO3 connect auto" or "PD-BO3 connect manual")
    Engine.Exec(controller, "connect " .. host)
end
-- Re-arm a previously completed match on explicit input. In the closed
-- pre-match lobby this waits for a valid map, just like the first join.
-- Keep direct manual connection available if detection is unavailable.
local function requestRejoin()
    require("pd_rejoin")
end
-- Only request a network invitation after recovery has actually finished.
-- A successful LobbyVM call merely queued work, it did not create a party.
local function requestMap()
    state.preparing, state.repairFailed, state.awaitPads = nil, nil, nil
    if not pcall(requestRejoin) then
        join(false)
        return
    end
    state.rejoining = true
    print("PD-BO3 rejoin queued")
end

-- After the secondary pad leaves with B, adding it directly to the
-- remote GAME can fail. Only the guest primary can choose to leave this
-- exact partial group. B alone or an unsolicited offer must never do so.
local function splitGuest()
    local mode = navigation()
    if mode ~= "zm" and mode ~= "mp" then return false end
    local pads, n, leader, members = localRoster()
    return pads and leader == "0" and totalSeats and members == totalSeats - seats + n
        and n < seats and rawCount() == n
end

local function backWithParty(controller, choice)
    return pcall(Engine.LobbyVM_CallFunc, "GoBack", {controller=controller, withParty=choice})
end
-- With native 1+1 Campaign the GAME server may already count the
-- local player while the client's GAME still has no rows. Connecting
-- from that state can time out and take PRIVATE down with it.
local function campaignBlock(mode)
    if mode ~= "cp" or seats ~= 1 or totalSeats ~= 2 then return end
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    local client = Enum and Enum.LobbyModule and Enum.LobbyModule.LOBBY_MODULE_CLIENT
    local info, owner = lobbyInfo(game)
    -- PRIVATE can still be local after a successful GAME join.
    if owner == "0" then return "joined" end
    if not client or info ~= "1/1" then return end
    local view = query(Engine.LobbyGetSessionClients, client, game)
    local rows = view and view.sessionClients
    if type(rows) ~= "table" or #rows ~= 1 or flag(rows[1].isLocal) ~= "1" then return "pending" end
end

function state.manual(menu)
    local controller = controllerInMenu()
    if not controller or state.repair or coolingDown() then return end
    if campaignBlock(screen()) then return end
    local leaving = splitGuest()
    if leaving or emptyParty() or orphanSlot() then
        if beginRepair(controller, menu, leaving) then
            print("PD-BO3 rebuilding split guest party")
            local ok, result = backWithParty(controller, true)
            if not ok or result == false then state.repair, state.repairFailed = nil, true end
        end
        return
    end
    local pad = missingPad()
    if pad then addLocalPad(menu, pad); return end
    if not localParty() then return end
    if count() ~= seats and not (idle() and incompleteGame()) then return end
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    if game and flag(query(Engine.IsLobbyActive, game)) == "0" and not localRows(seats) then return end
    requestMap()
end

function state.title(mode)
    if campaignBlock(mode or screen()) then return nil end
    if state.repair then return busyLabel or label end
    if emptyParty() or orphanSlot() or splitGuest() then
        if state.repairFailed then return retryLabel or label end
        return rebuildLabel or label
    end
    local joined = incompleteGame() and seats or count()
    if joined ~= seats then
        local pad = missingPad()
        if addLabel and pad then
            return addLabel .. " " .. (pad+1) .. " (" .. joined .. "/" .. seats .. ")"
        end
        return label .. " (" .. joined .. "/" .. seats .. ")"
    end
    if state.rejoining then return waitLabel or label end
    return label
end

local previous, interval, lastTitle = nil, 0, nil
local lastLine, stable = nil, 0
local function localAtMenu(n)
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    return lan and Engine.GetLobbyNetworkMode() == lan
        and navigation() == "resume" and game and flag(query(Engine.IsLobbyActive, game)) == "0"
        and localParty(true, n) and localRows(n)
end
local function ready(mode)
    if not mode or state.repair or state.awaitPads or coolingDown() or not idle() or not localParty() then return false end
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    if campaignBlock(mode) then return false end
    if mode == state.preparing then
        local _, owner, members = lobbyInfo(game)
        return owner == "1" and members == seats and localParty(true)
            and count() == seats and localRows(seats)
    end
    if count() ~= seats then return incompleteGame() end
    if state.rejoining and incompleteGame() then return true end
    -- A guest already in J1's game lobby follows the host natively.
    if game then
        local active = flag(query(Engine.IsLobbyActive, game))
        if mode == "resume" and active == "0" then
            return localAtMenu(seats)
        end
        -- The old mode UI may still be visible with only a private party.
        if active == "0" and mode ~= "resume" then return localParty(true) and localRows(seats) end
        if active == "1" then
            local owner = flag(query(Engine.IsLobbyHost, game))
            if owner == "0" then return false end
            local members = query(Engine.GetLobbyClientCount, game)
            if type(members) == "number" and members ~= seats then return false end
            if (mode == "zm" or mode == "mp") and seats > 1 and owner == "1" and members == seats then
                return localParty(true) and localRows(seats)
            end
        end
    end
    return true
end

-- The mod may only seat the last two pads after opening the local mode.
-- A partial party gets a preparation-only key, never the resume invitation.
local function preparationKey()
    local n = count()
    if state.repair or not idle() or coolingDown() or n < 1 or n > seats then return end
    if n < seats and seats < 3 then return end
    if localAtMenu(n) then return n == seats and "resume" or "prepare" end
end
local detached = false
function state.prepareMode(key, attempt, mode)
    state.notified = true
    -- After leaving the former host's GAME, attempting to host a new
    -- solo ZM lobby can time out and take PRIVATE down with it. Wait for
    -- the confirmed map at mode selection instead.
    -- After a map the solo guest can still host a local GAME in the
    -- previous mode. Recreating it can time out and take PRIVATE down.
    -- Change the native settings and navigation only. The real map
    -- invitation is still required before connecting to the host.
    if pdPairTrial == true and totalSeats == 4 and seats == 1
        and ((key == "zm" and mode == "mp") or (key == "mp" and mode == "zm")) then
        local target = LobbyData.UITargets[mode == "zm" and "UI_ZMLOBBYLANGAME" or "UI_MPLOBBYLANGAME"]
        if key ~= previous or attempt <= (state.lastPrepare or 0) or attempt <= (state.lastAttempt or 0)
            or navigation() ~= key or controllerInMenu() ~= 0 or not ready(key)
            or not localParty(true) or not localRows(1) or rawCount() ~= 1
            or lobbyInfo(Enum.LobbyType.LOBBY_TYPE_GAME) ~= "1/1"
            or query(Engine.LobbyJoinCount) ~= 0 or not Enum.LobbyNetworkMode
            or query(Engine.GetLobbyNetworkMode) ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
            or type(target) ~= "table" or type(target.id) ~= "number" or not Engine.LobbyVM_CallFunc then return end
        state.lastPrepare = attempt
        local ok = pcall(function()
            local params = {controller=0, toTarget=target.id}
            if Engine.LobbyVM_CallFunc("LobbySettings", params) == false then return end
            -- Refresh the guest's own waiting room. The local preview
            -- does not choose the host map or the guest's class.
            local game = Enum.LobbyType.LOBBY_TYPE_GAME
            local map = mode == "mp" and "mp_sector" or "zm_zod"
            local rules = mode == "mp" and "tdm" or "zclassic"
            if target.maxClients then query(Engine.SetLobbyMaxClients, game, target.maxClients) end
            query(Engine.SetGametype, rules)
            query(Engine.GameLobbySetMap, map)
            query(Engine.SetDvar, "ui_mapname", map)
            query(Engine.SetDvar, "ui_gametype", rules)
            local model = query(Engine.CreateModel, query(Engine.GetGlobalModel), "lobbyRoot.selectedMapId")
            if model then query(Engine.SetModelValue, model, map) end
            if Engine.LobbyVM_CallFunc("UpdateUI", params) == false then return end
            state.preparing = mode
        end)
        print("PD-BO3 prepare switch " .. key .. " to " .. mode .. " sent=" .. tostring(ok and state.preparing == mode))
        return
    end
    if detached and mode == "zm" and key == "resume" then return end
    -- After returning to the mode picker, creating another local GAME
    -- can time out. Wait for the real map offer with both pads in PRIVATE.
    if detached and pdNativePair and mode == "mp" and key == "resume" then return end
    local campaign = mode == "cp" and seats == 1 and totalSeats == 2
    if previous ~= "resume" or (mode ~= "zm" and mode ~= "mp" and not campaign)
        or attempt <= (state.lastPrepare or 0) or attempt <= (state.lastAttempt or 0) then return end
    local controller = controllerInMenu()
    if not controller or screen() ~= "resume" or key ~= preparationKey() then return end
    local target = LobbyData.UITargets[campaign and "UI_CPLOBBYLANGAME"
        or mode == "zm" and "UI_ZMLOBBYLANGAME" or "UI_MPLOBBYLANGAME"]
    if type(target) ~= "table" or type(target.name) ~= "string" or target.name == ""
        or not Engine.LobbyVM_CallFunc then return end
    state.lastPrepare = attempt
    local ok = pcall(Engine.LobbyVM_CallFunc, "GoForward", {
        controller = controller, navToMenu = target.name, withParty = true, disbandParty = false})
    state.preparing = ok and mode or nil
    print("PD-BO3 prepare " .. mode .. (ok and "" or " unavailable"))
end

-- A PartyDeck module only reports its local mode and attempt number. Both
-- the automatic and the manual path issue the same direct BOIII command.
-- Recheck the lobby because ezz can dispatch the notification next frame.
function state.notify(mode, attempt)
    state.notified = true
    if attempt <= (state.lastAttempt or 0) or mode ~= previous then return end
    if not controllerInMenu() or screen() ~= mode or not ready(mode) then return end
    state.lastAttempt = attempt
    join(true)
end

local function poll(mode)
    -- Keep a Lua frame for ezz's resolution relative to __init__.lua.
    require("partydeck_" .. mode)
end

local function observeLobby(mode, used)
    if not mode then
        lastLine, stable = nil, 0
        return
    end
    local line
    if not idle() then
        line = "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " busy"
    else
        local ok
        ok, line = pcall(snapshot, mode, used)
        if not ok then line = "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " rows=?" end
    end
    -- A split seat can disappear within two seconds of connect. Observe
    -- during the cooldown without advancing the next join's stability test.
    local cooling = coolingDown()
    if lastLine ~= line then
        lastLine, stable = line, 0
        local elapsed = cooling and " +" .. (Engine.milliseconds() - state.pressed) .. "ms" or ""
        print(line .. elapsed)
    else
        stable = cooling and 0 or stable + 1
    end
end

-- A solo J4 can return to a remote GAME which the host has already left.
-- The local poller only grants this after a shared pair game and an
-- acknowledgement from the host that both GAME lists are local again.
local function stalePair()
    if detached or pdPairTrial ~= true or seats ~= 1 or totalSeats ~= 4
        or controllerInMenu() ~= 0 or (navigation() ~= "zm" and navigation() ~= "mp") or not idle() or coolingDown()
        or state.repair or state.rejoining or rawCount() ~= 1 or not localParty(true)
        or query(Engine.LobbyJoinCount) ~= 0 or flag(query(Engine.IsControllerBeingUsed, 0)) ~= "1"
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        or lobbyInfo(Enum.LobbyType.LOBBY_TYPE_GAME) ~= "3/0" then return end
    local party, list = privateClients(), clients()
    if describeRows(party) ~= "L0" or not party[1].xuid or type(list) ~= "table" or #list ~= 3 then return end
    local here = 0
    for _, row in ipairs(list) do
        if flag(row.isLocal) == "1" then
            if row.localController ~= 0 or row.xuid ~= party[1].xuid then return end
            here = here+1
        elseif flag(row.isLocal) ~= "0" then return end
    end
    return here == 1
end
function state.finishPair()
    if not stalePair() or stable < 5 or not Engine.LobbyVM_CallFunc then return end
    local choice = LuaEnums and LuaEnums.LEAVE_WITH_PARTY and LuaEnums.LEAVE_WITH_PARTY.WITH
    if choice == nil then return end
    detached = true
    local ok, accepted = backWithParty(0, choice)
    print("PD-BO3 J4 leave stale GAME sent=" .. tostring(ok and accepted ~= false))
end
local function observePairReturn()
    if pdPairTrial ~= true or seats ~= 1 or totalSeats ~= 4 or detached or stable < 5
        or lobbyInfo(Enum.LobbyType.LOBBY_TYPE_GAME) ~= "3/0" then return end
    if stable == 5 then
        print("PD-BO3 J4 return private=" .. describeRows(privateClients())
            .. " joins=" .. tostring(query(Engine.LobbyJoinCount))
            .. " net=" .. tostring(query(Engine.GetLobbyNetworkMode)) .. " ready=" .. tostring(stalePair()))
    end
    -- Let the host finish its two five-sample roster checks before
    -- reading this one-shot marker. Some HKS builds cache false modules.
    if stable >= 16 and stable < 32 and stalePair() then require("pd_detach") end
end

-- The native guest cannot add a second pad to the remote GAME after
-- a match. Only a fresh A on the missing pad can move this pair back
-- to their local menu. Never disconnect on B or on a LAN offer.
local function localLeader()
    local t, m = Enum.LobbyType, Enum.LobbyModule
    if not t or not m or not m.LOBBY_MODULE_CLIENT or controllerInMenu() ~= 0
        or state.repair or state.rejoining or state.awaitPads or coolingDown()
        or not idle() or rawCount() ~= 1 or query(Engine.LobbyJoinCount) ~= 0
        or flag(query(Engine.IsControllerBeingUsed, 0)) ~= "1"
        or flag(query(Engine.IsControllerBeingUsed, 1)) ~= "0"
        or not localParty(true, 1) or not samePrivate({[0]=true}, 1) then return end
    local view = query(Engine.LobbyGetSessionClients, m.LOBBY_MODULE_CLIENT, t.LOBBY_TYPE_PRIVATE)
    local list = view and view.sessionClients
    local party = privateClients()
    if describeRows(list) == "L0" and describeRows(party) == "L0" and list[1].xuid == party[1].xuid then
        return list[1].xuid
    end
end
if pdNativePair and seats == 2 and totalSeats == 4 then
    function state.retrySplit(pad)
        if pad ~= 1 or state.splitReturn or not Engine.LobbyVM_CallFunc then return end
        local mode = navigation()
        local pads, n, leader, members = localRoster()
        if (mode ~= "zm" and mode ~= "mp") or not pads or n ~= 1 or leader ~= "0"
            or (members ~= 2 and members ~= 3) then return end
        local id = localLeader()
        local choice = LuaEnums and LuaEnums.LEAVE_WITH_PARTY and LuaEnums.LEAVE_WITH_PARTY.WITH
        if not id or choice == nil then return end
        local ok, accepted = backWithParty(0, choice)
        if not ok or accepted == false then return end
        detached = true
        state.splitReturn = {id=id, mode=mode, left=18}
        print("PD-BO3 native pair return " .. mode)
    end
end

local function returnTick(mode)
    local job = state.splitReturn
    job.left = job.left - 1
    if job.left <= 0 or rawCount() ~= 1 or state.repair or not controllerInMenu()
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        or (mode and mode ~= "resume" and mode ~= job.mode) then
        state.splitReturn = nil
        return
    end
    if mode ~= "resume" or stable < 2 or not localAtMenu(1) or localLeader() ~= job.id then return end
    local menu = currentMenu()
    if not menu or menu.occludedBy or menu.m_inputDisabled or menu.m_disableAllButtonActions then return end
    state.splitReturn = nil
    addLocalPad(menu, 1)
end

local function tick()
    install()
    local controller = controllerInMenu()
    local mode = controller and screen()
    pcall(replayTiming, mode)
    local joined = mode and incompleteGame() and seats or count()
    observeLobby(mode, rawCount())
    if state.splitReturn then returnTick(mode) end
    if pdPairTrial == true and (mode == "zm" or mode == "mp") then pcall(observePairReturn) end
    repairTick(controller)
    reconcileFourth(controller, mode)
    if not controller then state.awaitPads, state.rejoining, state.repairFailed = nil, nil, nil end
    if state.awaitPads and mode and idle() and localParty(true) and localRows(seats) and joined == seats
        and stable >= 2 then
        state.awaitPads = nil
        requestMap()
    end
    local blocked = campaignBlock(mode)
    local pending = blocked == "pending"
    if pending and not state.cpPending then print("PD-BO3 cp wait for client GAME") end
    state.cpPending = pending
    local title = mode and state.title(mode)
    if (title or blocked) and lastTitle ~= title then
        lastTitle = title
        if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(controller) end
    end
    if state.repair then previous, interval = nil, 0; return end
    local key = mode
    if mode == "resume" and seats >= 3 and joined < seats then
        key = preparationKey()
    elseif not ready(mode) then
        key = nil
    end
    if not key then
        previous, interval = nil, 0
        return
    end
    if mode ~= previous then
        previous, interval = mode, 0
        return
    end
    -- Entering a mode briefly exposes the final navigation id while BO3
    -- is still rebuilding the split roster. Require two stable seconds.
    if stable < 4 then return end
    if interval > 0 then interval = interval - 1; return end
    -- The host may only be joinable for a short part of the loading
    -- screen. Check every half-second while the prepared lobby is waiting.
    -- On a replay the solo guest can already be in Zombies, with no
    -- prepareMode call. A two-second poll can miss the whole 3+1 window.
    local fourth = pdPairTrial == true and seats == 1 and totalSeats == 4
        and (mode == "zm" or mode == "mp" or (mode == "resume" and detached))
    local restoredPair = mode == "resume" and ((pdNativePair and detached) or
        (seats == 1 and totalSeats == 2 and state.lastAttempt ~= nil))
    interval = (fourth or restoredPair or mode == state.preparing) and 0 or 3
    state.notified = false
    pcall(poll, key)
    -- Some HKS builds cache even a module returning false. In that case
    -- use ezz's single-file loader for the private one-shot signal only.
    if not state.notified then
        Engine.Exec(controller, "lua_exec boiii/ui_scripts/partydeck_join/ready_" .. key .. ".lua")
    end
end
print("PD-BO3 frontend seats=" .. seats)
-- A map transition can detach the old timer even when the root survives.
startTimer(tick)
