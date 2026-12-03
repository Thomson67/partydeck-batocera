"""Companion loaded by Willow SDK in the private game overlay, never solo."""
from pathlib import Path
from ipaddress import IPv4Address
import json
import os
import re
import time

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
        if not host_ready(self.config):return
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


def host_ready(config):
    try:ready=json.loads(Path(config['host_marker']).read_text())
    except (OSError,ValueError):return False
    return (isinstance(ready,dict) and ready.get('token')==config['token']
            and ready.get('ready') is True and ready.get('port')==config['port'])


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
        if not can_join or self.menu_world()!=world or not host_ready(self.config):return
        self.browser_opened=True
        self.log(f'Host UDP endpoint verified; opening the native LAN browser (NetMode={int(world.NetMode)}).')
        menu.ShowLanBrowser()


class Session:
    def __init__(self, config, now=time.monotonic, log=lambda message: None):
        self.config=config
        self.now=now
        self.log=log
        self.next_tick=0
        self.attempts=0
        self.joined=False
        self.client_mode=False
        self.deadline=None
        self.expired=False

    def tick(self, pc, world):
        c=self.config
        if not c.get('automatic') or pc is None or world is None:return
        if c['index']+1==c['host_player']:return
        # Notice a connection even during the retry delay. A short visit to
        # NM_Client is enough to stop automatic retries after a disconnect.
        client_mode=int(world.NetMode)==NET_CLIENT
        if client_mode!=self.client_mode:
            self.log('Entered client mode.' if client_mode else 'Left client mode.')
            self.client_mode=client_mode
        if self.joined or client_mode:
            self.joined=True
            return
        now=self.now()
        if now<self.next_tick:return
        self.next_tick=now+1
        path=Path(c['host_marker'])
        try:ready=json.loads(path.read_text())
        except (OSError,ValueError):return
        if (not isinstance(ready,dict) or ready.get('token')!=c['token']
                or not ready.get('ready') or ready.get('port')!=c['port']):return
        try:host_address=IPv4Address(ready.get('address'))
        except (ValueError,TypeError):return
        if host_address.is_unspecified or host_address.is_multicast:return
        if c.get('kind') == GOTY:
            at_menu = pc.Pawn is None or getattr(world, 'bIsMenuLevel', False)
            if str(host_address) != '127.0.0.1' or int(world.NetMode) != NET_STANDALONE or not at_menu:
                return
        elif host_address.is_loopback:
            return
        if self.deadline is None:
            self.deadline=now+120
            self.log(f'Host UDP endpoint verified: {host_address}:{c["port"]}.')
        if now>=self.deadline or self.attempts>=6:
            if not self.expired:
                self.log('Automatic join attempts ended without entering client mode.')
                self.expired=True
            return
        self.next_tick=now+20
        self.attempts+=1
        address=f'{host_address}:{c["port"]}'
        self.log(f'Automatic join attempt {self.attempts}: ClientTravel {address}.')
        # Invoke the local player's network travel directly from the menu.
        pc.ClientTravel(address,TRAVEL_ABSOLUTE,False)
        if c.get('kind') == GOTY:
            self.log('ClientTravel returned; waiting to enter client mode.')


class GotyHost:
    """Keep the native save selection and make its loaded map a listen server."""
    PLAYABLE_DELAY = 5

    def __init__(self, marker, log, now=time.monotonic):
        self.marker = marker
        self.log = log
        self.now = now
        self.next_tick = 0
        self.travel_map = None
        self.travel_world_time = None
        self.travel_completed = False
        self.listening = False
        self.playable_map = None
        self.playable_since = 0

    def tick(self, pc, world):
        now = self.now()
        if now < self.next_tick:
            return
        self.next_tick = now + 1
        playing = (pc.Pawn is not None and world.Game is not None
                   and not getattr(world, 'bIsMenuLevel', False))
        # A new character is possessed before the bus sequence gives control
        # back to the player. Reloading the map then can interrupt that sequence.
        controllable = (playing and not getattr(pc, 'bCinematicMode', False)
                        and not getattr(pc, 'bIgnoreMoveInput', False))
        mode = int(world.NetMode)
        pending_travel = bool(getattr(world, 'NextURL', ''))
        world_time = getattr(world, 'TimeSeconds', None)
        if (not self.travel_completed and playing and mode == NET_LISTEN_SERVER and not pending_travel
                and self.travel_world_time is not None and world_time is not None
                and world_time < self.travel_world_time
                and str(world.GetMapName(False)) == self.travel_map):
            self.travel_completed = True
        local_url = getattr(world, 'GetLocalURL', None)
        url_options = str(local_url()).casefold().split('?')[1:] if playing and local_url else ()
        lan_setting = None
        for option in url_options:
            name, _, value = option.partition('=')
            if name == 'bislanmatch':
                lan_setting = value
        lan_map = self.travel_completed if lan_setting is None else lan_setting in ('', '1', 'true')
        # A native listen world can be an online session. Only signal guests
        # after seeing the LAN option or the map reload we requested.
        listening = (playing and mode == NET_LISTEN_SERVER and lan_map
                     and not pending_travel and (self.listening or controllable))
        if listening != self.listening:
            if listening:
                self.marker.touch()
                self.log('Campaign is listening.')
            else:
                self.marker.unlink(missing_ok=True)
            self.listening = listening
        if (not controllable or mode not in (NET_STANDALONE, NET_LISTEN_SERVER)
                or pending_travel or listening or self.travel_map is not None):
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
        self.travel_map = map_name
        self.travel_world_time = world_time
        url = f'{map_name}?listen?bIsLanMatch=1'
        self.log(f'Opening the selected campaign in LAN: {url}.')
        # Relative travel retains the native campaign URL options.
        world.ServerTravel(url, False)


def load():
    from mods_base import build_mod, get_pc, hook
    from unrealsdk import logging
    config_path=Path(__file__).parent.parent/'partydeck_session.json'
    try:config=json.loads(config_path.read_text())
    except (OSError,ValueError):config={}
    trace=None
    goty=config.get('kind') == GOTY
    if os.name=='nt' and config.get('automatic'):
        trace=Path('Z:'+config['player'].replace('/','\\'))/('borderlands-goty-lan.log' if goty else 'bl2-lan.log')

    def log(message, *, reset=False):
        if trace is None:return
        try:
            with trace.open('w' if reset else 'a',encoding='utf-8') as stream:
                stream.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {message}\n')
        except OSError as error:
            logging.error(f'Windows Party LAN log: {error}')

    native_trace=None
    native_join=None
    argument_hooks=[]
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
    session=Session(config,log=log)
    goty_host = None
    if goty and trace is not None and config['index']+1==config['host_player']:
        goty_host = GotyHost(trace.with_name(f'autoconnect-listen-{config["token"]}'), log)
    next_error=0

    @hook('Engine.PlayerController:PlayerTick')
    def tick(obj,args,ret,func):
        nonlocal next_error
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
                if goty_host is not None:
                    goty_host.tick(pc,pc.WorldInfo)
                else:
                    session.tick(pc,pc.WorldInfo)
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
    return mod


if os.name=='nt':
    mod=load()
