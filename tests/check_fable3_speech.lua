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
state:write(string.rep("\0", 2048))
state:close()
local file = assert(io.open("scripts/fable3-nearby-speech.lua"))
local source = file:read("*a")
file:close()
local function instance(publisher)
    local sellers = {
        {uid = "stall-1", IsAlive = function() return true end},
        {uid = "shop-2", IsAlive = function() return true end}
    }
    for i, seller in ipairs(sellers) do
        seller.x, seller.y = i*10, -5
        function seller:GetPosition()
            return {GetX=function() return self.x end, GetY=function() return self.y end, GetZ=function() return 0 end}
        end
    end
    local self = {gain = 1, writes = 0, live = true, sellers = sellers, gui = {},
                  butler = {IsAlive = function() return true end}}
    local butlerManager = {TalkManager = {GetEntityWithName = function(_, name, kind)
        assert(name == "GUI_Butler" and kind == "Creature")
        return self.butler
    end}}
    local env = setmetatable({
        GeneralScriptManager = {Update = function() return "stock" end},
        Network = {IsInMultiplayer = function() return self.live end, IsInLiveGame = function() return false end},
        GetLocalHero = function() return localHero end,
        GetRemoteHero = function() if self.distance then return remoteHero end end,
        GetDistanceBetweenEntities = function() return self.distance end,
        GUI = {GetEntityUIDAsString = function(actor) return actor.uid end},
        GUI_ScriptTable = self.gui,
        GameComponentSwitchManager = {IsGUIActive = function() return self.gui.CurrentLocalGuiRoomName ~= nil end},
        GUILayers = {IsLayerActive = function(layer) assert(layer == "Jasper"); return self.hasJasper end},
        Guild = {IsLocalHeroInLocalGUI = function() return self.owner end},
        ButlerSpeechManager = butlerManager,
        SearchTools = {
            StartNewSearch = function(kind) assert(kind == "creature"); return {} end,
            FilterWithEC = function(search, ec) assert(ec == (publisher and "merchant" or "speaker")); search.filtered = true end,
            GetSearchResults = function(search) assert(search.filtered); return sellers end
        },
        Shopkeeper = {GetECType = function() return "merchant" end, IsAvailable = function() return publisher end},
        Talk = {
            GetECType = function() return "speaker" end,
            IsTalking = function(actor) return actor.talking or (publisher and actor.line ~= nil) end,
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
    function self:step(frames)
        for _ = 1, frames or 6 do assert(env.GeneralScriptManager.Update() == "stock") end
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
pair(0) -- an unrelated speaker cannot reopen the shared voice during its line
host.sellers[1].line, guest.sellers[2].line = nil, nil
pair(0) -- the guest is finishing the line the host already played
guest.sellers[1].line = nil
pair(1)
guest.sellers[1].line = jasper
pair(1) -- a new, guest-only occurrence of the same line
host.sellers[1].line = jasper
pair(0)
-- Guest replicas at the same stall can lack both the shop AI and a common UID.
guest.sellers[1].uid, guest.sellers[1].x = "replica", host.sellers[1].x + 1
guest.distance = 70
pair(0)
guest.sellers[1].line = nil
pair(1)
guest.sellers[1].line, guest.sellers[1].x = jasper, 30
pair(1) -- another stall with the same recording
-- A despawning speaker must not hide a different vendor's short call.
local getPosition = guest.sellers[1].GetPosition
guest.sellers[1].GetPosition = function() error("actor unloaded") end
host.sellers[2].line, guest.sellers[2].line = theresa, theresa
host:step(3)
guest:step(3)
assert(guest.gain == 0 and host.writes == 0)
host.sellers[2].line, guest.sellers[2].line = nil, nil
guest.sellers[1].GetPosition = getPosition
pair(1)
host.sellers[1].line = nil
guest.distance = 2
pair(0) -- an unmatched merchant cannot bypass near-player attenuation
guest.distance = 20
pair(0.5)
guest.distance = 70
pair(1)
host.sellers[1].line, guest.sellers[1].uid = jasper, ""
guest.sellers[1].x = host.sellers[1].x
pair(0) -- guest has no serializable actor ID
for _ = 1, 12 do guest:step() end
assert(guest.gain == 1)
pair(0)
host.sellers[1].line, guest.sellers[1].line = nil, nil
host.gui.CurrentLocalGuiRoomName, guest.gui.CurrentLocalGuiRoomName = "GUI_Room_SINGLE", "GUI_Room_SINGLE"
host.owner, guest.owner, host.hasJasper, guest.hasJasper = true, false, true, true
host.butler.line, guest.line = jasper, jasper
pair(0) -- physical butler on the host, Guild Seal voice on the guest
host.butler.line = nil
pair(0)
guest.line = nil
pair(1)
host.line, guest.butler.line = jasper, jasper
pair(0) -- same line in the opposite playback paths
host.line, guest.butler.line = nil, nil
pair(1)
host.butler.line, guest.butler.line = jasper, theresa
pair(1) -- independent recordings
guest.butler.line = jasper
pair(0)
host.butler.line, guest.butler.line = nil, nil
pair(1)
host.butler.talking, guest.hasJasper = true, false
pair(0) -- guest ghost in the host's room has no local actor handle
guest.gui.CurrentLocalGuiRoomName = "GUI_Armoury"
pair(1)
guest.gui.CurrentLocalGuiRoomName, guest.owner = "GUI_Room_SINGLE", true
pair(1) -- two separate Sanctuaries with the same room name
guest.owner, host.owner = true, false
pair(0) -- network host visiting the other hero's Sanctuary
guest.line = theresa
pair(1)
guest.line, host.butler.talking = nil, false
pair(1)
host.line = jasper
pair(0) -- room voice relayed through the owner's seal, no handle on the ghost
guest.hasJasper, guest.butler.line = true, theresa
pair(1) -- positive evidence of an independent local butler recording
host.line, guest.butler.line = nil, nil
pair(1)
assert(host.file:seek("set", 0))
assert(host.file:write("1111fffff1232222fffff123"))
guest:step()
assert(guest.gain == 1)
host.file:close()
guest.file:close()
os.remove(filename)
print("Fable III: shared Sanctuary, Guild Seal and merchant lines, guest-only voices, host priority and stale status verified.")
