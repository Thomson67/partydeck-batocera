"""Companion loaded by Willow SDK in the private game overlay, never solo."""
from pathlib import Path
from ipaddress import IPv4Address
import json
import math
import os
import re
import time
from uuid import uuid4

TRAVEL_ABSOLUTE = 0
NET_STANDALONE, NET_LISTEN_SERVER, NET_CLIENT = 0, 2, 3
GOTY = 'borderlands-goty'
SERVER_BROWSER = 'WillowGame.LANServerBrowserGFxMovie:'
FRONTEND = 'WillowGame.FrontendGFxMovie:'
RESULT_FIELDS = ('Name','Game','GameSettings','SearchResult','GameSearchResult','OwningPlayerName',
                 'ServerName','HostName','ServerIndex','ResultIndex','SearchResultIndex','PingInMs')
NATIVE_LAN_CALLS = (
    FRONTEND+'ShowLanBrowser',
    SERVER_BROWSER+'extLANServerBrowserOnLoad',
    'WillowGame.LANServerBrowserGFxMovie:FindGames',
    'IpDrv.OnlineGameInterfaceImpl:FindOnlineGames',
    'WillowGame.LANServerBrowserGFxMovie:OnFindGamesComplete',
    SERVER_BROWSER+'PopulateSearchResults',
    SERVER_BROWSER+'HandleServerBrowserItemClick',
    'WillowGame.LANServerBrowserGFxMovie:JoinMatchmakingSession',
    'IpDrv.OnlineGameInterfaceImpl:JoinOnlineGame',
    'WillowGame.LANServerBrowserGFxMovie:OnJoinMatchComplete',
    'OnlineSubsystemSteamworks.OnlineGameInterfaceSteamworks:GetResolvedConnectString',
    'Engine.PlayerController:ClientTravel',
)


def describe_params(params, depth=1):
    """Read reflected values without interpreting native session pointers."""
    fields={}
    for prop in params._type._properties():
        name=str(prop.Name)
        if name.casefold() in {'platformdata','returnvalue'}:continue
        try:
            value=getattr(params,name)
            if isinstance(value,str):
                fields[name]=value.split('?',1)[0][:120]
            elif value is None or isinstance(value,(bool,int,float)):
                fields[name]=value
            elif depth and hasattr(value,'_type'):
                fields[name]=describe_params(value,depth-1)
            else:
                fields[name]=type(value).__name__
        except Exception as error:
            fields[name]=type(error).__name__
    return fields


def describe_search_result(result, depth=2):
    if result is None or isinstance(result,(bool,int,float)):return result
    if isinstance(result,str):return result[:120]
    if not depth:return type(result).__name__
    fields={}
    for field in RESULT_FIELDS:
        try:value=getattr(result,field)
        except AttributeError:continue
        fields[field]=describe_search_result(value,depth-1)
    return fields or dict(type=type(result).__name__, fields=[
        key for key in dir(result) if not key.startswith('_')][:40])


def native_argument_hooks(register, post, record, pre=None, on_results=None):
    hooks=[]
    for name in NATIVE_LAN_CALLS:
        def capture(obj,args,ret,func,*,name=name):
            try:
                data=dict(call=name,params=describe_params(args),
                          result=ret if isinstance(ret,(bool,int,float)) else None)
                if name in (SERVER_BROWSER+'OnFindGamesComplete',
                            SERVER_BROWSER+'HandleServerBrowserItemClick'):
                    data['browser_members']=[field for field in dir(obj) if
                        re.search(r'find|search|server|selected|results|session',field,re.I)][:50]
                    results=obj.SortedResults
                    data['result_count']=len(results)
                    data['results']=[describe_search_result(results[index])
                                     for index in range(min(len(results),8))]
                record(data)
                if on_results is not None and name==SERVER_BROWSER+'OnFindGamesComplete' and args.bWasSuccessful:
                    on_results(obj)
            except Exception as error:
                record(dict(call=name,error=type(error).__name__))
        timing=pre if pre is not None and name==SERVER_BROWSER+'HandleServerBrowserItemClick' else post
        hooks.append(register(name,timing)(capture))
    return hooks


class NativeJoin:
    """Select a uniquely matching row in the game's own LAN browser once."""
    def __init__(self, config, host_name, wrap, log):
        self.config=config
        self.host_name=host_name.casefold()
        self.wrap=wrap
        self.log=log
        self.attempted=False

    def select(self, browser):
        if self.attempted or not self.host_name or browser.bSearchingForGames:return
        if not ready_host(self.config):return
        matches=[index for index,result in enumerate(browser.SortedResults)
                 if str(result.Name).strip().casefold()==self.host_name]
        if len(matches)!=1:return
        index=matches[0]
        if index==browser.IncompatibleGameVersionsServerIndex:return
        click=browser.HandleServerBrowserItemClick
        # Use the SDK's initialized argument struct for the UI platform fields.
        # No native search result or session pointer is constructed by PartyDeck.
        args=self.wrap(click.func,ServerIndex=index)
        self.attempted=True
        self.log(f'Native LAN: selecting row {index} for {self.host_name}.')
        click(args)


class NativeTrace:
    """Record one explicitly requested pass through the native LAN menus."""
    def __init__(self, trigger, toggle, log, now=time.monotonic):
        self.trigger=trigger
        self.toggle=toggle
        self.log=log
        self.now=now
        self.deadline=None
        self.done=False

    def tick(self):
        if self.done:return
        if self.deadline is None:
            if not self.trigger.exists():return
            self.trigger.unlink()
            self.toggle(True)
            self.deadline=self.now()+15
            self.log('Native LAN trace started (15 seconds).')
        elif self.now()>=self.deadline:
            self.toggle(False)
            self.done=True
            self.log('Native LAN trace finished.')


def ready_host(config):
    try:ready=json.loads(Path(config['host_marker']).read_text())
    except (KeyError,OSError,ValueError):return None
    if (isinstance(ready,dict) and ready.get('token')==config['token']
            and ready.get('ready') is True and ready.get('port')==config['port']):
        return ready
    return None


def join_endpoint(config):
    ready = ready_host(config)
    if ready is None:
        return None
    try:
        address = IPv4Address(ready.get('address'))
    except (ValueError, TypeError):
        return None
    if address.is_unspecified or address.is_multicast or address.is_loopback:
        return None
    if config.get('kind') == GOTY and str(address) != config.get('host_address'):
        return None
    return str(address), ready.get('campaign')


class LanFrontend:
    def __init__(self, config, log, now=time.monotonic, *, weak):
        self.config=config
        self.log=log
        self.now=now
        self.weak=weak
        self.frontend=None
        self.menu_world=None
        self.requested=False
        self.browser_opened=False
        self.next_check=0
        self.reported_missing_menu=False

    def menu_started(self, frontend):
        self.frontend=frontend
        self.reported_missing_menu=False
        # Defer until the game's front-end Start call has returned.
        self.next_check=self.now()+0.5
        if not self.requested:
            self.log('Main menu Start detected; LAN request queued.')

    def tick(self, pc, can_join):
        if self.frontend is None or pc is None or self.browser_opened:return
        now=self.now()
        if now<self.next_check:return
        self.next_check=now+1
        menu=self.frontend()
        if menu is None:
            if not self.reported_missing_menu:
                self.reported_missing_menu=True
                self.log('Main menu object is no longer available.')
            return
        world=pc.WorldInfo
        if world is None:return
        if not self.requested:
            # Run after the front-end is initialized, outside its Start hook.
            self.menu_world=self.weak(world)
            self.requested=True
            self.log(f'Requesting LAN from the main menu (NetMode={int(world.NetMode)}).')
            pc.AttemptNetworkTransition(1,2,True)
            self.log('Native LAN mode requested from the main menu.')
            return
        # A LAN front-end can already have a local listen lobby. Match the
        # world seen at menu initialization instead of requiring standalone.
        if not can_join or self.menu_world()!=world or not ready_host(self.config):return
        self.browser_opened=True
        self.log(f'Host UDP endpoint verified; opening the native LAN browser (NetMode={int(world.NetMode)}).')
        menu.ShowLanBrowser()


def goty_can_move(pc):
    return not (getattr(pc, 'bCinematicMode', False) or getattr(pc, 'bIgnoreMoveInput', False))


