#!/usr/bin/env bash
set -euo pipefail

revision="${PARTYDECK_REVISION:-main}"
installed_commit=
updating=0
if [[ ${1:-} == --update && $# -eq 2 ]]; then
    mapfile -t installed < "$2/install-source"
    revision=${installed[0]:-}
    installed_commit=${installed[1]:-}
    updating=1
elif (( $# )); then
    exit 2
fi
[[ $revision =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ && $revision != *..* ]] || { echo 'Révision Git invalide / Invalid Git revision.' >&2; exit 2; }
staging=$(mktemp -d /tmp/partydeck-install.XXXXXX)
trap 'rm -rf -- "$staging"' EXIT
curl --fail --silent --show-error --location --retry 2 --connect-timeout 15 --max-time 120 \
    --proto '=https' \
    "https://api.github.com/repos/Thomson67/partydeck-batocera/tarball/$revision" \
    --output "$staging/source.tar.gz"
commit=$(python3 - "$staging/source.tar.gz" <<'PY'
import sys, tarfile

with tarfile.open(sys.argv[1], 'r:gz') as archive:
    archive.next()
    print(archive.pax_headers.get('comment', ''))
PY
)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || { echo 'Archive GitHub sans commit / GitHub archive has no commit.' >&2; exit 1; }
if [[ $commit == "$installed_commit" ]]; then
    printf 'PartyDeck est déjà à jour / PartyDeck is up to date (%s).\n' "${commit:0:7}"
    exit 0
fi
mkdir "$staging/source"
tar -xzf "$staging/source.tar.gz" --strip-components=1 -C "$staging/source"
PARTYDECK_INSTALL_REVISION="$revision" PARTYDECK_INSTALL_COMMIT="$commit" \
    PARTYDECK_INSTALL_UPDATING="$updating" PARTYDECK_INSTALL_EXPECTED_COMMIT="$installed_commit" \
    bash "$staging/source/scripts/install-windows-party.sh" installer
