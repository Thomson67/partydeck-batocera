-- Two portrait tiles each have their own HUD canvas. Simulate the box
-- changing width and sides as the game updates its localized counters.
Matrix = {new = function() return {} end}

local function tile(zoom)
    local box = {["position.x"] = 17, ["scale.x"] = zoom, ["scale.y"] = zoom}
    local frame = {}
    local scene = {x = -710, width = 400}
    local api = {
        self = {},
        getElement = function(path, parent)
            if path == "Scene.Layer.CornerBox" and not parent then return box end
            if path == "CornerBox.CornerBox.Group.CornerBox" and parent == box then return frame end
            assert(parent == frame)
            return path
        end,
        getAttribute = function(object, attribute) return object[attribute] end,
        setAttribute = function(object, attribute, value) object[attribute] = value end,
        calculateGlobalTransform = function(quad, out)
            local w = quad == "BoxMiddle.Bar" and scene.width or 24
            local x = scene.x + scene.width/2
            if quad:find("left") then x = scene.x + 12 end
            if quad:find("right") then x = scene.x + scene.width - 12 end
            out._41 = box["position.x"] + x*box["scale.x"]
            out._11, out._21 = w/100*box["scale.x"], 0
        end
    }
    setmetatable(api, {__index = _G})
    local file = assert(io.open("scripts/fable3-corner-panel.lua"))
    local source = file:read("*a")
    file:close()
    if setfenv then setfenv(assert(loadstring(source)), api)() else assert(load(source, "corner", "t", api))() end
    local function step()
        api.self:onUpdate()
        local x, s = box["position.x"], box["scale.x"]
        assert(x + scene.x*s >= -624.001)
        assert(x + (scene.x+scene.width)*s <= 624.001)
        assert(s == box["scale.y"])
        api.self:onUpdate()
        assert(math.abs(x-box["position.x"]) < 0.001)
        return s
    end
    assert(step() == zoom)
    assert(box["position.x"] > 17)
    scene.x = 340
    assert(step() == zoom)
    assert(box["position.x"] < 17)
    scene.x, scene.width = -750, 1500
    assert(step() < zoom)
    scene.x, scene.width = -300, 360
    assert(step() == zoom and box["position.x"] == 17)
end
for _, zoom in ipairs({1, 1.2, 1.4}) do tile(zoom) end
print("Fable III: left and right counters, long labels and original zoom restored in portrait HUD.")
