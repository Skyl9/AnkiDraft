#!/usr/bin/env bash
# Construit et signe un paquet local pour Arch Linux x86_64 depuis le bundle Nuitka.
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ "$(uname -m)" != "x86_64" ]]; then
    echo "[ERROR] Le paquet Arch doit être construit sur Arch Linux x86_64." >&2
    exit 2
fi
source /etc/os-release
if [[ "${ID:-}" != "arch" ]]; then
    echo "[ERROR] La fabrication doit s'exécuter sur Arch Linux, pas seulement sur une machine x86_64." >&2
    exit 2
fi
if ! command -v makepkg >/dev/null 2>&1; then
    echo "[ERROR] makepkg est requis (paquet base-devel)." >&2
    exit 2
fi
if [[ -z "${BUILD_VERSION:-}" ]]; then
    echo "[ERROR] BUILD_VERSION doit contenir la version de la release (ex. 1.5.2)." >&2
    exit 2
fi
if [[ -z "${ANKIDRAFT_PGP_KEY:-}" ]]; then
    echo "[ERROR] ANKIDRAFT_PGP_KEY doit désigner la clé OpenPGP de signature makepkg." >&2
    exit 2
fi
if [[ ! "$BUILD_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.][0-9]+)?$ ]]; then
    echo "[ERROR] BUILD_VERSION doit être une version numérique compatible avec pacman." >&2
    exit 2
fi
pkgrel="${ANKIDRAFT_PKGREL:-1}"
if [[ ! "$pkgrel" =~ ^[1-9][0-9]*$ ]] || ! command -v vercmp >/dev/null 2>&1; then
    echo "[ERROR] ANKIDRAFT_PKGREL doit être positif et vercmp doit être disponible." >&2
    exit 2
fi
if (( $(vercmp "$BUILD_VERSION-$pkgrel" "$BUILD_VERSION-$((pkgrel - 1))") <= 0 )); then
    echo "[ERROR] vercmp n'ordonne pas le pkgrel $pkgrel après sa valeur précédente." >&2
    exit 2
fi
if ! compgen -G '/var/lib/pacman/sync/*.db' >/dev/null; then
    echo "[ERROR] Synchronisez les bases pacman avant de vérifier le nom du paquet." >&2
    exit 2
fi
if pacman -Si ankidraft >/dev/null 2>&1; then
    echo "[ERROR] Le nom ankidraft existe déjà dans un dépôt pacman configuré." >&2
    exit 2
fi

bundle="dist_prod/AnkiDraft.dist"
for path in "$bundle/AnkiDraft" src/ressources/icons/ankidraft.svg src/ressources/icons/ankidraft.png LICENSE.md src/ressources/phosphor-icons/LICENSE /usr/share/licenses/spdx/GPL-3.0-or-later.txt; do
    if [[ ! -e "$path" ]]; then
        echo "[ERROR] Élément requis absent : $path" >&2
        exit 2
    fi
done
bundle_version="$(LD_LIBRARY_PATH="$PWD/$bundle${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" "$PWD/$bundle/AnkiDraft" --version)"
if [[ "$bundle_version" != "AnkiDraft v$BUILD_VERSION" ]]; then
    echo "[ERROR] Version du bundle ($bundle_version) différente de BUILD_VERSION ($BUILD_VERSION)." >&2
    exit 2
fi

work_dir="dist_prod/arch-package"
rm -rf "$work_dir"
mkdir -p "$work_dir/AnkiDraft.dist"
cp -a "$bundle/." "$work_dir/AnkiDraft.dist/"
cp LICENSE.md "$work_dir/LICENSE.md"
cp /usr/share/licenses/spdx/GPL-3.0-or-later.txt "$work_dir/GPL-3.0.txt"
cp src/ressources/phosphor-icons/LICENSE "$work_dir/PHOSPHOR-ICONS-LICENSE"
cp src/ressources/icons/ankidraft.svg "$work_dir/ankidraft.svg"
cp src/ressources/icons/ankidraft.png "$work_dir/ankidraft.png"
tar -czf "$work_dir/AnkiDraft.dist.tar.gz" -C "$work_dir" AnkiDraft.dist
cp build_script/arch/PKGBUILD "$work_dir/PKGBUILD"

cd "$work_dir"
export ANKIDRAFT_PKGVER="$BUILD_VERSION"
export ANKIDRAFT_PKGREL="${ANKIDRAFT_PKGREL:-1}"
makepkg --printsrcinfo >/dev/null
checksums=()
for source_file in AnkiDraft.dist.tar.gz LICENSE.md GPL-3.0.txt PHOSPHOR-ICONS-LICENSE ankidraft.svg ankidraft.png; do
    checksums+=("$(sha256sum "$source_file" | awk '{print $1}')")
done
sed -i "/^sha256sums=/c\\sha256sums=('${checksums[0]}' '${checksums[1]}' '${checksums[2]}' '${checksums[3]}' '${checksums[4]}' '${checksums[5]}')" PKGBUILD
makepkg --cleanbuild --force --sign --key "$ANKIDRAFT_PGP_KEY"
echo "[SUCCESS] Paquet Arch signé généré dans $PWD"
