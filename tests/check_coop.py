import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'  # Existing French UI contract checks.
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import Mock, patch

path = Path(__file__).resolve().parents[1] / "scripts/partydeck-batocera-coop.py"
sys.path.insert(0, str(path.parent))
from partydeck_profiles import defaults, save_profile
spec = importlib.util.spec_from_file_location("coop", path)
coop = importlib.util.module_from_spec(spec)
sys.modules["coop"] = coop
spec.loader.exec_module(coop)

# Raise a low ceiling when allowed, stay within the kernel maximum and
# preserve higher limits. Permission failures still permit the soft increase.
for soft, hard, kernel_max, expected in (
    (1024, 1048576, 1048576, (65536, 1048576)),
    (1024, 4096, 1048576, (65536, 65536)),
    (1024, 4096, 32768, (32768, 32768)),
    (1024, 4096, 4096, (4096, 4096)),
    (131072, 1048576, 1048576, (131072, 1048576)),
    (-1, -1, 1048576, (-1, -1)),
    (1024, -1, 1048576, (65536, -1)),
):
    with patch.object(Path, 'read_text', return_value=str(kernel_max)), \
         patch.object(coop.resource,'getrlimit',side_effect=[(soft,hard),expected]), \
         patch.object(coop.resource,'setrlimit') as change, \
         patch.object(coop.os,'execv') as execute:
        coop.run_compositor(['/bin/compositor','argument with spaces'])
        if expected!=(soft,hard):
            change.assert_called_once_with(coop.resource.RLIMIT_NOFILE,expected)
        else:change.assert_not_called()
        execute.assert_called_once_with('/bin/compositor',['/bin/compositor','argument with spaces'])
with patch.object(Path, 'read_text', return_value='1048576'), \
     patch.object(coop.resource,'getrlimit',side_effect=[(1024,4096),(4096,4096)]), \
     patch.object(coop.resource,'setrlimit',side_effect=[PermissionError('denied'),None]) as change, \
     patch.object(coop.os,'execv') as execute:
    coop.run_compositor(['/bin/compositor'])
    assert [call.args[1] for call in change.call_args_list] == [(65536,65536),(4096,4096)]
    execute.assert_called_once()
with patch.object(coop.resource,'getrlimit',return_value=(1024,65536)), \
     patch.object(coop.resource,'setrlimit',side_effect=PermissionError('denied')), \
     patch.object(coop.os,'execv') as execute:
    coop.run_compositor(['/bin/compositor'])
    execute.assert_called_once()

# Exercise actual fork/exec inheritance without changing this test's limits.
import json
import subprocess
before=coop.resource.getrlimit(coop.resource.RLIMIT_NOFILE)
for hard in (4096,65536):
    if before[1]!=coop.resource.RLIM_INFINITY and before[1]<hard:continue
    bootstrap=('import os,resource,sys; '
               f'resource.setrlimit(resource.RLIMIT_NOFILE,(1024,{hard})); '
               'os.execv(sys.executable,[sys.executable,*sys.argv[1:]])')
    probe='import json,resource; print(json.dumps(resource.getrlimit(resource.RLIMIT_NOFILE)))'
    result=subprocess.run([sys.executable,'-c',bootstrap,str(path),'_gamescope',
                           sys.executable,'-c',probe],capture_output=True,text=True,check=True)
    observed = json.loads(result.stdout.splitlines()[-1])
    raised = min(65536, int(Path('/proc/sys/fs/nr_open').read_text()))
    assert observed == [max(hard, raised)] * 2 or (
        observed == [hard, hard] and 'plafond de fichiers limité' in result.stdout), result.stdout
assert coop.resource.getrlimit(coop.resource.RLIMIT_NOFILE)==before

# The fix must fail closed for an unrecognized runtime.
with tempfile.TemporaryDirectory() as temp, patch.object(coop, '__file__', str(path.parents[1] / path.name)):
    app = Path(temp)
    for binary in (app / 'shared/bin/gamescope-kbm', app / 'lib/libwlroots-0.20.so'):
        binary.parent.mkdir(parents=True, exist_ok=True)
        binary.touch()
    original_env = {'LD_PRELOAD': 'custom.so'}
    assert coop.gamescope_cursor_environment(app, original_env) is original_env
    with patch.object(coop.hashlib, 'file_digest', side_effect=[
        Mock(hexdigest=lambda: '3169e9b0187b98a47613e37252d20a9814abbe1f17bb37aea791d44c482967fe'),
        Mock(hexdigest=lambda: '0a89bdd24ced7628fbd75d2dbbfed269c1363e169ddfe25c19bb94cb40c3a628'),
    ]):
        fixed_env = coop.gamescope_cursor_environment(app, original_env)
    assert fixed_env['LD_PRELOAD'].endswith('/plugins/GamescopeCursorRelease/cursor-release.so')
    assert fixed_env['SHARUN_ALLOW_LD_PRELOAD'] == '1'
    assert original_env == {'LD_PRELOAD': 'custom.so'}

pad, another, keyboard, mouse = [
    coop.Device(Path(f"/dev/input/event{i}"), category, "", Path(f"/sys/mock/{i}"))
    for i, category in enumerate((coop.GAMEPADS, coop.GAMEPADS, coop.KEYBOARDS, coop.MICE))
]
assert coop.assign_players([pad, keyboard, mouse], "auto", "auto") == [[pad], [keyboard, mouse]]
assert coop.assign_players([pad], "auto", "auto") == [[pad]]
assert coop.assign_players([keyboard, mouse], "auto", "auto") == [[keyboard, mouse]]
assert coop.assign_players([pad, another, keyboard, mouse], "auto", "auto") == [[pad], [another]]
assert coop.assign_players([pad, keyboard, mouse], "1", "auto") == [[pad]]
assert coop.assign_players([pad, keyboard, mouse], "2", "clavier-j1") == [[keyboard, mouse], [pad]]
with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, WAYLAND_DISPLAY="wayland-0", PARTYDECK_WAYLAND_MOUSE="1"):
    root = Path(temp)
    (root / "capabilities").mkdir()
    (root / "capabilities/rel").write_text("103\n")
    xy = coop.Device(Path("/dev/input/event4"), coop.MICE, "", root)
    devices = [pad, keyboard, mouse, xy]
    assert coop.assign_players(devices, "2", "clavier-j1") == [[keyboard, xy], [pad]]
    assert coop.assign_players(devices, "2", "clavier-j2") == [[pad], [keyboard, xy]]
    assert coop.assign_players(devices, "auto", "auto") == [[pad], [keyboard, xy]]
    assert coop.assign_players(devices, "1", "clavier-j1") == [[keyboard, mouse]]
    with patch.object(coop, "focus_window") as focus:
        players = [[pad], [another], [keyboard, xy]]
        coop.focus_startup_window({1: "811", 0: "810", 2: "812"}, players)
        focus.assert_called_once_with("812")
        # If not all windows appeared before the timeout, use one we know.
        coop.focus_startup_window({1: "811", 0: "810"}, players)
        focus.assert_called_with("810")
    with patch.dict(os.environ, WAYLAND_DISPLAY=""):
        assert coop.assign_players(devices, "2", "clavier-j2") == [[pad], [keyboard, mouse]]
assert coop.assign_players([pad, keyboard, mouse], "auto", "auto", False) == [[pad]]
assert coop.assign_players([pad, another, keyboard, mouse], "auto", "auto", False) == [[pad], [another]]
assert coop.assign_players([pad, another, keyboard, mouse], "2", "clavier-j2", False) == [[pad], [another]]
for devices, count, detected, required in (([keyboard, mouse], "auto", 0, 1),
                                           ([pad, keyboard, mouse], "2", 1, 2)):
    try:
        coop.assign_players(devices, count, "auto", False)
        raise AssertionError("Keyboard assigned despite disabled option")
    except ValueError as error:
        assert str(error).splitlines()[0] == (
            f'Manettes détectées : {detected}. Manettes nécessaires : {required}.')
        assert 'réservés aux menus' in str(error)

# The graphical launch entry point displays the cause and preserves the error
# in the session journal, including on systems where the dialog cannot open.
with tempfile.TemporaryDirectory() as folder:
    game = Path(folder) / 'Game.wine'
    game.mkdir()
    args = [str(path), 'play-party', folder, folder, folder, str(game), '2']
    problem = ValueError('Manettes détectées : 1. Manettes nécessaires : 2.')
    with patch.object(coop.sys, 'argv', args), \
         patch.object(coop, 'run_session', side_effect=problem), \
         patch.dict(os.environ, DISPLAY=':0'), \
         patch('partydeck_couch.launch_error_dialog', return_value=False), \
         patch.object(coop.C, 'CDLL') as library, contextlib.redirect_stderr(io.StringIO()) as err:
        library.return_value.SDL_ShowSimpleMessageBox.return_value = 0
        assert coop.main() == 1
        library.assert_called_once_with('libSDL2-2.0.so.0')
        library.return_value.SDL_ShowSimpleMessageBox.assert_called_once_with(
            0x10, 'Windows Party · Lancement interrompu'.encode(), str(problem).encode(), None)
        assert str(problem) in err.getvalue()
    with patch.object(coop.sys, 'argv', args), \
         patch.object(coop, 'run_session', side_effect=problem), \
         patch.dict(os.environ, DISPLAY=':0'), \
         patch('partydeck_couch.launch_error_dialog', return_value=False), \
         patch('partydeck_launch_error.shutil.which', return_value=None), \
         patch.object(coop.C, 'CDLL', side_effect=OSError('SDL unavailable')), \
         contextlib.redirect_stderr(io.StringIO()) as err:
        assert coop.main() == 1
        assert str(problem) in err.getvalue()
    with patch.object(coop.sys, 'argv', args), patch.object(coop, 'run_session', return_value=139), \
         patch.dict(os.environ, DISPLAY=':0', PARTYDECK_LAUNCH_LOG='/tmp/current.log'), \
         patch('partydeck_couch.launch_error_dialog', return_value=True) as dialog:
        assert coop.main() == 139
        assert dialog.call_args.args[1] == ('Le lancement de la partie a échoué (code 139).\n\n'
                                             'Journal du lancement · /tmp/current.log')
    with patch.object(coop.sys, 'argv', [*args[:5], str(game / 'missing.wine'), '2']), \
         patch.object(coop, 'run_session') as start, \
         patch('partydeck_launch_error.show_launch_error') as dialog:
        assert coop.main() == 1
        start.assert_not_called()
        assert 'missing.wine' in dialog.call_args.args[0]

