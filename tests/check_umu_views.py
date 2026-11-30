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
 for exe in ('speed2.exe', 'D2R.exe'):
  (original/exe).touch()
  os.link(original/exe,game/exe)
 for directory in (original,game):
  (directory/'scripts').mkdir()
  (directory/'scripts'/'NFSU2ExtraOptionsSettings.ini').touch()
  (directory/'d2rloader'/'plugins').mkdir(parents=True)
  (directory/'d2rloader'/'plugins'/'another.dll').touch()
 files=(original/'scripts'/'NFSU2ExtraOptionsSettings.ini',
        original/'d2rloader'/'plugins', original/'d2rloader'/'plugins'/'another.dll')
 savedir=original/'saves'
 mounted=set(files)|{savedir}
 with patch.object(u,'GAME_MOUNTS',receipt),patch.object(Path,'cwd',return_value=game), \
      patch.dict(os.environ,PARTYDECK_PRIVATE_PLAYER=str(player),PRESSURE_VESSEL_FILESYSTEMS_RO='/other'):
  for exe, changes in (('speed2.exe',files[:1]),('D2R.exe',files[1:])):
   with patch('partydeck_storage.mounted_paths',side_effect=[{savedir},set(changes)|{savedir}]):
    with u.remember_game_mounts(original,player,exe):
     pass
   assert json.loads(receipt.read_text())['paths']==sorted(str(path.relative_to(original)) for path in changes)
   with patch('partydeck_storage.mounted_paths',return_value=mounted),patch.object(u.subprocess,'run') as run:
    applied=u.prepare_game_mounts(player)
   expected=game/changes[0].relative_to(original)
   assert applied==(expected,)
   assert run.call_args.args[0]==['mount','--bind' if exe=='speed2.exe' else '--rbind',
                                  str(changes[0]),str(expected)]
   exports=os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
   assert all(str(game/path.relative_to(original)) in exports for path in changes)
   assert str(game/'saves') not in exports
  with patch('partydeck_storage.mounted_paths',return_value=mounted),patch.object(u.subprocess,'run') as run:
   with patch.object(Path,'cwd',return_value=original):
    assert u.prepare_game_mounts(player)==()
   run.assert_not_called()
  # Undercoop can rewrite its INI in scripts and maintain its own workspace.
  for directory in (original,game):
   (directory/'mods').mkdir()
  undercoop={original/'scripts', original/'mods'}
  with patch('partydeck_storage.mounted_paths',side_effect=[{savedir},undercoop|{savedir}]):
   with u.remember_game_mounts(original,player,'speed2.exe',writable=True):
    pass
  with patch('partydeck_storage.mounted_paths',return_value=undercoop|{savedir}),patch.object(u.subprocess,'run') as run:
   assert u.prepare_game_mounts(player)==(game/'mods',game/'scripts')
  assert set(os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')) >= {str(game/'mods'),str(game/'scripts')}
  assert all(call.args[0][:2]==['mount','--rbind'] for call in run.call_args_list)
print('UMU game mounts: Extra Options, recursive D2R plugins, exact exports and private save preservation verified.')
