"""Use native Windows Party artwork when available, with a generic Windows logo fallback."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET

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


THEME_ROOTS = (Path("/userdata/themes"), Path("/usr/share/emulationstation/themes"))


def active_theme(settings):
    name = "es-theme-carbon"
    if settings.is_file():
        entry = ET.parse(settings).find(".//string[@name='ThemeSet']")
        if entry is not None:
            name = entry.get("value", name)
    if not name or Path(name).name != name or name == "..":
        raise ValueError("Nom de thème EmulationStation invalide.")
    return next((root / name for root in THEME_ROOTS if (root / name).is_dir()), None)


def system_theme(selected):
    """Use the native system ID for dedicated layouts and shared theme sets."""
    if selected is not None and (
            (selected / "windows-party/theme.xml").is_file()
            or ((selected / "theme.xml").is_file() and (selected / "system/windows-party").is_dir())):
        return "windows-party"
    return "windows"


def install_logo(base, roms, selected):
    from partydeck_profiles import atomic_write

    destination = roms / "theme.xml"
    if destination.is_symlink() or (destination.exists() and
            (not destination.is_file() or MARKER.encode() not in destination.read_bytes())):
        return False

    # A local theme.xml overrides the entire theme set in EmulationStation.
    # Retire only our generated file when the selected set supplies its own art.
    source = None
    if selected is not None and system_theme(selected) == "windows":
        source = next((p for p in (selected / "windows/theme.xml", selected / "theme.xml") if p.is_file()), None)
    if source is None:
        destination.unlink(missing_ok=True)
        return False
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
