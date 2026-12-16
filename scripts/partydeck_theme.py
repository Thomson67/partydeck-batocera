"""Use native Windows Party artwork when available, with a generic Windows logo fallback."""
import fcntl
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from partydeck_i18n import tr

SYSTEM_MARKER = "Système géré par PartyDeck Batocera"
MARKER = "Logo géré par Windows Party"
VIEWS = ("system", "basic", "detailed", "grid", "video", "gamecarousel")


def logo_elements(source):
    """Find named header logos in included layouts, including theme extras."""
    found = {view: {"logo": {}} for view in VIEWS}
    visited = set()
    variables = {"system.theme": "windows", "system.name": "windows-party"}

    def expand(value):
        for key, replacement in variables.items():
            value = value.replace("${" + key + "}", replacement)
        return value.replace("$system", "windows")

    def inspect(path):
        path = path.resolve()
        if path in visited or len(visited) >= 500 or not path.is_file():
            return
        visited.add(path)
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            return
        for group in root.iter("variables"):
            for node in group:
                if node.text:
                    variables[node.tag] = expand(node.text.strip())
        for node in root.iter("include"):
            value = expand((node.text or "").strip())
            if value and "$" not in value:
                inspect(path.parent / value)
        for view in root.iter("view"):
            scopes = [v for v in re.split(r"[\s,]+", view.get("name", "")) if v in VIEWS]
            for image in view.findall("image"):
                names = re.split(r"[\s,]+", image.get("name", ""))
                asset = expand(image.findtext("path", "")).lower()
                windows_asset = (Path(asset).stem in {"windows-logo", "windows_logo"}
                                 or (Path(asset).stem == "windows" and Path(asset).parent.name in {"logo", "logos"})
                                 or ("windows/" in asset and "logo" in Path(asset).name))
                for name in names:
                    normalized = re.sub(r"[^a-z0-9]", "", name.lower())
                    if name and (normalized in {"logo", "systemlogo", "logosystem", "headerlogo", "logoheader", "mdsystemlogo", "logosmall", "logo2"}
                                 or windows_asset):
                        for scope in scopes:
                            attributes = {key: image.attrib[key] for key in ("extra",) if key in image.attrib}
                            found[scope][name] = attributes
    inspect(source)
    return found


# ES registers each set by directory stem. Later roots take precedence.
THEME_ROOTS = (Path("/userdata/themes"), Path("/usr/share/emulationstation/themes"),
               Path("/userdata/system/configs/emulationstation/themes"), Path("/etc/emulationstation/themes"))


def active_theme(settings):
    name = "es-theme-carbon"
    if settings.is_file():
        for entry in ET.parse(settings).iter("string"):
            if entry.get("name") == "ThemeSet":
                name = entry.get("value", "")
    if not name or Path(name).name != name or name == "..":
        return None
    for root in reversed(THEME_ROOTS):
        if not root.is_dir():
            continue
        direct = root / name
        if direct.is_dir() and direct.stem == name:
            return direct
        # A theme distributed in a versioned directory may have a suffix.
        for folder in root.iterdir():
            if folder.stem == name and not folder.name.startswith(".") and folder.is_dir():
                return folder
    return None


def system_theme(selected):
    """Use the native system ID for dedicated layouts and shared theme sets."""
    if selected is not None:
        if (selected / "windows-party/theme.xml").is_file():
            return "windows-party"
        if (selected / "theme.xml").is_file() and (
                (selected / "system/windows-party").is_dir() or
                (selected / "art/logos/windows-party.png").is_file() or
                (selected / "config/layouts/windows-party.xml").is_file()):
            return "windows-party"
    return "windows"


def theme_status(selected, key, roms):
    local = tr("Fichier local présent") if (roms / "theme.xml").is_file() else tr("Aucun fichier local")
    print(f"PartyDeck ES • {selected or '—'} • <theme>{key}</theme> • {local}", flush=True)


