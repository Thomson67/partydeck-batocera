-- Appended to the HUD behaviour only in portrait tiles. CornerBox is
-- resized by the game for each set of counters, after the BSG is loaded.
local corner, quads, labels, matrix, preferredX, preferredScale
local parts = {"topleftcorner.hud", "bottomleftcorner.hud", "toprightcorner.hud",
               "bottomrightcorner.hud", "leftmiddle.leftbar", "rightmiddle.rightbar",
               "top.top", "bottom.top", "BoxMiddle.Bar"}

function self:onUpdate()
    if not quads then
        corner = getElement("Scene.Layer.CornerBox")
        if not corner then return end
        local frame = getElement("CornerBox.CornerBox.Group.CornerBox", corner)
        if not frame then return end
        local found = {}
        for i, name in ipairs(parts) do
            found[i] = getElement(name, frame)
            if not found[i] then return end
        end
        local rows = {}
        for i = 1, 4 do
            local parent = getElement("Text.Counter" .. i .. ".Counter", corner)
            if not parent then return end
            local label = getElement("Text", parent)
            if not label then return end
            rows[i] = {parent = parent, label = label}
        end
        quads, labels, matrix = found, rows, Matrix:new()
        preferredX = getAttribute(corner, "position.x")
        preferredScale = getAttribute(corner, "scale.x")
    end

    local x = getAttribute(corner, "position.x")
    local scale = getAttribute(corner, "scale.x")
    if scale <= 0 or preferredScale <= 0 then return end

    -- Each visible piece is a 100 x 100 quad. Its transform includes the
    -- native width animation, mesh pivot, and current parent scale.
    local left, right = math.huge, -math.huge
    local railLeft = math.huge
    for i, quad in ipairs(quads) do
        calculateGlobalTransform(quad, matrix)
        local half = 50 * (math.abs(matrix._11) + math.abs(matrix._21))
        left = math.min(left, matrix._41 - half)
        right = math.max(right, matrix._41 + half)
        if i == 5 or i == 6 then railLeft = math.min(railLeft, matrix._41) end
    end
    if right <= left then return end
    -- The root is a direct child of the identity HUD layer. Fit the live
    -- rectangle inside the portrait camera's 1280-unit canvas with a gutter.
    left, right = (left - x) / scale, (right - x) / scale
    -- Each Counter.Text is left-aligned in a 0.25-canvas-wide field.
    -- The game positions its counter groups independently of the nine-piece
    -- skin. Anchor each label inside the painted rail after native layout.
    local textLeft = (railLeft - x) / scale + 12
    right = math.max(right, textLeft + 320)
    for _, row in ipairs(labels) do
        calculateGlobalTransform(row.parent, matrix)
        local parentScale = matrix._11
        if math.abs(parentScale) > 0.0001 then
            local labelX = (x + textLeft * scale - matrix._41) / parentScale
            if math.abs(getAttribute(row.label, "position.x") - labelX) > 0.1 then
                setAttribute(row.label, "position.x", labelX)
            end
        end
    end
    local fit = math.min(preferredScale, 1248 / (right - left))
    local fitX = math.min(math.max(preferredX, -624 - left*fit), 624 - right*fit)
    if math.abs(scale - fit) > 0.0001 then
        setAttribute(corner, "scale.x", fit)
        setAttribute(corner, "scale.y", fit)
    end
    if math.abs(x - fitX) > 0.1 then setAttribute(corner, "position.x", fitX) end
end
