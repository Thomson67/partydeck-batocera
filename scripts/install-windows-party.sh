#!/usr/bin/env bash
set -euo pipefail

bundled_version='v0.8.7-e'
checksum='9a6df7a214f5320154bf5344a65431d118ded24917cc65a3d578280e82f42acd'
base='/userdata/system/windows-party'
launcher="$base/windows-party"
coop_helper="$base/partydeck-batocera-coop.py"
profiles_helper="$base/partydeck_profiles.py"
launch_error_helper="$base/partydeck_launch_error.py"
xwayland_dir="$base/releases/xwayland-24.1.15-1"
ports_dir='/userdata/roms/ports'

report_launch_failure() {
    local status=$1 reason=${2:-}
    if [[ -f $launch_error_helper ]] && command -v python3 >/dev/null; then
        load_graphical_environment
        python3 "$launch_error_helper" "$status" "$reason" "${log:-}" 9>&- || true
    fi
}

die() {
    printf 'Erreur : %s\n' "$*" >&2
    case "$launch_action" in party|coop|profil) report_launch_failure 1 "$*" ;; esac
    exit 1
}

launch_action=${1:-verifier}
case "$launch_action" in
    party|coop|profil) trap 'status=$?; report_launch_failure "$status"; exit "$status"' ERR ;;
esac

valid_runtime_version() {
    [[ $1 =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9]+)*$ ]]
}

runtime_files_present() {
    local directory=$1
    [[ -x $directory/AppRun && -x $directory/bin/umu-run && -x $directory/bin/gamescope-kbm &&
       -x $directory/lib/ld-linux-x86-64.so.2 && -x $directory/shared/bin/bwrap ]]
}

version=$bundled_version
if [[ -f $base/runtime-version ]]; then
    selected=$(<"$base/runtime-version")
    if valid_runtime_version "$selected" && runtime_files_present "$base/releases/$selected/AppDir"; then
        version=$selected
    fi
fi
asset="partydeck-${version}-anylinux-x86_64.AppImage"
release="$base/releases/$version"
appdir="$release/AppDir"

load_graphical_environment() {
    for pid in $(pidof emulationstation 2>/dev/null || true); do
        [[ -r /proc/$pid/environ ]] || continue
        unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
        while IFS= read -r -d '' item; do
            case "$item" in
                DISPLAY=*|WAYLAND_DISPLAY=*|XDG_RUNTIME_DIR=*|XAUTHORITY=*|DBUS_SESSION_BUS_ADDRESS=*)
                    export "$item" ;;
            esac
        done < "/proc/$pid/environ"
        break
    done
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/var/run}"
    [[ ${DISPLAY:-} =~ ^:[0-9]+(\.[0-9]+)?$ ]] || export DISPLAY=:0
}

usage() {
    cat <<'HELP'
Windows Party — Batocera
  windows-party verifier
  windows-party configurer ["/chemin/Jeu.wsquashfs"]
  windows-party online
  windows-party mettre-a-jour
  windows-party mettre-a-jour-batocera
  windows-party ajouter "/chemin/Jeu.wine" [auto|1|2|3|4] [horizontal|vertical] [auto|clavier-j1|clavier-j2]
  windows-party preparer-ocarina "/chemin/oot.o2r" "/chemin/Ocarina Story Co-op.wsquashfs"
  windows-party profil "/chemin/Jeu.wsquashfs"
  windows-party dependances exporter "/chemin/pack.zip" [PROFIL ...]
  windows-party dependances auditer [DOSSIER_OU_JEU]
  windows-party dependances lister | verifier-maj
  windows-party dependances preparer PROFIL [PROFIL ...]
  windows-party dependances importer "/chemin/pack.zip"
  windows-party sauvegarde exporter "/chemin/partydeck.zip"
  windows-party sauvegarde importer "/chemin/partydeck.zip"
  windows-party stockage [bilan|nettoyer|purger-caches|reglages]
Formats : .wine, .pc, .wsquashfs
HELP
}

resource_copy() {
    local source_dir tool archive
    source_dir="$(dirname -- "${BASH_SOURCE[0]}")"
    tool="$source_dir/partydeck_dependencies.py"
    if [[ -f $tool && -f $source_dir/partydeck-resources.json ]]; then
        archive=$(python3 "$tool" "$base" fichier "$1") && cp -- "$archive" "$2"
    else
        return 1
    fi
}

use_bundled_amd_mesa() {
    # Keep hybrid systems, other drivers and the native Wayland path untouched.
    local dev class vendor found=0
    [[ $session == Xorg && -x $base/partydeck-xwayland &&
       -r /usr/share/glvnd/egl_vendor.d/50_mesa.json &&
       -r $appdir/lib/libEGL_mesa.so.0 && -r $appdir/lib/libgbm.so.1 &&
       -r $appdir/lib/gbm/dri_gbm.so && -r $appdir/lib/dri/radeonsi_dri.so ]] || return 1
    for dev in /sys/bus/pci/devices/*; do
        [[ -r $dev/class ]] || continue
        read -r class < "$dev/class" || return 1
        [[ $class == 0x03* ]] || continue
        read -r vendor < "$dev/vendor" || return 1
        [[ $vendor == 0x1002 ]] || return 1
        if [[ $(readlink "$dev/driver") == */amdgpu ]]; then
            found=1
        fi
    done
    (( found ))
}

