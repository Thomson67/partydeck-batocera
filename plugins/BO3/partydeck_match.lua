-- Session-local markers. ezz runs the UI scripts during loading
-- and again on CL_FirstSnapshot. getInfo can list seats before this happens.
do
    local function readPhase(key)
        require("pd_phase_" .. key)
    end
    local function signal(key)
        local ok = pcall(readPhase, key)
        print("PD-BO3 phase=" .. key .. (ok and "" or " marker=?"))
    end
    local function yes(value)
        return value == true or value == 1
    end
    -- In the frontend ezz rejects "connect" while the party is closed.
    -- friends_open is a toggle. The roster can briefly show every seat
    -- before a split guest finishes joining. Keep the isolated LAN open
    -- across that transition and never undo a manual close in this lobby.
    local function openLobby(members)
        if members ~= seats or rawget(_G, "__pd_offered") then return end
        if not hostPC or not lanSeats or not Engine.DvarBool or not Engine.ExecNow
            or not Enum.LobbyNetworkMode or not Engine.GetLobbyNetworkMode then return end
        local lan = Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        if not lan or Engine.GetLobbyNetworkMode() ~= lan then return end
        local controller = Engine.GetPrimaryController()
        if not controller or controller < 0 then return end
        local private = Enum.LobbyType.LOBBY_TYPE_PRIVATE
        if not private or not yes(Engine.IsLobbyActive(private)) or not yes(Engine.IsLobbyHost(private))
            or Engine.GetLobbyClientCount(private) ~= seats then return end
        if LuaUtils and LuaUtils.LobbyProcessQueueEmpty and not LuaUtils.LobbyProcessQueueEmpty() then return end
        local opened = Engine.DvarBool(nil, "friends_open")
        if opened == nil then return end
        rawset(_G, "__pd_offered", true)
        if opened == false or opened == 0 then
            Engine.ExecNow(controller, "friends_open")
            print("PD-BO3 host opening LAN lobby")
        end
    end
    -- Count the host's actual local and remote seats on roster changes.
    -- No player names or account identifiers are needed.
    local function hostRows(kind)
        local session = Engine.LobbyGetSessionClients(Enum.LobbyModule.LOBBY_MODULE_HOST, kind)
        local rows = ""
        for _, client in ipairs(session.sessionClients) do
            local here = client.isLocal
            rows = rows .. (yes(here) and "L" or (here == false or here == 0) and "R" or "?")
        end
        return rows
    end
    -- A four-player PRIVATE party can fail to migrate when P1 opens
    -- Zombies. Wait for a real GAME lobby containing only the local duo.
    local function pairLobby(rows)
        if rows ~= "LL" or not LobbyData or not LobbyData.GetLobbyNav or not LobbyData.UITargets
            or not LuaUtils or not LuaUtils.LobbyProcessQueueEmpty or not LuaUtils.LobbyProcessQueueEmpty()
            or not Enum.LobbyNetworkMode or not Engine.GetLobbyNetworkMode then return end
        local lan = Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        local private = Enum.LobbyType.LOBBY_TYPE_PRIVATE
        if not lan or Engine.GetLobbyNetworkMode() ~= lan or not private
            or not yes(Engine.IsLobbyActive(private)) or not yes(Engine.IsLobbyHost(private))
            or Engine.GetLobbyClientCount(private) ~= seats then return end
        local nav = LobbyData.GetLobbyNav()
        if not nav then return end
        for _, name in ipairs({"UI_ZMLOBBYLANGAME", "UI_MPLOBBYLANGAME",
                                "UI_CPLOBBYLANGAME", "UI_CPLOBBYLANCUSTOMGAME"}) do
            local target = LobbyData.UITargets[name]
            if target == nav or (type(target) == "table" and target.id == nav) then
                return name == "UI_ZMLOBBYLANGAME" and "zombies" or "local"
            end
        end
    end
    local function watch()
        if not Engine or not Engine.GetCurrentMap then return end
        local map = Engine.GetCurrentMap()
        local function every(callback)
            local root = LUI and LUI.roots and (LUI.roots.UIRootFull or LUI.roots.UIRoot0)
            if not root or not root.addElement or not LUI.UITimer or not LUI.UITimer.newElementTimer then
                print("PD-BO3 timer=?")
                return
            end
            local timer
            timer = LUI.UITimer.newElementTimer(500, false, function()
                local ok, done = pcall(callback)
                if not ok then print("PD-BO3 sample=?") end
                if (not ok or done) and timer.close then timer:close() end
            end)
            root:addElement(timer)
        end
        if not map or map == "" or map == "core_frontend" then
            rawset(_G, "__pd_loading", nil)
            signal("menu")
            if not hostPC then return end
            local pair = seats == 2 and lanSeats == 4
            local last, lastRows, candidate, samples, reported = nil, nil, nil, 0, "menu"
            local function report(phase)
                if phase ~= reported then reported = phase; signal(phase) end
            end
            every(function()
                if Engine.GetCurrentMap() ~= "core_frontend" then return true end
                local game = Enum.LobbyType.LOBBY_TYPE_GAME
                if not yes(Engine.IsLobbyActive(game)) or not yes(Engine.IsLobbyHost(game)) then
                    last, lastRows, candidate, samples = nil, nil, nil, 0
                    report("menu")
                    return
                end
                local members = Engine.GetLobbyClientCount(game)
                local ok, rows = pcall(hostRows, game)
                if not ok then rows = "?" end
                if members ~= last or rows ~= lastRows then
                    last, lastRows = members, rows
                    print("PD-BO3 host lobby=" .. members .. " seats=" .. seats
                        .. " expected=" .. tostring(lanSeats or "?") .. " rows=" .. rows)
                end
                local phase = "local"
                if members < seats then phase = "menu"
                elseif members > seats then
                    phase = lanSeats and members ~= lanSeats and "partial" or "group"
                elseif pair then
                    phase = pairLobby(rows) or "menu"
                end
                if phase ~= candidate then candidate, samples = phase, 0 end
                -- Five half-second samples span two seconds. Any transition
                -- cancels readiness immediately, even at the same headcount.
                if pair and (phase == "local" or phase == "zombies") and samples < 4 then
                    samples = samples + 1
                    report("menu")
                    return
                end
                report(phase)
                -- In 2+2 Zombies leave both pairs local until the host
                -- is on the map. A running match does not need friends_open.
                if lanSeats and phase == "local" then
                    local opened = pcall(openLobby, members)
                    if not opened then
                        lanSeats = nil
                        print("PD-BO3 host lobby unavailable")
                    end
                end
            end)
            return
        end
        if hostPC then rawset(_G, "__pd_offered", nil) end
        local prior = rawget(_G, "__pd_loading")
        local load = {map = map, snapshot = prior and prior.map == map}
        rawset(_G, "__pd_loading", load)
        if load.snapshot then print("PD-BO3 snapshot") else signal("loading") end
        if not load.snapshot and seats == 2 and (hostPC and lanSeats or totalSeats) == 4
            and type(map) == "string" and map:match("^zm_[%w_]+$") and Engine.DvarString then
            local function mode(key)
                local ok, value = pcall(Engine.DvarString, nil, key)
                if ok and type(value) == "string" and value:match("^[%w_]+$") then
                    return value:sub(1, 32)
                end
                return "?"
            end
            print("PD-BO3 loading map=" .. map:sub(1, 64) .. " ui=" .. mode("ui_gametype")
                .. " game=" .. mode("g_gametype") .. " server=" .. mode("sv_gametype"))
        end
        local function check()
            if rawget(_G, "__pd_loading") ~= load or Engine.GetCurrentMap() ~= map then return true end
            if not yes(Engine.IsInGame()) then return end
            if not load.snapshot then
                local bits = Enum and Enum.UIVisibilityBit
                if not bits or not bits.BIT_HUD_VISIBLE or not Engine.IsVisibilityBitSet
                    or not yes(Engine.IsVisibilityBitSet(Engine.GetPrimaryController(), bits.BIT_HUD_VISIBLE)) then return end
            end
            local ids, n = {}, 0
            local limit = Engine.GetMaxLocalControllers and Engine.GetMaxLocalControllers() or 4
            for i = 0, math.min(4, limit) - 1 do
                if yes(Engine.IsControllerBeingUsed(i)) then
                    local id = Engine.GetClientNum(i)
                    if type(id) == "number" and id >= 0 and id < 64 and not ids[id] then
                        ids[id], n = true, n + 1
                    end
                end
            end
            if n ~= load.count then
                print("PD-BO3 snapshot local=" .. n .. "/" .. seats)
                load.count = n
            end
            if n ~= seats then return end
            signal("live")
            return true
        end
        if not load.snapshot or not check() then every(check) end
    end
    if not pcall(watch) then print("PD-BO3 phase=?") end
end
