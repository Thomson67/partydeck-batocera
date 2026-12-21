-- Only installed on the guest PC. BOIII may keep the Lua globals across maps.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or not LUI or not LUI.roots then return end
local map = Engine.GetCurrentMap()
if map and map ~= "" and map ~= "core_frontend" then return end
local state = rawget(_G, "__partydeck_join") or {}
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
    local list, seen = clients(), {}
    if type(list) ~= "table" or #list ~= n then return used end
    for _, row in ipairs(list) do
        if type(row) ~= "table" then return used end
        local pad = row.localController
        if flag(row.isLocal) ~= "1" or type(pad) ~= "number" or pad < 0 or pad >= 4
            or seen[pad] or flag(query(Engine.IsControllerBeingUsed, pad)) ~= "1" then return used end
        seen[pad] = true
    end
    return n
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
    local private, owner, members = lobbyInfo(types and types.LOBBY_TYPE_PRIVATE)
    local game, gameOwner, gameSize = lobbyInfo(types and types.LOBBY_TYPE_GAME)
    local pads, rows, remote = "", "", false
    local limit = query(Engine.GetMaxLocalControllers) or 4
    for i = 0, math.min(4, limit) - 1 do
        pads = pads .. flag(query(Engine.IsControllerBeingUsed, i))
    end
    local list = clients()
    if type(list) == "table" then
        for _, row in ipairs(list) do
            local here = flag(row.isLocal)
            if here == "0" then remote = true end
            rows = rows .. (here == "1" and "L" .. tostring(row.localController)
                or here == "0" and "R" or "?")
        end
    else rows = "?" end
    local line = "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " pads=" .. pads
        .. " private=" .. private .. " game=" .. game .. " rows=" .. rows
    -- Four visible players can be the intact 2+2 party after a match.
    -- Do not reset a full roster, even if a stale permission remains.
    if totalSeats and ((type(list) == "table" and #list >= totalSeats)
        or (type(gameSize) == "number" and gameSize >= totalSeats)) then return line end
    if game == "-" and (private == "-" or private == "0/0") then
        return line, "StartPartyLobby"
    end
    local nav = navigation()
    if nav and nav ~= "resume" and used > seats and owner == "1" and members == seats
        and gameOwner == "0" and (remote or (type(gameSize) == "number" and gameSize > seats)) then
        return line, "GoBack"
    end
    return line
end

local function localParty(confirmed)
    local private = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_PRIVATE
    if not private then return not confirmed end
    local info, owner, n = lobbyInfo(private)
    if confirmed then return owner == "1" and n == seats end
    return info ~= "-" and owner ~= "0" and (type(n) ~= "number" or n == seats)
end
local checkAfterBack = 0
local function join(automatic)
    local controller = controllerInMenu()
    if not controller or coolingDown() or count() ~= seats or not localParty() then return end
    checkAfterBack = 0
    state.pressed = Engine.milliseconds and Engine.milliseconds()
    print(automatic and "PD-BO3 connect auto" or "PD-BO3 connect manual")
    Engine.Exec(controller, "connect " .. host)
end
local function resetLobby(expected)
    local controller = controllerInMenu()
    local mode = controller and screen()
    if not mode or coolingDown() or not idle() or not Engine.LobbyVM_CallFunc then return end
    local ok, line, action = pcall(snapshot, mode, rawCount())
    if not ok or not action or (expected and line ~= expected) then return end
    state.pressed = Engine.milliseconds and Engine.milliseconds()
    -- Leave only the stale game lobby. Reloading the network mode also
    -- tears down the guest's healthy private party and can disable modes.
    print("PD-BO3 " .. action)
    if action == "GoBack" then
        checkAfterBack = 30
        Engine.LobbyVM_CallFunc("GoBack", {controller = controller, withParty = true})
    else
        checkAfterBack = 0
        Engine.LobbyVM_CallFunc("StartPartyLobby", {})
    end
    return true
end
state.manual, state.resetLobby = join, resetLobby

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
        local joined = count()
        local title = label
        if joined ~= seats then title = label .. " (" .. joined .. "/" .. seats .. ")" end
        add("partydeckJoin", title, function() state.manual() end)
        if Engine.LobbyVM_CallFunc and Enum and Enum.LobbyNetworkMode then
            add("partydeckReset", resetLabel, function() state.resetLobby() end)
        end
        return buttons
    end
end

local previous, interval, lastCount = nil, 0, nil
local lastLine, stable, requested, handled = nil, 0, false, false
local function ready(mode)
    if not mode or coolingDown() or not idle() or count() ~= seats or not localParty() then return false end
    -- A guest already in J1's game lobby follows the host natively.
    local game = Enum and Enum.LobbyType and Enum.LobbyType.LOBBY_TYPE_GAME
    if game then
        local active = flag(query(Engine.IsLobbyActive, game))
        -- Recreating only the private party can leave the old mode's UI
        -- visible. A verified local party can connect from there too.
        if active == "0" and mode ~= "resume" then return localParty(true) end
        if active == "1" then
            if flag(query(Engine.IsLobbyHost, game)) == "0" then return false end
            local members = query(Engine.GetLobbyClientCount, game)
            if type(members) == "number" and members ~= seats then return false end
        end
    end
    return true
end

-- A PartyDeck module only reports its local mode and attempt number. Both
-- the automatic and the manual path issue the same direct BOIII command.
-- Recheck the lobby because ezz can dispatch the notification next frame.
function state.notify(mode, attempt)
    if mode == "exit" then
        -- The launcher only supplies this after the host returns without us.
        -- The delayed callback must still see the same stale guest lobby.
        if not requested or requested ~= lastLine or attempt <= (state.lastExit or 0) then return end
        state.lastExit = attempt
        handled = resetLobby(requested)
        return
    end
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

local function observeLobby(controller, mode, used)
    if checkAfterBack > 0 then checkAfterBack = checkAfterBack - 1 end
    if not mode or coolingDown() then
        lastLine, stable, requested = nil, 0, false
        return
    end
    local line, stale
    if not idle() then
        line = "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " busy"
    else
        local ok
        ok, line, stale = pcall(snapshot, mode, used)
        if not ok then
            line, stale = "PD-BO3 " .. mode .. " used=" .. used .. "/" .. seats .. " rows=?", false
        end
    end
    if lastLine ~= line then
        lastLine, stable, requested = line, 0, false
        print(line)
    else
        stable = stable + 1
    end
    if not stale then
        if stable >= 6 and idle() then checkAfterBack = 0 end
        requested, handled = false, false
        return
    end
    -- If the native back action also dropped the private party, restore
    -- it once, only while both lobbies remain empty and idle for 3 s.
    if checkAfterBack > 0 and stable == 6 and stale == "StartPartyLobby" then
        handled = resetLobby(line)
        return
    end
    -- Let the native lobby settle for three seconds. Never discard local
    -- players just because extra controllers were plugged in.
    if not handled and (stable == 6 or stable == 16 or stable == 36) and Engine.LobbyVM_CallFunc then
        requested = line
        print("PD-BO3 ready_exit")
        Engine.Exec(controller, "lua_exec boiii/ui_scripts/partydeck_join/ready_exit.lua")
    end
end

local function tick()
    install()
    local controller = controllerInMenu()
    local mode = controller and screen()
    local joined = count()
    observeLobby(controller, mode, rawCount())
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
    interval = 3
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
