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
    -- ezz sends a join to the GAME lobby whenever one exists. For 2+2,
    -- offer the PRIVATE party first, while both PCs are at mode selection.
    local function hostLobby()
        local game = Enum.LobbyType.LOBBY_TYPE_GAME
        local active = Engine.IsLobbyActive(game)
        if yes(active) then
            if yes(Engine.IsLobbyHost(game)) then return game, "local" end
            return
        end
        if not hostPC or seats ~= 2 or lanSeats ~= 4 or (active ~= false and active ~= 0)
            or not LobbyData or not LobbyData.GetLobbyNav or not LobbyData.UITargets
            or not Engine.GetLobbyNetworkMode or not Enum.LobbyNetworkMode then return end
        local target = LobbyData.UITargets.UI_MODESELECT
        local private = Enum.LobbyType.LOBBY_TYPE_PRIVATE
        local lan = Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        if lan and Engine.GetLobbyNetworkMode() == lan and target and target.id
            and LobbyData.GetLobbyNav() == target.id and private
            and yes(Engine.IsLobbyActive(private)) and yes(Engine.IsLobbyHost(private)) then
            return private, "party"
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
            local last, lastKind
            every(function()
                if Engine.GetCurrentMap() ~= "core_frontend" then return true end
                local kind, phase = hostLobby()
                if not kind then
                    if last then last, lastKind = nil, nil; signal("menu") end
                    return
                end
                local members = Engine.GetLobbyClientCount(kind)
                if members ~= last or kind ~= lastKind then
                    last, lastKind = members, kind
                    local ok, rows = pcall(hostRows, kind)
                    print("PD-BO3 host " .. (phase == "party" and "party=" or "lobby=")
                        .. members .. " seats=" .. seats
                        .. " expected=" .. tostring(lanSeats or "?") .. " rows=" .. (ok and rows or "?"))
                    if members < seats then signal("menu")
                    elseif members == seats then signal(phase)
                    elseif lanSeats and members ~= lanSeats then signal("partial")
                    else signal("group") end
                end
                if lanSeats then
                    local ok = pcall(openLobby, members)
                    if not ok then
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
