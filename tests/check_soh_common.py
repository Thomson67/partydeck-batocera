"""Shared SoH base, player-only audio, graphics settings and logo installation."""
import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'  # Existing French UI contract checks.
import copy
import json
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

scripts = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(scripts))
import partydeck_anchor as anchor
from partydeck_theme import FIGURINES_LAYOUT, FIGURINE_PATH, figurine_layout, install_logo, logo_elements

common = json.loads((scripts.parent / "templates/soh-common.json").read_text())
assert "RoomId" not in common["CVars"]["gRemote"]["Anchor"]
common["CVars"]["gSettings"]["Volume"] = dict(MainMusic=70, SubMusic=65, Fanfare=80, SFX=90, Master=40)
original = copy.deepcopy(common)
options = anchor.graphics_defaults()
options.update(internal_resolution=1.5, msaa=8, vsync=False, texture_filter=2)
for index in range(4):
    data = copy.deepcopy(common)
    anchor.apply_graphics(data, options, index)
    graphics = data['CVars']['gSettings']
    assert graphics['InternalResolution'] == 1.5 and graphics['MSAAValue'] == 8
    assert graphics['VsyncEnabled'] == 0 and graphics['TextureFilter'] == 2
    assert graphics['AdvancedResolution']['PixelPerfectMode'] == 0
    assert graphics['Volume']['SFX'] == 90 and graphics['Volume']['Master'] == 40
    for key in ('MainMusic', 'SubMusic', 'Fanfare'):
        assert graphics['Volume'][key] == (common['CVars']['gSettings']['Volume'][key] if index == 0 else 0)
