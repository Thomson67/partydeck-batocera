"""BOIII hosting preferences and controller panel for one dedicated Ezz server."""
from dataclasses import replace
import json
import time

import partydeck_bo3_dedicated as ds
import partydeck_bo3_online as ezz
from partydeck_i18n import tr
from partydeck_profiles import atomic_write


def read_settings(path):
    try:
        if (not path.parent.is_symlink() and not path.is_symlink() and path.is_file()
                and path.stat().st_size <= 4096):
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                return data
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def write_settings(path, data):
    if path.parent.is_symlink():
        raise ValueError(tr('Le profil est un lien symbolique : {p0}', p0=path.parent))
    atomic_write(path, json.dumps(data, ensure_ascii=False) + '\n')


def lobby_settings(path):
    """Keep the lobby separate from Ezz settings, favorites and guest invitations."""
    data = read_settings(path.with_suffix('.host.json'))
    try:
        if (type(data.get('public')) is bool and type(data.get('dedicated')) is bool
                and data.get('mode') in ('', *ezz.NATIVE)):
            return dict(room_name=ezz.room_name(data.get('room_name')), public=data['public'],
                        mode=data['mode'], dedicated=data['dedicated'])
    except ValueError:
        pass
    return dict(room_name='', public=False, mode='', dedicated=False)


# Use an allowlist so that passwords and future session-only fields stay out.
GAME_FIELDS = ('mode', 'maps', 'rule', 'players', 'bots', 'skill', 'minutes', 'score')
SERVER_FIELDS = ('title', 'join', 'port', 'public', 'upnp')


def mode_settings(cfg):
    return {key: getattr(cfg, key) for key in GAME_FIELDS}


def rule_label(rule):
    return {'tdm':tr('Match à mort par équipe'), 'dm':tr('Mêlée générale'), 'dom':tr('Domination'),
            'sd':tr('Recherche et destruction'), 'conf':tr('Élimination confirmée'),
            'ctf':tr('Capture du drapeau'), 'koth':tr('Point stratégique')}[rule]


