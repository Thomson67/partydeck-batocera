"""Replay the scoped capture and the iron sight with the same world target."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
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
    config = dict(token='example', portrait_resolution=tile)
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
    scope.ZoomState = 2
    pc.GetFOVAngle = lambda: 55
    # Both magnifications use the same reported FOV and share the hip target.
    for now, magnification in [(10., 1.), (11., 1.4)]:
        focal *= magnification
        with patch('time.monotonic', return_value=now):
            guest.measure_scope(hud)
            sample(guest, pc)
        residual = host.pitch_for(remote, scoped=True)
        assert abs(653 - focal * math.tan(residual * turn) - 540) < 2
        assert target == pc.Rotation.Pitch + residual
        assert residual == guest.pitch_for(pc)
    iron = weapon()
    iron.ZoomState = 2
    pc.Pawn.Weapon = iron
    sample(guest, pc)
    assert host.pitch_for(remote, scoped=True) == 0
    assert pc.Rotation.Pitch == target
    pc.Rotation.Pitch += 27
    iron.ZoomState = 0
    pc.GetFOVAngle = lambda: 100
    sample(guest, pc)
    assert (pc.Rotation.Pitch, pc.Rotation.Yaw, pc.Rotation.Roll) == (-973, 12, 3)
    assert host.pitch_for(remote) == hip
print('GOTY portrait round and iron sights verified.')
