"""Opt-in diagnostics shared by the Dying Light launcher and its helpers."""
import os


def diagnostics_enabled():
    return os.environ.get('PARTYDECK_DYING_DEBUG') == '1'


def debug(message):
    if diagnostics_enabled():
        print(message, flush=True)
