"""Volume mix persistence and precedence of J1-only music on all four players."""
import copy
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_anchor as anchor
from partydeck_profiles import defaults, read_profile, save_profile
from partydeck_story_coop import ADAPTER

mix = dict(Master=55, MainMusic=65, SubMusic=35, Fanfare=20, SFX=80)
with tempfile.TemporaryDirectory() as folder:
    base = Path(folder)
    rom = base / 'Ocarina of Time Story Co-op.wsquashfs'
    profile = defaults(rom)
    profile[ADAPTER]['graphics']['volumes'] = mix
    save_profile(base, rom, profile)
    graphics = read_profile(base, rom)[ADAPTER]['graphics']
    assert graphics['volumes'] == mix
    template = {'CVars': {'gSettings': {'Volume': dict(Master=40, SFX=90, OtherSetting=42)}}}
    for index in range(4):
        data = copy.deepcopy(template)
        anchor.apply_graphics(data, graphics, index)
        expected = dict(mix, OtherSetting=42)
        if index:
            expected.update(MainMusic=0, SubMusic=0, Fanfare=0)
        assert data['CVars']['gSettings']['Volume'] == expected
    graphics.update(music_j1_only=False, volumes=dict(Master=0, SFX=100))
    data = copy.deepcopy(template)
    anchor.apply_graphics(data, graphics, 3)
    assert data['CVars']['gSettings']['Volume'] == dict(Master=0, SFX=100, OtherSetting=42)

for invalid in (True, -1, 101, 0.5, '25'):
    try:
        anchor.validate_graphics(dict(anchor.graphics_defaults(), volumes={'Master': invalid}))
        raise AssertionError('Invalid JSON volume accepted')
    except ValueError:
        pass
print('Story Co-op: five persistent volume channels, J1-only music and JSON defaults verified.')