with patch.object(coop.subprocess, "run") as run:
    run.return_value.stdout = "321\n"
    run.return_value.returncode = 0
    assert coop.top_window("partydeck-coop-123-j1") == "321"
    assert run.call_args.args[0] == ["xdotool", "search", "--onlyvisible", "--class",
                                    "^partydeck-coop-123-j1$"]

# Hidden windows are discovered by the same exact player class; ambiguity
# never activates a possibly unrelated window.
with patch.object(coop.subprocess, "run") as run:
    run.side_effect = [Mock(stdout="", returncode=1), Mock(stdout="322\n", returncode=0)]
    assert coop.top_window("partydeck-coop-123-j2") == "322"
    assert run.call_args.args[0] == ["xdotool", "search", "--class", "^partydeck-coop-123-j2$"]
with patch.object(coop.subprocess, "run") as run:
    run.return_value = Mock(stdout="321\n322\n", returncode=0)
    assert coop.top_window("partydeck-coop-123-j1") is None
    assert run.call_count == 1

with tempfile.TemporaryDirectory() as temp, \
     patch.object(coop, "sandbox_arguments", return_value=[]), \
     patch.object(coop.subprocess,"Popen") as popen, \
     patch.dict(os.environ, PARTYDECK_PRIVATE_LAN_IP='192.168.247.99'):
    base = Path(temp)
    game = base / "Game.wsquashfs"
    coop.start_player(base, base / "j2", game, game, [], (960, 0, 960, 1080), "test-j2")
    assert popen.call_args.kwargs["env"]["SDL_VIDEO_X11_WMCLASS"] == "test-j2"
    assert popen.call_args.kwargs['env'].get('gamescope_cursor_composite') == os.environ.get('gamescope_cursor_composite')
    assert 'PARTYDECK_PRIVATE_LAN_IP' not in popen.call_args.kwargs['env']
    assert 'PARTYDECK_PRIVATE_LAN_IP' not in popen.call_args.args[0]
    assert popen.call_args.kwargs['stdin']==coop.subprocess.DEVNULL
    assert "test-j2" not in popen.call_args.args[0]
    assert "-W" in popen.call_args.args[0]
    assert "--backend-disable-keyboard" not in popen.call_args.args[0]
    assert "--backend-disable-mouse" not in popen.call_args.args[0]
    assert "--grab" not in popen.call_args.args[0]
    coop.start_player(base, base / "j2", game, game, [keyboard, mouse],
                      (960, 0, 960, 1080), "test-j2", shared_keyboard_mouse=False)
    exclusive = popen.call_args.args[0]
    assert "--backend-disable-keyboard" in exclusive
    assert "--backend-disable-mouse" in exclusive
    assert "--grab" in exclusive
    assert "--libinput-hold-dev=/dev/input/event2,/dev/input/event3," in exclusive
    # Enabling the toolbox virtual controls still leaves the physical mouse on one route.
    coop.start_player(base, base / "j2", game, game, [keyboard, mouse],
                      (0, 540, 1920, 540), "test-j2", shared_keyboard_mouse=True)
    physical = popen.call_args.args[0]
    assert "--backend-disable-mouse" in physical and "--libinput-hold-dev=/dev/input/event2,/dev/input/event3," in physical
    with patch.dict(os.environ, WAYLAND_DISPLAY="wayland-0", PARTYDECK_WAYLAND_MOUSE="1"):
        def pointer_args(devices, shared, virtual=False, count=2):
            coop.start_player(base, base/"j2", game, game, devices, (0, 540, 1920, 540), "test-j2",
                              shared_keyboard_mouse=shared, player_count=count, virtual_input=virtual)
            cmd = popen.call_args.args[0]
            return cmd[:cmd.index("--")]

        # Both controller windows use relative movement only on focus.
        for controller in (pad, another):
            cmd = pointer_args([controller], True)
            assert cmd.count("--force-grab-cursor") == 1
            assert "--backend-disable-mouse" not in cmd and "--grab" not in cmd
        # Dedicated keyboard/mouse keeps one SDL path. The other
        # player can use the toolbox without grabbing the desktop pointer.
        for virtual in (False, True):
            cmd = pointer_args([keyboard, mouse], False, virtual)
            assert "--force-grab-cursor" in cmd
            assert not {"--backend-disable-mouse", "--backend-disable-keyboard", "--grab"}.intersection(cmd)
            assert not any(arg.startswith("--libinput-hold-dev=") for arg in cmd)
            assert coop.sandbox_arguments.call_args.args[1] == []
            cmd = pointer_args([pad], False, virtual)
            assert "--force-grab-cursor" not in cmd and "--grab" not in cmd
            assert ("--backend-disable-mouse" in cmd) == (not virtual)
        assert "--force-grab-cursor" not in pointer_args([pad], True, count=1)
        for override in (dict(WAYLAND_DISPLAY=""), dict(PARTYDECK_WAYLAND_MOUSE="0")):
            with patch.dict(os.environ, **override):
                assert "--force-grab-cursor" not in pointer_args([pad], True)
                cmd = pointer_args([keyboard, mouse], False)
                assert "--force-grab-cursor" not in cmd
                assert "--grab" in cmd and "--libinput-hold-dev=/dev/input/event2,/dev/input/event3," in cmd
                assert coop.sandbox_arguments.call_args.args[1] == [keyboard, mouse]
    network=Mock(fds=[200]);network.prefix.return_value=['python3','partydeck_private_lan.py','_enter','200','1','2','--']
    network.child_prefix.return_value=['python3','partydeck_private_lan.py','_enter-path','/proc/123/ns/net','1','2','1','3','--']
    network.address.return_value='192.168.247.11'
    coop.start_player(base,base/'j1',game,game,[pad],(0,0,1920,540),'private-j1',network=network)
    command=popen.call_args.args[0]
    assert command[:3]==[sys.executable,str(path),'_gamescope']
    assert command[3:5]==[str(base/'AppRun'),'gamescope-kbm']
    child=network.child_prefix.return_value
    assert command[command.index('sh')+1:command.index('sh')+1+len(child)]==child
    assert 'pass_fds' not in popen.call_args.kwargs
    assert command[command.index('PARTYDECK_PRIVATE_LAN_IP')+1]=='192.168.247.11'

    dying = base / 'Dying Light.wsquashfs'
    dl_profile = defaults(dying)
    network.count = 2
    with patch('partydeck_profiles.profile_path', return_value=base), \
         patch('partydeck_profiles.read_profile', return_value=dl_profile), \
         patch.object(coop.element, 'controls') as controls:
        for split, w, h in [('horizontal', 1920, 540), ('vertical', 960, 1080), ('vertical', 1280, 1440)]:
            coop.start_player(base, base/'j1', dying, dying, [pad], (0, 0, w, h), 'dying-j1',
                              network=network, saves=base/'saves', player_count=2, split=split)
            command = popen.call_args.args[0]
            assert command[command.index('PARTYDECK_PRIVATE_LAN_IP')+1] == '192.168.247.11'
            assert command[command.index('-w'):command.index('-w')+6] == ['-w',str(w),'-h',str(h),'-S','fit']
            env = popen.call_args.kwargs['env']
            assert env['PARTYDECK_SESSION_PLAYERS'] == '2'
            assert (env['PARTYDECK_PLAYER_WIDTH'], env['PARTYDECK_PLAYER_HEIGHT']) == (str(w), str(h))
            assert command[command.index(coop.dying.pad.MODE)-1] == '--unsetenv'
            assert 'PROTON_SONY_HIDRAW_XINPUT' not in command
            assert command[command.index(coop.dying.HOST_ENV)+1] == '1'
            assert coop.dying.JOIN_ENV not in command
        # Switching a Dying Light seat from DualSense to keyboard must not
        # inherit the virtual pad, even when the previous environment did.
        with patch.dict(os.environ, WAYLAND_DISPLAY='wayland-0', PARTYDECK_WAYLAND_MOUSE='1',
                        PARTYDECK_DYING_PAD='virtual-x360'), patch('partydeck_dying_xbox.virtual_pad') as xbox:
            for mode, owner in (('clavier-j1', 0), ('clavier-j2', 1)):
                seats = coop.assign_players([pad, another, keyboard, mouse], '2', mode)
                for i, assigned in enumerate(seats):
                    coop.start_player(base, base/f'j{i+1}', dying, dying, assigned, (0, i*540, 1920, 540),
                                      f'dying-j{i+1}', shared_keyboard_mouse=False, saves=base/'saves',
                                      player_count=2, split='horizontal')
                    command = popen.call_args.args[0]
                    gs = command[:command.index('--')]
                    assert ('--force-grab-cursor' in gs) == (i == owner)
                    for flag in ('--backend-disable-mouse', '--backend-disable-keyboard'):
                        assert (flag in gs) == (i != owner)
                    assert '--grab' not in gs and not any(a.startswith('--libinput-hold-dev=') for a in gs)
                    assert coop.sandbox_arguments.call_args.args[1] == ([] if i == owner else [pad])
                    assert command[command.index(coop.dying.pad.MODE)-1] == '--unsetenv'
                    assert '/tmp/partydeck-dying-pad.bin' not in command
            xbox.assert_not_called()
        dl_profile[coop.dying.ADAPTER].update(host_player=2, auto_join=True)
        for i in range(2):
            network.address.return_value = f'192.168.247.1{i+1}'
            coop.start_player(base, base/f'j{i+1}', dying, dying, [pad], (960*i, 0, 960, 1080), f'dying-j{i+1}',
                              network=network, network_index=i, saves=base/'saves', player_count=2, split='vertical')
            command = popen.call_args.args[0]
            assert command[command.index(coop.dying.HOST_ENV)+1] == '2'
            assert command[command.index(coop.dying.JOIN_ENV)+1] == '1'
            assert command[command.index('PARTYDECK_PRIVATE_LAN_IP')+1] == f'192.168.247.1{i+1}'
        network.address.return_value = '192.168.247.11'
        sony = coop.Device(another.node, coop.GAMEPADS, '', base/'sony')
        (sony.sysfs/'id').mkdir(parents=True)
        (sony.sysfs/'id/vendor').write_text('054c')
        (sony.sysfs/'id/product').write_text('0ce6')
        (sony.sysfs/'id/bustype').write_text('0005')
        target = Path('/dev/input/event267')
        released = []

        @contextlib.contextmanager
        def xbox(node, label):
            assert node == another.node and label == 'J2'
            try:
                yield target, "/dev/shm/test-dying-pad"
            finally:
                released.append(label)

        def launch_dualsense():
            return coop.start_player(base, base/'j2', dying, dying, [sony], (960, 0, 960, 1080), 'dying-j2',
                                     saves=base/'saves', player_count=2, split='vertical')

        with patch('partydeck_dying_xbox.virtual_pad', xbox):
            process = launch_dualsense()
            command = popen.call_args.args[0]
            assert command[command.index(coop.dying.pad.MODE)+1] == 'virtual-x360'
            assert command[command.index('SDL_JOYSTICK_HIDAPI')+1] == '0'
            frame = command.index('/tmp/partydeck-dying-pad.bin')
            assert command[frame-2:frame] == ['--bind', '/dev/shm/test-dying-pad']
            chosen, = coop.sandbox_arguments.call_args.args[1]
            assert chosen.node == target and chosen.category == coop.GAMEPADS
            assert chosen.sysfs != sony.sysfs and released == []
            assert command[command.index('PROTON_SONY_HIDRAW_XINPUT')-1] == '--unsetenv'
            coop.stop_players([process])
            assert released == ['J2']
            with patch.object(coop, 'start_compositor', side_effect=OSError('launch failed')):
                try:
                    launch_dualsense()
                except OSError:
                    pass
                assert released == ['J2', 'J2']
        with patch('partydeck_dying_xbox.virtual_pad', side_effect=OSError('uinput unavailable')):
            launch_dualsense()
            command = popen.call_args.args[0]
            assert command[command.index(coop.dying.pad.MODE)+1] == 'xinput'
            assert command[command.index('PROTON_SONY_HIDRAW_XINPUT')+1] == '1'
            assert coop.sandbox_arguments.call_args.args[1] == [sony]
        controls.assert_not_called()

    # Each gamepad gets its own pair. The physical keyboard/mouse player
    # never receives that pair or starts a second translator.
    element = base / 'Element TD 2.wsquashfs'
    et_profile = defaults(element)
    et_profile['element-td2'].update(cursor_speed=125, right_cursor_speed=50, horizontal_hud_scale=150)
    with patch('partydeck_profiles.profile_path', return_value=base), \
         patch('partydeck_profiles.read_profile', return_value=et_profile), \
         patch.dict(os.environ, WAYLAND_DISPLAY="wayland-0", PARTYDECK_WAYLAND_MOUSE="1"), \
         patch.object(coop.element, 'controls') as controls:
        for i, device in enumerate((pad, another)):
            seat = controls.return_value.__enter__.return_value
            seat.nodes = (f'/dev/input/event1{i}', f'/dev/input/event2{i}')
            process = coop.start_player(base, base/f'j{i+1}', element, element, [device],
                                        (960*i, 0, 960, 1080), f'element-j{i+1}',
                                        shared_keyboard_mouse=bool(i), saves=base/'saves',
                                        player_count=2, split='vertical')
            controls.assert_called_with(base/f'j{i+1}', device.node, et_profile['element-td2'], 960, 1080)
            command = popen.call_args.args[0]
            env = popen.call_args.kwargs['env']
            assert [arg for arg in command if arg.startswith('--libinput-hold-dev=')] == [
                '--libinput-hold-dev=' + ','.join(seat.nodes) + ',']
            assert '--grab' in command
            assert '--force-grab-cursor' not in command
            assert env['gamescope_cursor_composite'] == '2'
            assert command[command.index(coop.element.PAD_HUD)+1] == '1'
            if i == 0:
                assert coop.element.MUTE_MUSIC not in command
            else:
                assert command[command.index(coop.element.MUTE_MUSIC)+1] == '1'
            assert coop.element.HORIZONTAL_HUD not in command
            assert [command[command.index(flag)+1] for flag in ('-W', '-H', '-w', '-h')] == [
                '960', '1080', '960', '1080']
            assert '-S' not in command
            assert '--backend-disable-mouse' in command
            assert ('--backend-disable-keyboard' in command) == (i == 0)
            seat.start.assert_called_once_with()
            controls.return_value.__exit__.assert_not_called()
            process.poll.return_value = 0
            coop.stop_players([process])
            controls.return_value.__exit__.assert_called_once()
            controls.reset_mock()
        et_profile['element-td2']['controller_icons'] = False
        process = coop.start_player(base, base/'j1', element, element, [pad],
                                    (0, 0, 1920, 540), 'element-j1', saves=base/'saves',
                                    player_count=2, split='horizontal')
        command = popen.call_args.args[0]
        assert command[command.index(coop.element.PAD_HUD)+1] == '0'
        assert command[command.index(coop.element.HORIZONTAL_HUD)+1] == '150'
        process.pad2key.close()
        controls.reset_mock()
        et_profile['element-td2']['controller_icons'] = True
        # A relaunch from a French desktop must not change A/W into Q/Z,
        # even if a different player takes the first Xwayland display.
        host = dict(DISPLAY=':0', XKB_DEFAULT_RULES='base', XKB_DEFAULT_MODEL='pc104',
                    XKB_DEFAULT_LAYOUT='fr,us', XKB_DEFAULT_VARIANT='oss,',
                    XKB_DEFAULT_OPTIONS='grp:alt_shift_toggle')
        private = dict(XKB_DEFAULT_RULES='evdev', XKB_DEFAULT_MODEL='pc105',
                       XKB_DEFAULT_LAYOUT='us', XKB_DEFAULT_VARIANT='', XKB_DEFAULT_OPTIONS='')
        with patch.object(coop, 'start_compositor') as start, patch.dict(os.environ, host):
            for attempt, displays in enumerate(((':1', ':2'), (':2', ':1'))):
                for i, device in enumerate((pad, another)):
                    state = base / f'element-{attempt}-{i}.exit'
                    state.with_suffix('.display').write_text(json.dumps({'DISPLAY': displays[i]}))
                    process = coop.start_player(base, base/f'j{i+1}', element, element, [device],
                                                (960*i, 0, 960, 1080), f'element-j{i+1}',
                                                shared_keyboard_mouse=bool(i), saves=base/'saves', exit_state=state)
                    env = start.call_args.args[1]
                    assert {k: env[k] for k in private} == private
                    seat.start.assert_called_once_with()
                    assert all(os.environ[k] == v for k, v in host.items())
                    process.pad2key.close()
                    controls.reset_mock()
            coop.start_player(base, base/'j2', element, element, [keyboard, mouse],
                              (960, 0, 960, 1080), 'element-j2', shared_keyboard_mouse=False,
                              saves=base/'saves', player_count=2, split='vertical')
            assert all(start.call_args.args[1][k] == v for k, v in host.items())
            controls.assert_not_called()
        for split, count, tile in [('vertical', 2, (960, 1080)), ('vertical', 1, (960, 1080)),
                                   ('vertical', 4, (960, 540)), ('horizontal', 2, (1920, 540)),
                                   ('horizontal', 1, (1920, 1080)), ('horizontal', 4, (960, 540))]:
            coop.start_player(base, base/'j2', element, element, [keyboard, mouse],
                              (0, 0, *tile), 'element-j2', shared_keyboard_mouse=False,
                              saves=base/'saves', player_count=max(2, count), screen_count=count, split=split)
            controls.assert_not_called()
            command = popen.call_args.args[0]
            assert '--libinput-hold-dev=/dev/input/event2,/dev/input/event3,' in command
            assert '--grab' in command
            assert [int(command[command.index(flag)+1]) for flag in ('-W', '-H', '-w', '-h')] == [*tile, *tile]
            assert '-S' not in command
            assert coop.element.PEERS not in command
            assert command[command.index(coop.element.MUTE_MUSIC)+1] == '1'
            assert command[command.index(coop.element.PAD_HUD)+1] == '0'
            if split == 'horizontal' and count == 2:
                assert command[command.index(coop.element.HORIZONTAL_HUD)+1] == '150'
            else:
                assert coop.element.HORIZONTAL_HUD not in command
        group = Mock(count=3)
        et_profile['element-td2']['music_j1_only'] = False
        group.child_prefix.return_value = network.child_prefix.return_value
        group.address.side_effect = lambda n: f'192.168.247.{11+n}'
        coop.start_player(base, base/'j2', element, element, [keyboard, mouse],
                          (0, 0, 960, 540), 'element-j2', network=group, network_index=1,
                          saves=base/'saves', player_count=3, split='horizontal')
        command = popen.call_args.args[0]
        assert command[command.index(coop.element.PEERS)+1] == '192.168.247.11,192.168.247.13'
        assert command[command.index(coop.element.MUTE_MUSIC)+1] == '0'
        assert command[command.index('PARTYDECK_PRIVATE_LAN_IP')+1] == '192.168.247.12'
        with patch.object(coop, 'start_compositor', side_effect=RuntimeError('launch failed')):
            try:
                coop.start_player(base, base/'j1', element, element, [pad], (0,0,960,1080),
                                  'element-j1', saves=base/'saves')
                raise AssertionError('Gamescope did not fail')
            except RuntimeError as error:
                assert str(error) == 'launch failed'
            controls.return_value.__exit__.assert_called_once()
            seat.start.assert_not_called()

    coop.start_player(base, base/'j2', game, game, [pad], (960, 0, 960, 1080), 'dst-j2',
                      dst=True, player_count=2, split='vertical', session_token='a'*32)
    command = popen.call_args.args[0]
    assert [command[command.index(flag)+1] for flag in ('-W', '-H', '-w', '-h')] == [
        '960', '1080', '1280', '1440']
    assert command[command.index('-S')+1] == 'fit'
    assert '--ro-bind' in command
    with patch.dict(os.environ, WAYLAND_DISPLAY='wayland-0', PARTYDECK_WAYLAND_MOUSE='1',
                    PARTYDECK_DST_KEYBOARD='1'):
        os.environ.pop('gamescope_cursor_composite', None)
        # J4 on the second PC is the second local player. SDL hides the raw
        # devices, but DST must still know who owns the keyboard and mouse.
        for owner, devices, split, tile, game_size in (
                ('j4', [keyboard, mouse], 'horizontal', (0, 540, 1920, 540), (1920, 540)),
                ('j1', [keyboard, mouse], 'vertical', (0, 0, 960, 1080), (1280, 1440)),
                ('j2', [pad], 'horizontal', (0, 540, 1920, 540), (1920, 540))):
            coop.start_player(base, base/owner, game, game, devices, tile, 'dst-' + owner,
                              dst=True, player_count=4, screen_count=2, split=split, session_token='a'*32)
            command = popen.call_args.args[0]
            env = popen.call_args.kwargs['env']
            assert tuple(int(command[command.index(f)+1]) for f in ('-W', '-H')) == tile[2:]
            assert tuple(int(command[command.index(f)+1]) for f in ('-w', '-h')) == game_size
            assert (env.get(coop.DST_KEYBOARD) == '1') == (mouse in devices)
            assert (env.get('gamescope_cursor_composite') == '2') == (mouse in devices)
            if mouse in devices:
                assert command[command.index('-S')+1] == 'fit'
                assert '--force-grab-cursor' in command and '--grab' not in command
        coop.start_player(base, base/'j2', game, game, [keyboard, mouse], (0, 0, 1920, 1080),
                          'dst-j2', dst=True, player_count=2, screen_count=1, split='horizontal',
                          session_token='a'*32)
        command = popen.call_args.args[0]
        assert popen.call_args.kwargs['env'][coop.DST_KEYBOARD] == '1'
        assert 'gamescope_cursor_composite' not in popen.call_args.kwargs['env']
        assert '-S' not in command and command[command.index('-h')+1] == '1080'
        coop.start_player(base, base/'j1', game, game, [keyboard, mouse], (0, 0, 1920, 540), 'other')
        assert coop.DST_KEYBOARD not in popen.call_args.kwargs['env']
    with patch.object(Path, 'read_text', return_value='  --force-windows-fullscreen  Force fullscreen'):
        for split, expected in [('vertical', True), ('horizontal', False)]:
            coop.start_player(base, base/'j1', game, game, [pad], (0, 0, 960, 1080), 'dst-j1',
                              dst=True, player_count=2, split=split, session_token='a'*32)
            assert ('--force-windows-fullscreen' in popen.call_args.args[0]) == expected

