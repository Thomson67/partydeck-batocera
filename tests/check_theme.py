"""Refresh ES after a theme update without reinstalling PartyDeck."""
import fcntl
import io
import os
from pathlib import Path
import sys
import tempfile
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch
import xml.etree.ElementTree as ET

os.environ["PARTYDECK_LANGUAGE"] = "fr"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import partydeck_profiles as profiles
import partydeck_theme as theme

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    home = root / "system"
    base = home / "windows-party"
    roms = home / "windows-party-library"
    config = home / "configs/emulationstation"
    settings = config / "es_settings.cfg"
    cfg = config / "es_systems_windows-party.cfg"
    local = roms / "theme.xml"
    selected = root / "themes/shared"
    override = config / "themes/shared"
    for path in (base / "assets", config, roms, selected):
        path.mkdir(parents=True)
    (base / "assets/windows-party.png").write_bytes(b"logo")
    (selected / "theme.xml").write_text("<theme/>")
    setting = '<config><string name="ThemeSet" value="old"/><string name="ThemeSet" value="shared"/></config>'
    settings.write_text(setting)
    legacy = (f"\ufeff<systemList><!-- Système géré par PartyDeck Batocera -->\r\n"
              f"<system><name>windows-party</name><path>{roms}</path>\r\n"
              "<theme>windows</theme><platform>windows</platform><!-- keep -->\r\n"
              "<command>custom</command></system></systemList>").encode()
    native = legacy.replace(b"<theme>windows<", b"<theme>windows-party<")
    cfg.write_bytes(legacy)
    cfg.chmod(0o640)
    with patch.object(theme, "THEME_ROOTS", (selected.parent, override.parent)):
        theme.refresh_theme(base)
        assert theme.MARKER.encode() in local.read_bytes()
        fallback = local.read_bytes()
        # A previous Animatics-DX override includes the same layout, even
        # after its assets have been deleted. It must not be reused.
        old = fallback.replace(b'</theme>', b'<view name="system"><image name="avatar" '
                               b'ifSubset="systembackground:snap legacy"><path>'
                               b'/userdata/system/windows-party/assets/animatics/avatar.png'
                               b'</path></image></view></theme>')
        local.write_bytes(old)
        theme.refresh_theme(base)
        assert local.read_bytes() == fallback
        local.write_bytes(fallback[:fallback.index(b'<include>')])
        theme.refresh_theme(base)
        assert local.read_bytes() == fallback
        local.write_bytes(old)
        assert theme.install_logo(base, roms, None) and not local.exists()
        theme.refresh_theme(base)
        assert local.read_bytes() == fallback
        inode = local.stat().st_ino
        theme.refresh_theme(base)
        assert local.stat().st_ino == inode
        # The selected theme was updated independently of the PartyDeck package.
        layout = selected / "system/windows-party/default.xml"
        layout.parent.mkdir(parents=True)
        layout.write_text("<theme/>")
        output = io.StringIO()
        with patch.object(sys, "argv", ["profiles", "configurer", str(base)]), \
                patch.object(profiles, "configure", return_value=0) as configure, redirect_stdout(output):
            assert profiles.main() == 0
            configure.assert_called_once_with(base, None)
        assert str(selected) in output.getvalue() and "Aucun fichier local" in output.getvalue()
        assert cfg.read_bytes() == native and not local.exists()
        assert cfg.stat().st_mode & 0o777 == 0o640
        inode = cfg.stat().st_ino
        local.write_bytes(fallback)
        theme.refresh_theme(base)
        theme.refresh_theme(base)
        assert cfg.stat().st_ino == inode and not local.exists()
        # Even a file with the marker must not be followed through a symlink.
        private = root / "personal.xml"
        private.write_bytes(fallback)
        local.symlink_to(private)
        theme.refresh_theme(base)
        assert local.is_symlink() and private.read_bytes() == fallback
        local.unlink()
        local.write_bytes(b"<theme><!-- personal --></theme>")
        theme.refresh_theme(base)
        assert local.read_bytes() == b"<theme><!-- personal --></theme>"
        local.unlink()
        # A higher-priority ES root now provides a different layout for this set.
        (override / "windows").mkdir(parents=True)
        (override / "windows/theme.xml").write_text("<theme/>")
        assert theme.active_theme(settings) == override
        with patch.object(sys, "argv", ["profiles", "profil", str(base), str(roms / "game.sh")]), \
                patch.object(profiles, "launch_profile", return_value=0) as launch:
            assert profiles.main() == 0
            launch.assert_called_once_with(base, roms / "game.sh")
        assert cfg.read_bytes() == legacy
        assert ET.parse(local).findtext("include") == str(override / "windows/theme.xml")
        old_logo = local.read_bytes()
        override.rename(override.with_suffix(".v2"))
        assert theme.active_theme(settings) == override.with_suffix(".v2")
        override.with_suffix(".v2").rename(override.parent / "other")
        # Incomplete updates, invalid settings, concurrent sessions and custom configs.
        with redirect_stderr(io.StringIO()):
            for bad in ("<config>", setting.replace("shared", "missing"), setting.replace("shared", "..")):
                settings.write_text(bad)
                theme.refresh_theme(base)
                assert cfg.read_bytes() == legacy and local.read_bytes() == old_logo
            settings.write_text(setting)
            with (base / "session.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                theme.refresh_theme(base)
                assert cfg.read_bytes() == legacy and local.read_bytes() == old_logo
        for custom in (legacy.replace(theme.SYSTEM_MARKER.encode(), b"user"), legacy.replace(
                str(roms).encode(), b"/other"), legacy.replace(b"<theme>windows<", b"<theme>custom<")):
            cfg.write_bytes(custom)
            theme.refresh_theme(base)
            assert cfg.read_bytes() == custom and local.read_bytes() == old_logo
        cfg.write_bytes(legacy)
        layout.parent.rename(selected / "system/windows")
        for asset in ("art/logos/windows-party.png", "config/layouts/windows-party.xml"):
            path = selected / asset
            path.parent.mkdir(parents=True)
            path.write_bytes(b"native")
            theme.refresh_theme(base)
            assert cfg.read_bytes() == native and not local.exists()
            path.unlink()
            theme.refresh_theme(base)
            assert cfg.read_bytes() == legacy and local.read_bytes() == fallback
print("Windows Party theme refresh checks passed.")
