"""Community configuration recipes, independent of the user's game files."""
from partydeck_bo2 import ADAPTER as BO2, BO1, matches_bo1, matches as matches_bo2
from partydeck_d2rloader import ADAPTER as D2R, LABEL as D2R_LABEL, matches as matches_d2r
from partydeck_i18n import tr
from partydeck_story_coop import ADAPTER as STORY_COOP, LABEL as STORY_LABEL, matches as matches_story_coop
import partydeck_nfsu2 as nfsu2
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re


@dataclass(frozen=True)
class CommonGame:
    id: str
    name: str
    adapter: str
    matches: tuple = ()

    @property
    def stem(self):
        return tr(self.name)


COMMON = (CommonGame('soh', 'Ship of Harkinian · profil commun', 'soh-anchor'),
          CommonGame('borderlands2', 'Borderlands 2 · profil commun', 'borderlands2'),
          CommonGame('sm64coopdx', 'SM64CoopDX · profil commun', 'sm64coopdx'),
          CommonGame('l4d2', 'Left 4 Dead 2 · profil commun', 'l4d2-goldberg'),
          CommonGame('nfsmw','Most Wanted 2005 · LAN expérimental','nfsmw-lan'),
          CommonGame('hkmp','Hollow Knight · HKMP (ancienne version)','hollowknight-hkmp'),
          CommonGame('hkmultiplayer','Hollow Knight · HKMultiplayer 0.36.2','hollowknight-hkmultiplayer'),
          CommonGame('celestenet', 'Celeste · CelesteNet en LAN', 'celestenet'),
          CommonGame('dst', "Don't Starve Together · LAN", 'dont-starve-together'),
          CommonGame('bo1', 'Black Ops · Plutonium LAN', BO1),
          CommonGame('bo2', 'Black Ops II · LAN expérimental', BO2),
          CommonGame('ocarina-story-coop', STORY_LABEL, STORY_COOP),
          CommonGame(D2R, D2R_LABEL, D2R),
          CommonGame(nfsu2.PROFILE, nfsu2.LABEL, nfsu2.ADAPTER))


def is_rom(path):
    suffix = path.suffix.lower()
    return ((suffix in {'.wine', '.pc'} and path.is_dir())
            or (suffix == '.wsquashfs' and path.is_file()))


def matches_soh(path):
    name = path.stem.casefold()
    return not matches_story_coop(path) and bool(
        re.search(r'ship[\s_-]*of[\s_-]*harkinian|(?<![a-z0-9])soh(?![a-z0-9])', name))


def recipe_for(rom, adapter=None):
    from partydeck_celestenet import matches as matches_celeste
    from partydeck_borderlands2 import matches as matches_bl2
    from partydeck_sm64coopdx import matches as matches_sm64
    from partydeck_l4d2 import matches as matches_l4d2
    from partydeck_nfsmw import matches as matches_mw
    from partydeck_hkmp import matches as matches_hkmp
    from partydeck_hkmultiplayer import matches as matches_multi
    from partydeck_dst import ADAPTER as DST, matches as matches_dst
    if adapter is None and matches_story_coop(rom):
        adapter = STORY_COOP
    if adapter is None and matches_bo1(rom):
        adapter = BO1
    if adapter is None and matches_bo2(rom):
        adapter = BO2
    if adapter is None and matches_d2r(rom):
        adapter = D2R
    if adapter is None and nfsu2.matches(rom):
        adapter = nfsu2.ADAPTER
    if adapter is None and matches_dst(rom):
        adapter = DST
    if adapter is None and matches_multi(rom):return COMMON[6]
    if adapter is None and matches_celeste(rom):
        adapter = 'celestenet'
    if adapter is not None:
        return next((r for r in COMMON if r.adapter == adapter), None)
    return COMMON[0] if matches_soh(rom) else COMMON[1] if matches_bl2(rom) else COMMON[2] if matches_sm64(rom) else COMMON[3] if matches_l4d2(rom) else COMMON[4] if matches_mw(rom) else COMMON[5] if matches_hkmp(rom) else None


def unlinked(base):
    path = base/'catalog.json'
    data = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(data,dict):
        raise ValueError(tr('État du catalogue Windows Party invalide.'))
    ids = data.get('unlinked',[])
    if not isinstance(ids,list) or any(i not in {r.id for r in COMMON} for i in ids):
        raise ValueError(tr('État du catalogue Windows Party invalide.'))
    return set(ids)


def set_unlinked(base, recipe, value):
    from partydeck_profiles import atomic_write
    ids = unlinked(base)
    ids.add(recipe.id) if value else ids.discard(recipe.id)
    atomic_write(base/'catalog.json',json.dumps(dict(unlinked=sorted(ids)))+'\n')


def discover(root, matcher=matches_soh):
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
                if matcher(path) and is_rom(path):
                    found.append(path)
            elif depth < 3:
                keep.append(name)
        dirs[:] = keep
        for name in files:
            path = parent / name
            if path.suffix.lower() == '.wsquashfs' and matcher(path) and is_rom(path):
                found.append(path)
    return tuple(sorted(found, key=lambda p: str(p).casefold()))
