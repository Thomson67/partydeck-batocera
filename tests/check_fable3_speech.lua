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
Sound = {SetSoundEffectVolume = function(gain) table.insert(writes, gain) end}
GeneralScriptManager = {Update = function(arg) updates = updates + 1; return arg end}
dofile("scripts/fable3-nearby-speech.lua")
local function sample()
    for _ = 1, 6 do assert(GeneralScriptManager.Update("stock") == "stock") end
end
sample()
assert(#writes == 0)
live = true
sample()
assert(writes[1] == 0.125)
sample()
assert(#writes == 1)
distance = 12
sample()
assert(writes[2] == 0.5625)
distance = 18
sample()
assert(writes[3] == 1)
distance = 5
sample()
alive = false
sample()
assert(writes[4] == 0.125 and writes[5] == 1)
alive = true
sample()
live = false
sample()
assert(writes[6] == 0.125 and writes[7] == 1)
live = true
sample()
GetRemoteHero = function() error("world unloading") end
sample()
assert(writes[8] == 0.125 and writes[9] == 1 and updates == 66)
print("Fable III: near, transition, far, disconnect and world unload restored the dialogue gain.")
