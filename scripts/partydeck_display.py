"""Global display/GPU preferences and active-output geometry discovery."""
import ctypes as C
from dataclasses import dataclass
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import NamedTemporaryFile
from partydeck_i18n import tr

PLAYER_OUTPUT_KEYS = tuple(f'output_j{n}' for n in range(1, 5))
DEFAULTS = dict(version=1, output='auto', gpu='auto', auto_update=True, **dict.fromkeys(PLAYER_OUTPUT_KEYS, 'auto'))
GPU_MODES = ('auto', 'system', 'nvidia')
GPU_SELECTORS = (
    'VK_DRIVER_FILES', 'VK_ICD_FILENAMES', 'VK_LOADER_DRIVERS_SELECT',
    'DRI_PRIME', 'MESA_VK_DEVICE_SELECT', 'MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE',
    '__NV_PRIME_RENDER_OFFLOAD', '__VK_LAYER_NV_optimus',
)
PCI_ADDRESS = r'[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]'
PCI_ID = r'[0-9a-f]{4}:[0-9a-f]{4}'


def valid_gpu(value):
    return isinstance(value, str) and (
        value in GPU_MODES or re.fullmatch(f'{PCI_ID}@{PCI_ADDRESS}', value) is not None)


@dataclass(frozen=True)
class GPU:
    address: str
    pci_id: str
    name: str
    kind: str = ''
    external: bool = False
    active: bool = False

    @property
    def key(self):
        if self.kind == 'nvidia':
            return 'nvidia'
        return f'{self.pci_id}@{self.address}'

    @property
    def prime(self):
        return 'pci-' + self.address.replace(':', '_').replace('.', '_') + '!'


def vulkan_devices(environment):
    """Probe the full inventory even when Batocera selected a single GPU."""
    probe = dict(environment, LC_ALL='C')
    for key in GPU_SELECTORS:
        probe.pop(key, None)
    try:
        info = subprocess.run(['vulkaninfo', '--summary'], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, errors='replace',
                              timeout=3, check=True, env=probe)
    except (OSError, subprocess.SubprocessError):
        return {}
    devices = {}
    for block in re.split(r'(?m)^\s*GPU\d+\s*:', info.stdout)[1:]:
        fields = dict(re.findall(r'(?m)^[ \t]*(\w+)[ \t]*=[ \t]*(.+)$', block))
        try:
            pci_id = f"{int(fields['vendorID'], 16):04x}:{int(fields['deviceID'], 16):04x}"
            name = fields['deviceName'].partition(' (')[0].strip()
            kind = fields['deviceType'].strip().removeprefix('VK_').removeprefix('PHYSICAL_DEVICE_TYPE_')
        except (ValueError, KeyError):
            continue
        devices[pci_id] = (name, kind)
    return devices


def _pci_text(path):
    try:
        return path.read_text(errors='replace').strip()
    except OSError:
        return ''


