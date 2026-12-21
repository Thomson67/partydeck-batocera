-- Only mounted for the guest PC. PartyDeck supplies host, seats and label.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or rawget(_G, "__partydeck_join") then return end
if not LUI or not LUI.roots or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
if not root or not root.addElement then return end
rawset(_G, "__partydeck_join", true)

local modes = {UI_MPLOBBYLANGAME = "mp", UI_ZMLOBBYLANGAME = "zm",
               UI_CPLOBBYLANGAME = "cp", UI_CPLOBBYLANCUSTOMGAME = "cp"}
local function lobby(id)
    if not id or not LobbyData or not LobbyData.UITargets then return end
    local network = Engine.GetLobbyNetworkMode()
    if network ~= 0 and network ~= 1 then return end
    for key, mode in pairs(modes) do
        local target = LobbyData.UITargets[key]
        if target == id or (type(target) == "table" and target.id == id) then return mode end
    end
end

local function ready()
    if Engine.GetCurrentMap() ~= "core_frontend" or not LobbyData then return end
    local playing = Engine.IsInGame and Engine.IsInGame()
    if playing and playing ~= 0 then return end
    if Engine.GetUsedControllerCount() ~= seats then return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
    local id = LobbyData.GetLobbyNav and LobbyData.GetLobbyNav()
    if not id and Engine.GetLobbyUIScreen then id = Engine.GetLobbyUIScreen() end
    local controller = Engine.GetPrimaryController()
    if not controller or controller < 0 then return end
    return lobby(id), controller
end

local previous, cooldown = nil, 0
local function manual()
    local mode, controller = ready()
    if not mode or cooldown > 0 then return end
    cooldown = 10
    Engine.Exec(controller, "connect " .. host)
end

local installed = false
local function install()
    if installed or not CoD or not CoD.LobbyMenus then return end
    local original = CoD.LobbyMenus.AddButtonsForTarget
    if type(original) ~= "function" then return end
    installed = true
    CoD.LobbyMenus.AddButtonsForTarget = function(controller, id, ...)
        local buttons = original(controller, id, ...)
        if type(buttons) ~= "table" or not lobby(id) then return buttons end
        for _, button in ipairs(buttons) do
            if button.customId == "partydeckJoin" then return buttons end
        end
        table.insert(buttons, {optionDisplay = label, customId = "partydeckJoin",
            isLargeButton = false, isLastButtonInGroup = true, disabled = false,
            selected = false, action = manual})
        return buttons
    end
end

-- BOIII indexes gamesettings on startup and reads the selected cfg on each
-- exec. Only the matching mode gets a command, once per confirmed host map.
local interval = 0
local function tick()
    install()
    if cooldown > 0 then cooldown = cooldown - 1 end
    local mode, controller = ready()
    if not mode or mode ~= previous or cooldown > 0 then
        previous, interval = mode, 0
        return
    end
    if interval > 0 then interval = interval - 1; return end
    interval = 3
    Engine.Exec(controller, "exec gamesettings/partydeck/join_" .. mode .. ".cfg")
end
install()
-- Keep our timer separate from the offline and split-screen display timers.
local watcher = LUI.UIElement.new()
watcher:addElement(LUI.UITimer.newElementTimer(500, false, tick))
root:addElement(watcher)
