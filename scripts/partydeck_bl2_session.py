"""Companion loaded by Willow SDK in the private game overlay, never solo."""
from collections import deque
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

    def selected(self, tag):
        if self.started or self.choice_confirmed or not self.done or self.opening_picker:
            return
        self.choice_confirmed = True
        self.log(f'Character selection confirmed in the guest lobby ({tag}).')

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
            self.log('Character list open; waiting for the guest to choose.')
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
            self.log('Requesting Select Character from the offline lobby.')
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
        self.log(f'Guest menu: {screen}.')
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
                return self.wait(f'Waiting in the local campaign for {pc.SaveGameName} '
                                 f'({character_class}); loaded profile={self.loaded_key}.')
            cached = goty_character_key(self.matching_cache(pc, expected, profile, 'before travel'))
            if cached != expected:
                return self.wait(f'Waiting in the local campaign for profile {expected}; '
                                 f'cached={cached}, loaded={self.loaded_key}.')
        except Exception as error:
            return self.wait(f'Waiting in the local campaign; profile cache: {error}')
        self.selected = cached
        self.ready_sent = False
        self.cache_status = None
        self.log(f'Confirmed guest profile {cached} before travel.')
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
            self.wait(f'The client already has class {pc.PlayerClass.Name}; waiting for possession.')
            return
        profile = self.loaded() if self.loaded is not None else None
        cached = self.matching_cache(pc, self.selected, profile, 'after travel')
        key = goty_character_key(cached)
        if key != self.selected:
            self.wait(f'Waiting for cached character {self.selected} on the client (found {key}).')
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


def goty_guest_wait_reason(pc, world, client_mode):
    if getattr(world, 'bIsMenuLevel', False) or getattr(world, 'NextURL', ''):
        return 'In a menu or changing maps.'
    pawn = pc.Pawn
    if pawn is None:
        return 'No character possessed.'
    from unrealsdk import find_class
    if not pawn.Class._inherits(find_class('WillowPlayerPawn')):
        return f'Waiting for a player character (current pawn: {pawn.Class.Name}).'
    if pc.PlayerReplicationInfo is None:
        return 'Waiting for player replication.'
    if getattr(pc.PlayerReplicationInfo, 'bOnlySpectator', False):
        return 'The game registered this guest as a spectator.'
    if pc.PlayerClass is None:
        return 'Waiting for the game to assign the character class.'
    if not client_mode and not pc.SaveGameName:
        return 'Waiting for the local character save.'
    if pc.IsPaused() or getattr(pc, 'bStatusMenuOpen', False) or getattr(pc.PlayerReplicationInfo, 'bGFxMenuOpen', False):
        return 'Waiting for the game menu to close.'
    if not goty_can_move(pc):
        return 'Waiting for character movement to be enabled.'
    return None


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
        self.character_status=None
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
            self.character_status = None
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
            self.character_status=None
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
            reason = None if resume else goty_guest_wait_reason(pc, world, client_mode)
            status = reason
            if not reason and not client_mode and not self.attempts and not resume:
                status = 'Local character ready; waiting for the host LAN endpoint.'
            if status != self.character_status:
                self.character_status = status
                if status:self.log(status)
            if reason:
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
            result = pc.ConsoleCommand(command, False)
            self.log('Join command returned; waiting to enter client mode.')
            if result:
                self.log(f'Join command response: {str(result).strip()[:250]}')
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
        self.tried_alternate = False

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
        self.tried_alternate = False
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
            self.log(f'{self.label}: {self.command}, WindowMode={self.mode}.')
            self.check_at = now + 2
        elif self.check_at is not None and now >= self.check_at:
            self.check_at = None
            actual = viewport_size(pc)
            self.log(f'{self.label} viewport: {actual[0]}x{actual[1]}, target {self.size[0]}x{self.size[1]}.')
            if actual != self.size and min(actual) > 0 and not self.tried_alternate and not self.horizontal and self.mode != self.default_mode:
                # Give the tile size priority if the selected mode was refused.
                # Retain the player's preference for the next launch.
                self.tried_alternate = True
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


