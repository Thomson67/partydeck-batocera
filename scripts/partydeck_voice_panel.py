"""Shared controller overlay for Windows Party and PartyDeck Online."""

import subprocess
import time

import partydeck_voice as voice
import partydeck_voice_audio as audio
import partydeck_voice_mic as mic
import partydeck_voice_pulse as pulse
import partydeck_voice_tags as tags
from partydeck_i18n import tr

ROWS = (
    "online",
    "connection",
    "lan",
    "input",
    "output",
    "volume",
    "mic",
    "badge_style",
    "code",
    "address",
)
LABELS = (
    "Vocal en ligne",
    "Connexion vocale en ligne",
    "Vocal en LAN",
    "Microphone",
    "Sortie vocale",
    "Volume des voix",
    "Test et réglages du micro",
    "Indicateur vocal",
    "Code du groupe en ligne",
    "IPv4 de l’hôte vocal",
)
MODES = {"off": "Désactivé", "listen": "Écoute seule", "talk": "Micro actif"}
CONNECTIONS = {"room": "Salon automatique", "private": "Groupe privé"}
MIC_ROWS = ("test", "activation", "gain", "threshold", "hold_ms", "output_test")
MIC_LABELS = (
    "Tester le micro",
    "Transmission",
    "Gain du micro",
    "Seuil d’activation",
    "Délai de coupure",
    "Tester la sortie",
)
MIC_MODES = {"continuous": "En continu", "voice": "À la voix"}
MIC_HINTS = (
    "Parlez pendant 4 s. Le micro se ferme avant la réécoute sur la sortie vocale.",
    "À la voix envoie le son quand il dépasse le seuil. En continu transmet aussi les sons faibles.",
    "Le gain agit sur la voix envoyée. Réduisez-le si le signal sature.",
    "Un seuil plus bas détecte les voix faibles. Relevez-le pour ignorer le bruit ambiant.",
    "La voix reste ouverte après le dernier son détecté pour préserver la fin des mots.",
    "Un bip continu de 2 s permet de vérifier la sortie vocale. Le micro reste fermé.",
)
MIC_STATUS = {
    "ready": "Prêt · Micro fermé",
    "opening": "Ouverture du micro…",
    "opening_output": "Ouverture de la sortie…",
    "tone": "Bip de référence",
    "interrupted": "Coupures détectées",
    "calibrating": "Gardez le silence…",
    "recording": "Parlez maintenant",
    "replaying": "Réécoute · Micro fermé",
    "done": "Test terminé",
    "calibrated": "Seuil ajusté · À la voix",
    "noise_error": "Calibrage à refaire",
    "quiet": "Aucune voix transmise",
    "error": "Test indisponible",
    "cancelled": "Test annulé",
}
MINT = (86, 237, 199)
WHITE = (244, 248, 255)
GREY = (169, 190, 216)
GOLD = (255, 201, 90)


def label(mode):
    return tr(MODES[mode])


