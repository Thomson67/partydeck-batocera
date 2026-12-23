"""Community configuration recipes, independent of the user's game files."""
from dataclasses import dataclass
import json
import os
from pathlib import Path

from partydeck_bo2 import ADAPTER as BO2, BO1, matches_bo1, matches as matches_bo2
from partydeck_borderlands2 import BL2, GOTY, matches as matches_bl2, matches_goty
from partydeck_celestenet import matches as matches_celeste
from partydeck_d2rloader import ADAPTER as D2R, LABEL as D2R_LABEL, matches as matches_d2r
from partydeck_dst import matches as matches_dst
import partydeck_dying_light as dying
import partydeck_bo3 as bo3
import partydeck_element_td2 as element
import partydeck_fh2 as fh2
from partydeck_hkmultiplayer import matches as matches_multi
from partydeck_i18n import tr
from partydeck_l4d2 import matches as matches_l4d2
from partydeck_nfsmw import matches as matches_mw
import partydeck_fable3 as fable3
import partydeck_nfsu2 as nfsu2
from partydeck_sm64coopdx import matches as matches_sm64
from partydeck_story_coop import ADAPTER as STORY_COOP, LABEL as STORY_LABEL, matches as matches_story_coop


@dataclass(frozen=True)
class CommonGame:
    id: str
    name: str
    adapter: str
    matches: tuple = ()

    @property
    def stem(self):
        return tr(self.name)


COMMON = (CommonGame(BL2, 'Borderlands 2 · profil commun', BL2),
          CommonGame('sm64coopdx', 'SM64CoopDX · profil commun', 'sm64coopdx'),
          CommonGame('l4d2', 'Left 4 Dead 2 · profil commun', 'l4d2-goldberg'),
          CommonGame('nfsmw','NFS Most Wanted 2005 · LAN + Together','nfsmw-lan'),
          CommonGame('hkmultiplayer','Hollow Knight · HKMultiplayer 0.53.2','hollowknight-hkmultiplayer'),
          CommonGame('celestenet', 'Celeste · CelesteNet en LAN', 'celestenet'),
          CommonGame('dst', "Don't Starve Together · LAN", 'dont-starve-together'),
          CommonGame(dying.ADAPTER, dying.LABEL, dying.ADAPTER),
          CommonGame(fh2.ADAPTER, fh2.LABEL, fh2.ADAPTER),
          CommonGame(element.ADAPTER, element.LABEL, element.ADAPTER),
          CommonGame('bo1', 'COD Black Ops · Plutonium LAN', BO1),
          CommonGame('bo2', 'COD Black Ops II · LAN', BO2),
          CommonGame('bo3', bo3.LABEL, bo3.ADAPTER),
          CommonGame('ocarina-story-coop', STORY_LABEL, STORY_COOP),
          CommonGame(D2R, D2R_LABEL, D2R),
          CommonGame(nfsu2.PROFILE, nfsu2.LABEL, nfsu2.ADAPTER),
          CommonGame(fable3.ADAPTER, fable3.LABEL, fable3.ADAPTER),
          CommonGame(GOTY, 'Borderlands GOTY Enhanced · profil commun', GOTY))


def is_rom(path):
    suffix = path.suffix.lower()
    return ((suffix in {'.wine', '.pc'} and path.is_dir())
            or (suffix == '.wsquashfs' and path.is_file()))


# The first matching adapter is used if a title matches more than one profile.
MATCHERS = {
    'ocarina-story-coop': matches_story_coop, 'bo3': bo3.matches,
    'bo1': lambda rom: matches_bo1(rom) and not bo3.matches(rom), 'bo2': matches_bo2,
    D2R: matches_d2r, nfsu2.PROFILE: nfsu2.matches, 'dst': matches_dst,
    fh2.ADAPTER: fh2.matches, dying.ADAPTER: dying.matches, element.ADAPTER: element.matches,
    'hkmultiplayer': matches_multi, 'celestenet': matches_celeste,
    BL2: matches_bl2, GOTY: matches_goty, 'sm64coopdx': matches_sm64,
    'l4d2': matches_l4d2, 'nfsmw': matches_mw, fable3.ADAPTER: fable3.matches,
}


def recipe_for(rom, adapter=None):
    if adapter is not None:
        return next((recipe for recipe in COMMON if recipe.adapter == adapter), None)
    matched = next((name for name, match in MATCHERS.items() if match(rom)), None)
    return next((recipe for recipe in COMMON if recipe.id == matched), None)


def catalog_rows(root):
    games = discover(root)
    return [CommonGame(recipe.id, recipe.name, recipe.adapter,
                       tuple(rom for rom in games if MATCHERS[recipe.id](rom))) for recipe in COMMON]


def unlinked(base):
    path = base/'catalog.json'
    data = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(data,dict):
        raise ValueError(tr('État du catalogue Windows Party invalide.'))
    ids = data.get('unlinked',[])
    active = {recipe.id for recipe in COMMON}
    if not isinstance(ids, list) or any(not isinstance(i, str) or i not in active and i not in ('soh', 'hkmp') for i in ids):
        raise ValueError(tr('État du catalogue Windows Party invalide.'))
    return active.intersection(ids)


def set_unlinked(base, recipe, value):
    from partydeck_profiles import atomic_write
    ids = unlinked(base)
    ids.add(recipe.id) if value else ids.discard(recipe.id)
    atomic_write(base/'catalog.json',json.dumps(dict(unlinked=sorted(ids)))+'\n')


def discover(root, matcher=None):
    """Inspect names only; never enter Wine prefixes or mount/extract archives."""
    found = []
    for i, (folder, dirs, files) in enumerate(os.walk(root, followlinks=False)):
        if i >= 2000:
            break
        parent = Path(folder)
        depth = len(parent.relative_to(root).parts)
        keep = []
        for name in dirs:
            path = parent / name
            if name.startswith('.'):
                continue
            if path.suffix.lower() in {'.wine', '.pc'}:
                if (matcher is None or matcher(path)) and is_rom(path):
                    found.append(path)
            elif depth < 3:
                keep.append(name)
        dirs[:] = keep
        for name in files:
            path = parent / name
            if path.suffix.lower() == '.wsquashfs' and (matcher is None or matcher(path)) and is_rom(path):
                found.append(path)
    return tuple(sorted(found, key=lambda p: str(p).casefold()))