def resize_round_scope(template, height_factor=1.0):
    # Cooked StartSize distributions in the Enhanced round scope. Both LODs
    # can share a module. Match stock values so re-equipping never compounds.
    if template is None or str(template.Name) != 'fx_part_All_Round_GunScopes':
        return 0
    count = 0
    for emitter in template.Emitters:
        for lod in emitter.LODLevels:
            for module in lod.Modules:
                if module is None or str(module.Class.Name) != 'ParticleModuleSize':
                    continue
                table = module.StartSize.LookupTable
                if len(table) != 8:
                    continue
                # Cooked range (min/max), then two XYZ samples. Keep X and the
                # maximum at the validated zoom size. Correct only the sprite Y.
                size = next((v for v in (18, 29, 47)
                             if table[1] == v or abs(table[1] - v * .65) < .001), None)
                if size is None or any(table[i] != 0 for i in (0, 4, 7)):
                    continue
                if table[2] != table[1] or table[5] != table[1] or table[3] != table[6]:
                    continue
                width = size * .65
                height = width * height_factor
                if height_factor < 1:
                    # PSA_Square uses X for both axes even with distinct samples.
                    from unrealsdk import find_enum
                    lod.RequiredModule.ScreenAlignment = find_enum('EParticleScreenAlignment').PSA_Rectangle
                if abs(table[1] - width) < .001 and abs(table[3] - height) < .001:
                    continue
                for index in (1, 2, 5):
                    table[index] = width
                for index in (3, 6):
                    table[index] = height
                count += 1
    return count


def center_round_scope(template, height_factor):
    """Raise the reticle and all three mask layers in their camera-local plane."""
    if template is None or str(template.Name) != 'fx_part_All_Round_GunScopes':
        return
    locations = []
    missing = []
    for emitter in template.Emitters:
        for lod in emitter.LODLevels:
            location = next((m for m in lod.Modules if m is not None
                             and str(m.Class.Name) == 'ParticleModuleLocation'), None)
            if location is not None:
                if len(location.StartLocation.LookupTable) != 8:
                    return
                locations.append(location)
            elif any(m is not None and str(m.Class.Name) == 'ParticleModuleMaterialByParameter'
                     for m in lod.Modules):
                missing.append(lod)
            else:
                return
    if not locations or (missing and height_factor == 1):
        return
    if missing:
        # The glass/reticle has no location module. Give its two LODs the
        # same zero-depth module before the first particle is spawned.
        from unrealsdk import construct_object
        glass = construct_object(locations[0].Class, missing[0].Outer, template_obj=locations[0])
        table = glass.StartLocation.LookupTable
        table[2] = table[5] = 0.0
        for lod in missing:
            if glass not in lod.Modules:
                lod.Modules.append(glass)
            if glass not in lod.SpawnModules:
                lod.SpawnModules.append(glass)
        locations.append(glass)
    # On a 960x853 viewport, a 1.66-unit lift moved the cross from y=653
    # to 453. Reaching the tile center (540) takes 0.94 units at that crop.
    lift = (1 - height_factor) * 4.47
    for module in locations:
        table = module.StartLocation.LookupTable
        table[4] = table[7] = lift
        table[0] = min(table[2:])
        table[1] = max(table[2:])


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


def portrait_hip_pitch(tile, viewport, fov, *, round_scope=False):
    """Convert the missing half-height to a pitch in Unreal rotator units."""
    w, h = viewport
    if min(w, h) <= 0 or not 0 < fov < 180:
        return 0
    missing_height = w * tile[1] / tile[0] - h
    if missing_height < 1:
        return 0
    # In the 960x853 view, the full correction moved impacts from y≈654 to
    # y≈484 past the reticle at y=540. About 2/3 of that screen displacement
    # is needed. Scale the projected displacement before converting to pitch.
    corrected_height = missing_height * (2 / 3)
    if round_scope:
        # Through the round sight the same projected offset moved the impacts
        # from the native axis (~653) to 400–416. The center needs 113 of
        # those ~245 pixels. Calibrate on the projection plane before atan.
        corrected_height *= 113 / 245
    angle = math.atan(corrected_height / w * math.tan(math.radians(fov / 2)))
    return round(angle * 65536 / math.tau)


