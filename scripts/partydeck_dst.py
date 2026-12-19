"""Private LAN startup for Don't Starve Together."""
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from partydeck_lan import fullscreen_lan


ADAPTER = 'dont-starve-together'
BUNDLE = Path('data/databundles/scripts.zip')
TITLE = 'screens/redux/mainscreen.lua'
MENU = 'screens/redux/multiplayermainscreen.lua'
SERVER_CREATION = 'screens/redux/servercreationscreen.lua'
INPUT = 'input.lua'
KEYBOARD_SEAT = 'PARTYDECK_DST_KEYBOARD'
MAIN = 'main.lua'
FRONTEND = 'frontend.lua'
TEXT = 'widgets/text.lua'
PLAYER_HUD = 'screens/playerhud.lua'
PLAYER_STATUS = 'screens/playerstatusscreen.lua'
PLAYER_INFO = 'screens/playerinfopopupscreen.lua'
CAMERA = 'cameras/followcamera.lua'
CAMERA_DISTANCES = tuple(range(100, 161, 10))
DEFAULT_CAMERA_DISTANCE = 130
HUD_SIZES = (100, 115, 125, 140)
TEXT_SIZES = (100, 110, 120, 130)
LANGUAGES = {'keep': 'Conserver', 'english': 'Anglais', 'french': 'Français',
             'german': 'Allemand', 'spanish': 'Espagnol', 'italian': 'Italien',
             'portuguese_br': 'Portugais brésilien', 'polish': 'Polonais',
             'russian': 'Russe', 'korean': 'Coréen',
             'chinese_s': 'Chinois simplifié', 'chinese_t': 'Chinois traditionnel'}


def defaults():
    return dict(language='keep', music_j1_only=True, fullscreen=True, hud_scale=125, text_scale=110,
                resume_last_world=False, vertical_camera_distance=DEFAULT_CAMERA_DISTANCE)


def validate(options):
    if options is None:
        return defaults()
    if (not isinstance(options, dict) or not isinstance(options.get('language'), str)
            or options['language'] not in LANGUAGES or type(options.get('music_j1_only', True)) is not bool
            or type(options.get('fullscreen', True)) is not bool
            or type(options.get('resume_last_world', False)) is not bool
            or type(options.get('vertical_camera_distance', DEFAULT_CAMERA_DISTANCE)) is not int
            or options.get('vertical_camera_distance', DEFAULT_CAMERA_DISTANCE) not in CAMERA_DISTANCES
            or type(options.get('hud_scale', 125)) is not int or options.get('hud_scale', 125) not in HUD_SIZES
            or type(options.get('text_scale', 110)) is not int or options.get('text_scale', 110) not in TEXT_SIZES):
        from partydeck_i18n import tr
        raise ValueError(tr('Réglages de Don’t Starve Together invalides.'))
    return {**defaults(), **options}


def matches(rom):
    name = re.sub(r'[^a-z0-9]', '', rom.stem.lower())
    return 'dontstarvetogether' in name or 'donotstarvetogether' in name


def insert(data, anchor, addition):
    if data.count(anchor) != 1:
        raise ValueError('unrecognized DST menu script')
    return data.replace(anchor, anchor + addition, 1)


def patch_title(data, mute_music=False, *, keyboard_display=None):
    audio = b''
    if mute_music:
        audio = b'''
    if not self.partydeck_music_muted then
        self.partydeck_music_muted = true
        TheMixer:SetLevel("set_music", 0)
    end
'''
    # Handle a restored window size before entering the multiplayer menu.
    display = fit_display(keyboard_display, vertical=False) if keyboard_display else b''
    data = insert(data, b'function MainScreen:OnUpdate(dt)', audio + display + b'''
    if not self.partydeck_started and TheFrontEnd:GetActiveScreen() == self then
        self.partydeck_delay = (self.partydeck_delay or 0) + dt
        if self.partydeck_delay >= 2 then
            self.partydeck_started = true
            self.inst:DoTaskInTime(0, function()
                if TheFrontEnd:GetActiveScreen() == self then
                    print("[PartyDeck] Starting offline menu")
                    self:OnLoginButton(true)
                else
                    self.partydeck_started = nil
                end
            end)
        end
    end
''')
    # Select the game's existing offline choice, only in the branch where the
    # native login code already offers it. Preserve license and consent checks.
    pattern = rb'(local title = STRINGS\.UI\.MAINSCREEN\.STEAMOFFLINEMODE\b[\s\S]*?TheFrontEnd:PushScreen\(confirm\))'
    data, count = re.subn(pattern, lambda m: m[1] + b'''
        TheFrontEnd:PopScreen()
        GoToMultiplayerMainMenu(true)
        return
''', data)
    if count != 1:
        raise ValueError('unrecognized DST offline prompt')
    # The same offline choice can be offered later by the login callback.
    pattern = rb'(print\s*\(\s*"failed_communication"\s*\)[\s\S]*?TheFrontEnd:PushScreen\(confirm\))'
    # The original failure branch already notifies the engine after this
    # popup is shown. Run the offline choice immediately afterwards.
    data = re.sub(pattern + rb'(\s*TheNet:NotifyAuthenticationFailure\(\))',
                  lambda m: m[0] + b'''
            TheFrontEnd:PopScreen()
            GoToMultiplayerMainMenu(true)
''', data, count=1)
    # A cached login can succeed even in the private LAN. Keep that native
    # login flow but still enter the offline menu.
    data = re.sub(rb'GoToMultiplayerMainMenu\(\s*forceOffline or false\s*\)',
                  b'GoToMultiplayerMainMenu(true)', data)
    return data


