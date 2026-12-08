-- Each session has a small shared file in both private game directories.
-- The selected host publishes its active Guild Seal and merchant lines. Only the guest changes gain.
local state, sequence, lastPacket, stale, matched = nil, 0, nil, 0, nil

local function guildLine()
    if GuildMessageManager and GuildMessageManager.PartyDeckLine and
       GuildMessageManager.IsAnyGuildDialogueBeingPlayed() then
        local high, low = GuildMessageManager.PartyDeckLine()
        if high ~= 0 or low ~= 0 then return string.format("%04x%04x", high, low) end
    end
end

-- Compare the resolved spoken line, since two sellers can choose different
-- recordings from the same hawking group. Cache the cast, never its playback.
local merchants, refresh, matchedShop = {}, 0, {}
local function shopLines()
    if not Talk or not Talk.PartyDeckLineHalf or not Shopkeeper then return {} end
    if refresh == 0 then
        local search = SearchTools.StartNewSearch("creature")
        if Shopkeeper.GetECType then SearchTools.FilterWithEC(search, Shopkeeper.GetECType()) end
        local found = {}
        for _, actor in pairs(SearchTools.GetSearchResults(search)) do
            if actor:IsAlive() and Shopkeeper.IsAvailable(actor) and Talk.IsAvailable(actor) then
                found[#found+1] = actor
            end
        end
        merchants = found
    end
    refresh = (refresh + 1) % 8
    local lines = {}
    for _, actor in ipairs(merchants) do
        if actor:IsAlive() then
            local high = Talk.PartyDeckLineHalf(actor, "SPEECH", true)
            local low = Talk.PartyDeckLineHalf(actor, "SPEECH", false)
            if high ~= 0 or low ~= 0 then
                local uid = GUI.GetEntityUIDAsString(actor)
                if type(uid) == "string" and #uid > 0 and #uid <= 64 and not uid:find("[|%c]") then
                    lines[#lines+1] = uid .. "/" .. string.format("%04x%04x", high, low)
                end
            end
        end
    end
    return lines
end

local function stateFile()
    if not state and io and io.open then
        state = io.open("pdguild.dat", partydeckSpeechPublisher and "r+b" or "rb")
        if state then state:setvbuf("no") end
    end
    return state
end

local recordBytes = 256

local function publishLine()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then return end
    local line = guildLine()
    local f = stateFile()
    if not f then return end
    sequence = (sequence + 1) % 65536
    local packet = string.format("%04x%s|", sequence, line or "00000000")
    -- Reserve two 256-byte copies in the session file. Only append complete keys.
    local ok, lines = pcall(shopLines)
    if ok then
        for _, key in ipairs(lines) do
            if #packet + #key + 1 <= recordBytes then packet = packet .. key .. "|" end
        end
    end
    packet = packet .. string.rep(" ", recordBytes - #packet)
    -- A racing reader can reject a partial write by checking both copies.
    if f:seek("set", 0) then f:write(packet .. packet) end
end

local function hostLine()
    local f = stateFile()
    local packet = f and f:seek("set", 0) and f:read(2 * recordBytes)
    if not packet or #packet ~= 2 * recordBytes or packet:sub(13,13) ~= "|" or
       packet:sub(1,recordBytes) ~= packet:sub(recordBytes + 1) then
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
    if stale < 10 then return packet:sub(5,12), packet:sub(13,recordBytes) end
end

local function bothInScene(hero, partner)
    return Player.IsCutsceneInEffect(hero) and Player.IsCutsceneInEffect(partner)
end

local function dialogueGain()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then
        matched, lastPacket, merchants, refresh, matchedShop = nil, nil, {}, 0, {}
        return 1
    end
    -- Sample the host even between lines so the next shared line can be
    -- suppressed on its first update. Audio I/O failure leaves voices audible.
    local ok, host, hostShop = pcall(hostLine)
    local line = guildLine()
    if not ok or not host or matched ~= line then matched = nil end
    if line then
        matchedShop = {}
        if host == line then matched = line end
        -- A slightly later guest should not replay the tail of a shared line.
        return matched == line and 0 or 1
    end
    local active, shop = pcall(shopLines)
    local current = {}
    local allShared = active and #shop > 0 and hostShop ~= nil
    if active and hostShop then
        for _, key in ipairs(shop) do
            if matchedShop[key] or hostShop:find("|" .. key .. "|", 1, true) then
                current[key] = true
            else
                allShared = false
            end
        end
    end
    matchedShop = current
    if allShared then return 0 end
    -- Keeping a guest-only merchant audible also protects simultaneous,
    -- different sellers when the players are near one another.
    if active and #shop > 0 then return 1 end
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