with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, DISPLAY=':0'), \
     patch.object(coop.subprocess, 'run') as run, patch.object(coop, 'window_geometry') as geometry:
    state = Path(temp)/'session.json'
    state.with_suffix('.display').write_text('{"DISPLAY":":0.0"}')
    assert not coop.fit_dst_window(state, 1280, 1440)
    run.assert_not_called()
    state.with_suffix('.display').write_text('{"DISPLAY":":2"}')
    run.return_value = Mock(stdout='123\n456\n', returncode=0)
    assert not coop.fit_dst_window(state, 1280, 1440)
    geometry.assert_not_called()
    run.return_value = Mock(stdout='123\n', returncode=0)
    geometry.side_effect = [(0, 360, 1280, 720), (0, 0, 1280, 1440)]
    assert not coop.fit_dst_window(state, 1280, 1440)
    assert run.call_args.args[0] == ['xdotool', 'windowsize', '123', '1280', '1440', 'windowmove', '123', '0', '0']
    assert coop.fit_dst_window(state, 1280, 1440)
    assert all(call.kwargs['env']['DISPLAY'] == ':2' for call in run.call_args_list + geometry.call_args_list)
    assert run.call_args.args[0][1] == 'search'
    # The lower player's outer offset must never become part of the private
    # screen. Even a small offset leaves the last rows outside pointer reach.
    for offset in ((0, 36), (0, 540), (12, -6)):
        geometry.side_effect = [(*offset, 1920, 540), (0, 0, 1920, 540)]
        assert not coop.fit_dst_window(state, 1920, 540)
        assert run.call_args.args[0] == ['xdotool', 'windowmove', '123', '0', '0']
        assert run.call_args.kwargs['env']['DISPLAY'] == ':2'
        assert coop.fit_dst_window(state, 1920, 540)
        assert run.call_args.args[0][1] == 'search'
    geometry.side_effect = [(0, 0, 1280, 360)]
    assert coop.fit_dst_window(state, 1280, 360)

    # Only the Wine-Proton player that requested a vertical fit is eligible.
    run.reset_mock()
    geometry.reset_mock()
    size = (960,1080)
    assert coop.check_dying_window(state, size, 0, False) == 0
    run.assert_not_called()
    state.with_suffix('.dl-fit').touch()
    state.with_suffix('.display').write_text('{"DISPLAY":":0"}')
    assert coop.check_dying_window(state, size, 0, False) == 0
    run.assert_not_called()
    state.with_suffix('.display').write_text('{"DISPLAY":":1"}')
    run.return_value = Mock(stdout='123\n456\n', returncode=0)
    assert coop.check_dying_window(state, size, 0, False) == 0
    geometry.assert_not_called()
    run.return_value = Mock(stdout='123\n', returncode=0)
    geometry.side_effect = [(0,0,320,200), (75,0,810,1080), (0,0,960,1080), (0,0,768,1024)]
    assert coop.check_dying_window(state, size, 0, False) == 0
    assert coop.check_dying_window(state, size, 0, False) == 1
    assert run.call_args.args[0] == ['xdotool', 'windowsize', '123', '960', '1080', 'windowmove', '123', '0', '0']
    assert coop.check_dying_window(state, size, 1, False) is None
    assert coop.check_dying_window(state, size, 3, False) is None
    assert [c.args[0][1] for c in run.call_args_list].count('windowsize') == 1
    assert all(c.kwargs['env']['DISPLAY'] == ':1' for c in run.call_args_list + geometry.call_args_list)
    assert 'DyingLightGame' in run.call_args.args[0][-1]
    coop.clear_player_state(state)
    assert not state.with_suffix('.dl-fit').exists()

