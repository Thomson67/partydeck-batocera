-- Each session has a small shared file in both private game directories.
-- The selected host reports dialogue playback. Only the guest changes gain.
local state, sequence, lastPacket, stale, matched = nil, 0, nil, 0, nil
local matchedButler, cachedButler

local function guildLine()
    if GuildMessageManager and GuildMessageManager.PartyDeckLine and
       GuildMessageManager.IsAnyGuildDialogueBeingPlayed() then
        local high, low = GuildMessageManager.PartyDeckLine()
        if high ~= 0 or low ~= 0 then return string.format("%04x%04x", high, low) end
    end
end

-- Only the host needs shop AI. A replicated voice on the guest can have
-- Talk without Shopkeeper, and a different process-local entity identifier.
local speakers, refresh, matchedShop = {}, 0, {}
-- Read the playback handle directly: a network replica need not be running
-- the local talking animation. One despawn during enumeration must not
-- discard the other speakers' reports.
local function actorLine(actor)
    local high = Talk.PartyDeckLineHalf(actor, "SPEECH", true)
    local low = Talk.PartyDeckLineHalf(actor, "SPEECH", false)
    if high ~= 0 or low ~= 0 then return string.format("%04x%04x", high, low) end
end

local function activeVoice(actor)
    if not actor:IsAlive() then return end
    local line = actorLine(actor)
    if not line then return end
    local uid = GUI.GetEntityUIDAsString(actor)
    if type(uid) ~= "string" or #uid > 64 or uid:find("[/|%c]") then uid = "" end
    local pos = actor:GetPosition()
    return {actor=actor, uid=uid, line=line,
            x=math.floor(pos:GetX()), y=math.floor(pos:GetY()), z=math.floor(pos:GetZ())}
end

-- GuildButlerTalkManager uses Talk on GUI_Butler in the Sanctuary and
-- GuildMessageManager on the map. A visiting ghost may receive only the
-- room's audio, without running a local butler quest or owning its Talk.
local function sanctuaryRoom()
    if not GameComponentSwitchManager or not GameComponentSwitchManager.IsGUIActive() then return end
    local room = GUI_ScriptTable and GUI_ScriptTable.CurrentLocalGuiRoomName
    if type(room) ~= "string" or #room == 0 or #room > 80 or room:find("[/|%c]") then return end
    local owner = Guild.IsLocalHeroInLocalGUI()
    if type(owner) == "boolean" then return (owner and "O" or "V") .. room end
end

local function butlerVoice()
    if not GameComponentSwitchManager or not GameComponentSwitchManager.IsGUIActive() or
       not GUILayers.IsLayerActive("Jasper") then cachedButler = nil; return end
    local manager = ButlerSpeechManager
    local actor = manager and manager.ButlerThread and manager.ButlerThread.Entity
    if not actor or not actor:IsAlive() then
        actor = cachedButler
        if not actor or not actor:IsAlive() then
            actor = manager and manager.TalkManager and manager.TalkManager:GetEntityWithName("GUI_Butler", "Creature")
        end
    end
    cachedButler = actor
    if actor and actor:IsAlive() and Talk.IsAvailable(actor) then
        local line = Talk.PartyDeckLineHalf and actorLine(actor)
        return line, line ~= nil or Talk.IsTalking(actor)
    end
end

