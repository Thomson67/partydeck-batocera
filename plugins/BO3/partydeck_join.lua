-- Only installed on the guest PC. BOIII may keep the Lua globals across maps.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or not LUI or not LUI.roots then return end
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

local function screen()
    local mode = Engine.GetLobbyUIScreen and lobby(Engine.GetLobbyUIScreen())
    return mode or (LobbyData and LobbyData.GetLobbyNav and lobby(LobbyData.GetLobbyNav()))
end

-- Keep manual actions independent of the auto-join timer and any stale
-- navigation/queue state after returning from a remote game.
local function coolingDown()
    if not state.pressed or not Engine.milliseconds then return false end
    local elapsed = Engine.milliseconds() - state.pressed
    return elapsed >= 0 and elapsed < 5000
end
local function count()
    return Engine.GetUsedControllerCount() or 0
end
local function manual()
    local controller = controllerInMenu()
    if not controller or coolingDown() or count() ~= seats then return end
    state.pressed = Engine.milliseconds and Engine.milliseconds()
    Engine.Exec(controller, "connect " .. host)
end
local function resetLobby()
    local controller = controllerInMenu()
    if not controller or coolingDown() or not Engine.LobbyVM_CallFunc then return end
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    if not lan then return end
    state.pressed = Engine.milliseconds and Engine.milliseconds()
    Engine.LobbyVM_CallFunc("NetworkModeChanged", {controller = controller, networkMode = lan})
end
state.manual, state.resetLobby = manual, resetLobby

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
local function tick()
    install()
    local controller = controllerInMenu()
    local mode = controller and screen()
    local joined = count()
    if mode and lastCount ~= joined then
        lastCount = joined
        if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(controller) end
    end
    if not mode or coolingDown() or joined ~= seats
        or (LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty()) then
        previous, interval = nil, 0
        return
    end
    if mode ~= previous then
        previous, interval = mode, 0
        return
    end
    if interval > 0 then interval = interval - 1; return end
    interval = 3
    local exec = Engine.ExecNow or Engine.Exec
    exec(controller, "exec gamesettings/partydeck/join_" .. mode .. ".cfg")
end
install()

-- Rebuild the private timer on frontend reload even when the root table
-- survives but its children have been detached during the map transition.
-- Buttons remain usable even on builds without the timer API.
local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
if not root or not root.addElement or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
if state.root == root and state.watcher and state.watcher.close then state.watcher:close() end
state.root = root
local timer
timer = LUI.UITimer.newElementTimer(500, false, function()
    if state.timer == timer then tick() end
end)
state.timer = timer
if LUI.UIElement and LUI.UIElement.new then
    state.watcher = LUI.UIElement.new()
    state.watcher:addElement(timer)
else
    state.watcher = timer
end
root:addElement(state.watcher)
