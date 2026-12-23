-- PD native guest. Appended only to the private 1+1 and 2+2 LobbyVM.
-- Preserve the local party when its leader quits a remote game.
do
    local left, cleanup = LobbyVM.LobbyClientLeftEvent, LobbyVM.OnComErrorCleanup
    local pending
    local function localParty()
        local k = Enum.LobbyType.LOBBY_TYPE_PRIVATE
        if Engine.GetPrimaryController() ~= 0 or LobbyVM.AutoJoin.data ~= nil
            or Engine.GetLobbyNetworkMode() ~= Enum.LobbyNetworkMode.LOBBY_NETWORKMODE_LAN
            or not Engine.IsLobbyHost(k) then return end
        local n = Engine.GetLobbyClientCount(k)
        if n ~= 1 and n ~= 2 then return end
        local rows = Engine.LobbyGetSessionClients(Enum.LobbyModule.LOBBY_MODULE_HOST, k).sessionClients
        if #rows ~= n then return end
        local ids = {}
        for _, row in ipairs(rows) do
            local pad = row.localController
            if (row.isLocal ~= true and row.isLocal ~= 1) or not row.xuid or ids[pad]
                or (pad ~= 0 and pad ~= 1) or ids[1-pad] == row.xuid then return end
            ids[pad] = row.xuid
        end
        if not ids[0] then return end
        return {count=n, ids=ids}
    end
    local function leave(event)
        local t, kind = LobbyData.UITargets, Enum.LobbyType.LOBBY_TYPE_GAME
        local screen = Engine.GetLobbyUIScreen()
        local current = screen == t.UI_ZMLOBBYLANGAME.id and t.UI_ZMLOBBYLANGAME
            or screen == t.UI_MPLOBBYLANGAME.id and t.UI_MPLOBBYLANGAME
        if not current or event.lobbyType ~= kind or Engine.IsLobbyHost(kind) then return end
        local group = localParty()
        local with = LuaEnums.LEAVE_WITH_PARTY.WITH
        if not group or with == nil then return end
        if current == t.UI_MPLOBBYLANGAME then
            group.started = Engine.milliseconds()
            pending = group
        end
        return Lobby.ProcessNavigate.LeaveGameLobby(0, current, t.UI_MODESELECT, with, "")
    end
    pdGuestLeave = function(event)
        pending = nil
        local ok, process = pcall(leave, event)
        if ok and process and process.head then return process end
        pending = nil
    end
    LobbyVM.LobbyClientLeftEvent = function(event)
        local process = pdGuestLeave(event)
        if process then return Lobby.ProcessQueue.AddToQueue("LobbyClientLeft", process) end
        return left(event)
    end

    -- BOIII can report a delayed drop in the frontend after Quit Match.
    -- Keep its error dialog. Only omit the second party recovery after
    -- the previous leave has already finished with an intact local party.
    local function retained(data)
        if not pending or data.errorCode ~= Enum.errorCode.ERROR_DROP then return end
        local saved = pending
        pending = nil
        local elapsed = Engine.milliseconds() - saved.started
        if elapsed < 0 or elapsed > 30000 or data.errorShutdown or data.signoutUsers
            or not string.find(data.errorMsg, "EXE_CONFIGSTRINGMISMATCH3", 1, true)
            or Engine.GetLobbyUIScreen() ~= LobbyData.UITargets.UI_MODESELECT.id
            or Engine.IsLobbyActive(Enum.LobbyType.LOBBY_TYPE_GAME) then return end
        local group = localParty()
        if not group or group.count ~= saved.count then return end
        if group.ids[0] ~= saved.ids[0] or group.ids[1] ~= saved.ids[1] then return end
        return true
    end
    LobbyVM.OnComErrorCleanup = function(data)
        local ok, keep = pcall(retained, data)
        if ok and keep then
            Engine.LobbyLaunchClear()
            return LuaUtils.UI_ShowErrorMessageDialog(data.controller, data.errorMsg)
        end
        return cleanup(data)
    end
end
