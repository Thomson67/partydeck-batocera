"""Controller-first public directory. A launch invitation lives for one process tree."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import subprocess
import time

import partydeck_bo3 as bo3
import partydeck_bo3_online as ezz
import partydeck_fh2 as fh2
import partydeck_fh2_online as net
from partydeck_fh2_playit import Pairing, paired as playit_paired
from partydeck_catalog import is_rom
from partydeck_couch import App, context_hints, control_label, fh2_ai_fields, label_value, tab_title
from partydeck_game_guide import GameGuide
from partydeck_i18n import tr
from partydeck_profiles import atomic_write, profile_path, stored_profile


@dataclass
class Source:
    title: str
    rom: Path | None
    rooms: net.Browser | ezz.Browser
    adapter: str = fh2.ADAPTER


@dataclass
class Host:
    game: Source
    activity: str
    publish: bool
    rules: dict
    row: int = 0
    rule_row: int | None = None
    paired: bool = False
    ticket: object = None


@dataclass(frozen=True)
class Invitation:
    game: Source
    activity: str
    server: str = ''
    publish: bool = False
    rules: dict | None = None


def sources(model, preferred=None):
    """One query per directory, shared between the game, all-games and favorites tabs."""
    linked = {}
    for rom in ([preferred] if preferred is not None else model.library_entries):
        if not is_rom(rom):
            continue
        profile = stored_profile(model.base, rom)
        adapter = profile.get('adapter')
        if adapter in (fh2.ADAPTER, bo3.ADAPTER):
            linked.setdefault(adapter, (rom, profile))
            if len(linked) == 2:
                break
    for adapter in (fh2.ADAPTER, bo3.ADAPTER):
        if adapter not in linked:
            continue
        rom, profile = linked[adapter]
        path = profile_path(model.base, rom)
        if adapter == fh2.ADAPTER:
            area = model.base / 'runtime' / path.stem / 'j1/fh2'
            options = profile[fh2.ADAPTER]
            yield Source('Forza Horizon 2', rom, net.Browser(area, options))
        else:
            rooms = ezz.Browser(model.base / 'online-bo3' / path.name, profile['bo3']['names'])
            yield Source('Black Ops III', rom, rooms, adapter)
    if linked:
        return
    if preferred is not None:
        raise ValueError(tr('Jeu introuvable'))
    # Public sessions remain discoverable before the user links a game.
    yield Source('Forza Horizon 2', None, net.Browser(model.base / 'unlinked', fh2.defaults()))


def filter_rows():
    """First choice always disables that criterion. Labels follow the current locale."""
    return (
        ('source', tr('Annuaire'), {'': tr('Toutes les sources'), 'partydeck': tr('PartyDeck uniquement'),
                                   'ezz': tr('Ezz uniquement')}),
        ('players', tr('Joueurs humains'), {'': tr('Tous'), 'playing': tr('Avec des joueurs'),
                                           'empty': tr('Sans joueur')}),
        ('seats', tr('Places disponibles'), {'': tr('Tous'), 'free': tr('Au moins une place libre')}),
        ('access', tr('Accès au salon'), {'': tr('Tous'), 'open': tr('Sans mot de passe'),
                                         'locked': tr('Protégé')}),
        ('ping', tr('Latence maximale'), {'': tr('Sans limite'), **{n: f'≤ {n} ms' for n in (50, 100, 150, 200)}}),
        ('mods', tr('Contenu BOIII'), {'': tr('Tous'), 'vanilla': tr('Sans mod annoncé'),
                                     'modded': tr('Avec mod ou carte Workshop')}),
    )


def matches_room(game, address, filters):
    """Use directory membership, never a server's display name, favorite flag or manual address."""
    if not filters:
        return True
    bo = game.adapter == bo3.ADAPTER
    rooms = game.rooms
    info = rooms.stats.get(address)
    if filters.get('source') == 'partydeck':
        if address not in rooms.public:
            return False
    if filters.get('source') == 'ezz':
        if not bo or not info or address in rooms.public or (rooms.busy and address not in rooms.updated):
            return False
    if not info:
        return filters.keys() == {'source'}
    if isinstance(info, ezz.Party):
        # A host is present. Neither free seats nor guest latency are known.
        return (not filters.get('ping') and not filters.get('seats') and filters.get('access') != 'locked'
                and filters.get('players') != 'empty'
                and (not filters.get('mods') or info.mod == (filters['mods'] == 'modded')))
    humans = info.players if bo else info.free + (info.trip or 0)
    if filters.get('players') and (humans > 0) != (filters['players'] == 'playing'):
        return False
    if filters.get('seats') and humans + (info.bots if bo else 0) >= info.capacity:
        return False
    if filters.get('access') and bool(info.locked if bo else info.salt) != (filters['access'] == 'locked'):
        return False
    if filters.get('ping') and info.ms > filters['ping']:
        return False
    if filters.get('mods') and (not bo or bool(info.mod) != (filters['mods'] == 'modded')):
        return False
    return True


def room_title(address, info=None):
    if info and info.room_name:
        return info.room_name
    host = address.rpartition(':')[0]
    if net.tunnel(address):
        return host.partition('.')[0].replace('-', ' ').title()
    return host


def favorite(base, rom, address):
    """Change only the favorites list, preserving ES overrides and the saved launch mode."""
    path = profile_path(base, rom)
    if path.is_symlink():
        raise ValueError(tr('Le profil est un lien symbolique : {p0}', p0=path))
    raw = path.read_bytes()
    data = json.loads(raw)
    if data.get('adapter') != fh2.ADAPTER or data.get('rom') != str(rom):
        raise ValueError(tr('Réglages FH2 invalides.'))
    values = fh2.validate(data['fh2'])['favorites']
    if address in values:
        values.remove(address)
    elif len(values) >= net.MAX_FAVORITES:
        raise ValueError(tr('FH2 · Vous pouvez garder 16 favoris.'))
    else:
        values.append(fh2.server_address(address))
    data['fh2']['favorites'] = values
    if path.read_bytes() != raw:
        raise ValueError(tr('Le profil a changé. Rouvrez PartyDeck Online.'))
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    return values


def host_path(base, rom):
    return base / 'online-host' / profile_path(base, rom).name


def host_options(base, game):
    """Keep the last hosted lobby separate from the saved guest address and defaults."""
    if game.rom:
        path = host_path(base, game.rom)
        try:
            if (not path.parent.is_symlink() and not path.is_symlink()
                    and path.is_file() and path.stat().st_size <= 4096):
                values = json.loads(path.read_text(encoding='utf-8'))
                if isinstance(values, dict):
                    values.setdefault('room_name', game.rooms.options['room_name'])
                if isinstance(values, dict) and values.keys() == {'online_activity', 'publish', *fh2.ONLINE_RULES}:
                    return fh2.validate(values)
        except (OSError, ValueError, TypeError, RecursionError):
            pass
    return game.rooms.options


def remember_host(base, invitation):
    # The launch ticket, selected guest address and playit association never go here.
    path = host_path(base, invitation.game.rom)
    values = dict(online_activity=invitation.activity, publish=invitation.publish,
                  **fh2.server_rules(invitation.rules))
    fh2.validate(values)
    try:
        if path.parent.is_symlink():
            raise ValueError
        atomic_write(path, json.dumps(values, indent=2) + '\n')
    except (OSError, ValueError) as error:
        # Preferences are optional. A read-only profile must still be able to host.
        print('PartyDeck Online · host preferences not saved ·', type(error).__name__, flush=True)


