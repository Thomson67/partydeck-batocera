-- Run from the repository root with Lua or texlua.
local live, alive, distance = false, true, 0
local localHero = {IsAlive = function() return true end}
local remoteHero = {IsAlive = function() return alive end}
local writes, updates = {}, 0
Network = {IsInMultiplayer = function() return live end, IsInLiveGame = function() return false end}
GetLocalHero = function() return localHero end
GetRemoteHero = function() return remoteHero end
GetDistanceBetweenEntities = function(a, b)
    assert(a == localHero and b == remoteHero and alive)
    return distance
end
Player = {IsCutsceneInEffect = function(hero) return hero.inScene end}
Sound = {SetSoundEffectVolume = function(gain) table.insert(writes, gain) end}
GeneralScriptManager = {Update = function(arg) updates = updates + 1; return arg end}
dofile("scripts/fable3-nearby-speech.lua")

local function sample(expected)
    local previous = updates
    for _ = 1, 6 do assert(GeneralScriptManager.Update("stock") == "stock") end
    assert(updates == previous + 6)
    assert((writes[#writes] or 1) == expected)
end
sample(1)
assert(#writes == 0)
live = true
sample(0)
distance = 12
sample(0)
assert(#writes == 1)
distance = 15
sample(0.5)
distance = 18
sample(1)

-- A distant player hearing their own scene keeps the normal voice level.
localHero.inScene = true
sample(1)
remoteHero.inScene = true
sample(0)
localHero.inScene = false
sample(1)
remoteHero.inScene = false
distance = 3
sample(0)
alive = false
sample(1)
alive = true
sample(0)
live = false
sample(1)
live = true
sample(0)
GetRemoteHero = function() error("world unloading") end
sample(1)
print("Fable III: nearby dialogue, shared and individual scenes, separation and disconnect verified.")