def readiness_dir(player, token):
    if not re.fullmatch(r'[0-9a-f]{32}', token or ''):
        raise ValueError('invalid DST session token')
    return player.parent/f'dst-world-{token}'


class WorldSignal:
    """Relay the current host's HUD events without asking Lua to write outside data/."""
    def __init__(self, saves, directory, token):
        self.saves = saves
        self.marker = directory/'ready.txt'
        self.event = re.compile(rb'\[PartyDeck\] J1 world (ready|closed) ' + token.encode('ascii') + rb'\b')
        self.positions = {}
        self.warned = False

    def poll(self):
        try:
            for path in self.saves.glob('*/client_log.txt'):
                if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
                    continue
                with path.open('rb') as stream:
                    stat = os.fstat(stream.fileno())
                    inode, offset = self.positions.get(path, (None, 0))
                    if inode != stat.st_ino or stat.st_size < offset:
                        offset = 0
                    if offset == stat.st_size:
                        continue
                    # Keep an overlap so a partial log write cannot lose an event.
                    stream.seek(max(0, offset - 96))
                    chunk = stream.read(1024 * 1024)
                    for match in self.event.finditer(chunk):
                        if stream.tell() - len(chunk) + match.end() <= offset:
                            continue
                        if match[1] == b'ready':
                            self.marker.touch()
                        else:
                            self.marker.unlink(missing_ok=True)
                    self.positions[path] = (stat.st_ino, stream.tell())
        except OSError as error:
            if not self.warned:
                print(f'PartyDeck DST: host signal unavailable: {error}', flush=True)
                self.warned = True


def patch_host_ready(data, token):
    if not re.fullmatch(r'[0-9a-f]{32}', token):
        raise ValueError('invalid DST session token')
    session = token.encode('ascii')
    data = insert(data, b'function PlayerHud:SetMainCharacter(maincharacter)', b'''
    if maincharacter then
        self.inst:DoTaskInTime(1, function()
            if self.owner == maincharacter and maincharacter:IsValid() then
                self.partydeck_world_ready = true
                print("[PartyDeck] J1 world ready ''' + session + b'''")
            end
        end)
    end
''')
    return insert(data, b'function PlayerHud:OnDestroy()', b'''
    if self.partydeck_world_ready then
        print("[PartyDeck] J1 world closed ''' + session + b'''")
    end
''')


