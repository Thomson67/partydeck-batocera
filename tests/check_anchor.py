"""Private configuration paths and native Wine setup hooks."""
import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_anchor as anchor

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    (root / 'solo.json').touch()
    (root / 'config.json').symlink_to(root / 'solo.json')
    try:
        anchor.config_path(root, 'config.json')
        raise AssertionError('Linked configuration accepted')
    except ValueError:
        pass
    for invalid in ('../outside.json', '/absolute.json', 'config.txt'):
        try:
            anchor.validate_config(invalid)
            raise AssertionError('Invalid path accepted')
        except ValueError:
            pass
    view = root / 'game with spaces'
    view.mkdir()
    hook = [sys.executable, '-c', "from pathlib import Path; Path('shipofharkinian.json').touch()"]
    source = "#!/bin/bash\nset -e\n"
    for name in ("play_wine", "play_pc", "play_squashfs"):
        source += name + '() {\n if [[ -n "${WINE_LANG:-}" ]]; then\n'
        source += ' (cd "${WINEPOINT}/${WINE_DIR}" && test -f shipofharkinian.json)\n else\n'
        source += ' (cd "${WINEPOINT}/${WINE_DIR}" && test -f shipofharkinian.json)\n fi\n}\n'
    source += f"WINEPOINT={shlex.quote(str(view))}\nWINE_DIR=.\nplay_squashfs\n"
    native = root / "native.sh"
    native.write_text(anchor.instrument_native(source, hook))
    subprocess.run(["bash", str(native)], check=True)
    assert (view / "shipofharkinian.json").is_file()
    desktop_source = source.replace('test -f shipofharkinian.json', 'test -z "$VDESKTOP"')
    desktop_source = desktop_source.replace('WINE_DIR=.\n', 'WINE_DIR=.\nVDESKTOP="explorer /desktop=Wine,960x1080"\n')
    native.write_text(anchor.instrument_native(desktop_source, hook, native_display=True))
    subprocess.run(["bash", str(native)], check=True)
    try:
        anchor.instrument_native(source.replace("play_squashfs()", "new_launcher()"), hook)
        raise AssertionError("Unsupported native launch structure accepted")
    except RuntimeError:
        pass
print('Native hooks: configuration paths, launcher ordering and unsupported launchers verified.')
