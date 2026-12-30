"""From release root: PYTHONPATH=tests python -m deploy.check_pages"""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from time import monotonic
from urllib.parse import urlparse

from fixtures import html, state
from cboe_finance_scraper.collection.browser import ViewerPages
from cboe_finance_scraper.collection.contract import DEFAULT_CONTRACT, STUDY_SYMBOLS, load_contract
from cboe_finance_scraper.collection.operations import audit, Health
from cboe_finance_scraper.collection.runner import capture_one
from cboe_finance_scraper.collection.store import Journal


async def serve(route):
    path = urlparse(route.request.url).path
    symbol = path.split('/')[-1]
    if symbol not in STUDY_SYMBOLS:
        return await route.abort()
    data = state(symbol)
    if path.startswith('/json/'):
        return await route.fulfill(json={'success': True, 'data': {'bzx': data}})
    page = html(data) + """<script>
    fetch('/json/bzx/book/SYMBOL').then(r=>r.json()).then(p=>{
      window.book_0={symbol:'SYMBOL',visibleMkt:'bzx',mkts:{bzx:{data:p.data.bzx}}}
    })
    </script>""".replace('SYMBOL', symbol)
    await route.fulfill(content_type='text/html', body=page)


async def check(folder):
    journal = Journal(folder, create=True)
    health = Health(folder, Path('clock-reader'), 5)
    health.sample('before', journal)
    assert not health.failure
    provider = ViewerPages(journal, STUDY_SYMBOLS,
                           url_factory=lambda symbol: 'http://127.0.0.1/book/' + symbol,
                           request_matcher=lambda url, symbol, market:
                           urlparse(url).path == f'/json/{market}/book/{symbol}')
    gate = asyncio.Semaphore(6)
    contract = load_contract(DEFAULT_CONTRACT)
    durations = []
    with journal.connection():
        async with provider:
            await provider.context.route('**/*', serve)
            for slot in range(5):
                start = monotonic()
                now = datetime.now(timezone.utc)
                await asyncio.gather(*(capture_one(journal, provider, contract, symbol,
                                                   slot, now, gate) for symbol in STUDY_SYMBOLS))
                durations.append(monotonic() - start)
            assert len(provider.pages) == 18
    health.sample('after', journal)
    counts = audit(journal)
    print(json.dumps(dict(synthetic=True, durations=durations, audit=counts, statuses=journal.counts())))
    assert counts['responses'] == 18 and counts['captures'] == 90
    assert journal.counts() == {'captured': 90} and not health.failure


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir='.') as tmp:
        asyncio.run(check(Path(tmp)))
