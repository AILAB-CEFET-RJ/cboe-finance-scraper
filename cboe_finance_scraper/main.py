"""Compatibility entry point: python -m cboe_finance_scraper --help."""
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cboe_finance_scraper.collection.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
