"""Private Proton distribution writes, read-only wrapper view and rollback."""
import os,sys,tempfile,subprocess
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_umu as u
with tempfile.TemporaryDirectory() as temp:
 root=Path(temp);runners=root/'runners';runners.mkdir();player=root/'j1';player.mkdir()
 selected=runners/'GE-Proton11-UMU';selected.mkdir();(selected/'proton').write_bytes(b'IMMUTABLE')
 (runners/'TKG').mkdir();(runners/'TKG/proton').write_bytes(b'CLASSIC')
 env={'PARTYDECK_PRIVATE_PLAYER':str(player)}
 with patch.dict(os.environ,env,clear=True),patch.object(u.subprocess,'run',return_value=Mock(returncode=0)) as run:
  with u.runner_views(player,runners) as views:
   mounts=[call.args[0] for call in run.call_args_list]
   assert mounts[0][:3]==['mount','-t','overlay'] and f'lowerdir={selected}' in mounts[0][4]
   assert mounts[1][:2]==['mount','--bind'] and mounts[1][-1]==str(selected)
   assert mounts[2]==['mount','-o','remount,bind,ro',str(selected)]
   assert views==[mounts[0][-1]]
   private=next(player.glob('.proton-*'))
   assert views[0]==str(player/'proton-runners'/selected.name)
   assert private.parent==player and private.name.startswith('.proton-')
   exported=u.pressure_vessel_environment(views,{'PRESSURE_VESSEL_FILESYSTEMS_RW':'/saves:/logs'})
   assert exported['PRESSURE_VESSEL_FILESYSTEMS_RW']==f'/saves:/logs:{views[0]}'
   assert u.pressure_vessel_environment(views,exported)==exported
  assert run.call_args_list[-2].args[0]==['umount','--',str(selected)]
  assert run.call_args_list[-1].args[0]==['umount','--',mounts[0][-1]]
  assert not private.exists()
 assert (selected/'proton').read_bytes()==b'IMMUTABLE' and not (selected/'dist.lock').exists()
 # Failure after mounting the private lower view must still unmount it and
 # remove its temporary upper, without chmod/remounting the shared runner RW.
 with patch.dict(os.environ,env,clear=True),patch.object(u.subprocess,'run') as run:
  run.side_effect=[Mock(returncode=0),subprocess.CalledProcessError(1,['mount']),Mock(returncode=0)]
  try:
   with u.runner_views(player,runners):raise AssertionError('failed bind accepted')
  except subprocess.CalledProcessError:pass
  assert run.call_args.args[0][:2]==['umount','--']
 assert not list(player.glob('.proton-*'))
 with patch.dict(os.environ,{},clear=True),patch.object(u.subprocess,'run') as run:
  try:
   with u.runner_views(player,runners):raise AssertionError('outside sandbox accepted')
  except RuntimeError:pass
  run.assert_not_called()
 with u.runner_views(player,root/'missing') as paths:assert paths==[]
 assert u.pressure_vessel_environment([],{'A':'B'})=={'A':'B'}
 # Two players must never share an upper layer or mutable Proton lock.
 player2=root/'j2';player2.mkdir()
 with patch.object(u.subprocess,'run',return_value=Mock(returncode=0)):
  with patch.dict(os.environ,{'PARTYDECK_PRIVATE_PLAYER':str(player)},clear=True):
   with u.runner_views(player,runners):
    with patch.dict(os.environ,{'PARTYDECK_PRIVATE_PLAYER':str(player2)},clear=True):
     with u.runner_views(player2,runners):
      assert next(player.glob('.proton-*'))!=next(player2.glob('.proton-*'))
print('UMU : vues Proton privées, export RW limité aux overlays, intégrité des fichiers source, joueurs séparés et nettoyage/échec vérifiés.')

# Execute the relay against a real zipapp: mocks cannot check entrypoint,
# import resolution or argument forwarding through the nested runpy calls.
import json,zipapp
with tempfile.TemporaryDirectory(prefix='umu relay ') as temp:
 root=Path(temp);app=root/'app';app.mkdir();out=root/'result.json'
 (app/'__main__.py').write_text("import os,sys,json\nfrom pathlib import Path\n"
     +f"Path({str(out)!r}).write_text(json.dumps([os.environ['PROTONPATH'],sys.argv[1:]]))\n")
 original=root/'original.pyz';zipapp.create_archive(app,original)
 relay=root/'relay.py';source=root/'installed UMU';alias=root/'private view'
 relay.write_text(u.launcher_relay(original,{str(source):str(alias)},root/'j1'))
 for selected,expected in ((source,alias),(root/'other',root/'other')):
  subprocess.run([sys.executable,str(relay),'game.exe','arg with space'],
      env=dict(os.environ,PROTONPATH=str(selected)),check=True)
  assert json.loads(out.read_text())==[str(expected),['game.exe','arg with space']]
 # Pin the original launcher before installing the relay; remove both binds
 # before unmounting the distribution views.
 runners=root/'runners';runners.mkdir();runner=runners/'GE-UMU';runner.mkdir()
 (runner/'proton').touch();player=root/'j1';player.mkdir()
 with patch.dict(os.environ,{'PARTYDECK_PRIVATE_PLAYER':str(player)}),patch.object(u.subprocess,'run',return_value=Mock(returncode=0)) as run:
  with u.runner_views(player,runners,original) as views:
   calls=[c.args[0] for c in run.call_args_list]
   assert calls[3][:2]==['mount','--bind'] and calls[3][2]==str(original)
   assert calls[4][:2]==['mount','--bind'] and calls[4][-1]==str(original)
   assert views[0] in Path(calls[4][2]).read_text()
   # The native adapter exits before the Steam Runtime binds the staged
   # files. Its parent owns these names until the runner returns.
   stage=u.game_stage(player)
   assert stage==Path(calls[4][2]).parent
   with u.staged_directory('fable-image-',player) as tmp:
    image=Path(tmp)/'Fable3.exe'
    image.write_bytes(b'private')
   with u.staged_file('goty-portrait-',player) as output:
    output.write(b'portrait')
   assert image.read_bytes()==b'private' and Path(output.name).read_bytes()==b'portrait'
   try:
    u.game_stage(root/'j2')
   except ValueError:pass
   else:raise AssertionError('another player accepted the staging area')
  assert not stage.exists() and u.GAME_STAGE not in os.environ
  unmounts=[c.args[0] for c in run.call_args_list if c.args[0][0]=='umount']
  assert unmounts[0]==['umount','--',str(original)]
  assert unmounts[1]==['umount','--',calls[3][-1]]
