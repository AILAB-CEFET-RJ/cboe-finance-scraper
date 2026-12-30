#!/usr/bin/env bash
# Run inside a fresh release directory, without sudo.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ "$(uname -s)" == Linux ]]
command -v cc
python=${PYTHON:-python3}
"$python" -c 'import sys; assert sys.version_info[:2] in ((3, 11), (3, 12)), "Python 3.11 or 3.12 required"'
cc -Wall -Werror -O2 deploy/clock.c -o clock-reader
./clock-reader
"$python" -m venv .venv
source .venv/bin/activate
python -m pip install --no-cache-dir -r requirements-collector.txt
python -m pip check
python -m playwright install chromium
export CBOE_TEST_BROWSER_BINARY="$(python - <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    print(pw.chromium.executable_path)
PY
)"
test -x "$CBOE_TEST_BROWSER_BINARY"
python -B -m unittest discover -s tests -v
python -B -m cboe_finance_scraper preflight --date "$(TZ=America/New_York date +%F)"
printf 'Installed and tested in %s. No collection started.\n' "$PWD"