def resume_code(token):
    if not re.fullmatch(r'[0-9a-f]{32}', token):
        raise ValueError('invalid DST session token')
    return b'''
    if self.partydeck_resume_checked or not self.offline or self.leaving
            or TheFrontEnd:GetActiveScreen() ~= self then return end
    self.partydeck_resume_delay = (self.partydeck_resume_delay or 0) + dt
    if self.partydeck_resume_delay < 2.5 then return end
    self.partydeck_resume_checked = true

    -- Keep this choice across SimReset when the host returns from the world.
    local key, token = "partydeck_resume_session", "''' + token.encode('ascii') + b'''"
    TheSim:GetPersistentString(key, function(found, previous)
        if (found and previous == token) or self.leaving or TheFrontEnd:GetActiveScreen() ~= self then return end
        TheSim:SetPersistentString(key, token, false, function()
            if self.leaving or TheFrontEnd:GetActiveScreen() ~= self then return end
            local slot, newest
            for _, candidate in ipairs(ShardSaveGameIndex:GetValidSlots()) do
                local played = ShardSaveGameIndex:GetSlotLastTimePlayed(candidate)
                if type(played) == "number" and played > 0 and
                        (not newest or played > newest or (played == newest and candidate < slot)) then
                    slot, newest = candidate, played
                end
            end
            if not slot then
                print("[PartyDeck] No previously played world to resume")
                return
            end

            local ServerCreationScreen = require("screens/redux/servercreationscreen")
            self:_GoToOnlineScreen(function(previous_screen)
                local slots_screen = ServerSlotScreen(previous_screen)
                slots_screen.inst:DoTaskInTime(SCREEN_FADE_TIME + 0.25, function()
                    if TheFrontEnd:GetActiveScreen() ~= slots_screen or ShardSaveGameIndex:IsSlotEmpty(slot) then return end
                    -- The settings screen reads the selected world's details from its parent list.
                    local screen = ServerCreationScreen(slots_screen, slot)
                    TheFrontEnd:PushScreen(screen)
                    screen.inst:DoTaskInTime(0, function()
                        if TheFrontEnd:GetActiveScreen() ~= screen or not screen:CanResume() then return end
                        if screen.server_settings_tab:GetOnlineMode() then
                            print("[PartyDeck] Last world is online; waiting for host settings")
                            return
                        end
                        print("[PartyDeck] Resuming last offline world", slot)
                        screen:Create(true)
                    end)
                end)
                return slots_screen
            end, {})
        end)
    end)
'''


def vertical_size(width, height):
    # Keep the game's 1280-wide UI canvas even on narrow Gamescope outputs.
    if width >= 1280:
        return width, height
    return 1280, round(height * 1280 / width)


def split_display(width, height, split, players, keyboard):
    """Return the private fullscreen mode shared by Gamescope, Wine and DST."""
    if players != 2 or min(width, height) <= 0:
        return None
    if split == 'vertical':
        return vertical_size(width, height)
    if split == 'horizontal' and keyboard:
        # Keep a 1:1 pointer mapping. DST handles its own menu letterboxing.
        return width, height
    return None


def tile_size():
    return tuple(int(os.environ.get(f'PARTYDECK_PLAYER_{axis}', '0')) for axis in ('WIDTH', 'HEIGHT'))


def private_display(settings):
    if not settings['fullscreen']:
        return None
    return split_display(*tile_size(),
                         os.environ.get('PARTYDECK_SESSION_SPLIT'),
                         int(os.environ.get('PARTYDECK_SCREEN_PLAYERS', '1')),
                         os.environ.get(KEYBOARD_SEAT) == '1')


def patch_keyboard(data):
    # Keep the original line numbers for DST's native input callbacks. The
    # game caches the last controller ID again on entering the world.
    anchor = b'return Input'
    if not re.search(rb'\bTheInput\s*=\s*Input\(\)', data) or not data.rstrip().endswith(anchor):
        return data
    return data.rstrip()[:-len(anchor)] + b'''
if not TheNet:IsDedicated() then
    function TheInput:ControllerAttached() return false end
    function TheInput:ControllerConnected() return false end
    function TheInput:GetControllerID() return 0 end
    function TheInput:CacheController()
        self.controllerid_cached = 0
        return 0
    end
    TheInput.EnableAllControllers = TheInput.DisableAllControllers
    TheInput:EnableMouse(true)
end
return Input
'''


def fit_menu_background(data):
    # Only enlarge the artwork behind the controls. Some screens add their own bars.
    backgrounds = (
        (b'self.banner_root = self.fixed_root:AddChild(MakeBanner(self))', 'self.banner_root'),
        (b'self.bg = self.root:AddChild(TEMPLATES.PlainBackground())', 'self.bg'),
        (b'self.bg = self:AddChild(TEMPLATES.PlainBackground())', 'self.bg'),
    )
    for anchor, widget in backgrounds:
        if data.count(anchor) == 1:
            return insert(data, anchor, f"""
    local pd_w, pd_h = TheSim:GetScreenSize()
    if pd_w > 0 then {widget}:SetScale(math.max(1, RESOLUTION_X * pd_h / (RESOLUTION_Y * pd_w))) end
    if self.letterbox then self.letterbox:Hide() end
""".encode('ascii'))
    return data


