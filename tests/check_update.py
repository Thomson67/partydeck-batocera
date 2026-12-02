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
from partydeck_couch import App, DESKTOP_TITLES, update_installation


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

    subprocess.run(update, capture_output=True, check=True, timeout=10)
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

print('Update: official runtime installation, branch updates, lock, controller restart and failed download verified.')
