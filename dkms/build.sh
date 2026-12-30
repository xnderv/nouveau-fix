#!/bin/bash
# DKMS runs this inside a fresh copy of the registered source package.
set -euo pipefail
export PATH="$PATH:/usr/sbin:/sbin"
kernel=$1 headers=$2 version=$3 jobs=$4
shift 4
die() { echo "$*" >&2; exit 1; }

grep -qx 'CONFIG_DRM_NOUVEAU=m' "$headers/include/config/auto.conf" ||
    die "Need a modular Nouveau and configured headers for $kernel"
path=drivers/gpu/drm/nouveau
if [[ -f $headers/$path/nouveau_drm.c ]]; then
    cp -R "$headers/$path" nouveau
else
    v=$(make -s -C "$headers" kernelversion | tail -n 1)
    v=${v%%-arch[0-9]*}
    # Fedora kernel-devel can report the full release. Only strip it for the source tag.
    if [[ $v == "$kernel" && $v =~ ^([0-9]+\.[0-9]+\.[0-9]+)-[0-9]+\.fc[0-9]+\.x86_64$ ]]; then
        v=${BASH_REMATCH[1]}
    fi
    [[ $v =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?(-rc[0-9]+)?$ ]] ||
        die "Cannot determine upstream version for $kernel ($v)"
    ref=$(sed -E 's/^([0-9]+\.[0-9]+)\.0(-rc[0-9]+)?$/\1\2/' <<< "$v")
    bash lab/fetch-nouveau.sh "v$ref" linux ||
        die "Could not fetch Linux v$ref for $kernel. Try the manual build with SRC."
    mv "linux/$path" nouveau
fi
bash lab/apply-tester-series.sh "$PWD/nouveau" "$PWD" "$PWD"
make -j"$jobs" -C "$headers" M="$PWD/nouveau" "$@" \
    KCFLAGS="-DLAB_REPO_REV=\\\"dkms_$version\\\"" modules

ko=nouveau/nouveau.ko
vm=$(modinfo -F vermagic "$ko")
[[ ${vm%% *} == "$kernel" ]] || die "Expected $kernel, built $vm"
params=$(modinfo -p "$ko")
for p in lab_gov lab_vbios_src lab_mem_gen lab_mem_g5_const; do
    grep -q "^$p:" <<< "$params" || die "Missing $p in $ko"
done