for split, second_position, inputs, shared, party, virtual, title in [
    ("horizontal", (0, 540, 1920, 540), [pad, keyboard, mouse], False, False, False, "Game"),
    ("vertical", (960, 0, 960, 1080), [pad, keyboard, mouse], False, False, False, "Game"),
    ("horizontal", (0, 540, 1920, 540), [pad, another], True, False, False, "Game"),
    ("vertical", (960, 0, 960, 1080), [pad, another], True, False, False, "Game"),
    ("horizontal", (0, 540, 1920, 540), [pad, another, keyboard, mouse], True, True, False, "Game"),
    ("horizontal", (0, 540, 1920, 540), [pad, keyboard, mouse], False, True, True, "Game"),
    ("horizontal", (0, 540, 1920, 540), [pad, another], True, True, False, "Black Ops II"),
    ("horizontal", (0, 540, 1920, 540), [pad, another], True, True, False, "Black Ops II lobby"),
    ("horizontal", (0, 540, 1920, 540), [pad, another], True, True, False, "Ocarina Story Co-op"),
    ("horizontal", (0, 540, 1920, 540), [pad, another], True, True, False, "Need for Speed Most Wanted 2005"),
    ("vertical", (960, 0, 960, 1080), [pad, another], True, True, False, "Need for Speed Most Wanted 2005"),
]:
    with tempfile.TemporaryDirectory() as temp, contextlib.ExitStack() as stack:
        def mock(obj, attr, **kwargs):
            return stack.enter_context(patch.object(obj, attr, **kwargs))
        base = Path(temp)
        stack.enter_context(patch("partydeck_bottles.ROOT",base/"bottles"))
        game = base / f"{title}.wsquashfs"
        bo2 = title.startswith("Black Ops II")
        custom_lobby = title == "Black Ops II lobby"
        story = title == "Ocarina Story Co-op"
        wayland = title == "Game" and (split == "horizontal" or virtual)
        stack.enter_context(patch.dict(os.environ, WAYLAND_DISPLAY="wayland-0" if wayland else "",
                                       PARTYDECK_WAYLAND_MOUSE="1"))
        most_wanted = title == "Need for Speed Most Wanted 2005"
        if party:
            profile = defaults(game)
            profile['keyboard_player'] = virtual
            if bo2:
                profile['bo2']['automatic_join'] = False
                profile['bo2']['open_custom_lobby'] = custom_lobby
            save_profile(base, game, profile)
            mock(coop, "PARTY_SAVES", new=base / "party-saves")
        mock(coop.shutil, "which", return_value="/path")
        mock(coop, "read_input_devices", return_value=inputs)
        monitor_call=mock(coop, "primary_monitor", return_value=(0, 0, 1920, 1080))
        graphics_call=mock(coop, "graphics_environment", return_value={})
        if party and not virtual:
            from partydeck_display import save_settings as save_desktop
            save_desktop(base,dict(gpu="system",output="DP-7"))
        mock(coop.subprocess, "run", return_value=Mock(returncode=0))
        mock(coop.signal, "signal")
        mock(coop, "stop_players")
        import partydeck_virtual_input as virtual_module
        mock(virtual_module,'probe',return_value=virtual)
        watcher=mock(virtual_module,'Watcher')
        processes = [Mock(pid=123, **{"poll.return_value": None, "wait.return_value": 0}),
                     Mock(pid=456, **{"poll.return_value": None, "wait.return_value": 0})]
        starts = mock(coop, "start_player", side_effect=processes)
        if most_wanted:
            network = stack.enter_context(patch('partydeck_private_lan.PrivateLAN'))
            prepare_mw = stack.enter_context(patch('partydeck_nfsmw.prepare_multiplayer'))
            stack.enter_context(patch('partydeck_couch.choose_nfsmw_mode', return_value='lan'))
            race_routing = stack.enter_context(patch('partydeck_nfsu2.RaceRouting'))
            mw_lan = stack.enter_context(patch('partydeck_controls.MostWantedLAN'))
        if bo2:
            mode = 'plutonium-zm' if custom_lobby else 'plutonium-mp'
            executable = 't6zm' if custom_lobby else 't6mp'
            choose_bo2 = stack.enter_context(patch('partydeck_couch.choose_bo2_mode', return_value=mode))
            prepare_plutonium = stack.enter_context(patch('partydeck_plutonium.prepare'))
            stack.enter_context(patch('partydeck_private_lan.PrivateLAN'))
            observer = stack.enter_context(patch('partydeck_bo2.AutoJoin'))
            def read_boot(player, token, started, game):
                assert starts.call_count == 1
                assert player.name == 'j1' and token and started and game == executable
                return ready.call_count == 2
            ready = stack.enter_context(patch('partydeck_bo2.startup_ready', side_effect=read_boot))
        if story:
            network = stack.enter_context(patch('partydeck_private_lan.PrivateLAN'))
            skin = 'partydeck-0123456789abcdef'
            prepare_skin = stack.enter_context(patch('partydeck_story_coop.prepare_game_skin', return_value=skin))
            def start_story(archive, work, lan, cache, options, count, host_settings):
                starts.assert_not_called()
                assert archive == game and lan is network.return_value
                assert work.is_relative_to(base / 'party-saves') and work.name == 'story-coop'
                assert cache == base / 'dependencies/ocarina-story-coop/v1.0.5'
                assert count == 2 and options['automatic']
                assert options['local_skin'] == skin
                assert host_settings.is_relative_to(base / 'runtime') and host_settings.parent.name == 'j1'
                return server
            server = Mock()
            boot_story = stack.enter_context(patch('partydeck_story_coop.start_server', side_effect=start_story))
            stop_story = stack.enter_context(patch('partydeck_story_coop.stop_server'))
        classes = [f"partydeck-coop-{os.getpid()}-j1", f"partydeck-coop-{os.getpid()}-j2"]
        windows = mock(coop, "top_window", side_effect={classes[0]:"810", classes[1]:"811"}.get)
        window_actions = []
        mock(coop, "focus_window", side_effect=lambda window: window_actions.append(("focus", window)))
        def place_window(window, _box):
            window_actions.append(("place", window))
            return True
        place = mock(coop, "place_window", side_effect=place_window)
        mock(coop, "reposition_windows")
        expected_placements = 2
        if story:
            class Clock:
                now = 0
                time_ns = staticmethod(time.time_ns)

                def monotonic(self):
                    return self.now

                def sleep(self, seconds):
                    self.now += seconds

            mock(coop, 'time', new=Clock())
            replacement = Mock(pid=789, **{'poll.return_value': None, 'wait.return_value': 0})
            processes.append(replacement)
            starts.side_effect = processes
            mock(coop, 'story_window', side_effect=lambda state, reveal=False:
                 not reveal and (state.parent.name == 'j1' or starts.call_count == 3))
            expected_placements = 3
        for process in processes:
            process.poll.side_effect = lambda: 0 if place.call_count == expected_placements else None
        output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        assert coop.run_session(base, base, game, game, "auto", split, "auto", party=party) == 0
        if party and not virtual:
            assert graphics_call.call_args.args[1]=="system"
            assert monitor_call.call_args.args==("DP-7",)
        expected_windows = classes + classes[1:] if story else classes
        assert [call.args[0] for call in windows.call_args_list] == expected_windows
        assert [call.args[-1] for call in starts.call_args_list] == expected_windows
        if not story:
            assert window_actions[-1] == ("focus", "811" if wayland and not shared else "810")
        assert all(call.kwargs["shared_keyboard_mouse"] is shared and call.kwargs["virtual_input"] is virtual
                   for call in starts.call_args_list)
        if party and not virtual:
            assert all(d.category == coop.GAMEPADS for call in starts.call_args_list for d in call.args[4])
        if virtual:
            assert watcher.call_args.kwargs['restore_keyboard']
            watcher.return_value.start.assert_called_once()
            watcher.return_value.close.assert_called_once()
            assert starts.call_args_list[1].args[4]==[keyboard,mouse]
        if most_wanted:
            prepare_mw.assert_called_once_with(base, 'lan')
            network.assert_called_once_with(2)
            network.return_value.start.assert_called_once()
            race_routing.assert_not_called()  # MW uses its ASI even without kernel NAT.
            mw_lan.return_value.start.assert_called_once()
            mw_lan.return_value.close.assert_called_once()
        if bo2:
            assert ready.call_count == 2
            choose_bo2.assert_called_once_with(profile['bo2'], 2)
            prepare_plutonium.assert_called_once_with(base, executable)
            assert all(call.kwargs['bo2_settings']['mode'] == mode for call in starts.call_args_list)
            assert 'attente de l’initialisation de J1' in output.getvalue()
            if custom_lobby:
                observer.assert_called_once()
                assert [player.name for player in observer.call_args.args[0]] == ['j1']
                assert observer.call_args.args[2] == 'plutonium-zm'
                assert observer.call_args.kwargs == {'open_custom_lobby': True, 'terminals': {}}
                assert all(call.kwargs['join_terminal'] is None for call in starts.call_args_list)
                observer.return_value.start.assert_called_once()
            else:
                observer.assert_not_called()
        if story:
            network.assert_called_once_with(2, shared=True)
            assert all(call.kwargs['story_coop'] and call.kwargs['network_index'] == 0
                       for call in starts.call_args_list)
            assert all(call.kwargs['story_coop']['local_skin'] == skin for call in starts.call_args_list)
            prepare_skin.assert_called_once_with(game, base / 'dependencies/ocarina-story-coop/v1.0.5')
            assert boot_story.call_count == 1
            assert coop.stop_players.call_args_list[0].args[0] == [processes[1]]
            assert coop.stop_players.call_args_list[-1].args[0] == [processes[0], replacement]
            assert starts.call_args_list[1] == starts.call_args_list[2]
            assert window_actions[-2:] == [('focus', '811'), ('place', '811')]
            assert place.call_args_list[-1].args == ('811', second_position)
            stop_story.assert_called_once_with(server)
        assert place.call_args_list[1].args == ("811", second_position)
        assert "Joueurs : 2" in output.getvalue() and "Fenêtre J2 placée : 811" in output.getvalue()