stage_xwayland_launcher() {
    # AppRun can rewrite graphics paths. Set them in the Xwayland child,
    # never in Gamescope or Wine. Delegate to the existing portable loader
    # so already installed runtimes work without replacing their files.
    cat > "$1/partydeck-xwayland" <<'XW_MESA'
#!/bin/sh
set -eu
lib="$PARTYDECK_XWAYLAND_APPDIR/lib"
export GBM_BACKENDS_PATH="$lib/gbm"
export LIBGL_DRIVERS_PATH="$lib/dri"
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
exec "$PARTYDECK_XWAYLAND_REAL" "$@"
XW_MESA
    chmod 0755 "$1/partydeck-xwayland"
}

install_portable_xwayland() {
    local staging checksum path package
    staging=$(mktemp -d "$base/releases/.xwayland-XXXXXX")
    trap 'rm -rf -- "$staging"' EXIT
    printf 'Installation de Xwayland portable dans le dossier PartyDeck.\n'

    # Debian upstream packages, pinned by SHA-256 from the amd64 package indexes.
    # PartyDeck's pinned AppImage provides glibc, Mesa and the Wayland libraries.
    while read -r checksum path; do
        package="${path##*/}"
        resource_copy "$package" "$staging/$package" || curl --fail --silent --show-error --location --retry 2 --connect-timeout 15 \
            --proto '=https' "https://deb.debian.org/debian/$path" --output "$staging/$package" ||
            die "Téléchargement de $package impossible."
        (cd "$staging" && printf '%s  %s\n' "$checksum" "$package" | sha256sum -c -) ||
            die "Somme SHA-256 incorrecte pour $package."
    done <<'PACKAGES'
bd43e020b8fed399db3eebf098111f10fba4c436fff99ccad72cc7e27c9764ec pool/main/e/e2fsprogs/libcom-err2_1.47.2-3+b12_amd64.deb
e4947f3291528f03d574f2b01d5c5fc45c58c47480f32888a5cdf0f231ab584e pool/main/f/freetype/libfreetype6_2.13.3+dfsg-1+deb13u1_amd64.deb
0b11ad17be0300b63ad4eeb4c6450fed24d34b7b740f23e5363dcb29ee6d5eba pool/main/k/keyutils/libkeyutils1_1.6.3-6_amd64.deb
30847c1fde4240567d7ed3aeab4f655dd591203758b857e85e824045aae70299 pool/main/k/krb5/libgssapi-krb5-2_1.21.3-5+deb13u1_amd64.deb
7da07ee674b47f1f0be7cc89317c25310086a1f1761217d0f72e6ae2c5a69b84 pool/main/k/krb5/libk5crypto3_1.21.3-5+deb13u1_amd64.deb
47d71d6a7f2e59b9bae5f89602397594805113b95889ad18fa703cd53abafc97 pool/main/k/krb5/libkrb5-3_1.21.3-5+deb13u1_amd64.deb
3a0acd8b37955c0e102c756b52c97df2a31f67b96453c35dab70df218d309117 pool/main/k/krb5/libkrb5support0_1.21.3-5+deb13u1_amd64.deb
de3e735f2ecf97cdcd51251ec5c1f84d5ff0ce9f8f822dd7b345dc293af446f0 pool/main/libe/libei/libei1_1.3.901-1_amd64.deb
d61d40a3dfc0b7030854237c5445f6b9b469c6c3b53a2ff1f98dfa0ae0c7b3f1 pool/main/libe/libei/liboeffis1_1.3.901-1_amd64.deb
4c4c8024f2175086de65bca9fdc3fbb967f2863ebf249d489c66d0c8103dd3a3 pool/main/libe/libepoxy/libepoxy0_1.5.10-2_amd64.deb
49f7330e1bbe3f48946fee5c07870df660374f9f77b378840d6edf1a3b3444cd pool/main/libf/libfontenc/libfontenc1_1.1.8-1+b2_amd64.deb
e2736abceb853d036da0eb0e9f93992dcd31636fe667ef3372d203f53fe30d9c pool/main/libg/libgcrypt20/libgcrypt20_1.12.4-2_amd64.deb
ef307016953fca2d257786cb323ad7c3b8b84fe9e17a64c9adeaae5d5a434d30 pool/main/libg/libgpg-error/libgpg-error0_1.61-5_amd64.deb
2465b4e9fa85cff54dc10a6da3e64074d8d9292c86e4a8f989b809d6b158e97e pool/main/libp/libpng1.6/libpng16-16t64_1.6.48-1+deb13u5_amd64.deb
ef4536c09bf5063554310e22d586ae90990100ba66d2fe7c35660e9e658913b6 pool/main/libt/libtirpc/libtirpc3t64_1.3.6+ds-1_amd64.deb
0faccb95f5d306fc30c8b128572b92ff97bf59c547f1f8a46b57e0b4c6dd045b pool/main/libx/libxcvt/libxcvt0_0.1.3-1_amd64.deb
79a7f56e4a0c7b1defa706c7b1f3076f7d80aaeea9de253b2a87406253319681 pool/main/libx/libxfont/libxfont2_2.0.6-1+deb13u1_amd64.deb
312acac8172454463645ebaf574eb586b2a04a93d6c62349df7bf46ee3daf78d pool/main/x/xwayland/xwayland_24.1.15-1_amd64.deb
PACKAGES

    python3 - "$staging" <<'PYTHON'
import io
from pathlib import Path
import sys
import tarfile

destination = Path(sys.argv[1])
for deb in destination.glob("*.deb"):
    with deb.open("rb") as archive:
        if archive.read(8) != b"!<arch>\n":
            raise ValueError(f"Invalid Debian archive: {deb.name}")
        while header := archive.read(60):
            size = int(header[48:58])
            if header[:16].strip().rstrip(b"/") == b"data.tar.xz":
                payload = archive.read(size)
                with tarfile.open(fileobj=io.BytesIO(payload), mode="r:xz") as data:
                    members = (
                        entry for entry in data
                        if entry.name.removeprefix("./") == "usr/bin/Xwayland"
                        or entry.name.removeprefix("./").startswith("usr/lib/x86_64-linux-gnu/")
                    )
                    data.extractall(destination, members=members, filter="data")
                break
            archive.seek(size + size % 2, io.SEEK_CUR)
        else:
            raise ValueError(f"Missing data.tar.xz in {deb.name}")
    deb.unlink()
PYTHON

    cat > "$staging/Xwayland" <<'WRAPPER'
#!/bin/sh
runtime=${0%/*}
partydeck_lib="$PARTYDECK_XWAYLAND_APPDIR/lib"
exec "$partydeck_lib/ld-linux-x86-64.so.2" \
    --library-path "$runtime/usr/lib/x86_64-linux-gnu:$partydeck_lib" \
    "$runtime/usr/bin/Xwayland" "$@"
WRAPPER
    chmod 0755 "$staging/Xwayland"
    "$staging/Xwayland" -version || die 'Le Xwayland portable ne démarre pas.'
    mv -T -- "$staging" "$xwayland_dir"
    trap - EXIT
}

prepare_batocera_umu() (
    local bin="$1/bin"
    local runtime_version=$2
    local bridge_revision="2c541f40f62f40a8c8c58d6430cd5c1731711ce7"
    local bridge_checksum="12d6c194bea55b0ee723a45e9379e1551cd8f9d07a1ea84263613074b60f6239"
    local upstream_checksum="d0005a58602041229cc467dab03dc0c0b9e8cce09a8145b16b7683244cf17804"
    local bridge_url="https://raw.githubusercontent.com/Thomson67/umu-runner-toolbox/$bridge_revision/toolbox/overlay/umu-batocera/umu-root-runner.py"
    local marker='# PartyDeck Batocera UMU bridge'
    local staging original="$bin/umu-run.upstream"

    if [[ -x $original && -f $bin/umu-root-runner.py ]] &&
       grep -qxF -- "$marker" "$bin/umu-run"; then
        return
    fi

    staging=$(mktemp -d "$bin/.umu-batocera-XXXXXX")
    trap 'rm -rf -- "$staging"' EXIT
    resource_copy umu-root-runner.py "$staging/umu-root-runner.py" || curl --fail --silent --show-error --location --retry 2 --connect-timeout 15 \
        --proto '=https' "$bridge_url" --output "$staging/umu-root-runner.py" ||
        die 'Téléchargement du pont UMU pour Batocera impossible.'
    (cd "$staging" && printf '%s  %s\n' "$bridge_checksum" umu-root-runner.py | sha256sum -c -) ||
        die 'Somme SHA-256 incorrecte pour le pont UMU.'

    if [[ ! -x $original ]]; then
        if [[ $runtime_version == "$bundled_version" ]]; then
            (cd "$bin" && printf '%s  %s\n' "$upstream_checksum" umu-run | sha256sum -c -) ||
                die 'Le binaire UMU ne correspond pas à celui de l’AppImage PartyDeck.'
        fi
        cp -p -- "$bin/umu-run" "$staging/umu-run.upstream"
        mv -fT -- "$staging/umu-run.upstream" "$original"
    fi

    cat > "$staging/umu-run" <<'WRAPPER'
#!/bin/sh
# PartyDeck Batocera UMU bridge
bin=${0%/*}
if [ "$(id -u)" = 0 ]; then
    exec python3 "$bin/umu-root-runner.py" "$bin/umu-run.upstream" "$@"
fi
exec "$bin/umu-run.upstream" "$@"
WRAPPER
    chmod 0755 "$staging/umu-run"
    mv -fT -- "$staging/umu-root-runner.py" "$bin/umu-root-runner.py"
    mv -fT -- "$staging/umu-run" "$bin/umu-run"
    rm -rf -- "$staging"
    trap - EXIT
)

extract_runtime() {
    local target=$1 tag=$2 digest=$3 package="partydeck-$2-anylinux-x86_64.AppImage"
    { [[ $tag == "$bundled_version" ]] && resource_copy "$package" "$target/$package"; } || curl --fail --show-error --location --retry 2 --connect-timeout 15 --max-time 300 --proto '=https' \
        "https://github.com/partydeck/partydeck/releases/download/$tag/$package" \
        --output "$target/$package"
    (cd "$target" && printf '%s  %s\n' "$digest" "$package" | sha256sum -c -)
    chmod 0755 "$target/$package"
    (cd "$target" && "./$package" --appimage-extract >/dev/null)
    [[ -x $target/AppDir/AppRun && -x $target/AppDir/bin/umu-run ]] ||
        die 'Le contenu extrait ne correspond pas au paquet PartyDeck attendu.'
    [[ ! -L $target/squashfs-root ]] || rm -- "$target/squashfs-root"
}

update_runtime() (
    local details tag digest staging destination candidate
    details=$(curl --fail --silent --show-error --location --retry 2 --connect-timeout 15 --max-time 30 \
        --proto '=https' 'https://api.github.com/repos/partydeck/partydeck/releases/latest' | python3 -c '
import json, re, sys

release = json.load(sys.stdin)
tag = release.get("tag_name", "")
name = f"partydeck-{tag}-anylinux-x86_64.AppImage"
assets = [item for item in release.get("assets", ()) if item.get("name") == name]
digest = (assets[0].get("digest") or "") if len(assets) == 1 else ""
if (release.get("draft") or release.get("prerelease") or
        not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9]+)*", tag) or
        not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
    sys.exit("Release PartyDeck x86_64 ou SHA-256 indisponible / Missing PartyDeck x86_64 release or SHA-256.")
print(tag, digest.removeprefix("sha256:"))
')
    read -r tag digest <<< "$details"
    if [[ $tag == "$version" ]] && runtime_files_present "$appdir"; then
        printf 'PartyDeck est déjà à jour / PartyDeck is up to date (%s).\n' "$tag"
        return
    fi
    destination="$base/releases/$tag"
    staging=$(mktemp -d "$base/releases/.partydeck-XXXXXX")
    trap 'rm -rf -- "$staging"' EXIT
    if [[ ! -f $destination/.windows-party-runtime ]]; then
        [[ ! -e $destination ]] || die "Installation incomplète dans $destination."
        extract_runtime "$staging" "$tag" "$digest"
        candidate="$staging/AppDir"
        runtime_files_present "$candidate" || die 'Runtime PartyDeck incomplet / Incomplete PartyDeck runtime.'
        prepare_batocera_umu "$candidate" "$tag"
        APPDIR="$candidate" APPIMAGE="$staging/partydeck-$tag-anylinux-x86_64.AppImage" \
            "$candidate/AppRun" --help >/dev/null 9>&-
        "$candidate/bin/gamescope-kbm" --help >/dev/null 9>&-
        "$candidate/lib/ld-linux-x86-64.so.2" --library-path "$candidate/lib" \
            "$candidate/shared/bin/bwrap" --version 9>&-
        "$candidate/bin/umu-run" --version 9>&-
        printf '%s\n' "$digest" > "$staging/.windows-party-runtime"
        mv -T -- "$staging" "$destination"
        staging=$(mktemp -d "$base/releases/.partydeck-XXXXXX")
    fi
    [[ $(<"$destination/.windows-party-runtime") == "$digest" ]] && runtime_files_present "$destination/AppDir" ||
        die "Installation incomplète dans $destination."
    printf '%s\n' "$tag" > "$staging/runtime-version"
    mv -fT -- "$staging/runtime-version" "$base/runtime-version"
    printf 'PartyDeck officiel / Official PartyDeck %s\n' "$tag"
)

case "${1:-verifier}" in
    -h|--help) usage; exit 0 ;;
    configurer) [[ $# -le 2 ]] || { usage; exit 2; } ;;
    online) [[ $# -eq 1 ]] || { usage; exit 2; } ;;
    profil) [[ $# -eq 2 ]] || { usage; exit 2; } ;;
    preparer-ocarina) [[ $# -eq 3 ]] || { usage; exit 2; } ;;
    installer|verifier|mettre-a-jour|mettre-a-jour-batocera) [[ $# -le 1 ]] || die 'Argument inattendu.' ;;
    sauvegarde) shift; exec python3 "$base/partydeck_backup.py" "$@" ;;
    dependances) shift; exec python3 "$base/partydeck_dependencies.py" "$base" "$@" ;;
    stockage) [[ $# -le 2 ]] || { usage; exit 2; } ;;
    coop|preparer-coop|party|ajouter) [[ $# -ge 2 && $# -le 5 ]] || { usage; exit 2; } ;;
    *) usage; exit 2 ;;
esac

command -v batocera-version >/dev/null || die 'À exécuter sur Batocera.'
[[ $(uname -m) == x86_64 ]] || die 'Cette version de PartyDeck est destinée aux PC x86_64.'
for cmd in curl sha256sum python3 flock realpath; do
    command -v "$cmd" >/dev/null || die "Commande requise : $cmd"
done

if [[ ${1:-verifier} == installer ]]; then
    source_dir=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
    python3 "$source_dir/partydeck_migrate.py" prepare /userdata/system/partydeck-test "$base"
fi
mkdir -p "$base/releases" "$base/logs" "$base/cache" ||
    die 'Dossiers PartyDeck inaccessibles. Vérifiez l’espace libre et les droits sur /userdata.'
case "$launch_action" in
    configurer|online|profil|party|coop)
        if [[ ${PARTYDECK_STARTUP_CHECKED:-0} != 1 && -s $base/install-source && -x $base/partydeck-install.sh ]]; then
            # A profile can launch another copy of this script for the game.
            export PARTYDECK_STARTUP_CHECKED=1
            before=$(<"$base/install-source")
            "$base/partydeck-install.sh" --auto-update "$base" ||
                printf 'Mise à jour différée / Update postponed.\n' >&2
            if [[ $(<"$base/install-source") != "$before" ]]; then
                exec "$launcher" "$@"
            fi
        fi
        ;;
esac
if [[ ${1:-verifier} == configurer || ${1:-verifier} == online || ${1:-verifier} == profil ]]; then
    [[ -f $profiles_helper ]] || die 'Réinstallez Windows Party pour restaurer le gestionnaire de profils.'
    mode=$1
    shift
    load_graphical_environment
    exec python3 "$profiles_helper" "$mode" "$base" "$@"
fi

if [[ ${1:-verifier} == stockage ]]; then
    shift
    exec python3 "$base/partydeck_storage.py" "${1:-bilan}" "$base"
fi

if [[ ${1:-verifier} == mettre-a-jour-batocera ]]; then
    [[ -s $base/install-source && -x $base/partydeck-install.sh ]] ||
        die 'Canal de mise à jour inconnu / Unknown update channel.'
    before=$(<"$base/install-source")
    "$base/partydeck-install.sh" --update "$base"
    # The selected ES theme can change independently of the PartyDeck version.
    if [[ $(<"$base/install-source") == "$before" && -f $base/partydeck_theme.py ]]; then
        python3 "$base/partydeck_theme.py"
    fi
    exit 0
fi

exec 9>"$base/session.lock"
flock -n 9 || die 'Une session Windows Party est déjà en cours.'

if [[ ${1:-verifier} == installer && ${PARTYDECK_INSTALL_UPDATING:-0} == 1 ]]; then
    mapfile -t installed < "$base/install-source"
    [[ ${installed[0]:-} == "${PARTYDECK_INSTALL_REVISION:-}" &&
       ${installed[1]:-} == "${PARTYDECK_INSTALL_EXPECTED_COMMIT:-}" ]] ||
        die 'Installation modifiée entre-temps. Relancez la mise à jour / Installation changed. Retry the update.'
fi

if [[ ( ${1:-verifier} == installer || ${1:-verifier} == mettre-a-jour ) && -f $base/partydeck_storage.py ]]; then
    PYTHONPATH="$base" python3 -c 'from pathlib import Path; import sys; from partydeck_storage import ensure_idle; ensure_idle(Path(sys.argv[1]))' "$base" 9>&-
fi

if [[ ${1:-verifier} == mettre-a-jour ]]; then
    update_runtime
    exit 0
fi

if [[ ${1:-verifier} == preparer-ocarina ]]; then
    python3 "$base/partydeck_story_coop.py" "$2" "$3" 9>&-
    exit 0
fi

if [[ ${1:-verifier} == preparer-coop || ${1:-verifier} == ajouter ]]; then
    [[ -x $launcher && -f $coop_helper ]] || die 'Installez cette version de PartyDeck avant de préparer un port coop.'
    mode=prepare
    [[ $1 != ajouter ]] || mode=prepare-party
    shift
    python3 "$coop_helper" "$mode" "$appdir" "$base" "$ports_dir" "$@" 9>&-
    exit 0
fi

if [[ ${1:-verifier} == installer ]]; then
    if ! PYGAME_HIDE_SUPPORT_PROMPT=1 python3 -c 'import pygame; assert pygame.version.vernum[0] >= 2' >/dev/null 2>&1; then
        printf 'Attention : Pygame 2 est requis pour le configurateur manette. Ancienne interface accessible avec PARTYDECK_UI=legacy.\n' >&2
    fi
    modules=(
        partydeck-batocera-coop.py partydeck_anchor.py partydeck_autoconnect.py
        partydeck_bl2_session.py partydeck_bo2.py partydeck_bo2_menus.py partydeck_bo3.py partydeck_bo3_online.py
        partydeck_bo3_dedicated.py partydeck_bo3_host.py partydeck_borderlands2.py
        partydeck_backup.py partydeck_bottles.py partydeck_catalog.py partydeck_celestenet.py
        partydeck_controls.py partydeck_couch.py partydeck_d2rloader.py partydeck_d2r_blocks.py
        partydeck_dependencies.py partydeck_dependency_updates.py partydeck_managed_mods.py partydeck_mod_inventory.py
        partydeck-resources.json partydeck-plutonium-lock.json partydeck-bo3-steam.json Ultimate-ASI-Loader-LICENSE.txt
        DyingLightScePad-4.0-CREDITS.txt
        partydeck_display.py partydeck_dst.py partydeck_dying_light.py partydeck_dying_join.py partydeck_dying_hud.py partydeck_dying_pad.py partydeck_dying_xbox.py partydeck_fable3.py partydeck_fable3_display.py partydeck_fable3_speech.py fable3-nearby-speech.lua fable3-corner-panel.lua
        partydeck_element_td2.py partydeck_element_td2_ui.py partydeck_element_td2_guide.py partydeck_game_guide.py
        partydeck_element_td2_icons.py partydeck_element_td2_host.py partydeck_es.py
        partydeck_goty_hud.py partydeck_goty_lobby.py
        partydeck_hkmultiplayer.py partydeck_i18n.py partydeck_l4d2.py
        partydeck_lan.py partydeck_launch_error.py partydeck_mangohud.py partydeck_migrate.py
        partydeck_fh2.py partydeck_fh2_assets.py partydeck_fh2_online.py partydeck_fh2_playit.py
        partydeck_online.py partydeck_fh2_lock.py partydeck_voice.py partydeck_voice_panel.py partydeck_voice_audio.py
        partydeck_voice_engine.py partydeck_voice_transport.py partydeck_voice_room.py
        partydeck_voice_hub.py partydeck_voice_online.py
        partydeck_voice_pulse.py
        partydeck_voice_mic.py partydeck_voice_live.py partydeck_voice_overlay.py partydeck_voice_tags.py
        partydeck_mono.py partydeck_nfsmw.py partydeck_nfsu2.py
        partydeck_nfsu2_lobby.py partydeck_plutonium.py partydeck_private_lan.py
        partydeck_profiles.py partydeck_reconnect.py partydeck_sm64coopdx.py partydeck_soh_camera.py partydeck_soh_hud.py
        partydeck_storage.py partydeck_story_coop.py partydeck_story_lobby.py
        partydeck_story_skins.py partydeck_theme.py partydeck_umu.py
        partydeck_uninstall.py partydeck_uinput.py partydeck_virtual_input.py
    )
    assets=(
        assets/windows-party.png assets/element-td2-pad.png
        assets/launchers/configurator-box2d.jpg assets/launchers/configurator-box3d.png
        assets/launchers/configurator-image.png assets/launchers/configurator-fanart.jpg
        assets/launchers/online-box2d.jpg assets/launchers/online-box3d.png
        assets/launchers/online-image.png assets/launchers/online-fanart.jpg
        assets/launchers/online-marquee.png
        plugins/BO3/BO3-Local-Splitscreen-2.8.0.zip plugins/BO3/README.md
        plugins/BO3/partydeck_offline/__init__.lua plugins/BO3/partydeck_display.lua plugins/BO3/partydeck_join.lua
        plugins/BO3/partydeck_online.lua
        plugins/BO3/partydeck_match.lua plugins/BO3/partydeck_party.lua plugins/BO3/partydeck_lobby.lua
        plugins/BO3/partydeck_guest_lobby.lua
        plugins/ElementTD2/td2lan.dll plugins/ElementTD2/td2lan.def
        plugins/WindowsParty.HKMultiplayer.dll
        plugins/WindowsParty.NativeWide.dll plugins/d2rl-partydeck-lan.dll
        plugins/partydeck-nfsu2-lobby.asi plugins/partydeck-nfsu2-fov.asi plugins/partydeck-nfsmw-launch.asi plugins/partydeck-fable3-join.dll plugins/pdmovie.dll plugins/pdnet.dll
        plugins/GamescopeCursorRelease/cursor-release.so plugins/StoryCoop/hud.bin plugins/DyingLight/lan-join.so plugins/DyingLight/pad.dll
        plugins/BorderlandsGOTY/unrealsdk.dll.gz plugins/BorderlandsGOTY/pyunrealsdk.dll.gz
    )
    templates=(templates/soh-common.json templates/sm64coopdx-common.txt)
    for file in "${modules[@]}"; do
        [[ -f $source_dir/$file ]] || die "Paquet PartyDeck incomplet / Incomplete PartyDeck package ($file)."
    done
    for file in "${assets[@]}" "${templates[@]}" plugins/partydeck_bo1_zombies.gsc install.sh; do
        [[ -f $source_dir/../$file ]] || die "Paquet PartyDeck incomplet / Incomplete PartyDeck package ($file)."
    done
fi

if [[ -f $base/partydeck_storage.py && ${1:-verifier} != party && ${1:-verifier} != coop ]]; then
    python3 "$base/partydeck_storage.py" _maintenance "$base" ||
        printf 'Entretien stockage différé ; consultez le configurateur.\n' >&2
fi

log=$(mktemp "$base/logs/partydeck-$(date +%Y%m%d-%H%M%S)-XXXXXX") ||
    die 'Journal PartyDeck impossible à créer. Vérifiez l’espace libre et les droits sur /userdata.'
printf 'Journal : %s\n' "$log"
# Only this shell owns the session lock. A logger, Wine server or background
# service must not keep it alive after the shell has finished its session.
exec > >(tee -a "$log" 9>&-) 2>&1
printf 'Batocera %s\nPartyDeck %s\n' "$(batocera-version)" "$version"
df -h "$base"

if [[ ! -x $appdir/AppRun ]]; then
    staging=$(mktemp -d "$base/releases/.partydeck-XXXXXX")
    trap 'rm -rf -- "$staging"' EXIT
    extract_runtime "$staging" "$version" "$checksum"
    [[ ! -e $release ]] || die "Installation incomplète dans $release."
    mv -T -- "$staging" "$release"
    trap - EXIT
fi

prepare_batocera_umu "$appdir" "$version"

# PartyDeck masque /tmp dans chaque instance. Son AppImage est extraite dans
# un emplacement persistant pour que le lanceur UMU reste accessible.
export APPDIR="$appdir" APPIMAGE="$release/$asset"
export XDG_DATA_HOME="$base/data" XDG_CACHE_HOME="$base/cache" USE_HOST_XDG_CACHE_HOME=1
unset ARGV0

"$appdir/AppRun" --help 9>&-
if [[ ${1:-verifier} == installer ]]; then
    staging=$(mktemp -d "$base/.coop-XXXXXX")
    trap 'rm -rf -- "$staging"' EXIT
    # Stage the whole payload before replacing any installed module.
    for file in "${modules[@]}"; do
        cp -- "$source_dir/$file" "$staging/$file"
    done
    cp -- "$source_dir/../plugins/partydeck_bo1_zombies.gsc" "$staging/partydeck_bo1_zombies.gsc"
    for file in "${assets[@]}" "${templates[@]}"; do
        mkdir -p -- "$staging/${file%/*}"
        cp -- "$source_dir/../$file" "$staging/$file"
    done
    for file in "${templates[@]}"; do
        chmod 0600 "$staging/$file"
    done
    stage_xwayland_launcher "$staging"
    # The helper only stages missing or outdated files, after checking the whole package.
    python3 -B "$staging/partydeck_bo3.py" --stage-lan "$base" 9>&-
    for file in plugins/BO3/{bo3-pd-lan-experiment.dll,bo3-pd-native.dll,BO3-LAN-NOTICES.txt}; do
        if [[ -f $staging/$file ]]; then
            assets+=("$file")
        fi
    done
    for file in "${modules[@]}" partydeck_bo1_zombies.gsc partydeck-xwayland; do
        mv -fT -- "$staging/$file" "$base/$file"
    done
    for file in "${assets[@]}"; do
        mkdir -p -- "$base/${file%/*}"
        mv -fT -- "$staging/$file" "$base/$file"
    done
    rm -f -- "$base/plugins/BorderlandsGOTY/partydeck-goty-display.exe" "$base/d2r-casc-blocks-test"
    mkdir -p -- "$base/templates"
    for file in "${templates[@]}"; do
        if [[ ! -e $base/$file && ! -L $base/$file ]]; then
            mv -fT -- "$staging/$file" "$base/$file"
        fi
    done
    rm -rf -- "$staging"
    trap - EXIT

    temporary_launcher=$(mktemp "$base/.launcher-XXXXXX")
    trap 'rm -f -- "$temporary_launcher"' EXIT
    cp -- "${BASH_SOURCE[0]}" "$temporary_launcher"
    chmod 0755 "$temporary_launcher"
    mv -fT -- "$temporary_launcher" "$launcher"
    trap - EXIT
    # Finalization borrows the installer's already-held lock by identity.
    # Unlike game helpers it must inherit fd 9 to avoid locking itself out.
    python3 "$base/partydeck_migrate.py" finalize "$base" /userdata/system/partydeck-test /userdata/roms/windows-party "$ports_dir"
    python3 "$base/partydeck_uninstall.py" restore 9>&-
    python3 "$coop_helper" install-system 9>&-
    python3 "$profiles_helper" installer "$base" 9>&-
    python3 "$base/partydeck_bottles.py" _name-bottles "$base" 9>&-
    update_staging=$(mktemp -d "$base/.update-XXXXXX")
    trap 'rm -rf -- "$update_staging"' EXIT
    cp -- "$source_dir/../install.sh" "$update_staging/partydeck-install.sh"
    chmod 0755 "$update_staging/partydeck-install.sh"
    mv -fT -- "$update_staging/partydeck-install.sh" "$base/partydeck-install.sh"
    revision=${PARTYDECK_INSTALL_REVISION:-}
    commit=${PARTYDECK_INSTALL_COMMIT:-}
    if [[ -z $revision && -f $base/install-source ]]; then
        IFS= read -r revision < "$base/install-source" || true
    fi
    if [[ $revision =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ && $revision != *..* ]]; then
        printf '%s\n%s\n' "$revision" "$commit" > "$update_staging/install-source"
        mv -fT -- "$update_staging/install-source" "$base/install-source"
    fi
    rm -rf -- "$update_staging"
    trap - EXIT
    printf 'Ajoutez un jeu avec : %s ajouter "/userdata/roms/windows/Jeu.wsquashfs" 2 horizontal auto\n' "$launcher"
    printf 'Redémarrez EmulationStation pour charger le nouveau système Windows Party.\n'
    printf '\nWindows Party installé. Quand EmulationStation est affiché, lancez :\n%s verifier\n' "$launcher"
    exit 0
fi

"$appdir/bin/gamescope-kbm" --help >"$base/logs/gamescope-help.log" 2>&1 ||
    die "Le Gamescope fourni ne démarre pas. Voir $base/logs/gamescope-help.log"
"$appdir/bin/umu-run" --version 9>&-
"$appdir/bin/bwrap" --die-with-parent --dev-bind / / --tmpfs /tmp /bin/true ||
    die 'Bubblewrap ne peut pas créer le namespace requis sur cette build.'

# Récupère l'environnement graphique local d'EmulationStation, même en SSH.
# Lit uniquement les variables attendues, sans évaluer le contenu du processus.
load_graphical_environment

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/var/run}"
wayland_socket="${WAYLAND_DISPLAY:-wayland-0}"
[[ $wayland_socket == /* ]] || wayland_socket="$XDG_RUNTIME_DIR/$wayland_socket"
if [[ -S $wayland_socket ]]; then
    export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"
    session=Wayland
else
    unset WAYLAND_DISPLAY
    session=Xorg
fi

# Le backend SDL de ce PartyDeck utilise le display X11 parent, sous Xorg
# comme sous labwc. Gamescope lance aussi son propre serveur Xwayland.
[[ ${DISPLAY:-} =~ ^:[0-9]+(\.[0-9]+)?$ ]] || export DISPLAY=:0.0
printf 'Session : %s | DISPLAY=%s | WAYLAND_DISPLAY=%s | XDG_RUNTIME_DIR=%s\n' \
    "$session" "$DISPLAY" "${WAYLAND_DISPLAY:-}" "$XDG_RUNTIME_DIR"

if command -v xdpyinfo >/dev/null; then
    xdpyinfo >/dev/null || die "Display X11 local inaccessible ($DISPLAY)."
elif command -v xrandr >/dev/null; then
    xrandr --query >/dev/null || die "Display X11 local inaccessible ($DISPLAY)."
else
    display_number=${DISPLAY#:}
    [[ -S /tmp/.X11-unix/X${display_number%%.*} ]] ||
        die "Socket X11 introuvable ($DISPLAY)."
fi

# Even on Xorg, Gamescope uses its own Xwayland server. Recent wlroots
# builds use a compiled-in path unless WLR_XWAYLAND is set explicitly.
if native_xwayland=$(command -v Xwayland); then
    export WLR_XWAYLAND="$native_xwayland"
else
    export PARTYDECK_XWAYLAND_APPDIR="$appdir"
    if [[ ! -x $xwayland_dir/Xwayland ]]; then
        install_portable_xwayland
    fi
    export WLR_XWAYLAND="$xwayland_dir/Xwayland"
    if use_bundled_amd_mesa; then
        export PARTYDECK_XWAYLAND_REAL="$WLR_XWAYLAND"
        export WLR_XWAYLAND="$base/partydeck-xwayland"
        printf 'Xwayland portable AMD · Mesa, GBM et DRI de PartyDeck\n'
    fi
fi
printf 'Xwayland utilisé par Gamescope : %s\n' "$WLR_XWAYLAND"
"$WLR_XWAYLAND" -version || die 'Le Xwayland sélectionné ne démarre pas.'

if [[ ${1:-verifier} == verifier ]]; then
    if [[ $session == Wayland ]] && command -v labwc >/dev/null; then
        labwc --version || true
    fi
    if command -v xrandr >/dev/null; then
        xrandr --listactivemonitors || true
    fi
    if command -v xdotool >/dev/null; then
        printf 'Dimensions X11 vues par le lanceur : '
        xdotool getdisplaygeometry || true
    else
        printf 'xdotool absent. Le placement automatique des fenêtres coop en a besoin.\n'
    fi
    printf '\nVérifications de base Windows Party OK.\n'
    exit 0
fi

if [[ ${1:-verifier} == coop || ${1:-verifier} == party ]]; then
    [[ -f $coop_helper ]] || die 'Réinstallez le lanceur pour restaurer le module coop.'
    mode=play
    [[ $1 != party ]] || mode=play-party
    shift
    # Keep the error detail separate from Wine output without a file on the
    # data partition, which can be full. The shell still owns the session lock.
    {
        if reason=$(PARTYDECK_LAUNCH_ERROR_FD=3 python3 -X faulthandler "$coop_helper" "$mode" "$appdir" "$base" \
                     "$ports_dir" "$@" 3>&1 1>&4 4>&- 9>&-); then
            exit 0
        else
            status=$?
        fi
    } 4>&1
    report_launch_failure "$status" "$reason"
    exit "$status"
fi

die 'Commande Windows Party inconnue.'
