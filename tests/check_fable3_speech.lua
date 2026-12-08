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
distance = 16
sample(0)
assert(#writes == 1)
distance = 18
sample(0.15625)
distance = 20
sample(0.5)
distance = 22
sample(0.84375)
distance = 24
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

-- Two isolated game states share only the status file. Either physical slot
-- can be the host; the other instance alone applies the mixer gain.
local filename = os.tmpname()
local state = assert(io.open(filename, "wb"))
state:write(string.rep("\0", 512))
state:close()
local file = assert(io.open("scripts/fable3-nearby-speech.lua"))
local source = file:read("*a")
file:close()
local function instance(publisher)
    local sellers = {
        {uid = "stall-1", IsAlive = function() return true end},
        {uid = "shop-2", IsAlive = function() return true end}
    }
    local self = {gain = 1, writes = 0, live = true, sellers = sellers}
    local env = setmetatable({
        GeneralScriptManager = {Update = function() return "stock" end},
        Network = {IsInMultiplayer = function() return self.live end, IsInLiveGame = function() return false end},
        GetLocalHero = function() return localHero end,
        GetRemoteHero = function() return nil end,
        GUI = {GetEntityUIDAsString = function(actor) return actor.uid end},
        SearchTools = {
            StartNewSearch = function(kind) assert(kind == "creature"); return {} end,
            FilterWithEC = function(search, ec) assert(ec == "merchant"); search.filtered = true end,
            GetSearchResults = function(search) assert(search.filtered); return sellers end
        },
        Shopkeeper = {GetECType = function() return "merchant" end, IsAvailable = function() return true end},
        Talk = {
            IsAvailable = function() return true end,
            PartyDeckLineHalf = function(actor, _, high) return actor.line and actor.line[high and 1 or 2] or 0 end
        },
        GuildMessageManager = {
            IsAnyGuildDialogueBeingPlayed = function() return self.line ~= nil end,
            PartyDeckLine = function() return self.line[1], self.line[2] end
        },
        Sound = {SetSoundEffectVolume = function(gain)
            assert(not publisher, "host voice gain changed")
            self.gain, self.writes = gain, self.writes + 1
        end},
        io = {open = function(path, mode)
            assert(path == "pdguild.dat" and mode == (publisher and "r+b" or "rb"))
            self.file = assert(io.open(filename, mode))
            return self.file
        end}
    }, {__index = _G})
    local code = "local partydeckSpeechPublisher = " .. tostring(publisher) .. "\n" .. source
    if setfenv then setfenv(assert(loadstring(code)), env)() else assert(load(code, "speech", "t", env))() end
    function self:step()
        for _ = 1, 6 do assert(env.GeneralScriptManager.Update() == "stock") end
    end
    return self
end
local host, guest = instance(true), instance(false)
local jasper, theresa = {0xffff, 0xf123}, {0xffff, 0xf124}
local function pair(expected)
    host:step()
    guest:step()
    assert(host.gain == 1 and host.writes == 0 and guest.gain == expected)
end
guest.line = jasper
pair(1)
host.line = jasper
pair(0)
host.line = nil
pair(0) -- do not replay the tail of the same line
guest.line = theresa
pair(1)
host.line = theresa
pair(0)
host.line, guest.line = nil, nil
pair(1)
host.line = jasper
pair(1)
guest.line = theresa
pair(1)
pair(1) -- different low bits of the same high-bit tag
guest.line = jasper
pair(0)
for _ = 1, 12 do guest:step() end
assert(guest.gain == 1) -- host paused or gone
pair(0)
guest.live = false
pair(1)
guest.live = true
pair(1)
pair(0)
host.line, guest.line = nil, nil
host.sellers[1].line = jasper
guest.sellers[2].line = jasper
pair(1) -- same words, different sellers
guest.sellers[2].line = nil
guest.sellers[1].line = theresa
pair(1) -- same seller, different recording
guest.sellers[1].line = jasper
pair(0) -- same actor and recording even without remote hero coordinates
guest.sellers[2].line = theresa
pair(1) -- keep the second, guest-only seller audible
host.sellers[1].line, guest.sellers[2].line = nil, nil
pair(0) -- the guest is finishing the line the host already played
guest.sellers[1].line = nil
pair(1)
guest.sellers[1].line = jasper
pair(1) -- a new, guest-only occurrence of the same line
host.sellers[1].line = jasper
pair(0)
for _ = 1, 12 do guest:step() end
assert(guest.gain == 1)
pair(0)
assert(host.file:seek("set", 0))
assert(host.file:write("1111fffff1232222fffff123"))
guest:step()
assert(guest.gain == 1)
host.file:close()
guest.file:close()
os.remove(filename)
print("Fable III: shared Guild Seal and merchant lines, guest-only voices, host priority and stale status verified.")
