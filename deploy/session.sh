#!/usr/bin/env bash
# Explicitly supervised operation. Session dates follow the New York calendar.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
day=${1:?Usage: bash deploy/session.sh YYYY-MM-DD [--resume]}
shift
if (( $# > 1 )) || [[ $# == 1 && $1 != --resume ]]; then exit 2; fi
exec .venv/bin/python -Bu -m cboe_finance_scraper session \
    --date "$day" --output "$HOME/ailab/cboe-collector/sessions" \
    --clock-reader ./clock-reader "$@"
