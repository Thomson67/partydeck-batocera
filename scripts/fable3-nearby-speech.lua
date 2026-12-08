-- Each session has a small shared file in both private game directories.
-- The selected host publishes its active Guild Seal line. Only the guest changes gain.
local state, sequence, lastPacket, stale, matched = nil, 0, nil, 0, nil

local function guildLine()
    if GuildMessageManager and GuildMessageManager.PartyDeckLine and
       GuildMessageManager.IsAnyGuildDialogueBeingPlayed() then
        local high, low = GuildMessageManager.PartyDeckLine()
        if high ~= 0 or low ~= 0 then return string.format("%04x%04x", high, low) end
    end
end

local function stateFile()
    if not state and io and io.open then
        state = io.open("pdguild.dat", partydeckSpeechPublisher and "r+b" or "rb")
        if state then state:setvbuf("no") end
    end
    return state
end

local function publishLine()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then return end
    local line = guildLine()
    local f = stateFile()
    if not f then return end
    sequence = (sequence + 1) % 65536
    local packet = string.format("%04x%s", sequence, line or "00000000")
    -- A racing reader can reject a partial write by checking both copies.
    if f:seek("set", 0) then f:write(packet .. packet) end
end

local function hostLine()
    local f = stateFile()
    local packet = f and f:seek("set", 0) and f:read(24)
    if not packet or #packet ~= 24 or packet:sub(1,12) ~= packet:sub(13) then
        lastPacket = nil
        return nil
    end
    -- Wait for the first heartbeat so a stopped host cannot mute a guest.
    if not lastPacket then
        lastPacket, stale = packet, 10
    elseif packet == lastPacket then
        stale = math.min(stale + 1, 10)
    else
        lastPacket, stale = packet, 0
    end
    if stale < 10 then return packet:sub(5,12) end
end

local function bothInScene(hero, partner)
    return Player.IsCutsceneInEffect(hero) and Player.IsCutsceneInEffect(partner)
end

local function dialogueGain()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then
        matched, lastPacket = nil, nil
        return 1
    end
    -- Sample the host even between lines so the next shared line can be
    -- suppressed on its first update. Audio I/O failure leaves voices audible.
    local ok, host = pcall(hostLine)
    local line = guildLine()
    if not ok or not host or matched ~= line then matched = nil end
    if line then
        if host == line then matched = line end
        -- A slightly later guest should not replay the tail of a shared line.
        return matched == line and 0 or 1
    end
    local hero, partner = GetLocalHero(), GetRemoteHero()
    if not hero or not partner or not hero:IsAlive() or not partner:IsAlive() then
        return 1
    end
    local distance = GetDistanceBetweenEntities(hero, partner)
    if type(distance) ~= "number" or distance ~= distance or distance < 0 then return 1 end
    if distance <= 16 then return 0 end
    -- The heroes can be far apart during a shared foreground scene.
    -- A missing remote scene flag must still allow the normal distance fade.
    if Player and Player.IsCutsceneInEffect then
        local ok, shared = pcall(bothInScene, hero, partner)
        if ok and shared then return 0 end
    end
    if distance >= 24 then return 1 end
    local t = (distance - 16) / 8
    return t * t * (3 - 2 * t)
end

local function setGain(value)
    Sound.SetSoundEffectVolume(value)
end

local update = GeneralScriptManager.Update
local ticks, applied = 0, 1
GeneralScriptManager.Update = function(...)
    if ticks == 0 and partydeckSpeechPublisher then
        pcall(publishLine)
    elseif ticks == 0 then
        local ok, gain = pcall(dialogueGain)
        if not ok then gain = 1 end
        if gain ~= applied and (gain == 1 or gain == 0 or math.abs(gain - applied) >= 0.01) then
            if pcall(setGain, gain) then applied = gain end
        end
    end
    ticks = (ticks + 1) % 6
    return update(...)
end