def fit_display(size, *, vertical):
    width, height = size
    banner = '''
                    if self.banner_root then
                        self.banner_root:SetScale(math.max(1, RESOLUTION_X * h / (RESOLUTION_Y * w)))
                    end''' if vertical else ''
    return f"""
    if not self.partydeck_display and TheFrontEnd:GetActiveScreen() == self then
        self.partydeck_display = true
        local function fit_display(attempt)
            if TheFrontEnd:GetActiveScreen() ~= self then
                self.partydeck_display = nil
                return
            end
            local ok, err = pcall(function()
                local w, h = TheSim:GetScreenSize()
                if w == {width} and h == {height} then{banner}
                    return
                end
                if attempt >= 2 then return end
                self.inst:DoTaskInTime(3, function() fit_display(attempt + 1) end)
                if attempt > 0 then return end
                local graphics = TheFrontEnd:GetGraphicsOptions()
                for i = 0, graphics:GetNumDisplayModes(0) - 1 do
                    local mw, mh = graphics:GetDisplayMode(0, i)
                    if mw == {width} and mh == {height} then
                        graphics:SetDisplayMode(0, i, true)
                        return
                    end
                end
            end)
            if not ok then print("[PartyDeck] Fullscreen:", err) end
        end
        self.inst:DoTaskInTime(0.5, function() fit_display(0) end)
    end
""".encode('ascii')


def patch_menu(data, host, size=None, signal=False, resume_token=None, *,
               resume_last_world=False, vertical=False, shared_screen=True):
    code = b'''
    if not self.partydeck_ui_size and TheFrontEnd:GetActiveScreen() == self then
        self.partydeck_ui_size = true
        Profile:SetHUDSize(10)
        Profile:SetCraftingMenuSize(10)
    end
''' if shared_screen else b''
    if vertical and size:
        code += fit_display(size, vertical=True)
    elif size:
        width, height = size
        code += f'''
    if TheFrontEnd:GetActiveScreen() == self and not self.partydeck_display then
        self.partydeck_display_delay = (self.partydeck_display_delay or 0) + dt
        if self.partydeck_display_delay >= 1.5 then
            self.partydeck_display = true
            self.inst:DoTaskInTime(0, function()
                if TheFrontEnd:GetActiveScreen() ~= self then
                    self.partydeck_display = nil
                    return
                end
                local ok, err = pcall(function()
                    local graphics = TheFrontEnd:GetGraphicsOptions()
                    local mode = graphics:GetCurrentDisplayModeID(0)
                    local w, h = graphics:GetDisplayMode(0, mode)
                    if not (graphics:IsFullScreen() and w == {width} and h == {height}) then
                        for i = 0, graphics:GetNumDisplayModes(0) - 1 do
                            w, h = graphics:GetDisplayMode(0, i)
                            if w == {width} and h == {height} then
                                graphics:SetDisplayMode(0, i, true)
                                return
                            end
                        end
                        print("[PartyDeck] Split fullscreen mode unavailable")
                    end
                end)
                if not ok then print("[PartyDeck] Fullscreen:", err) end
            end)
        end
    end
'''.encode('ascii')
    if not host:
        if resume_token:
            code += resume_code(resume_token)
        return insert(data, b'function MultiplayerMainScreen:OnUpdate(dt)', code) if code else data
    gate = b''
    if signal:
        gate = b'''
    if poll then
        local ok, ready = pcall(function()
            return kleifileexists("partydeck-dst/ready.txt")
        end)
        if not ok then
            if not self.partydeck_warned then
                self.partydeck_warned = true
                print("[PartyDeck] J1 signal unavailable", tostring(ready))
            end
        elseif ready then
            if not self.partydeck_world_ready then
                self.partydeck_world_ready = self.partydeck_wait
            end
        elseif self.partydeck_world_ready then
            self.partydeck_world_ready = nil
            self.partydeck_search = nil
            self.partydeck_first_seen = nil
            self.partydeck_direct = nil
            TheNet:StopSearchingServers()
        end
    end
'''
    # Loading a saved world usually needs less time than generating a new one.
    fallback_delay = b'15'
    if signal:
        fallback_delay = b'20' if resume_last_world else b'45'
    return insert(data, b'function MultiplayerMainScreen:OnUpdate(dt)', code + b'''
    if TheFrontEnd:GetActiveScreen() ~= self
            or not (self.offline or TheFrontEnd:GetIsOfflineMode() or not TheNet:IsOnlineMode())
            or self.partydeck_joined or TheNet:HasPendingConnection() then
        return
    end
    self.partydeck_wait = (self.partydeck_wait or 0) + dt
    local poll = self.partydeck_wait >= (self.partydeck_next_poll or 0)
    if poll then self.partydeck_next_poll = self.partydeck_wait + 1 end
    if self.partydeck_wait > 600 then
        TheNet:StopSearchingServers()
        self.partydeck_joined = true
        print("[PartyDeck] LAN search timed out")
        return
    end
''' + gate + b'''
    -- Read cached listings too: J1 can finish loading without another LAN broadcast.
    if self.partydeck_search and (TheNet:GetServerListingReadDirty() or poll) then
        for index, server in ipairs(TheNet:GetServerListings() or {}) do
            if server.offline and server.ip == "''' + host.encode('ascii') + b'''" and tonumber(server.port) ~= 10998 then
                if self.partydeck_port ~= server.port or not self.partydeck_first_seen then
                    self.partydeck_port = server.port
                    self.partydeck_first_seen = self.partydeck_wait
                end
                if self.partydeck_world_ready or self.partydeck_wait - self.partydeck_first_seen >= ''' + fallback_delay + b''' then
                    local selected = TheNet:GetServerListingFromActualIndex(index)
                    if selected and selected.ip == server.ip and selected.port == server.port then
                        self.partydeck_joined = true
                        if not self.partydeck_world_ready then
                            print("[PartyDeck] Joining via LAN readiness fallback")
                        end
                        JoinServer(selected)
                        return
                    end
                end
            end
        end
    end
    -- Only try the private Master endpoint after a positive signal from J1.
    -- Prefer JoinServer above so listed games retain password and mod prompts.
    if poll and self.partydeck_world_ready and self.partydeck_wait - self.partydeck_world_ready >= 4
            and not self.partydeck_direct then
        self.partydeck_direct = true
        if TheNet:StartClient("''' + host.encode('ascii') + b'''", 10999, 0, nil) then
            self.partydeck_joined = true
            DisableAllDLC()
            ShowConnectingToGamePopup()
            return
        end
        print("[PartyDeck] Direct join refused; continuing LAN search")
    end
    if not self.partydeck_search or self.partydeck_wait - self.partydeck_search > 5 then
        if self.partydeck_search then TheNet:StopSearchingServers() end
        self.partydeck_search = self.partydeck_wait
        TheNet:SearchLANServers(true)
    end
''')


