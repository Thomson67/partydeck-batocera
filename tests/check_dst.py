from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dst as dst
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, validate

title = b'''local title = STRINGS.UI.MAINSCREEN.STEAMOFFLINEMODE
TheFrontEnd:PushScreen(confirm)
print ( "failed_communication" )
TheFrontEnd:PushScreen(confirm)
TheNet:NotifyAuthenticationFailure()
GoToMultiplayerMainMenu(forceOffline or false)
function MainScreen:OnUpdate(dt)
end
'''
menu = b'''function MultiplayerMainScreen:DoInit()
    self.banner_root = self.fixed_root:AddChild(MakeBanner(self))
end
function MultiplayerMainScreen:OnUpdate(dt)
end
'''
input_script = b'''TheInput = Input()
return Input
'''
camera = b'''function FollowCamera:SetDefault()
    self.distancetarget = 30
    self.maxdist = 50
    if self.cave then
        self.distancetarget = 25
        self.maxdist = 35
    end
    if self.gamemode_defaultfn then self.gamemode_defaultfn(self) end
end
'''
creation = b'''function Host:Load()
    self.server_settings_tab:SetDataForSlot(self.save_slot)
end
function Host:Restore()
    self.server_settings_tab:SetDataForSlot(self.save_slot)
end
function Host:Create(serverdata)
    local cluster_info = {settings={GAMEPLAY={}}}
    local cap = GetGameModeMaxPlayers(serverdata.game_mode)
    cluster_info.settings.GAMEPLAY.max_players = tostring(cap and math.min(serverdata.max_players, cap) or serverdata.max_players)
    return cluster_info.settings.GAMEPLAY.max_players
end
'''
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    rom = root/"Don't Starve Together.wsquashfs"
    assert recipe_for(rom).id == 'dst'
    assert validate(defaults(rom), rom)['adapter'] == dst.ADAPTER
    assert defaults(rom)['dst']['music_j1_only'] is True
    assert dst.validate({'language': 'keep'}) == dst.defaults()
    assert dst.validate({'language': 'keep'})['vertical_camera_distance'] == 130
    for bad in (90, 165, '120', True, 110.0):
        try:
            dst.validate({'language': 'keep', 'vertical_camera_distance': bad})
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    assert dst.patch_camera(camera, 100) == camera
    assert dst.patch_camera(b'unknown', 130) == b'unknown'
    assert dst.patch_host_slots(creation, 1) == creation
    assert b'math.max(tonumber(serverdata.max_players) or 1, 6)' in dst.patch_host_slots(creation, 6)
    assert dst.patch_host_slots(creation, 7) == creation
    assert dst.patch_host_slots(b'unknown', 2) == b'unknown'
    assert dst.validate({'language': 'keep', 'music_j1_only': False})['music_j1_only'] is False
    assert not dst.defaults()['resume_last_world']
    assert dst.validate({**dst.defaults(), 'resume_last_world': True})['resume_last_world']
    assert not dst.matches(root/'Dont Starve.wine')
    game = root/'drive_c'/'dst'
    bin64 = game/'bin64'
    bin64.mkdir(parents=True)
    (bin64/'dontstarve_steam_x64.exe').touch()
    bundle = game/dst.BUNDLE
    bundle.parent.mkdir(parents=True)
    with zipfile.ZipFile(bundle, 'w') as archive:
        archive.writestr('scripts/'+dst.TITLE, title)
        archive.writestr(dst.MENU, menu)
        archive.writestr('scripts/'+dst.INPUT, input_script)
        archive.writestr('scripts/'+dst.CAMERA, camera)
        archive.writestr(dst.SERVER_CREATION, creation)
        archive.writestr(dst.PLAYER_HUD, 'function PlayerHud:SetMainCharacter(maincharacter) end\nfunction PlayerHud:OnDestroy() end\nfunction PlayerHud:OnUpdate(dt) end\n')
        archive.writestr('scripts/'+dst.PLAYER_STATUS, b'self.root:SetScaleMode(SCALEMODE_PROPORTIONAL)\n')
        archive.writestr('scripts/'+dst.PLAYER_INFO, b'self.root = self.anchor:AddChild(Widget("root"))\n')
        archive.writestr(dst.TEXT, 'function Text:SetSize(sz)\n    self.inst.TextWidget:SetSize(sz)\n    self.size = sz\nend\n')
        archive.writestr(dst.FRONTEND, '\n'.join(
            f'function FrontEnd:{name}() return 1 end'
            for name in ('GetHUDScale', 'GetProportionalHUDScale', 'GetCraftingMenuScale')))
        archive.writestr('scripts/main.lua', b'LOC = require("languages/loc")\nrequire("languages/language")')
        archive.writestr('scripts/mainfunctions.lua', b'function OnNetworkDisconnect( message, should_reset, force_immediate_reset, details, miscdata)\nend\n')
        archive.writestr('unrelated.lua', b'unmodified')
    assert dst.find_bundle(bin64, root) == bundle
    assert dst.find_bundle(bin64, root/'elsewhere') is None
    guest = root/'guest.zip'
    host = root/'host.zip'
    token = 'a'*32
    ready = dst.readiness_dir(root/'j1', token)
    ready.mkdir()
    saves = root/'saves'/'j1'/'windows'
    signal = dst.WorldSignal(saves, ready, token)
    signal.poll()
    log = saves/'Dont Starve Together'/'client_log.txt'
    log.parent.mkdir(parents=True)
    log.write_text('[PartyDeck] J1 world ready ' + 'b'*32 + '\n[00:02:37]: [PartyDeck] J1 world re')
    signal.poll()
    assert not signal.marker.exists()
    with log.open('a') as stream:
        stream.write('ady ' + token + '\n')
    signal.poll()
    assert signal.marker.is_file()
    with log.open('a') as stream:
        stream.write('[PartyDeck] J1 world closed ' + token + '\n')
    signal.poll()
    assert not signal.marker.exists()
    log.write_text('[PartyDeck] J1 world ready ' + token + '\n')
    signal.poll()
    assert signal.marker.is_file()
    with patch.object(dst, 'overlay') as mount:
        slot = game/'data'/'partydeck-dst'
        assert dst.mount_signal(bundle, root/'j2', token) == (slot,)
        mount.assert_called_once_with(slot, ready)
        slot.rmdir()
        slot.symlink_to(root)
        try:
            dst.mount_signal(bundle, root/'j2', token)
        except ValueError:
            pass
        else:
            raise AssertionError('redirected signal accepted')
        slot.unlink()
    with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT='vertical', PARTYDECK_SCREEN_PLAYERS='2'):
        assert dst.vertical_pair()
        os.environ['PARTYDECK_SCREEN_PLAYERS'] = '4'
        assert not dst.vertical_pair()
        os.environ.update(PARTYDECK_SESSION_SPLIT='horizontal', PARTYDECK_SCREEN_PLAYERS='2')
        assert not dst.vertical_pair()
        os.environ.update(PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540',
                          PARTYDECK_DST_KEYBOARD='1', PARTYDECK_SESSION_PLAYERS='4')
        assert dst.private_display(dst.defaults()) == (1920, 540)
        assert dst.private_display({'fullscreen': False}) is None
        os.environ['PARTYDECK_SCREEN_PLAYERS'] = '1'
        assert dst.private_display(dst.defaults()) is None
    assert dst.split_display(3840, 1080, 'horizontal', 2, True) == (3840, 1080)
    assert dst.split_display(1920, 540, 'horizontal', 2, False) is None
    assert dst.split_display(960, 540, 'horizontal', 4, True) is None
    assert dst.patch_keyboard(b'unknown') == b'unknown'
    for peer in (None, '192.168.247.11'):
        dst.patch_bundle(bundle, guest, peer, keyboard=True, horizontal_pair=True,
                         fullscreen_size=(1920, 540), players=4)
        with zipfile.ZipFile(guest) as output:
            assert b'w == 1920 and h == 540' in output.read(dst.MENU)
            first = output.read('scripts/'+dst.TITLE)
            assert b'mw == 1920 and mh == 540' in first and b'banner_root:SetScale' not in first
            assert (b'JoinServer(selected)' in output.read(dst.MENU)) == bool(peer)
            kb_script = output.read('scripts/'+dst.INPUT)
            assert b'TheInput:ControllerAttached() return false' in kb_script
    for peer in (None, '192.168.247.11'):
        dst.patch_bundle(bundle, guest, peer, shared_screen=False, players=3, vertical=True,
                         fullscreen_size=(1920, 1080), hud_scale=125, text_scale=120,
                         session_token=token, vertical_camera_distance=160)
        with zipfile.ZipFile(guest) as output, zipfile.ZipFile(bundle) as original:
            for name in (dst.FRONTEND, dst.TEXT, 'scripts/'+dst.CAMERA, 'scripts/'+dst.PLAYER_STATUS,
                         'scripts/'+dst.PLAYER_INFO):
                assert output.read(name) == original.read(name)
            client = output.read(dst.MENU)
            assert b'SetHUDSize' not in client and b'SetCraftingMenuSize' not in client
            assert b'w == 1920 and h == 1080' in client
            if peer:
                assert b'JoinServer(selected)' in client
            else:
                assert output.read(dst.SERVER_CREATION) == dst.patch_host_slots(creation, 3)
                assert token.encode() in output.read(dst.PLAYER_HUD)
    dst.patch_bundle(bundle, guest, '192.168.247.11', language='french', mute_music=True,
                     fullscreen_size=(1920, 540), hud_scale=125, text_scale=120, session_token=token,
                     vertical_camera_distance=160, players=2)
    dst.patch_bundle(bundle, host, language='french', session_token=token, players=2)
    with zipfile.ZipFile(guest) as output:
        assert output.read('scripts/'+dst.CAMERA) == camera
        assert output.read('scripts/'+dst.INPUT) == input_script
        assert output.read(dst.SERVER_CREATION) == creation
        assert b'server.ip == "192.168.247.11"' in output.read(dst.MENU)
        assert b'GetServerListingFromActualIndex(index)' in output.read(dst.MENU)
        assert b'JoinServer(selected)' in output.read(dst.MENU)
        client = output.read(dst.MENU)
        assert b'Profile:SetHUDSize(10)' in client and b'Profile:SetCraftingMenuSize(10)' in client
        assert b'if not self.partydeck_world_ready then return end' not in client
        assert b'if self.partydeck_world_ready or self.partydeck_wait - self.partydeck_first_seen >=' in client
        assert b'kleifileexists("partydeck-dst/ready.txt")' in client
        assert b'TheNet:StartClient("192.168.247.11", 10999, 0, nil)' in client
        assert b'GetServerListingReadDirty() or poll' in client
        assert b'io.open(' not in client
        assert b'w == 1920 and h == 540' in output.read(dst.MENU)
        assert b'original(self) * (125 / 100)' in output.read(dst.FRONTEND)
        assert b'self.root:SetScale(1.25, 1.25, 1)' in output.read('scripts/'+dst.PLAYER_STATUS)
        assert b'self.root:SetScale(1.25, 1.25, 1)' in output.read('scripts/'+dst.PLAYER_INFO)
        assert b'SetSize(sz * (120 / 100))' in output.read(dst.TEXT)
        assert b'self.size = sz' in output.read(dst.TEXT)
        assert b'StopSearchingServers' not in client.split(b'local selected = TheNet:GetServerListingFromActualIndex(index)', 1)[1].split(b'JoinServer(selected)', 1)[0]
        with zipfile.ZipFile(bundle) as original:
            assert output.read('scripts/mainfunctions.lua') == original.read('scripts/mainfunctions.lua')
        assert b'self.partydeck_wait - self.partydeck_first_seen >= 45' in client
        patched = output.read('scripts/'+dst.TITLE)
        assert patched.count(b'GoToMultiplayerMainMenu(true)') == 3
        assert b'SetDisplayMode' not in patched
        assert b'self.inst:DoTaskInTime' in patched
        assert b'TheMixer:SetLevel("set_music", 0)' in patched
        assert b'LANGUAGE.FRENCH' in output.read('scripts/main.lua')
        assert output.read('unrelated.lua') == b'unmodified'
    # Execute the generated callback when a Lua interpreter is available.
    lua = shutil.which('lua') or shutil.which('texlua')
    if lua:
        controls = root/'controls.lua'
        controls.write_bytes(b'''
TheNet = { IsDedicated = function() return false end }
function Input()
    return {controllerid_cached=1, EnableMouse=function(self, flag) self.mouse=flag end,
            DisableAllControllers=function(self) self.off=true end}
end
local function boot()
''' + kb_script + b'''
end
boot()
TheInput:EnableAllControllers()
assert(TheInput.mouse and TheInput.off and not TheInput:ControllerAttached())
assert(not TheInput:ControllerConnected() and TheInput:GetControllerID()==0)
assert(TheInput:CacheController()==0 and TheInput.controllerid_cached==0)
local title, tasks, changes = {}, {}, 0
local w, h = 1280, 720
TheSim = {GetScreenSize=function() return w,h end}
TheFrontEnd = {GetActiveScreen=function() return title end, GetGraphicsOptions=function()
    return {GetNumDisplayModes=function() return 2 end,
            GetDisplayMode=function(_,_,i) if i==0 then return 1280,720 else return 1920,540 end end,
            SetDisplayMode=function(_,display,i,full)
                assert(display==0 and i==1 and full)
                changes=changes+1
            end}
end}
title.inst={DoTaskInTime=function(self, delay, action) tasks[#tasks+1]=action end}
local function onupdate(self)
''' + dst.fit_display((1920,540), vertical=False) + b'''
end
onupdate(title)
onupdate(title)
assert(#tasks==1)
tasks[1]()
assert(changes==1 and #tasks==2)
w,h=1920,540
tasks[2]()
assert(changes==1 and #tasks==2)
''')
        subprocess.run([lua, str(controls)], check=True)
        host_script = root/'slots.lua'
        host_script.write_bytes(b'Host = {}\n' + dst.patch_host_slots(creation, 2) + b'''
function GetGameModeMaxPlayers(mode) return mode == "limited" and 3 or nil end
local online, selected, mode = false, 1, "survival"
Host.server_settings_tab = {
    SetDataForSlot = function() end,
    GetGameMode = function() return mode end,
    GetOnlineMode = function() return online end,
    GetMaxPlayers = function() return selected end,
    max_players = {spinner = {SetSelected=function(_, n) selected = n end}}
}
local function launch(n)
    return Host:Create({online_mode=online, max_players=n, game_mode=mode})
end
Host:Load()
assert(selected == 2 and launch(1) == "2" and launch(6) == "6")
selected = 1
Host:Restore()
assert(selected == 2)
online, selected = true, 1
Host:Load()
assert(selected == 1 and launch(1) == "1")
''' + dst.patch_host_slots(creation, 4) + b'''
online = false
Host:Load()
assert(selected == 4 and launch(2) == "4")
mode, selected = "limited", 1
Host:Load()
assert(selected == 3 and launch(1) == "3")
''')
        subprocess.run([lua, str(host_script)], check=True)
        camera_script = root/'camera.lua'
        camera_script.write_bytes(b'FollowCamera = {}\n' + dst.patch_camera(camera, 130) + b'''
FollowCamera:SetDefault()
assert(FollowCamera.distancetarget == 39)
FollowCamera:SetDefault()
assert(FollowCamera.distancetarget == 39)
FollowCamera.cave = true
FollowCamera:SetDefault()
assert(FollowCamera.distancetarget == 32.5)
''' + dst.patch_camera(camera, 160) + b'''
FollowCamera:SetDefault()
assert(FollowCamera.distancetarget == 35)
FollowCamera.gamemode_defaultfn = function(self) self.distancetarget = 32 end
FollowCamera:SetDefault()
assert(FollowCamera.distancetarget == 32)
''')
        subprocess.run([lua, str(camera_script)], check=True)
        script = root/'join.lua'
        script.write_bytes(b'MultiplayerMainScreen = {}\n' + client + b'''
local current, ready, listing, attempts, joins, pending
TheFrontEnd = {GetActiveScreen=function() return current end, GetIsOfflineMode=function() return true end}
TheNet = {
    HasPendingConnection=function() return pending end,
    GetServerListingReadDirty=function() return false end,
    GetServerListings=function() return {listing} end,
    GetServerListingFromActualIndex=function(_, i) assert(i == 1) return listing end,
    SearchLANServers=function(_, offline) assert(offline) end,
    StopSearchingServers=function() end,
    StartClient=function(_, ip, port)
        assert(ready and ip == "192.168.247.11" and port == 10999)
        attempts = attempts + 1
        return true
    end
}
function kleifileexists(path) assert(path == "partydeck-dst/ready.txt") return ready end
function DisableAllDLC() end
function ShowConnectingToGamePopup() end
function JoinServer(server) assert(server == listing) joins = joins + 1 end
local function tick(n)
    for i = 1, n do MultiplayerMainScreen.OnUpdate(current, 1) end
end
local function reset()
    current = {partydeck_ui_size=true, partydeck_display=true}
    ready, pending, attempts, joins = false, false, 0, 0
    listing = {ip="192.168.247.11", port=10999, offline=true}
end
reset()
tick(5)
assert(joins == 0 and attempts == 0)
ready = true
tick(10)
assert(joins == 1 and attempts == 0)
reset()
listing = nil
tick(60)
assert(attempts == 0)
ready = true
tick(3)
ready = false
tick(5)
assert(attempts == 0)
ready, pending = true, true
tick(10)
assert(attempts == 0)
pending = false
tick(15)
assert(attempts == 1 and joins == 0)
reset()
listing.port = 10998
ready = true
tick(10)
assert(joins == 0 and attempts == 1)
reset()
tick(48)
assert(joins == 1 and attempts == 0)
''')
        subprocess.run([lua, str(script)], check=True)
    with zipfile.ZipFile(host) as output:
        host_menu = output.read(dst.MENU)
        assert output.read(dst.SERVER_CREATION) == dst.patch_host_slots(creation, 2)
        assert b'Profile:SetHUDSize(10)' in host_menu and b'Profile:SetCraftingMenuSize(10)' in host_menu
        assert b'JoinServer' not in host_menu
        assert b'J1 world ready ' + token.encode() in output.read(dst.PLAYER_HUD)
        assert b'J1 world closed ' + token.encode() in output.read(dst.PLAYER_HUD)
        assert b'io.open(' not in output.read(dst.PLAYER_HUD)
        assert b'GetServerMaxPlayers' not in output.read(dst.PLAYER_HUD)
        assert b'SetSize(sz)' in output.read(dst.TEXT)
        assert b'self.root:SetScale(' not in output.read('scripts/'+dst.PLAYER_STATUS)
        assert b'self.root:SetScale(' not in output.read('scripts/'+dst.PLAYER_INFO)
        assert b'set_music' not in output.read('scripts/'+dst.TITLE)
        assert b'Profile.GetVolume' not in output.read('scripts/main.lua')
    assert b'partydeck_display' not in host_menu
    assert b'letterbox:Hide()' not in client
    assert dst.vertical_size(960, 1080) == (1280, 1440)
    assert dst.vertical_size(1920, 2160) == (1920, 2160)
    for peer in (None, '192.168.247.11'):
        dst.patch_bundle(bundle, host, peer, session_token=token, vertical=True,
                         vertical_camera_distance=130,
                         fullscreen_size=dst.vertical_size(960, 1080))
        with zipfile.ZipFile(host) as output:
            assert output.read('scripts/'+dst.CAMERA) == dst.patch_camera(camera, 130)
            assert b'self.letterbox:Hide()' in output.read(dst.MENU)
            for script in (dst.MENU, dst.PLAYER_HUD):
                assert b'TheSim:GetScreenSize()' in output.read(script)
                assert b'mw == 1280 and mh == 1440' in output.read(script)
                assert b'[PartyDeck] DST vertical' not in output.read(script)
                assert b'if w == 1280 and h == 1440 then' in output.read(script)
    dst.patch_bundle(bundle, host, session_token=token, resume_token=token)
    with zipfile.ZipFile(host) as output:
        resume = output.read(dst.MENU)
        assert b'ShardSaveGameIndex:GetSlotLastTimePlayed(candidate)' in resume
        assert b'previous == token' in resume
        assert b'local slots_screen = ServerSlotScreen(previous_screen)' in resume
        assert b'ServerCreationScreen(slots_screen, slot)' in resume
        assert b'screen:CanResume()' in resume
        assert b'screen:Create(true)' in resume
    with zipfile.ZipFile(guest) as output:
        assert b'partydeck_resume_session' not in output.read(dst.MENU)
    dst.patch_bundle(bundle, guest, '192.168.247.11', session_token=token, resume_last_world=True)
    with zipfile.ZipFile(guest) as output:
        client = output.read(dst.MENU)
        assert b'self.partydeck_wait - self.partydeck_first_seen >= 20' in client
        assert b'if self.partydeck_world_ready or ' in client
    with zipfile.ZipFile(bundle) as stock:
        assert stock.read('scripts/'+dst.TITLE) == title
        assert stock.read(dst.SERVER_CREATION) == creation
        assert stock.read('scripts/'+dst.CAMERA) == camera
    try:
        dst.patch_title(b'unsupported')
    except ValueError:
        pass
    else:
        raise AssertionError('unknown title layout accepted')
    original_id = '76561197960265768'
    assigned = []
    for index in (1, 2):
        player = root/f'j{index}'
        cfg = player/'game/bin64/steam_settings'
        cfg.mkdir(parents=True)
        (cfg.parent/'dontstarve_steam_x64.exe').touch()
        (cfg/'steam_appid.txt').write_text('322330\n')
        (cfg/'force_steamid.txt').write_text(original_id + '\n')
        (cfg/'configs.user.ini').write_text('[user::general]\naccount_name=Test\n')
        dst.configure_goldberg(player, player/'game')
        steamid = (cfg/'force_steamid.txt').read_text().strip()
        assert f'account_steamid={steamid}' in (cfg/'configs.user.ini').read_text().replace(' ', '')
        assert 'account_name=Test' in (cfg/'configs.user.ini').read_text()
        dst.configure_goldberg(player, player/'game')
        assert (cfg/'force_steamid.txt').read_text().strip() == steamid
        assigned.append(steamid)
    assert assigned == [original_id, str(int(original_id) + 1)]
print('DST: catalog detection, isolated host/client bundles and unknown-layout fallback verified.')