local function shopLines()
    if not Talk or not Talk.PartyDeckLineHalf then return {} end
    if refresh == 0 then
        local component = partydeckSpeechPublisher and Shopkeeper or Talk
        local search = SearchTools.StartNewSearch("creature")
        if component.GetECType then SearchTools.FilterWithEC(search, component.GetECType()) end
        local found = {}
        for _, actor in pairs(SearchTools.GetSearchResults(search)) do
            if actor:IsAlive() and Talk.IsAvailable(actor) and
               (not partydeckSpeechPublisher or Shopkeeper.IsAvailable(actor)) then
                found[#found+1] = actor
            end
        end
        speakers = found
    end
    refresh = (refresh + 1) % 16
    local lines = {}
    for _, actor in ipairs(speakers) do
        local ok, voice = pcall(activeVoice, actor)
        if ok and voice then lines[#lines+1] = voice end
    end
    return lines
end

local function sameShopLine(voice, packet)
    for uid, line, x, y, z in packet:gmatch("|([^/|]*)/(%x+)/(-?%d+),(-?%d+),(-?%d+)") do
        if voice.line == line then
            if voice.uid ~= "" and voice.uid == uid then return true end
            -- Allow one quantization cell or a small network correction at the stall.
            local dx, dy, dz = voice.x-tonumber(x), voice.y-tonumber(y), voice.z-tonumber(z)
            if dx*dx + dy*dy + dz*dz <= 4 then return true end
        end
    end
    return false
end

local function stateFile()
    if not state and io and io.open then
        state = io.open("pdguild.dat", partydeckSpeechPublisher and "r+b" or "rb")
        if state then state:setvbuf("no") end
    end
    return state
end

local recordBytes, staleLimit = 1024, 20

local function publishLine()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then
        cachedButler = nil
        return
    end
    local line = guildLine()
    local f = stateFile()
    if not f then return end
    sequence = (sequence + 1) % 65536
    local packet = string.format("%04x%s|", sequence, line or "00000000")
    local readButler, butler, speaking = pcall(butlerVoice)
    if readButler and butler then packet = packet .. "J" .. butler .. "|" end
    -- A visiting ghost can also hear the room owner's Guild Seal instruction
    -- without receiving that playback handle on its own instance.
    if line or (readButler and speaking) then
        local ok, room = pcall(sanctuaryRoom)
        if ok and room then packet = packet .. "S" .. room .. "|" end
    end
    -- Only append complete reports; both copies must describe the same update.
    local ok, lines = pcall(shopLines)
    if ok then
        for _, voice in ipairs(lines) do
            local key = string.format("%s/%s/%d,%d,%d", voice.uid, voice.line, voice.x, voice.y, voice.z)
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
        lastPacket, stale = packet, staleLimit
    elseif packet == lastPacket then
        stale = math.min(stale + 1, staleLimit)
    else
        lastPacket, stale = packet, 0
    end
    if stale < staleLimit then return packet:sub(5,12), packet:sub(13,recordBytes) end
end

local function bothInScene(hero, partner)
    return Player.IsCutsceneInEffect(hero) and Player.IsCutsceneInEffect(partner)
end

local function dialogueGain()
    if not Network.IsInMultiplayer() and not Network.IsInLiveGame() then
        matched, matchedButler, cachedButler, lastPacket, speakers, refresh, matchedShop = nil, nil, nil, nil, {}, 0, {}
        return 1
    end
    -- Sample the host even between lines so the next shared line can be
    -- suppressed on its first update. Audio I/O failure leaves voices audible.
    local ok, host, hostShop = pcall(hostLine)
    if not ok then host = nil end
    local line = guildLine()
    local readButler, butler = pcall(butlerVoice)
    if not readButler then butler = nil end
    local hostButler = ok and hostShop and hostShop:match("|J(%x+)|")
    if not host or matched ~= line then matched = nil end
    if not host or matchedButler ~= butler then matchedButler = nil end
    if line and (host == line or hostButler == line) then matched = line end
    if butler and (host == butler or hostButler == butler) then matchedButler = butler end
    if matched or matchedButler then
        matchedShop = {}
        return 0
    end
    local hostRoom = ok and hostShop and hostShop:match("|S([OV][^/|]+)|")
    if hostRoom and not line and not butler then
        local found, room = pcall(sanctuaryRoom)
        if found and room and room ~= hostRoom and room:sub(2) == hostRoom:sub(2) then return 0 end
    end
    if line or butler then matchedShop = {}; return 1 end
    if ok and hostShop and (hostShop:find("/", 1, true) or next(matchedShop)) then
        local active, voices = pcall(shopLines)
        local current = {}
        if active then
            for _, voice in ipairs(voices) do
                local id = voice.uid ~= "" and voice.uid or voice.actor
                if matchedShop[id] == voice.line or sameShopLine(voice, hostShop) then
                    current[id] = voice.line
                end
            end
        end
        matchedShop = current
        if next(current) then return 0 end
    else
        matchedShop, refresh = {}, 0
    end
    -- An absent report or an unrelated speaker must not cancel the gain
    -- for players standing together. At a distance an independent voice plays normally.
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
    ticks = (ticks + 1) % 3
    return update(...)
end