def patch_startup(data, language, mute_music):
    code = b''
    if language != 'keep':
        code += b'\nProfile.GetLanguageID = function() return LANGUAGE.' + language.upper().encode('ascii') + b' end\n'
    if mute_music:
        code += b'''
local partydeck_get_volume = Profile.GetVolume
Profile.GetVolume = function(self)
    local ambience, effects = partydeck_get_volume(self)
    return ambience, effects, 0
end
'''
    return insert(data, b'LOC = require("languages/loc")', code)


def patch_hud(data, hud_scale):
    methods = ('GetHUDScale', 'GetProportionalHUDScale', 'GetCraftingMenuScale')
    for method in methods:
        if f'function FrontEnd:{method}()'.encode('ascii') not in data:
            raise ValueError('unrecognized DST HUD methods')
    names = ', '.join(f'"{method}"' for method in methods)
    return data + f'''

local function partydeck_scale_hud(method)
    local original = FrontEnd[method]
    FrontEnd[method] = function(self)
        return original(self) * ({hud_scale} / 100)
    end
end
for _, method in ipairs({{{names}}}) do
    partydeck_scale_hud(method)
end
'''.encode('ascii')


def patch_text(data, scale):
    call = b'self.inst.TextWidget:SetSize(sz)'
    if data.count(call) != 1:
        raise ValueError('unrecognized DST text widget')
    # Keep the logical size intact for widgets that read it back to shrink or
    # animate labels. Scaling the input would compound on those repeated calls.
    return data.replace(call, f'self.inst.TextWidget:SetSize(sz * ({scale} / 100))'.encode('ascii'))


def patch_player_status(data, scale):
    anchor = b'self.root:SetScaleMode(SCALEMODE_PROPORTIONAL)'
    if data.count(anchor) != 1:
        return data
    amount = f'{scale / 100:g}'
    return insert(data, anchor, f'\n        self.root:SetScale({amount}, {amount}, 1)'.encode('ascii'))


def patch_player_info(data, scale):
    # Inspecting your own character opens this popup, separate from the server
    # player list. Scale its contents while keeping its right-side anchor.
    anchor = b'self.root = self.anchor:AddChild(Widget("root"))'
    if data.count(anchor) != 1:
        return data
    amount = f'{scale / 100:g}'
    return insert(data, anchor, f'\n    self.root:SetScale({amount}, {amount}, 1)'.encode('ascii'))


def patch_camera(data, distance):
    # Adjust the initial follow distance after the cave defaults and before
    # game-mode overrides. Manual zoom and scripted camera moves stay native.
    if distance == 100:
        return data
    anchor = b'if self.gamemode_defaultfn then'
    if data.count(anchor) != 1 or b'function FollowCamera:SetDefault()' not in data:
        print('PartyDeck DST: unrecognized camera script, keeping native zoom.', flush=True)
        return data
    code = f'self.distancetarget = math.min(self.maxdist, self.distancetarget * {distance} / 100)\n    '
    return data.replace(anchor, code.encode('ascii') + anchor, 1)