class Panel:
    def __init__(self, game):
        self.game = game
        self.path = game.rooms.path.with_suffix('.dedicated.json')
        self.cfg = ds.Settings()
        self.other = None
        self.needs_password = False
        try:
            # Older launchers saved the active mode without visibility or UPnP.
            data = read_settings(self.path)
            self.cfg = ds.Settings(**{k:data[k] for k in (*SERVER_FIELDS, *GAME_FIELDS) if k in data}).validate()
            self.cfg.maps = tuple(self.cfg.maps)
            self.needs_password = data.get('protected') is True
            other = data.get('other')
            if isinstance(other, dict) and other.keys() == set(GAME_FIELDS) and other['mode'] != self.cfg.mode:
                previous = ds.Settings(**other).validate()
                previous.maps = tuple(previous.maps)
                self.other = mode_settings(previous)
        except (ValueError, TypeError):
            pass
        self.service = None
        self.installed = ds.installed(ds.ROOT)
        self.row = 0
        self.auto = False
        self.confirm = False
        self.message = ''

    def remember(self):
        c = self.cfg.validate()
        data = {k:getattr(c, k) for k in SERVER_FIELDS}
        data.update(mode_settings(c), protected=bool(c.key) or self.needs_password, other=self.other)
        write_settings(self.path, data)

    def close(self):
        if self.service:
            self.service.close()
            self.service = None
        self.confirm = self.auto = False
        self.row = 0

    def rows(self):
        c = self.cfg
        if self.service:
            if self.confirm:
                return [('cancel', tr('Continuer'), ''), ('stop', tr('Confirmer l’arrêt'), '')]
            ready = self.service.state['stage'] == 'ready'
            return ([('join', tr('Rejoindre le serveur'), '')] if ready else []) + [
                ('ask', tr('Arrêter le serveur') if ready else tr('Annuler'), '')]
        def toggle(value):
            return tr('Oui') if value else tr('Non')
        rows = [('start', tr('Démarrer le serveur') if self.installed else tr('Installer le serveur Steam'),
                 '' if self.installed else tr('3,7 Go')),
                ('title', tr('Nom du serveur'), c.title),
                ('key', tr('Mot de passe'), '••••••' if c.key else
                 tr('À ressaisir') if self.needs_password else tr('Aucun')),
                ('public', tr('Annonce Ezz'), tr('Publique') if c.public else tr('Non répertorié')),
                ('join', tr('Rejoindre au démarrage'), toggle(c.join)),
                ('port', tr('Port UDP'), str(c.port)),
                ('mode', tr('Mode de jeu'), ezz.mode_label(c.mode)),
                ('players', tr('Places au total'), str(c.players))]
        if c.public:
            rows.insert(6, ('upnp', tr('Redirection UPnP temporaire'), toggle(c.upnp)))
        if c.mode == 'mp':
            rows.extend([('rule', tr('Règles'), rule_label(c.rule)),
                         ('bots', tr('Bots'), str(c.bots))])
            if c.bots:
                rows.append(('skill', tr('Niveau des bots'),
                             (tr('Recrue'),tr('Soldat'),tr('Commando'),tr('Vétéran'))[c.skill]))
            rows.append(('minutes', tr('Durée'), f'{c.minutes} min' if c.minutes else tr('Illimitée')))
            if c.rule not in ('sd','ctf'):
                rows.append(('score', tr('Limite de score'), str(c.score) if c.score else tr('Par défaut')))
        rows.append(('count', tr('Cartes dans la rotation'), str(len(c.maps))))
        rows.extend(('map'+str(i), tr('Carte {p0}', p0=i+1), ezz.map_label(m)) for i,m in enumerate(c.maps))
        return rows

    def cycle(self, key, delta):
        c = self.cfg
        pool = ds.MP if c.mode == 'mp' else ds.ZM
        def step(value, options):
            return options[(options.index(value)+delta) % len(options)]
        if key == 'mode':
            default = (ds.Settings(mode='zm', maps=(ds.ZM[0],), rule='zclassic', players=4)
                       if c.mode == 'mp' else ds.Settings())
            self.cfg = replace(c, **(self.other or mode_settings(default))).validate()
            self.other = mode_settings(c)
            return
        elif key == 'count':
            count = step(len(c.maps), range(1,9))
            c.maps = (c.maps+tuple(m for m in pool if m not in c.maps))[:count]
        elif key.startswith('map'):
            i = int(key[3:])
            choices = tuple(m for m in pool if m == c.maps[i] or m not in c.maps)
            c.maps = c.maps[:i]+(step(c.maps[i], choices),)+c.maps[i+1:]
        else:
            options = {'public':(False, True), 'upnp':(False, True), 'join':(False, True), 'port':ds.PORTS,
                       'players':range(2, 5 if c.mode == 'zm' else 19), 'rule':ds.RULES,
                       'bots':range(c.players), 'skill':range(4), 'minutes':(0,5,10,15,20,30),
                       'score':(0,25,50,75,100,150,200)}
            setattr(c, key, step(getattr(c,key), options[key]))
            if not c.public:
                c.upnp = False
            c.bots = min(c.players-1, c.bots)
            if c.rule in ('sd','ctf'):
                c.score = 0
        c.validate()

    def join(self, app):
        self.auto = False
        app.join_owner(self.game)

    def edit_password(self, app, *, starting=False):
        def accept(value):
            if starting and not value:
                raise ValueError(tr('Mot de passe requis'))
            self.cfg.key = ds.password(value)
            self.needs_password = False
            if starting:
                self.start(app)
        app.edit(tr('Mot de passe requis') if starting else
                 tr('Mot de passe · 4 à 32 caractères ou vide pour retirer'), '', accept)
        app.keyboard.update(context='password', masked=True)

    def start(self, app):
        c = self.cfg
        if self.installed and self.needs_password:
            self.edit_password(app, starting=True)
        elif self.installed and c.public:
            access = tr('Accès protégé') if c.key else tr('Sans mot de passe')
            port = (tr('UPnP ouvrira temporairement le port UDP {p0} sur la box.', p0=c.port)
                    if c.upnp else tr('Aucune redirection UPnP demandée.'))
            app.confirm_host(c.title, ezz.mode_label(c.mode)+'  ·  '+access,
                             tr('Ezz affichera votre IP publique et le port UDP {p0}.', p0=c.port),
                             port, self.run_server)
        else:
            self.run_server()

    def run_server(self):
        try:
            self.remember()
            self.service = ds.Service(self.game.rom, self.cfg, setup=not self.installed)
            self.auto = self.installed and self.cfg.join
            self.row = 0
        except (OSError, ValueError) as error:
            self.message = str(error)

    def save_on_exit(self, app):
        if not self.service:
            try:
                self.remember()
            except (OSError, ValueError):
                app.toast(tr('Impossible de mémoriser les réglages d’hébergement.'))

    def poll(self, app):
        if not self.service or not self.service.poll():
            return False
        state = self.service.state
        if state['stage'] in ('installed','error'):
            self.message = state.get('message') or tr('Installation terminée. Vous pouvez démarrer le serveur.')
            self.close()
            self.installed = ds.installed(ds.ROOT)
        elif state['stage'] == 'ready' and self.auto and not self.confirm:
            if state.get('mapping') in ('busy', 'unavailable'):
                self.auto = False  # Leave the router warning visible. Manual join is still possible.
            else:
                self.join(app)
        self.row = min(self.row, len(self.rows())-1)
        return True

    def action(self, app, action):
        self.message = ''
        rows = self.rows()
        if action in ('down','up'):
            self.row = (self.row + (1 if action == 'down' else -1)) % len(rows)
            return
        if action == 'back':
            if self.service:
                self.confirm = not self.confirm
                self.row = 0
                self.auto = False
            else:
                self.save_on_exit(app)
                app.dedicated = None
            return
        if action not in ('left','right','ok','launch'):
            return
        key = rows[self.row][0]
        if self.service:
            if action in ('left','right'):
                return
            if key == 'join':
                self.join(app)
            elif key == 'stop':
                self.close()
            else:
                self.confirm = key == 'ask'
                self.auto = False
                self.row = 0
            return
        if action == 'launch':
            key = 'start'
        if key not in ('title','key','start'):
            self.cycle(key, -1 if action == 'left' else 1)
        elif action not in ('ok','launch'):
            return
        elif key == 'title':
            app.edit(tr('Nom du serveur · 1 à 32 caractères sans accent.'), self.cfg.title,
                     lambda value: setattr(self.cfg,'title',ds.name(value)))
            app.keyboard['context'] = 'room-name'
        elif key == 'key':
            self.edit_password(app)
        else:
            self.start(app)

    def draw(self, app):
        from partydeck_online import WHITE, MINT, INK, SURFACE, GOLD, MUTED
        c = self.cfg
        rows = self.rows()
        offset = min(max(self.row-3, 0), max(0,len(rows)-8))
        app.text(tr('Serveur dédié Ezz'),54,214,27,WHITE,628)
        app.text(f'{self.row+1} / {len(rows)}',723,221,19,MUTED,123)
        for i,(key,label,value) in enumerate(rows[offset:offset+8]):
            y = 266+i*62
            focus = self.row == i+offset
            app.tile(50,y,805,55,(29,57,69) if focus else SURFACE,MINT if focus else None,10)
            app.text(label,70,y+13,20,WHITE,402)
            if value:
                if focus and key not in ('key','title','start'):
                    value = '‹  '+value+'  ›'
                app.text(value,480,y+13,20,MINT,355)
        app.tile(880,266,510,490,SURFACE)
        state = self.service.state if self.service else {}
        stage = state.get('stage')
        status = {'wine':tr('Préparation de Wine…'), 'steam':tr('Téléchargement depuis Steam…'),
                  'verify':tr('Vérification du serveur…'),
                  'steam_download':tr('Téléchargement du composant Steam'),
                  'steam_verify':tr('Vérification du composant Steam'),
                  'files':tr('Préparation des fichiers locaux…'), 'boot':tr('Chargement de la carte…'),
                  'ready':tr('Serveur en cours')}.get(stage, c.title)
        if stage in ('steam','verify') and 'percent' in state:
            percent = state['percent']
            status = (tr('Téléchargement · {p0} %', p0=percent) if stage == 'steam'
                      else tr('Vérification · {p0} %', p0=percent))
            app.tile(905,326,456,5,INK,radius=2)
            if percent:
                app.tile(905,326,round(456*percent/100),5,MINT,radius=2)
        app.text(status,905,289,23,MINT,458)
        app.text(ezz.mode_label(c.mode)+'  ·  UDP '+str(c.port),905,336,19,WHITE,456)
        if stage == 'ready':
            app.text(ezz.map_label(state['map']),905,379,21,WHITE,455)
            app.text(tr('{p0} joueurs · {p1} bots · {p2} places', p0=state['players'],
                        p1=state['bots'],p2=state['capacity']),905,419,18,MUTED,455)
        else:
            app.text(tr('Première carte'),905,380,18,MUTED,446)
            app.text(ezz.map_label(c.maps[0]),905,415,21,WHITE,457)
        lines = ([tr('Steam · Installation facultative'), tr('Prévoyez 6 Go libres.'),
                  tr('Le jeu et ses sauvegardes restent séparés.')] if not self.installed else
                 [tr('Ezz affiche votre IP publique et le port.'),tr('Vérifiez la redirection UDP sur la box.'),
                  tr('La visibilité Internet dépend du réseau.')] if c.public else
                 [tr('Aucune annonce dans Ezz.'),tr('Une connexion directe reste possible.'),
                  tr('Ajoutez un mot de passe pour limiter l’accès.')])
        if self.installed and c.upnp:
            lines[1] = {
                'active':tr('Redirection UPnP active.'),
                'existing':tr('Redirection existante conservée.'),
                'busy':tr('Port déjà attribué par la box.'),
                'unavailable':tr('Redirection UPnP indisponible.'),
            }.get(state.get('mapping'), tr('UPnP ouvrira ce port sur Internet.'))
            lines[2] = (tr('Vérifiez la redirection UDP sur la box.')
                        if state.get('mapping') in ('busy','unavailable')
                        else tr('Seule la règle créée ici sera retirée.'))
        if not self.service and rows[self.row][0] == 'bots':
            lines[1:] = [tr('Les bots complètent les équipes.'), tr('Un joueur qui arrive remplace un bot.')]
        for i,line in enumerate(lines):
            app.text(line,905,487+i*33,18,GOLD if i == 0 else MUTED,461)
        access = (tr('Mot de passe requis') if self.needs_password else
                  tr('Accès protégé') if c.key else tr('Sans mot de passe'))
        app.text(access,905,614,20,MINT if c.key else GOLD,452)
        app.text(tr('Le mot de passe reste limité à cette session.'),905,650,18,MUTED,457)
        app.text(tr('Fermer le lanceur arrête le serveur.'),905,689,18,MUTED,457)
        msg = self.message or (app.notice if app.notice_until > time.monotonic() else '')
        app.text(msg or tr('Gauche et droite pour régler · A pour valider'),54,778,19,GOLD if msg else MUTED,1315)
        app.tile(50,827,1340,68,INK,radius=0)
        app.hint('ok',tr('Valider'),56,843,214)
        if not self.service:
            app.hint('launch',rows[0][1],320,843,510)
        app.hint('back',tr('Retour'),1210,843,182)