class GotyGuestMenu:
    """Follow the guest's foreground menus once. Never confirm a save or a dialog."""

    def __init__(self, log):
        self.log = log
        self.requested = set()
        self.done = False
        self.opening_picker = False
        self.choice_confirmed = False
        self.started = False

    def selected(self):
        if self.started or self.choice_confirmed or not self.done or self.opening_picker:
            return
        self.choice_confirmed = True

    def tick(self, pc):
        if self.started or (self.done and not self.choice_confirmed):
            return
        manager = getattr(pc, 'GFxUIManager', None)
        movie = manager.GetPlayingMovie() if manager is not None else None
        if movie is None:
            return
        screen = str(movie.Class.Name)
        if self.choice_confirmed:
            if screen == 'WillowGFxMenuLobby2' and not getattr(pc.WorldInfo, 'NextURL', ''):
                stack = getattr(movie, 'ScreenStack', ())
                if stack and 'SelectChar' in str(stack[-1].Class.Name):
                    return
                self.started = True
                self.log('Guest confirmed a character; starting the offline campaign.')
                movie.DoStartGame()
            return
        if screen in ('WillowGFxLobbyLoadCharacter', 'WillowGFxLobbySinglePlayer',
                      'WillowGFxMenuScreenSelectChar', 'WillowGFxMenuScreenFrameSelectChar',
                      'CharacterSelectionGFxMovie'):
            self.done = True
            return
        if screen in self.requested:
            return
        if screen == 'WillowGFxMoviePressStart':
            action = movie.extContinue
        elif screen == 'WillowGFxMenuFrontend':
            action = movie.OpenSP
        elif screen == 'WillowGFxMenuLobby2':
            # Only open a selection screen. The player's usual lobby controls
            # remain available on builds with a different menu callback.
            self.done = True
            action = getattr(movie, 'extChangeCharacter', None)
            if action is None:
                self.log('Offline lobby ready; choose Select Character with the controller.')
                return
            self.opening_picker = True
            try:
                # The lobby UI passes the local player, even for the fourth
                # PartyDeck process. Read the Select Character item from
                # the active page when the game's UI exposes its item list.
                stack = getattr(movie, 'ScreenStack', ())
                items = getattr(stack[-1], 'Items', ()) if stack else ()
                tag = next((str(item.Tag) for item in items if
                            str(item.Tag).casefold() == 'selchar' or
                            'willowmenu.lobby.selchar' in str(getattr(item, 'CaptionMarkup', '')).casefold()),
                           'SelChar')
                action(PlayerID=pc.Player.ControllerId, MenuTag=tag)
            except TypeError as error:
                self.log(f'Use Select Character on the controller: {error}')
            finally:
                self.opening_picker = False
            return
        else:
            return
        self.requested.add(screen)
        try:
            action()
        except TypeError as error:
            self.log(f'Use the controller to continue from {screen}: {error}')


def goty_save_manager():
    from unrealsdk import find_class
    globals_ = find_class('WillowGlobals').ClassDefaultObject.GetWillowGlobals()
    return globals_.GetWillowSaveGameManager()


def goty_character_key(profile):
    if profile is None or profile.SaveGameId < 0 or profile.PlayerClassDefinition is None:
        return None
    return (int(profile.SaveGameId), str(profile.PlayerClassDefinition.Name))


class GotyGuestProfile:
    """Complete the offline guest's normal lobby-ready sequence after direct travel."""

    def __init__(self, log):
        self.log = log
        self.selected = None
        self.next_check = 0
        self.ready_sent = False
        self.cache_status = None
        self.loaded = None
        self.loaded_key = None
        self.cache_attempt = None

    def profile_loaded(self, profile):
        from unrealsdk.unreal import WeakPointer
        self.loaded = WeakPointer(profile) if profile is not None else None
        self.loaded_key = goty_character_key(profile)
        self.cache_attempt = None

    def wait(self, message):
        if message != self.cache_status:
            self.log(message)
            self.cache_status = message
        return False

    def matching_cache(self, pc, expected, profile, phase):
        # GetCachedProfile is the controller's own lookup. It uses LocalPlayer.UserId,
        # which need not be the same as the input device's ControllerId.
        cached = pc.GetCachedProfile()
        if goty_character_key(cached) is None and profile is not None and goty_character_key(profile) == expected:
            attempt = (phase, expected)
            if self.cache_attempt != attempt:
                self.cache_attempt = attempt
                goty_save_manager().SetCachedPlayerProfile(UserId=pc.Player.UserId, Profile=profile)
                cached = pc.GetCachedProfile()
        return cached

    def before_travel(self, pc):
        try:
            profile = self.loaded() if self.loaded is not None else None
            if profile is not None:
                # A new character may receive a save id after LoadPlayerProfile.
                self.loaded_key = goty_character_key(profile)
            expected = self.loaded_key
            character_class = str(pc.PlayerClass.Name)
            if expected is None:
                # Without a loaded profile, match the active slot as well as the class.
                slot = re.fullmatch(r'Save([0-9]+)\.sav', str(pc.SaveGameName), re.I)
                if slot:
                    expected = (int(slot[1]), character_class)
            if expected is None or expected[1] != character_class:
                return False
            cached = goty_character_key(self.matching_cache(pc, expected, profile, 'before travel'))
            if cached != expected:
                return False
        except Exception as error:
            return self.wait(f'Waiting in the local campaign; profile cache: {error}')
        self.selected = cached
        self.ready_sent = False
        self.cache_status = None
        return True

    def can_resume(self, pc):
        if self.selected is None or self.loaded_key not in (None, self.selected):
            return False
        try:
            profile = self.loaded() if self.loaded is not None else None
            cached = self.matching_cache(pc, self.selected, profile, 'rejoin')
            return goty_character_key(cached) == self.selected
        except Exception as error:
            return self.wait(f'Could not restore the guest in the front end: {error}')

    def waiting_in_client(self, pc, world, now):
        if (self.ready_sent or now < self.next_check or self.selected is None or
                pc.PlayerReplicationInfo is None or getattr(pc.PlayerReplicationInfo, 'bOnlySpectator', False)
                or getattr(world, 'bIsMenuLevel', False) or getattr(world, 'NextURL', '')
                or getattr(pc, 'bCinematicMode', False)):
            return
        self.next_check = now + 5
        if pc.Pawn is not None:
            from unrealsdk import find_class
            if pc.Pawn.Class._inherits(find_class('WillowPlayerPawn')):
                return
        if pc.PlayerClass is not None:
            return
        profile = self.loaded() if self.loaded is not None else None
        cached = self.matching_cache(pc, self.selected, profile, 'after travel')
        key = goty_character_key(cached)
        if key != self.selected:
            return
        # The offline lobby's ProfileLoad publishes the PRI. A direct open skips
        # WillowGFxMenuLobby2.PromptReady_Ok, which separately requests the class.
        pc.ClientPublishCachedProfileToPRI()
        if self.ready_sent or pc.PlayerClass is not None:
            return
        pc.bLoadedClientCharacter = True
        pc.ServerSwitchPlayerClass(cached.PlayerClassDefinition)
        self.ready_sent = True
        pc.SetLobbyShown(True)
        self.log(f'Guest ready: requested {key[1]} from the host for save {key[0]}.')


def goty_guest_ready(pc, world, client_mode):
    if getattr(world, 'bIsMenuLevel', False) or getattr(world, 'NextURL', '') or pc.Pawn is None:
        return False
    from unrealsdk import find_class
    if not pc.Pawn.Class._inherits(find_class('WillowPlayerPawn')):
        return False
    player = pc.PlayerReplicationInfo
    if player is None or getattr(player, 'bOnlySpectator', False) or pc.PlayerClass is None:
        return False
    if not client_mode and not pc.SaveGameName:
        return False
    return (not pc.IsPaused() and not getattr(pc, 'bStatusMenuOpen', False)
            and not getattr(player, 'bGFxMenuOpen', False) and goty_can_move(pc))


