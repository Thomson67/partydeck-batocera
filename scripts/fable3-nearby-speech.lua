-- Runs in P2's local script manager. Fable owns both hero handles.
local function bothInScene(hero, partner)
    return Player.IsCutsceneInEffect(hero) and Player.IsCutsceneInEffect(partner)
end

local function dialogueGain()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then return 1 end
    local hero, partner = GetLocalHero(), GetRemoteHero()
    if not hero or not partner or not hero:IsAlive() or not partner:IsAlive() then
        return 1
    end
    local distance = GetDistanceBetweenEntities(hero, partner)
    if type(distance) ~= "number" or distance ~= distance or distance < 0 then return 1 end
    if distance <= 12 then return 0 end
    -- The heroes can be far apart during a shared foreground scene.
    -- A missing remote scene flag must still allow the normal distance fade.
    if Player and Player.IsCutsceneInEffect then
        local ok, shared = pcall(bothInScene, hero, partner)
        if ok and shared then return 0 end
    end
    if distance >= 18 then return 1 end
    local t = (distance - 12) / 6
    return t * t * (3 - 2 * t)
end

local function setGain(value)
    Sound.SetSoundEffectVolume(value)
end

local update = GeneralScriptManager.Update
local ticks, applied = 0, 1
GeneralScriptManager.Update = function(...)
    if ticks == 0 then
        local ok, gain = pcall(dialogueGain)
        if not ok then gain = 1 end
        if gain ~= applied and (gain == 1 or gain == 0 or math.abs(gain - applied) >= 0.01) then
            if pcall(setGain, gain) then applied = gain end
        end
    end
    ticks = (ticks + 1) % 6
    return update(...)
end