def discover_gpus(devices=Path('/sys/bus/pci/devices'), *, automatic=False, environment=os.environ):
    """Keep proprietary NVIDIA offload separate from per-card Mesa selectors."""
    cards = []
    for device in sorted(devices.glob('????:??:??.?')):
        if not re.fullmatch(PCI_ADDRESS, device.name) or not _pci_text(device/'class').startswith('0x03'):
            continue
        try:
            driver = (device/'driver').readlink().name
        except OSError:
            continue
        if driver not in ('amdgpu', 'radeon', 'i915', 'xe', 'nouveau', 'nvidia'):
            continue
        pci_id = ':'.join(_pci_text(device/field).removeprefix('0x') for field in ('vendor', 'device'))
        if re.fullmatch(PCI_ID, pci_id):
            cards.append((device, pci_id, driver))
    if not cards or (automatic and len(cards) < 2):
        return []
    details = vulkan_devices(environment)
    amd_ids = ''
    if any(key.startswith('1002:') and key not in details for _, key, _ in cards):
        amd_ids = _pci_text(Path('/usr/share/libdrm/amdgpu.ids'))
    result = []
    for device, pci_id, driver in cards:
        name, kind = details.get(pci_id, ('', ''))
        if driver == 'nvidia':
            result.append(GPU(device.name, pci_id, name or 'NVIDIA', 'nvidia'))
            continue
        if not name and pci_id.startswith('1002:'):
            revision = _pci_text(device/'revision').removeprefix('0x')
            for line in amd_ids.splitlines():
                parts = [part.strip() for part in line.split(',', 2)]
                if len(parts) == 3 and (parts[0].lower(), parts[1].lower()) == (pci_id[5:], revision):
                    name = parts[2]
                    break
        vendor = {'1002': 'AMD', '8086': 'Intel', '10de': 'NVIDIA'}.get(pci_id[:4], 'GPU')
        name = name or _pci_text(device/'product_name') or f'{vendor} {pci_id}'
        active = any(_pci_text(path) == 'enabled' for path in device.glob('drm/card*/card*-*/enabled'))
        result.append(GPU(device.name, pci_id, name, kind,
                          _pci_text(device/'removable') == 'removable', active))
    return result


def selected_gpu(cards, choice):
    if choice != 'auto':
        return next((card for card in cards if card.key == choice), None)
    if len(cards) < 2:
        return None
    discrete = [card for card in cards if card.kind == 'DISCRETE_GPU']
    # A display wired to the iGPU must not outweigh a dedicated card.
    # If Vulkan is unavailable, only trust an explicitly removable device.
    candidates = discrete or [card for card in cards if card.external and not card.kind]
    return min(candidates, key=lambda card: (not card.active, not card.external, card.address), default=None)


def gpu_choices(cards, saved='auto'):
    choices = list(dict.fromkeys(['auto', 'system', *(card.key for card in cards)]))
    if saved not in choices:
        choices.append(saved)
    return choices


def gpu_label(cards, choice):
    if choice in GPU_MODES:
        if choice == 'nvidia':
            names = [card.name for card in cards if card.key == 'nvidia']
            return names[0] if len(names) == 1 else 'NVIDIA'
        return tr('Automatique') if choice == 'auto' else tr('Configuration système')
    gpu = selected_gpu(cards, choice)
    if gpu is None:
        return tr('{p0} · indisponible (repli automatique)', p0=choice.partition('@')[2])
    return f'{gpu.name} · {gpu.address}'


def settings(base):
    path=Path(base)/'desktop.json'
    if path.is_symlink():raise ValueError(tr('Réglages écran/GPU invalides.'))
    return validate(json.loads(path.read_text())) if path.exists() else dict(DEFAULTS)


def validate(data):
    if not isinstance(data,dict):raise ValueError(tr('Réglages écran/GPU invalides.'))
    result={key:data.get(key,value) for key,value in DEFAULTS.items()}
    if (type(result['version']) is not int or result['version']!=1 or not valid_gpu(result['gpu'])
            or type(result['auto_update']) is not bool
            or any(not isinstance(name, str) or not name or len(name) > 128
                   or any(c in name for c in '\0\r\n')
                   for name in (result[key] for key in ('output', *PLAYER_OUTPUT_KEYS)))):
        raise ValueError(tr('Réglages écran/GPU invalides.'))
    return result


def save_settings(base,data):
    from partydeck_profiles import atomic_write
    atomic_write(Path(base)/'desktop.json',json.dumps(validate(data),ensure_ascii=False,indent=2)+'\n')


@dataclass(frozen=True)
class Output:
    name: str
    rectangle: tuple | None
    description: str = ''
    primary: bool = False


