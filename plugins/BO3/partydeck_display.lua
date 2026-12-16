-- PartyDeck prepends a local table of numeric overrides for this private session.
-- Count joined controllers, not connected pads: the roster may change between matches.
if not Engine or not Engine.GetUsedControllerCount or not Engine.GetLobbyNetworkMode
    or not Engine.DvarInt or not Engine.SetDvar or rawget(_G, "__partydeck_view") then return end
if not LUI or not LUI.roots or not LUI.UITimer or not LUI.UITimer.newElementTimer then return end
local root = LUI.roots.UIRootFull or LUI.roots.UIRoot0
if not root or not root.addElement then return end
rawset(_G, "__partydeck_view", true)

local original = {}
local function update()
    if Engine.GetCurrentMap and Engine.GetCurrentMap() ~= "core_frontend" then return end
    local playing = Engine.IsInGame and Engine.IsInGame()
    if playing and playing ~= 0 then return end
    local mode = Engine.GetLobbyNetworkMode()
    local count = Engine.GetUsedControllerCount()
    if mode == nil or not count or count < 1 then return end
    if (mode == 0 or mode == 1) and count == 2 then
        for key, value in pairs(overrides) do
            if original[key] == nil then
                local current = Engine.DvarInt(nil, key)
                if current == 0 or current == 1 then
                    original[key] = current
                    if current ~= value then Engine.SetDvar(key, value) end
                end
            end
        end
    elseif next(original) then
        -- Release the two-player layout when a guest leaves or a third joins.
        -- Respect any later manual changes made in BO3's own menu.
        for key, value in pairs(original) do
            if value ~= overrides[key] and Engine.DvarInt(nil, key) == overrides[key] then
                Engine.SetDvar(key, value)
            end
        end
        original = {}
    end
end

root:addElement(LUI.UITimer.newElementTimer(250, false, update))
update()
