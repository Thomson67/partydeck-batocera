-- Guest only. PartyDeck supplies the host, pad count and label at launch.
if not Engine or not Engine.Exec or not Engine.GetPrimaryController
    or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.GetCurrentMap or Engine.GetCurrentMap() ~= "core_frontend"
    or rawget(_G, "__partydeck_join") then return end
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
    if Engine.GetCurrentMap() ~= "core_frontend" or not LobbyData or not LobbyData.GetLobbyNav then return end
    local playing = Engine.IsInGame and Engine.IsInGame()
    if playing and playing ~= 0 then return end
    if Engine.GetUsedControllerCount() ~= seats then return end
    if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
    return lobby(LobbyData.GetLobbyNav())
end

-- BOIII resolves local UI modules relative to this script. Refresh only
-- PartyDeck's own tiny status module, never the game or other mods.
local function readOffer()
    local pkg = rawget(_G, "package")
    if pkg and pkg.loaded then pkg.loaded.partydeck_bo3_match = nil end
    -- Keep this frame so BOIII can resolve the module's parent directory.
    local offer = require("partydeck_bo3_match")
    return offer
end

local attempted, previous
local cooldown = 0
local function join(offer)
    if cooldown > 0 or not ready() then return end
    local controller = Engine.GetPrimaryController()
    if not controller or controller < 0 then return end
    attempted, cooldown = offer or attempted, 10
    Engine.Exec(controller, "connect " .. host)
end

-- Use the same menu extension point as BO3 Local Splitscreen. The button
-- also allows a manual attempt if getInfo is unavailable on this build.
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
            selected = false, action = function() join(previous) end})
        return buttons
    end
end

local function tick()
    install()
    if cooldown > 0 then
        cooldown = cooldown - 1
        previous = nil
        return
    end
    local mode = ready()
    if not mode then
        previous = nil
        return
    end
    local ok, offer = pcall(readOffer)
    if not ok or type(offer) ~= "string" or not string.match(offer, "^" .. mode .. "%d+$")
        or offer == attempted then
        previous = nil
        return
    end
    -- Let the last controller finish joining before issuing a single command.
    if previous == offer then join(offer) end
    previous = offer
end
install()
root:addElement(LUI.UITimer.newElementTimer(500, false, tick))