class PortraitHipAim:
    """Share the guest's own viewport correction with the authoritative host."""

    def __init__(self, directory, config, log=None):
        self.tile = config['portrait_resolution']
        self.ads_calibration = config.get('portrait_ads_calibration', {})
        self.token = config['token']
        filename = 'borderlands-goty-hip-aim.json'
        self.local_file = directory / filename
        self.peer_file = directory.parent / f'j{2 - config["index"]}' / filename
        self.next_sample = 0
        self.viewport = (0, 0)
        self.pitch = self.view_bias = 0
        self.base_fov = None
        self.owner = self.round_optic = None
        self.published = None
        self.log = log
        self.reported = set()
        self.scope_projection = None
        self.next_projection = 0
        self.last_hud_frame = -math.inf
        self.view_transition = None

    def blend_view(self, target, weapon, now, aiming):
        transition = self.view_transition
        if transition is None or transition[:2] != (weapon, aiming):
            if target == self.view_bias:
                self.view_transition = None
                return target
            # Reversing the input starts a new curve at the pose actually shown.
            definition = getattr(weapon.DefinitionData, 'WeaponTypeDefinition', None)
            zoom_time = getattr(definition, 'ZoomTime', None)
            if not isinstance(zoom_time, (int, float)) or not math.isfinite(zoom_time) or zoom_time <= 0:
                zoom_time = .20
            duration, previous, changes = max(.16, zoom_time), self.view_bias, deque()
        else:
            _, _, duration, previous, changes = transition

        # The target can change during zoom-in as the FOV narrows, then again
        # when the HUD supplies its first projection. Ease each increment over
        # the same interval. A late measurement cannot move the camera in one
        # frame or restart the part of the movement already under way.
        if target != previous:
            changes.append((now, target - previous))
        while changes and now - changes[0][0] >= duration:
            changes.popleft()
        if not changes:
            self.view_transition = None
            return target
        self.view_transition = (weapon, aiming, duration, target, changes)
        remaining = 0.
        for start, delta in changes:
            t = max(0., (now - start) / duration)
            remaining += delta * (1 - t) ** 2 * (1 + 2 * t)
        return round(target - remaining)

    def measure_scope(self, hud):
        """Measure the angle from the native sight line to the centered glass."""
        pc = hud.PlayerOwner
        if not self.owner or pc != self.owner[0] or not self.round_optic:
            return
        pawn = pc.Pawn
        weapon, sight = self.round_optic
        if (pawn is None or pawn.Weapon != weapon or weapon.DefinitionData.SightPartDefinition != sight
                or int(weapon.ZoomState) != 2):
            return
        now = time.monotonic()
        if now < self.next_projection:
            return
        self.next_projection = now + .1
        w, h = self.viewport
        canvas = hud.Canvas
        if min(w, h) <= 0 or canvas is None or min(canvas.SizeX, canvas.SizeY) <= 0:
            return
        missing = w * self.tile[1] / self.tile[0] - h
        if not 0 < missing < h:
            return
        from unrealsdk import make_struct

        def ray(y):
            point = make_struct('Vector2D', X=canvas.SizeX * .5, Y=y * canvas.SizeY)
            _, _, d = canvas.DeProject(point, make_struct('Vector'), make_struct('Vector'))
            return d.X, d.Y, d.Z

        # Both samples come from this frame's scene projection. Their angular
        # separation includes the actual magnification even if the controller
        # reports its unzoomed FOV. A missing Canvas binding uses the fallback.
        try:
            center = ray(.5)
            native = ray(.5 + missing / (2 * h))
        except (AttributeError, TypeError, ValueError, RuntimeError):
            return
        length = math.hypot(*center) * math.hypot(*native)
        if length > 0:
            cosine = sum(a * b for a, b in zip(center, native)) / length
            angle = math.acos(max(-1., min(1., cosine)))
            if 0 < angle < math.pi / 2:
                self.scope_projection = (self.round_optic, self.viewport, round(angle * 65536 / math.tau))

    def sample(self, pc, viewport_size):
        pawn = pc.Pawn
        if self.owner != (pc, pawn):
            self.owner = (pc, pawn)
            self.scope_projection = self.base_fov = self.view_transition = None
            self.pitch = self.view_bias = self.next_sample = 0
        weapon = getattr(pawn, 'Weapon', None)
        first_person = (weapon is not None and not pc.bBehindView and not pc.bCinematicMode
                        and not pc.bUIPlaneFOV and pc.ViewTarget in (pc, pawn, None)
                        and pawn.IsFirstPerson())
        now = time.monotonic()
        zoom_state = int(weapon.ZoomState) if first_person else 0
        zooming = first_person and (zoom_state != 0 or pc.IsZoomed())
        if now >= self.next_sample:
            self.viewport = viewport_size(pc) if first_person else (0, 0)
            self.next_sample = now + .2
        elif first_person and not zooming and not self.view_bias and self.view_transition is None and self.pitch:
            return

        self.pitch = 0
        bias = 0
        framing = 'iron sight'
        round_sight = first_person and self.round_optic == (weapon, weapon.DefinitionData.SightPartDefinition)
        calibrated = first_person and bool(self.ads_calibration)
        releasing = zoom_state in (0, 3)
        if first_person:
            fov = pc.GetFOVAngle()
            if not zooming or (calibrated and round_sight and releasing):
                self.scope_projection = None
                # During release the reported FOV can still include the lens.
                # Keep the hip-fire ray anchored to its unzoomed projection.
                if calibrated and (zooming or self.view_bias or self.view_transition is not None):
                    if self.base_fov is None:
                        self.base_fov = pc.DefaultFOV
                else:
                    self.base_fov = fov
                self.pitch = portrait_hip_pitch(self.tile, self.viewport, self.base_fov)
            else:
                base_fov = self.base_fov if self.base_fov is not None else pc.DefaultFOV
                self.pitch = portrait_hip_pitch(self.tile, self.viewport, base_fov)
                residual = 0
                fraction = self.ads_calibration.get('iron_sight', 0)
                if round_sight:
                    # The round glass has already been centered within the tile.
                    projection = self.scope_projection
                    if projection and projection[:2] == (self.round_optic, self.viewport):
                        framing = 'scope projection'
                        residual = projection[2]
                        fraction = 0
                    else:
                        # Keep the existing zoom-transition estimate until
                        # the HUD provides a measurement at full magnification.
                        framing = 'scope estimate'
                        residual = portrait_hip_pitch(self.tile, self.viewport, fov, round_scope=True)
                        fraction = self.ads_calibration.get('scope_estimate', 0)
                if self.pitch and fraction:
                    # Screen displacement is linear in tan(pitch). Interpolate
                    # the two measured rays on that plane, before sharing the
                    # correction between the local view and the host shot.
                    unit = math.tau / 65536
                    slope = math.tan(residual * unit)
                    slope += fraction * (math.tan(self.pitch * unit) - slope)
                    residual = round(math.atan(slope) / unit)
                bias = self.pitch - residual

        if calibrated:
            # ZoomingOut and NotZoomed can both precede IsZoomed() clearing.
            # Unwind from the applied angle, even if the native FOV changes.
            # Re-aiming mid-return starts from the same interpolated pose.
            bias = self.blend_view(0 if releasing else bias, weapon, now, aiming=not releasing)
        else:
            self.view_transition = None

        if bias != self.view_bias:
            from unrealsdk import make_struct
            rot = pc.Rotation
            before = (rot.Pitch + 32768) % 65536 - 32768
            target = min(16384, max(-16384, before + bias - self.view_bias))
            if target != before:
                requested = make_struct('Rotator', Pitch=target, Yaw=rot.Yaw, Roll=rot.Roll)
                pc.SetRotation(requested)
                if (pc.Rotation.Pitch - before) % 65536 == 0:
                    # Actor.SetRotation can decline the move. Only the local
                    # controller's view rotator needs updating here.
                    pc.Rotation = requested
                after = (pc.Rotation.Pitch + 32768) % 65536 - 32768
                self.view_bias += after - before
        # View rotation is also transmitted to the listen server. Apply only
        # the remaining angle to the shot, including at the pitch limits.
        self.pitch -= self.view_bias
        if not zooming and not calibrated:
            self.pitch = max(0, self.pitch)
        if self.log and zoom_state == 2 and self.view_transition is None:
            key = framing, self.viewport
            if key not in self.reported:
                self.reported.add(key)
                self.log(f'Portrait ADS: {framing}, view {self.view_bias * 360 / 65536:.2f}°, '
                         f'shot {self.pitch * 360 / 65536:.2f}°.')
        # A shot can arrive between the zoom input and the next camera tick.
        # Its correction follows the rotation already applied, in either mode.
        pri = pc.PlayerReplicationInfo
        if int(pc.WorldInfo.NetMode) == NET_CLIENT and pri is not None:
            state = [self.token, int(pri.PlayerID), self.pitch]
            if state != self.published:
                pending = self.local_file.with_suffix('.tmp')
                pending.write_text(json.dumps(state), encoding='ascii')
                pending.replace(self.local_file)
                self.published = state

    def pitch_for(self, pc, scoped=False):
        if pc.IsLocalPlayerController():
            return self.pitch
        if int(pc.WorldInfo.NetMode) != NET_LISTEN_SERVER or pc.PlayerReplicationInfo is None:
            return 0
        # Zoom transitions can change the residual on consecutive shots. The
        # guest replaces the file atomically and the host reads it at fire time.
        try:
            peer = json.loads(self.peer_file.read_text(encoding='ascii'))
        except (OSError, ValueError):
            return 0
        if isinstance(peer, list) and len(peer) in (3, 4):
            token, player_id, pitch = peer[:3]
            if scoped and len(peer) == 4:  # Previous guests published one pitch per mode.
                pitch = peer[3]
            if (token == self.token and player_id == int(pc.PlayerReplicationInfo.PlayerID)
                    and type(pitch) is int and -16384 < pitch < 16384):
                return pitch
        return 0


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
    if os.name=='nt' and (config.get('automatic') or display_size):
        trace=Path('Z:'+config['player'].replace('/','\\'))/('borderlands-goty-lan.log' if goty else 'bl2-lan.log')

    def log(message, *, reset=False):
        if trace is None:return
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
    hip_aim = None
    if display_size:
        from unrealsdk import make_struct
        from unrealsdk.hooks import Block, Type

        state_path = trace.parent if trace is not None else Path(config['player'])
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

        if config.get('portrait_hip_aim') and not horizontal:
            from unrealsdk import find_class
            from unrealsdk.hooks import Unset, prevent_hooking_direct_calls

            hip_aim = PortraitHipAim(state_path, config, log=log)
            reported_players = set()
            firing_pawn = None
            pending_pitch = 0

            def raised_rotation(native, pitch):
                signed_pitch = (native.Pitch + 32768) % 65536 - 32768
                return make_struct('Rotator', Pitch=min(16384, max(-16384, signed_pitch + pitch)),
                                   Yaw=native.Yaw, Roll=native.Roll)

            @hook('Engine.Pawn:GetBaseAimRotation', Type.PRE)
            def align_base_aim(pawn, args, ret, func):
                nonlocal pending_pitch
                if not pending_pitch or pawn != firing_pawn:
                    return
                with prevent_hooking_direct_calls():
                    native = func() if ret is Unset else ret
                angle = raised_rotation(native, pending_pitch)
                pending_pitch = 0
                return Block, angle

            @hook('WillowGame.WillowPlayerController:GetAdjustedAimFor', Type.PRE)
            def align_portrait_shot(pc, args, ret, func):
                nonlocal firing_pawn, pending_pitch
                pawn = pc.Pawn
                if (pawn is None or args.W is None
                        or pawn.Weapon != args.W
                        or pc.bBehindView or pc.bCinematicMode or pc.bUIPlaneFOV
                        or not pawn.Class._inherits(find_class('WillowPlayerPawn'))):
                    return
                scoped = int(args.W.ZoomState) != 0
                pitch = hip_aim.pitch_for(pc, scoped)
                if not pitch:
                    return
                # Correct the first-person ray before the native accuracy roll and target trace.
                # A server-side path may supply its own rotation without calling the pawn.
                previous = firing_pawn, pending_pitch
                firing_pawn, pending_pitch = pawn, pitch
                try:
                    with prevent_hooking_direct_calls():
                        native = func(args.W, args.StartFireLoc) if ret is Unset else ret
                    aimed = raised_rotation(native, pending_pitch) if pending_pitch else native
                finally:
                    firing_pawn, pending_pitch = previous
                pri = pc.PlayerReplicationInfo
                player_id = int(pri.PlayerID) if pri is not None else None
                if (player_id, scoped) not in reported_players:
                    mode = 'scope' if scoped else 'hip-fire'
                    log(f'Portrait {mode}: player {player_id}, shot correction {pitch * 360 / 65536:+.2f} degrees.')
                    reported_players.add((player_id, scoped))
                return Block, aimed

            @hook('WillowGame.WillowHUD:PostRender', Type.PRE)
            def frame_sights(hud, args, ret, func):
                pc = hud.PlayerOwner
                if pc is not None and pc.WorldInfo is not None and pc.IsLocalPlayerController():
                    # The HUD runs after native player input and has the projection
                    # for this frame. Fall back to the controller tick without a HUD.
                    hip_aim.measure_scope(hud)
                    hip_aim.sample(pc, viewport_size)
                    hip_aim.last_hud_frame = time.monotonic()

            argument_hooks.extend((align_base_aim, align_portrait_shot, frame_sights))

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

    prepare_sight = None
    if goty and (config.get('vertical_scope') or hip_aim is not None):
        from unrealsdk.hooks import Block, Type, Unset, prevent_hooking_direct_calls

        reported_zoom = False
        active_zoom = None

        previous_sight = None
        next_sight_check = 0

        def prepare_template(template, pc):
            if template is None or str(template.Name) != 'fx_part_All_Round_GunScopes':
                return
            weapon = getattr(pc.Pawn, 'Weapon', None)
            if hip_aim is not None and weapon is not None:
                # The actual spawn also covers sights which trigger the
                # particle indirectly, and equipping while already zoomed.
                hip_aim.round_optic = (weapon, weapon.DefinitionData.SightPartDefinition)
            height_factor = 1.0
            if config.get('portrait_resolution'):
                w, h = viewport_size(pc)
                if w > 0 and h > 0:
                    tile_w, tile_h = display_size
                    height_factor = min(1.0, h * tile_w / (w * tile_h))
            count = resize_round_scope(template, height_factor) if config.get('vertical_scope') else 0
            if count:
                log(f'Portrait scope: resized {count} round sight distributions; height/width={height_factor:.3f}.')
            if hip_aim is not None:
                center_round_scope(template, height_factor)

        def prepare_sight(pc):
            nonlocal previous_sight, next_sight_check
            now = time.monotonic()
            if now < next_sight_check:
                return
            next_sight_check = now + 0.25
            weapon = getattr(pc.Pawn, 'Weapon', None)
            sight = weapon.DefinitionData.SightPartDefinition if weapon else None
            equipped = (weapon, sight)
            if equipped != previous_sight:
                if sight is not None:
                    for behavior in sight.WeaponBehaviors.OnZoomIn:
                        prepare_template(getattr(behavior, 'ParticleSystem', None), pc)
                previous_sight = equipped

        @hook('WillowGame.WillowPlayerController:ShowScreenParticle', Type.PRE)
        def size_scope(obj, args, ret, func):
            if obj.IsLocalPlayerController():
                prepare_template(args.Template, obj)

        @hook('WillowGame.WillowWeapon:AdjustFOVAngle', Type.PRE)
        def scope_zoom(weapon, args, ret, func):
            nonlocal reported_zoom, active_zoom
            pc = get_pc()
            if pc is None or pc.Pawn is None:
                active_zoom = None
                return
            equipped = (pc, pc.Pawn.Weapon)
            if active_zoom != equipped:
                active_zoom = None
            if equipped[1] != weapon:
                return
            if pc.bBehindView or pc.bCinematicMode or pc.bUIPlaneFOV or pc.ViewTarget not in (None, pc, pc.Pawn):
                active_zoom = None
                return
            if active_zoom is None:
                # The weapon can start narrowing its lens before the controller
                # reports IsZoomed. Apply the same FOV curve from its first frame.
                opening = int(weapon.ZoomState) in (1, 2)
                if not opening and not pc.IsZoomed():
                    return
                known_round = (hip_aim is not None
                               and hip_aim.round_optic == (weapon, weapon.DefinitionData.SightPartDefinition))
                if not weapon.IsScoped() and not (opening and known_round):
                    return
            base = args.FOVAngle
            with prevent_hooking_direct_calls():
                aimed = func(base) if ret is Unset else ret
            if isinstance(aimed, (float, int)) and 0 < aimed < base < 180:
                adjusted = min(base, aimed + 20)
                # IsZoomed can clear before the native lens reaches base FOV.
                # Follow this lens through release to avoid a second zoom-in.
                active_zoom = equipped
                if not reported_zoom and base - aimed >= 5:
                    log(f'Portrait scope: weapon FOV {aimed:.1f} -> {adjusted:.1f} (unzoomed {base:.1f}).')
                    reported_zoom = True
                return Block, adjusted
            active_zoom = None
            return Block, aimed

        argument_hooks.append(size_scope)
        if config.get('vertical_scope'):
            argument_hooks.append(scope_zoom)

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
                    session.guest_menu.selected(tag)

            @hook('WillowGame.WillowGFxMenuLobby2:extCharacterSelected', Type.POST)
            def character_selected(obj, args, ret, func):
                session.guest_menu.selected('extCharacterSelected')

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
    next_error=0

    @hook('Engine.PlayerController:PlayerTick')
    def tick(obj,args,ret,func):
        nonlocal next_error, initial_world_fov
        try:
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
                if prepare_sight is not None:
                    prepare_sight(pc)
                if hip_aim is not None and time.monotonic() - hip_aim.last_hud_frame > .25:
                    hip_aim.sample(pc, viewport_size)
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
    elif display_size or camera:
        if video:
            log(f'{video.label} display enabled.', reset=True)
        mod.enable()
    return mod


if os.name=='nt':
    mod=load()
