-- Appended after the phase observer on both PCs. Only the guest has
-- a network invitation handler. The host can rebuild its own LAN party.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or not LUI or not LUI.roots then return end
local stateKey = hostPC and "__pd_host_party" or "__partydeck_join"
local state = rawget(_G, stateKey) or {}
rawset(_G, stateKey, state)

local modes = {UI_MPLOBBYLANGAME = "mp", UI_ZMLOBBYLANGAME = "zm",
               UI_CPLOBBYLANGAME = "cp", UI_CPLOBBYLANCUSTOMGAME = "cp",
               UI_MODESELECT = "resume"}
local function offline()
    local network = Engine.GetLobbyNetworkMode()
    return network == 0 or network == 1
end
local function lobby(id)
    if not id or not LobbyData or not LobbyData.UITargets then return end
    for key, mode in pairs(modes) do
        local target = LobbyData.UITargets[key]
        if target == id or (type(target) == "table" and target.id == id) then return mode end
    end
end

local function controllerInMenu()
    if not offline() or Engine.GetCurrentMap() ~= "core_frontend" then return end
    local playing = Engine.IsInGame and Engine.IsInGame()
    if playing and playing ~= 0 then return end
    local controller = Engine.GetPrimaryController()
    if controller and controller >= 0 then return controller end
end

local function rawCount()
    return Engine.GetUsedControllerCount() or 0
end
-- BOIII reports controller slots, private/game lobby members and visible
-- rows separately. Never infer a local pad from a name or a remote row.
local function flag(value)
    if value == true or value == 1 then return "1" end
    if value == false or value == 0 then return "0" end
    return "?"
end
local function query(fn, ...)
    if not fn then return nil end
    local ok, result = pcall(fn, ...)
    if ok then return result end
    return nil
end
local function navigation()
    return LobbyData and lobby(query(LobbyData.GetLobbyNav))
end
local function screen()
    local nav = navigation()
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    if nav and (nav ~= "resume" or (game and flag(query(Engine.IsLobbyActive, game)) == "0")) then
        return nav
    end
    return lobby(query(Engine.GetLobbyUIScreen)) or nav
end
local function idle()
    return not LuaUtils or not LuaUtils.LobbyProcessQueueEmpty or LuaUtils.LobbyProcessQueueEmpty()
end
local function clients()
    local utility = CoD and CoD.LobbyUtility
    return utility and query(utility.GetClientList)
end
local function localRows(n)
    local list, seen = clients(), {}
    if type(list) ~= "table" or #list ~= n then return false end
    for _, row in ipairs(list) do
        if type(row) ~= "table" then return false end
        local pad = row.localController
        if flag(row.isLocal) ~= "1" or type(pad) ~= "number" or pad < 0 or pad >= 4
            or seen[pad] or flag(query(Engine.IsControllerBeingUsed, pad)) ~= "1" then return false end
        seen[pad] = true
    end
    return true
end
local function lobbyInfo(kind)
    if not kind then return "?" end
    local active = flag(query(Engine.IsLobbyActive, kind))
    if active ~= "1" then return active == "0" and "-" or "?" end
    local hostFlag = flag(query(Engine.IsLobbyHost, kind))
    local n = query(Engine.GetLobbyClientCount, kind)
    return tostring(n or "?") .. "/" .. hostFlag, hostFlag, n
end
local function privateClients()
    local host = Enum.LobbyModule and Enum.LobbyModule.LOBBY_MODULE_HOST
    local party = host and query(Engine.LobbyGetSessionClients, host, Enum.LobbyType.LOBBY_TYPE_PRIVATE)
    return party and party.sessionClients
end
local function describeRows(list)
    if type(list) ~= "table" then return "?" end
    local rows = ""
    for _, row in ipairs(list) do
        local here = flag(row.isLocal)
        rows = rows .. (here == "1" and "L" .. tostring(row.localController)
            or here == "0" and "R" or "?")
    end
    return rows
