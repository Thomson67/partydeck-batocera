"""Profile migration, editor cancellation and normal direct-launch regression checks."""
import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'  # Existing French UI contract checks.
import importlib.util
import json
os.environ["PARTYDECK_UI"] = "legacy"
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from unittest.mock import Mock, patch

script = Path(__file__).resolve().parents[1]/"scripts/partydeck_profiles.py"
sys.path.insert(0, str(script.parent))
spec = importlib.util.spec_from_file_location("profiles", script)
profiles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profiles)
import partydeck_i18n as lang

with tempfile.TemporaryDirectory() as folder:
    base = Path(folder)
    rom = base/"Game ' & $(touch injected).wsquashfs"
    rom.touch()
    roms = base/"roms-windows-party"
    roms.mkdir()
    old = roms/"Game.sh"
    launcher = base/"windows-party"
    old.write_text("#!/bin/bash\n" + profiles.MARKER + "\nexec " +
                   shlex.join([str(launcher), "party", str(rom), "2", "vertical", "auto"]) + "\n")
    custom = roms/"User.sh"
    custom.write_text("#!/bin/sh\nexit 0\n")
    profiles.install_menu(base, roms)
    online = roms/"PartyDeck Online.sh"
    assert shlex.split(online.read_text().splitlines()[2]) == ["exec", str(launcher), "online"]
    assert os.access(online, os.X_OK)
    path = profiles.profile_path(base, rom)
    data = profiles.read_profile(base, rom)
    assert data["players"] == "2" and data["split"] == "vertical"
    assert shlex.split(old.read_text().splitlines()[2]) == ["exec", str(launcher), "profil", str(rom)]
    assert custom.read_text() == "#!/bin/sh\nexit 0\n"
    with patch.object(profiles, "edit_profile") as editor, patch.object(profiles.os, "execv") as launch:
        profiles.launch_profile(base, rom)
        editor.assert_not_called()
        launch.assert_called_once_with(str(launcher), [str(launcher), "party", str(rom), "2", "vertical", "auto"])
    before = path.read_bytes()
    with patch.object(profiles, "yad", return_value=Mock(returncode=1)):
        assert profiles.edit_profile(base, rom) is False
    assert path.read_bytes() == before
    with patch.object(profiles, "yad", return_value=Mock(returncode=0, stdout="3\x1fhorizontal\x1fauto\x1fTRUE\x1f\n")):
        assert profiles.edit_profile(base, rom)
    data = profiles.read_profile(base, rom)
    assert data["players"] == "3" and data["configure_before_launch"]
    with patch.object(profiles, "edit_profile", return_value=False) as editor, patch.object(profiles.os, "execv") as launch:
        assert profiles.launch_profile(base, rom) == 0
        editor.assert_called_once_with(base, rom)
        launch.assert_not_called()
    # A reinstall preserves GUI edits, including the optional editor flag.
    profiles.install_menu(base, roms)
    assert profiles.read_profile(base, rom) == data
    own = "#!/bin/sh\n# Personal launcher\n"
    managed = online.read_text()
    online.write_text(own)
    try:
        profiles.install_menu(base, roms)
        raise AssertionError("User launcher overwritten")
    except ValueError:
        assert online.read_text() == own
    online.write_text(managed)
    profiles.prepare_profile(base, rom, "4", "vertical", "auto")
    assert profiles.read_profile(base, rom)["configure_before_launch"]
    new_rom = base/"New.wine"
    new_rom.mkdir()
    with patch.object(profiles, "edit_profile", return_value=False) as editor, patch.object(profiles.os, "execv") as launch:
        profiles.launch_profile(base, new_rom)
        editor.assert_called_once()
        launch.assert_not_called()
    # Saving malformed data leaves the current profile intact.
    before = path.read_bytes()
    data["players"] = []
    try:
        profiles.save_profile(base, rom, data)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid players accepted")
    assert path.read_bytes() == before
    # The launcher remains valid when a profile contains spaces/metacharacters.
    launcher.write_text("#!" + sys.executable + "\nimport sys,json\nfrom pathlib import Path\n" +
                        f"Path({str(base/'args.json')!r}).write_text(json.dumps(sys.argv[1:]))\n")
    launcher.chmod(0o755)
    subprocess.run(["bash", str(old)], check=True, cwd=base)
    assert json.loads((base/'args.json').read_text()) == ["profil", str(rom)]
    assert not (base/"injected").exists()

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    base = root/'system/windows-party'
    roms = root/'system/windows-party-library'
    roms.mkdir(parents=True)
    source = script.parents[1]/'assets'
    shutil.copytree(source/'launchers', base/'assets/launchers')
    shutil.copyfile(source/'windows-party.png', base/'assets/windows-party.png')
    game_list = roms/'gamelist.xml'
    profiles.install_menu(base, roms)
    installed = game_list.read_bytes()
    games = ET.fromstring(installed)
    assert len(games) == len(profiles.MENUS) == 2
    for name, (_, stem) in profiles.MENUS.items():
        game = next(g for g in games if g.findtext('path') == './'+name)
        assert game.findtext('thumbnail').endswith(stem+'-box3d.png')
        assert game.findtext('boxart').endswith(stem+'-box2d.jpg')
        assert game.findtext('desc') == profiles.MENU_DESCRIPTIONS[stem]
        assert game.findtext('developer') == 'Thomson67'
        assert game.findtext('publisher') == 'Thomson67'
        assert game.findtext('image').endswith(stem+'-image.png')
        assert game.findtext('fanart').endswith(stem+'-fanart.jpg')
        logo = 'online-marquee.png' if stem == 'online' else 'windows-party.png'
        assert Path(game.findtext('marquee')).name == logo
        for field in ('thumbnail', 'boxart', 'image', 'fanart', 'marquee'):
            item = Path(game.findtext(field))
            assert item.is_relative_to(base/'assets') and item.stat().st_size > 10000
            with item.open('rb') as image:
                head = image.read(26)
                if item.suffix == '.jpg':
                    assert head.startswith(b'\xff\xd8\xff')
                else:
                    assert head.startswith(b'\x89PNG\r\n\x1a\n')
                    if field == 'image':
                        assert int.from_bytes(head[16:20],'big') * 9 == int.from_bytes(head[20:24],'big') * 16
                    elif stem == 'online' or field == 'thumbnail':
                        assert head[25] == 6  # RGBA
    profiles.install_menu(base, roms)
    assert game_list.read_bytes() == installed
    settings = root/'system/configs/emulationstation/es_settings.cfg'
    settings.parent.mkdir(parents=True)
    settings.write_text('<config><string name="ScrapperThumbSrc" value="box-2D"/></config>')
    # Upgrade both entries from the old default 2D thumbnails.
    for game in games:
        thumb, box = game.find('thumbnail'), game.find('boxart')
        thumb.text, box.text = box.text, thumb.text
        for field in ('desc', 'developer', 'publisher'):
            game.remove(game.find(field))
    games[0].find('image').text = './custom.png'
    games[0].find('name').text = 'Custom'
    ET.SubElement(games[0], 'playcount').text = '42'
    ET.SubElement(games[0], 'favorite').text = 'true'
    games[1].remove(games[1].find('fanart'))
    ET.ElementTree(games).write(game_list, encoding='utf-8')
    user_before = game_list.read_bytes()
    with patch.object(profiles, 'PARTY_ROMS', roms), patch.object(profiles, 'urlopen') as api:
        api.return_value.__enter__.return_value.status = 200
        profiles.install_menu(base, roms)
        updates = ET.fromstring(api.call_args.args[0].data)
        assert len(updates) == 2 and game_list.read_bytes() == user_before
        assert updates.find('game/image') is None and updates.find('game/playcount') is None
        assert updates.find('game/favorite') is None and updates.find('game/fanart') is not None
        for update in updates:
            assert update.findtext('thumbnail').endswith('-box3d.png')
            assert update.findtext('boxart').endswith('-box2d.jpg')
            assert update.findtext('desc') in profiles.MENU_DESCRIPTIONS.values()
            assert update.findtext('developer') == 'Thomson67'
            assert update.findtext('publisher') == 'Thomson67'
        api.side_effect = OSError('offline')
        profiles.install_menu(base, roms)
    games = ET.parse(game_list).getroot()
    assert len(games) == 2 and games[0].findtext('name') == 'Custom'
    assert games[0].findtext('playcount') == '42' and games[0].findtext('favorite') == 'true'
    assert games[0].findtext('image') == './custom.png' and games[1].findtext('fanart')
    assert all(g.findtext('thumbnail').endswith('-box3d.png') for g in games)
    assert all(g.findtext('boxart').endswith('-box2d.jpg') for g in games)
    assert (roms/'gamelist.xml.partydeck-before').read_bytes() == user_before
    assert profiles.sync_library_scrapes(base, roms) == 0

    custom = {'desc': 'Mon menu', 'developer': 'Dev', 'publisher': 'Éditeur',
              'thumbnail': './local-3d.png', 'boxart': './local-2d.jpg'}
    for field, text in custom.items():
        games[0].find(field).text = text
    desc = games[1].findtext('desc')
    ET.ElementTree(games).write(game_list, encoding='utf-8')
    lang.set_language('en')
    assert profiles.sync_library_scrapes(base, roms) == 1
    changed = ET.parse(game_list).getroot()
    assert all(changed[0].findtext(k) == v for k, v in custom.items())
    assert changed[1].findtext('desc') == lang.EN[desc]
    assert profiles.sync_library_scrapes(base, roms) == 0
    lang.set_language('fr')
    assert profiles.sync_library_scrapes(base, roms) == 1
    assert ET.parse(game_list).getroot()[1].findtext('desc') == desc

print("Profils, lancement direct, médias et fiches des deux menus vérifiés.")
