"""Exercise both installed update commands and their runtime selection offline."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from partydeck_couch import App, AUTO_UPDATE, DESKTOP_TITLES, update_installation
from partydeck_display import settings as desktop_settings


os.environ.update(SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
repo = Path(__file__).resolve().parents[1]
revision, old, new = 'test/nfsmw-together', '1' * 40, '2' * 40

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    base, tools = root / 'install with spaces', root / 'bin'
    base.mkdir()
    tools.mkdir()
    (tools / 'batocera-version').write_text('#!/bin/sh\necho 44-test\n')
    (tools / 'curl').write_text('''#!/bin/bash
[[ ${FAIL_DOWNLOAD:-0} == 0 ]] || exit 44
for arg in "$@"; do
    if [[ $arg == https://* ]]; then printf '%s\\n' "$arg" >> "$MOCK_BASE/downloads"; fi
done
cp -- "$MOCK_ARCHIVE" "${@: -1}"
''')
    for path in tools.iterdir():
        path.chmod(0o755)
    launcher = base / 'windows-party'
    launcher.write_text((repo / 'scripts/install-windows-party.sh').read_text().replace(
        "base='/userdata/system/windows-party'", f"base='{base}'"))
    launcher.chmod(0o755)
    bootstrap = base / 'partydeck-install.sh'
    shutil.copyfile(repo / 'install.sh', bootstrap)
    bootstrap.chmod(0o755)
    source = base / 'install-source'
    source.write_text(f'{revision}\n{old}\n')
    profile = base / 'player-profile.json'
    profile.write_text('{"player":"J1"}\n')
    archive = root / 'source.tar.gz'
    with tarfile.open(archive, 'w:gz', format=tarfile.PAX_FORMAT, pax_headers={'comment': new}) as bundle:
        entry = tarfile.TarInfo('Thomson67-partydeck-batocera-2222222/scripts/install-windows-party.sh')
        content = b'''set -eu
test "$1" = installer
test "$PARTYDECK_INSTALL_UPDATING" = 1
test "$PARTYDECK_INSTALL_EXPECTED_COMMIT" = "$MOCK_PREVIOUS_COMMIT"
printf '%s\\n%s\\n' "$PARTYDECK_INSTALL_REVISION" "$PARTYDECK_INSTALL_COMMIT" > "$MOCK_BASE/install-source"
echo installed >> "$MOCK_BASE/installer-runs"
if [ -f "$MOCK_BASE/next-launcher" ]; then
    mv "$MOCK_BASE/next-launcher" "$MOCK_BASE/windows-party"
fi
'''
        entry.size = len(content)
        bundle.addfile(entry, io.BytesIO(content))
    os.environ.update(PATH=str(tools) + ':' + os.environ['PATH'], MOCK_BASE=str(base),
                      MOCK_ARCHIVE=str(archive), MOCK_PREVIOUS_COMMIT=old,
                      PARTYDECK_REVISION='main')
    update = [str(launcher), 'mettre-a-jour-batocera']
    subprocess.run(update, capture_output=True, check=True, timeout=10)
    assert source.read_text() == f'{revision}\n{new}\n'
    assert profile.read_text() == '{"player":"J1"}\n'

    # A same-version update must still recheck the selected ES theme.
    theme_helper = base / 'partydeck_theme.py'
    theme_helper.write_text('print("refresh ES theme")')
    same = subprocess.run(update, capture_output=True, check=True, timeout=10)
    assert b'refresh ES theme' in same.stdout
    theme_helper.unlink()
    assert (base / 'installer-runs').read_text() == 'installed\n'
    assert (base / 'downloads').read_text().splitlines() == [
        f'https://api.github.com/repos/Thomson67/partydeck-batocera/tarball/{revision}'] * 2
    result = subprocess.run(update, env=dict(os.environ, FAIL_DOWNLOAD='1'), capture_output=True, timeout=10)
    assert result.returncode == 44
    assert source.read_text() == f'{revision}\n{new}\n'

    official = 'v0.8.7-f'
    appimage = root / 'fake.AppImage'
    appimage.write_text('''#!/bin/bash
set -e
mkdir -p AppDir/{bin,lib,shared/bin}
for path in AppDir/AppRun AppDir/bin/gamescope-kbm AppDir/bin/umu-run AppDir/lib/ld-linux-x86-64.so.2 AppDir/shared/bin/bwrap; do
    printf '#!/bin/sh\\nexit 0\\n' > "$path"
    chmod +x "$path"
done
ln -s AppDir squashfs-root
''')
    release = root / 'release.json'
    manifest = {'tag_name': official, 'assets': [{
        'name': f'partydeck-{official}-anylinux-x86_64.AppImage',
        'digest': f'sha256:{hashlib.sha256(appimage.read_bytes()).hexdigest()}',
    }]}
    release.write_text(json.dumps(manifest))
    bridge = root / 'bridge.py'
    bridge.write_text('import sys\nassert sys.argv[-1] == "--version"\n')
    launcher.write_text(launcher.read_text().replace(
        '12d6c194bea55b0ee723a45e9379e1551cd8f9d07a1ea84263613074b60f6239',
        hashlib.sha256(bridge.read_bytes()).hexdigest()))
    (tools / 'curl').write_text('''#!/bin/bash
set -e
[[ ${FAIL_DOWNLOAD:-0} == 0 ]] || exit 44
for arg in "$@"; do
    case "$arg" in
        https://api.github.com/repos/Thomson67/partydeck-batocera/tarball/*) cp "$MOCK_ARCHIVE" "${@: -1}"; exit ;;
        https://api.github.com/repos/partydeck/partydeck/releases/latest) cat "$MOCK_RELEASE"; exit ;;
        https://github.com/partydeck/partydeck/releases/download/*/*.AppImage) cp "$MOCK_APPIMAGE" "${@: -1}"; exit ;;
        https://raw.githubusercontent.com/Thomson67/umu-runner-toolbox/*/umu-root-runner.py) cp "$MOCK_BRIDGE" "${@: -1}"; exit ;;
    esac
done
exit 2
''')
    os.environ.update(MOCK_RELEASE=str(release), MOCK_APPIMAGE=str(appimage), MOCK_BRIDGE=str(bridge))
    runtime_marker = base / 'runtime-version'
    with (base / 'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = subprocess.run([str(launcher), 'mettre-a-jour'], capture_output=True, timeout=10)
        assert result.returncode == 1 and not runtime_marker.exists()

    settings = App(base, windowed=True)
    settings.open_desktop()
    settings.desktop_row = DESKTOP_TITLES.index('METTRE À JOUR LE RUNTIME')
    settings.action('ok')
    settings.update_future.result(timeout=10)
    settings.draw()
    assert settings.help_context() == 'update-done'
    settings.action('ok')
    assert settings.restart_requested and not settings.running
    settings.running = True
    settings.update_ready = False
    settings.desktop_row = DESKTOP_TITLES.index('METTRE À JOUR PARTYDECK')
    settings.action('ok')
    assert settings.update_future.result(timeout=10) is False  # The Git channel is already current.
    settings.draw()
    assert not settings.update_ready
    settings.desktop_row = DESKTOP_TITLES.index(AUTO_UPDATE)
    assert settings.desktop_config['auto_update'] is True
    settings.action('left')
    assert desktop_settings(base)['auto_update'] is False
    settings.open_desktop()
    settings.desktop_row = DESKTOP_TITLES.index(AUTO_UPDATE)
    settings.action('ok')
    assert desktop_settings(base)['auto_update'] is True
    settings.storage_pool.shutdown()
    settings.pg.quit()
    assert runtime_marker.read_text() == f'{official}\n'
    assert (base / 'releases' / official / 'AppDir/bin/umu-run.upstream').exists()
    assert not update_installation(base)

    os.environ['FAIL_DOWNLOAD'] = '1'
    try:
        update_installation(base)
        raise AssertionError('download failure reported as success')
    except RuntimeError as error:
        assert 'update-' in str(error)
    assert source.read_text() == f'{revision}\n{new}\n'
    assert (base / 'installer-runs').read_text() == 'installed\n'
    assert len(list((base / 'logs').glob('update-*.log'))) == 4
    assert runtime_marker.read_text() == f'{official}\n'
    assert profile.read_text() == '{"player":"J1"}\n'
    os.environ.pop('FAIL_DOWNLOAD')
    manifest['tag_name'] = 'v9.0.0'
    manifest['assets'] = [{
        'name': 'partydeck-v9.0.0-anylinux-x86_64.AppImage', 'digest': f'sha256:{"0" * 64}',
    }]
    release.write_text(json.dumps(manifest))
    result = subprocess.run([str(launcher), 'mettre-a-jour'], capture_output=True, timeout=10)
    assert result.returncode == 1
    assert runtime_marker.read_text() == f'{official}\n'
    assert not (base / 'releases/v9.0.0').exists()

    # Exercise the installed launcher, keeping the mock network independent
    # of the real GitHub head and the user's network connection.
    for module in ('partydeck_display.py', 'partydeck_i18n.py'):
        shutil.copyfile(repo / 'scripts' / module, base / module)
    (base / 'partydeck_profiles.py').write_text(
        'import json, os, sys\nprint(json.dumps([os.getenv("MOCK_NEW_LAUNCHER"), *sys.argv[1:]]))\n')
    calls = base / 'downloads'
    (tools / 'curl').write_text('''#!/bin/bash
set -eu
for arg in "$@"; do
    case "$arg" in
        https://*/commits[?]*)
            echo "$arg" >> "$MOCK_BASE/downloads"
            [[ ${FAIL_PROBE:-0} == 0 ]] || exit 28
            echo "$MOCK_HEAD_JSON"
            exit ;;
        https://*/tarball/*)
            echo "$arg" >> "$MOCK_BASE/downloads"
            [[ ${FAIL_DOWNLOAD:-0} == 0 ]] || exit 44
            cp "$MOCK_ARCHIVE" "${@: -1}"
            exit ;;
    esac
done
exit 2
''')
    api = 'https://api.github.com/repos/Thomson67/partydeck-batocera'
    probe = f'{api}/commits?sha=test%2Fnfsmw-together&per_page=1'
    archive_url = f'{api}/tarball/{new}'
    rom = str(root / 'Game with spaces.wsquashfs')

    def startup(*args, expected_calls, expected_launcher=None, **extra_env):
        calls.write_text('')
        env = {**os.environ, 'MOCK_HEAD_JSON': json.dumps([{'sha': new}]), **extra_env}
        result = subprocess.run([str(launcher), *args], env=env, text=True,
                                capture_output=True, check=True, timeout=10)
        assert calls.read_text().splitlines() == expected_calls, result.stderr
        assert json.loads(result.stdout.splitlines()[-1]) == [expected_launcher, args[0], str(base), *args[1:]]

    (base / 'desktop.json').write_text('{"gpu":"system","version":1}')
    startup('profil', rom, expected_calls=[probe])
    source.write_text(f'{revision}\n{old}\n')
    with (base / 'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        startup('configurer', expected_calls=[])
    (base / 'desktop.json').write_text('{"auto_update":false}')
    startup('configurer', expected_calls=[])
    (base / 'desktop.json').unlink()
    startup('configurer', FAIL_PROBE='1', expected_calls=[probe])
    startup('configurer', MOCK_HEAD_JSON='[]', expected_calls=[probe])
    startup('configurer', FAIL_DOWNLOAD='1', expected_calls=[probe, archive_url])
    wrong = '3' * 40
    startup('configurer', MOCK_HEAD_JSON=json.dumps([{'sha': wrong}]),
            expected_calls=[probe, f'{api}/tarball/{wrong}'])
    assert source.read_text() == f'{revision}\n{old}\n'
    assert (base / 'installer-runs').read_text() == 'installed\n'
    next_launcher = base / 'next-launcher'
    next_launcher.write_text(launcher.read_text().replace('set -euo pipefail', 'set -euo pipefail\nexport MOCK_NEW_LAUNCHER=yes', 1))
    next_launcher.chmod(0o755)
    startup('profil', rom, expected_calls=[probe, archive_url], expected_launcher='yes')
    assert source.read_text() == f'{revision}\n{new}\n'
    assert (base / 'installer-runs').read_text() == 'installed\ninstalled\n'
    source.write_text(f'{new}\n{new}\n')
    startup('configurer', expected_calls=[], expected_launcher='yes')
    assert profile.read_text() == '{"player":"J1"}\n'
    assert runtime_marker.read_text() == f'{official}\n'

print('Update: runtime, manual and automatic branch updates, startup handoff, preferences, locks and offline launches verified.')