# Solo remains available when one pad is detected or when selecting one player
# with several inputs connected. Saved multiplayer options must stay dormant.
for count, inputs, input_mode, keyboard_player, expected in (
    ('auto', [pad], 'auto', False, [pad]),
    ('1', [pad, another], 'auto', False, [pad]),
    ('1', [pad, keyboard, mouse], 'clavier-j2', True, [keyboard, mouse]),
):
    with tempfile.TemporaryDirectory() as temp, contextlib.ExitStack() as stack:
        base = Path(temp)
        game = base / 'Most Wanted 2005.wine'
        profile = defaults(game)
        profile.update(players=count, keyboard_player=keyboard_player)
        profile['nfsmw']['auto_lan'] = True
        save_profile(base, game, profile)
        stack.enter_context(patch.dict(os.environ, PARTYDECK_NFSMW_PRIVATE_LAN='1'))
        stack.enter_context(patch('partydeck_bottles.ROOT', base / 'bottles'))
        stack.enter_context(patch('partydeck_virtual_input.probe', return_value=False))
        prepare = stack.enter_context(patch('partydeck_nfsmw.prepare_multiplayer'))
        select_mw = stack.enter_context(patch('partydeck_couch.choose_nfsmw_mode'))
        network = stack.enter_context(patch('partydeck_private_lan.PrivateLAN'))
        routing = stack.enter_context(patch('partydeck_nfsu2.RaceRouting'))
        auto_lan = stack.enter_context(patch('partydeck_controls.MostWantedLAN'))
        for owner, name, value in (
            (coop, 'PARTY_SAVES', base / 'party-saves'),
            (coop.shutil, 'which', Mock(return_value='/path')),
            (coop, 'read_input_devices', Mock(return_value=inputs)),
            (coop, 'primary_monitor', Mock(return_value=(0, 0, 1920, 1080))),
            (coop, 'graphics_environment', Mock(return_value={})),
            (coop.subprocess, 'run', Mock(return_value=Mock(returncode=0))),
            (coop.signal, 'signal', Mock()),
            (coop, 'stop_players', Mock()),
            (coop, 'top_window', Mock(return_value='810')),
            (coop, 'focus_window', Mock()),
            (coop, 'reposition_windows', Mock()),
        ):
            stack.enter_context(patch.object(owner, name, value))
        place = stack.enter_context(patch.object(coop, 'place_window', return_value=True))
        process = Mock(pid=123, **{'poll.side_effect': lambda: 0 if place.called else None,
                                   'wait.return_value': 0})
        start = stack.enter_context(patch.object(coop, 'start_player', return_value=process))
        assert coop.run_session(base, base, game, game, count, 'horizontal', input_mode, party=True) == 0
        prepare.assert_not_called()
        select_mw.assert_not_called()
        network.assert_not_called()
        routing.assert_not_called()
        auto_lan.assert_not_called()
        start.assert_called_once()
        assert start.call_args.args[1].name == 'j1'
        assert start.call_args.args[4:6] == (expected, (0, 0, 1920, 1080))
        assert start.call_args.kwargs['player_count'] == 1
        assert start.call_args.kwargs['network'] is None
        assert start.call_args.kwargs['saves'].name == 'j1'
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    def gpu(name,vendor,driver):
        path=root/name;path.mkdir()
        (path/'class').write_text('0x030200')
        (path/'vendor').write_text(vendor)
        (path/'driver').symlink_to(root/'drivers'/driver)
        return path
    intel=gpu('intel','0x8086','i915')
    assert not coop.hybrid_nvidia(root)
    nvidia=gpu('nvidia','0x10de','nvidia')
    assert coop.hybrid_nvidia(root)
    with patch.object(coop,'hybrid_nvidia',return_value=True):
        env=coop.graphics_environment({'__GLX_VENDOR_LIBRARY_NAME':'nvidia'})
        assert env['VK_LOADER_DRIVERS_SELECT']=='*nvidia*'
        for key,value in (('DRI_PRIME','0'),('VK_DRIVER_FILES','custom.json'),
                          ('__NV_PRIME_RENDER_OFFLOAD','0'),('MESA_VK_DEVICE_SELECT','8086:1234')):
            assert coop.graphics_environment({key:value}, 'system') == {}
            assert coop.graphics_environment({key:value}, 'auto') == env
        assert coop.graphics_environment({},'system')=={}
        assert coop.graphics_environment({'DRI_PRIME':'0'},'nvidia')==env
        with patch.dict(os.environ,env,clear=True),patch.object(coop,'player_paths',return_value=[]),patch.object(coop,'UMU_HOME',root/'absent'):
            arguments=coop.sandbox_arguments(root/'j1',[])
            assert arguments[arguments.index('__VK_LAYER_NV_optimus')+1]=='NVIDIA_only'
    (nvidia/'driver').unlink();(nvidia/'driver').symlink_to(root/'drivers/nouveau')
    assert not coop.hybrid_nvidia(root)
    (nvidia/'driver').unlink();(nvidia/'driver').symlink_to(root/'drivers/nvidia')
    (intel/'vendor').write_text('0x1002')
    assert coop.hybrid_nvidia(root)  # AMD + NVIDIA also uses the guarded path.
    for file in intel.iterdir():file.unlink()
    intel.rmdir()
    assert not coop.hybrid_nvidia(root)  # Single NVIDIA keeps system selection.
