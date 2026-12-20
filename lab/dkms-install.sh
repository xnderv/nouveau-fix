#!/bin/bash
# Package the tester series, without copying the checkout or any local test kits.
set -euo pipefail
export PATH="$PATH:/usr/sbin:/sbin"
umask 022
cd "$(dirname "$0")/.."
die() { echo "$*" >&2; exit 1; }

case "${1:-}" in
    --stage) [[ $# == 2 ]] || die "Usage: $0 --stage DIRECTORY" ;;
    install)
        command -v dkms >/dev/null || die "Install DKMS first"
        kernel=$(uname -r)
        [[ -f /lib/modules/$kernel/build/Makefile ]] || die "Missing headers for $kernel"
        bash dkms/check-slot.sh "/lib/modules/$kernel"
        registered=$(dkms status -m nouveau-fix)
        [[ -z $registered ]] || die "Remove the previous registration first: $registered"
        ;;
    *) die "Usage: bash lab/dkms-install.sh install | --stage DIRECTORY" ;;
esac

files=(dkms/build.sh dkms/check-slot.sh lab/fetch-nouveau.sh lab/apply-tester-series.sh)
manifest=$(bash lab/apply-tester-series.sh --list)
mapfile -t patches <<< "$manifest"
files+=("${patches[@]}")
digest=$(sha256sum dkms/dkms.conf.in "${files[@]}" | sha256sum)
version=0.${digest:0:12}
name=nouveau-fix-$version
if [[ $1 == --stage ]]; then
    dir=$2/$name
else
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    dir=$tmp/$name
fi
mkdir -m 755 "$dir"
for file in "${files[@]}"; do
    install -D -m 644 "$file" "$dir/$file"
done
chmod 755 "$dir/dkms/check-slot.sh"
sed "s/@VERSION@/$version/" dkms/dkms.conf.in > "$dir/dkms.conf"
if [[ $1 == --stage ]]; then echo "$dir"; exit 0; fi

# DKMS copies with ownership preserved. Keep all future root builds root-owned.
src=/usr/src/$name
if [[ -e $src ]]; then
    [[ -z $(find "$src" \( ! -user root -o -perm /022 -o -type l \) -print -quit) ]] ||
        die "Expected a root-owned, read-only source tree for other users in $src"
    diff -qr --no-dereference "$dir" "$src" || die "Different files already exist in $src"
else
    sudo mkdir -m 755 "$src"
    sudo cp -rT --no-preserve=ownership "$dir" "$src"
fi
echo "To unregister: sudo dkms remove nouveau-fix/$version --all"
sudo dkms add "nouveau-fix/$version"
sudo dkms install "nouveau-fix/$version" -k "$kernel"
dkms status -m nouveau-fix
params=$(modinfo -k "$kernel" -p nouveau)
[[ $params == *lab_gov:* ]] || die "Tester module not selected. Check dkms status and docs/DKMS.md before rebooting."
echo "Rebuild the boot image and reboot (docs/DKMS.md)."