print('UMU relay: real zipapp execution, native selection, arguments and mount lifetime verified.')

# The UMU wrapper's ordinary bind of the game directory drops nested mounts.
# Model the final view as hard links to the original files, matching its inodes
# while exposing the unmodified files under a different path.
with tempfile.TemporaryDirectory(prefix='umu game view ') as temp:
 root=Path(temp);player=root/'j2';player.mkdir()
 original=root/'native game';game=root/'C drive game';original.mkdir();game.mkdir()
 receipt=root/'mounts.json'
 for exe in ('SPEED.EXE', 'speed2.exe', 'D2R.exe', 'Element TD 2.exe', 'DyingLightGame.exe'):
  (original/exe).touch()
  os.link(original/exe,game/exe)
 plugin=Path('Element TD 2_Data/Plugins/x86_64')
 for directory in (original,game):
  (directory/'Element TD 2_Data').mkdir()
  (directory/'Element TD 2_Data'/'level1').touch()
  (directory/'Element TD 2_Data'/'sharedassets2.assets').touch()
  (directory/plugin/'steam_settings').mkdir(parents=True)
  (directory/plugin/'steam_api64.dll').touch()
  (directory/plugin/'steam_settings'/'steam_appid.txt').touch()
  (directory/'DINPUT8.dll').touch()
  (directory/'nepice_settings').mkdir()
  (directory/'nepice_settings'/'NemirtingasEpicEmu.json').touch()
  (directory/'scripts').mkdir()
  (directory/'scripts'/'NFSU2ExtraOptionsSettings.ini').touch()
  (directory/'d2rloader'/'plugins').mkdir(parents=True)
  (directory/'d2rloader'/'plugins'/'another.dll').touch()
 files=(original/'scripts'/'NFSU2ExtraOptionsSettings.ini',
        original/'d2rloader'/'plugins', original/'d2rloader'/'plugins'/'another.dll', original/'DINPUT8.dll',
        original/'Element TD 2_Data'/'level1', original/'Element TD 2_Data'/'sharedassets2.assets',
        original/plugin/'steam_api64.dll',
        original/plugin/'steam_settings', original/plugin/'steam_settings'/'steam_appid.txt',
        original/'nepice_settings'/'NemirtingasEpicEmu.json')
 savedir=original/'saves'
 mounted=set(files)|{savedir}
 with patch.object(u,'GAME_MOUNTS',receipt),patch.object(Path,'cwd',return_value=game), \
      patch.dict(os.environ,PARTYDECK_PRIVATE_PLAYER=str(player),PRESSURE_VESSEL_FILESYSTEMS_RO='/other'):
  for exe, changes in (('speed2.exe',files[:1]),('D2R.exe',files[1:3]),('SPEED.EXE',files[3:4]),
                       ('Element TD 2.exe',files[4:-1]), ('DyingLightGame.exe',files[-1:])):
   with patch('partydeck_storage.mounted_paths',side_effect=[{savedir},set(changes)|{savedir}]):
    with u.remember_game_mounts(original,player,exe):
     pass
   assert json.loads(receipt.read_text())['paths']==sorted(str(path.relative_to(original)) for path in changes)
   # This fixture mocks mount(8). Only the requested targets should
   # acquire the source inode. The executable check still uses real links.
   samefile=Path.samefile
   def bound(path, other):
    if other in changes:
     return path == game/other.relative_to(original)
    return samefile(path,other)
   with patch('partydeck_storage.mounted_paths',return_value=mounted),patch.object(u.subprocess,'run') as run, \
        patch.object(Path,'samefile',bound):
    applied=u.prepare_game_mounts(player)
   roots=tuple(path for path in changes if path.parent not in changes)
   assert applied==tuple(game/path.relative_to(original) for path in roots)
   assert [call.args[0] for call in run.call_args_list]==[
       ['mount','--rbind' if src.is_dir() else '--bind',str(src),str(target)]
       for src,target in zip(roots,applied)]
   exports=os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
   assert all(str(game/path.relative_to(original)) in exports for path in changes)
   assert str(game/'saves') not in exports
  with patch('partydeck_storage.mounted_paths',return_value=mounted),patch.object(u.subprocess,'run') as run:
   with patch.object(Path,'cwd',return_value=original):
    assert u.prepare_game_mounts(player)==()
   run.assert_not_called()
  # With Undercoop there is no submount to restore. The normal game view
  # carries the files already changed in the player's native overlay.
  with patch('partydeck_storage.mounted_paths',return_value={savedir}):
   with u.remember_game_mounts(original,player,'speed2.exe'):
    pass
  assert not receipt.exists()
print('UMU game mounts: Extra Options, recursive D2R plugins, Together ASI loader and private save preservation verified.')