with patch.object(coop.subprocess,'run') as run:
    coop.focus_window('810')
    assert [call.args[0] for call in run.call_args_list] == [
        ['xdotool','windowmap','810'], ['xdotool','windowactivate','810'],
        ['xdotool','windowraise','810','windowfocus','810']]
with patch.object(coop.subprocess,'run') as run:
    run.side_effect = [None, OSError('activation unavailable'), None]
    coop.focus_window('810')
    assert run.call_count == 3  # Xorg fallback survives WM activation failure.
print("Attribution auto, classes J1/J2, placement, GPU hybride, focus et entrée standard détachée vérifiés.")

# Match the XWayland mode to the Celeste viewport in 32:9 and 8:9 sessions.
with patch.object(coop.subprocess, 'Popen') as popen:
    coop.start_player(base, base/'j2', game, game, [], (0, 540, 1920, 540), 'celeste-j2',
                      celestenet=True, celeste_options={'language': 'french'})
    args = popen.call_args.args[0]
    for option, size in (('-w', '1920'), ('-h', '540'), ('-W', '1920'), ('-H', '540')):
        assert args[args.index(option) + 1] == size
    assert popen.call_args.kwargs['env']['PARTYDECK_CELESTE_OPTIONS'] == '{"language": "french"}'
    coop.start_player(base, base/'j2', game, game, [], (960, 0, 960, 1080), 'celeste-j2', celestenet=True)
    args = popen.call_args.args[0]
    assert args[args.index('-w') + 1] == '960' and args[args.index('-h') + 1] == '1080'
    for players in (3, 4):
        assert all(box[2:] == (960, 540) for box in coop.layout((0, 0, 1920, 1080), players, 'vertical'))
    coop.start_player(base, base/'j2', game, game, [], (960, 0, 960, 540), 'celeste-j2', celestenet=True)
    assert '-w' not in popen.call_args.args[0]
    coop.start_player(base, base/'j1', game, game, [], (0, 0, 1920, 1080), 'celeste-j1',
                      celeste_options={'language': 'french'})
    assert '-w' not in popen.call_args.args[0]

# Apply the cursor fix to every game and keep it out of the Wine environment.
with (tempfile.TemporaryDirectory() as temp,
      patch.object(coop, 'sandbox_arguments', return_value=[]),
      patch.object(coop, 'start_compositor', return_value=Mock()) as compositor,
      patch.object(coop, 'gamescope_cursor_environment',
                   side_effect=lambda app, env: env | {'LD_PRELOAD': '/fix.so'}) as cursor_env,
      patch.object(coop.subprocess, 'Popen') as popen,
      patch('partydeck_profiles.profile_path', return_value=path),
      patch('partydeck_profiles.read_profile') as read_profile,
      patch.dict(os.environ, LD_PRELOAD='original.so')):
    cursor_base = Path(temp)
    cursor_game = cursor_base / 'Most Wanted.wine'
    for adapter in ('nfsmw-lan', 'standard'):
        read_profile.return_value = {'adapter': adapter}
        cursor_env.reset_mock()
        with patch.object(coop, 'UMU_HOME', cursor_base):
            coop.start_player(cursor_base, cursor_base/'j2', cursor_game, cursor_game,
                              [], (0, 0, 1920, 540), 'mw-j2', saves=cursor_base/'saves',
                              exit_state=cursor_base/'j2'/'exit.json')
        cursor_env.assert_called_once()
        command, env, *_ = compositor.call_args.args
        if adapter == 'nfsmw-lan':
            assert command[command.index('-w') + 1] == env['PARTYDECK_PLAYER_WIDTH'] == '1920'
            assert command[command.index('-h') + 1] == env['PARTYDECK_PLAYER_HEIGHT'] == '540'
        assert env['LD_PRELOAD'] == '/fix.so'
        assert 'unset LD_LIBRARY_PATH LD_PRELOAD' in command[command.index('-c') + 1]
        assert 'LD_PRELOAD' not in popen.call_args.kwargs['env']
    read_profile.return_value = {'adapter': 'nfsmw-lan'}
    for split, monitor, size in (
            ('vertical', (1920, 1080), (960, 1080)), ('horizontal', (1920, 1080), (1920, 540)),
            ('vertical', (3440, 1440), (1720, 1440)), ('horizontal', (1280, 720), (1280, 360))):
        for index, box in enumerate(coop.layout((0, 0, *monitor), 2, split), 1):
            player = cursor_base / f'j{index}'
            assert box[2:] == size
            help_text = '--force-windows-fullscreen' if index == 1 else ''
            with patch.object(Path, 'read_text', return_value=help_text):
                coop.start_player(cursor_base, player, cursor_game, cursor_game, [], box, f'mw-j{index}',
                                  saves=cursor_base / 'saves', exit_state=player / f'{split}-{monitor[0]}.json',
                                  player_count=2, split=split)
            command, env, *_ = compositor.call_args.args
            for flag, value in zip(('-w', '-h', '-W', '-H'), size * 2):
                assert command[command.index(flag)+1] == str(value)
            assert env['PARTYDECK_PLAYER_WIDTH'] == str(size[0])
            assert env['PARTYDECK_PLAYER_HEIGHT'] == str(size[1])
            assert command[command.index('-S')+1] == 'fit'
            assert ('--force-windows-fullscreen' in command) == bool(help_text)
    with patch.object(Path, 'read_text', return_value='--force-windows-fullscreen'):
        coop.start_player(cursor_base, player, cursor_game, cursor_game, [], (0, 0, 1920, 1080), 'mw-full',
                          saves=cursor_base / 'saves', exit_state=player / 'fullscreen.json', player_count=2, screen_count=1)
    command = compositor.call_args.args[0]
    assert '--force-windows-fullscreen' not in command and '-S' not in command

# NFSU2 guests see J1 first and share only this session's read-only host status.
with (patch.object(coop.subprocess, 'Popen') as popen,
      patch.object(coop, 'sandbox_arguments', side_effect=lambda *a, **k: []),
      patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
      patch('partydeck_profiles.read_profile', return_value={'adapter': 'nfsu2-lan'})):
    network = Mock(count=4)
    network.address.side_effect = lambda index: f'192.0.2.{index + 1}'
    network.child_prefix.return_value = []
    marker_dir = base / 'session-status'
    for index in range(4):
        player = base / f'j{index + 1}'
        coop.start_player(base, player, game, game, [], (0, 0, 960, 540), player.name,
                          saves=base/'saves', network=network, network_index=index,
                          player_count=4, nfsu2_ready=marker_dir)
        command = popen.call_args.args[0]
        peers = command[command.index(coop.NFSU2_LOBBY_PEERS) + 1].split(',')
        assert peers == [network.address(n) for n in range(4) if n != index]
        if index:
            pos = command.index(str(coop.NFSU2_HOST_STATUS))
            assert command[pos-2:pos] == ['--ro-bind', str(marker_dir)]
        else:
            assert str(coop.NFSU2_HOST_STATUS) not in command