def parse_wayland(text):
    records=[];item=None
    for line in text.splitlines():
        match=re.match(r'^(\S+)\s+"(.*)"$',line)
        if match:
            item=dict(name=match[1],description=match[2],enabled=False,scale=1.0,transform='normal')
            records.append(item)
        elif item is not None:
            value=line.strip()
            if value.startswith('Enabled:'):item['enabled']=value.split(':',1)[1].strip()=='yes'
            elif value.startswith('Position:'):
                match=re.fullmatch(r'Position:\s*(-?\d+),\s*(-?\d+)',value)
                if match:item['position']=tuple(map(int,match.groups()))
            elif value.startswith('Scale:'):
                try:item['scale']=float(value.split(':',1)[1])
                except ValueError:item['scale']=0
            elif value.startswith('Transform:'):item['transform']=value.split(':',1)[1].strip()
            elif 'current' in value:
                match=re.match(r'(\d+)x(\d+) px,',value)
                if match:item['mode']=tuple(map(int,match.groups()))
    result=[]
    for item in records:
        rectangle=None;scale=item['scale']
        if (item['enabled'] and 'position' in item and 'mode' in item
                and math.isfinite(scale) and scale>0):
            width,height=item['mode']
            if item['transform'] in ('90','270','flipped-90','flipped-270'):
                width,height=height,width
            rectangle=(*item['position'],max(1,round(width/scale)),max(1,round(height/scale)))
        result.append(Output(item['name'],rectangle,item['description']))
    return result


def parse_xrandr(text):
    pattern=r'^\s*\d+:\s+(\S+)\s+(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)\s+(\S+)'
    return [Output(name,(int(x),int(y),int(width),int(height)),primary='*' in flags)
            for flags,width,height,x,y,name in re.findall(pattern,text,re.M)]


def align_x11(outputs,monitors):
    # Window moves use the host Xwayland coordinate system. Prefer its bounds
    # for connectors that Wayland confirms are active (never revive a stale,
    # disabled RandR output). Preserve logical Wayland bounds if names differ.
    by_name={output.name:output for output in monitors}
    return [Output(o.name,by_name[o.name].rectangle,o.description,by_name[o.name].primary)
            if o.rectangle is not None and o.name in by_name else o for o in outputs]


def discover_outputs():
    commands=[]
    if os.environ.get('WAYLAND_DISPLAY') and shutil.which('wlr-randr'):
        commands.append((['wlr-randr'],parse_wayland))
    if shutil.which('xrandr'):commands.append((['xrandr','--listactivemonitors'],parse_xrandr))
    for command,parse in commands:
        try:
            done=subprocess.run(command,capture_output=True,text=True,timeout=3)
            if done.returncode==0:
                outputs=parse(done.stdout)
                if outputs:
                    if command==['wlr-randr'] and shutil.which('xrandr'):
                        try:
                            randr=subprocess.run(['xrandr','--listactivemonitors'],capture_output=True,text=True,timeout=3)
                            if randr.returncode==0:outputs=align_x11(outputs,parse_xrandr(randr.stdout))
                        except (OSError,subprocess.SubprocessError):pass
                    return outputs
        except (OSError,subprocess.SubprocessError):pass
    # Retain the single-screen fallback on older Xorg installations.
    try:
        width,height=map(int,subprocess.check_output(['xdotool','getdisplaygeometry'],text=True,timeout=3).split())
        if width>0 and height>0:return [Output('default',(0,0,width,height))]
    except (OSError,ValueError,subprocess.SubprocessError):pass
    return []


def choose_output(outputs,name='auto'):
    active=[o for o in outputs if o.rectangle is not None]
    chosen=next((o for o in active if o.name==name),None)
    if chosen:return chosen
    if not active:raise RuntimeError(tr('Aucun écran actif détecté.'))
    return min(active,key=lambda o:(not o.primary,o.rectangle[0],o.rectangle[1],o.name))


def output_choices(outputs,saved='auto'):
    values=['auto',*[o.name for o in outputs]]
    if saved not in values:values.append(saved)
    return values


