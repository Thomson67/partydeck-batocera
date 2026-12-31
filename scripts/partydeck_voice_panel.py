"""Shared controller overlay for Windows Party and PartyDeck Online."""

import subprocess
import time

import partydeck_voice as voice
import partydeck_voice_audio as audio
import partydeck_voice_pulse as pulse
from partydeck_i18n import tr

ROWS = ("online", "connection", "lan", "input", "output", "volume", "code", "address")
LABELS = (
    "Vocal en ligne",
    "Connexion vocale en ligne",
    "Vocal en LAN",
    "Microphone",
    "Sortie vocale",
    "Volume des voix",
    "Code du groupe en ligne",
    "IPv4 de l’hôte vocal",
)
MODES = {"off": "Désactivé", "listen": "Écoute seule", "talk": "Micro actif"}
CONNECTIONS = {"room": "Salon automatique", "private": "Groupe privé"}
MINT = (86, 237, 199)
WHITE = (244, 248, 255)
GREY = (169, 190, 216)
GOLD = (255, 201, 90)


def label(mode):
    return tr(MODES[mode])


class Panel:
    def __init__(self, app):
        self.row = 0
        self.future = None
        self.cfg = app.voice_config.copy()
        app.notice_until = 0
        self.refresh()

    def refresh(self):
        self.warning = ""
        try:
            self.devices = audio.devices()
            if self.devices.get("driver") == "pulse":
                for key in ("input", "output"):
                    self.cfg[key] = pulse.resolve(self.devices, key, self.cfg[key])
            self.audio_available = True
        except (OSError, ValueError, AttributeError):
            self.audio_available = False
            self.devices = {"input": [], "output": [], "driver": ""}
            self.warning = tr(
                "Périphériques audio indisponibles. Branchez votre casque puis actualisez."
            )

    def missing(self, key):
        return (
            key in ("input", "output") and self.cfg[key] and self.cfg[key] not in self.devices[key]
        )

    def rows(self):
        return ROWS if self.cfg["connection"] == "private" else ROWS[:-2]

    def value(self, key):
        val = self.cfg[key]
        if key == "connection":
            return tr(CONNECTIONS[val])
        if key in ("online", "lan"):
            return label(val)
        if key == "volume":
            return f"{val} %"
        if key == "address":
            return val or tr("Automatique sur le réseau local")
        if key == "code":
            if not val:
                return tr("Créer ou saisir un code")
            if ROWS[self.row] != key:
                return tr("Défini · Sélectionnez pour afficher")
            return "  ".join(val[i : i + 4] for i in range(0, len(val), 4))
        if self.missing(key):
            return tr("Indisponible · {device}", device=val)
        return self.devices.get("labels", {}).get(val, val) or tr("Périphérique par défaut")

    def edit(self, app, key):
        def commit(text):
            self.cfg[key] = (
                (voice.checked_code(text) if text.strip() else "")
                if key == "code"
                else voice.checked_address(text)
            )
            self.warning = ""

        title = (
            tr("Code vocal commun · 12 à 24 lettres ou chiffres")
            if key == "code"
            else tr("IPv4 vocale · Vide pour le réseau local")
        )
        app.edit(title, "" if key == "code" else self.cfg[key], commit)

    def commit(self, app):
        try:
            app.voice_config = voice.save(app.model.base, self.cfg)
        except (OSError, ValueError):
            self.warning = tr("Impossible d’enregistrer les paramètres Voice.")
            return
        app.voice_panel = None
        app.toast(tr("Paramètres Voice enregistrés sur ce PC."))

    def confirm(self, app):
        enabled = (self.cfg["online"], self.cfg["lan"])
        if enabled == ("off", "off"):
            self.commit(app)
            return
        if (
            self.cfg["online"] != "off"
            and self.cfg["connection"] == "private"
            and not self.cfg["code"]
        ):
            self.row = ROWS.index("code")
            self.warning = tr("Créez un code ou entrez celui de l’hôte vocal.")
            return
        if (
            not self.audio_available
            or self.missing("output")
            or ("talk" in enabled and self.missing("input"))
        ):
            self.warning = tr("Choisissez un périphérique disponible ou actualisez la liste.")
            return
        self.future = app.library_pool.submit(voice.prepare, app.model.base)

    def poll(self, app):
        if self.future is None or not self.future.done():
            return False
        done, self.future = self.future, None
        try:
            done.result()
        except subprocess.SubprocessError:
            self.warning = tr(
                "Module Voice incompatible avec ce système. Vérifiez la version de Batocera."
            )
        except Exception:
            self.warning = tr("Module Voice indisponible. Vérifiez Internet puis réessayez.")
        else:
            self.commit(app)
        return True

    def action(self, app, action):
        if app.keyboard:
            app.keyboard_action(action)
            return
        if action in ("back", "voice"):
            app.voice_panel = None
            return
        if self.future:
            return
        self.warning = ""
        if action in ("up", "down"):
            self.row = (self.row + (1 if action == "down" else -1)) % len(self.rows())
            return
        key = ROWS[self.row]
        if action == "launch":
            self.confirm(app)
        elif action == "search":
            self.refresh()
        elif action == "save" and key == "code":
            self.cfg["code"] = voice.new_code()
        elif action in ("left", "right", "ok"):
            step = -1 if action == "left" else 1
            if key in ("code", "address"):
                if action == "ok":
                    self.edit(app, key)
            elif key == "volume":
                self.cfg[key] = min(100, max(0, self.cfg[key] + step * 5))
            else:
                if key == "connection":
                    choices = tuple(CONNECTIONS)
                else:
                    choices = voice.MODES if key in ("online", "lan") else ("", *self.devices[key])
                idx = choices.index(self.cfg[key]) if self.cfg[key] in choices else -step
                self.cfg[key] = choices[(idx + step) % len(choices)]
                if (
                    self.cfg["connection"] == "private"
                    and self.cfg["online"] != "off"
                    and not self.cfg["code"]
                ):
                    self.cfg["code"] = voice.new_code()

    def hint(self):
        key = ROWS[self.row]
        if key in ("online", "connection") and self.cfg["connection"] == "room":
            return tr(
                "Le vocal rejoint automatiquement les joueurs de votre activité si l’hôte a activé Voice."
            )
        if key == "connection":
            return tr("Choisissez Salon automatique pour suivre le jeu sans code ni adresse.")
        if key == "online":
            return tr(
                "Utilisez le même code vocal sur les PC du groupe. Seuls vos invités doivent le connaître."
            )
        if key == "lan":
            return tr("Le vocal suit les deux PC associés en LAN. Aucun code vocal à saisir.")
        if key == "input":
            return tr(
                "Micro actif transmet en continu une fois connecté. Écoute seule garde le micro fermé."
            )
        if key in ("volume", "output"):
            return tr(
                "Ce réglage concerne les voix uniquement. Le son du jeu reste sur sa sortie habituelle."
            )
        if key == "address":
            return tr(
                "Invité hors du réseau local · entrez l’IPv4 joignable de l’hôte. UDP 48437 et 48438."
            )
        return tr(
            "Partagez ce code en privé. Un invité saisit celui de l’hôte. Le code est conservé sur ce PC."
        )

    def draw(self, app):
        if app.layout_target != app.screen.get_size():
            app.resize_layout(app.screen.get_size())
        app.canvas.fill((11, 17, 29))
        for i, h in enumerate((12, 24, 44, 31, 16, 24, 10)):
            app.box((70 + 9 * i, 78 - h // 2, 5, h), MINT)
        app.text(voice.TITLE, 153, 51, 36, WHITE, 520)
        app.text(tr("PARAMÈTRES AUDIO"), 1010, 67, 20, GREY, 370)
        app.text(
            tr("Un profil vocal par PC · Aucun micro ouvert dans ce menu"), 72, 120, 20, GREY, 1250
        )
        compact = self.cfg["connection"] == "private"
        for i, key in enumerate(self.rows()):
            y = 166 + i * (68 if compact else 86)
            selected = self.row == i
            app.box(
                (68, y, 1304, 61 if compact else 67),
                (26, 60, 74) if selected else (24, 34, 52),
                MINT if selected else None,
            )
            app.text(tr(LABELS[i]), 94, y + 18, 22, MINT if selected else WHITE, 435)
            value = self.value(key)
            if selected and key not in ("code", "address"):
                app.text("‹", 558, y + 13, 28, MINT, 35)
                app.text("›", 1325, y + 13, 28, MINT, 35)
            color = GOLD if self.missing(key) or self.cfg[key] == "talk" else WHITE
            app.text(value, 609, y + 18, 22, color, 694)
        help_text = (
            tr("Préparation du module vocal…") if self.future else self.warning or self.hint()
        )
        app.text(help_text, 76, 731, 20, GOLD if self.warning else MINT, 1280)
        if not compact:
            msg = (
                "Micro actif · Les autres joueurs du salon peuvent vous entendre dès la connexion."
                if self.cfg["online"] == "talk"
                else "Le vocal utilise la connexion du jeu. Aucun code ni adresse à saisir."
            )
            app.text(tr(msg), 76, 767, 18, GOLD if self.cfg["online"] == "talk" else GREY, 1280)
        elif self.cfg["online"] != "off" and ROWS[self.row] != "address":
            app.text(
                tr(
                    "Hors du réseau local, la voix utilise une adresse directe, distincte du tunnel du jeu."
                ),
                76,
                767,
                18,
                GREY,
                1280,
            )
        if not self.future:
            app.hint("ok", tr("Modifier"), 72, 828, 220)
            app.hint("search", tr("Actualiser"), 300, 828, 245)
            if ROWS[self.row] == "code":
                app.hint("save", tr("Nouveau code"), 562, 828, 252)
            app.hint("launch", tr("Enregistrer"), 852, 828, 282)
        app.hint("back", tr("Annuler"), 1176, 828, 210)
        if app.keyboard:
            app.draw_keyboard()
            app.box((0, 799, 1440, 101), (11, 17, 29))
            app.hint("ok", tr("Saisir"), 72, 828, 265)
            app.hint("save", tr("Valider"), 358, 828, 265)
            app.hint("back", tr("Annuler"), 1176, 828, 210)
            if app.notice_until > time.monotonic():
                app.text(app.notice, 224, 748, 18, GOLD, 990)
        app.present()
