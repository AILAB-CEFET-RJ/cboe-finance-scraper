"""Invented, labelled data; never a substitute for a live-source contract."""
from copy import deepcopy
from datetime import datetime, timezone


def state(symbol='AAPL'):
    return {'symbol': symbol, 'timestamp': '09:30:05',
            'asks': [[200+i, round(100.10+i*.01, 2)] for i in range(5)],
            'bids': [[300+i, round(100.09-i*.01, 2)] for i in range(5)],
            'trades': [[f'09:30:{i:02d}', 40+i, 100.10] for i in range(10)]}


def html(data, order=(0, 1, 2, 3, 4, 5), headers=2):
    rows = ['<tr><th>Invented header</th></tr>']*headers
    book = [('ask', item) for item in reversed(data['asks'])]+[('bid', item) for item in data['bids']]
    for i, (side, item) in enumerate(book):
        trade = data['trades'][i] if i < len(data['trades']) else ['', '', '']
        cells = [(f'{side}-shares', item[0]), (f'{side}-quotes', 3),
                 (f'{side}-price', item[1]), ('trades-time', trade[0]),
                 ('trades-price', trade[2]), ('trades-shares', trade[1])]
        rows.append('<tr>'+''.join(f'<td class="book-viewer__{cells[j][0]}">{cells[j][1]}</td>' for j in order)+'</tr>')
    return (f'<input name="symbol" value="{data["symbol"]}">'
            '<ul class="market-toggle-menu"><li class="menuitem selected" marketType="bzx">BZX Equities</li></ul>'
            '<table class="bats-table book-viewer-data-table">'+''.join(rows)+'</table>'
            f'<span id="bkTimestamp0">{data["timestamp"]}</span>')


def snapshot(symbol='AAPL', at='2025-03-03T14:30:05+00:00'):
    data = state(symbol)
    return {'html': html(data), 'source_state': data, 'viewer_symbol': symbol, 'viewer_market': 'bzx',
            'dom_read_started_utc': at, 'dom_read_completed_utc': at, 'dom_read_duration_ns': 1000,
            'source_response_matches_state': True, 'source_response_id': 'synthetic-response',
            'source_response_timing': {'response_end_utc': at}}