# NFSU2 only. The first PC has one fullscreen player, the other has
# two local displays in the same LAN session. Respect explicit DXVK choices.
with (patch.object(coop.subprocess, 'Popen') as popen,
      patch.object(coop, 'sandbox_arguments', return_value=[]),
      patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
      patch('partydeck_profiles.read_profile') as read_profile,
      patch.dict(os.environ, {'DXVK_CONFIG': 'dxvk.hud = fps'})):
    for adapter in ('nfsu2-lan', 'nfsmw-lan'):
        read_profile.return_value = {'adapter': adapter}
        for player, count, split, size in (
                ('j1', 1, None, (1920, 1080)), ('j2', 2, 'horizontal', (1920, 540)),
                ('j3', 2, 'vertical', (960, 1080)), ('j3', 4, 'horizontal', (960, 540))):
            coop.start_player(base, base/player, game, game, [], (0, 0, *size), player,
                              saves=base/'saves', player_count=max(count, 3), screen_count=count, split=split)
            args = popen.call_args.args[0]
            enabled = adapter == 'nfsu2-lan' and count == 2
            for key in ('--nested-refresh', '--nested-unfocused-refresh'):
                assert (key in args) == enabled
                if enabled:
                    assert args.index(key) < args.index('--') and args[args.index(key)+1] == '60'
            assert ('DXVK_CONFIG' in args) == enabled
            if enabled:
                assert args[args.index('DXVK_CONFIG')+1] == 'dxvk.hud = fps;d3d9.presentInterval = 0'
    read_profile.return_value = {'adapter': 'nfsu2-lan'}
    os.environ['DXVK_CONFIG'] = 'dxvk.hud = fps; d3d9.presentInterval = 1'
    coop.start_player(base, base/'j2', game, game, [], (0, 0, 1920, 540), 'j2',
                      saves=base/'saves', player_count=2, screen_count=2, split='horizontal')
    assert 'DXVK_CONFIG' not in popen.call_args.args[0]
    assert popen.call_args.kwargs['env']['DXVK_CONFIG'] == os.environ['DXVK_CONFIG']

# Narrow vertical and small grid tiles fit a 720p desktop without cropping the D2R interface.
d2r_profile = {'adapter': 'd2rloader'}
with (patch.object(coop.subprocess, 'Popen') as popen,
      patch.object(coop, 'sandbox_arguments', return_value=[]),
      patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
      patch('partydeck_profiles.read_profile', return_value=d2r_profile),
      patch.dict(os.environ)):
    os.environ.pop('gamescope_cursor_composite', None)
    fit_cases = (
        (2, 'vertical', (1920, 1080)), (2, 'vertical', (2560, 1440)),
        (3, 'horizontal', (1920, 1080)), (4, 'horizontal', (1920, 1080)),
        (4, 'horizontal', (2560, 1080)),
    )
    for players, split, monitor in fit_cases:
        for index, box in enumerate(coop.layout((0, 0, *monitor), players, split), 1):
            player = f'j{index}'
            coop.start_player(base, base/player, game, game, [], box, f'd2r-{player}',
                              saves=base/'saves', player_count=players, split=split)
            args = popen.call_args.args[0]
            assert popen.call_args.kwargs['env']['gamescope_cursor_composite'] == '2'
            for option, value in (('-w', '1280'), ('-h', '720'), ('-S', 'fit'),
                                  ('-W', str(box[2])), ('-H', str(box[3]))):
                assert args.count(option) == 1
                assert args[args.index(option) + 1] == value
    native_cases = (
        (1, 'horizontal', (0, 0, 1920, 1080)), (2, 'horizontal', (0, 540, 1920, 540)),
        (2, 'vertical', (0, 0, 1920, 1080)), (4, 'horizontal', (0, 0, 1280, 720)),
    )
    for players, split, box in native_cases:
        coop.start_player(base, base/'j2', game, game, [], box, 'd2r-j2',
                          saves=base/'saves', player_count=players, split=split)
        assert all(option not in popen.call_args.args[0] for option in ('-w', '-h', '-S'))
    for players, split in ((1, 'horizontal'), (2, 'horizontal'), (2, 'vertical'), (4, 'horizontal')):
        coop.start_player(base, base/'j1', game, game, [], (0, 0, 960, 540), 'd2r-j1',
                          saves=base/'saves', player_count=players, split=split)
        env = popen.call_args.kwargs['env']
        assert env['PARTYDECK_SESSION_PLAYERS'] == str(players)
        assert env['gamescope_cursor_composite'] == '2'
        assert ('PARTYDECK_D2R_HORIZONTAL' in env) == (players == 2 and split == 'horizontal')
    network = Mock()
    network.child_prefix.return_value = []
    network.address.return_value = '192.168.247.11'
    d2r_profile['d2rloader'] = {'fine_zoom': 4}
    for player, box in zip(('j1', 'j2'), coop.layout((0, 0, 1920, 1080), 2, 'horizontal')):
        coop.start_player(base, base/player, game, game, [], box, f'd2r-{player}',
                          saves=base/'saves', player_count=2, network=network, d2r=True, d2r_ultrawide=True)
        args = popen.call_args.args[0]
        for option, value in (('-w', '2560'), ('-h', '720'), ('-S', 'fit'), ('-W', '1920'), ('-H', '540')):
            assert args[args.index(option) + 1] == value
        env = popen.call_args.kwargs['env']
        assert env['gamescope_cursor_composite'] == '2'
        assert env['PARTYDECK_D2R_ULTRAWIDE'] == '1'
        assert env['PARTYDECK_D2R_ZOOM'] == '4'
    assert 'gamescope_cursor_composite' not in os.environ

# A mode change must not make Gamescope resize Fable's new window a second time.
fable_settings = coop.fable3.DEFAULTS.copy()
with (patch.object(coop.subprocess, 'Popen') as popen,
      patch.object(coop, 'sandbox_arguments', return_value=[]),
      patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
      patch('partydeck_profiles.read_profile', return_value={
          'adapter': coop.fable3.ADAPTER, coop.fable3.ADAPTER: fable_settings}),
      patch.dict(os.environ, {'DXVK_CONFIG': 'dxvk.hud = fps'})):
    for split, screen_count, box, fov, text_scale in (
        ('vertical', 2, (0, 0, 960, 1080), 80, 125),
        ('horizontal', 2, (0, 540, 1920, 540), 50, 125),
        ('horizontal', 1, (1920, 0, 1920, 1080), 0, 100),
        ('vertical', 1, (0, 0, 1920, 1080), 0, 100),
    ):
        fable_settings['skip_intro'] = screen_count == 2
        for slot in ('j1', 'j2'):
            coop.start_player(base, base/slot, game, game, [], box, slot,
                              saves=base/'saves', player_count=2, screen_count=screen_count, split=split)
            args = popen.call_args.args[0]
            assert args[args.index('-w') + 1] == str(box[2])
            assert args[args.index('-h') + 1] == str(box[3])
            assert args[args.index(coop.fable3.SKIP_INTRO) + 1] == str(int(fable_settings['skip_intro']))
            assert args[args.index(coop.fable3.SPLIT_WINDOW) + 1] == str(int(screen_count == 2))
            assert args[args.index('PARTYDECK_FABLE3_FOV') + 1] == str(fov)
            assert args[args.index('PARTYDECK_FABLE3_TEXT_SCALE') + 1] == str(text_scale)
            assert args[args.index(coop.fable3.LANGUAGE) + 1] == 'auto'
            assert '--force-windows-fullscreen' not in args
            assert ('-S' in args) == (screen_count == 2)
            if '-S' in args:
                assert args[args.index('-S') + 1] == 'fit'
            if screen_count == 2 and split == 'horizontal':
                config = args[args.index('DXVK_CONFIG') + 1]
                assert config == f'dxvk.hud = fps;d3d9.forceAspectRatio = {box[2]}:{box[3]}'
            else:
                assert 'DXVK_CONFIG' not in args

    network = Mock()
    network.address.side_effect = lambda index: ('host-net-a', 'host-net-b')[index]
    network.child_prefix.return_value = []
    for host in (1, 2):
        for automatic in (False, True):
            fable_settings.update(host_player=host, auto_join=automatic, music_j1_only=True,
                                  language='fr-fr', fov=0, text_scale=100)
            for index in (0, 1):
                slot = f'j{index + 1}'
                coop.start_player(base, base/slot, game, game, [], (0, 0, 960, 1080), slot,
                                  saves=base/'saves', player_count=2, screen_count=2, split='vertical',
                                  network=network, network_index=index, audio_state=base/'audio-state')
                args = popen.call_args.args[0]
                assert args[args.index(coop.fable3.PEER) + 1] == network.address(1-index)
                assert args[args.index(coop.fable3.LANGUAGE) + 1] == 'fr-fr'
                assert args[args.index('PARTYDECK_FABLE3_FOV') + 1] == '0'
                assert args[args.index('PARTYDECK_FABLE3_TEXT_SCALE') + 1] == '100'
                assert args[args.index('PARTYDECK_FABLE3_PORTRAIT_MENU_SCALE') + 1] == '120'
                is_host = index + 1 == host
                assert args[args.index(coop.fable3.MOVIE_ROLE) + 1] == ('j1' if is_host else 'j2')
                for name in ('movie', 'guild'):
                    state = args.index(str(base/'audio-state'/name))
                    assert args[state-1] == ('--bind' if is_host else '--ro-bind')
                    assert args[state+1] == str(base/slot/f'fable3-{name}.state')
                assert (coop.fable3.MUTE_MUSIC in args) == (index == 1)
                assert (coop.fable3.NEARBY_VOICE in args) == (not is_host)
                assert (coop.fable3.AUTOJOIN in args) == automatic
                if automatic:
                    assert args[args.index(coop.fable3.AUTOJOIN) + 1] == ('j1' if index+1 == host else 'j2')

