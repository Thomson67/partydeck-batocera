"""Story Co-op graphics and shared hooks for the native Wine launcher."""
from partydeck_i18n import tr
from pathlib import PurePosixPath
import re
import shlex

VOLUME_FIELDS = (("Master", "Volume général"), ("MainMusic", "Musique principale"),
                 ("SubMusic", "Musique secondaire"), ("Fanfare", "Fanfares"),
                 ("SFX", "Bruitages et voix"))


def graphics_defaults():
    return dict(internal_resolution=1.0, msaa=4, vsync=True, texture_filter=0,
                music_j1_only=True)


def validate_graphics(options):
    if (not isinstance(options, dict)
            or type(options.get("internal_resolution")) not in (float, int)
            or not 0.5 <= options["internal_resolution"] <= 2.0
            or type(options.get("msaa")) is not int or not 1 <= options["msaa"] <= 8
            or type(options.get("vsync")) is not bool
            or type(options.get("music_j1_only")) is not bool
            or type(options.get("texture_filter")) is not int
            or options["texture_filter"] not in (0, 1, 2)):
        raise ValueError(tr("Options graphiques ou audio SoH invalides."))
    volumes = options.get("volumes", {})
    if (not isinstance(volumes, dict) or any(key not in dict(VOLUME_FIELDS) for key in volumes)
            or any(type(value) is not int or not 0 <= value <= 100 for value in volumes.values())):
        raise ValueError(tr("Les volumes SoH doivent être des entiers de 0 à 100 %."))
    return options


def apply_graphics(data, settings, index):
    options = validate_graphics(settings)
    graphics = data["CVars"].setdefault("gSettings", {})
    graphics.update(InternalResolution=float(options["internal_resolution"]),
                    MSAAValue=options["msaa"], VsyncEnabled=int(options["vsync"]),
                    TextureFilter=options["texture_filter"])
    # Advanced fixed/pixel-perfect resolution overrides the normal scale slider.
    graphics.setdefault("AdvancedResolution", {}).update(
        Enabled=0, VerticalResolutionToggle=0, PixelPerfectMode=0)
    graphics.setdefault("Volume", {}).update(options.get("volumes", {}))
    if options["music_j1_only"] and index > 0:
        graphics["Volume"].update(MainMusic=0, SubMusic=0, Fanfare=0)


def config_path(directory, relative):
    path = directory
    # Never follow a config directory into a solo save or another player's view.
    for part in PurePosixPath(relative).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(tr('Configuration SoH liée à un autre emplacement : {p0}', p0=path))
    return path


def validate_config(relative):
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".json":
        raise ValueError(tr("Le fichier SoH doit être un chemin JSON relatif au dossier de lancement."))


NATIVE_CD = re.compile(r'(\(cd "\$\{(?:WINEPOINT|GAMENAME)\}/\$\{WINE_DIR\}" && )')


def instrument_native(source, hook, prefix_argument=False, *, dll_override=None, wine_argument=False,
                      native_display=False, version_source=None, preload=None):
    # The native launcher selects/mounts the ROM and its saves before these cd
    # statements. Run the adapter synchronously there, before Wine/UMU starts.
    # Fail closed if a future Batocera changes this contract.
    pattern = NATIVE_CD
    functions = re.split(r'(?m)^(?=\w+\(\) \{)', source)
    for name in ("play_wine", "play_pc", "play_squashfs"):
        bodies = [body for body in functions if body.startswith(name + "() {")]
        if len(bodies) != 1 or len(pattern.findall(bodies[0])) != 2:
            raise RuntimeError(tr('Lanceur batocera-wine non reconnu ({p0}) : adaptateur de jeu refusé.', p0=name))
    arguments = ' "$PWD"' + (' "${WINEPOINT:-${GAMENAME}}"' if prefix_argument else '')
    if wine_argument:
        arguments += ' "${WINE}"'
    setup = shlex.join(hook) + arguments + ' && '
    if native_display:
        # Gamescope already provides the player's display. A Wine virtual
        # desktop would replace its RandR modes with an emulated list.
        setup += 'VDESKTOP= && '
    if dll_override:
        # WINE_ENV is evaluated by the native launcher for the game command.
        # Append there so an ENV assignment from autorun.cmd is kept too.
        override = ' WINEDLLOVERRIDES="${WINEDLLOVERRIDES:+${WINEDLLOVERRIDES};}"' + shlex.quote(dll_override)
        append = 'WINE_ENV+=' + shlex.quote(override)
        if version_source is not None:
            # A private directory was mounted over $PWD after the first cd.
            # Enable native loading only for the DLL staged in this view.
            filename = PurePosixPath(version_source).name
            if filename not in ('version.dll', 'xinput1_3.dll', 'td2lan.dll'):
                raise ValueError('unsupported loader')
            check = shlex.quote(str(version_source)) + f' -ef "$PWD/{filename}"'
            append = f'if [[ {check} ]]; then cd -P -- "$PWD" && {append}; fi'
        setup += append + ' && '
    if preload is not None:
        # Only the game command in this subshell. Preserve inherited preloads
        # and respect an explicit LD_PRELOAD override in the game's own ENV.
        setup += 'export LD_PRELOAD=' + shlex.quote(str(preload)) + ':"${LD_PRELOAD:-}" && '
        setup += 'export UMU_BATOCERA_EXTRA_RO=' + shlex.quote(str(preload.parent)) + ':"${UMU_BATOCERA_EXTRA_RO:-}" && '
    rewritten, count = pattern.subn(lambda m: m[0] + setup, source)
    if count < 6:
        raise RuntimeError(tr("Lanceur batocera-wine non reconnu : profil non appliqué. Aucune modification système effectuée."))
    return rewritten