def launch(base, rom=None):
    app = Online(base, rom=rom)
    try:
        while app.run():
            panel = app.dedicated
            if not panel or not panel.service or not app.invitation or app.invitation.activity != 'owner':
                return launch_selection(base, app)
            # Keep ownership of the server across the game, including a return to the panel.
            from partydeck_bo3_dedicated import owner_ticket
            game = panel.game
            digest = profile_path(base, game.rom).stem
            profile = stored_profile(base, game.rom)
            if not is_rom(game.rom) or profile.get('adapter') != bo3.ADAPTER:
                raise ValueError(tr('Jeu introuvable'))
            with owner_ticket(panel.cfg) as ticket:
                env = dict(os.environ, PARTYDECK_STARTUP_CHECKED='1')
                env.pop(fh2.HOST_REQUEST, None)
                env.pop(fh2.JOIN_REQUEST, None)
                env[ezz.REQUEST] = '/'.join((digest, 'owner', ticket))
                result = subprocess.run([str(base/'windows-party'), 'party', str(game.rom), '1',
                                         profile['split'], 'auto'], env=env)
            app = Online(base, rom=game.rom)
            app.open_host()
            app.selection = (app.filter-1, '@dedicated')
            panel.game = app.selected_source()
            app.dedicated = panel
            if result.returncode:
                panel.message = tr('Le jeu a quitté. Vérifiez le serveur avant de réessayer.')
        return 0
    finally:
        if app.dedicated:
            app.dedicated.close()


def launch_selection(base, app):
    launcher = str(base / 'windows-party')
    if app.configure_game:
        os.execv(launcher, [launcher, 'configurer'])
        return 0
    invitation = app.invitation
    rom = invitation.game.rom
    profile = stored_profile(base, rom)
    if not is_rom(rom) or profile.get('adapter') != invitation.game.adapter:
        raise ValueError(tr('Jeu introuvable'))
    # Both the main launcher and J1's Wine helper resolve the same per-game invitation.
    env = os.environ.copy()
    digest = profile_path(base, rom).stem
    env.pop(ezz.REQUEST, None)
    if invitation.game.adapter == bo3.ADAPTER:
        env.pop(fh2.HOST_REQUEST, None)
        env.pop(fh2.JOIN_REQUEST, None)
        action, server = ezz.selection(invitation.activity, invitation.server)
        if action.startswith('host-') and not invitation.publish:
            raise ValueError(tr('BO3 · Sélection Online invalide.'))
        env[ezz.REQUEST] = '/'.join((digest, action, server))
        os.execve(launcher, [launcher, 'party', str(rom), '1', profile['split'], 'auto'], env)
        return 0
    from partydeck_fh2_lock import handoff
    if invitation.server:
        env.pop(fh2.HOST_REQUEST, None)
        info = invitation.game.rooms.stats.get(invitation.server)
        destination = net.guest_address(invitation.server, info)
        env[fh2.JOIN_REQUEST] = '/'.join((digest, invitation.activity, destination))
    else:
        if profile['fh2']['directory'] != invitation.game.rooms.options['directory']:
            raise ValueError(tr('Le profil a changé. Rouvrez PartyDeck Online.'))
        env.pop(fh2.JOIN_REQUEST, None)
        visibility = 'public' if invitation.publish else 'unlisted'
        request = [digest, invitation.activity, visibility]
        if invitation.rules is not None:
            request.append(json.dumps(fh2.server_rules(invitation.rules), separators=(',', ':')))
            remember_host(base, invitation)
        env[fh2.HOST_REQUEST] = '/'.join(request)
    handoff(env, digest, app.room_ticket, bool(invitation.server))
    os.execve(launcher, [launcher, 'party', str(rom), '1', profile['split'], profile['input']], env)
    return 0


INK = (11, 17, 29)
SURFACE = (23, 33, 50)
LINE = (49, 65, 87)
MUTED = (157, 177, 201)
WHITE = (244, 248, 255)
MINT = (86, 237, 199)
GOLD = (255, 201, 90)