assert common == original
options['music_j1_only'] = False
anchor.apply_graphics(data := copy.deepcopy(common), options, 3)
assert data['CVars']['gSettings']['Volume']['MainMusic'] == 70

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    # Local ROM theme wraps the selected Windows layout without changing it.
    assets = root / "assets"
    assets.mkdir()
    (assets / "windows-party.png").write_bytes(b"logo")
    themes = root / "themes"
    native = themes / "custom/windows/theme.xml"
    native.parent.mkdir(parents=True)
    native.write_text("<theme><formatVersion>7</formatVersion></theme>")
    cfg = root / "es_settings.cfg"
    cfg.write_text('<config><string name="ThemeSet" value="custom"/></config>')
    roms = root / "roms"
    assert install_logo(root, roms, cfg, (themes,))
    theme = ET.parse(roms / "theme.xml")
    assert theme.findtext("include") == str(native)
    assert theme.findtext("view/image/path") == str(assets / "windows-party.png")
    before = (roms / "theme.xml").read_bytes()
    assert install_logo(root, roms, cfg, (themes,))
    assert (roms / "theme.xml").read_bytes() == before
    assert native.read_text() == "<theme><formatVersion>7</formatVersion></theme>"
    included = native.parent / "headers.xml"
    included.write_text('<theme><include>theme.xml</include><feature supported="grid">'
                        '<view name="basic,detailed,grid,video,gamecarousel">'
                        '<image name="systemLogo" extra="true"><path>../windows/logo.svg</path></image>'
                        '<image name="publisher"><path>../art/consoles/windows.png</path></image>'
                        '</view></feature></theme>')
    native.write_text('<theme><variables><headers>headers.xml</headers></variables>'
                      '<include>${headers}</include></theme>')
    assert install_logo(root, roms, cfg, (themes,))
    theme = ET.parse(roms / "theme.xml")
    for view in ("basic", "detailed", "grid", "video", "gamecarousel"):
        element = theme.find(f"view[@name='{view}']/image[@name='systemLogo']")
        assert element is not None and element.get("extra") == "true"
        assert element.findtext("path") == str(assets / "windows-party.png")
        assert theme.find(f"view[@name='{view}']/image[@name='publisher']") is None
    assert "logo" in logo_elements(native)["system"]
    assert theme.find(".//image[@name='avatar']") is None
    variant = themes / "custom/config/system/systembackground/snaplegacy.xml"
    variant.parent.mkdir(parents=True)
    variant.touch()
    art = assets / "animatics"
    art.mkdir()
    for filename in ("background.jpg", "avatar.png", "claptrap-wave.glsl"):
        (art / filename).touch()
    (art / "figurines").mkdir()
    (art / "figurines/windows-party.png").touch()
    layout = themes / "custom" / FIGURINES_LAYOUT
    layout.parent.mkdir(parents=True)
    layout_xml = ('<theme><view name="system"><carousel name="systemcarousel"><itemTemplate>'
                  '<container>' + ''.join(f'<image name="{layer}"><path>{FIGURINE_PATH}</path></image>'
                                          for layer in ("shadow_figurine", "figurine")) +
                  '</container></itemTemplate></carousel></view></theme>')
    layout.write_text(layout_xml)
    collector = themes / "custom/config/gamelist/collector.xml"
    collector.parent.mkdir()
    collector.touch()
    layouts = ET.parse(included)
    horizontal = ET.SubElement(layouts.getroot(), "view", name="system", ifSubset="SystemView:horizontal")
    image = ET.SubElement(horizontal, "image", name="Color Logos", extra="static")
    ET.SubElement(image, "path").text = "./art/logos/${system.theme}.png"
    layouts.write(included)
    assert install_logo(root, roms, cfg, (themes,))
    theme = ET.parse(roms / "theme.xml")
    for layer, filename in (("BG_snapLegacy", "background.jpg"), ("avatar", "avatar.png")):
        image = theme.find(f"view[@name='system']/image[@name='{layer}']")
        assert image.get("ifSubset") == "systembackground:snap legacy"
        assert image.findtext("path") == str(art / filename)
    system = theme.find("view[@name='system']")
    for layer in ("Color", "Logos"):
        image = system.find(f"image[@name='{layer}']")
        assert image.findtext("path") == str(assets / "windows-party.png")
        assert "extra" not in image.attrib
    heading = system.find("image[@name='color_Logos'][@ifSubset='SystemView:figurines']")
    assert heading.findtext("visible") == "false"
    assert system.findtext("image[@name='logo']/path") == str(assets / "windows-party.png")
    assert system.findtext("image[@name='avatar']/size") == "0 0.53"
    assert system.findtext("image[@name='avatar']/shader/path") == str(art / "claptrap-wave.glsl")
    assert system.findtext("image[@name='avatar2']/visible") == "false"
    assert system.findtext("image[@name='BG_snapLegacy']/zIndex") == "14"
    for layer in ("background-smooth", "randomImage", "partydeck_salon"):
        assert system.findtext(f"image[@name='{layer}']/path") == str(art / "background.jpg")
    assert system.find("image[@name='background-smooth']").get("ifSubset") == "systembackground:smooth wallpaper"
    salon = str(art / "background.jpg")
    game_views = theme.find("view[@name='detailed, grid, gamecarousel']")
    game_art = game_views.find("image[@name='background-art']")
    assert game_art.findtext("default") == salon
    assert [(p.get("ifSubset"), p.text) for p in game_art.findall("path")] == [("backgroundDisplay:legacy", salon)]
    for selector in ("view[@name='gamecarousel']", "customView[@name='collector']"):
        assert theme.findtext(f"{selector}/image[@name='background-default-fanart']/path") == salon
    layout_updated = layout.read_text()
    for path in ET.fromstring(layout_updated).findall(".//itemTemplate/container/image/path"):
        assert "{system:name}" in path.text and FIGURINE_PATH in path.text
    assert install_logo(root, roms, cfg, (themes,))
    assert layout.read_text() == layout_updated
    assert figurine_layout(layout_updated, art, restore=True) == layout_xml
    (roms / "theme.xml").write_text("<theme><!-- personal --></theme>")
    assert not install_logo(root, roms, cfg, (themes,))
    assert "personal" in (roms / "theme.xml").read_text()
print("Story Co-op : graphismes partagés, musique J1 et thème local vérifiés.")