class Panel:
    def __init__(self, app, *, discover=True):
        self.row = 0
        self.mic_row = None
        self.test = None
        self.testing = False
        self.future = None
        self.cfg = app.voice_config.copy()
        app.notice_until = 0
        self.warning = ""
        if discover:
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
        if key == "badge_style":
            return tr(tags.style_label(self.cfg))
        if key == "mic":
            return tr(MIC_MODES[self.cfg["activation"]]) + "     ›"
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
        if self.testing:
            if not self.test.thread.is_alive():
                self.testing = False
                if self.test.phase == "calibrated" and self.test.suggestion is not None:
                    self.cfg.update(activation="voice", threshold=self.test.suggestion)
            return True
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
        if self.mic_row is not None:
            self.mic_action(app, action)
            return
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
        elif action == "save" or (key == "mic" and action == "ok"):
            self.mic_row = 0
            self.test = None
        elif action in ("left", "right", "ok"):
            step = -1 if action == "left" else 1
            if key == "mic":
                return
            if key == "badge_style":
                tags.cycle_style(self.cfg, step)
            elif key in ("code", "address"):
                if action == "ok":
                    self.edit(app, key)
            elif key == "volume":
                self.cfg[key] = min(audio.MAX_VOLUME, max(0, self.cfg[key] + step * 5))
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

    def stop_test(self):
        if self.testing:
            self.test.cancel()

    def mic_action(self, app, action):
        if self.testing:
            if action in ("back", "voice"):
                self.stop_test()
            return
        if self.future:
            if action == "back":
                app.voice_panel = None
            return
        self.warning = ""
        key = MIC_ROWS[self.mic_row]
        if action in ("back", "voice"):
            self.mic_row = None
            self.test = None
        elif action == "launch":
            self.confirm(app)
        elif action in ("up", "down"):
            self.mic_row = (self.mic_row + (1 if action == "down" else -1)) % len(MIC_ROWS)
        elif action in ("save", "search") or (action == "ok" and key in ("test", "output_test")):
            output_only = action == "ok" and key == "output_test"
            if (
                not self.audio_available
                or self.missing("output")
                or (not output_only and self.missing("input"))
            ):
                self.warning = tr("Choisissez un périphérique disponible ou actualisez la liste.")
                return
            if not self.cfg["volume"] and action != "search":
                self.warning = tr("Augmentez le volume des voix pour entendre la réécoute.")
                return
            self.test = mic.MicTest(self.cfg, calibrate=action == "search", output_only=output_only)
            self.testing = True
            self.test.start()
        elif action in ("left", "right", "ok") and key not in ("test", "output_test"):
            self.test = None
            if key == "activation":
                self.cfg[key] = "voice" if self.cfg[key] == "continuous" else "continuous"
            else:
                low, high, step = mic.LIMITS[key]
                self.cfg[key] = max(
                    low, min(high, self.cfg[key] + (-step if action == "left" else step))
                )
                if key != "gain":
                    self.cfg["activation"] = "voice"

    def hint(self):
        key = ROWS[self.row]
        if key == "badge_style":
            return tr(
                "Choisissez la couleur du pseudo et son fond. X / Carré dans le salon vocal masque ou réaffiche le dernier style."
            )
        if key == "mic":
            return tr(
                "Réglez la sensibilité et testez votre micro en local, sans rejoindre de salon."
            )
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
                "Micro actif utilise vos réglages de transmission. Écoute seule garde le micro fermé en partie."
            )
        if key == "volume":
            return tr(
                "Jusqu’à 200 % pour les voix reçues. Le son du jeu et le gain du micro restent inchangés."
            )
        if key == "output":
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

    def draw_mic(self, app):
        test = self.test
        phase = test.phase if test else "ready"
        busy = self.testing or self.future is not None
        threshold = self.cfg["threshold"]
        gated = self.cfg["activation"] == "voice"
        app.text(tr("Test et réglages du micro"), 70, 46, 36, WHITE, 970)
        app.text(tr("TEST LOCAL"), 1122, 64, 20, MINT, 245)
        app.text(self.value("input"), 73, 116, 20, GREY, 1260)
        app.box((68, 166, 734, 534), (20, 30, 46))
        values = (
            tr("Parler 4 s"),
            tr(MIC_MODES[self.cfg["activation"]]),
            str(self.cfg["gain"]) + " %",
            str(threshold) + " dB",
            str(self.cfg["hold_ms"]) + " ms",
            tr("Bip de 2 s"),
        )
        for i, (label_text, value) in enumerate(zip(MIC_LABELS, values)):
            top = 184 + i * 84
            selected = i == self.mic_row and not busy
            color = MINT if selected else (GREY if (not gated and i in (3, 4)) else WHITE)
            app.box(
                (84, top, 702, 76),
                (26, 60, 74) if selected else (26, 39, 58),
                MINT if selected else None,
            )
            app.text(tr(label_text), 108, top + 22, 22, color, 338)
            app.text(value, 505, top + 22, 22, color, 241)
            if selected and MIC_ROWS[i] not in ("test", "output_test"):
                app.text("‹", 464, top + 17, 28, MINT, 32)
                app.text("›", 741, top + 17, 28, MINT, 32)

        app.box((824, 166, 548, 534), (20, 30, 46))
        app.text(tr("NIVEAU DU MICRO"), 856, 195, 18, GREY, 462)
        warn = phase in ("error", "quiet", "noise_error", "interrupted")
        app.text(tr(MIC_STATUS[phase]), 856, 239, 28, GOLD if warn else WHITE, 495)
        x, y = 858, 333
        db = test.level if test else -80
        for n in range(40):
            segment = -60 + (n + 1) * 1.5
            color = MINT if segment <= -12 else GOLD if segment <= -4 else (255, 111, 113)
            app.box((x + n * 12, y, 8, 50), color if segment <= db else (48, 66, 88))
        if gated:
            app.box((x + int((threshold + 60) * 8), y - 13, 3, 76), WHITE)
        for n, label_text in enumerate(("-60", "-45", "-30", "-15", "0")):
            app.text(label_text, x - 6 + n * 118, 404, 16, GREY, 51)
        if test and test.output_only:
            signal = tr("Micro fermé")
        elif test and test.clipped:
            signal = tr("Saturation · Baissez le gain")
        elif phase == "recording":
            signal = tr("Son détecté") if test.active else tr("Sous le seuil")
        elif test and test.peak > -79:
            signal = tr("Niveau maximal · {level} dB", level=round(test.peak))
        else:
            signal = (
                tr("Trait blanc · Seuil d’activation") if gated else tr("Transmission continue")
            )
        app.text(signal, 856, 460, 20, GOLD if test and test.clipped else MINT, 480)
        app.box((858, 518, 476, 10), (48, 66, 88))
        if test and test.progress > 0:
            app.box((858, 518, max(4, round(476 * test.progress)), 10), MINT)
        app.text(tr("SORTIE DE RÉÉCOUTE"), 856, 573, 18, GREY, 475)
        app.text(self.value("output"), 856, 615, 20, WHITE, 483)
        guide = {
            "error": "Impossible d’ouvrir les périphériques. Vérifiez le micro et la sortie vocale.",
            "interrupted": "La sortie a perdu du son. Essayez une autre sortie vocale puis relancez le test.",
            "tone": MIC_HINTS[-1],
            "quiet": "Vérifiez le micro, montez le gain ou abaissez le seuil.",
            "noise_error": "Niveau trop faible ou trop élevé. Vérifiez le micro et recommencez au calme.",
            "calibrating": "Ne parlez pas pendant 2 s. Le bruit de la pièce sert à régler le seuil.",
            "calibrated": "Seuil ajusté au bruit ambiant. Testez votre voix puis enregistrez pour le conserver.",
            "recording": "Parlez pendant 4 s. Le test reste sur ce PC et ne crée aucun fichier.",
            "replaying": "Vous entendez le résultat du gain et du seuil choisis. Le micro est fermé.",
        }
        help_text = (
            tr("Préparation du module vocal…")
            if self.future
            else self.warning or tr(guide.get(phase, MIC_HINTS[self.mic_row]))
        )
        app.text(help_text, 73, 729, 20, GOLD if self.warning or warn else MINT, 1294)
        app.text(
            tr(
                "Calibrer mesure 2 s de silence et active le mode À la voix. Le test ne rejoint aucun salon."
            ),
            73,
            766,
            18,
            GREY,
            1294,
        )
        if not busy:
            app.hint("ok", tr("Choisir"), 72, 828, 220)
            app.hint("save", tr("Test micro"), 312, 828, 228)
            app.hint("search", tr("Calibrer"), 567, 828, 225)
            app.hint("launch", tr("Enregistrer"), 837, 828, 302)
        app.hint("back", tr("Annuler") if busy else tr("Retour"), 1176, 828, 210)
        app.present()

    def draw(self, app):
        if app.layout_target != app.screen.get_size():
            app.resize_layout(app.screen.get_size())
        app.canvas.fill((11, 17, 29))
        if self.mic_row is not None:
            self.draw_mic(app)
            return
        for i, h in enumerate((12, 24, 44, 31, 16, 24, 10)):
            app.box((70 + 9 * i, 78 - h // 2, 5, h), MINT)
        app.text(voice.TITLE, 153, 51, 36, WHITE, 520)
        app.text(tr("PARAMÈTRES AUDIO"), 1010, 67, 20, GREY, 370)
        app.text(
            tr("Un profil vocal par PC · Le micro reste fermé en dehors du test dans ce menu"),
            72,
            120,
            20,
            GREY,
            1250,
        )
        compact = self.cfg["connection"] == "private"
        for i, key in enumerate(self.rows()):
            y = 166 + i * (55 if compact else 69)
            dy = 10 if compact else 16
            selected = self.row == i
            app.box(
                (68, y, 1304, 49 if compact else 61),
                (26, 60, 74) if selected else (24, 34, 52),
                MINT if selected else None,
            )
            app.text(tr(LABELS[i]), 94, y + dy, 22, MINT if selected else WHITE, 435)
            value = self.value(key)
            if selected and key not in ("code", "address", "mic"):
                app.text("‹", 558, y + dy - 5, 28, MINT, 35)
                app.text("›", 1325, y + dy - 5, 28, MINT, 35)
            color = GOLD if self.missing(key) or self.cfg.get(key) == "talk" else WHITE
            app.text(value, 609, y + dy, 22, color, 694)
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
        if not self.future and (self.cfg["online"] != "off" or self.cfg["lan"] != "off"):
            app.text(
                tr(
                    "Salon vocal en jeu · Maintenez HK + Haut de la croix, puis relâchez. Clavier · Ctrl + F8"
                ),
                76,
                795,
                18,
                MINT,
                1280,
            )
        if not self.future:
            app.hint("ok", tr("Modifier"), 72, 828, 220)
            app.hint("search", tr("Actualiser"), 300, 828, 245)
            if ROWS[self.row] == "code":
                app.hint("save", tr("Nouveau code"), 562, 828, 252)
            else:
                app.hint("save", tr("Test micro"), 562, 828, 252)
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


BO3_VOICE = {
    "game": "Réglage du jeu",
    "on": "Activé",
    "off": "Désactivé",
    "private": "Groupe privé PartyDeck",
}


class BO3Panel(Panel):
    """Native choices never need PartyDeck Voice devices or a module download."""

    def __init__(self, app, path):
        super().__init__(app, discover=False)
        saved = app.bo_voice
        self.path = path
        self.private = False
        self.row = tuple(BO3_VOICE).index(saved["mode"])
        self.role = saved.get("role", "join")
        self.cfg.update(connection="private", lan="off", online=saved.get("online", "listen"),
                        address=saved.get("address", self.cfg["address"]),
                        code=saved.get("code", self.cfg["code"]))

    def rows(self):
        if not self.private:
            return tuple(BO3_VOICE)
        rows = ("role", "online", "code")
        return rows if self.role == "host" else rows + ("address",)

    def commit(self, app):
        from partydeck_bo3_online import save_voice

        choice = {"mode": "private" if self.private else self.rows()[self.row]}
        if self.private:
            choice.update(role=self.role, **{key: self.cfg[key] for key in ("online", "code", "address")})
        try:
            app.bo_voice = save_voice(self.path, choice)
        except (OSError, ValueError):
            self.warning = tr("Impossible d’enregistrer les paramètres Voice.")
            return
        app.voice_panel = None
        app.toast(tr("Vocal BOIII enregistré pour le prochain lancement."))

    def action(self, app, action):
        if app.keyboard:
            app.keyboard_action("save" if action == "launch" else action)
            return
        if action in ("back", "voice"):
            if self.private and action == "back" and not self.future:
                self.private = False
                self.row = tuple(BO3_VOICE).index("private")
                self.warning = ""
            else:
                app.voice_panel = None
            return
        if self.future:
            return
        if action in ("up", "down"):
            self.row = (self.row + (1 if action == "down" else -1)) % len(self.rows())
            return
        key = self.rows()[self.row]
        if not self.private:
            if action in ("ok", "launch"):
                if key == "private":
                    self.private = True
                    self.row = 0
                    self.refresh()
                else:
                    self.commit(app)
        elif action == "launch":
            if not self.cfg["code"]:
                self.row = self.rows().index("code")
                self.warning = tr("Créez un code ou entrez celui de l’hôte vocal.")
            else:
                self.confirm(app)
        elif action == "search":
            self.refresh()
        elif key == "code" and action == "save":
            self.cfg["code"] = voice.new_code()
            self.warning = ""
        elif key in ("code", "address") and action == "ok":
            self.edit(app, key)
        elif action in ("ok", "left", "right"):
            if key == "role":
                self.role = "host" if self.role == "join" else "join"
                if self.role == "host" and not self.cfg["code"]:
                    self.cfg["code"] = voice.new_code()
                    self.warning = ""
            elif key == "online":
                self.cfg[key] = "talk" if self.cfg[key] == "listen" else "listen"

    def draw(self, app):
        if app.layout_target != app.screen.get_size():
            app.resize_layout(app.screen.get_size())
        app.canvas.fill((11, 17, 29))
        app.text("Black Ops III", 72, 55, 36, WHITE, 680)
        app.text(tr("Groupe privé PartyDeck") if self.private else tr("Vocal BOIII"), 72, 116, 23, MINT, 910)
        titles = {"role": tr("Rôle vocal de ce PC"), "online": tr("Microphone"),
                  "code": tr("Code du groupe en ligne"), "address": tr("IPv4 de l’hôte vocal")}
        help_lines = {
            "game": tr("Laisser BOIII gérer le vocal sans changer son réglage."),
            "on": tr("Activer le chat du jeu. Le mode micro ouvert ou appuyer pour parler reste celui du jeu."),
            "off": tr("Couper le chat du jeu et ne pas lancer PartyDeck Voice."),
            "private": tr("Parler entre amis avec un code commun. Le chat du jeu sera coupé."),
        }
        for i, key in enumerate(self.rows()):
            y = 201 + 113*i
            selected = i == self.row
            app.box((68, y, 1304, 97), (26, 60, 74) if selected else (24, 34, 52), MINT if selected else None)
            if self.private:
                if key == "role":
                    caption = tr("Héberger le vocal") if self.role == "host" else tr("Rejoindre le vocal")
                elif key == "code" and self.cfg["code"] and selected:
                    code = self.cfg[key]
                    caption = "  ".join(code[j:j+4] for j in range(0, len(code), 4))
                else:
                    caption = self.value(key)
                app.text(titles[key], 97, y+32, 23, WHITE, 437)
                app.text("‹  "+caption+"  ›" if key in ("role", "online") else caption,
                         569, y+32, 22, MINT if selected else WHITE, 768)
            else:
                app.text(tr(BO3_VOICE[key]), 97, y+14, 23, MINT if selected else WHITE, 860)
                app.text(help_lines[key], 97, y+53, 19, GREY, 1210)
                if app.bo_voice["mode"] == key:
                    app.text(tr("Sélectionné"), 1150, y+16, 18, MINT, 193)
        info = (tr("Un seul hôte vocal par groupe, même si tous les joueurs rejoignent le même serveur Ezz.")
                if self.private else tr("Ce choix concerne uniquement Black Ops III en ligne sur ce PC."))
        app.text(tr("Préparation du module vocal…") if self.future else self.warning or info,
                 72, 688, 20, GOLD if self.warning else GREY, 1294)
        if self.private:
            app.text(tr("Sur le même réseau, laissez l’adresse vide. À distance, indiquez l’IPv4 de l’hôte vocal."),
                     72, 730, 18, GREY, 1294)
            app.hint("launch", tr("Enregistrer"), 828, 828, 308)
            app.hint("search", tr("Actualiser"), 562, 828, 237)
            if self.rows()[self.row] == "code":
                app.hint("save", tr("Nouveau code"), 300, 828, 256)
        app.hint("ok", tr("Choisir"), 72, 828, 218)
        app.hint("back", tr("Retour"), 1180, 828, 201)
        if app.keyboard:
            app.draw_keyboard()
            app.box((0, 798, 1440, 102), (11, 17, 29))
            app.hint("ok", tr("Saisir"), 72, 828, 265)
            app.hint("launch", tr("Valider"), 430, 828, 300)
            app.hint("back", tr("Annuler"), 1176, 828, 210)
            if app.notice_until > time.monotonic():
                app.text(app.notice, 224, 748, 18, GOLD, 990)
        app.present()
