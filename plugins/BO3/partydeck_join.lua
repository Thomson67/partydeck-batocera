-- Guest only. BOIII can keep the Lua globals but rebuild the entire frontend.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or not LUI or not LUI.roots
    or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
if not root or not root.addElement then return end
local state = rawget(_G, "__partydeck_join") or {}
rawset(_G, "__partydeck_join", state)
if state.root == root and state.timer and state.timer.close then state.timer:close() end
state.root = root

local modes = {UI_MPLOBBYLANGAME = "mp", UI_ZMLOBBYLANGAME = "zm",
               UI_CPLOBBYLANGAME = "cp", UI_CPLOBBYLANCUSTOMGAME = "cp",
               UI_MODESELECT = "resume"}
local function lobby(id)
    if not id or not LobbyData or not LobbyData.UITargets then return end
    local network = Engine.GetLobbyNetworkMode()
    if network ~= 0 and network ~= 1 then return end
    for key, mode in pairs(modes) do
        local target = LobbyData.UITargets[key]
        if target == id or (type(target) == "table" and target.id == id) then return mode end
    end
end

local function frontend()
    if Engine.GetCurrentMap() ~= "core_frontend" or not LobbyData then return end
    local playing = Engine.IsInGame and Engine.IsInGame()
    if playing and playing ~= 0 then return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
    local mode = lobby(LobbyData.GetLobbyNav and LobbyData.GetLobbyNav())
    if not mode and Engine.GetLobbyUIScreen then mode = lobby(Engine.GetLobbyUIScreen()) end
    local controller = Engine.GetPrimaryController()
    if not controller or controller < 0 then return end
    return mode, controller
end

local previous, cooldown, interval = nil, 0, 0
local function manual()
    local mode, controller = frontend()
    if not mode or cooldown > 0 or Engine.GetUsedControllerCount() ~= seats then return end
    cooldown = 10
    Engine.Exec(controller, "connect " .. host)
end

-- Rebuild the guest PC's private lobby with BOIII's own network-mode action.
local function resetLobby()
    local mode, controller = frontend()
    if mode ~= "resume" or cooldown > 0 or not Engine.LobbyVM_CallFunc then return end
    local lan = Enum and Enum.LobbyNetworkMode and Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
    if not lan then return end
    cooldown = 10
    Engine.LobbyVM_CallFunc("NetworkModeChanged", {controller = controller, networkMode = lan})
end

local function install()
    if not CoD or not CoD.LobbyMenus then return end
    local original = CoD.LobbyMenus.AddButtonsForTarget
    if type(original) ~= "function" or original == state.buttons then return end
    state.buttons = function(controller, id, ...)
        local buttons = original(controller, id, ...)
        local mode = lobby(id)
        if type(buttons) ~= "table" or not mode then return buttons end
        local function add(key, title, action)
            for _, button in ipairs(buttons) do
                if button.customId == key then return end
            end
            table.insert(buttons, {optionDisplay = title, customId = key,
                isLargeButton = false, isLastButtonInGroup = true, disabled = false,
                selected = false, action = action})
        end
        if mode ~= "resume" then
            add("partydeckJoin", label, function() state.manual() end)
        elseif Engine.LobbyVM_CallFunc and Enum and Enum.LobbyNetworkMode then
            add("partydeckReset", resetLabel, function() state.resetLobby() end)
        end
        return buttons
    end
    CoD.LobbyMenus.AddButtonsForTarget = state.buttons
end

-- Only a previously joined guest can get a resume command at mode selection.
-- Wait for the local split roster and lobby transitions on every attempt.
state.manual, state.resetLobby = manual, resetLobby
local timer
local function tick()
    if state.timer ~= timer then return end
    install()
    if cooldown > 0 then cooldown = cooldown - 1 end
    local mode, controller = frontend()
    if not mode or cooldown > 0 or Engine.GetUsedControllerCount() ~= seats then
        previous, interval = nil, 0
        return
    end
    if mode ~= previous then
        previous, interval = mode, 0
        return
    end
    if interval > 0 then interval = interval - 1; return end
    interval = 3
    Engine.Exec(controller, "exec gamesettings/partydeck/join_" .. mode .. ".cfg")
end
install()
timer = LUI.UITimer.newElementTimer(500, false, tick)
state.timer = timer
root:addElement(timer)
