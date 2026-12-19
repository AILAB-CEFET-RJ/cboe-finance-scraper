"""Explicit decoder for the public viewer; never infer a book clock from trades."""
from datetime import time
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from bs4 import BeautifulSoup

from . import PARSER_VERSION


class InvalidCapture(ValueError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def number(value, *, integer=False):
    if value is None or isinstance(value, bool):
        raise InvalidCapture('missing_or_boolean_number')
    if isinstance(value, str) and ',' in value and not re.fullmatch(r'[+\-]?\d{1,3}(,\d{3})+(\.\d+)?', value.strip()):
        raise InvalidCapture('invalid_thousands_grouping')
    try:
        parsed = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        raise InvalidCapture('invalid_number') from None
    if not parsed.is_finite() or parsed <= 0:
        raise InvalidCapture('nonpositive_or_nonfinite_number')
    if integer:
        if parsed != parsed.to_integral_value():
            raise InvalidCapture('noninteger_shares')
        return int(parsed)
    return format(parsed.normalize(), 'f')


def trade_clock(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{2}:\d{2}:\d{2}', value):
        raise InvalidCapture('invalid_trade_clock')
    try:
        time.fromisoformat(value)
    except ValueError:
        raise InvalidCapture('invalid_trade_clock') from None
    return value  # time of day only; no fabricated date/timezone/aggressor


def source_data(payload, market):
    if not isinstance(payload, dict) or payload.get('success') is not True:
        raise InvalidCapture('source_response_not_successful')
    data = payload.get('data')
    if not isinstance(data, dict):
        raise InvalidCapture('missing_source_data')
    return data.get(market, data)


def decode_state(state, symbol, market):
    """Array indices are the explicit decoder used by the archived viewer JS.

    asks/bids: [shares, price]; trades: [time, shares, price]. Preserve raw
    payload separately so a future decoder can revisit these assumptions.
    """
    if not isinstance(state, dict) or state.get('symbol') != symbol:
        raise InvalidCapture('source_symbol_mismatch')
    book = []
    for side in ('asks', 'bids'):
        rows = state.get(side)
        if not isinstance(rows, list) or len(rows) < 5:
            raise InvalidCapture('fewer_than_five_book_rows')
        prices = []
        for i, row in enumerate(rows[:5]):
            if not isinstance(row, list) or len(row) < 2:
                raise InvalidCapture('invalid_book_row')
            shares, price = number(row[0], integer=True), number(row[1])
            prices.append(Decimal(price))
            book.append({'side': side, 'source_rank': i+1, 'shares': shares, 'price': price})
        if prices != sorted(prices, reverse=side == 'bids'):
            raise InvalidCapture('unordered_book')
    ask, bid = Decimal(book[0]['price']), Decimal(book[5]['price'])
    if ask <= bid:
        raise InvalidCapture('locked_or_crossed_book')
    if (ask-bid)/((ask+bid)/2)*10000 > 500:
        raise InvalidCapture('spread_exceeds_500_bps')
    trades = []
    rows = state.get('trades')
    if not isinstance(rows, list) or len(rows) > 10:
        raise InvalidCapture('invalid_recent_trades')
    for i, row in enumerate(rows):
        if not isinstance(row, list) or len(row) < 3:
            raise InvalidCapture('invalid_trade_row')
        trades.append({'display_rank': i+1, 'time_of_day_raw': trade_clock(row[0]),
                       'shares': number(row[1], integer=True), 'price': number(row[2]),
                       'event_date': None, 'event_timezone': None, 'aggressor': None})
    marker = state.get('timestamp')
    if not isinstance(marker, str) or not marker.strip():
        raise InvalidCapture('missing_source_update_marker')
    return {'symbol': symbol, 'source_market': market, 'book': book, 'trades': trades,
            'source_update_marker_raw': marker.strip(), 'source_clock_semantics': 'unverified',
            'source_event_id': None, 'liquidity_renewal_identified': False,
            'book_content_sha256': fingerprint({'symbol': symbol, 'market': market, 'book': book}),
            'parser_version': PARSER_VERSION}


def parse_snapshot(snapshot, symbol, market):
    if snapshot.get('viewer_symbol') != symbol or snapshot.get('viewer_market') != market:
        raise InvalidCapture('viewer_identity_mismatch')
    parsed = decode_state(snapshot.get('source_state'), symbol, market)
    soup = BeautifulSoup(snapshot.get('html', ''), 'html.parser')
    selected = soup.select_one('.market-toggle-menu .selected[markettype], .menuitem.selected[markettype]')
    if selected is None or selected.get('markettype') != market:
        raise InvalidCapture('dom_market_mismatch')
    field = soup.select_one('input[name="symbol"]')
    if field is None or field.get('value', '').strip().upper() != symbol:
        raise InvalidCapture('dom_symbol_mismatch')
    table = soup.select_one('table.book-viewer-data-table')
    if table is None:
        raise InvalidCapture('missing_book_table')
    for side, css in (('asks', 'ask'), ('bids', 'bid')):
        displayed = []
        for row in table.select('tr'):
            shares = row.select_one(f'.book-viewer__{css}-shares')
            price = row.select_one(f'.book-viewer__{css}-price')
            if shares is None and price is None:
                continue
            if shares is None or price is None:
                raise InvalidCapture('incomplete_dom_book_row')
            displayed.append((number(price.get_text(strip=True)), number(shares.get_text(strip=True), integer=True)))
        expected = [(row['price'], row['shares']) for row in parsed['book'] if row['side'] == side]
        if sorted(displayed) != sorted(expected):
            raise InvalidCapture('dom_and_state_book_disagree')
    dom_trades = []
    for row in table.select('tr'):
        fields = [row.select_one(f'.book-viewer__trades-{key}') for key in ('time', 'shares', 'price')]
        if all(field is None for field in fields):
            continue
        if any(field is None for field in fields):
            raise InvalidCapture('incomplete_dom_trade_row')
        values = [field.get_text(strip=True) for field in fields]
        if not any(values):
            continue
        dom_trades.append((trade_clock(values[0]), number(values[1], integer=True), number(values[2])))
    if dom_trades != [(row['time_of_day_raw'], row['shares'], row['price']) for row in parsed['trades']]:
        raise InvalidCapture('dom_and_state_trades_disagree')
    marker = soup.select_one('#bkTimestamp0')
    if marker is None or marker.get_text(strip=True) != parsed['source_update_marker_raw']:
        raise InvalidCapture('dom_and_state_update_marker_disagree')
    return parsed
