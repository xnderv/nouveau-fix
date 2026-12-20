#!/bin/bash
# A fresh destination, either an exact upstream release or a tracked CI branch.
set -euo pipefail
ref=$1
dest=$2
repo=gregkh
kind=heads
case "$ref" in
    master) repo=torvalds ;;
    linux-6.12.y|linux-6.18.y) ;;
    *)
        [[ $ref =~ ^v[0-9]+\.[0-9]+(\.[0-9]+)?(-rc[0-9]+)?$ ]] || exit 2
        kind=tags
        if [[ $ref == *-rc* ]]; then repo=torvalds; fi
        ;;
esac
echo "Fetching $repo/linux $ref"
export GIT_TERMINAL_PROMPT=0
mkdir "$dest"
git -C "$dest" init -q
git -C "$dest" remote add origin "https://github.com/$repo/linux.git"
git -C "$dest" sparse-checkout set --no-cone /drivers/gpu/drm/nouveau/
git -C "$dest" fetch -q --no-tags --depth 1 --filter=blob:none origin "refs/$kind/$ref"
git -C "$dest" checkout -q --detach FETCH_HEAD
git -C "$dest" rev-parse HEAD
