"""Reopen the real LAN screens with an SDL virtual controller, without a display or ROM."""
import ctypes
import os
from pathlib import Path
import sys

os.environ.update(DISPLAY=':0', SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
                  SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS='1')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pygame as pg
from pygame._sdl2 import controller
import partydeck_lan as lan

# Resolve the SDL used by this pygame build, including when installed from a wheel.
sdl = ctypes.CDLL(pg.base.__file__)
if not hasattr(sdl, 'SDL_JoystickAttachVirtual'):
    print('Skipping virtual gamepad test: SDL2 virtual joysticks unavailable.')
    sys.exit(0)
sdl.SDL_JoystickOpen.restype = ctypes.c_void_p
sdl.SDL_JoystickClose.argtypes = [ctypes.c_void_p]
sdl.SDL_JoystickClose.restype = None
sdl.SDL_JoystickSetVirtualButton.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint8]
sdl.SDL_JoystickUpdate.restype = None

profile = lan.DEFAULTS | dict(play_mode='lan', lan_role='host')
for cycle in range(12):
    pg.joystick.init()
    index = sdl.SDL_JoystickAttachVirtual(1, 6, 16, 1)
    assert index >= 0 and controller.get_init() is False
    with lan.waiting(profile, 'Test LAN', '1 + 2') as pump:
        pump()
        assert controller.is_controller(index)
        stick = sdl.SDL_JoystickOpen(index)
        assert stick
        try:
            for pressed in (1, 0):
                assert sdl.SDL_JoystickSetVirtualButton(stick, 0, pressed) == 0
                sdl.SDL_JoystickUpdate()
                assert ('ok' in pump()) == bool(pressed)
        finally:
            sdl.SDL_JoystickClose(stick)
    assert not controller.get_init() and not pg.joystick.get_init()
print('LAN: repeated controller startup, button presses and shutdown passed.')