def patch_host_slots(data, players):
    """Keep enough offline slots for the full PartyDeck session, including J1."""
    if players not in (2, 3, 4, 5, 6):
        return data
    # Apply before DST's own game mode cap, for both Create and Resume.
    assignments = list(re.finditer(rb'(?m)^[ \t]*(cluster_info\.settings\.GAMEPLAY\.max_players[ \t]*=)', data))
    if len(assignments) != 1:
        print('PartyDeck DST: unrecognized host script, keeping native slots.', flush=True)
        return data
    code = f'''if serverdata.online_mode == false then
            serverdata.max_players = math.max(tonumber(serverdata.max_players) or 1, {players})
        end
        '''.encode('ascii')
    pos = assignments[0].start(1)
    data = data[:pos] + code + data[pos:]
    # Reflect the minimum when opening an old one-player save. The host can
    # still select a larger capacity and DST keeps its normal privacy checks.
    tab = b'self.server_settings_tab:SetDataForSlot(self.save_slot)'
    if b'GetGameModeMaxPlayers(serverdata.game_mode)' in data:
        # Both loading the save and restoring a snapshot refresh this tab.
        data = data.replace(tab, tab + f'''
    local pd_tab = self.server_settings_tab
    if pd_tab:GetOnlineMode() == false and pd_tab.max_players and pd_tab.max_players.spinner then
        local slots = math.min({players}, GetGameModeMaxPlayers(pd_tab:GetGameMode()) or {players})
        if (tonumber(pd_tab:GetMaxPlayers()) or 1) < slots then pd_tab.max_players.spinner:SetSelected(slots) end
    end
'''.encode('ascii'))
    return data


def patch_bundle(source, destination, host=None, *, language='keep', mute_music=False,
                 fullscreen_size=None, hud_scale=100, text_scale=100, session_token=None, resume_token=None,
                 resume_last_world=False, vertical=False, vertical_camera_distance=100, players=1,
                 shared_screen=True, keyboard=False, horizontal_pair=False):
    if not shared_screen:
        hud_scale = text_scale = 100
        vertical = False
    keyboard_display = fullscreen_size if keyboard and shared_screen and horizontal_pair else None
    changes = {TITLE: lambda data: patch_title(data, mute_music, keyboard_display=keyboard_display)}
    if language != 'keep' or mute_music:
        changes[MAIN] = lambda data: patch_startup(data, language, mute_music)
    changes[MENU] = lambda data: patch_menu(data, host, fullscreen_size, bool(session_token), resume_token,
                                            resume_last_world=resume_last_world, vertical=vertical,
                                            shared_screen=shared_screen)
    if session_token and not host:
        changes[PLAYER_HUD] = lambda data: patch_host_ready(data, session_token)
    if hud_scale != 100:
        changes[FRONTEND] = lambda data: patch_hud(data, hud_scale)
    if text_scale != 100:
        changes[TEXT] = lambda data: patch_text(data, text_scale)
    with zipfile.ZipFile(source) as stock, zipfile.ZipFile(destination, 'w') as output:
        members = {}
        for name, patch in changes.items():
            candidates = [entry for entry in stock.infolist() if entry.filename in (name, 'scripts/' + name)]
            if len(candidates) != 1:
                raise ValueError('DST menu scripts not found')
            members[candidates[0].filename] = patch
        for entry in stock.infolist():
            data = stock.read(entry)
            if entry.filename in members:
                data = members[entry.filename](data)
            name = entry.filename.removeprefix('scripts/')
            if keyboard and name == INPUT:
                patched = patch_keyboard(data)
                if patched == data:
                    print(f'PartyDeck DST: unrecognized {name}, keeping original controls.', flush=True)
                data = patched
            if not host and name == SERVER_CREATION:
                data = patch_host_slots(data, players)
            if vertical and name == CAMERA:
                data = patch_camera(data, vertical_camera_distance)
            if vertical and fullscreen_size:
                if name.startswith('screens/redux/') and name.endswith('.lua'):
                    data = fit_menu_background(data)
                elif name == PLAYER_HUD:
                    anchor = b'function PlayerHud:OnUpdate(dt)'
                    if data.count(anchor) == 1:
                        data = insert(data, anchor, fit_display(fullscreen_size, vertical=True))
            if hud_scale != 100 and entry.filename in (PLAYER_STATUS, 'scripts/' + PLAYER_STATUS):
                data = patch_player_status(data, hud_scale)
            if hud_scale != 100 and entry.filename in (PLAYER_INFO, 'scripts/' + PLAYER_INFO):
                data = patch_player_info(data, hud_scale)
            output.writestr(entry, data)


