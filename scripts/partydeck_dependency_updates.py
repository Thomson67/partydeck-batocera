"""Compare the lock with upstream releases. Installing a new pin is a separate step."""
from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import unquote
from urllib.request import Request, urlopen

from partydeck_dependencies import CATALOG, HK_LEGACY, HK_MOD, MIRROR, plutonium_lock


def metadata(url):
    request = Request(url, headers={'User-Agent': 'PartyDeck-Batocera-dependencies'})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def projects():
    entries = {}
    for asset in CATALOG:
        upstream = HK_LEGACY if asset == HK_MOD else asset
        for url in reversed(upstream.urls()):
            if url.startswith(MIRROR + '/'):
                continue
            if url.startswith('https://github.com/') and '/releases/download/' in url:
                repo, rest = url.removeprefix('https://github.com/').split('/releases/download/')
                tag, filename = unquote(rest).split('/', 1)
                entries.setdefault((repo, tag), filename)
                break
    return entries


def inspect(item):
    (repo, current), filename = item
    try:
        releases = metadata(f'https://api.github.com/repos/{repo}/releases?per_page=100')
        preview_channel = any(r['tag_name'] == current and r['prerelease'] for r in releases)
        for release in releases:
            if release['draft'] or (release['prerelease'] and not preview_channel):
                continue
            names = [entry['name'].lower() for entry in release['assets']]
            if repo.endswith('/CelesteNet'):
                part = 'server' if 'server' in filename.lower() else 'client'
                if not any(part in name for name in names):
                    continue
            if 'ultrawide' in filename.lower() and not any('ultrawide' in name for name in names):
                continue
            return repo, current, release['tag_name'], release['html_url']
        raise ValueError('no matching release')
    except (KeyError, ValueError, OSError) as error:
        return repo, current, None, str(error)


def report(base):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(inspect, projects().items()))
    def check(name, current, url, field):
        try:
            results.append((name, current, str(metadata(url)[field]), url))
        except (KeyError, ValueError, OSError) as error:
            results.append((name, current, None, str(error)))
    check('Plutonium', str(plutonium_lock()['revision']),
          'https://cdn.plutoniummod.com/updater/prod/info.json', 'revision')
    runtime = next(a for a in CATALOG if a.filename.startswith('dotnet-runtime-'))
    check('.NET Runtime', runtime.filename.split('-')[2],
          'https://builds.dotnet.microsoft.com/dotnet/release-metadata/10.0/releases.json', 'latest-runtime')
    for name, current, latest, link in results:
        status = ('?' if latest is None else '=' if current == latest else '→')
        print(f'{name} [{current}] {status} {latest or "indisponible / unavailable"}  {link}')
    print('Debian, scripts et skins : versions épinglées / pinned files.')
    return int(any(latest is None for _, _, latest, _ in results))
