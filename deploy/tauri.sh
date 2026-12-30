#!/usr/bin/env bash
# Transfer only the collector, tests and installer. Never include local data.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
ssh_args=(-o BatchMode=yes -o ConnectTimeout=10)
if [[ -S "$HOME/.ssh/tauri-cboe.sock" ]]; then
    ssh_args+=(-S "$HOME/.ssh/tauri-cboe.sock")
fi
tmp=$(mktemp -d)
trap 'rm -f "$tmp/release.tar.gz"; rmdir "$tmp"' EXIT
export COPYFILE_DISABLE=1
tar -czf "$tmp/release.tar.gz" --exclude='__pycache__' --exclude='*.pyc' \
    cboe_finance_scraper/*.py cboe_finance_scraper/collection/*.py \
    cboe_finance_scraper/collection/source_contract.toml \
    cboe_finance_scraper/collect/*.py cboe_finance_scraper/helpers/*.py \
    tests/*.py requirements-collector.txt deploy/clock.c deploy/install.sh deploy/session.sh
digest=$(shasum -a 256 "$tmp/release.tar.gz" | cut -d' ' -f1)
ssh "${ssh_args[@]}" tauri "set -eu
umask 077
cd \"\$HOME\"
mkdir -p ailab/cboe-collector/releases
cd ailab/cboe-collector/releases
mkdir '$digest'
cd '$digest'
cat > release.tar.gz
echo '$digest  release.tar.gz' | sha256sum -c -
tar xzf release.tar.gz
bash deploy/install.sh" < "$tmp/release.tar.gz"