def output_label(outputs,name):
    if name=='auto':return tr('Automatique · écran actif')
    output=next((o for o in outputs if o.name==name),None)
    if output is None or output.rectangle is None:
        return tr('{p0} · indisponible (repli automatique)',p0=name)
    x,y,width,height=output.rectangle
    return f'{name} · {width}×{height} · {x},{y}'


def patch_wine_setting(data, key, name, setting):
    if not data.startswith(b'WINE REGISTRY Version 2\n'):
        return data
    header = b'[' + key + b']'
    section = re.search(rb'^' + re.escape(header) + rb'[^\n]*\n(.*?)(?=^\[|\Z)', data, re.I | re.M | re.S)
    body = section[1] if section else b''
    line = b'"' + name + b'"=' + setting
    body, count = re.subn(rb'^"' + re.escape(name) + rb'"=[^\n]*', line, body, flags=re.I | re.M)
    if not count:
        body = line + b'\n' + body
    if section:
        return data[:section.start(1)] + body + data[section.end(1):]
    return data.rstrip(b'\n') + b'\n\n' + header + b'\n' + body + b'\n'


def native_mode_sections(apps):
    # Proton's X11 option is inverted: "Y" disables its synthetic mode list.
    return [f'[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\{app}\\X11 Driver]\r\n'
            '"EmulateModelist"="Y"' for app in apps]


def native_mode_registry(data, apps):
    for app in apps:
        key = fr'Software\\Wine\\AppDefaults\\{app}\\X11 Driver'.encode('ascii')
        data = patch_wine_setting(data, key, b'EmulateModelist', b'"Y"')
    return data


def import_wine_registry(wine, prefix, player, sections, bits):
    with NamedTemporaryFile(prefix='display-', suffix='.reg', dir=player) as request:
        request.write(('\r\n\r\n'.join(sections) + '\r\n\r\n').encode('utf-16'))
        request.flush()
        # The private prefix can run with its Z: mapping disabled.
        subprocess.run([wine, 'reg', 'import', '//?/unix' + request.name, f'/reg:{bits}'],
                       env=dict(os.environ, WINEPREFIX=str(prefix)), check=True, timeout=15)


class Image(C.Structure):
    _fields_ = [('width', C.c_int), ('height', C.c_int), ('xoffset', C.c_int), ('format', C.c_int),
                ('data', C.c_void_p), ('order', C.c_int), ('unit', C.c_int), ('bits', C.c_int),
                ('pad', C.c_int), ('depth', C.c_int), ('stride', C.c_int), ('bpp', C.c_int)]


@lru_cache(maxsize=1)
def x11_image_library():
    lib = C.CDLL('libX11.so.6')
    display, window, integer = C.c_void_p, C.c_ulong, C.c_int
    lib.XOpenDisplay.argtypes = [C.c_char_p]
    lib.XOpenDisplay.restype = display
    lib.XCloseDisplay.argtypes = [display]
    lib.XGetImage.argtypes = [display, window, integer, integer, C.c_uint, C.c_uint, window, integer]
    lib.XGetImage.restype = C.POINTER(Image)
    lib.XDestroyImage.argtypes = [C.POINTER(Image)]
    return lib


def read_x11_region(env, window, w, h):
    """Read the top left of one game window as little-endian BGRX pixels."""
    # Kept in a separate process: Xlib can exit if Gamescope closes a display.
    lib = x11_image_library()
    if 'XAUTHORITY' in env:
        os.environ['XAUTHORITY'] = env['XAUTHORITY']
    else:
        os.environ.pop('XAUTHORITY', None)
    display = lib.XOpenDisplay(env['DISPLAY'].encode('ascii'))
    if not display:
        return None
    try:
        image = lib.XGetImage(display, window, 0, 0, w, h, 0xffffffff, 2)
        if not image:
            return None
        try:
            frame = image.contents
            if (frame.bpp, frame.order, frame.stride) != (32, 0, 4*w):
                return None
            return C.string_at(frame.data, h*frame.stride)
        finally:
            lib.XDestroyImage(image)
    finally:
        lib.XCloseDisplay(display)