class Session:
    def __init__(self, config, now=time.monotonic, log=lambda message: None):
        self.config=config
        self.now=now
        self.log=log
        self.next_tick=0
        self.attempts=0
        self.joined=False
        self.client_mode=False
        self.next_character_check=0
        self.guest_menu = GotyGuestMenu(log) if (config.get('kind') == GOTY and
            config.get('automatic') and config['index']+1 != config['host_player']) else None
        self.guest_profile = GotyGuestProfile(log) if self.guest_menu is not None else None
        self.deadline=None
        self.expired=False
        self.campaign=None
        self.leaving_for=None
        self.resume_from_menu=False

    def new_campaign(self, campaign):
        if self.campaign is not None and (self.attempts or self.joined):
            self.joined = False
            self.attempts = 0
            self.deadline = None
            self.expired = False
            self.next_tick = 0
            self.guest_menu = GotyGuestMenu(self.log)
            self.guest_profile.cache_attempt = None
            self.guest_profile.ready_sent = False
            self.guest_profile.cache_status = None
            self.resume_from_menu = self.guest_profile.selected is not None
            self.log('New host campaign detected; automatic join rearmed.')
        self.campaign = campaign
        self.leaving_for = None

    def tick(self, pc, world):
        c=self.config
        if not c.get('automatic') or pc is None or world is None:return
        if c['index']+1==c['host_player']:return
        goty = c.get('kind') == GOTY
        # Check travel progress even during the retry delay.
        client_mode=int(world.NetMode)==NET_CLIENT
        if client_mode!=self.client_mode:
            self.log('Entered client mode.' if client_mode else 'Left client mode.')
            self.client_mode=client_mode
            self.next_character_check=0
            if client_mode and self.guest_profile is not None:
                self.guest_profile.next_check = self.now() + 8
        if self.joined and not goty:return
        now=self.now()
        endpoint = None
        resume = False
        if goty:
            if now<self.next_character_check:return
            self.next_character_check = now + (3 if client_mode and self.joined else 1)
            endpoint = join_endpoint(c)
            if client_mode:
                # The host can restart before this client has timed out of the
                # old world. Finish its disconnect before trying another open.
                if endpoint and self.campaign and endpoint[1] and endpoint[1] != self.campaign:
                    if self.leaving_for != endpoint[1] and not getattr(world, 'NextURL', ''):
                        self.leaving_for = endpoint[1]
                        self.log('Host restarted; leaving the previous connection.')
                        pc.ConsoleCommand('disconnect', False)
                    return
                if self.joined:return
            else:
                if endpoint and endpoint[1] != self.campaign:
                    self.new_campaign(endpoint[1])
                if self.joined or getattr(world, 'NextURL', ''):return
                if (self.resume_from_menu and endpoint and getattr(world, 'bIsMenuLevel', False)
                        and not self.guest_menu.requested and not self.guest_menu.done
                        and now >= self.next_tick):
                    resume = self.guest_profile.can_resume(pc)
            if not resume and not goty_guest_ready(pc, world, client_mode):
                if client_mode and self.attempts:
                    self.guest_profile.waiting_in_client(pc, world, now)
                elif not client_mode and not self.attempts and (
                        getattr(world, 'bIsMenuLevel', False) or pc.Pawn is None):
                    self.guest_menu.tick(pc)
                return
            if not resume:
                self.guest_menu.done = True
        if client_mode:
            self.joined=True
            if goty:
                self.log('Guest has a pawn on the map and movement is enabled.')
            return
        if now<self.next_tick:return
        self.next_tick=now+1
        if not goty:
            endpoint = join_endpoint(c)
        if endpoint is None:return
        host_address, _ = endpoint
        if goty and int(world.NetMode) not in (NET_STANDALONE, NET_LISTEN_SERVER):return
        if (self.deadline is not None and now>=self.deadline) or self.attempts>=6:
            if not self.expired:
                self.log('Automatic join attempts ended without entering client mode.')
                self.expired=True
            return
        if goty and not resume and not self.guest_profile.before_travel(pc):
            return
        if self.deadline is None:
            self.deadline=now+120
            self.log(f'Host UDP endpoint verified: {host_address}:{c["port"]}.')
        self.next_tick=now+20
        self.attempts+=1
        address=f'{host_address}:{c["port"]}'
        if goty:
            command = f'open {address}'
            slot, character = self.guest_profile.selected
            self.log(f'Automatic join attempt {self.attempts} with Save{slot:04d}.sav '
                     f'({character}): {command}.')
            pc.ConsoleCommand(command, False)
            return
        self.log(f'Automatic join attempt {self.attempts}: ClientTravel {address}.')
        # Invoke the local player's network travel directly from the menu.
        pc.ClientTravel(address,TRAVEL_ABSOLUTE,False)


class GotyHost:
    """Keep the native save selection and make its loaded map a listen server."""
    PLAYABLE_DELAY = 5

    def __init__(self, marker, log, now=time.monotonic):
        self.marker = marker
        self.log = log
        self.now = now
        self.next_tick = 0
        self.travel_requested = False
        self.listening = False
        self.campaign = None
        self.playable_map = None
        self.playable_since = 0

    def tick(self, pc, world):
        if getattr(world, 'bIsMenuLevel', False):
            if self.listening:
                self.marker.unlink(missing_ok=True)
            self.listening = False
            self.campaign = None
            self.travel_requested = False
            self.playable_map = None
            return
        now = self.now()
        if now < self.next_tick:
            return
        self.next_tick = now + 1
        playing = pc.Pawn is not None and world.Game is not None
        # A new character is possessed before the bus sequence gives control
        # back to the player. Reloading the map then can interrupt that sequence.
        controllable = playing and goty_can_move(pc)
        mode = int(world.NetMode)
        pending_travel = bool(getattr(world, 'NextURL', ''))
        listening = (playing and mode == NET_LISTEN_SERVER and not pending_travel
                     and (self.listening or controllable))
        if listening != self.listening:
            if listening:
                if self.campaign is None:
                    self.campaign = uuid4().hex
                # The native watcher can miss a short menu visit between two polls.
                pending = self.marker.with_suffix('.tmp')
                pending.write_text(self.campaign, encoding='ascii')
                pending.replace(self.marker)
                self.log('Campaign is listening; keeping the host on the current map.')
            else:
                self.marker.unlink(missing_ok=True)
            self.listening = listening
        # An existing listen server already hosts the campaign. Calling
        # ServerTravel there starts a second transition for its local player.
        if not controllable or mode != NET_STANDALONE or pending_travel or self.travel_requested:
            self.playable_map = None
            return
        map_name = str(world.GetMapName(False))
        if not re.fullmatch(r'[A-Za-z0-9_-]+', map_name):
            self.playable_map = None
            return
        if map_name != self.playable_map:
            self.playable_map = map_name
            self.playable_since = now
            return
        if now - self.playable_since < self.PLAYABLE_DELAY:
            return
        self.travel_requested = True
        url = f'{map_name}?listen?bIsLanMatch=1'
        self.log(f'Opening the selected campaign in LAN: {url}.')
        # Relative travel retains the native campaign URL options.
        world.ServerTravel(url, False)


