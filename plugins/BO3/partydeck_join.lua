-- Only installed on the guest PC. BOIII may keep the Lua globals across maps.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or not LUI or not LUI.roots then return end
local state = rawget(_G, "__partydeck_join") or {}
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
    return
end
rawset(_G, "__partydeck_join", state)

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

-- Keep manual actions independent of the auto-join timer and any stale
-- navigation/queue state after returning from a remote game.
local function coolingDown()
    if not state.pressed or not Engine.milliseconds then return false end
    local elapsed = Engine.milliseconds() - state.pressed
    return elapsed >= 0 and elapsed < 5000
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
local function lobbyInfo(kind)
    if not kind then return "?" end
    local active = flag(query(Engine.IsLobbyActive, kind))
    if active ~= "1" then return active == "0" and "-" or "?" end
    local hostFlag = flag(query(Engine.IsLobbyHost, kind))
    local n = query(Engine.GetLobbyClientCount, kind)
    return tostring(n or "?") .. "/" .. hostFlag, hostFlag, n
end
local function snapshot(mode, used)
    local types = Enum and Enum.LobbyType
    local private = lobbyInfo(types and types.LOBBY_TYPE_PRIVATE)
    local game = lobbyInfo(types and types.LOBBY_TYPE_GAME)
    local pads, rows = "", ""
    local limit = query(Engine.GetMaxLocalControllers) or 4
    for i = 0, math.min(4, limit) - 1 do
        pads = pads .. flag(query(Engine.IsControllerBeingUsed, i))
    end
    local list = clients()
    if type(list) == "table" then
        for _, row in ipairs(list) do
            local here = flag(row.isLocal)
            rows = rows .. (here == "1" and "L" .. tostring(row.localController)
                or here == "0" and "R" or "?")
        end
    else rows = "?" end
    return "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " pads=" .. pads
        .. " private=" .. private .. " game=" .. game .. " rows=" .. rows
end

local function localParty(confirmed)
    local private = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if not private then return not confirmed end
    local info, owner, n = lobbyInfo(private)
    if confirmed then return owner == "1" and n == seats end
    return info ~= "-" and owner ~= "0" and (type(n) ~= "number" or n == seats)
end

-- On a native replay BOIII's HostLaunchPump waits for client acknowledgements,
-- but ClientLaunchPump can already be loading the map with the menu gametype.
-- Give the host a short lead only when our duo is already in its full lobby.
-- Never touch the separate ...OnConnect timer used for the initial join.
local function replayTiming(mode)
    if seats ~= 2 or totalSeats ~= 4 or not Engine.DvarInt or not Engine.SetDvar then return end
    local types = Enum and Enum.LobbyType
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    local _, owner, members = lobbyInfo(types and types.LOBBY_TYPE_GAME)
    if mode ~= "zm" or not lan or Engine.GetLobbyNetworkMode() ~= lan or coolingDown()
        or owner ~= "0" or members ~= 4 or count() ~= 2 or not localParty(true) then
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
-- Never leave that lobby first: GoBack also destroys the private party.
local function incompleteGame()
    local types = Enum and Enum.LobbyType
    if not types or not totalSeats or rawCount() <= seats or not localParty(true) then return false end
    local _, owner, n = lobbyInfo(types.LOBBY_TYPE_GAME)
    if owner ~= "0" or type(n) ~= "number" or n >= totalSeats or n <= 0 then return false end
    local list = clients()
    if type(list) ~= "table" or #list ~= n then return false end
    for _, row in ipairs(list) do
        if type(row) == "table" and flag(row.isLocal) == "0" then return true end
    end
    return false
end

local function join(automatic)
    local controller = controllerInMenu()
    if not controller or coolingDown() or not localParty() then return end
    if count() ~= seats and not (idle() and incompleteGame()) then return end
    state.preparing = nil
    state.pressed = Engine.milliseconds and Engine.milliseconds()
    print(automatic and "PD-BO3 connect auto" or "PD-BO3 connect manual")
    Engine.Exec(controller, "connect " .. host)
end
state.manual = join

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
        local function add(key, title, action)
            for _, button in ipairs(buttons) do
                if button.customId == key then
                    button.optionDisplay = title
                    return
                end
            end
            table.insert(buttons, {optionDisplay = title, customId = key,
                isLargeButton = false, isLastButtonInGroup = true, disabled = false,
                selected = false, action = action})
        end
        local joined = incompleteGame() and seats or count()
        local title = label
        if joined ~= seats then title = label .. " (" .. joined .. "/" .. seats .. ")" end
        add("partydeckJoin", title, function() state.manual() end)
        return buttons
    end
