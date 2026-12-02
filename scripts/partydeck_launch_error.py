"""Display a launch failure on the outer desktop after the session is cleaned up."""
import ctypes
import html
import os
import shutil
import subprocess
import sys
import textwrap

from partydeck_i18n import tr


def failure_message(status):
    return tr('Le lancement de la partie a échoué (code {p0}).', p0=status)


def show_launch_error(message, log=None):
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return
    title = tr('Windows Party · Lancement interrompu')
    if log:
        message += '\n\n' + tr('Journal du lancement · {p0}', p0=log)
    try:
        from partydeck_couch import launch_error_dialog
        if launch_error_dialog(title, message):
            return
    except (ImportError, OSError, RuntimeError, ValueError):
        pass
    try:
        show = ctypes.CDLL('libSDL2-2.0.so.0').SDL_ShowSimpleMessageBox
        show.argtypes = (ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p)
        show.restype = ctypes.c_int
        body = '\n'.join(textwrap.fill(line, width=75) for line in message.splitlines())
        if show(0x10, title.encode(), body.encode(), None) == 0:
            return
    except (OSError, AttributeError):
        pass
    if binary := shutil.which('yad'):
        try:
            subprocess.run([binary, '--error', '--center', '--on-top', '--title=' + title,
                            '--text=' + html.escape(message)], check=False)
        except OSError:
            pass


if __name__ == '__main__':
    status, reason, log = sys.argv[1:]
    show_launch_error(tr(reason) if reason else failure_message(status), log)