class GotyPortraitVideo:
    """Apply the split tile after the game's profile has initialized its display."""
    def __init__(self, size, preference, log, now=time.monotonic, *, horizontal=False, native_portrait=False):
        self.horizontal = horizontal
        self.label = "Horizontal" if horizontal else "Portrait"
        self.size = tuple(size)
        self.default_mode = 2 if native_portrait else 0  # Enhanced: borderless / fullscreen
        # The old portrait file also contains fullscreen written automatically
        # by earlier builds. Keep explicit choices for the native viewport separately.
        self.preference = (preference.with_name('borderlands-goty-native-portrait-window-mode')
                           if native_portrait else preference)
        try:
            stored = self.preference.read_text(encoding='ascii').strip()
        except (OSError, UnicodeError):
            stored = ''
        self.mode = int(stored) if stored in ('0', '1', '2') else self.default_mode
        self.layout_file = preference.with_name('borderlands-goty-last-split')
        try:
            last_layout = self.layout_file.read_text(encoding='ascii').strip()
        except (OSError, UnicodeError):
            last_layout = ''
        self.layout_changed = last_layout != self.label
        if not horizontal and not native_portrait and self.layout_changed:
            self.mode = 0
        self.log = log
        self.now = now
        self.started = False
        self.command = None
        self.check_at = None
        self.request_at = None

    def start(self, menu, *, accepted=False):
        pc = menu.wpOwner
        if pc is None or not pc.IsLocalPlayerController() or (self.started and not accepted):
            return
        selected = {}
        if accepted:
            # Yes calls Accept_SystemSettingsChanges; its body clears both delta indices.
            selected = {str(option.Name): delta.NewValue
                        for option, delta in zip(menu.SystemOptions, menu.SystemOptionDeltas)
                        if delta.NewValue >= 0 and delta.NewValue != delta.OldValue}
            if 'Resolution' not in selected and 'Fullscreen' not in selected:
                return
            mode = selected.get('Fullscreen')
            if mode in (0, 1, 2):
                self.mode = mode
                pending = self.preference.with_suffix('.tmp')
                try:
                    pending.write_text(str(mode), encoding='ascii')
                    pending.replace(self.preference)
                except OSError as error:
                    self.log(f'Could not remember the confirmed window mode: {error}')
                if pc.ProfileSettings is not None:
                    pc.ProfileSettings.SetProfileSettingValueIdByName('SetWindowMode', mode)
        else:
            menu.InitSystemOptions()
        if not len(menu.SupportedResolutions):
            menu.InitResolutionOptions()
        current = {str(option.Name): option.CurrValue for option in menu.SystemOptions}
        # Prefer the exact refresh rate selected in Video when several entries match.
        preferred = selected.get('Resolution', current.get('Resolution'))
        modes = menu.SupportedResolutions
        indices = list(range(len(modes)))
        if preferred in indices:
            indices.remove(preferred)
            indices.insert(0, preferred)
        for idx in indices:
            entry = modes[idx]
            if (entry.Width, entry.Height) == self.size:
                rate = entry.RefreshRate
                if rate.Numerator > 0 and rate.Denominator > 0:
                    break
        else:
            self.log(f'Game video menu has no usable display mode for {self.size}.')
            rate = None
        if not self.started and self.layout_changed:
            try:
                if not self.horizontal:
                    pending_mode = self.preference.with_suffix('.tmp')
                    pending_mode.write_text(str(self.mode), encoding='ascii')
                    pending_mode.replace(self.preference)
                pending = self.layout_file.with_suffix('.tmp')
                pending.write_text(self.label, encoding='ascii')
                pending.replace(self.layout_file)
            except OSError as error:
                self.log(f'Could not remember the split layout: {error}')
        self.started = True
        w, h = self.size
        self.command = f'SetRes {w}x{h}'
        if rate is not None:
            self.command += f'@{rate.Numerator}/{rate.Denominator}'
        pc.SetWindowMode(self.mode)
        # Borderlands resizes its window when applying the mode. Issue the game's
        # refresh-qualified SetRes on a later tick, after that resize.
        self.request_at = self.now() + 0.5
        self.check_at = None

    def tick(self, pc, viewport_size):
        now = self.now()
        if self.request_at is not None and now >= self.request_at:
            self.request_at = None
            pc.ConsoleCommand(self.command, False)
            if not self.horizontal and self.mode != self.default_mode:
                self.check_at = now + 2
        elif self.check_at is not None and now >= self.check_at:
            self.check_at = None
            actual = viewport_size(pc)
            if actual != self.size and min(actual) > 0:
                # Give the tile size priority if the selected mode was refused.
                # Retain the player's preference for the next launch.
                self.mode = self.default_mode
                pc.SetWindowMode(self.mode)
                self.request_at = now + 0.5


class GuestHudLayout:
    """Refresh the local gameplay HUD once its network pawn and movie are ready."""
    def __init__(self, now=time.monotonic):
        self.now = now
        self.check_at = 0
        self.movie = None

    def tick(self, pc):
        if int(pc.WorldInfo.NetMode) != NET_CLIENT:
            self.movie = None
            self.check_at = 0
            return
        now = self.now()
        if now < self.check_at:
            return
        self.check_at = now + 1
        if pc.Pawn is None or pc.myHUD is None:
            self.movie = None
            return
        movie = pc.myHUD.GetHUDMovie()
        if movie is not None and movie != self.movie:
            # Same refresh as Options_SetHUDLayoutDirty in the game's pause menu.
            movie.UpdateMainFrame(True)
            self.movie = movie


def weapon_view_offset(pc, offset, original_angle, *, percent=0):
    # The foreground projection also draws the inventory. Keep it native there,
    # and while the weapon aligns its sight with the camera.
    if (not pc.IsLocalPlayerController() or pc.Pawn is None or pc.bCinematicMode
            or pc.bUIPlaneFOV or pc.IsZoomed() or getattr(pc, 'bBehindView', False)
            or getattr(pc.Pawn, 'Weapon', None) is None or pc.ViewTarget not in (None, pc, pc.Pawn)):
        return None
    angle = original_angle()
    if isinstance(angle, (float, int)) and 0 < angle < 150:
        return min(150.0, angle + angle * percent / 100 + offset)
    return angle


def sync_bl2_resolution_list(settings, target, viewport, make_struct):
    """Keep the native mode records and their spinner labels at the same indices."""
    modes = settings.SupportedResolutions
    if not len(settings.SystemOptions):
        return
    option = settings.SystemOptions[0]
    if str(option.Name).casefold() != 'resolution' or len(option.ValueStrings) != len(modes):
        return
    width, height = target
    index = next((i for i, mode in enumerate(modes)
                  if (mode.Width, mode.Height) == (width, height)), None)
    if index is None:
        index = len(modes)
        mode = make_struct('WillowGame.WillowSystemSettings:Resolution', Width=width, Height=height)
        modes.append(mode)
        try:
            option.ValueStrings.append(f'{width}x{height}')
        except Exception:
            modes.pop()
            raise
    option.ValueCount = len(modes)
    if viewport == (width, height) and settings.QueuedResolution < 0:
        option.CurrValue = index


def align_bl2_mission_tracker(definition):
    # BL2 scales the position as well as the size about each element's anchor.
    # One shared anchor preserves the designed gap for any HUD scale.
    minimap_anchor = tracker = None
    for element in getattr(definition, 'ScaledElements', ()):
        name = str(element.ElementName)
        if name == 'minimapEcho':
            minimap_anchor = element.Anchor
        elif name == 'MissionNotifications':
            tracker = element
    if tracker is not None and minimap_anchor is not None and tracker.Anchor != minimap_anchor:
        tracker.Anchor = minimap_anchor


