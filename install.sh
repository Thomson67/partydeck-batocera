#!/usr/bin/env bash
set -euo pipefail

revision="${PARTYDECK_REVISION:-main}"
installed_commit=
updating=0
automatic=0
if [[ $# -eq 2 && ( $1 == --update || $1 == --auto-update ) ]]; then
    if [[ $1 == --auto-update ]]; then
        automatic=1
        base=$2
        exec 8>"$base/startup-update.lock"
        flock 8
    fi
    mapfile -t installed < "$2/install-source"
    revision=${installed[0]:-}
    installed_commit=${installed[1]:-}
    updating=1
elif (( $# )); then
    exit 2
fi
[[ $revision =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ && $revision != *..* ]] || { echo 'Révision Git invalide / Invalid Git revision.' >&2; exit 2; }
api=https://api.github.com/repos/Thomson67/partydeck-batocera
archive_ref=$revision
download_options=(--retry 2 --connect-timeout 15)
if (( automatic )); then
    [[ $installed_commit =~ ^[0-9a-f]{40}$ && $revision != "$installed_commit" ]] || exit 0
    flock -n "$base/session.lock" true || exit 0
    PYTHONPATH="$base" python3 -c 'from pathlib import Path; import sys; from partydeck_display import settings; sys.exit(0 if settings(Path(sys.argv[1]))["auto_update"] else 1)' "$base" || exit 0
    # Query only the branch head. The archive is fetched by immutable SHA.
    head_json=$(curl --fail --silent --show-error --location --proto '=https' \
        --connect-timeout 2 --max-time 4 "$api/commits?sha=${revision//\//%2F}&per_page=1") || exit 1
    archive_ref=$(python3 -c 'import json, sys; print(json.load(sys.stdin)[0]["sha"])' <<< "$head_json") || exit 1
    [[ $archive_ref =~ ^[0-9a-f]{40}$ ]] || exit 1
    [[ $archive_ref != "$installed_commit" ]] || exit 0
    download_options=(--connect-timeout 4)
fi
staging=$(mktemp -d /tmp/partydeck-install.XXXXXX)
notice_pid=
cleanup() {
    if [[ -n $notice_pid ]]; then
        kill "$notice_pid" 2>/dev/null || true
        wait "$notice_pid" 2>/dev/null || true
    fi
    rm -rf -- "$staging"
}
trap cleanup EXIT
if (( automatic )); then
    message=$(PYTHONPATH="$base" python3 -c 'from partydeck_i18n import tr; print(tr("Mise à jour de PartyDeck en cours…"))')
    printf '%s (%s)\n' "$message" "${archive_ref:0:7}"
    if [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] && command -v yad >/dev/null; then
        yad --info --center --title=PartyDeck --no-buttons --text="$message" </dev/null >/dev/null 2>&1 8>&- &
        notice_pid=$!
    fi
fi
curl --fail --silent --show-error --location "${download_options[@]}" --max-time 120 \
    --proto '=https' \
    "$api/tarball/$archive_ref" \
    --output "$staging/source.tar.gz"
commit=$(python3 - "$staging/source.tar.gz" <<'PY'
import sys, tarfile

with tarfile.open(sys.argv[1], 'r:gz') as archive:
    archive.next()
    print(archive.pax_headers.get('comment', ''))
PY
)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || { echo 'Archive GitHub sans commit / GitHub archive has no commit.' >&2; exit 1; }
if (( automatic )) && [[ $commit != "$archive_ref" ]]; then
    echo 'Révision téléchargée inattendue / Unexpected archive revision.' >&2
    exit 1
fi
if [[ $commit == "$installed_commit" ]]; then
    printf 'PartyDeck est déjà à jour / PartyDeck is up to date (%s).\n' "${commit:0:7}"
    exit 0
fi
mkdir "$staging/source"
tar -xzf "$staging/source.tar.gz" --strip-components=1 -C "$staging/source"
PARTYDECK_INSTALL_REVISION="$revision" PARTYDECK_INSTALL_COMMIT="$commit" \
    PARTYDECK_INSTALL_UPDATING="$updating" PARTYDECK_INSTALL_EXPECTED_COMMIT="$installed_commit" \
    bash "$staging/source/scripts/install-windows-party.sh" installer 8>&-
