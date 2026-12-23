-- Session-local markers. ezz runs the UI scripts during loading
-- and again on CL_FirstSnapshot. getInfo can list seats before this happens.
do
    local repeats = rawget(_G, "__pd_phase_repeats") or {}
    rawset(_G, "__pd_phase_repeats", repeats)
    local function readPhase(key)
        require("pd_phase_" .. key)
    end
    local function signal(key)
        rawset(_G, "__pd_phase_read", nil)
        local ok = pcall(readPhase, key)
        if rawget(_G, "__pd_phase_read") then
            repeats[key] = repeats[key] or 0
        elseif hostPC and lanSeats and repeats[key] then
            -- HKS may cache a module returning false. Read the next private
            -- marker silently instead of executing a console command.
            local nextId = repeats[key] + 1
            ok = pcall(readPhase, key .. "_" .. nextId) and rawget(_G, "__pd_phase_read")
            if ok then repeats[key] = nextId end
        end
        if key == "parked" then
            print("PD-BO3 parked marker=" .. tostring(ok and rawget(_G, "__pd_phase_read")))
        else
            print("PD-BO3 phase=" .. key .. (ok and "" or " marker=?"))
        end
    end
    local function yes(value)
        return value == true or value == 1
    end
    -- Campaign only. friends_open is a toggle, never repeat it on a
    -- transient roster change or undo a manual close in this lobby.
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
        if seats == 1 and lanSeats == 2 then
            -- Only offer a healthy 1+1 story lobby. A server-side row
            -- alone does not mean BOIII decoded the local GAME state.
            local story = LobbyData.UITargets.UI_CPLOBBYLANGAME
            local game = Enum.LobbyType.LOBBY_TYPE_GAME
            if not story or Engine.GetLobbyUIScreen() ~= story.id
                or Engine.GetUsedControllerCount() ~= 1 or Engine.LobbyJoinCount() ~= 0 then return end
            local view = Engine.LobbyGetSessionClients(Enum.LobbyModule.LOBBY_MODULE_CLIENT, game)
            local rows = view and view.sessionClients
            if type(rows) ~= "table" or #rows ~= 1 or not yes(rows[1].isLocal) then return end
        end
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
    -- Wait for the selected GAME lobby with exactly the local seats.
    local function localLobby(rows, pair)
        local trio = hostPC and seats == 3 and lanSeats == 4 and rawget(_G, "__pd_host_party")
        if trio and trio.paused then return end
        local expected = pair and 2 or seats
        if rows ~= string.rep("L", expected) or not LobbyData or not LobbyData.GetLobbyNav or not LobbyData.UITargets
            or not LuaUtils or not LuaUtils.LobbyProcessQueueEmpty or not LuaUtils.LobbyProcessQueueEmpty()
            or not Enum.LobbyNetworkMode or not Engine.GetLobbyNetworkMode then return end
        local lan = Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
        local private = Enum.LobbyType.LOBBY_TYPE_PRIVATE
        if not lan or Engine.GetLobbyNetworkMode() ~= lan or not private
            or not yes(Engine.IsLobbyActive(private)) or not yes(Engine.IsLobbyHost(private))
            or Engine.GetLobbyClientCount(private) ~= ((pair and trio and trio.parkReady) and 3 or expected) then return end
        local nav = LobbyData.GetLobbyNav()
        if not nav then return end
        for _, name in ipairs({"UI_ZMLOBBYLANGAME", "UI_MPLOBBYLANGAME",
                                "UI_CPLOBBYLANGAME", "UI_CPLOBBYLANCUSTOMGAME"}) do
            local target = LobbyData.UITargets[name]
            if target == nav or (type(target) == "table" and target.id == nav) then
                if name == "UI_ZMLOBBYLANGAME" then return pair and "pair" or "zombies" end
                if pair and pdBothTrial and name == "UI_MPLOBBYLANGAME" then return "pairmp" end
                if pair then return end
                if name == "UI_MPLOBBYLANGAME" then return "multiplayer" end
                if seats == 1 and lanSeats == 2 and name ~= "UI_CPLOBBYLANGAME" then return end
                return "local"
            end
        end
    end
    -- ezz listens for A on a ButtonBits model created with the lobby.
    -- After B the game may replace that model or leave the split toggle
    -- in its "remove" state. Track only a pad that actually left. Give
    -- ezz first chance, then use the game's add-only action on a fresh A.
    local function watchLocalPads(every)
        if not LobbyRemoveLocalClientFromLobby or not LobbyAddLocalClient
            or not Enum.LUIButton or not Enum.LUIButtonFlags or not CoD or not CoD.BitUtility
            or not Engine.GetModelForController or not Engine.CreateModel then return end
        local state = rawget(_G, "__pd_local_pads") or {}
        rawset(_G, "__pd_local_pads", state)
        state.pending = {}
        local function findMenu(root)
            local child = root and root.getFirstChild and root:getFirstChild()
            while child do
                if child.menuName == "Lobby" and child.subscribeToModel then return child end
                child = child.getNextSibling and child:getNextSibling()
            end
        end
        local function monitor(menu, pad)
            local key = "ButtonBits." .. Enum.LUIButton.LUI_KEY_XBA_PSCROSS
            local request = {}
            state.pending[pad] = request
            local function nav()
                return LobbyData and LobbyData.GetLobbyNav and LobbyData.GetLobbyNav()
            end
            local function available()
                return state.pending[pad] == request and Engine.GetCurrentMap() == "core_frontend"
                    and not yes(Engine.IsInGame()) and pad ~= Engine.GetPrimaryController()
                    and Engine.GetLobbyNetworkMode() == Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
                    and (not menu.getParent or menu:getParent() ~= nil)
            end
            local function stale()
                local party = hostPC and seats > 2 and rawget(_G, "__pd_host_party")
                return party and party.stalePad and party.stalePad(pad)
            end
            local function usable()
                return available() and not menu.m_inputDisabled and not menu.occludedBy
                    and not menu.m_disableAllButtonActions and (not yes(Engine.IsControllerBeingUsed(pad)) or stale())
            end
            local function button(model)
                local trio = hostPC and seats == 3 and lanSeats == 4 and rawget(_G, "__pd_host_party")
                if trio and trio.paused and trio.paused[pad] and request.model == model and available()
                    and not menu.m_inputDisabled and not menu.occludedBy and not menu.m_disableAllButtonActions
                    and CoD.BitUtility.IsBitwiseAndNonZero(Engine.GetModelValue(model) or 0, Enum.LUIButtonFlags.FLAG_DOWN) then
                    request.down, request.wait = nil, nil
                    if trio.resumePad(pad) and Engine.SetModelValue then
                        -- Like the mod's B handler, consume this gesture
                        -- before the selected menu item can handle it too.
                        Engine.SetModelValue(model, 0)
                    end
                    return
                end
                if request.model ~= model or not usable() then request.down = nil; return end
                local value = Engine.GetModelValue(model) or 0
                if CoD.BitUtility.IsBitwiseAndNonZero(value, Enum.LUIButtonFlags.FLAG_DOWN) then
                    request.down, request.nav = true, nav()
                elseif request.down then
                    -- Local Splitscreen reserves this pad for six 500 ms
                    -- ticks and retries itself. Give it the whole window.
                    request.down, request.wait, request.tries = nil, seats > 2 and 8 or 2, 0
                    request.age = 0
                    if stale() then
                        -- The mod ignores A while the old used bit is set.
                        request.wait = 1
                        print("PD-BO3 A waiting for released pad=" .. pad)
                    end
                end
            end
            -- The menu can survive several B/A cycles. Reuse its listener
            -- until the engine replaces the controller model.
            local function subscribe()
                local model = Engine.CreateModel(Engine.GetModelForController(pad), key)
                if not model or model == request.model then return end
                request.model, request.down, request.wait = model, nil, nil
                menu.__pdPadBindings = menu.__pdPadBindings or {}
                local binding = menu.__pdPadBindings[pad]
                if binding and binding.model == model then
                    binding.button = button
                else
                    binding = {model=model, button=button}
                    menu.__pdPadBindings[pad] = binding
                    menu:subscribeToModel(model, function(m) binding.button(m) end, false)
                end
            end
            -- The mod can accept B followed by A between timer samples.
            -- Subscribe while the player is still seated. Only a fresh
            -- gesture on a missing pad can arm a fallback.
            if seats > 2 then subscribe() end
            local attempts = 0
            every(function()
                if not available() then
                    if state.pending[pad] == request then state.pending[pad] = nil end
                    return true
                end
                if request.wait then
                    request.age = request.age + 1
                    if request.age > 20 then request.wait = nil end
                end
                if yes(Engine.IsControllerBeingUsed(pad)) then
                    if seats > 2 then
                        subscribe()
                        if not ((request.down or request.wait) and request.nav == nav() and usable()) then
                            request.down, request.wait = nil, nil
                        end
                        return
                    end
                    if request.model or attempts >= 6 then state.pending[pad] = nil; return true end
                    attempts = attempts + 1
                    return
                end
                subscribe()
                if not request.wait then return end
                if not usable() or request.nav ~= nav() then request.wait = nil; return end
                request.wait = request.wait - 1
                if request.wait > 0 then return end
                local private = Enum.LobbyType.LOBBY_TYPE_PRIVATE
                local used = Engine.GetUsedControllerCount()
                if not LuaUtils.LobbyProcessQueueEmpty() or used < 1 or used >= seats
                    or not yes(Engine.IsLobbyHost(private)) or Engine.GetLobbyClientCount(private) ~= used then
                    request.wait = hostPC and seats > 2 and 1 or nil
                    return
                end
                request.wait = nil
                local game = Enum.LobbyType.LOBBY_TYPE_GAME
                local remote = yes(Engine.IsLobbyActive(game)) and not yes(Engine.IsLobbyHost(game))
                if seats > 2 then
                    -- Keep the mod's own reservation/port checks. Never
                    -- toggle all players or add to somebody else's GAME.
                    local party = rawget(_G, hostPC and "__pd_host_party" or "__partydeck_join")
                    if remote or not party or not party.retryPad then return end
                    party.retryPad(menu, pad)
                    return
                end
                -- A native split join can return before the local files
                -- are ready. Retry only in the same local lobby, never
                -- hammer the remote host after a refused addition.
                if request.tries > 0 and (remote or not Engine.AreLocalFilesReady
                    or not yes(Engine.AreLocalFilesReady(pad))) then return end
                request.tries = request.tries + 1
                print("PD-BO3 retry local pad=" .. pad .. " attempt=" .. request.tries
                    .. (remote and " guest" or " local"))
                LobbyAddLocalClient(menu, pad)
                if remote and not hostPC and pdNativePair and seats == 2 and totalSeats == 4
                    and not yes(Engine.IsControllerBeingUsed(pad)) then
                    local guest = rawget(_G, "__partydeck_join")
                    if guest and guest.retrySplit then guest.retrySplit(pad) end
                end
                if ForceLobbyButtonUpdate then ForceLobbyButtonUpdate(pad) end
                if not remote and request.tries < 2 and not yes(Engine.IsControllerBeingUsed(pad)) then
                    request.wait = 3
                end
            end)
        end
        state.monitor = monitor
        -- Some menus remove the controller without calling the global
        -- helper, or destroy the menu (and its subscription) on Back.
        -- Use actual pad indices, including a hole between players.
        -- Never transfer a pending gesture across menus.
        local seen = {}
        local function scan()
            if state.monitor ~= monitor or Engine.GetCurrentMap() ~= "core_frontend" then return true end
            if Engine.GetPrimaryController() ~= 0
                or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN then return end
            for pad = 1, seats - 1 do
                local used = yes(Engine.IsControllerBeingUsed(pad))
                if used then seen[pad] = true end
                if seen[pad] and (seats > 2 or not used) and not state.pending[pad] then
                    local menu = findMenu(LUI.roots.UIRootFull) or findMenu(LUI.roots.UIRoot0)
                    if menu then monitor(menu, pad) end
                end
            end
        end
        scan()
        every(scan)
        -- Local Splitscreen already wraps removal and handles B itself.
        -- A competing wrapper would cause the mod to reinstall its hooks.
        if seats > 2 then return true end
        if state.remove == LobbyRemoveLocalClientFromLobby then return true end
        local remove = LobbyRemoveLocalClientFromLobby
        state.remove = function(menu, pad)
            if menu and menu.subscribeToModel and pad == 1 and pad ~= Engine.GetPrimaryController()
                and yes(Engine.IsControllerBeingUsed(pad)) then
                pcall(state.monitor, menu, pad)
            end
            return remove(menu, pad)
        end
        LobbyRemoveLocalClientFromLobby = state.remove
        return true
    end
    -- A first snapshot confirms the connection, but the client can still
    -- have a Loading menu or be waiting to spawn. Keep this independent
    -- from the LAN state machine: a hidden HUD must never resend connect.
    local function bit(value)
        if yes(value) then return "1" end
        if value == false or value == 0 then return "0" end
        return "?"
    end
    local function read(fn, ...)
        if not fn then return nil end
        local ok, value = pcall(fn, ...)
        if ok then return value end
        return nil
    end
    -- The LAN campaign menu reads gameClient.isHost, which BOIII can
    -- leave false even after both local lobbies elect this controller.
    -- Only called on entry to a stable, strictly local 1+1 lobby.
    local function campaignButtons()
        local target = LobbyData.UITargets.UI_CPLOBBYLANGAME
        if not target or LobbyData.GetLobbyNav() ~= target.id or read(Engine.GetLobbyUIScreen) ~= target.id then return end
        local pad = read(Engine.GetPrimaryController)
        if not pad or pad < 0 or read(Engine.GetUsedControllerCount) ~= 1 then return end
        local root = DataSources and DataSources.LobbyRoot and read(DataSources.LobbyRoot.getModel, pad)
        local private = root and read(Engine.GetModel, root, "privateClient.isHost")
        local game = root and read(Engine.GetModel, root, "gameClient.isHost")
        if not private or not game or not yes(read(Engine.GetModelValue, private)) then return end
        local value = read(Engine.GetModelValue, game)
        if value ~= false and value ~= 0 and value ~= true then return end
        -- The native menu tests for the number 1, including on PC.
        read(Engine.SetModelValue, game, 1)
        if read(Engine.GetModelValue, game) ~= 1 then return end
        local controller = CoD and CoD.perController and CoD.perController[pad]
        if controller then controller.localClientChanged = true end
        read(ForceLobbyButtonUpdate, pad)
        local update = read(Engine.GetModel, root, "lobbyButtonUpdate")
        if update then read(Engine.ForceNotifyModelSubscriptions, update) end
        print("PD-BO3 host cp buttons isHost=" .. tostring(value) .. " -> 1")
    end
    -- In a parked trio the same three XUIDs can be listed before and after
    -- A, yet the engine may have assigned a different slot on one side.
    -- Compare only small seat numbers. Never log the lookup keys.
    local function traceSeats(stage, clients)
        if not (pdPairTrial and hostPC and seats == 3 and lanSeats == 4) then return end
        local function slot(n)
            if type(n) ~= "number" then return "?" end
            return n >= 0 and n < 64 and n == math.floor(n) and tostring(n) or "-"
        end
        local t, m = Enum.LobbyType, Enum.LobbyModule
        local function roster(module)
            local view = read(Engine.LobbyGetSessionClients, module, t.LOBBY_TYPE_GAME)
            local rows = view and view.sessionClients
            if type(rows) ~= "table" then return "?" end
            local entries = {}
            for _, row in ipairs(rows) do
                local pad = yes(row.isLocal) and slot(row.localController) or "R"
                local id = row.xuid and read(Engine.GetLobbyClientNumByXUID, module, t.LOBBY_TYPE_GAME, row.xuid)
                entries[#entries+1] = pad .. "/" .. slot(id) .. (yes(row.isHost) and "*" or "")
            end
            return table.concat(entries, ",")
        end
        local slots = {}
        for pad=0,3 do
            if yes(read(Engine.IsControllerBeingUsed, pad)) then
                slots[#slots+1] = pad .. "/" .. slot(read(Engine.GetLocalClientNum, pad))
                    .. (clients and ("/" .. slot(clients[pad])) or "")
            end
        end
        print("PD-BO3 seats " .. stage .. " primary=" .. slot(read(Engine.GetPrimaryController))
            .. " local=" .. table.concat(slots, ",") .. " HG=" .. roster(m.LOBBY_MODULE_HOST)
            .. " CG=" .. roster(m.LOBBY_MODULE_CLIENT)
            .. " max=" .. slot(read(Engine.GetLobbyMaxClients, t.LOBBY_TYPE_GAME)))
    end
    local function loadingMenu(controller)
        local remaining, complete = 200, false
        local function scan(parent, depth)
            if not parent or not parent.getFirstChild then return end
            local child = parent:getFirstChild()
            while child and remaining > 0 do
                remaining = remaining - 1
                if child.menuName == "Loading" or child.id == "Loading" then return true end
                if depth < 2 and scan(child, depth + 1) then return true end
                child = child:getNextSibling()
            end
        end
        for _, name in ipairs({"UIRoot" .. controller, "UIRootFull"}) do
            local root = LUI.roots[name]
            if root and root.getFirstChild then
                if scan(root, 0) then return true end
                complete = true
            end
        end
        if complete and remaining > 0 then return false end
    end
    local function observeView(load, every)
        if not (load.map:match("^zm_") or load.map:match("^mp_")) then return end
        local pad = Engine.GetPrimaryController()
        if not pad or pad < 0 then return end
        local born, tick, spawn, start = read(Engine.milliseconds), 0, "?", "?"
        local checks = {[0]=true,[4]=true,[10]=true,[20]=true,[40]=true,[80]=true,[120]=true}
        local function visible(name)
            local bits = Enum and Enum.UIVisibilityBit
            return bits and bits[name] and bit(read(Engine.IsVisibilityBitSet, pad, bits[name])) or "?"
        end
        local function sample()
            if rawget(_G, "__pd_loading") ~= load or Engine.GetCurrentMap() ~= load.map then return true end
            local index = tick
            tick = tick + 1
            if not checks[index] then return end
            local now = read(Engine.milliseconds)
            local elapsed = born and now and now - born or nil
            local cancel = rawget(_G, "__boiiiLoadingCancelUiActive")
            local lock = type(cancel) == "table" and bit(cancel[pad] or false) or "?"
            local menu = bit(read(loadingMenu, pad))
            local movie = bit(read(Engine.IsCinematicPlaying))
            local hud, weapon = visible("BIT_HUD_VISIBLE"), visible("BIT_WEAPON_HUD_VISIBLE")
            local spec, team = visible("BIT_SPECTATING_CLIENT"), visible("BIT_TEAM_SPECTATOR")
            local ui, full = visible("BIT_UI_ACTIVE"), visible("BIT_HIDE_FOR_FULLSCREEN_MENU")
            -- A map connection can land the solo LAN guest on the spectator
            -- team without a class menu. Only handle the initial spawn in TDM.
            if index == 0 then
                load.teamCandidate = not hostPC and seats == 1
                    and (totalSeats == 2 or (pdPairTrial == true and totalSeats == 4))
                    and load.map:match("^mp_") and pad == 0 and spec == "1" and team == "1"
                    and hud == "1" and ui == "0" and full == "0"
            elseif index == 4 and load.teamCandidate and Engine.SendMenuResponse
                and menu == "0" and movie == "0" and lock ~= "1" and hud == "1" and ui == "0" and full == "0"
                and spec == "1" and team == "1" and visible("BIT_PLAYER_DEAD") == "0" and spawn == "0"
                and read(Engine.DvarString, nil, "g_gametype") == "tdm" then
                local ok = pcall(Engine.SendMenuResponse, pad, "ChangeTeam", "autoassign")
                print("PD-BO3 MP autoassign sent=" .. tostring(ok))
            end
            print("PD-BO3 view " .. (elapsed and "+" .. elapsed .. "ms" or "tick=" .. index)
                .. " pad=" .. pad .. " loading=" .. menu .. " cancelUI=" .. lock .. " movie=" .. movie
                .. " hud=" .. hud .. " weapon=" .. weapon .. " ui=" .. ui .. " full=" .. full
                .. " spectating=" .. spec .. " spectatorTeam=" .. team .. " dead=" .. visible("BIT_PLAYER_DEAD")
                .. " camera=" .. visible("BIT_CAMERA_ANIM_HIDING_HUD")
                .. " spawnSeen=" .. spawn .. " startSeen=" .. start)
            return index >= 120 or (index >= 4 and menu == "0" and movie == "0" and lock ~= "1"
                and hud == "1" and weapon == "1" and ui == "0" and full == "0" and spec == "0" and team == "0")
        end
        local timer = every(sample)
        -- Only count notifications delivered during this observation.
        -- A missed event cannot be taken as evidence of a failed spawn.
        if timer and timer.subscribeToModel then
            local model = read(Engine.GetModel, read(Engine.GetModelForController, pad), "scriptNotify")
            if model and pcall(timer.subscribeToModel, timer, model, function(m)
                if rawget(_G, "__pd_loading") ~= load then return end
                local event = read(Engine.GetModelValue, m)
                if event == "player_spawned" then spawn = "1"
                elseif event == "prematch_timer_ended" then start = "1" end
            end, false) then spawn, start = "0", "0" end
        end
        sample()
    end
    local function campaignMovie(map)
        if not pdMovies or not map:match("^cp_mi_") or not yes(read(Engine.IsCinematicPlaying))
            or not yes(read(Engine.IsCinematicMp4)) or yes(read(Engine.IsCampaignModeZombies))
            or yes(read(Engine.DvarBool, nil, "boiii_skipCinematics")) then return end
        local asset = CoD and read(CoD.GetMapValue, map, "introMovie")
        if type(asset) ~= "string" then return end
        -- The part following ':' is the sound event, not the filename.
        local clip = asset:lower():match("^[^:]+")
        local key = clip and pdMovies[clip]
        if key then
            readPhase(key)
            print("PD-BO3 cp movie ready=" .. clip)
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
            return timer
        end
        if not map or map == "" or map == "core_frontend" then
            rawset(_G, "__pd_loading", nil)
            signal("menu")
            if seats >= 2 then
                local pads = rawget(_G, "__pd_local_pads") or {}
                rawset(_G, "__pd_local_pads", pads)
                local generation = {}
                pads.pending, pads.monitor, pads.generation = {}, nil, generation
                -- Some builds load the stock lobby after the first UI script.
                local ok, installed = pcall(watchLocalPads, every)
                if ok and not installed then
                    local attempts = 0
                    every(function()
                        attempts = attempts + 1
                        return pads.generation ~= generation or Engine.GetCurrentMap() ~= "core_frontend"
                            or watchLocalPads(every) or attempts >= 20
                    end)
                end
            end
            if not hostPC then return end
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
                    pcall(traceSeats, "menu")
                    print("PD-BO3 host lobby=" .. members .. " seats=" .. seats
                        .. " expected=" .. tostring(lanSeats or "?") .. " rows=" .. rows)
                end
                local phase = "local"
                local trio = seats == 3 and lanSeats == 4 and rawget(_G, "__pd_host_party")
                if trio and (trio.restoreProbe or (trio.privatePending and trio.privatePending())) then
                    phase = "partial"
                elseif trio and trio.pairReady and trio.pairReady() then
                    if members == 3 then phase = "pairgroup"
                    else phase = localLobby(rows, true) or "partial" end
                elseif trio and trio.duo then
                    -- A pending restore may already show three rows in HOST.
                    -- Wait for the CLIENT PRIVATE acknowledgement as well.
                    phase = "partial"
                elseif members < seats then phase = "partial"
                elseif members > seats then
                    phase = lanSeats and members ~= lanSeats and "partial" or "group"
                elseif lanSeats then
                    phase = localLobby(rows) or "menu"
                end
                if phase ~= candidate then candidate, samples = phase, 0 end
                -- Five half-second samples span two seconds. Any transition
                -- cancels readiness immediately, even at the same headcount.
                if lanSeats and (phase == "local" or phase == "zombies" or phase == "pair" or phase == "pairmp" or phase == "multiplayer") and samples < 4 then
                    samples = samples + 1
                    report("menu")
                    return
                end
                if phase == "local" and seats == 1 and lanSeats == 2 and reported ~= phase then
                    pcall(campaignButtons)
                end
                report(phase)
                if phase == "partial" and trio and trio.parkReturn and not trio.parkSignalled
                    and members == 2 and rows == "LL" and pdParkTrial then
                    trio.parkSignalled = true
                    signal("parked")
                end
                -- Neither Zombies nor Multiplayer needs an open party.
                if lanSeats and phase == "local" then
                    local opened = pcall(openLobby, members)
                    if not opened then
                        -- Keep the live-map fallback and the other modes available.
                        if seats == 1 and lanSeats == 2 then rawset(_G, "__pd_offered", true)
                        else lanSeats = nil end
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
        if load.snapshot then print("PD-BO3 snapshot") else
            signal("loading")
            if pdMovies then pcall(campaignMovie, map) end
        end
        if not load.snapshot and type(map) == "string" and Engine.DvarString
            and (map:match("^zm_[%w_]+$") or map:match("^mp_[%w_]+$") or map:match("^cp_[%w_]+$")) then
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
            local clients = pdPairTrial and hostPC and seats == 3 and lanSeats == 4 and {}
            local limit = Engine.GetMaxLocalControllers and Engine.GetMaxLocalControllers() or 4
            for i = 0, math.min(4, limit) - 1 do
                if yes(Engine.IsControllerBeingUsed(i)) then
                    local id = Engine.GetClientNum(i)
                    if clients then clients[i] = id end
                    if type(id) == "number" and id >= 0 and id < 64 and not ids[id] then
                        ids[id], n = true, n + 1
                    end
                end
            end
            if clients then
                load.checks = (load.checks or 0) + 1
                if n ~= load.count or load.checks == 4 or load.checks == 20 then
                    pcall(traceSeats, "tick" .. load.checks, clients)
                end
            end
            if n ~= load.count then
                if pdPairTrial and hostPC and seats == 3 then
                    local rows = read(hostRows, Enum.LobbyType.LOBBY_TYPE_GAME)
                    print("PD-BO3 live GAME=" .. tostring(rows) .. " used=" .. tostring(read(Engine.GetUsedControllerCount)) .. " split=" .. tostring(read(Engine.DvarInt, nil, "splitscreen_playerCount")))
                end
                load.pair = 0
                print("PD-BO3 snapshot local=" .. n .. "/" .. seats)
                load.count = n
            end
            if n ~= seats then
                -- MatchState ignores pairlive for a regular trio. Keep
                -- watching for its third client if the snapshot was early.
                if load.pairReported then return end
                if not hostPC or seats ~= 3 or lanSeats ~= 4 or pdPairTrial ~= true or n ~= 2
                    or not (map:match("^zm_") or (pdBothTrial and map:match("^mp_"))) then return end
                local ok, rows = pcall(hostRows, Enum.LobbyType.LOBBY_TYPE_GAME)
                if not ok or (rows ~= "LL" and rows ~= "LLR" and rows ~= "LRL" and rows ~= "RLL") then
                    load.pair = 0
                    return
                end
                load.pair = (load.pair or 0) + 1
                if load.pair < 3 then return end
                load.pairReported = true
                print("PD-BO3 snapshot duo rows=" .. rows)
                signal("pairlive")
                if not pcall(observeView, load, every) then print("PD-BO3 view unavailable") end
                return
            end
            signal("live")
            if not load.pairReported and not pcall(observeView, load, every) then print("PD-BO3 view unavailable") end
            return true
        end
        if not load.snapshot or not check() then every(check) end
    end
    if not pcall(watch) then print("PD-BO3 phase=?") end
end