class Bl2SplitUI:
    # These persistent instruments can sit at the edge of a player's view.
    # Text panels have their own animations and do not use these offsets.
    SIDE_INSTRUMENTS = frozenset({
        'health', 'shield', 'ShieldAbsorb', 'character', 'flaskBuff',
        'coop1', 'coop2', 'coop3', 'coop4', 'minimapEcho', 'bullets', 'grenades',
    })

    def __init__(self, size, show_all, layout):
        self.width, self.height = size
        self.show_all = show_all
        self.scales = {}
        self.hud_size = layout.get('hud_scale', 100) / 100
        self.hud_spread = layout.get('hud_spread')
        self.echo_size = layout.get('echo_scale', 100) / 100
        self.hud_movie = None
        self.clip_positions = {}
        self.fitting_screen = False

    def place_hud(self, movie):
        if movie is None or not movie.bMovieIsOpen:
            return
        # MyHUDDefinition is the gameplay HUDDefinition. Its movie definition
        # owns ScaledElements; it may be populated after the HUD starts.
        definition = getattr(movie.MyHUDDefinition, 'HUDMovieDefinition', None)
        if definition is None:
            definition = movie.MyDefinition
        elements = getattr(definition, 'ScaledElements', None)
        if elements is None:
            return
        if self.hud_movie != movie:
            self.hud_movie = movie
            self.clip_positions.clear()
        group = movie.GetVariableObject('_root.p1')
        if group is None:
            return
        stage = movie.GetMovieDimensions()
        if stage.X <= 0 or stage.Y <= 0:
            return
        # All offsets use the authored stage's units.
        x_limits = None
        if self.hud_spread is None:
            side = max(0, .62 / self.hud_size - .46) * stage.X
            vertical = max(0, .49 * stage.X * self.height / (self.width * self.hud_size) - .43 * stage.Y)
        else:
            aspect = self.width / self.height
            visible_width = max(stage.X, stage.Y * aspect)
            extra = visible_width * max(0., 1 - (16 / 9) / aspect) / 2
            side = extra * self.hud_spread / 100
            vertical = 0
            half_width = visible_width / 2 - .05 * (visible_width - 2 * extra)
            x_limits = (stage.X / 2 - half_width, stage.X / 2 + half_width)
        # A tracker directly under p1 belongs with the minimap even if BL2
        # marked it CenterRight. A nested tracker follows its parent.
        mission = movie.MyMissionWidget
        mission_name = None
        if mission is not None:
            target = (mission.GetString('_target') or '').strip('/').split('/')
            if len(target) == 2 and target[0] == 'p1':
                mission_name = target[1]
        for element in elements:
            name = str(element.ElementName)
            if element.Anchor is None or name == mission_name:
                continue
            anchor = str(element.Anchor.Name)
            dx = 0
            if name in self.SIDE_INSTRUMENTS:
                dx = -side if anchor.endswith('Left') else side if anchor.endswith('Right') else 0
            dy = -vertical if 'Top' in anchor else vertical if 'Bottom' in anchor else 0
            if dx or dy:
                clip = group.GetObject(name)
                if clip is not None:
                    self.move_clip(clip, name, dx, dy, x_limits)
        if mission_name:
            self.move_clip(mission, mission_name, side, -vertical, x_limits)

    def move_clip(self, clip, name, dx, dy, x_limits=None):
        cache = self.clip_positions.setdefault(name, {})
        for attribute, delta in (('_x', dx), ('_y', dy)):
            if not delta:
                continue
            value = clip.GetFloat(attribute)
            # Rebuilds and tweened clips can rewrite a coordinate. Always
            # target the authored position, never add to a prior adjustment.
            if attribute not in cache:
                if attribute == '_x' and x_limits is not None:
                    # An instrument already near an edge only uses its remaining space.
                    delta = (min(delta, max(0, x_limits[1] - value)) if delta > 0 else
                             max(delta, min(0, x_limits[0] - value)))
                cache[attribute] = value + delta
            target = cache[attribute]
            if abs(value - target) >= .051:  # Flash positions round to twips.
                clip.SetFloat(attribute, target)

    def fit_training_message(self, movie):
        if not movie.bMovieIsOpen:
            return
        banner = movie.GetVariableObject('_root.p1.training')
        if banner is None or not banner.GetBool('_visible'):
            return
        transform = banner.GetObject('transform')
        bounds = transform.GetObject('pixelBounds') if transform is not None else None
        if bounds is None or bounds.GetFloat('width') <= 0:
            return
        # Flash reports the painted rectangle in stage units, regardless of
        # the registration point or where a translated title starts.
        stage_width = movie.GetMovieDimensions().X
        if stage_width <= 0:
            return
        visible_width = stage_width / max(1., self.hud_size)
        margin = (stage_width - visible_width) / 2 + visible_width * .05
        left = bounds.GetFloat('x')
        right = left + bounds.GetFloat('width')
        shift = max(margin - left, min(0., stage_width - margin - right))
        if abs(shift) < 1:
            return
        # _x is relative to p1. Convert the stage displacement to that
        # parent's units so repeated draws never accumulate an offset.
        group = movie.GetVariableObject('_root.p1')
        parent_transform = group.GetObject('transform') if group is not None else None
        matrix = parent_transform.GetObject('concatenatedMatrix') if parent_transform is not None else None
        scale_x = matrix.GetFloat('a') if matrix is not None else 0
        if abs(scale_x) > .001:
            banner.SetFloat('_x', banner.GetFloat('_x') + shift / scale_x)

    def fit_screen_menu(self, movie):
        if self.fitting_screen or movie is None or not movie.bMovieIsOpen:
            return
        # These 2D movies default to SM_NoBorder. Fit their landscape stage
        # after a native layout rebuild. SetViewport can trigger another rebuild.
        self.fitting_screen = True
        try:
            if movie.MyDefinition is not None:
                movie.MyDefinition.ScaleMode = self.show_all
            height = min(self.height, round(self.width * 9 / 16))
            movie.SetViewport(0, (self.height - height) // 2, self.width, height)
            movie.SetViewScaleMode(self.show_all)
        finally:
            self.fitting_screen = False

    def fit(self, movie, *, refresh=False):
        if movie is None or not movie.bMovieIsOpen:
            return
        definition = getattr(movie, 'MyDefinition', None)
        if definition is None:
            return
        path = definition._path_name()
        if path.casefold() in ('ui_frontend_titlemenusclik.pause_def', 'ui_options.options_def',
                               'ui_onlinemessage.onlinemessage_definition'):
            self.fit_screen_menu(movie)
            return
        package = path.partition('.')[0].casefold()
        if not (package.startswith('ui_lobby_') or package in {
                'ui_hud', 'ui_hudscaleguide', 'ui_statusmenu', 'ui_fasttravelstation', 'ui_options',
                'ui_serverbrowser', 'ui_frontend_titlemenusclik', 'ui_characterselectredux'}):
            return
        if getattr(movie, 'My3DDefinition', None) is None or movie.bFullscreenMovie:
            definition.ScaleMode = self.show_all
            movie.SetViewScaleMode(self.show_all)
            return
        # The HUD and ECHO inventory are projected panels. Fit the movie's
        # authored width into this player's viewport and keep its proportions.
        stage = movie.GetMovieDimensions()
        if stage.X <= 0 or stage.Y <= 0:
            return
        factor = min(1.0, self.width * stage.Y / (self.height * stage.X))
        current = definition.View3DScale
        original, last = self.scales.get(path, (current, current))
        if current != last:
            original = current
        if package == 'ui_statusmenu':
            factor *= self.echo_size
        elif package == 'ui_hud':
            factor *= self.hud_size
        scale = original * min(1.0, factor)
        if abs(current - scale) > 0.00001:
            definition.View3DScale = scale
            refresh = True
        if refresh:
            movie.Set3DMatrices()
        self.scales[path] = (original, definition.View3DScale)


class Bl2HorizontalMenus:
    CLASSES = ('StatusMenuExGFxMovie', 'FastTravelStationGFxMovie', 'OptionsGFxMovie', 'PauseGFxMovie')

    def __init__(self, percent):
        self.requested = percent / 100
        self.active = set()

    def opened(self, movie):
        if movie is not None and movie.bMovieIsOpen and str(movie.Class.Name) in self.CLASSES:
            self.active.add(movie)
            self.fit(movie)

    def refresh(self):
        for movie in tuple(self.active):
            try:
                if movie.bMovieIsOpen:
                    self.fit(movie)
                    continue
            except ReferenceError:  # Level travel can destroy a previously open movie.
                pass
            self.active.discard(movie)

    def fit(self, movie):
        root = movie.GetVariableObject('_root')
        if root is None:
            return
        # Compare painted Flash bounds with the visible Flash frame, not with
        # desktop pixels. The two players can have different tabs and tooltips.
        transform = root.GetObject('transform')
        bounds = transform.GetObject('pixelBounds') if transform is not None else None
        if bounds is None:
            return
        x, y = bounds.GetFloat('x'), bounds.GetFloat('y')
        w, h = bounds.GetFloat('width'), bounds.GetFloat('height')
        _, left, top, right, bottom = movie.GetVisibleFrameRect(0., 0., 0., 0.)
        if w <= 0 or h <= 0 or right <= left or bottom <= top:
            return
        cx, cy = (left + right) / 2, (top + bottom) / 2
        sx, sy = root.GetFloat('_xscale'), root.GetFloat('_yscale')
        if sx <= 0 or sy <= 0:
            return
        # Keep the effective factor on the Flash root itself. A pooled movie
        # can retain that root, replace it, or reset its authored transform.
        last = root.GetFloat('partydeckMenuZoom') or 1.
        if abs(root.GetFloat('partydeckMenuXScale') - sx) > .05:
            last = 1.
        scale = self.requested
        if scale > 1:
            room_x = .49 * (right - left) / max(cx - x, x + w - cx)
            room_y = .49 * (bottom - top) / max(cy - y, y + h - cy)
            # A full-bleed background may already touch an edge at native size.
            scale = max(1., min(scale, last * room_x, last * room_y))
        ratio = scale / last
        if abs(ratio - 1.) < .001:
            return
        px, py = root.GetFloat('_x'), root.GetFloat('_y')
        root.SetFloat('_xscale', sx * ratio)
        root.SetFloat('_yscale', sy * ratio)
        root.SetPosition(cx + (px - cx) * ratio, cy + (py - cy) * ratio)
        root.SetFloat('partydeckMenuZoom', scale)
        root.SetFloat('partydeckMenuXScale', root.GetFloat('_xscale'))


class Bl2WeaponView:
    """Apply relative first-person mesh settings to the equipped weapon type."""
    def __init__(self, extra_fov, left, down, size):
        self.extra_fov = extra_fov
        self.left = left
        self.down = down
        self.size = size / 100
        self.active = None
        self.original = None
        self.weapon = None
        self.hip_weight = None

    def equip(self, definition):
        if self.active is not None:
            offset = self.active.PlayerViewOffset
            fov, y, z = self.original
            if self.extra_fov or self.size != 1:
                self.active.FirstPersonMeshFOV = fov
            if self.left:
                offset.Y = y
            if self.down:
                offset.Z = z
        self.active = definition
        self.hip_weight = None
        if definition is not None:
            offset = definition.PlayerViewOffset
            fov = definition.FirstPersonMeshFOV
            self.original = (fov, offset.Y, offset.Z)
            angle = min(120, fov + self.extra_fov)
            if self.size != 1:
                half_angle = math.radians(angle) / 2
                angle = math.degrees(2 * math.atan(math.tan(half_angle) / self.size))
            self.hip_fov = min(150, angle)

    def tick(self, pc):
        pawn = pc.Pawn
        weapon = getattr(pawn, 'Weapon', None)
        definition = getattr(getattr(weapon, 'DefinitionData', None), 'WeaponTypeDefinition', None)
        if definition is not None and (definition.FirstPersonMeshFOV <= 0 or not hasattr(pawn, 'SetArmPosition')):
            definition = None  # vehicle / turret with no handheld foreground mesh
        if definition != self.active:
            self.equip(definition)
        if definition is None:
            self.weapon = None
            return
        # GetZoomEffect follows the game's animation from 0 to 1 and back,
        # including reversals. In full ADS all three fields must be stock.
        weight = 1.0 - weapon.GetZoomEffect()
        if self.weapon == weapon and self.hip_weight == weight:
            return
        fov, y, z = self.original
        if self.left or self.down:
            offset = definition.PlayerViewOffset
            if self.left:
                offset.Y = y - self.left * weight
            if self.down:
                offset.Z = z - self.down * weight
        if self.extra_fov or self.size != 1:
            definition.FirstPersonMeshFOV = fov + (self.hip_fov - fov) * weight
            pc.UpdateForegroundFOV()
        if self.left or self.down:
            pawn.SetArmPosition()
        self.weapon = weapon
        self.hip_weight = weight


def load():
    from mods_base import build_mod, get_pc, hook
    from unrealsdk import logging
    config_path=Path(__file__).parent.parent/'partydeck_session.json'
    try:config=json.loads(config_path.read_text())
    except (OSError,ValueError):config={}
    trace=None
    goty=config.get('kind') == GOTY
    horizontal = config.get('horizontal_resolution') if goty else None
    display_size = horizontal or (config.get('portrait_resolution') if goty else None)
    if os.name=='nt' and config.get('automatic'):
        trace=Path('Z:'+config['player'].replace('/','\\'))/('borderlands-goty-lan.log' if goty else 'bl2-lan.log')

    def log(message, *, reset=False):
        if trace is None:
            if goty:
                logging.error(message)
            return
        try:
            with trace.open('w' if reset else 'a',encoding='utf-8') as stream:
                stream.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {message}\n')
        except OSError as error:
            logging.error(f'Windows Party LAN log: {error}')

    session=Session(config,log=log)
    native_trace=None
    native_join=None
    argument_hooks=[]
    video = None
    if display_size:
        from unrealsdk import make_struct
        from unrealsdk.hooks import Block, Type

        state_path = Path('Z:' + config['player'].replace('/', '\\') if os.name == 'nt' else config['player'])
        preference = 'borderlands-goty-horizontal-window-mode' if horizontal else 'borderlands-goty-window-mode'
        video = GotyPortraitVideo(display_size, state_path/preference, log, horizontal=bool(horizontal),
                                  native_portrait=config.get('native_portrait', False))
        profile_restore_depth = 0

        def viewport_size(pc):
            _, pixels = pc.Player.ViewportClient.GetViewportSize(make_struct('Vector2D'))
            return int(pixels.X), int(pixels.Y)

        @hook('WillowGame.WillowGFxMenuFrontend:OnScreenActivated', Type.POST)
        def start_video(obj, args, ret, func):
            if args.Screen is not None and str(args.Screen.MenuTag) == 'Main':
                video.start(obj)

        @hook('WillowGame.WillowGFxMenu:extInitOptions_Video', Type.POST)
        def video_menu_ready(obj, args, ret, func):
            # Some first-run menus publish the supported modes only on opening Video.
            if not video.started:
                video.start(obj)

        @hook('WillowGame.WillowGFxMenu:Accept_SystemSettingsChanges', Type.PRE)
        def accept_video(obj, args, ret, func):
            video.start(obj, accepted=True)

        @hook('WillowGame.WillowPlayerController:SetSettingsFromProfile', Type.PRE)
        def begin_profile_restore(obj, args, ret, func):
            nonlocal profile_restore_depth
            if obj.IsLocalPlayerController():
                profile_restore_depth += 1

        @hook('WillowGame.WillowPlayerController:SetSettingsFromProfile', Type.POST_UNCONDITIONAL)
        def end_profile_restore(obj, args, ret, func):
            nonlocal profile_restore_depth
            if obj.IsLocalPlayerController():
                profile_restore_depth -= 1

        @hook('WillowGame.WillowPlayerController:SetWindowMode', Type.PRE)
        def skip_profile_resize(obj, args, ret, func):
            # The stock restore calls SetWindowMode even on reopening the menu.
            # Only suppress that nested call once the split has its own mode.
            if profile_restore_depth > 0 and video.started and obj.IsLocalPlayerController():
                return Block

        argument_hooks.extend((start_video, video_menu_ready, accept_video, begin_profile_restore,
                               end_profile_restore, skip_profile_resize))

    camera = config.get('camera', {}) if goty else {}
    world_fov = camera.get('world')
    initial_world_fov = world_fov is not None
    if camera:
        from unrealsdk.hooks import Type

        if 'world' in camera:
            def sync_profile_fov(pc):
                if pc.ProfileSettings is not None:
                    pc.ProfileSettings.SetProfileSettingValueIntByName('FOV', world_fov)

            if config.get('auto_world_fov'):
                # extSliderChanged calls SetIntProfileValue and then SetFOVFromProfile.
                # Remember the local choice before our profile restore hook runs.
                @hook('WillowGame.WillowGFxMenu:SetIntProfileValue', Type.PRE)
                def remember_slider_fov(menu, args, ret, func):
                    nonlocal world_fov
                    if (str(args.SettingName) == 'FOV' and menu.wpOwner is not None
                            and menu.wpOwner.IsLocalPlayerController() and 60 <= args.IValue <= 120):
                        world_fov = args.IValue

                argument_hooks.append(remember_slider_fov)

            @hook('WillowGame.WillowPlayerController:SetFOVFromProfile', Type.PRE)
            def before_fov_restore(obj, args, ret, func):
                # The game reads the integer named FOV, then issues its own FOV command.
                if obj.IsLocalPlayerController():
                    sync_profile_fov(obj)


            @hook('WillowGame.WillowPlayerController:ApplyCharacterClassDefaults', Type.POST)
            @hook('WillowGame.WillowPlayerController:OnPlayerClassChange', Type.POST)
            def set_world_fov(obj, args, ret, func):
                if obj.IsLocalPlayerController():
                    sync_profile_fov(obj)
                    obj.ConsoleCommand(f'FOV {world_fov}', False)

            argument_hooks.extend((before_fov_restore, set_world_fov))

        offset = camera.get('weapon_degrees', 0)
        percent = camera.get('weapon_percent', 0)
        if offset or percent:
            from unrealsdk.hooks import Block, Unset, prevent_hooking_direct_calls

            @hook('WillowGame.WillowPlayerController:GetFOVAngleForeground', Type.PRE)
            def frame_weapon(obj, args, ret, func):
                with prevent_hooking_direct_calls():
                    angle = weapon_view_offset(obj, offset, func if ret is Unset else lambda: ret, percent=percent)
                if angle is not None:
                    return Block, angle

            argument_hooks.append(frame_weapon)

    if goty and config.get('automatic'):
        from unrealsdk.hooks import Type

        if 'framerate_mode' in config:
            # Loading a character can restore a different cap from its video profile.
            @hook('WillowGame.WillowPlayerController:SetSettingsFromProfile', Type.POST)
            def sync_framerate(obj, args, ret, func):
                if obj.IsLocalPlayerController():
                    obj.SetFramerateMode(config['framerate_mode'])

            argument_hooks.append(sync_framerate)

        if session.guest_menu is not None:
            @hook('WillowGame.WillowPlayerController:LoadPlayerProfile', Type.POST)
            def loaded_profile(obj, args, ret, func):
                if obj == get_pc() and int(obj.WorldInfo.NetMode) in (NET_STANDALONE, NET_LISTEN_SERVER):
                    session.guest_profile.profile_loaded(args.NewProfile)

            @hook('WillowGame.WillowPlayerController:ServerSwitchPlayerClass', Type.POST)
            @hook('WillowGame.WillowPlayerController:ClientNotifyClassChanged', Type.POST)
            def observe_class(obj, args, ret, func):
                guest = session.guest_profile
                character = args.NewPlayerClass
                if (obj == get_pc() and int(obj.WorldInfo.NetMode) == NET_CLIENT and guest.selected
                        and character is not None and str(character.Name) == guest.selected[1]):
                    guest.ready_sent = True

            argument_hooks.extend((loaded_profile, observe_class))

            @hook('WillowGame.WillowGFxMenuLobby2:extSelectCharacter', Type.POST)
            def choose_lobby_entry(obj, args, ret, func):
                tag = str(getattr(args, 'MenuTag', ''))
                if tag.casefold() in ('newchar', 'newcharacter', 'newberserker', 'newhunter',
                                      'newsiren', 'newsoldier'):
                    session.guest_menu.selected()

            @hook('WillowGame.WillowGFxMenuLobby2:extCharacterSelected', Type.POST)
            def character_selected(obj, args, ret, func):
                session.guest_menu.selected()

            argument_hooks.extend((choose_lobby_entry, character_selected))
    auto_lan=config.get('automatic') and config.get('auto_lan')
    if auto_lan:
        from unrealsdk.hooks import Type
        from unrealsdk.unreal import WeakPointer
        lan=LanFrontend(config,log,weak=WeakPointer)

        @hook(FRONTEND+'Start',Type.PRE)
        def frontend(obj,args,ret,func):
            try:
                lan.menu_started(WeakPointer(obj))
            except Exception as error:
                log(f'Main menu hook: {type(error).__name__}: {error}')

        @hook(SERVER_BROWSER+'extLANServerBrowserOnLoad',Type.POST_UNCONDITIONAL)
        def browser_loaded(obj,args,ret,func):
            lan.browser_opened=True

        argument_hooks.extend((frontend,browser_loaded))
    if not goty and trace is not None and trace.with_name('bl2-native-trace.mode').is_file():
        from unrealsdk.hooks import Type, log_all_calls
        trigger=trace.with_name('bl2-native-trace.start')
        trigger.unlink(missing_ok=True)
        native_log=config_path.parent.parent/'Binaries'/'Win32'/'Plugins'/'unrealsdk.calls.tsv'
        summary=trace.with_name('bl2-native-lan.log')
        summary.unlink(missing_ok=True)
        arguments=trace.with_name('bl2-native-args.log')
        arguments.unlink(missing_ok=True)
        host_file=trace.with_name('bl2-native-join.host')
        if host_file.is_file():
            from unrealsdk.unreal import WrappedStruct
            native_join=NativeJoin(config,host_file.read_text(encoding='utf-8').strip(),WrappedStruct,log)

        def record_args(data):
            try:
                with arguments.open('a',encoding='utf-8') as stream:
                    stream.write(json.dumps(data)+'\n')
            except OSError as error:
                logging.error(f'Windows Party LAN argument trace: {error}')

        argument_hooks.extend(native_argument_hooks(hook,Type.POST_UNCONDITIONAL,record_args,pre=Type.PRE,
                                                    on_results=native_join.select if native_join else None))

        def record(enabled):
            log_all_calls(enabled)
            if enabled:return
            relevant=re.compile(r'find.*(game|session)|join|matchmak|lanbeacon|connect|travel',re.I)
            with native_log.open(errors='replace') as source, summary.open('w',encoding='utf-8') as out:
                seen=set()
                for line in source:
                    fields=line.split('\t',2)
                    if len(fields)<2 or not relevant.search(fields[1]) or fields[1] in seen:continue
                    seen.add(fields[1])
                    print(fields[1],file=out)

        native_trace=NativeTrace(trigger,record,log)
    goty_host = None
    if goty and config.get('automatic') and trace is not None and config['index']+1==config['host_player']:
        goty_host = GotyHost(trace.with_name(f'autoconnect-listen-{config["token"]}'), log)
    guest_hud = GuestHudLayout() if horizontal else None
    bl2_size = config.get('portrait_resolution') if config.get('kind') == 'borderlands2' else None
    bl2_horizontal = config.get('horizontal_resolution') if config.get('kind') == 'borderlands2' else None
    if bl2_size or bl2_horizontal:
        from unrealsdk import find_all, find_enum, make_struct
        from unrealsdk.hooks import Type

        layout = config.get('horizontal_layout', {}) if bl2_horizontal else config.get('portrait_layout', {})
        hud_at = None if layout is None else 0
        layout = layout or {}
        split_ui = Bl2SplitUI(bl2_horizontal or bl2_size, find_enum('GFxScaleMode').SM_ShowAll, layout)
        bl2_world_fov = layout.get('world_fov', 0)
        bl2_fov_pending = False
        if bl2_world_fov:
            @hook('WillowGame.WillowPlayerController:SetPlayerFOVFromProfile', Type.POST)
            def bl2_profile_fov(obj, args, ret, func):
                nonlocal bl2_fov_pending
                if obj.IsLocalPlayerController():
                    bl2_fov_pending = True

            argument_hooks.append(bl2_profile_fov)
    if bl2_horizontal:
        horizontal_hud = layout.get('hud_scale', 0)
        hud_at = 0 if layout.get('hud_spread') else None
        menus = Bl2HorizontalMenus(layout.get('menu_scale', 100))
        menus_at = 0

        @hook('WillowGame.WillowPlayerController:SetHUDScaleFromProfile', Type.POST)
        def bl2_horizontal_hud(obj, args, ret, func):
            if obj.IsLocalPlayerController():
                obj.HUDScaleE = horizontal_hud / 100

        @hook('WillowGame.WillowHUDGFxMovie:Start')
        @hook('WillowGame.WillowHUDGFxMovie:ApplyElementScaling')
        def bl2_before_hud_layout(obj, args, ret, func):
            # BL2 multiplies each clip's existing transform about its own anchor.
            # Supply the factor before native layout; running a second pass compounds it.
            pc = obj.GetPrimaryPlayerWPC()
            if pc is not None and pc.IsLocalPlayerController():
                pc.HUDScaleE = horizontal_hud / 100
            if horizontal_hud > 100:
                align_bl2_mission_tracker(obj.HUDGFxDef or obj.MyDefinition)

        @hook('WillowGame.WillowGFxUIManager:PlayMovie', Type.POST)
        def bl2_horizontal_movie(obj, args, ret, func):
            menus.opened(ret)

        @hook('WillowGame.StatusMenuExGFxMovie:extSetCurrentScreen', Type.POST)
        def bl2_horizontal_tab(obj, args, ret, func):
            menus.opened(obj)

        if horizontal_hud:
            argument_hooks.extend((bl2_horizontal_hud, bl2_before_hud_layout))
        if menus.requested != 1:
            argument_hooks.extend((bl2_horizontal_movie, bl2_horizontal_tab))

    if bl2_size:
        weapon_view = None
        if (layout.get('weapon_fov_offset') or layout.get('weapon_left') or layout.get('weapon_down')
                or layout.get('weapon_size', 100) != 100):
            weapon_view = Bl2WeaponView(layout.get('weapon_fov_offset', 0), layout.get('weapon_left', 0),
                                        layout.get('weapon_down', 0), layout.get('weapon_size', 100))
        weapon_error_at = 0

        def bl2_viewport(pc):
            if pc is None or pc.Player is None or pc.Player.ViewportClient is None:
                return None
            _, size = pc.Player.ViewportClient.GetViewportSize(make_struct('Vector2D'))
            return int(size.X), int(size.Y)

        @hook('WillowGame.WillowSystemSettings:LoadSystemSettings', Type.POST)
        def bl2_system_settings(obj, args, ret, func):
            try:
                viewport = bl2_viewport(get_pc())
            except IndexError:
                viewport = None
            sync_bl2_resolution_list(obj, bl2_size, viewport, make_struct)

        @hook('WillowGame.WillowGFxUIManager:PlayMovie', Type.POST)
        def bl2_open_movie(obj, args, ret, func):
            split_ui.fit(ret)

        @hook('WillowGame.WillowGFxMovie3D:Start', Type.POST)
        def bl2_start_movie(obj, args, ret, func):
            split_ui.fit(obj)

        @hook('WillowGame.OptionsGFxMovie:Start', Type.POST)
        @hook('WillowGame.OptionsGFxMovie:extOptionsMenuOnLoad', Type.POST)
        @hook('WillowGame.OptionsGFxMovie:UpdateFrameForAspectRatio', Type.POST)
        @hook('WillowGame.OptionsGFxMovie:OnScrollingListChanged', Type.POST)
        @hook('WillowGame.PauseGFxMovie:extFrontEndMenuOnLoad', Type.POST)
        @hook('WillowGame.PauseGFxMovie:Start', Type.POST)
        @hook('WillowGame.OnlineMessageGFxMovie:Start', Type.POST)
        @hook('WillowGame.OnlineMessageGFxMovie:extOnlineMessageOnLoad', Type.POST)
        @hook('WillowGame.OnlineMessageGFxMovie:UpdateAspectRatio', Type.POST)
        @hook('WillowGame.OnlineMessageGFxMovie:DisplayMessageInternal', Type.POST)
        def bl2_screen_menu(obj, args, ret, func):
            split_ui.fit_screen_menu(obj)

        @hook('WillowGame.FrontendGFxMovie:ShowOptions', Type.POST)
        def bl2_options_opened(obj, args, ret, func):
            split_ui.fit_screen_menu(obj.OptionsMovie)

        @hook('WillowGame.FastTravelStationGFxMovie:HandleOpen', Type.POST)
        def bl2_travel_opened(obj, args, ret, func):
            split_ui.fit(obj, refresh=True)

        @hook('WillowGame.WillowHUDGFxMovie:DrawTrainingText', Type.POST)
        @hook('WillowGame.WillowHUDGFxMovie:extTrainingTextBoxOpened', Type.POST)
        def bl2_training_message(obj, args, ret, func):
            split_ui.fit_training_message(obj)

        argument_hooks.extend((bl2_system_settings, bl2_open_movie, bl2_start_movie, bl2_screen_menu,
                               bl2_options_opened, bl2_travel_opened, bl2_training_message))
    display_world = None
    display_at = 0
    next_error=0

    @hook('Engine.PlayerController:PlayerTick')
    def tick(obj,args,ret,func):
        nonlocal next_error, initial_world_fov, display_world, display_at, hud_at, weapon_error_at
        nonlocal bl2_fov_pending, menus_at
        try:
            if (bl2_size or bl2_horizontal) and obj == get_pc() and obj.WorldInfo is not None:
                now = time.monotonic()
                if obj.WorldInfo != display_world:
                    display_world = obj.WorldInfo
                    display_at = now + 2 if bl2_size else 0
                    bl2_fov_pending = bool(bl2_world_fov)
                    if bl2_horizontal and horizontal_hud:
                        obj.HUDScaleE = horizontal_hud / 100
                # Set the baseline once after travel or a profile reload. Let the game
                # animate zoom, recoil and cinematics without forcing the current angle.
                if (bl2_fov_pending and obj.Pawn is not None and not obj.bCinematicMode
                        and obj.UsingFirstPersonCamera() and not obj.IsZoomed()):
                    obj.SetPlayerFOV(bl2_world_fov)
                    bl2_fov_pending = False
                if bl2_size and weapon_view is not None and now >= weapon_error_at:
                    try:
                        weapon_view.tick(obj)
                    except (AttributeError, RuntimeError, TypeError, ValueError, ReferenceError) as error:
                        weapon_error_at = now + 5
                        logging.error(f'PartyDeck BL2 weapon: {error}')
                if hud_at is not None and now >= hud_at:
                    hud_at = now + .5
                    try:
                        split_ui.place_hud(obj.GetHUDMovie())
                    except (AttributeError, RuntimeError, TypeError, ValueError, ReferenceError) as error:
                        hud_at = now + 5
                        logging.error(f'PartyDeck BL2 HUD: {error}')
                if bl2_horizontal and menus.active and now >= menus_at:
                    menus_at = now + .15
                    try:
                        menus.refresh()
                    except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                        menus_at = now + 5
                        logging.error(f'PartyDeck BL2 menus: {error}')
                if display_at and now >= display_at:
                    display_at = 0
                    viewport = bl2_viewport(obj)
                    if viewport is None:
                        display_at = now + 2
                        return
                    width, height = bl2_size
                    message = f'PartyDeck BL2: viewport {viewport[0]}x{viewport[1]}, target {width}x{height}'
                    logging.info(message)
                    player_dir = Path(('Z:' if os.name == 'nt' else '') + config['player'])
                    try:
                        (player_dir / 'bl2-affichage.txt').write_text(message + '\n', encoding='utf-8')
                    except OSError as error:
                        logging.error(f'PartyDeck BL2: {error}')
                    # The first menu or HUD may already be open when the SDK loads.
                    for movie in find_all('WillowGFxMovie3D', exact=False):
                        if movie.bMovieIsOpen:
                            split_ui.fit(movie)
            if auto_lan:
                pc=get_pc()
                if pc is not None and pc==obj:
                    lan.tick(pc,native_join is not None)
            if native_trace is not None:
                native_trace.tick()
                return
            if auto_lan:
                # This experiment uses native browser selection only. Without
                # the trace/host-name flags the join remains manual.
                return
            pc=get_pc()
            if pc is not None and pc==obj and pc.WorldInfo is not None:
                if initial_world_fov and getattr(pc, 'ProfileSettings', None) is not None:
                    # The main menu may already have restored the profile before mod startup.
                    sync_profile_fov(pc)
                    pc.ConsoleCommand(f'FOV {world_fov}', False)
                    initial_world_fov = False
                if video is not None and (video.request_at is not None or video.check_at is not None):
                    try:
                        video.tick(pc, viewport_size)
                    except (AttributeError, ValueError, RuntimeError) as error:
                        log(f'{video.label} display: {error}')
                if goty_host is not None:
                    goty_host.tick(pc,pc.WorldInfo)
                else:
                    session.tick(pc,pc.WorldInfo)
                if guest_hud is not None:
                    guest_hud.tick(pc)
        except IndexError:
            # The SDK's player list can still be empty on the first frames.
            pass
        except Exception as error:
            # SDK failures must never abort the game or spin on every frame.
            now=session.now()
            if now>=next_error:
                next_error=now+10
                log(f'{type(error).__name__}: {error}')

    mod=build_mod(name='Windows Party LAN',version='0.3',author='Windows Party',
                  hooks=[tick,*argument_hooks],auto_enable=False)
    # The SDK's auto_enable only restores an earlier enabled state. The
    # PartyDeck session plan, rather than an SDK preference, owns activation.
    if config.get('automatic'):
        log(f'J{config["index"]+1}; host J{config["host_player"]}; port {config["port"]}.',reset=True)
        mod.enable()
        log('LAN module enabled.')
        if native_trace is not None:
            log('Native LAN trace armed. Direct ClientTravel disabled for this launch.')
            log('Recording native LAN parameters without a trigger.')
            if native_join is not None:
                log(f'Native LAN selection armed for {native_join.host_name}.')
        logging.info(f'Windows Party LAN: J{config["index"]+1}, host J{config["host_player"]}')
    elif display_size or camera or bl2_size or bl2_horizontal:
        mod.enable()
    if bl2_horizontal and horizontal_hud > 100:
        for definition in find_all('WillowHUDGFxMovieDefinition'):
            align_bl2_mission_tracker(definition)
    if bl2_horizontal and menus.requested != 1:
        for cls in menus.CLASSES:
            for movie in find_all(cls):
                menus.opened(movie)
    if bl2_size:
        # The DLC check may already be visible before the first player tick.
        for movie in find_all('OnlineMessageGFxMovie'):
            split_ui.fit_screen_menu(movie)
    return mod


if os.name=='nt':
    mod=load()
