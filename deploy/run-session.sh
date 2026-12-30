#!/usr/bin/env bash
# Tauri entry point, keeping the installed release intact.
set -euo pipefail
umask 077
app="$HOME/ailab/cboe-collector"
data=/data/home2/ebezerra/cboe-collection
day=${1:?Usage: bash run-session.sh YYYY-MM-DD [--resume]}
[[ $day =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || exit 2
mountpoint -q /data
for name in sessions manifests; do
    [[ -w "$data/$name" && "$app/$name" -ef "$data/$name" ]] || exit 1
done
bash "$app/current/deploy/session.sh" "$@"
# Preserve the original alongside the database and index a separate copy.
src="$data/sessions/$day/manifest.json"
dest="$data/manifests/$day.json"
cp -n -- "$src" "$dest"
cmp -- "$src" "$dest"
