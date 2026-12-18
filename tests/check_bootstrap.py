"""A fresh launcher must prepare its dependency and log before a game runs."""
from pathlib import Path
import json
import os,subprocess,tempfile
script=Path(__file__).resolve().parents[1]/'scripts/install-windows-party.sh'
with tempfile.TemporaryDirectory() as temp:
 root=Path(temp);base=root/'windows-party';bin_dir=root/'bin';bin_dir.mkdir()
 version=bin_dir/'batocera-version';version.write_text('#!/bin/sh\nprintf "44-bootstrap\\n"\n');version.chmod(0o755)
 # Fail a dependency download deliberately; this exercises the actual clean
 # startup path with no network, installed Gamescope, Wine or graphic session.
 curl=bin_dir/'curl';curl.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$BOOTSTRAP_DOWNLOAD_ARGS"\nexit 44\n');curl.chmod(0o755)
 launcher=root/'launcher';launcher.write_text(script.read_text().replace("base='/userdata/system/windows-party'",f"base='{base}'"));launcher.chmod(0o755)
 env=dict(os.environ,PATH=str(bin_dir)+':'+os.environ['PATH'],BOOTSTRAP_DOWNLOAD_ARGS=str(root/'download.args'))
 result=subprocess.run(['bash',str(launcher),'verifier'],env=env,capture_output=True,text=True,timeout=10)
 assert result.returncode==44,(result.returncode,result.stdout,result.stderr)
 assert 'partydeck/partydeck/releases/download/' in (root/'download.args').read_text()
 logs=list((base/'logs').glob('partydeck-*'))
 assert len(logs)==1 and 'Batocera 44-bootstrap' in logs[0].read_text()
 assert 'Journal :' in result.stdout
 assert not list((base/'releases').glob('.partydeck-*'))  # Failed staging cleaned.

 # An error from the game helper reaches the dialog intact, while Wine output
 # still goes into the session log. Bootstrap errors use the same dialog.
 launcher.write_text(launcher.read_text().replace('prepare_batocera_umu "$appdir" "$version"', ':'))
 app = base/'releases/v0.8.7-e/AppDir'
 for binary in (app/'AppRun', app/'bin/gamescope-kbm', app/'bin/bwrap', app/'bin/umu-run',
                bin_dir/'xdpyinfo', bin_dir/'Xwayland'):
     binary.parent.mkdir(parents=True, exist_ok=True)
     binary.write_text('#!/bin/sh\nexit 0\n')
     binary.chmod(0o755)
 (base/'partydeck-batocera-coop.py').write_text('''import faulthandler,os,sys
assert faulthandler.is_enabled()
print('Wine output')
assert os.environ['PARTYDECK_LAUNCH_ERROR_FD'] == '3'
os.write(3, 'Espace insuffisant.\\n'.encode())
sys.exit(7)
''')
 (base/'partydeck_launch_error.py').write_text('''import json,sys
from pathlib import Path
Path(__file__).with_name('error.json').write_text(json.dumps(sys.argv[1:]))
''')
 game = ['bash', str(launcher), 'party', str(root/'Game.wine')]
 failed = subprocess.run(game, env=env, capture_output=True, text=True, timeout=10)
 assert failed.returncode == 7, (failed.stdout, failed.stderr)
 code, message, logfile = json.loads((base/'error.json').read_text())
 assert code == '7' and message == 'Espace insuffisant.'
 assert 'Wine output' in Path(logfile).read_text()
 (app/'AppRun').write_text('#!/bin/sh\nexit 42\n')
 interrupted = subprocess.run(game, env=env, capture_output=True, text=True, timeout=10)
 assert interrupted.returncode == 42
 code, message, logfile = json.loads((base/'error.json').read_text())
 assert code == '42' and message == '' and Path(logfile).is_file()
print('Bootstrap : téléchargement requis sur installation neuve, journal principal et nettoyage après échec vérifiés sans réseau.')