def find_bundle(directory, prefix):
    for root in (directory, directory.parent):
        bundle = root / BUNDLE
        if bundle.is_relative_to(prefix) and bundle.resolve() == bundle and bundle.is_file():
            if any(root.glob('bin*/dontstarve_steam*.exe')):
                return bundle
    return None


def overlay(bundle, source):
    subprocess.run(['mount', '--bind', str(source), str(bundle)], check=True)


def mount_signal(bundle, player, token):
    """Expose just this session's read-only signal to the guest's data directory."""
    directory = readiness_dir(player, token)
    target = bundle.parents[1]/'partydeck-dst'
    if directory.is_symlink() or not directory.is_dir() or target.is_symlink():
        raise ValueError('invalid DST signal directory')
    target.mkdir(exist_ok=True)
    if target.samefile(directory):
        return ()
    if any(target.iterdir()):
        raise ValueError('DST signal directory already in use')
    overlay(target, directory)
    return (target,)


def vertical_pair():
    return (os.environ.get('PARTYDECK_SESSION_SPLIT') == 'vertical'
            and os.environ.get('PARTYDECK_SCREEN_PLAYERS') == '2')


def configure_goldberg(player, root):
    from partydeck_borderlands2 import decode, patch_ini, write_bytes
    from partydeck_l4d2 import ACCOUNT_MAX, STEAM64_BASE, player_id, valid_id, value
    from partydeck_profiles import atomic_write

    folders = [root, *(path.parent for path in root.glob('bin*/dontstarve_steam*.exe'))]
    targets = []
    seed = None
    for folder in dict.fromkeys(folders):
        settings = folder/'steam_settings'
        if not settings.is_dir() or settings.resolve() != settings:
            continue
        ini, legacy = settings/'configs.user.ini', settings/'force_steamid.txt'
        appid = settings/'steam_appid.txt'
        if any(path.is_symlink() for path in (ini, legacy, appid)):
            continue
        if appid.is_file() and appid.read_text(encoding='utf-8-sig').strip() != '322330':
            continue
        if not (ini.is_file() or legacy.is_file() or appid.is_file()
                or (settings/'configs.main.ini').is_file() or (settings/'force_account_name.txt').is_file()):
            continue
        data, encoding = decode(ini.read_bytes() if ini.is_file() else b'')
        configured = value(data, 'user::general', 'account_steamid')
        if not valid_id(configured) and legacy.is_file():
            configured = legacy.read_text(encoding='utf-8-sig').strip()
        if seed is None and valid_id(configured):
            seed = configured
        targets.append((ini, legacy, data, encoding))
    if not targets:
        print('PartyDeck DST: no local Goldberg settings detected.', flush=True)
        return
    index = int(player.name.removeprefix('j')) - 1
    identity = player/'dst-goldberg-steamid'
    if identity.is_symlink():
        raise ValueError('redirected Goldberg identity')
    if identity.is_file():
        steamid = identity.read_text().strip()
        if not valid_id(steamid):
            raise ValueError('invalid saved Goldberg Steam ID')
    else:
        if seed is None:
            digest = hashlib.sha256(os.fsencode(player.parent)).digest()
            seed = str(STEAM64_BASE + int.from_bytes(digest[:8], 'big') % ACCOUNT_MAX + 1)
        steamid = player_id(seed, index)
        atomic_write(identity, steamid + '\n')
    for ini, legacy, before, encoding in targets:
        after = patch_ini(before, {'user::general': {'account_steamid': steamid}}).encode(encoding)
        if not ini.is_file() or ini.read_bytes() != after:
            # Atomic replacement within the player's writable game overlay.
            write_bytes(ini, after)
        if not legacy.is_file() or legacy.read_text(encoding='utf-8-sig').strip() != steamid:
            atomic_write(legacy, steamid + '\n')


def prepare(player, directory, prefix, settings):
    source = player/'dst-scripts.zip'
    source.unlink(missing_ok=True)
    bundle = find_bundle(directory, prefix)
    if bundle is None:
        print('PartyDeck DST: private script bundle not found; manual LAN available.', flush=True)
        return
    # The direct UMU alias may be outside compatdata. Track both the
    # script archive and the guest's ready signal from the native game root.
    from partydeck_umu import remember_game_mounts
    root = bundle.parents[2]
    with remember_game_mounts(root, player, 'dontstarve_steam.exe'):
        prepare_bundle(player, bundle, source, settings)