end

local previous, interval, lastCount = nil, 0, nil
local lastLine, stable = nil, 0
local function localPairAtMenu()
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    return seats == 2 and totalSeats == 4 and lan and Engine.GetLobbyNetworkMode() == lan
        and navigation() == "resume" and game and flag(query(Engine.IsLobbyActive, game)) == "0"
        and localParty(true) and localRows(seats)
end
local function ready(mode)
    if not mode or coolingDown() or not idle() or not localParty() then return false end
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    if mode == "zm" and state.preparing then
        local _, owner, members = lobbyInfo(game)
        return owner == "1" and members == seats and localParty(true)
            and count() == seats and localRows(seats)
    end
    if count() ~= seats then return incompleteGame() end
    -- A guest already in J1's game lobby follows the host natively.
    if game then
        local active = flag(query(Engine.IsLobbyActive, game))
        if mode == "resume" and seats == 2 and totalSeats == 4 and active == "0" then
            return localPairAtMenu()
        end
        -- The old mode UI may still be visible with only a private party.
        if active == "0" and mode ~= "resume" then return localParty(true) end
        if active == "1" then
            local owner = flag(query(Engine.IsLobbyHost, game))
            if owner == "0" then return false end
            local members = query(Engine.GetLobbyClientCount, game)
            if type(members) == "number" and members ~= seats then return false end
            if mode == "zm" and seats > 1 and owner == "1" and members == seats then
                return localParty(true) and localRows(seats)
            end
        end
    end
    return true
end

-- Move the intact local party into Zombies. For 2+2 this is the only
-- pre-match action. The launcher sends a separate invitation for the map.
function state.prepareZombies(mode, attempt)
    state.notified = true
    if mode ~= "resume" or mode ~= previous or seats < 2
        or attempt <= (state.lastPrepare or 0) or attempt <= (state.lastAttempt or 0) then return end
    local controller = controllerInMenu()
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    if not controller or not lan or Engine.GetLobbyNetworkMode() ~= lan
        or not game or flag(query(Engine.IsLobbyActive, game)) ~= "0"
        or navigation() ~= mode or screen() ~= mode or not ready(mode)
        or not localParty(true) or not localRows(seats) then return end
    state.lastPrepare = attempt
    state.preparing = true
    local target = LobbyData.UITargets.UI_ZMLOBBYLANGAME
    local ok = type(target) == "table" and type(target.name) == "string" and target.name ~= ""
        and Engine.LobbyVM_CallFunc and pcall(Engine.LobbyVM_CallFunc, "GoForward", {
            controller = controller, navToMenu = target.name, withParty = true, disbandParty = false})
    print(ok and "PD-BO3 prepare zm" or "PD-BO3 prepare zm unavailable")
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

local function tick()
    install()
    local controller = controllerInMenu()
    local mode = controller and screen()
    pcall(replayTiming, mode)
    local joined = mode and incompleteGame() and seats or count()
    observeLobby(mode, rawCount())
    if mode and lastCount ~= joined then
        lastCount = joined
        if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(controller) end
    end
    if not ready(mode) then
        previous, interval = nil, 0
        return
    end
    if mode ~= previous then
        previous, interval = mode, 0
        return
    end
    -- Entering Zombies briefly exposes the final navigation id while BO3
    -- is still rebuilding the split roster. Require two stable seconds.
    if stable < 4 then return end
    if interval > 0 then interval = interval - 1; return end
    -- The host may only be joinable for a short part of the loading
    -- screen. Check every half-second while our prepared pair is waiting.
    interval = mode == "zm" and state.preparing and seats == 2 and totalSeats == 4 and 0 or 3
    state.notified = false
    pcall(poll, mode)
    -- Some HKS builds cache even a module returning false. In that case
    -- use ezz's single-file loader for the private one-shot signal only.
    if not state.notified then
        Engine.Exec(controller, "lua_exec boiii/ui_scripts/partydeck_join/ready_" .. mode .. ".lua")
    end
end
install()
print("PD-BO3 frontend seats=" .. seats)

-- Rebuild the private timer on frontend reload even when the root table
-- survives but its children have been detached during the map transition.
-- Buttons remain usable even on builds without the timer API.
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
