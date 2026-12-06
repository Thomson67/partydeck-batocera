"""Per-system logo override, keeping the user's current Windows theme layout."""
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from partydeck_migrate import PARTY_ROMS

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


def install_logo(base, roms=PARTY_ROMS,
                 settings=Path("/userdata/system/configs/emulationstation/es_settings.cfg"),
                 theme_roots=(Path("/userdata/themes"), Path("/usr/share/emulationstation/themes"))):
    from partydeck_profiles import atomic_write
    logo = base / "assets" / "windows-party.png"
    if not logo.is_file():
        return False
    theme_name = "es-theme-carbon"
    if settings.is_file():
        entry = ET.parse(settings).find(".//string[@name='ThemeSet']")
        if entry is not None:
            theme_name = entry.get("value", theme_name)
    if Path(theme_name).name != theme_name:
        raise ValueError("Nom de thème EmulationStation invalide.")
    selected = next((root / theme_name for root in theme_roots if (root / theme_name).is_dir()), None)
    source = None
    if selected is not None:
        source = next((p for p in (selected / "windows/theme.xml", selected / "theme.xml") if p.is_file()), None)
    if source is None:
        print("Logo Windows Party installé ; thème courant introuvable, habillage Windows conservé.")
        return False
    destination = roms / "theme.xml"
    if destination.is_symlink() or (destination.exists() and MARKER not in destination.read_text()):
        print("Thème local Windows Party personnalisé conservé ; logo disponible dans " + str(logo))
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
            image = ET.SubElement(view, "image", name=name, **attributes)
            ET.SubElement(image, "path").text = str(logo.absolute())
            ET.SubElement(image, "color").text = "FFFFFFFF"
    if (selected / "config/system/systembackground/snaplegacy.xml").is_file():
        art = base / "assets" / "animatics"
        system = root.find("view[@name='system']")
        for layer, filename, extra in (("BG_snapLegacy", "background.jpg", "true"),
                                       ("avatar", "avatar.png", "static")):
            if (art / filename).is_file():
                image = ET.SubElement(system, "image", name=layer, extra=extra,
                                      ifSubset="systembackground:snap legacy")
                ET.SubElement(image, "path").text = str((art / filename).absolute())
                if layer == "avatar":
                    # One dimension lets ES derive the width from the PNG even
                    # when the inherited Windows avatar has a fixed size.
                    ET.SubElement(image, "size").text = "0 0.53"
                    wave = art / "claptrap-wave.glsl"
                    if wave.is_file():
                        shader = ET.SubElement(image, "shader")
                        ET.SubElement(shader, "path").text = str(wave.absolute())
                else:
                    # Above the scenery, below Snap Legacy's frame/mask (15).
                    ET.SubElement(image, "zIndex", ifSubset="SystemView:wheel-animatics").text = "14"
        saw = ET.SubElement(system, "image", name="avatar2", extra="static",
                            ifSubset="systembackground:snap legacy")
        ET.SubElement(saw, "visible").text = "false"
    ET.indent(root, space="  ")
    atomic_write(destination, ET.tostring(root, encoding="unicode") + "\n", 0o644)
    print("Logo Windows Party activé pour le thème " + theme_name)
    return True


if __name__ == "__main__":
    install_logo(Path(sys.argv[1]))