class Online(App):
    def __init__(self, base, windowed=False, rom=None):
        super().__init__(base, windowed=windowed)
        self.pads.online_shortcuts = True
        self.pg.display.set_caption('PartyDeck Online')
        self.fonts.update({n: self.pg.font.SysFont('DejaVu Sans', n, bold=True) for n in (19, 21, 23, 27, 35, 44)})
        self.games = list(sources(self.model, rom))
        bo = next((game for game in self.games if game.adapter == bo3.ADAPTER), None)
        self.bo_voice = ezz.read_voice(bo.rooms.path) if bo else None
        self.filter = 1 if rom is not None else 0
        self.bo_mode = 'all'
        self.bo_menu = False
        self.bo_confirm = None
        self.bo_room = None
        self.dedicated = None
        self.filters = {}
        self.filter_draft = None
        self.filter_row = 0
        self.search_pressed = None
        self.host = None
        self.selection = None
        self.choices = {}
        self.invitation = None
        self.configure_game = False
        self.scenery = self.landscape()
        self.city = self.skyline()
        self.select_first()

    def has_guide(self):
        return self.guide is not None

    def open_guide(self):
        game = self.host.game if self.host else self.selected_source()
        self.guide = GameGuide(self.pg, {'adapter': game.adapter, 'play_mode': 'online'}, tab_title)
        if self.dedicated:
            self.guide.online_page = len(self.guide.online_pages)-1
        if self.host:
            self.guide.online_page = 2 if self.host.rule_row is not None else 1

    def edit_online_name(self):
        game = self.host.game if self.host else self.selected_source()
        if game.adapter != bo3.ADAPTER:
            return super().edit_online_name()
        from partydeck_profiles import checked_online_name, save_online_name

        def remember(text):
            name = checked_online_name(text)
            alias = ezz.game_name(name)
            if name and not alias:
                raise ValueError(tr('BOIII demande au moins un caractère compatible avec son alphabet latin.'))
            self.online_name = save_online_name(self.model.base, name)
            self.toast(tr('Pseudo BOIII · {p0}', p0=alias) if alias else tr('Nom habituel de BOIII rétabli.'))
        self.edit(tr('Pseudo en ligne · 15 caractères maximum · Vide pour garder le nom de BOIII'),
                  self.online_name, remember)

    def layout_x(self, x):
        return round(x * self.canvas.get_width() / 1440)

    def close_fh2_panel(self):
        for source in self.games:
            source.rooms.closed.set()
        super().close_fh2_panel()

    def items(self, filters=None):
        if self.bo_menu:
            keys = (('visibility', 'dedicated', 'name', *ezz.HOST_MODES) if self.bo_public
                    else ('visibility', 'dedicated', *ezz.NATIVE))
            return [(self.filter-1, '@'+key) for key in keys]
        if filters is None:
            filters = self.filters
        result = []
        for n, game in enumerate(self.games):
            if self.filter not in (0, n+1, len(self.games)+1):
                continue
            if game.adapter == bo3.ADAPTER and self.filter == n+1:
                result.append((n, '@options'))
            for addr in game.rooms.addresses:
                if not matches_room(game, addr, filters):
                    continue
                if game.adapter == bo3.ADAPTER and self.filter == n+1 and self.bo_mode != 'all':
                    info = game.rooms.stats.get(addr)
                    if not info or info.mode != self.bo_mode:
                        continue
                if self.filter <= len(self.games) or addr in game.rooms.favorites:
                    result.append((n, addr))
        return result

    def select_first(self):
        rows = self.items()
        if self.selection not in rows:
            self.selection = rows[0] if rows else None

    def join_owner(self, game):
        self.invitation = Invitation(game, 'owner')
        self.launch_pending = True
        self.storage_job('launch')

    def poll_rooms(self):
        changed = self.dedicated.poll(self) if self.dedicated else False
        # A tap refreshes. Holding the same button opens local filters without a network request.
        if self.search_pressed is not None:
            held = 'search' in self.pads.previous
            if not held or time.monotonic() - self.search_pressed >= .55:
                self.search_pressed = None
                self.action('filters' if held else 'search')
                changed = True
        for source in self.games:
            if not source.rooms.pending.empty():
                source.rooms.poll()
                changed = True
        if changed:
            self.select_first()
        return changed

    def filter_action(self, action):
        rows = filter_rows()
        if action in ('back', 'filters'):
            self.filter_draft = None
        elif action in ('up', 'down'):
            self.filter_row = (self.filter_row + (1 if action == 'down' else -1)) % len(rows)
        elif action in ('left', 'right'):
            key, _, options = rows[self.filter_row]
            keys = list(options)
            index = keys.index(self.filter_draft.get(key, ''))
            value = keys[(index + (1 if action == 'right' else -1)) % len(keys)]
            if value:
                self.filter_draft[key] = value
            else:
                self.filter_draft.pop(key, None)
        elif action == 'save':
            self.filter_draft.clear()
        elif action in ('ok', 'launch'):
            self.filters = self.filter_draft
            self.filter_draft = None
            self.select_first()

    def selected_source(self):
        index = self.selection[0] if self.selection else max(0, self.filter-1)
        return self.games[index if index < len(self.games) else 0]

    def activity(self):
        if self.selection in self.choices:
            return self.choices[self.selection]
        if self.selection:
            return net.suggested_activity(self.selected_source().rooms.stats.get(self.selection[1]))
        return 'freeroam'

    def add_address(self, text):
        game = self.selected_source()
        if game.adapter == bo3.ADAPTER:
            address = ezz.address(text.strip())
        else:
            address = fh2.server_address(text)
        if not address:
            return
        if not matches_room(game, address, self.filters):
            raise ValueError(tr('Adresse masquée par les filtres. Réinitialisez-les pour la saisir.'))
        if game.adapter == bo3.ADAPTER:
            self.bo_mode = 'all'
        game.rooms.options['server'] = address
        game.rooms.rebuild()
        self.filter = self.games.index(game)+1
        self.selection = (self.filter-1, address)
        if game.adapter == fh2.ADAPTER:
            game.rooms.refresh()

    @property
    def bo_public(self):
        return bool(self.bo_room and self.bo_room['public'])

    def save_bo_host(self):
        from partydeck_bo3_host import write_settings
        path = self.games[self.filter-1].rooms.path.with_suffix('.host.json')
        try:
            write_settings(path, self.bo_room)
        except (OSError, ValueError):
            self.toast(tr('Impossible de mémoriser les réglages d’hébergement.'))

    def confirm_host(self, name, mode, description, detail, start):
        # A saved choice never grants permission to advertise or open a port.
        self.bo_confirm = (name, mode, description, detail, start)
        self.bo_confirm_visible = False

    def launch_bo(self, invitation):
        self.invitation = invitation
        self.launch_pending = True
        self.storage_job('launch')

    def open_host(self):
        game = self.selected_source()
        if game.adapter == bo3.ADAPTER:
            from partydeck_bo3_host import lobby_settings
            self.before_menu = self.filter, self.selection
            self.filter = self.games.index(game)+1
            self.bo_menu = True
            self.bo_room = lobby_settings(game.rooms.path)
            focus = 'dedicated' if self.bo_room['dedicated'] else self.bo_room['mode']
            self.selection = (self.filter-1, '@'+(focus or 'visibility'))
            self.select_first()
            return
        options = host_options(self.model.base, game)
        self.host = Host(game, options['online_activity'], options['publish'], fh2.server_rules(options))
        if game.rom:
            self.host.paired = playit_paired(self.agent_path())

    def agent_path(self):
        base = self.model.base
        return base / 'fh2-playit' / profile_path(base, self.host.game.rom).name

    def open_pairing(self):
        self.fh2_link = Pairing(self.agent_path())
        if self.fh2_link.state == 'initial':
            self.fh2_link.start()

    def rule_action(self, action):
        host = self.host
        rows = fh2_ai_fields(host.rules, online=True)
        i = host.rule_row
        if action == 'back' or (action == 'ok' and i == len(rows)):
            host.rule_row = None
        elif action in ('up', 'down'):
            host.rule_row = (i + (1 if action == 'down' else -1)) % (len(rows) + 1)
        elif i < len(rows) and action in ('ok', 'left', 'right'):
            field, _, values = rows[i]
            key = field.removeprefix('fh2.')
            index = values.index(host.rules[key])
            host.rules[key] = values[(index + (-1 if action == 'left' else 1)) % len(values)]

    def host_action(self, action):
        host = self.host
        if self.fh2_link:
            if action == 'back' or (action == 'ok' and self.fh2_link.state == 'linked'):
                # Close just the QR dialog, leaving the room browser alive.
                super().close_fh2_panel()
                host.paired = playit_paired(self.agent_path())
            elif action == 'ok':
                self.fh2_link.start()
            return
        if host.rule_row is not None and action not in ('launch', 'save'):
            self.rule_action(action)
            return
        if action in ('back', 'guide', 'next', 'prev'):
            self.host = None
            if action in ('next', 'prev'):
                self.filter = 0 if action == 'next' else len(self.games)+1
                self.select_first()
            return
        if not host.game.rom:
            if action in ('ok', 'launch'):
                self.configure_game = self.accepted = True
                self.running = False
            return
        if action in ('up', 'down'):
            host.row = (host.row + (1 if action == 'down' else -1)) % 6
        elif action == 'save':
            self.open_pairing()
        elif action == 'launch' or (action == 'ok' and host.row == 5):
            if not is_rom(host.game.rom):
                self.toast(tr('Jeu introuvable'))
            elif not playit_paired(self.agent_path()):
                host.paired = False
                self.open_pairing()
            else:
                self.room_ticket = host.ticket
                self.invitation = Invitation(host.game, host.activity, publish=host.publish, rules=host.rules.copy())
                self.launch_pending = True
                self.storage_job('launch')
        elif action in ('left', 'right', 'ok'):
            if host.row == 0:
                host.activity = 'roadtrip' if host.activity == 'freeroam' else 'freeroam'
            elif host.row == 1:
                host.publish = not host.publish
            elif host.row == 2:
                host.rule_row = 0
            elif host.row == 3:
                from partydeck_fh2_lock import derive
                self.room_password(lambda value: setattr(host, 'ticket', derive(value)))
            elif host.row == 4:
                self.edit_room_name(host.rules)

    def action(self, action, held_for=0):
        self.search_pressed = None
        if action == 'quit':
            if self.bo_menu:
                self.save_bo_host()
                if self.dedicated:
                    self.dedicated.save_on_exit(self)
            self.bo_confirm = None
            self.running = False
            self.accepted = False
            return
        if self.bo_confirm:
            if action == 'back':
                self.bo_confirm = None
            elif action in ('ok', 'launch') and self.bo_confirm_visible:
                start = self.bo_confirm[-1]
                self.bo_confirm = None
                start()
            return
        if self.voice_panel is not None:
            self.voice_panel.action(self,action)
            return
        if self.guide is not None:
            super().action('back' if action == 'online_guide' else action, held_for)
            return
        if self.keyboard:
            self.keyboard_action(action)
            return
        if self.launch_error:
            if action in ('ok', 'back'):
                self.launch_error = None
            return
        if self.launch_pending or self.storage_future:
            if action == 'back':
                self.launch_pending = False
                self.room_ticket = None
                self.invitation = None
                self.toast(tr('Lancement annulé.'))
            return
        self.notice_until = 0
        if self.dedicated:
            if action == 'online_guide':
                self.open_guide()
                return
            self.dedicated.action(self, action)
            return
        if self.filter_draft is not None:
            self.filter_action(action)
            return
        if action == 'voice' and not self.fh2_link:
            game = self.host.game if self.host else self.selected_source()
            if game.adapter == bo3.ADAPTER:
                from partydeck_voice_panel import BO3Panel
                self.voice_panel = BO3Panel(self, game.rooms.path)
            else:
                self.open_voice()
            return
        if action == 'online_guide' and not self.fh2_link:
            self.open_guide()
            return
        if action == 'nickname' and not self.fh2_link:
            self.edit_online_name()
            return
        if self.host:
            self.host_action(action)
            return
        self.select_first()
        game = self.selected_source()
        rows = self.items()
        if self.bo_menu and action in ('back', 'guide', 'prev', 'next'):
            self.save_bo_host()
            self.bo_menu = False
            self.filter, self.selection = self.before_menu
            self.select_first()
        elif self.bo_menu and action not in ('up', 'down', 'ok', 'launch'):
            return
        elif action == 'back':
            self.running = False
        elif (action == 'guide' or (action == 'prev' and self.filter == 0)
              or (action == 'next' and self.filter == len(self.games)+1)):
            self.open_host()
        elif action in ('prev', 'next'):
            self.filter += 1 if action == 'next' else -1
            if 0 < self.filter <= len(self.games) and self.games[self.filter-1].adapter == bo3.ADAPTER:
                self.selection = None
            self.select_first()
        elif action in ('up', 'down') and rows:
            i = rows.index(self.selection)
            self.selection = rows[(i + (1 if action == 'down' else -1)) % len(rows)]
        elif action in ('left', 'right') and game.adapter == bo3.ADAPTER:
            self.filter = self.games.index(game)+1
            delta = 1 if action == 'right' else -1
            self.bo_mode = ezz.MODES[(ezz.MODES.index(self.bo_mode) + delta) % len(ezz.MODES)]
            options = self.items()
            self.selection = options[1] if len(options) > 1 else options[0]
        elif action in ('left', 'right') and rows:
            self.choices[self.selection] = 'roadtrip' if self.activity() == 'freeroam' else 'freeroam'
        elif action == 'filters':
            self.filter_draft = self.filters.copy()
            self.filter_row = 0
        elif action == 'search' and 'search' in self.pads.previous and self.input_mode != 'keyboard':
            self.search_pressed = time.monotonic()
        elif action == 'search':
            for source in self.games:
                source.rooms.refresh()
            self.select_first()
        elif action == 'add':
            self.edit(tr('Saisir une adresse'), '', self.add_address)
        elif action in ('ok', 'launch') and not rows and self.filters:
            self.action('filters')
        elif action in ('ok', 'launch') and not game.rom:
            self.configure_game = self.accepted = True
            self.running = False
        elif action == 'save' and rows and game.rom:
            try:
                address = self.selection[1]
                if address.startswith(('@', 'pd:')):
                    return
                values = (game.rooms.toggle(address) if game.adapter == bo3.ADAPTER
                          else favorite(self.model.base, game.rom, address))
                game.rooms.favorites[:] = values
                game.rooms.rebuild()
                self.select_first()
                self.toast(tr('Favori ajouté') if address in values else tr('Favori retiré'))
            except (OSError, ValueError) as error:
                self.toast(str(error))
        elif action in ('ok', 'launch'):
            if not rows:
                if self.filter == len(self.games)+1:
                    self.filter = 0
                    self.select_first()
                else:
                    self.action('search')
                return
            address = self.selection[1]
            if not is_rom(game.rom):
                self.toast(tr('Jeu introuvable'))
                return
            if game.adapter == bo3.ADAPTER:
                if address == '@options':
                    self.open_host()
                    return
                if self.bo_menu:
                    if address == '@dedicated':
                        from partydeck_bo3_host import Panel
                        self.bo_room['dedicated'] = True
                        self.save_bo_host()
                        self.dedicated = Panel(game)
                        return
                    if address == '@visibility':
                        self.bo_room['public'] = not self.bo_public
                        return
                    if address == '@name':
                        self.edit_room_name(self.bo_room)
                        return
                    self.bo_room.update(mode=address[1:], dedicated=False)
                    self.save_bo_host()
                    if self.bo_public:
                        name = self.bo_room['room_name'] or ezz.game_name(self.online_name) or 'Black Ops III'
                        invitation = Invitation(game, 'host-'+address[1:], name, True)
                        self.confirm_host(name, ezz.mode_label(address[1:])+'  ·  '+tr('Sans mot de passe'),
                                          tr('Ce salon sera visible dans l’annuaire PartyDeck.'),
                                          tr('Les invités pourront conserver votre code ami BOIII permanent.'),
                                          lambda: self.launch_bo(invitation))
                        return
                    invitation = Invitation(game, address[1:])
                else:
                    info = game.rooms.stats.get(address)
                    if address in game.rooms.public and isinstance(info, ezz.Party):
                        invitation = Invitation(game, 'friend', address)
                    else:
                        invitation = Invitation(game, ezz.join_action(info), address)
                self.launch_bo(invitation)
                return
            # A quick launch may come before the activity counts have arrived.
            activity = self.activity() if game.rooms.stats.get(address) else self.choices.get(self.selection, 'auto')
            def start(ticket):
                self.room_ticket = ticket
                self.invitation = Invitation(game, activity, server=address)
                self.launch_pending = True
                self.storage_job('launch')
            self.room_access(address, game.rooms.stats.get(address), start)

    def tile(self, x, y, w, h, fill, border=None, radius=14):
        rect = self.layout_rect((x, y, w, h))
        self.pg.draw.rect(self.canvas, fill, rect, border_radius=radius)
        if border:
            self.pg.draw.rect(self.canvas, border, rect, 2, border_radius=radius)

    def landscape(self):
        """Draw a small original sunset road vignette for the FH2 activity card."""
        pg = self.pg
        image = pg.Surface((880, 364))
        for y in range(364):
            t = min(y / 260, 1)
            pg.draw.line(image, (int(45+204*t), int(51+87*t), int(100+15*t)), (0,y), (880,y))
        pg.draw.circle(image, (255,221,158), (651,167), 99)
        for i in range(6):
            pg.draw.line(image, (249,155,128), (540,166+i*12), (766,166+i*12), i+1)
        for c, poly in [((128,78,115), [(0,146),(124,73),(245,162),(347,138),(519,227),(742,190),(880,72)]),
                        ((71,58,98), [(0,112),(185,192),(253,157),(439,232),(530,203),(573,211),(880,130)]),
                        ((30,40,67), [(0,203),(194,188),(448,245),(880,204)])]:
            pg.draw.polygon(image, c, [*poly,(880,364),(0,364)])
        for x in (74,104,144,238,270,678,730,761,821):
            b = 244 - abs(435-x)//12
            h = 53 + (x*17)%90
            pg.draw.polygon(image, (25,34,58), [(x-11,b),(x-7,b-h*0.68),(x,b-h),(x+8,b-h*.5),(x+12,b)])
        pg.draw.polygon(image, (57,61,83), [(455,244),(495,244),(790,364),(59,364)])
        for x, end in [(458,60),(493,790)]:
            pg.draw.polygon(image, (244,171,127), [(x,244),(end,364),(end+18,364)])
        for y,h in ((251,5),(265,11),(294,21),(339,25)):
            x = 475-(y-244)//3
            pg.draw.polygon(image, (255,226,180), [(x,y),(x+4,y),(x-h//4+11,y+h),(x-h//4-3,y+h)])
        return image

    def skyline(self):
        """A separate city vignette for BOIII, drawn at the same scale as the road."""
        pg = self.pg
        image = pg.Surface((880, 364))
        for y in range(364):
            t = min(y/260, 1)
            pg.draw.line(image, (int(62+188*t), int(45+83*t), int(68-3*t)), (0,y), (880,y))
        pg.draw.circle(image, (255,219,150), (560,158), 95)
        for layer, tint in enumerate(((139,69,67), (73,48,60), (26,32,49))):
            for i in range(19):
                x = i*52 - 17*layer
                y = 206 + 49*layer - (i*37+layer*31)%89
                if i < 6 or i > 14:
                    y -= 42
                pg.draw.rect(image, tint, (x, y, 56, 364-y))
                pg.draw.rect(image, tint, (x+16, y-13, 30, 14))
                if i%4 == 2:
                    pg.draw.line(image, tint, (x+29,y), (x+29,y-51), 4)
                if layer == 2:
                    for j in range(4):
                        pg.draw.rect(image, (240,134,74), (x+9+j*10, y+14+8*(i%3), 5, 6))
        for x in (94, 770):
            pg.draw.line(image, (19,24,39), (x,364), (x,67), 9)
            pg.draw.rect(image, (19,24,39), (x-34,55,68,35))
            for j in range(4):
                pg.draw.rect(image, (255,199,124), (x-28+j*15,61,11,22))
        return image

    def signal(self, x, y, info):
        color = MINT if info and info.ms < 100 else GOLD if info else MUTED
        for i, h in enumerate((6,11,16,21)):
            self.tile(x+7*i, y+20-h, 4, h, color if info and info.ms <= (500,250,135,75)[i] else LINE, radius=2)

    def draw(self):
        if self.voice_panel is not None:
            self.voice_panel.draw(self)
            return
        if self.guide is not None:
            self.guide.draw(self.screen, control_label('back', self.input_mode),
                            control_label('ok', self.input_mode), (), self.logo)
            self.pg.display.flip()
            return
        self.poll_storage()
        if self.layout_target != self.screen.get_size():
            self.resize_layout(self.screen.get_size())
        self.select_first()
        game = self.host.game if self.host else self.selected_source()
        rooms = game.rooms
        self.canvas.fill(INK)
        self.text('PartyDeck', 51, 35, 44, WHITE, 290)
        self.tile(333, 49, 118, 34, MINT, radius=7)
        self.text('ONLINE', 351, 53, 19, INK, 100)
        bo = game.adapter == bo3.ADAPTER
        name = (ezz.game_name(self.online_name) or tr('Nom de BOIII')) if bo else (
            self.online_name or game.rooms.options['names'][0])
        self.tile(475, 32, 326, 68, (23, 39, 55), radius=10)
        self.text(control_label('nickname', self.input_mode), 501, 54, 18, MINT, 44)
        self.text(tr('Pseudo en ligne'), 552, 38, 16, MUTED, 230)
        self.text(name, 552, 61, 19, WHITE, 234)
        from partydeck_voice_panel import label
        mode = self.voice_config['online']
        self.tile(817,32,231,68,(23,39,55),radius=10)
        self.text(control_label('voice', self.input_mode),834,54,18,MINT,43)
        voice_title = (tr('Voice · Privé') if mode != 'off' and self.voice_config['connection'] == 'private'
                       else 'PartyDeck Voice')
        if bo:
            from partydeck_voice_panel import BO3_VOICE
            choice = self.bo_voice['mode']
            self.text(tr('Vocal BOIII'),885,38,16,MUTED,158)
            caption = tr('Groupe privé') if choice == 'private' else tr(BO3_VOICE[choice])
            self.text(caption,885,61,18,MINT if choice in ('on','private') else WHITE,159)
        else:
            self.text(voice_title,885,38,16,MUTED,158)
            self.text(label(mode),885,61,18,GOLD if mode=='talk' else WHITE,159)
        available = rooms.active or (bo and rooms.available)
        sub = tr('Actualisation des serveurs…') if rooms.busy else (
            tr('Annuaire connecté') if available else tr('Annuaire indisponible'))
        self.tile(1070, 62, 10, 10, MINT if available else GOLD, radius=5)
        self.text(sub, 1095, 53, 18, MUTED, 302)
        labels = [tr('Tous les jeux'), *('FH2' if len(self.games)>1 and source.adapter == fh2.ADAPTER
                                         else source.title for source in self.games), tr('Favoris')]
        self.tile(50, 121, 1340, 66, (19,28,44))
        x = 61
        for n, label in enumerate(labels):
            w = min(320, self.fonts[19].size(label)[0]+(40 if len(self.games)>1 else 58))
            active = self.host is None and not self.bo_menu and n == self.filter
            if active:
                self.tile(x, 130, w, 48, (38, 67, 77), radius=10)
            self.text(label, x+17, 140, 19, MINT if active else MUTED, w-24)
            x += w+10
        opened = self.host or self.bo_menu
        self.tile(x, 130, min(288, 948-x), 48, MINT if opened else (31, 65, 72), radius=10)
        self.text(control_label('guide', self.input_mode), x+18, 142, 18, INK if opened else MINT, 47)
        self.text(tr('Créer un salon'), x+70, 140, 19,
                  INK if opened else MINT, min(210, 870-x))
        self.tile(958, 130, 178, 48, (38, 53, 73), radius=10)
        self.text(control_label('online_guide', self.input_mode), 975, 142, 18, MINT, 47)
        self.text(tr('Guide'), 1029, 140, 19, WHITE, 101)
        self.hint('tabs', tr('Onglets'), 1166, 138, 200)
        if self.dedicated:
            self.dedicated.draw(self)
        elif self.filter_draft is not None:
            self.draw_filters()
        elif self.host:
            self.draw_host()
        else:
            self.draw_rooms(game)
        if self.keyboard:
            self.draw_keyboard()
            self.tile(50, 827, 1340, 68, INK, radius=0)
            context = self.keyboard.get('context', 'keyboard')
            for action, label in context_hints(context, self.input_mode):
                x = 1210 if action == 'back' else 56 if action == 'ok' else 325
                self.hint(action, label, x, 843, 182 if action == 'back' else 250)
            if self.notice_until > time.monotonic():
                self.text(self.notice, 226, 712, 18, GOLD, 990)
        if self.bo_confirm:
            name, mode, description, detail, _ = self.bo_confirm
            self.tile(195,275,1050,350,(21,34,54),GOLD)
            self.text(tr('Confirmer la publication du serveur'),235,305,27,WHITE,970)
            self.text(name+'  ·  '+mode,235,364,21,MINT,970)
            self.text(description,235,422,21,WHITE,970)
            self.text(detail,235,462,21,GOLD,970)
            self.hint('ok',tr('Publier et lancer'),235,543,450)
            self.hint('back',tr('Annuler'),965,543,246)
            self.bo_confirm_visible = True
        if self.launch_pending or self.launch_error:
            self.tile(220,332,1000,225,(21,34,54),MINT if not self.launch_error else GOLD)
            title = tr('Création du salon…') if self.host else tr('Connexion au salon…')
            if self.bo_menu:
                title = tr('Ouverture de BOIII…')
            self.text(tr('LANCEMENT INTERROMPU') if self.launch_error else title,265,377,27,WHITE,915)
            detail = ''
            if self.host:
                detail = self.host.rules['room_name'] or game.title
            elif self.dedicated:
                detail = self.dedicated.cfg.title
            elif self.invitation:
                address = self.invitation.server
                detail = address if self.invitation.publish else (room_title(address, self.invitation.game.rooms.stats.get(address))
                          if address else ezz.mode_label(self.invitation.activity))
            self.text(self.launch_error or detail,265,434,20,MUTED,905)
            self.hint('back',tr('Retour'),265,488,250)
        self.present()

    def draw_rules(self, host):
        self.text(tr('Options du serveur'), 53, 220, 27, WHITE, 785)
        rows = fh2_ai_fields(host.rules, online=True)
        rows.append(('', tr('Revenir à la création du salon'), None))
        for i, (field, title, _) in enumerate(rows):
            active = host.rule_row == i
            y = 266 + i * 53
            self.tile(50, y, 832, 48, (29,57,69) if active else SURFACE, MINT if active else None)
            self.text(title, 76, y+10, 20, WHITE, 448)
            if field:
                value = label_value(field, host.rules[field.removeprefix('fh2.')])
                self.text('‹  '+value+'  ›', 547, y+10, 20, MINT if active else MUTED, 320)
            else:
                self.hint('back', tr('Retour'), 547, y+7, 300)
        if host.rules['online_rivals'] == 'off':
            self.text(tr('Choisissez un niveau pour activer les IA.'), 53, 390, 20, MUTED, 824)

    def draw_host(self):
        host = self.host
        game = host.game
        if self.fh2_link:
            self.draw_fh2_panel()
            for action, label in context_hints(self.help_context(), self.input_mode):
                self.hint(action, label, 1170 if action == 'back' else 56, 843, 216 if action == 'back' else 750)
            return
        paired = host.paired
        launch = tr('Lancer FH2 en hôte') if paired else tr('Connexion à playit.gg')
        if not game.rom:
            launch = tr('Ouvrir le configurateur')
        if host.rule_row is None:
            self.text(tr('Créer un salon'), 53, 220, 27, WHITE, 785)
            if self.voice_config['online'] != 'off' and self.voice_config['connection'] == 'room':
                self.text(tr('Voice · Salon automatique'), 516, 227, 18, MINT, 355)
        if host.rule_row is not None:
            self.draw_rules(host)
        elif game.rom:
            for i, (title, value) in enumerate((
                    (tr('Activité à héberger'), label_value('fh2.online_activity', host.activity)),
                    (tr('Visibilité du salon'), label_value('fh2.publish', host.publish)),
                    (tr('Options du serveur'), label_value('fh2.rivals', host.rules['online_rivals'])),
                    (tr('Mot de passe du salon'), tr('Protégé') if host.ticket else tr('Sans mot de passe')),
                    (tr('Nom du salon'), label_value('fh2.room_name', host.rules['room_name'])),
                    (launch if paired else tr('Associer playit.gg'), None))):
                y = 267 + i * 55
                active = host.row == i
                self.tile(50, y, 832, 50, (29,57,69) if active else SURFACE, MINT if active else None)
                self.text(title, 82, y+12, 23, WHITE, 440)
                if i == 2:
                    self.text(tr('IA')+' · '+value+'  ›', 540, y+13, 20, MINT if active else MUTED, 330)
                elif i == 4:
                    self.text(value, 401, y+13, 20, MINT if active else WHITE, 454)
                elif value is not None:
                    self.text('‹  '+value+'  ›', 550, y+13, 22, MINT if active else MUTED, 310)
                elif not paired:
                    self.text(tr('Connexion par QR code'), 540, y+13, 20, MINT if active else GOLD, 330)
                else:
                    self.hint('ok', tr('Valider'), 550, y+11, 292)
            if host.publish:
                self.text(game.rooms.options['directory'] or tr('Annuaire PartyDeck'), 54, 613, 22, WHITE, 822)
                self.text(tr('Votre adresse playit.gg sera publiée pour cette partie.'), 54, 655, 20, MUTED, 822)
            else:
                self.text(tr('Non répertorié'), 54, 613, 22, WHITE, 822)
                self.text(tr('Partagez votre adresse playit.gg avec vos invités.'), 54, 655, 20, MUTED, 822)
            hint = tr('Mot de passe requis pour cette partie, même avec l’adresse.') if host.ticket else tr('Sans mot de passe, toute personne ayant l’adresse peut rejoindre.')
            self.text(hint, 54, 694, 20, GOLD, 822)
        else:
            self.text(tr('Ajoutez FH2 au configurateur pour créer un salon.'), 54, 315, 22, MUTED, 820)
        self.game_card(game)
        self.text(tr('Hébergement · 1 joueur sur ce PC'), 942, 489, 18, MUTED, 420)
        self.text('playit.gg', 942, 540, 18, MUTED, 410)
        self.text(tr('PC associé') if paired else tr('Association requise'), 942, 576, 23, MINT if paired else GOLD, 410)
        self.tile(939,653,424,79,(31,73,76),radius=12)
        self.hint('launch', launch, 960, 677, 390)
        message = tr('Au lancement, vos choix seront mémorisés pour ce jeu, sauf le mot de passe.')
        if host.rule_row is not None and host.rules['online_rivals'] != 'off':
            message = tr('Les IA occupent les places libres au départ.') + ' ' + message
        elif host.rule_row is None and host.row == 4:
            message = tr('Le nom est visible dans la liste des salons, même avec un mot de passe.')
        elif host.publish and not game.rooms.active:
            message = game.rooms.message()
        if self.notice_until > time.monotonic():
            message = self.notice
        self.text(message, 54, 782, 18, MUTED, 1330)
        self.tile(50, 821, 1340, 2, LINE, radius=0)
        self.hint('ok', tr('Choisir') if game.rom else tr('Configurer'), 56, 843, 275)
        if game.rom:
            self.hint('save', tr('Réassocier ce PC') if paired else tr('Associer playit.gg'), 370, 843, 470)
        self.hint('back', tr('Retour'), 1210, 843, 182)

    def draw_filters(self):
        draft = self.filter_draft
        count = sum(not addr.startswith('@') for _, addr in self.items(draft))
        self.text(tr('Filtres des salons'), 53, 216, 27, WHITE, 781)
        for i, (key, title, values) in enumerate(filter_rows()):
            active = i == self.filter_row
            y = 273 + 81*i
            self.tile(50, y, 832, 72, (29,57,69) if active else SURFACE, MINT if active else None)
            self.text(title, 79, y+21, 21, WHITE, 333)
            self.text('‹  '+values[draft.get(key, '')]+'  ›', 416, y+21, 21, MINT if active else MUTED, 451)
        self.tile(912,219,478,532,SURFACE)
        self.text(tr('Salons correspondants'), 945, 258, 23, WHITE, 420)
        self.text(str(count), 945, 303, 44, MINT, 414)
        self.text(tr('Dans cet onglet'), 945, 369, 19, MUTED, 414)
        self.tile(945, 420, 410, 2, LINE, radius=0)
        for i, line in enumerate((tr('PartyDeck uniquement'), tr('Salons annoncés sur PartyDeck.'),
                                  tr('Les groupes créés dans BOIII'), tr('ne sont pas publiés ici.'),
                                  tr('Ezz uniquement'), tr('Serveurs publics de BOIII.'))):
            self.text(line,945,449+i*41,19,WHITE if i in (0,4) else MUTED,413)
        self.text(tr('Gauche et droite pour modifier. Les filtres restent actifs dans tous les onglets jusqu’à la fermeture.'),
                  54, 782, 18, MUTED, 1330)
        self.hint('ok', tr('Appliquer'),56,843,280)
        self.hint('save', tr('Réinitialiser'),452,843,358)
        self.hint('back', tr('Annuler'),1210,843,182)

    def draw_rooms(self, game):
        rows = self.items()
        rooms = game.rooms
        bo = game.adapter == bo3.ADAPTER
        filtered = bo and 0 < self.filter <= len(self.games)
        self.text('BOIII' if self.bo_menu else tr('Salons'), 53, 220, 27, WHITE, 154)
        if filtered and not self.bo_menu:
            self.text('‹  '+ezz.mode_label(self.bo_mode)+'  ›', 290, 223, 20, MINT, 272)
        if rows and filtered and not self.bo_menu:
            self.text(str(len(rows)-1), 180, 226, 20, MUTED, 99)
        elif rows:
            self.text(f'{rows.index(self.selection)+1} / {len(rows)}', 217, 226, 20, MUTED, 150)
        if rows and not self.bo_menu:
            self.text(tr('Joueurs'), 572, 226, 20, MUTED, 124)
            self.text(tr('Latence'), 715, 226, 20, MUTED, 153)
        if rows:
            offset = max(0, min(rows.index(self.selection)-2, len(rows)-5))
            for i, (n, address) in enumerate(rows[offset:offset+5]):
                y = 275+i*100
                source = self.games[n]
                active = (n, address) == self.selection
                info = source.rooms.stats.get(address)
                self.tile(50,y,832,88,(29,57,69) if active else SURFACE, MINT if active else None)
                if active:
                    self.tile(51,y+20,5,48,MINT,radius=3)
                if address.startswith('@'):
                    key = address[1:]
                    label = self.bo_label(key)
                    self.text(label, 88, y+11, 23, WHITE, 695)
                    self.text(self.native_help(key), 88, y+49, 18, MUTED, 726)
                    self.text('›', 822, y+18, 35, MINT, 41)
                    if key == 'options' and len(rows) == 1:
                        reason = tr('Aucun salon ne correspond aux filtres.') if self.filters else tr('Aucun salon disponible')
                        if rooms.busy:
                            reason = tr('Actualisation des serveurs…')
                        if self.filters.get('source') == 'partydeck' and rooms.available and not rooms.busy and not rooms.public:
                            reason = tr('Aucun groupe BOIII annoncé sur PartyDeck.')
                        self.text(reason, 83, y+161, 21, MUTED, 773)
                    continue
                is_bo = source.adapter == bo3.ADAPTER
                if isinstance(info, ezz.Party):
                    self.tile(85,y+39,10,10,MINT,radius=5)
                    self.text(info.room_name,121,y+11,23,WHITE,440)
                    self.text('PartyDeck · BOIII · '+ezz.mode_label(info.mode),121,y+49,18,MINT,442)
                    self.text(tr('Groupe ouvert'),572,y+30,20,MINT,278)
                    continue
                if address in source.rooms.favorites:
                    self.star(91,y+44)
                else:
                    self.tile(85,y+39,10,10,MINT if info else MUTED,radius=5)
                if info and (info.locked if is_bo else info.salt):
                    self.pg.draw.arc(self.canvas,GOLD,(124,y+16,15,19),0,math.pi,3)
                    self.pg.draw.rect(self.canvas,GOLD,(121,y+24,21,15),border_radius=3)
                    self.text(room_title(address, info),154,y+11,23,WHITE,283)
                    self.text(tr('Protégé'),442,y+15,18,GOLD,112)
                else:
                    self.text(room_title(address, info),121,y+11,23,WHITE,440)
                caption = source.title
                if is_bo and info:
                    caption = ' · '.join(('BOIII', ezz.mode_label(info.mode), ezz.map_label(info.map_name)))
                self.text(caption,121,y+49,18,MUTED,442)
                if info:
                    if not is_bo and info.voice:
                        self.text('Voice',478,y+49,18,MINT,78)
                    players = info.players if is_bo else info.free + (info.trip or 0)
                    self.text(f'{players} / {info.capacity}',572,y+30,22,WHITE,133)
                    self.signal(715,y+32,info)
                    self.text(f'{info.ms} ms',755,y+32,19,MINT if info.ms<100 else GOLD,110)
                else:
                    pending = source.rooms.busy and address not in source.rooms.stats
                    self.text('…' if pending else tr('Sans réponse'),655,y+32,18,MUTED,198)
        else:
            self.tile(50,275,832,488,SURFACE)
            empty = tr('Actualisation des serveurs…') if rooms.busy else tr('Aucun salon disponible')
            if self.filters:
                empty = tr('Aucun salon ne correspond aux filtres.')
            elif self.filter==len(self.games)+1:
                empty = tr('Aucun favori')
            self.text(empty,90,418,27,WHITE,750)
            if self.filters:
                self.hint('ok',tr('Modifier les filtres'),92,482,710)
            elif self.filter==len(self.games)+1:
                self.hint('save',tr('Ajouter un salon depuis la liste'),92,482,730)
            else:
                self.hint('search',tr('Actualiser'),92,482,335)
                self.hint('add',tr('Saisir une adresse'),405,482,425)
        self.details(game)
        message = rooms.message()
        if self.bo_menu and self.selection[1] == '@dedicated':
            message = tr('Les réglages Ezz sont indépendants de la visibilité du salon PartyDeck.')
        elif self.bo_menu:
            message = (tr('Public · Toute personne qui rejoint peut récupérer votre code ami BOIII permanent.')
                       if self.bo_public else tr('Non répertorié · Activez Public pour apparaître dans PartyDeck.'))
        if not game.rom:
            message = tr('Ajoutez FH2 au configurateur pour rejoindre un salon.')
        if self.filters and not self.bo_menu:
            message = ' · '.join([tr('Filtres'), *(values[self.filters[k]] for k, _, values in filter_rows()
                                                  if k in self.filters)])
        if bo and not self.bo_menu and not rooms.busy:
            if self.filters.get('source') == 'partydeck' and not rooms.available:
                message = rooms.message()
            elif self.selection and self.selection[1] in rooms.public:
                message = tr('PartyDeck · Rejoignez le groupe avant le départ. Les modifications de la liste d’amis restent temporaires.')
        if self.notice_until > time.monotonic():
            message = self.notice
        self.text(message, 54, 782, 18, MINT if self.filters and not self.bo_menu else MUTED, 1330)
        self.tile(50, 821, 1340, 2, LINE, radius=0)
        native = rows and self.selection[1].startswith('@')
        primary = tr('Ouvrir') if native else tr('Rejoindre') if rows else self.empty_action()
        if self.bo_menu:
            if self.selection[1] == '@visibility':
                primary = tr('Ne plus publier') if self.bo_public else tr('Rendre public')
            elif self.selection[1] == '@name':
                primary = tr('Modifier')
            elif self.bo_public and self.selection[1] != '@dedicated':
                primary = tr('Publier et lancer')
        if not game.rom:
            primary = tr('Configurer')
        self.hint('back',tr('Retour'),1210,843,182)
        if not self.keyboard:
            self.hint('ok',primary,56,843,230)
            if self.bo_menu:
                return
            if rows and game.rom and not native and not self.selection[1].startswith('pd:'):
                self.hint('save',tr('Favori'),295,843,158)
            self.hint('search',tr('Actualiser'),468,843,173)
            if self.input_mode == 'keyboard':
                self.hint('filters',tr('Filtres'),657,843,205)
            else:
                self.hint('search',tr('Maintenir · Filtres'),650,843,263)
            self.hint('add',tr('Adresse'),940,843,252)

    def star(self, x, y):
        points = []
        for i in range(10):
            a, r = math.pi*i/5, 13 if i%2==0 else 6
            points.append(self.layout_point(x+math.sin(a)*r, y-math.cos(a)*r))
        self.pg.draw.polygon(self.canvas, GOLD, points)

    def empty_action(self):
        if self.filters:
            return tr('Filtres')
        return tr('Tous les jeux') if self.filter == len(self.games)+1 else tr('Actualiser')

    def game_card(self, game):
        self.tile(912,219,478,544,SURFACE)
        rect = self.layout_rect((931,238,440,182))
        image = self.city if game.adapter == bo3.ADAPTER else self.scenery
        self.canvas.blit(self.pg.transform.smoothscale(image, rect[2:]), rect[:2])
        self.text(game.title,942,443,27,WHITE,422)

    def bo_label(self, key):
        if key == 'dedicated':
            return tr('Serveur dédié Ezz')
        if key == 'visibility':
            return tr('Visibilité')+' · '+(tr('Public') if self.bo_public else tr('Non répertorié'))
        if key == 'name':
            return tr('Nom du salon')+' · '+(self.bo_room['room_name'] or ezz.game_name(self.online_name) or 'Black Ops III')
        return tr('Créer un salon') if key == 'options' else ezz.mode_label(key)

    @staticmethod
    def native_help(key):
        return {'options': tr('Publier un salon PartyDeck ou jouer sur invitation dans BOIII.'),
                'dedicated': tr('Héberger un serveur Multijoueur ou Zombies sur ce Batocera.'),
                'visibility': tr('Public partage votre code ami BOIII avec les invités.'),
                'name': tr('Choisissez le nom affiché dans PartyDeck.'),
                'menu': tr('Invitations, mods, Dead Ops Arcade II, Nightmares et Freerun.'),
                'mp': tr('Ouvrir le multijoueur et choisir une partie publique ou privée.'),
                'zm': tr('Choisir une carte et inviter ses amis dans Zombies.'),
                'cp': tr('Choisir une mission de campagne en coopération.'),
                'quick': tr('Laisser BOIII chercher une partie publique.')}[key]

    def bo_details(self, address, info):
        native = address.startswith('@')
        if native:
            key = address[1:]
            title = self.bo_label(key)
            lines = (tr('Un joueur par PC'), tr('Invitations et réglages dans BOIII.'))
            if key == 'dedicated':
                lines = (tr('Serveur Steam facultatif · 3,7 Go'), tr('Cartes, bots et mot de passe'),
                         tr('Annonce publique au choix.'))
            elif key == 'visibility' or (self.bo_menu and self.bo_public):
                lines = (tr('Public · Accès sans mot de passe'),
                         tr('Chaque invité peut conserver'),
                         tr('votre code ami BOIII permanent.'),
                         tr('Partage limité à ce lancement.'))
        elif isinstance(info, ezz.Party):
            title = info.room_name
            lines = ('PartyDeck · '+ezz.mode_label(info.mode), tr('Connexion automatique au groupe.'),
                     tr('Liste d’amis temporaire.'), tr('Carte ou mod requis') if info.mod else '')
        elif info:
            title = info.room_name or address
            lines = (' · '.join((ezz.map_label(info.map_name), info.kind)),
                     ezz.mode_label(info.mode)+'   ·   '+tr('{p0} bots', p0=info.bots),
                     ('Mod · '+info.mod) if info.mod else address,
                     tr('Mot de passe demandé dans BOIII.') if info.locked else '')
        else:
            title = address or tr('Annuaire Ezz')
            lines = (tr('Connexion directe dans BOIII.') if address else tr('Choisissez un salon dans la liste.'),)
        self.text(title,942,483,20,WHITE,410)
        for i, line in enumerate(lines):
            self.text(line,942,522+i*30,18,MUTED if i != 3 else GOLD,410)
        self.tile(939,653,424,79,(31,73,76),radius=12)
        label = tr('Ouvrir') if native else tr('Lancer et rejoindre') if address else self.empty_action()
        if address == '@visibility':
            label = tr('Ne plus publier') if self.bo_public else tr('Rendre public')
        elif native and self.bo_menu and self.bo_public and address not in ('@name','@dedicated'):
            label = tr('Publier et lancer')
        self.hint('launch',label,960,677,391)

    def details(self, game):
        self.game_card(game)
        address = self.selection[1] if self.selection else ''
        info = game.rooms.stats.get(address)
        if game.adapter == bo3.ADAPTER:
            self.bo_details(address, info)
            return
        if info and info.room_name:
            self.text(info.room_name,942,478,19,WHITE,418)
        self.text(address or tr('Salons publics et favoris'),942,505 if info and info.room_name else 489,16,MUTED,418)
        if address:
            self.text(tr('Activité à rejoindre'),942,540,18,MUTED,410)
            mode = self.activity()
            count = (info.trip if mode=='roadtrip' else info.free) if info else None
            label = label_value('fh2.join_activity', mode if info or self.selection in self.choices else 'auto')
            self.text('‹  '+label+('   ·   '+str(count) if count is not None else '')+'  ›',942,576,23,MINT,410)
            if info and self.voice_config['online'] != 'off' and self.voice_config['connection'] == 'room':
                self.text(tr('Voice · Connexion automatique') if info.voice else tr('Voice indisponible sur ce salon'),
                          942,615,18,MINT if info.voice else MUTED,410)
        else:
            self.text(tr('Choisissez un salon dans la liste.'),942,554,20,MUTED,420)
        self.tile(939,653,424,79,(31,73,76) if game.rom and address else (35,46,66),radius=12)
        action = tr('Lancer et rejoindre') if address else self.empty_action()
        if not game.rom:
            action = tr('Ouvrir le configurateur')
        self.hint('launch',action,960,677,391)