end
local function snapshot(mode, used)
    local types = Enum and Enum.LobbyType
    local private, owner = lobbyInfo(types and types.LOBBY_TYPE_PRIVATE)
    local game = lobbyInfo(types and types.LOBBY_TYPE_GAME)
    local pads, slots = "", ""
    local limit = query(Engine.GetMaxLocalControllers) or 4
    for i = 0, math.min(4, limit) - 1 do
        local active = flag(query(Engine.IsControllerBeingUsed, i))
        pads = pads .. active
        if hostPC and Engine.GetLocalClientNum then
            local slot = active == "1" and query(Engine.GetLocalClientNum, i)
            slots = slots .. (active == "0" and "-" or
                type(slot) == "number" and slot >= 0 and slot < 4 and tostring(slot) or "?")
        end
    end
    local privateRows = hostPC and owner == "1" and describeRows(privateClients())
    return "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " pads=" .. pads
        .. " private=" .. private .. " game=" .. game .. " rows=" .. describeRows(clients())
        .. (privateRows and " privateRows=" .. privateRows or "")
        .. (slots == "" and "" or " localByPad=" .. slots .. " primary=" .. tostring(query(Engine.GetPrimaryController)))
end

local function emptyParty()
    local types = Enum and Enum.LobbyType
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    if not types or not lan or Engine.GetLobbyNetworkMode() ~= lan
        or flag(query(Engine.IsLobbyActive, types.LOBBY_TYPE_GAME)) ~= "0" then return false end
    local private = types.LOBBY_TYPE_PRIVATE
    local active = flag(query(Engine.IsLobbyActive, private))
    local n = query(Engine.GetLobbyClientCount, private)
    if n ~= 0 and not (n == nil and active == "0") then return false end
    local rows = clients()
    return type(rows) == "table" and #rows == 0
end

local function reloadLAN(controller)
    local lan = Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    -- NetworkModeChanged dispatches ReloadPrivateLobby with the actual LAN
    -- mode. StartPartyLobby targets an online lobby and can leave 0/0 here.
    print("PD-BO3 reload empty LAN party")
    local ok, result = pcall(Engine.LobbyVM_CallFunc, "NetworkModeChanged", {
        controller = controller, networkMode = lan})
    return ok and result ~= false
end