def prepare_bundle(player, bundle, source, settings):
    try:
        configure_goldberg(player, bundle.parents[2])
    except (OSError, ValueError) as error:
        print(f'PartyDeck DST {player.name.upper()}: Goldberg identity unavailable: {error}', flush=True)
    fd, tmp = tempfile.mkstemp(dir=player, prefix='.dst-')
    os.close(fd)
    temp = Path(tmp)
    try:
        vertical = vertical_pair()
        keyboard = os.environ.get(KEYBOARD_SEAT) == '1'
        private_size = private_display(settings)
        size = private_size or tile_size()
        if keyboard:
            print(f'PartyDeck DST {player.name.upper()}: keyboard/mouse, target {size[0]}x{size[1]}', flush=True)
        token = os.environ.get('PARTYDECK_SESSION_TOKEN')
        is_host = player.name == 'j1'
        if not is_host:
            try:
                mount_signal(bundle, player, token)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(f'PartyDeck DST: guest signal unavailable: {error}', flush=True)
                token = None
        patch_bundle(bundle, temp, None if is_host else '192.168.247.11',
                     language=settings['language'], vertical=vertical, shared_screen=not fullscreen_lan(),
                     keyboard=keyboard, horizontal_pair=bool(private_size and not vertical),
                     players=int(os.environ.get('PARTYDECK_SESSION_PLAYERS', '1')),
                     vertical_camera_distance=settings['vertical_camera_distance'],
                     mute_music=settings['music_j1_only'] and player.name != 'j1',
                     fullscreen_size=size if settings['fullscreen'] and all(0 < n <= 16384 for n in size) else None,
                     hud_scale=settings['hud_scale'],
                     text_scale=settings['text_scale'], session_token=token,
                     resume_token=token if is_host and settings['resume_last_world'] else None,
                     resume_last_world=settings['resume_last_world'])
        temp.replace(source)
        overlay(bundle, source)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        source.unlink(missing_ok=True)
        print(f'PartyDeck DST: {error}; manual LAN available.', flush=True)
    finally:
        temp.unlink(missing_ok=True)


def prepare_umu(player):
    prefix = Path(os.environ.get('WINEPREFIX', ''))
    if prefix.parent != Path('/userdata/system/umu/compatdata'):
        return ()
    source = player/'dst-scripts.zip'
    if not source.is_file() or source.is_symlink():
        return ()
    bundle = find_bundle(Path.cwd(), (prefix/'pfx'/'drive_c').resolve())
    if bundle is None or any(char in str(bundle) for char in ':\n\r'):
        return ()
    mounted = ()
    if not source.samefile(bundle):
        try:
            overlay(bundle, source)
            mounted = (bundle,)
        except subprocess.SubprocessError as error:
            print(f'PartyDeck DST: UMU script mount failed: {error}', flush=True)
            return ()
    from partydeck_umu import pressure_vessel_environment
    paths = [bundle]
    if player.name != 'j1':
        try:
            mounted += mount_signal(bundle, player, os.environ.get('PARTYDECK_SESSION_TOKEN'))
            paths.append(bundle.parents[1]/'partydeck-dst')
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f'PartyDeck DST: UMU guest signal unavailable: {error}', flush=True)
    env = pressure_vessel_environment(paths, writable=False)
    os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'] = env['PRESSURE_VESSEL_FILESYSTEMS_RO']
    return mounted


def install_hook(base, player, rom):
    from partydeck_anchor import instrument_native
    from partydeck_profiles import atomic_write, read_profile

    binary = Path(shutil.which('batocera-wine') or '/usr/bin/batocera-wine').resolve()
    launcher = player/'batocera-wine-dst'
    settings = read_profile(base, rom)['dst']
    hook = [sys.executable, str(base/'partydeck_dst.py'), str(player), json.dumps(settings)]
    try:
        native = private_display(settings) is not None
        atomic_write(launcher, instrument_native(binary.read_text(), hook, prefix_argument=True,
                                                 native_display=native), 0o755)
        subprocess.run(['bash', '-n', str(launcher)], check=True)
        overlay(binary, launcher)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f'PartyDeck DST: {error}; manual LAN available.', flush=True)


if __name__ == '__main__':
    player, settings, directory, prefix = sys.argv[1:]
    player = Path(player)
    if os.environ.get('PARTYDECK_PRIVATE_PLAYER') != str(player):
        raise SystemExit('PartyDeck DST: player namespace required')
    prepare(player, Path(directory).resolve(), Path(prefix).resolve(), validate(json.loads(settings)))
