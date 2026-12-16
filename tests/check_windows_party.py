"""Regression checks for custom-system launchers and private player save paths."""
import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'  # Existing French UI contract checks.
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

script = Path(__file__).resolve().parents[1] / "scripts/partydeck-batocera-coop.py"
sys.path.insert(0, str(script.parent))
spec = importlib.util.spec_from_file_location("party", script)
party = importlib.util.module_from_spec(spec)
sys.modules["party"] = party
spec.loader.exec_module(party)

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    roms = root / "roms"
    saves = root / "saves"
    config = root / "es"
    stock = root / "es_systems.cfg"
    command = "emulatorlauncher %CONTROLLERSCONFIG% -system %SYSTEM% -rom %ROM% -emulator %EMULATOR% -core %CORE%"
    stock.write_text('<systemList><system><name>ports</name><command>' + command +
                     '</command><emulators><emulator name="sh"><cores><core default="true">sh</core>'
                     '</cores></emulator></emulators></system></systemList>')
    with patch.object(party, "PARTY_ROMS", roms), patch.object(party, "PARTY_SAVES", saves):
        party.install_system(config, stock)
        party.install_system(config, stock)
    system_path = config / "es_systems_windows-party.cfg"
    system = ET.parse(system_path).find("system")
    assert system.findtext("fullname") == "Windows Party"
    assert system.findtext("name") == "windows-party"
    assert system.findtext("command") == command.replace("%SYSTEM%", "ports")
    assert system.findtext("path") == str(roms)
    assert system.findtext("platform") == "windows"
    assert system.find("group") is None
    assert system.find("emulators/emulator").get("name") == "sh"
    assert system.findtext("theme") == "windows"

    # Upgrade a fallback layout to a native theme without patching the theme.
    themes = root / "themes"
    selected = themes / "renamed"
    selected.mkdir(parents=True)
    (selected / "theme.xml").write_text("<theme/>")
    (config / "es_settings.cfg").write_text('<config><string name="ThemeSet" value="renamed"/></config>')
    (root / "assets").mkdir()
    (root / "assets/windows-party.png").write_bytes(b"logo")
    local = roms / "theme.xml"
    with (patch.object(party, "PARTY_ROMS", roms), patch.object(party, "PARTY_SAVES", saves),
          patch.object(party, "__file__", str(root / script.name)), patch("partydeck_theme.THEME_ROOTS", (themes,))):
        party.install_system(config, stock)
        assert "Logo géré par Windows Party" in local.read_text()
        layout = selected / "system/windows-party/default.xml"
        layout.parent.mkdir(parents=True)
        layout.write_bytes(b"<theme><!-- native --></theme>")
        original = {p: p.read_bytes() for p in themes.rglob("*") if p.is_file()}
        for _ in range(2):
            party.install_system(config, stock)
            system = ET.parse(system_path).find("system")
            assert system.findtext("theme") == "windows-party" and system.findtext("platform") == "windows"
            assert not local.exists()
        assert {p: p.read_bytes() for p in themes.rglob("*") if p.is_file()} == original
        local.write_bytes(b"<theme><!-- personal --></theme>")
        party.install_system(config, stock)
        assert local.read_bytes() == b"<theme><!-- personal --></theme>"
        local.unlink()
        local.symlink_to(layout)
        party.install_system(config, stock)
        assert local.is_symlink() and layout.read_bytes() == original[layout]
        local.unlink()
        layout.parent.rename(selected / "system/windows")
        party.install_system(config, stock)
        assert ET.parse(system_path).findtext("system/theme") == "windows" and local.is_file()
        (selected / "windows-party").mkdir()
        (selected / "windows-party/theme.xml").write_text("<theme/>")
        party.install_system(config, stock)
        assert ET.parse(system_path).findtext("system/theme") == "windows-party" and not local.exists()

    system_path.write_text("<systemList/>")
    with patch.object(party, "PARTY_ROMS", roms), patch.object(party, "PARTY_SAVES", saves):
        try:
            party.install_system(config, stock)
        except ValueError:
            pass
        else:
            raise AssertionError("overwrote a user configuration")
    assert system_path.read_text() == "<systemList/>"

    # Execute a launcher with shell metacharacters/spaces in its ROM name.
    output = root / "arguments.json"
    launcher = root / "record arguments"
    launcher.write_text("#!" + sys.executable + "\nimport json,sys\n"
                        "from pathlib import Path\n"
                        f"Path({str(output)!r}).write_text(json.dumps(sys.argv[1:]))\n")
    launcher.chmod(0o755)
    original = root / "original" / "Game ' & $(touch injected).wsquashfs"
    original.parent.mkdir()
    original.write_bytes(b"game data")
    first = party.write_port(roms, launcher, original, "2", "horizontal", "auto", mode="party")
    second = party.write_port(roms, launcher, original, "2", "vertical", "auto", mode="party")
    assert first == second and len(list(roms.glob("*.sh"))) == 1
    subprocess.run(["bash", str(second)], check=True, cwd=root)
    assert json.loads(output.read_text()) == ["party", str(original), "2", "vertical", "auto"]
    assert original.read_bytes() == b"game data"
    assert not (root / "injected").exists()

    host = root / "host"
    mappings = {str(host/"windows"): "saves", str(host/"bottles"): "bottles",
                str(host/"cache"): "cache"}
    for index in (1, 2):
        player = root / "runtime" / ("a"*16) / f"j{index}"
        dedicated = saves / "Game" / f"j{index}"
        with patch.object(party, "WRITABLE", mappings), patch.object(party, "UMU_HOME", root/"no-umu"), patch("partydeck_bottles.ROOT",root/"bottles"):
            from partydeck_bottles import location
            area=location(player)
            binds = list(party.player_paths(player, dedicated))
        assert ("--bind", str(dedicated/"windows"), str(host/"windows")) in binds
        assert ("--bind", str(area/"prefixes"), str(host/"bottles")) in binds
        assert ("--bind", str(player/"cache"), str(host/"cache")) in binds
        for suffix in (".wine", ".pc", ".wsquashfs"):
            game = Path("/example/Game" + suffix)
            with patch.object(party, "UMU_HOME", root/"no-umu"), patch.object(party, "mount_overlay") as overlay, patch("partydeck_bottles.ROOT",root/"bottles"), patch('partydeck_profiles.install_party_runner_hook'), patch.object(party.subprocess, "run", return_value=Mock(returncode=0)) as run:
                assert party.run_wine(game, game, player, dedicated) == 0
                if suffix == ".wsquashfs":
                    overlay.assert_not_called()
                else:
                    overlay.assert_called_once_with(game, area/"content")
                run.assert_called_once_with(["batocera-wine", "windows", "play", str(game)])
    # Steam Runtime receives RW access to the player-local runner view.
    import partydeck_umu
    runner=root/'custom/GE-Proton-UMU'
    with patch.object(partydeck_umu,'runner_views') as views, patch.object(party,'UMU_HOME',root/'no-umu'), patch('partydeck_profiles.install_party_runner_hook'), patch.object(party.subprocess,'run',return_value=Mock(returncode=0)) as run:
        views.return_value.__enter__.return_value=[runner]
        game=Path('/example/Game.wsquashfs')
        assert party.run_wine(game,game,player,dedicated)==0
        assert str(runner) in run.call_args.kwargs['env']['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
print("Windows Party : système, lancement des ROMs et sauvegardes J1/J2 vérifiés.")