-- PRIVATE counts local players. GAME also includes the other PC.
-- Read actual pad indices: after pad 1 leaves, the remaining rows may
-- be L0,L2,R. Neither #rows nor the private count identifies the vacancy.
local function localRoster()
    local types = Enum and Enum.LobbyType
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    if seats < 2 or not types or not lan or Engine.GetLobbyNetworkMode() ~= lan
        or Engine.GetPrimaryController() ~= 0 then return end
    local _, owner, n = lobbyInfo(types.LOBBY_TYPE_PRIVATE)
    if owner ~= "1" or type(n) ~= "number" or n < 1 or n > seats then return end
    local game, leader, members = lobbyInfo(types.LOBBY_TYPE_GAME)
    local list = clients()
    if type(list) ~= "table" or (game == "-" and #list ~= n)
        or (game ~= "-" and (members ~= #list or (leader ~= "0" and leader ~= "1"))) then return end
    local pads, here = {}, 0
    for _, row in ipairs(list) do
        if type(row) ~= "table" or flag(row.isLocal) == "?" then return end
        if flag(row.isLocal) == "1" then
            local pad = row.localController
            if type(pad) ~= "number" or pad % 1 ~= 0 or pad < 0 or pad >= seats
                or pads[pad] or flag(query(Engine.IsControllerBeingUsed, pad)) ~= "1" then return end
            pads[pad], here = true, here + 1
        end
    end
    if not pads[0] or here ~= n then return end
    return pads, n, leader, members
end

local function samePrivate(pads, n)
    -- localRoster checked GAME. Require PRIVATE to list exactly the same
    -- controllers, even if its count happens to match during a transition.
    local list = privateClients()
    if type(list) ~= "table" or #list ~= n then return end
    local seen = {}
    for _, row in ipairs(list) do
        if type(row) ~= "table" or flag(row.isLocal) ~= "1" or not pads[row.localController]
            or seen[row.localController] then return end
        seen[row.localController] = true
    end
    return true
end
-- A remote match can leave controller 3 marked used on a three-pad PC.
-- BOIII checks the raw count against GAME before allowing A. Adjusting
-- only our own counter would still leave SplitscreenLobbyRoomAvailable false.
local function surplusFourth()
    if seats ~= 3 or flag(query(Engine.IsControllerBeingUsed, 3)) ~= "1"
        or query(Engine.LobbyJoinCount) ~= 0 then return end
    local pads, n, leader, members = localRoster()
    if pads and leader == "1" and members == n and rawCount() == n + 1 and samePrivate(pads,n) then return n end
end
local fourthSamples, fourthTried, fourthRoster = 0, false, nil
local function reconcileFourth(controller, mode)
    if seats ~= 3 or not Engine.SetLocalClientToInactive then return end
    if flag(query(Engine.IsControllerBeingUsed, 3)) == "0" then fourthTried = false end
    local n = controller == 0 and (mode == "zm" or mode == "mp") and not state.repair
        and not fourthTried and idle() and surplusFourth()
    fourthSamples = n and (fourthRoster == n and fourthSamples + 1 or 1) or 0
    fourthRoster = n
    if fourthSamples < 5 then return end
    -- The same per-controller action used by BOIII's RemoveLocalPlayerFromTheLobby.
    -- Never toggle split screen or repeat an unacknowledged removal.
    fourthTried = true
    print("PD-BO3 release unlisted local pad=3")
    pcall(Engine.SetLocalClientToInactive, 3)
end

local trioHost = hostPC and seats == 3 and lanSeats == 4
local function missingPad(wanted)
    if not LobbyAddLocalClient then return end
    local pads, n, leader = localRoster()
    if not pads or leader == "0" or n >= seats or rawCount() ~= n then return end
    -- The mod can require the local mode lobby before it accepts pads 3/4.
    for pad = 1, seats - 1 do
        if (not wanted or wanted == pad) and not pads[pad]
            and flag(query(Engine.IsControllerBeingUsed, pad)) == "0"
            and (pad == 1 or navigation() == "zm" or navigation() == "mp"
                or (trioHost and wanted == pad and navigation() == "resume" and not leader
                    and samePrivate(pads, n))) then return pad end
    end
end
local function addLocalPad(menu, pad)
    if state.repair or not controllerInMenu() or not pad or not menu
        or menu.occludedBy or menu.m_inputDisabled or menu.m_disableAllButtonActions
        or (menu.getParent and not menu:getParent()) or not idle() or missingPad(pad) ~= pad then return end
    local now = query(Engine.milliseconds)
    if now and state.addedPad == pad and state.addedAt and now >= state.addedAt
        and now - state.addedAt < 1500 then return end
    state.addedAt, state.addedPad = now, pad
    print("PD-BO3 add local pad=" .. pad)
    pcall(LobbyAddLocalClient, menu, pad)
    if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(pad) end
end

if seats > 2 then state.retryPad = addLocalPad end

-- A slot can remain occupied after its row is gone. Never release a
-- primary or a listed player. Within a mode only allow explicit repair
-- of a modded, locally hosted group with no remote members.
local function orphanSlot()
    local types = Enum and Enum.LobbyType
    if seats < 2 or not types or Engine.GetPrimaryController() ~= 0 then return end
    local pads, n, leader, members = localRoster()
    if flag(query(Engine.IsLobbyActive, types.LOBBY_TYPE_GAME)) ~= "0"
        and not (seats > 2 and leader == "1" and members == n) then return end
    if not pads then
        if not emptyParty() then return end
        pads, n = {}, 0
    end
    local used = rawCount()
    if seats == 3 and flag(query(Engine.IsControllerBeingUsed, 3)) == "1" then
        if (leader == "1" and surplusFourth()) or (not leader and used > n) then return 3 end
        return
    end
    if used <= n or used > seats then return end
    for pad = seats - 1, 1, -1 do
        if not pads[pad] and flag(query(Engine.IsControllerBeingUsed, pad)) == "1" then return pad end
    end
end
local function currentMenu(menu)
    if not menu or (menu.getParent and not menu:getParent()) then
        for _, name in ipairs({"UIRootFull", "UIRoot0"}) do
            local root = LUI.roots[name]
            menu = root and root.getFirstChild and root:getFirstChild()
            while menu and menu.menuName ~= "Lobby" do
                menu = menu.getNextSibling and menu:getNextSibling()
            end
            if menu then break end
        end
    end
    return menu
end
local function releaseSecondary(job, pad, remove)
    remove = remove or LobbyRemoveLocalClientFromLobby
    if not pad or job.cleared[pad] or not remove or not localRoster() then return end
    local menu = currentMenu(job.menu)
    if not menu or menu.occludedBy or menu.m_inputDisabled or menu.m_disableAllButtonActions then return end
    job.cleared[pad] = true
    print("PD-BO3 release stale local pad=" .. pad)
    pcall(remove, menu, pad)
    return true
end

local function repairTick(controller)
    local job = state.repair
    if not job then return end
    local types = Enum.LobbyType
    job.ticks = job.ticks + 1
    local limit = 22 + math.max(0, seats - 2) * 7
    if not controller or controller ~= job.controller or job.ticks > limit
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN then
        state.repair, state.repairFailed = nil, true
        print("PD-BO3 LAN party recovery stopped")
        return
    end
    if trioHost and screen() ~= "resume" then state.repair = nil; return end
    if not idle() then job.stable, job.empty, job.absent = 0, 0, 0; return end
    if job.leaving then
        if flag(query(Engine.IsLobbyActive, types.LOBBY_TYPE_GAME)) ~= "0" then return end
        job.leaving, job.ticks = nil, 0
    end
    local pad = orphanSlot()
    job.absent = pad and (job.pad == pad and job.absent + 1 or 1) or 0
    job.pad = pad
    local _, owner, n = lobbyInfo(types.LOBBY_TYPE_PRIVATE)
    if owner == "1" and n and n >= 1 and n <= seats and localRows(n) then
        job.empty = 0
        job.stable = (job.members == n) and (job.stable + 1) or 1
        job.members = n
        if job.stable < 3 then return end
        if pad then
            if job.absent >= 7 then releaseSecondary(job, pad) end
            return
        end
        state.repair = nil
        print("PD-BO3 LAN party restored " .. n .. "/" .. seats)
        if not hostPC then state.awaitPads = true end
        return
    end
    job.stable = 0
    -- Never call RemoveLocalPlayer on an empty lobby, even manually:
    -- BOIII can fault in native code before an exception reaches Lua.
    if not emptyParty() then job.empty = 0; return end
    job.empty = (job.empty or 0) + 1
    if not job.reload and job.empty >= 3 then
        job.reload, job.empty = true, 0
        reloadLAN(controller)
        return
    end
    if job.empty >= 10 and not job.retried then
        job.retried = true
        reloadLAN(controller)
    end
end

local function beginRepair(controller, menu, leaving)
    if state.repair or not idle() or not Engine.LobbyVM_CallFunc then return end
    state.rejoining, state.preparing, state.awaitPads, state.repairFailed = nil, nil, nil, nil
    local job = {controller=controller, menu=menu, ticks=0, stable=0, leaving=leaving, cleared={}}
    state.repair = job
    if leaving then return job end
    if not emptyParty() then return end
    if reloadLAN(controller) then job.reload = true
    else state.repair, state.repairFailed = nil, true end
end

local function install()
    local menus = CoD and CoD.LobbyMenus
    -- Local Splitscreen also decorates this function every time its identity
    -- changes. Install once per menu table so the wrappers never chase each other.
    if not menus or state.menus == menus then return end
    local original = menus.AddButtonsForTarget
    if type(original) ~= "function" then return end
    state.menus = menus
    menus.AddButtonsForTarget = function(controller, id, ...)
        local buttons = original(controller, id, ...)
        local mode = lobby(id)
        if type(buttons) ~= "table" or not mode or not offline() then return buttons end
        local title = state.title(mode)
        local key = hostPC and "partydeckRepair" or "partydeckJoin"
        for index, button in ipairs(buttons) do
            if button.customId == key then
                if title then button.optionDisplay = title else table.remove(buttons, index) end
                return buttons
            end
        end
        if title then
            table.insert(buttons, {optionDisplay=title, customId=key,
                isLargeButton=false, isLastButtonInGroup=true, disabled=false,
                selected=false, action=function(_, _, pad, _, menu)
                    if pad == nil or pad == Engine.GetPrimaryController() then state.manual(menu) end
                end})
        end
        return buttons
    end
end

-- Observe the game's button models without consuming a press, changing
-- focus or writing the model. The mod can clear B before our listener.
local function bindTrace(menu, pad, button, key)
    if not key then return end
    local model = query(Engine.GetModel, query(Engine.GetModelForController, pad), "ButtonBits." .. key)
    local bindings = menu.__pdTrace
    local id = button .. pad
    if not model then return false end
    if bindings[id] == model then return true end
    local down, lastClear
    local function onChange(m)
        if bindings[id] ~= m or not controllerInMenu() or (menu.getParent and not menu:getParent()) then return end
        local value = Engine.GetModelValue(m)
        if type(value) ~= "number" then return end
        local pressed = CoD.BitUtility.IsBitwiseAndNonZero(value, Enum.LUIButtonFlags.FLAG_DOWN)
        local ms = query(Engine.milliseconds)
        local action = pressed and "down" or down and "up" or "clear"
        if pressed and down then return end
        if action == "clear" then
            if button ~= "B" or (ms and lastClear and ms - lastClear < 120) then return end
            lastClear = ms
        end
        down = pressed
        local port = query(Engine.GamepadsConnectedPort, pad)
        local blocked = menu.occludedBy or menu.m_inputDisabled or menu.m_disableAllButtonActions
        print("PD-BO3 UI ms=" .. tostring(ms or "?") .. " pad=" .. pad
            .. " port=" .. tostring(type(port) == "number" and port or "?") .. " " .. button .. " " .. action
            .. " mode=" .. (screen() or "?") .. " used=" .. flag(query(Engine.IsControllerBeingUsed, pad))
            .. " idle=" .. flag(idle()) .. " input=" .. (blocked and "blocked" or "open")
            .. " joins=" .. tostring(query(Engine.LobbyJoinCount) or "?"))
    end
    menu:subscribeToModel(model, function(m) pcall(onChange, m) end, false)
    bindings[id] = model
    return true
end
local function traceButtons()
    if not (hostPC and lanSeats or not hostPC and totalSeats) or not controllerInMenu()
        or not Enum or not Enum.LUIButton or not Enum.LUIButtonFlags or not Engine.GetModel
        or not Engine.GetModelForController or not CoD or not CoD.BitUtility then return end
    local menu = currentMenu()
    if not menu or not menu.subscribeToModel then return end
    menu.__pdTrace = menu.__pdTrace or {}
    local models = ""
    for pad = 0, seats - 1 do
        local a = bindTrace(menu, pad, "A", Enum.LUIButton.LUI_KEY_XBA_PSCROSS)
        local b = bindTrace(menu, pad, "B", Enum.LUIButton.LUI_KEY_XBB_PSCIRCLE)
        models = models .. " pad" .. pad .. "=" .. (a and "A" or "-") .. (b and "B" or "-")
    end
    if menu.__pdTrace.models ~= models then
        menu.__pdTrace.models = models
        print("PD-BO3 UI models" .. models)
    end
end
local function startTimer(tick)
    install()
    local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
    if not root or not root.addElement or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
    if state.root == root and state.timer and state.timer.close then state.timer:close() end
    state.root = root
    local timer
    timer = LUI.UITimer.newElementTimer(500, false, function()
        if state.timer == timer then
            if not pcall(traceButtons) and not state.traceWarning then
                state.traceWarning = true
                print("PD-BO3 UI button observer unavailable")
            end
            tick()
        end
    end)
    state.timer = timer
    root:addElement(timer)
end

if hostPC then
    local map = Engine.GetCurrentMap()
    if map and map ~= "" and map ~= "core_frontend" then
        state.repair, state.repairFailed, state.leave = nil, nil, nil
        state.trioReturn, state.paused, state.retryB, state.resuming = nil, nil, nil, nil
        return
    end
    -- With a fixed LAN trio, re-signing even one player after a ZM game
    -- can leave the host and client copies of PRIVATE out of sync. After
    -- lobby_hostTimeout BOIII evicts even the other split player. Keep the
    -- native seats and let B/A change readiness until the next game.
    local function returnedTrio(mode)
        if not trioHost or not state.trioReturn or (mode ~= "zm" and mode ~= "resume")
            or state.repair or state.leave or controllerInMenu() ~= 0
            or not idle() or query(Engine.LobbyJoinCount) ~= 0 then return end
        local pads, n, leader, members = localRoster()
        return n == 3 and leader == "1" and members == n and samePrivate(pads, n)
    end
    local function pausePad(pad)
        state.paused = state.paused or {}
        state.paused[pad] = true
        -- Local Splitscreen repeats the stock removal for six ticks, even
        -- after a quick A. Never reinterpret those retries as another B.
        state.retryB = state.retryB or {}
        state.retryB[pad] = 7
        print("PD-BO3 pause local pad=" .. pad)
    end
    function state.resumePad(pad)
        if not state.paused or not state.paused[pad] or not returnedTrio(navigation()) then return end
        state.paused[pad] = nil
        if not next(state.paused) then state.paused = nil end
        state.resuming = 2
        print("PD-BO3 resume local pad=" .. pad)
        return true
    end
    local function pauseTick(mode)
        if state.resuming then state.resuming = state.resuming > 1 and state.resuming - 1 or nil end
        if state.retryB then
            for pad = 1, 2 do
                local ticks = state.retryB[pad]
                if ticks then state.retryB[pad] = ticks > 1 and ticks - 1 or nil end
            end
        end
        if not state.trioReturn then return end
        if (mode and mode ~= "resume" and mode ~= "zm")
            or flag(query(Engine.IsLobbyActive, Enum.LobbyType.LOBBY_TYPE_GAME)) == "0" then
            state.trioReturn, state.paused, state.retryB = nil, nil, nil
        elseif state.paused and idle() and (mode == "zm" or mode == "resume") then
            local pads, n, leader, members = localRoster()
            if pads and (n ~= seats or leader ~= "1" or members ~= n) then state.paused = nil end
        end
    end
    -- Local Splitscreen can forward several B presses in the same frame.
    -- Keep its button handling and reservations intact. Serialize only the
    -- final stock actions on a locally owned, modded LAN lobby.
    local function leaveContext(menu)
        if not menu or (menu.getParent and not menu:getParent()) or state.repair
            or controllerInMenu() ~= 0 or not Enum.LobbyNetworkMode
            or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN then return end
        local mode = navigation()
        if mode == "zm" or mode == "mp" then return mode end
    end
    local function sendLeave(job, pad)
        job.pad, job.stable, job.ticks = pad, 0, 0
        job.eligible[pad] = nil
        print("PD-BO3 leave local pad=" .. pad)
        job.remove(job.menu, pad)
        job.gone = flag(query(Engine.IsControllerBeingUsed, pad)) == "0"
    end
    local releasing
    local function installLeaveGuard()
        local base = CoD and CoD.LobbyBase
        if seats < 3 or not lanSeats or not base or state.leaveBase == base then return end
        local remove, back = base.RemoveLocalPlayerFromTheLobby, base.LobbyGoBack
        if type(remove) ~= "function" or type(back) ~= "function" then return end
        state.leaveBase, state.leave = base, nil
        state.stockRemove = remove
        -- A held GAME makes the PC mode picker ask to disband a second
        -- time. Confirm exit as the stock solo picker would. Cancelling
        -- must leave both sessions untouched.
        local function confirmExit(pad)
            return pad == 0 and state.heldTrio and type(OpenPCQuit) == "function"
                and navigation() == "resume" and returnedTrio("resume")
        end
        local quit = base.LobbyQuitOrLeaveParty
        if trioHost and type(quit) == "function" then
            base.LobbyQuitOrLeaveParty = function(menu, pad)
                if confirmExit(pad) then
                    print("PD-BO3 confirm quit with retained GAME")
                    return OpenPCQuit(menu, menu, pad)
                end
                return quit(menu, pad)
            end
        end
        local launch = base.LaunchGame
        if trioHost and type(launch) == "function" then
            base.LaunchGame = function(...)
                if (state.paused or state.resuming) and navigation() == "zm" and controllerInMenu() == 0 then
                    print("PD-BO3 waiting for paused players")
                    return
                end
                return launch(...)
            end
        end
        base.RemoveLocalPlayerFromTheLobby = function(menu, pad)
            if releasing == pad then return remove(menu, pad) end
            -- The mod can still have a B listener on the pre-match menu.
            -- Resolve the live menu when the button is pressed, never later.
            menu = currentMenu(menu) or menu
            local mode = leaveContext(menu)
            if trioHost and controllerInMenu() == 0 and pad ~= 0 and emptyParty() then return end
            if state.retryB and state.retryB[pad] then return end
            if (pad == 1 or pad == 2) and returnedTrio(navigation()) then
                pausePad(pad)
                return
            end
            if not mode or type(pad) ~= "number" or pad < 1 or pad >= seats then return remove(menu, pad) end
            local job = state.leave
            if job and job.mode == mode and job.menu == menu then
                -- The mod also retries the same pad until BOIII clears it.
                if job.eligible[pad] then
                    job.eligible[pad] = nil
                    table.insert(job.pending, pad)
                    print("PD-BO3 leave queued pad=" .. pad)
                end
                return
            end
            local pads, n, leader, members = localRoster()
            if not pads or not pads[pad] or leader ~= "1" or n ~= members or not idle() then
                return remove(menu, pad)
            end
            job = {mode=mode, menu=menu, eligible=pads, pending={}, remove=remove}
            state.leave = job
            sendLeave(job, pad)
        end
        base.LobbyGoBack = function(menu, pad)
            if confirmExit(pad) then
                print("PD-BO3 confirm back with retained GAME")
                return OpenPCQuit(menu, menu, pad)
            end
            local job = state.leave
            if pad == 0 and job and job.menu == menu and leaveContext(menu) == job.mode then
                job.back = back
                return
            end
            return back(menu, pad)
        end
    end
    local function leaveTick()
        local job = state.leave
        if not job then return end
        local menu = job.menu
        job.ticks = job.ticks + 1
        if leaveContext(menu) ~= job.mode or job.ticks > 14 or menu.occludedBy then
            state.leave = nil
            print("PD-BO3 leave stopped pad=" .. job.pad)
            return
        end
        local pads, n, leader, members = localRoster()
        if pads and (leader ~= "1" or n ~= members) then state.leave = nil; return end
        if flag(query(Engine.IsControllerBeingUsed, job.pad)) == "0" then
            job.gone = true
        elseif job.gone and pads and pads[job.pad] then
            -- A has already put this player back. Discard stale requests.
            state.leave = nil
            return
        end
        local ready = idle() and pads and not pads[job.pad] and rawCount() == n
            and not menu.m_inputDisabled and not menu.m_disableAllButtonActions
        job.stable = ready and job.stable + 1 or 0
        if job.stable < 2 then return end
        print("PD-BO3 leave confirmed pad=" .. job.pad)
        while #job.pending > 0 do
            local pad = table.remove(job.pending, 1)
            if pads[pad] then
                sendLeave(job, pad)
                if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(pad) end
                return
            end
        end
        state.leave = nil
        -- Only replay an explicit J1 request through the normal prompt.
        if job.back then job.back(menu, 0) end
    end
    installLeaveGuard()
    -- Some departures bypass LobbyBase altogether. Remember actual local
    -- members, not merely used bits. A pad just joining must never be
    -- mistaken for one that has left.
    local listed, missing, released, watchedMode = {}, {}, {}, nil
    local function reconcileDepartures(controller, mode)
        if seats < 3 or not lanSeats then return end
        local resume = trioHost and mode == "resume"
        if controller ~= 0 or state.repair or (not resume and mode ~= "zm" and mode ~= "mp") then
            listed, missing, released, watchedMode = {}, {}, {}, nil
            return
        end
        if mode ~= watchedMode then
            -- Only carry departures actually observed in GAME. A newly
            -- activated controller can legitimately be waiting for its row.
            if resume then
                listed, missing = missing, {}
            else
                listed, missing, released = {}, {}, {}
            end
            watchedMode = mode
        end
        local pads, n, leader, members = localRoster()
        local localOnly = (not resume and leader == "1" and n == members)
            or (resume and flag(query(Engine.IsLobbyActive, Enum.LobbyType.LOBBY_TYPE_GAME)) == "0")
        if not pads or not localOnly or not idle() or query(Engine.LobbyJoinCount) ~= 0 then
            missing = {}
            if resume and (not pads or not localOnly) then listed = {} end
            return
        end
        local used = rawCount()
        if used > n and not samePrivate(pads, n) then
            if not state.privateMismatch then print("PD-BO3 waiting for matching PRIVATE rows") end
            state.privateMismatch, missing = true, {}
            return
        end
        state.privateMismatch = nil
        for pad = seats-1, 1, -1 do
            if pads[pad] then
                listed[pad], missing[pad], released[pad] = not resume, nil, nil
            elseif flag(query(Engine.IsControllerBeingUsed, pad)) ~= "1" then
                listed[pad], missing[pad], released[pad] = nil, nil, nil
            elseif listed[pad] and used > n and used <= seats and not released[pad] then
                missing[pad] = (missing[pad] or 0) + 1
                if missing[pad] == 1 then print("PD-BO3 unlisted active pad=" .. pad) end
                -- Allow the mod's six retry ticks and both native lists to
                -- settle. Recheck all players before the next release.
                if missing[pad] >= 7 then
                    releasing = pad
                    -- Don't enqueue another six removal attempts in the mod:
                    -- they could outlive the transition or a fresh A press.
                    local stock = trioHost and CoD and state.leaveBase == CoD.LobbyBase and state.stockRemove
                    releaseSecondary({cleared=released}, pad, stock)
                    releasing = nil
                    return
                end
            else
                missing[pad] = nil
            end
        end
    end
    function state.stalePad(pad)
        if not listed[pad] or state.repair or watchedMode ~= navigation() then return false end
        local pads, n, leader, members = localRoster()
        if not pads or pads[pad] or rawCount() <= n then return false end
        if trioHost and watchedMode == "resume" then
            return not leader and samePrivate(pads, n)
        end
        return leader == "1" and n == members
    end
    local armed, absent = false, 0
    function state.manual(menu)
        local controller = controllerInMenu()
        if not controller or state.repair or state.leave then return end
        if state.paused and returnedTrio(navigation()) then
            for pad = 1, 2 do state.resumePad(pad) end
            return
        end
        if emptyParty() or orphanSlot() then
            if trioHost and (screen() ~= "resume" or (query(Engine.LobbyJoinCount) or 0) ~= 0) then return end
            armed, absent = false, 0
            beginRepair(controller, menu, false)
        else addLocalPad(menu, missingPad()) end
    end
    function state.title(target)
        if state.paused and (not target or target == "zm" or target == "resume") then
            return "PAUSE" .. (state.paused[1] and " P2" or "") .. (state.paused[2] and " P3" or "") .. "  [A]"
        end
        if state.repair or emptyParty() or orphanSlot() then
            if trioHost and ((target and target ~= "resume") or screen() ~= "resume") then return end
            if state.repair then return busyLabel end
            return state.repairFailed and retryLabel or rebuildLabel
        end
        local pad = missingPad()
        if pad then return addLabel .. " " .. (pad + 1) end
    end
    -- PRIVATE can disappear or remain active with zero players and no
    -- owner. Request one refresh after a known local party disappears.
    local function restoreLostHost(controller, mode)
        if seats < 3 or not controller or not mode or not idle() or state.repair
            or not Engine.LobbyVM_CallFunc then absent = 0; return end
        local types = Enum and Enum.LobbyType
        if not types then return end
        local _, n, leader = localRoster()
        if leader == "1" and n == seats and (mode == "zm" or mode == "mp") then
            armed, absent = true, 0
        elseif armed and emptyParty() and rawCount() > 0 then
            local private = lobbyInfo(types.LOBBY_TYPE_PRIVATE)
            if private ~= "-" and private ~= "0/0" then absent = 0; return end
            if trioHost and (mode ~= "resume" or (query(Engine.LobbyJoinCount) or 0) ~= 0) then
                absent = 0
                return
            end
            absent = absent + 1
            if absent == 5 then
                armed, absent = false, 0
                reloadLAN(controller)
            end
        else
            absent = 0
        end
    end
    local lastTitle, lastRoster, lastLobbyVM
    startTimer(function()
        install()
        installLeaveGuard()
        leaveTick()
        local controller = controllerInMenu()
        repairTick(controller)
        local mode = controller and screen()
        if controller then
            if trioHost and Engine.GetGlobalModel then
                local model = query(Engine.GetModel, query(Engine.GetGlobalModel), "lobbyRoot.pdTrio")
                local status = model and query(Engine.GetModelValue, model)
                if type(status) == "string" and status ~= lastLobbyVM then
                    lastLobbyVM = status
                    state.heldTrio = status == "keep GAME pads=012"
                    if status == "ZM match ended" or status == "keep GAME pads=012"
                        or status == "resume GAME pads=012" then state.trioReturn = true end
                    print("PD-BO3 LobbyVM " .. status)
                end
            end
            local detail = "host " .. (mode or "?") .. (idle() and "" or " busy")
            local ok, line = pcall(snapshot, detail, rawCount())
            if ok and line ~= lastRoster then print(line); lastRoster = line end
        end
        if trioHost then pauseTick(mode) end
        reconcileFourth(controller, mode)
        reconcileDepartures(controller, mode)
        restoreLostHost(controller, mode)
        local title = mode and state.title()
        if title ~= lastTitle then
            lastTitle = title
            if controller and trioHost and state.trioReturn and CoD and CoD.perController
                and CoD.perController[controller] then
                -- LobbyButtons ignores a bare refresh in LAN Zombies.
                -- It consumes this UI flag on the next button update.
                CoD.perController[controller].localClientChanged = true
                local update = query(Engine.CreateModel, query(Engine.GetGlobalModel), "lobbyRoot.lobbyButtonUpdate")
                if update then query(Engine.ForceNotifyModelSubscriptions, update) end
            elseif controller and ForceLobbyButtonUpdate then
                ForceLobbyButtonUpdate(controller)
            end
        end
    end)
end
