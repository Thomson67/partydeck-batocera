"""Offline checks for the Xorg-only portable Xwayland wrapper."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

INSTALLER = Path(__file__).resolve().parents[1] / 'scripts/install-windows-party.sh'
VENDOR = '/usr/share/glvnd/egl_vendor.d/50_mesa.json'
PORTABLE = 'releases/xwayland-24.1.15-1'


class MesaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = self.root / 'releases/v0.8.7-e/AppDir'
        self.runtime = self.root / PORTABLE
        self.runtime.mkdir(parents=True)
        for file in ('gbm/dri_gbm.so', 'dri/radeonsi_dri.so', 'libEGL_mesa.so.0', 'libgbm.so.1'):
            path = self.app / 'lib' / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.vendor = self.root / '50_mesa.json'
        self.vendor.touch()
        self.card('gpu0', '0x1002', 'amdgpu')
        self.card('audio', '0x10de', 'snd_hda_intel', '0x040300')
        text = INSTALLER.read_text()
        # Execute the shipped loader, stopping just before the real ELF binary.
        wrapper = text.split("<<'WRAPPER'\n", 1)[1].split('\nWRAPPER\n', 1)[0]
        self.executable(self.runtime / 'Xwayland', wrapper)
        self.executable(self.app / 'lib/ld-linux-x86-64.so.2', '''#!/bin/sh
printf 'LOADER %s | %s | %s | %s | %s | %s | %s\\n' "$GBM_BACKENDS_PATH" "$LIBGL_DRIVERS_PATH" "$__EGL_VENDOR_LIBRARY_FILENAMES" "$3" "$4" "$5" "$6"
''')
        funcs = text[text.index('use_bundled_amd_mesa()'):text.index('install_portable_xwayland()')]
        dispatch = text[text.index('if native_xwayland='):text.index('if [[ ${1:-verifier} == verifier ]]; then', text.index('if native_xwayland='))]
        self.script = ('''set -euo pipefail
base=$PWD
appdir="$base/releases/v0.8.7-e/AppDir"
xwayland_dir="$base/releases/xwayland-24.1.15-1"
session=$1
export GBM_BACKENDS_PATH=old-gbm LIBGL_DRIVERS_PATH=old-dri __EGL_VENDOR_LIBRARY_FILENAMES=old-egl
''' + funcs + '''
stage_xwayland_launcher "$base"
''' + dispatch + '''
"$WLR_XWAYLAND" :1 -wm "argument with spaces"
printf 'PARENT %s %s %s\\n' "$GBM_BACKENDS_PATH" "$LIBGL_DRIVERS_PATH" "$__EGL_VENDOR_LIBRARY_FILENAMES"
''').replace('/sys/bus/pci/devices', str(self.root / 'pci')).replace(VENDOR, str(self.vendor))
        for tool in ('cat', 'chmod', 'readlink'):
            (self.root / tool).symlink_to('/usr/bin/' + tool)

    def card(self, name, vendor, driver, kind='0x030000'):
        device = self.root / 'pci' / name
        device.mkdir(parents=True)
        (device / 'class').write_text(kind + '\n')
        (device / 'vendor').write_text(vendor + '\n')
        (device / 'driver').symlink_to('../drivers/' + driver)

    @staticmethod
    def executable(path, text):
        path.write_text(text + '\n')
        path.chmod(0o755)

    def launch(self, session='Xorg'):
        out = subprocess.check_output(['/bin/bash', '-c', self.script, 'test', session],
                                      cwd=self.root, env=dict(os.environ, PATH=str(self.root)), text=True)
        self.assertIn('PARENT old-gbm old-dri old-egl', out)
        return out

    def test_existing_portable_loader(self):
        original = (self.runtime / 'Xwayland').read_bytes()
        for _ in range(2):
            out = self.launch()
            self.assertIn(f'LOADER {self.app}/lib/gbm | {self.app}/lib/dri | {self.vendor} | '
                          f'{self.runtime}/usr/bin/Xwayland | :1 | -wm | argument with spaces', out)
            self.assertEqual((self.runtime / 'Xwayland').read_bytes(), original)

    def test_native_xwayland(self):
        self.executable(self.root / 'Xwayland', '#!/bin/sh\necho NATIVE')
        out = self.launch()
        self.assertIn('NATIVE', out)
        self.assertNotIn('Xwayland portable AMD', out)

    def test_wayland(self):
        self.assertIn('LOADER old-gbm | old-dri | old-egl', self.launch('Wayland'))

    def test_other_gpu(self):
        self.card('gpu1', '0x10de', 'nvidia', '0x030200')
        self.assertIn('LOADER old-gbm | old-dri | old-egl', self.launch())
        (self.root / 'pci/gpu0/vendor').write_text('0x8086\n')
        self.assertIn('LOADER old-gbm | old-dri | old-egl', self.launch())

    def test_missing_gbm(self):
        (self.app / 'lib/gbm/dri_gbm.so').unlink()
        self.assertIn('LOADER old-gbm | old-dri | old-egl', self.launch())

    def test_missing_mesa_vendor(self):
        self.vendor.unlink()
        self.assertIn('LOADER old-gbm | old-dri | old-egl', self.launch())

    def test_without_amdgpu(self):
        (self.root / 'pci/gpu0/driver').unlink()
        self.assertIn('LOADER old-gbm | old-dri | old-egl', self.launch())

    def test_two_amd_cards(self):
        self.card('gpu1', '0x1002', 'amdgpu', '0x030200')
        self.assertIn('Xwayland portable AMD', self.launch())


if __name__ == '__main__':
    unittest.main()
