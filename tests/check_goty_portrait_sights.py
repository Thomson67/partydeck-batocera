"""Replay the scoped capture and the iron sight with the same world target."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from partydeck_autoconnect import GOTY_PORTRAIT_ADS_CALIBRATION
from partydeck_bl2_session import NET_CLIENT, NET_LISTEN_SERVER, PortraitHipAim

tile = (960, 1080)
viewport = (960, 853)
turn = math.tau / 65536
# In the capture the native axis was at y=653. The full 10.64° adjustment
# put the hit at y=410, while the centered round reticle was at y=540.
focal = (653 - 410) / math.tan(math.radians(10.64))


def deproject(point, origin, direction):
    assert point.X == 480
    return None, origin, SimpleNamespace(X=1, Y=0, Z=(426.5 - point.Y) / focal)


def weapon():
    return SimpleNamespace(ZoomState=0, DefinitionData=SimpleNamespace(SightPartDefinition=object()))


def sample(aim, controller):
    aim.sample(controller, lambda _: viewport)


with TemporaryDirectory() as tmp, patch.dict(sys.modules, {
        'unrealsdk': SimpleNamespace(make_struct=lambda name, **values: SimpleNamespace(**values))}):
    directory = Path(tmp)
    for player in ('j1', 'j2'):
        (directory / player).mkdir()
    config = dict(token='example', portrait_resolution=tile, portrait_ads_calibration=GOTY_PORTRAIT_ADS_CALIBRATION)
    guest = PortraitHipAim(directory / 'j1', dict(config, index=0))
    host = PortraitHipAim(directory / 'j2', dict(config, index=1))
    scope = weapon()
    pc = SimpleNamespace(
        Pawn=SimpleNamespace(Weapon=scope, IsFirstPerson=lambda: True), ViewTarget=None,
        WorldInfo=SimpleNamespace(NetMode=NET_CLIENT), PlayerReplicationInfo=SimpleNamespace(PlayerID=1),
        Rotation=SimpleNamespace(Pitch=-1000, Yaw=12, Roll=3),
        # Actor.SetRotation acknowledges no change to the controller.
        SetRotation=lambda rot: False, IsLocalPlayerController=lambda: True,
        GetFOVAngle=lambda: 100, IsZoomed=lambda: False,
        bBehindView=False, bCinematicMode=False, bUIPlaneFOV=False)
    remote = SimpleNamespace(WorldInfo=SimpleNamespace(NetMode=NET_LISTEN_SERVER),
                             PlayerReplicationInfo=pc.PlayerReplicationInfo, IsLocalPlayerController=lambda: False)
    hud = SimpleNamespace(PlayerOwner=pc, Canvas=SimpleNamespace(SizeX=960, SizeY=853, DeProject=deproject))
    sample(guest, pc)
    hip = guest.pitch_for(pc)
    target = pc.Rotation.Pitch + hip
    assert abs(math.degrees(hip * turn) - 10.64) < .02
    guest.round_optic = (scope, scope.DefinitionData.SightPartDefinition)
    def scope_frame(timestamp, state, fov, zoomed):
        scope.ZoomState = state
        pc.GetFOVAngle = lambda: fov
        pc.IsZoomed = lambda: zoomed
        with patch('time.monotonic', return_value=timestamp):
            sample(guest, pc)
        residual = host.pitch_for(remote, scoped=zoomed)
        assert pc.Rotation.Pitch + residual == target
        assert guest.pitch_for(pc) == residual
        return pc.Rotation.Pitch

    rest = target - hip
    # Replay the deployed estimate path before a Canvas projection is available.
    # This FOV reproduces the logged 2.33° estimate in the previous version.
    assert scope_frame(8., 2, 58.5, True) == rest
    scope_frame(8.21, 2, 58.5, True)
    residual = guest.pitch_for(pc)
    assert host.pitch_for(remote, scoped=True) == residual
    assert target == pc.Rotation.Pitch + residual
    old_slope = math.tan(math.radians(2.33))
    full_slope = math.tan(math.radians(10.64))
    fraction = (math.tan(residual * turn) - old_slope) / (full_slope - old_slope)
    assert abs(605 + (410 - 605) * fraction - 540) < 1

    pc.GetFOVAngle = lambda: 55
    # Both magnifications use the same reported FOV and share the hip target.
    for now, magnification in [(10., 1.), (11., 1.4)]:
        focal *= magnification
        with patch('time.monotonic', return_value=now):
            previous = pc.Rotation.Pitch
            guest.measure_scope(hud)
            assert scope_frame(now, 2, 55, True) == previous
        scope_frame(now + .21, 2, 55, True)
        residual = host.pitch_for(remote, scoped=True)
        assert abs(653 - focal * math.tan(residual * turn) - 540) < 2
        assert target == pc.Rotation.Pitch + residual
        assert residual == guest.pitch_for(pc)
    # Release from the measured pose. The first frame still has native zoom.
    held = pc.Rotation.Pitch
    assert scope_frame(12., 3, 55, True) == held
    assert rest < scope_frame(12.1, 0, 82, True) < held
    assert scope_frame(12.21, 0, 100, False) == rest

    # Replay the estimated scope too. Not all sights pass through ZoomingOut,
    # and IsZoomed can clear earlier or later than the weapon's ZoomState.
    duration = .24
    scope.DefinitionData.WeaponTypeDefinition = SimpleNamespace(ZoomTime=duration)
    for fps, exit_state in ((30, 3), (60, 0), (144, 3)):
        start = 13. + fps / 10
        frames = math.ceil(duration * fps)
        # Some weapons skip ZoomingIn; for others both FOV and the controller
        # flag change during the entry. The final aim in both paths is identical.
        rise = []
        for n in range(2 * frames + 2):
            t = min(1., n / (duration * fps))
            state = 1 if fps != 60 and t < 1 else 2
            rise.append(scope_frame(start + n / fps, state, 100 - 41.5 * t, t >= .4))
        held = rise[-1]
        assert rise[0] == rest < rise[frames // 2] < held
        assert rise == sorted(rise)
        assert max(b - a for a, b in zip(rise, rise[1:])) < (held - rest) * .25
        assert rise[-2] == held
        release = []
        for n in range(frames + 2):
            t = min(1., n / (duration * fps))
            state = exit_state if t < .6 else 0
            release.append(scope_frame(start + .7 + n / fps, state, 58.5 + 41.5 * t, t < .8))
        assert release == sorted(release, reverse=True)
        assert release[0] == held and release[-1] == rest < release[frames // 2] < held
        assert max(a - b for a, b in zip(release, release[1:])) < (held - rest) * .25

    # Reverse a release halfway through. Sample new input at the reversal and
    # track the evolving ADS FOV without restarting the transition each frame.
    assert scope_frame(32., 2, 58.5, True) == rest
    held = scope_frame(32.25, 2, 58.5, True)
    assert scope_frame(33., 3, 62, False) == held
    mid = scope_frame(33.12, 0, 81, True)
    pc.Rotation.Pitch += 17
    target += 17
    assert scope_frame(33.12, 1, 81, True) == mid + 17
    assert mid + 17 < scope_frame(33.24, 1, 70, True) < held + 17
    assert mid + 17 < scope_frame(33.37, 2, 58.5, True) <= held + 17
    assert scope_frame(33.62, 2, 58.5, True) == held + 17
    assert scope_frame(34., 0, 65, False) == held + 17
    assert scope_frame(34.25, 0, 100, False) == rest + 17
    assert pc.Rotation.Yaw == 12 and pc.Rotation.Roll == 3
    # Projection arriving halfway through entry, including a different target
    # in the very same frame. Both use the camera position already on screen.
    before = scope_frame(35., 1, 96, False)
    advancing = scope_frame(35.12, 2, 58.5, True)
    assert before < advancing < held + 17
    with patch('time.monotonic', return_value=35.12):
        guest.measure_scope(hud)
    assert scope_frame(35.12, 2, 58.5, True) == advancing
    projected = scope_frame(35.38, 2, 58.5, True)
    assert abs(653 - focal * math.tan(guest.pitch * turn) - 540) < 2
    assert advancing < projected
    assert scope_frame(36., 3, 70, False) == projected
    assert scope_frame(36.26, 0, 100, False) == rest + 17
    # A short tap must release the partially applied lift with no extra rise.
    scope_frame(37., 1, 96, False)
    partial = scope_frame(37.06, 1, 72, False)
    assert rest + 17 < partial < held + 17
    assert scope_frame(37.06, 3, 72, True) == partial
    assert rest + 17 < scope_frame(37.18, 3, 90, False) < partial
    assert scope_frame(37.31, 0, 100, False) == rest + 17
    iron = weapon()
    pc.Pawn.Weapon = iron
    duration = .24
    iron.DefinitionData.WeaponTypeDefinition = SimpleNamespace(ZoomTime=duration)

    def iron_frame(timestamp, state):
        iron.ZoomState = state
        pc.GetFOVAngle = lambda: 72 if state else 100
        with patch('time.monotonic', return_value=timestamp):
            sample(guest, pc)
        residual = host.pitch_for(remote, scoped=bool(state))
        assert residual == guest.pitch_for(pc)
        assert pc.Rotation.Pitch + residual == target
        return pc.Rotation.Pitch

    for fps in (30, 60, 144):
        start = 2. * fps
        rest = pc.Rotation.Pitch
        assert iron_frame(start, 1) == rest
        frames = math.ceil(duration * fps)
        rise = [rest] + [iron_frame(start + n / fps, 1 if n < frames / 2 else 2)
                         for n in range(1, frames + 1)]
        assert rise == sorted(rise) and rest < rise[frames // 2] < rise[-1]
        assert max(b - a for a, b in zip(rise, rise[1:])) < (rise[-1] - rest) * .25
        residual = guest.pitch_for(pc)
        assert residual < 0 and abs(642 + (477 - 642) * math.tan(residual * turn) / full_slope - 674) < 1

        # Begin releasing during ZoomingOut, then re-aim before reaching hip.
        leave = start + 1
        assert iron_frame(leave, 3) == rise[-1]
        mid = iron_frame(leave + duration / 2, 3)
        assert rest < mid < rise[-1]
        assert iron_frame(leave + duration / 2, 1) == mid
        assert iron_frame(leave + duration * 2, 2) == rise[-1]
        # Some weapons jump straight to NotZoomed. Preserve new look input
        # and the world target as the additive camera angle returns to zero.
        pc.Rotation.Pitch += 9
        target += 9
        assert iron_frame(leave + 1, 0) == rise[-1] + 9
        assert rest + 9 < iron_frame(leave + 1 + duration / 2, 0) < rise[-1] + 9
        assert iron_frame(leave + 1 + duration + .001, 0) == rest + 9
        assert host.pitch_for(remote) == hip
    final_pitch = rest + 9
    assert (pc.Rotation.Pitch, pc.Rotation.Yaw, pc.Rotation.Roll) == (final_pitch, 12, 3)
    # A full-height portrait viewport has no crop to compensate.
    with patch('time.monotonic', return_value=guest.next_sample + 1):
        iron.ZoomState = 2
        guest.sample(pc, lambda _: tile)
        assert host.pitch_for(remote, scoped=True) == 0 and pc.Rotation.Pitch == final_pitch
print('GOTY portrait round and iron sights verified.')