def install_logo(base, roms, selected, *, reuse=False):
    from partydeck_profiles import atomic_write

    destination = roms / "theme.xml"
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        return False
    previous = destination.read_bytes() if destination.is_file() else None
    if previous is not None and MARKER.encode() not in previous:
        return False
    # Older Animatics-DX overrides can include the same layout as the generic
    # fallback, but still hide layers and reference the removed bundled art.
    legacy = previous is not None and (b"/assets/animatics/" in previous or b"ifSubset=" in previous)

    # A local theme.xml overrides the entire theme set in EmulationStation.
    # Retire only our generated file when the selected set supplies its own art.
    source = None
    if selected is not None:
        source = next((p for p in (selected / "windows/theme.xml", selected / "theme.xml") if p.is_file()), None)
    native = system_theme(selected) == "windows-party"
    if previous is not None and (native or (source is None and legacy)):
        destination.unlink()
        return True
    if native or source is None:
        return False
    if reuse and previous is not None and not legacy:
        # No need to traverse the whole theme on every launch.
        try:
            if ET.fromstring(previous).findtext("include") == str(source.absolute()):
                return False
        except ET.ParseError:
            pass  # Rebuild a damaged generated file.
    logo = base / "assets" / "windows-party.png"
    if not logo.is_file():
        return False
    # EmulationStation checks ROM/theme.xml before the current theme set. Include
    # the existing Windows layout, overriding artwork only for Windows Party.
    root = ET.Element("theme")
    root.append(ET.Comment(" " + MARKER + " "))
    ET.SubElement(root, "formatVersion").text = "7"
    ET.SubElement(root, "include").text = str(source.absolute())
    for scope, elements in logo_elements(source).items():
        view = ET.SubElement(root, "view", name=scope)
        for name, attributes in elements.items():
            # ES inherits "extra" from the active system layout. Repeating it
            # here would create drawable logos belonging to inactive subsets.
            image = ET.SubElement(view, "image", name=name,
                                  **({} if scope == "system" else attributes))
            ET.SubElement(image, "path").text = str(logo.absolute())
            ET.SubElement(image, "color").text = "FFFFFFFF"
    ET.indent(root, space="  ")
    atomic_write(destination, ET.tostring(root, encoding="unicode") + "\n", 0o644)
    print("Logo Windows Party activé pour le thème " + selected.name)
    return True


def refresh_theme(base, *, report=False):
    """Refresh only our ES theme selection, even if the package is up to date."""
    from partydeck_migrate import LIBRARY_NAME
    from partydeck_profiles import atomic_write

    config = base.parent / "configs/emulationstation"
    path = config / "es_systems_windows-party.cfg"
    roms = base.parent / LIBRARY_NAME
    settings = config / "es_settings.cfg"
    if not settings.is_file() or not path.is_file() or path.is_symlink() or not roms.is_dir() or roms.is_symlink():
        return
    try:
        with (base / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data = path.read_bytes()
            if SYSTEM_MARKER.encode() not in data:
                return
            systems = ET.fromstring(data).findall("system")
            if len(systems) != 1 or systems[0].findtext("name") != "windows-party":
                return
            system = systems[0]
            current = system.findtext("theme")
            if current not in ("windows", "windows-party") or system.findtext("path") != str(roms):
                return
            selected = active_theme(settings)
            if selected is None or not any((selected / name).is_file() for name in
                                           ("theme.xml", "windows/theme.xml", "windows-party/theme.xml")):
                if report:
                    theme_status(selected, current, roms)
                return
            target = system_theme(selected)
            old_tag = f"<theme>{current}</theme>".encode()
            if data.count(old_tag) != 1:
                return
            # Keep all other ES options, comments, line endings and permissions.
            changed = current != target
            if changed:
                updated = data.replace(old_tag, f"<theme>{target}</theme>".encode())
                atomic_write(path, updated.decode("utf-8"), path.stat().st_mode & 0o777)
            if install_logo(base, roms, selected, reuse=True) or changed:
                print(tr("Redémarrez EmulationStation pour actualiser les systèmes."), flush=True)
                report = True
            if report:
                theme_status(selected, target, roms)
    except (OSError, ValueError, ET.ParseError, RuntimeError) as error:
        # The catalogue is optional when launching a game from a profile.
        print(tr("Actualisation du thème différée ({p0}).", p0=error), file=sys.stderr)


if __name__ == "__main__":
    refresh_theme(Path(__file__).resolve().parent, report=True)