# T6 requires a larger desktop mode even when rendering at the native slot size.
settings = dict(mode='plutonium-mp', horizontal_render='native', automatic_join=True, open_custom_lobby=False)
with (patch.object(coop.subprocess, 'Popen') as popen,
      patch.object(coop, 'sandbox_arguments', return_value=[]),
      patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
      patch('partydeck_profiles.read_profile', return_value={'adapter': 'black-ops-2', 'bo2': settings})):
    coop.start_player(base, base/'j2', game, game, [], (0, 540, 1920, 540),
                      'bo2-j2', saves=base/'saves', player_count=2, split='horizontal')
    args = popen.call_args.args[0]
    for option, size in (('-w', '2560'), ('-h', '720'), ('-W', '1920'), ('-H', '540')):
        assert args[args.index(option) + 1] == size
    assert popen.call_args.kwargs['env']['PARTYDECK_BO2_RESOLUTION'] == '1920x540'
    assert popen.call_args.kwargs['env']['PARTYDECK_BO2_DESKTOP_MODE'] == '2560x720'

    settings['horizontal_render'] = '720p'
    coop.start_player(base, base/'j2', game, game, [], (0, 540, 1920, 540),
                      'bo2-j2', saves=base/'saves', player_count=2, split='horizontal')
    assert popen.call_args.kwargs['env']['PARTYDECK_BO2_RESOLUTION'] == '2560x720'
    assert popen.call_args.kwargs['env']['PARTYDECK_BO2_DESKTOP_MODE'] == '2560x720'

    settings['horizontal_render'] = 'standard'
    coop.start_player(base, base/'j2', game, game, [], (0, 540, 1920, 540),
                      'bo2-j2', saves=base/'saves', player_count=2, split='horizontal')
    assert popen.call_args.kwargs['env']['PARTYDECK_BO2_RESOLUTION'] == '1280x720'
    settings['horizontal_render'] = 'native'
    for mode in ('plutonium-mp', 'plutonium-zm'):
        settings['mode'] = mode
        for native, w, h in ((True, '960', '1080'), (False, '960', '1080')):
            settings.update(vertical_native=native, vertical_fov=105, horizontal_fov=75)
            coop.start_player(base, base/'j2', game, game, [], (960, 0, 960, 1080),
                              'bo2-j2', saves=base/'saves', player_count=2, split='vertical')
            args = popen.call_args.args[0]
            for option, size in (('-w', w), ('-h', h), ('-W', '960'), ('-H', '1080')):
                assert args[args.index(option) + 1] == size
            env = popen.call_args.kwargs['env']
            assert env['PARTYDECK_BO2_FOV'] == '105'
            assert env['PARTYDECK_BO2_RESOLUTION'] == env['PARTYDECK_BO2_DESKTOP_MODE'] == f'{w}x{h}'

    from partydeck_bo2 import PUBLISH_DISPLAY, SESSION_MODE
    settings.update(automatic_join=False, open_custom_lobby=True)
    session_settings = settings | {'mode': 'plutonium-zm'}
    network = Mock()
    network.child_prefix.return_value = []
    network.address.return_value = '127.0.0.1'
    for player, publish in (('j1', True), ('j2', False)):
        coop.start_player(base, base/player, game, game, [], (0, 0, 1920, 540),
                          f'bo2-{player}', saves=base/'saves', player_count=2, split='horizontal', network=network,
                          bo2_settings=session_settings)
        environment = popen.call_args.kwargs['env']
        assert environment['PARTYDECK_BO2_FOV'] == '75'
        assert environment[SESSION_MODE] == 'plutonium-zm'
        assert (environment.get(PUBLISH_DISPLAY) == '1') is publish

from partydeck_bo2 import BO1, T5_FOV_OVERRIDE, defaults as black_ops_defaults
settings = black_ops_defaults(adapter=BO1) | {'mode': 't5sp', 'open_custom_lobby': True}
with (patch.object(coop.subprocess, 'Popen') as popen,
      patch.object(coop, 'sandbox_arguments', return_value=[]),
      patch('partydeck_profiles.profile_path', return_value=Path(__file__)),
      patch('partydeck_profiles.read_profile', return_value={'adapter': BO1, 'bo1': settings})):
    for native, resolution in ((False, '1280x720'), (True, '960x1080')):
        settings['vertical_native'] = native
        coop.start_player(base, base/'j1', game, game, [], (0, 0, 960, 1080), 'bo1-j1',
                          saves=base/'saves', player_count=2, split='vertical', network=network)
        env = popen.call_args.kwargs['env']
        assert env['PARTYDECK_BO2_RESOLUTION'] == resolution and env[SESSION_MODE] == 't5sp'
        assert env[PUBLISH_DISPLAY] == '1'
    for split, count, horizontal_fov, vertical_fov, expected in (
            ('vertical', 2, 85, 100, '100'), ('vertical', 2, 85, 0, None),
            ('horizontal', 2, 85, 100, '85'), ('horizontal', 2, 0, 100, None),
            ('horizontal', 1, 85, 100, None), ('horizontal', 4, 85, 100, None)):
        settings.update(horizontal_fov=horizontal_fov, vertical_fov=vertical_fov)
        for player in ('j1', 'j2'):
            with patch.dict(coop.os.environ, {T5_FOV_OVERRIDE: '95'}):
                coop.start_player(base, base/player, game, game, [], (0, 0, 960, 1080), f'bo1-{player}',
                                  saves=base/'saves', player_count=count, split=split, network=network)
            assert popen.call_args.kwargs['env'].get(T5_FOV_OVERRIDE) == expected
    settings['automatic_join'] = False
    coop.start_player(base, base/'j1', game, game, [], (0, 0, 1920, 540), 'bo1-j1',
                      saves=base/'saves', player_count=2, split='horizontal', network=network)
    assert popen.call_args.kwargs['env'][PUBLISH_DISPLAY] == '1'
    settings.update(mode='t5mp', open_custom_lobby=False, automatic_join=False, allies_bots=2)
    for player in ('j1', 'j2'):
        coop.start_player(base, base/player, game, game, [], (0, 0, 1920, 540), f'bo1-{player}',
                          saves=base/'saves', player_count=2, split='horizontal')
        env = popen.call_args.kwargs['env']
        assert PUBLISH_DISPLAY not in env

# A requested Fable exit is sent only to a running player's private X server.
with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    states = [folder / f'j{index}.json' for index in range(1, 4)]
    for state, screen in zip(states, (':0', ':3', ':4')):
        state.with_suffix('.display').write_text('{"DISPLAY":"' + screen + '"}')
    processes = [Mock(), Mock(), Mock()]
    processes[0].poll.return_value = None
    processes[1].poll.side_effect = [None, 0]
    processes[2].poll.return_value = 0
    with patch.dict(os.environ, DISPLAY=':0'), patch.object(coop.subprocess, 'run') as close:
        close.return_value.returncode = 0
        coop.close_fable_players(processes, states)
        close.assert_called_once()
        assert close.call_args.kwargs['env']['DISPLAY'] == ':3'
        assert close.call_args.args[0][-1] == '_close-fable-window'

with patch.object(coop.subprocess, 'run') as search, patch.object(coop, 'x11_client_library') as library:
    search.return_value.returncode = 0
    search.return_value.stdout = '42\n'
    lib = library.return_value
    lib.XOpenDisplay.return_value = 1
    lib.XInternAtom.side_effect = [23, 24]
    def receive(display, window, propagate, mask, event):
        message = event._obj.message
        assert window == message.window == 42 and message.type == 33 and message.format == 32
        assert message.message_type == 23 and message.data[0] == 24 and mask == 0
        return 1
    lib.XSendEvent.side_effect = receive
    assert coop.close_fable_window() == 0
    lib.XCloseDisplay.assert_called_once_with(1)
    search.return_value.stdout = '42\n43\n'
    assert coop.close_fable_window() == 1
    lib.XSendEvent.assert_called_once()

# BOIII: one private native game on the first display, up to four gamepads.
pads = [coop.Device(Path(f'/dev/input/event{i}'), coop.GAMEPADS, '', Path(f'/sys/pad{i}'))
        for i in range(5)]
for count, available, expected in (('2', 5, 2), ('3', 5, 3), ('4', 5, 4), ('auto', 5, 4), ('auto', 2, 2)):
    with tempfile.TemporaryDirectory() as temp, contextlib.ExitStack() as stack:
        base = Path(temp)
        game = base / 'Black Ops III.wine'
        profile = defaults(game)
        profile.update(players=count, keyboard_player=True, input='clavier-j1')
        profile['bo3']['source'] = 'game' if count == '3' else 'github'
        save_profile(base, game, profile)
        def replace(target, **kw):
            return stack.enter_context(patch(target, **kw))
        replace('partydeck_bottles.ROOT', new=base/'bottles')
        replace('partydeck_virtual_input.probe', return_value=False)
        network = replace('partydeck_private_lan.PrivateLAN')
        packages = replace('partydeck_bo3.provision')
        stack.enter_context(patch.dict(os.environ, PARTYDECK_PRIVATE_LAN='0'))
        stack.enter_context(patch.multiple(coop, PARTY_SAVES=base/'saves',
            read_input_devices=Mock(return_value=[keyboard, mouse, *pads[:available]]),
            primary_monitor=Mock(return_value=(0, 0, 1920, 1080)),
            graphics_environment=Mock(return_value={}), stop_players=Mock(),
            top_window=Mock(return_value='810'), focus_window=Mock(), reposition_windows=Mock()))
        replace('shutil.which', return_value='/path')
        replace('subprocess.run', return_value=Mock(returncode=0))
        replace('signal.signal')
        place = stack.enter_context(patch.object(coop, 'place_window', return_value=True))
        process = Mock(pid=123, **{'poll.side_effect': lambda: 0 if place.called else None,
                                   'wait.return_value': 0})
        start = stack.enter_context(patch.object(coop, 'start_player', return_value=process))
        assert coop.run_session(base, base, game, game, count, 'vertical', 'clavier-j1', party=True) == 0
        packages.assert_called_once_with(base)
        network.assert_not_called()
        start.assert_called_once()
        assert start.call_args.args[4:6] == (pads[:expected], (0, 0, 1920, 1080))
        assert start.call_args.kwargs['player_count'] == 1
        assert start.call_args.kwargs['saves'].name == 'j1'
        assert not (start.call_args.args[1].parent / 'j2').exists()
        report = (base/'logs/bo3-last.txt').read_text()
        assert f'[PartyDeck] detected={available} selected={expected}' in report
        assert '+ event1 ' in report
        if available > 4:
            assert '- event4 ' in report
        if count == '2':
            coop.read_input_devices.return_value = [keyboard, mouse, pads[0]]
            try:
                coop.run_session(base, base, game, game, count, 'vertical', 'auto', party=True)
            except ValueError:
                assert '[PartyDeck] detected=1 selected=0' in (base/'logs/bo3-last.txt').read_text()
            else:
                raise AssertionError('BO3 started with one pad despite two requested')
            start.assert_called_once()
print('BO3: one view, controller-only selection, shared screen and no LAN verified.')
