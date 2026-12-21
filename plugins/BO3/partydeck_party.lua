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

-- A failed exit may leave pad 1 marked as used after its row is gone.
-- Only act during an explicit repair and only for the native second pad.
local function stalePad(controller)
    return seats == 2 and Enum and Enum.LobbyType and controller == 0 and rawCount() == 2
        and flag(query(Engine.IsControllerBeingUsed, 1)) == "1"
        and flag(query(Engine.IsLobbyActive, Enum.LobbyType.LOBBY_TYPE_GAME)) == "0"
end
-- A real, locally owned party with only the primary present. Never
-- apply an add/remove action to a client of somebody else's GAME.
local function primaryOnly()
    local types = Enum and Enum.LobbyType
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    if seats ~= 2 or not types or not lan or Engine.GetLobbyNetworkMode() ~= lan
        or Engine.GetPrimaryController() ~= 0
        or flag(query(Engine.IsControllerBeingUsed, 0)) ~= "1" then return false end
    local _, owner, n = lobbyInfo(types.LOBBY_TYPE_PRIVATE)
    if owner ~= "1" or n ~= 1 then return false end
    local game, leader = lobbyInfo(types.LOBBY_TYPE_GAME)
    if game ~= "-" and leader ~= "1" then return false end
    local list = clients()
    if type(list) ~= "table" then return false end
    local here = 0
    for _, row in ipairs(list) do
        if type(row) ~= "table" or flag(row.isLocal) == "?" then return false end
        if flag(row.isLocal) == "1" then
            if row.localController ~= 0 then return false end
            here = here + 1
        end
    end
    return here == 1
end
local function canAddSecond()
    return LobbyAddLocalClient and rawCount() == 1 and primaryOnly()
        and flag(query(Engine.IsControllerBeingUsed, 1)) == "0"
end
local function addSecond(menu)
    if not menu or menu.occludedBy or menu.m_inputDisabled or menu.m_disableAllButtonActions
        or (menu.getParent and not menu:getParent()) or not idle() or not canAddSecond() then return end
    local now = query(Engine.milliseconds)
    if now and state.addedAt and now >= state.addedAt and now - state.addedAt < 1500 then return end
    state.addedAt = now
    print("PD-BO3 add second local pad")
    pcall(LobbyAddLocalClient, menu, 1)
    if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(1) end
end
local function orphanSlot()
    return stalePad(Engine.GetPrimaryController()) and primaryOnly()
end
local function releaseSecondary(job)
    if job.cleared or not stalePad(job.controller) or not LobbyRemoveLocalClientFromLobby then return end
    local menu = job.menu
    if not menu or (menu.getParent and not menu:getParent()) then
        local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
        menu = root and root.getFirstChild and root:getFirstChild()
        while menu and menu.menuName ~= "Lobby" do
            menu = menu.getNextSibling and menu:getNextSibling()
        end
    end
    if not menu or menu.occludedBy or menu.m_inputDisabled then return end
    job.cleared = true
    print("PD-BO3 release stale second slot")
    pcall(LobbyRemoveLocalClientFromLobby, menu, 1)
    return true
end
local function repairTick(controller)
    local job = state.repair
    if not job then return end
    local types = Enum.LobbyType
    job.ticks = job.ticks + 1
    if not controller or controller ~= job.controller or job.ticks > 22
        or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN then
        state.repair, state.repairFailed = nil, true
        print("PD-BO3 LAN party recovery stopped")
        return
    end
    if not idle() then job.stable, job.empty = 0, 0; return end
    if job.leaving then
        if flag(query(Engine.IsLobbyActive, types.LOBBY_TYPE_GAME)) ~= "0" then return end
        job.leaving, job.ticks = nil, 0
    end
    local _, owner, n = lobbyInfo(types.LOBBY_TYPE_PRIVATE)
    if owner == "1" and n and n >= 1 and n <= seats and localRows(n) then
        job.empty = 0
        job.stable = (job.members == n) and (job.stable + 1) or 1
        job.members = n
        if job.stable < 3 then return end
        if n == 1 and stalePad(controller) then
            if job.stable >= 7 and primaryOnly() then
                releaseSecondary(job)
            end
            return
        end
        state.repair = nil
        print("PD-BO3 LAN party restored " .. n .. "/" .. seats)
        if not hostPC then state.awaitPads = true end
        return
    end
    job.stable = 0
    -- Never clear a real local seat. If both slots still show as used but
    -- there is no private OR game roster, release just the stale second
    -- slot before the single retry. The primary is never signed out.
    if not emptyParty() then job.empty = 0; return end
    job.empty = (job.empty or 0) + 1
    if not job.reload and job.empty >= 3 then
        job.reload, job.empty = true, 0
        reloadLAN(controller)
        return
    end
    if job.empty < 7 then return end
    if releaseSecondary(job) then return end
    if job.empty >= 10 and not job.retried then
        job.retried = true
        reloadLAN(controller)
    end
end

local function beginRepair(controller, menu, leaving)
    if state.repair or not idle() or not Engine.LobbyVM_CallFunc then return end
    state.rejoining, state.preparing, state.awaitPads, state.repairFailed = nil, nil, nil, nil
    local job = {controller=controller, menu=menu, ticks=0, stable=0, leaving=leaving}
    state.repair = job
    if leaving then return job end
    if orphanSlot() then return end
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
        local title = state.title()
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

local function startTimer(tick)
    install()
    local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
    if not root or not root.addElement or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
    if state.root == root and state.timer and state.timer.close then state.timer:close() end
    state.root = root
    local timer
    timer = LUI.UITimer.newElementTimer(500, false, function()
        if state.timer == timer then tick() end
    end)
    state.timer = timer
    root:addElement(timer)
end

if hostPC then
    local map = Engine.GetCurrentMap()
    if map and map ~= "" and map ~= "core_frontend" then
        state.repair, state.repairFailed = nil, nil
        return
    end
    function state.manual(menu)
        local controller = controllerInMenu()
        if not controller or state.repair then return end
        if emptyParty() or orphanSlot() then beginRepair(controller, menu, false)
        elseif canAddSecond() then addSecond(menu) end
    end
    function state.title()
        if state.repair then return busyLabel end
        if emptyParty() or orphanSlot() then return state.repairFailed and retryLabel or rebuildLabel end
        if canAddSecond() then return addLabel .. " 2" end
    end
    local lastTitle
    startTimer(function()
        install()
        local controller = controllerInMenu()
        repairTick(controller)
        local title = controller and screen() and state.title()
        if title ~= lastTitle then
            lastTitle = title
            if title then
                local kind = Enum.LobbyType.LOBBY_TYPE_PRIVATE
                print("PD-BO3 host party used=" .. rawCount() .. " private=" .. lobbyInfo(kind))
            end
            if controller and ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(controller) end
        end
    end)
end
