"""Assign non-adjacent players to different displays, including after hotplug."""
import importlib.util
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
import partydeck_display as display

spec = importlib.util.spec_from_file_location('coop', scripts / 'partydeck-batocera-coop.py')
coop = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = coop
spec.loader.exec_module(coop)

left = display.Output('A', (-800, 0, 800, 600))
right = display.Output('B', (0, 0, 1200, 900))
with tempfile.TemporaryDirectory() as directory:
    display.save_settings(directory, dict(output='B', output_j2='A', output_j4='A'))
    saved = display.settings(directory)
with patch.object(display, 'discover_outputs', return_value=[left, right]):
    assert coop.session_layout(saved, 4, 'vertical') == (
        [(0, 0, 600, 900), (-800, 0, 400, 600), (600, 0, 600, 900), (-400, 0, 400, 600)],
        [2, 2, 2, 2])
    assert coop.session_layout(saved, 2, 'horizontal') == ([right.rectangle, left.rectangle], [1, 1])
with patch.object(display, 'discover_outputs', return_value=[right]):
    assert coop.session_layout(saved, 2, 'horizontal') == (
        [(0, 0, 1200, 450), (0, 450, 1200, 450)], [2, 2])
with patch.object(display, 'discover_outputs', return_value=[left, right]):
    assert coop.session_layout(saved, 2, 'horizontal') == ([right.rectangle, left.rectangle], [1, 1])
