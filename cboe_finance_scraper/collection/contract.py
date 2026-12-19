from datetime import datetime, timezone
from pathlib import Path
import math
from zoneinfo import ZoneInfo

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib


STUDY_SYMBOLS = ('AAPL', 'TSLA', 'MSFT', 'CSCO', 'F', 'C', 'FCX', 'BAC', 'KO',
                 'INTC', 'GM', 'AAL', 'NCLH', 'JPM', 'PFE', 'MS', 'DAL', 'NEM')
DEFAULT_CONTRACT = Path(__file__).with_name('source_contract.toml')


def load_contract(path):
    with Path(path).open('rb') as handle:
        contract = tomllib.load(handle)
    if contract.get('schema_version') != 2 or contract.get('source_market') != 'bzx':
        raise ValueError('Unsupported source contract')
    return contract


def pilot_gaps(contract, clock_uncertainty_seconds):
    gaps = []
    clock = contract.get('clock', {})
    if clock.get('kind') not in ('event', 'as_of', 'publication', 'heartbeat'):
        gaps.append('source_clock_kind')
    for key in ('timezone', 'format', 'evidence'):
        if not clock.get(key):
            gaps.append(f'source_clock_{key}')
    if clock.get('date_rule') not in ('contains_date', 'session_date'):
        gaps.append('source_clock_date_rule')
    if contract.get('book_row_semantics') != 'price_level' or not contract.get('book_row_evidence'):
        gaps.append('book_row_semantics_and_evidence')
    if contract.get('venue_mic') != 'BATS' or not contract.get('venue_evidence'):
        gaps.append('venue_identity_and_evidence')
    if clock_uncertainty_seconds is None:
        gaps.append('host_clock_uncertainty_seconds')
    elif not math.isfinite(clock_uncertainty_seconds) or clock_uncertainty_seconds < 0:
        raise ValueError('Clock uncertainty must be finite and nonnegative')
    if tuple(contract.get('symbols', ())) != STUDY_SYMBOLS:
        gaps.append('fixed_18_symbol_universe')
    return gaps


def decode_marker(marker, contract, session_date):
    clock = contract.get('clock', {})
    if clock.get('kind') == 'unverified':
        return None
    if any(key.startswith('source_clock') for key in pilot_gaps(contract, 0)):
        raise ValueError('Incomplete source clock contract')
    parsed = datetime.strptime(marker, clock['format'])
    if clock['date_rule'] == 'session_date':
        if session_date is None:
            raise ValueError('Certified session-date rule requires a scheduled session')
        parsed = datetime.combine(session_date, parsed.time())
    elif not all(token in clock['format'] for token in ('%Y', '%m', '%d')):
        raise ValueError('contains_date requires explicit year, month and day')
    zone = ZoneInfo(clock['timezone'])
    aware = parsed.replace(tzinfo=zone)
    if aware.replace(fold=0).utcoffset() != aware.replace(fold=1).utcoffset():
        raise ValueError('Ambiguous/nonexistent source local time')
    if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != parsed:
        raise ValueError('Nonexistent source local time')
    return aware.astimezone(timezone.utc).isoformat()
