"""Normal official-page navigation; observe, never manufacture or bypass requests."""
import asyncio
from datetime import datetime, timezone
import json
from time import monotonic_ns
from urllib.parse import urlparse
from uuid import uuid4

from .parsing import decode_state, fingerprint, source_data
from .store import EvidenceWriteError, utc_now


SNAPSHOT_SCRIPT = """() => {
  const book = window.book_0;
  const market = book && book.visibleMkt;
  const current = book && book.mkts && book.mkts[market];
  return {html: document.documentElement.outerHTML, page_url: location.href,
    browser_utc: new Date().toISOString(), viewer_symbol: book ? book.symbol : null,
    viewer_market: market || null,
    source_state: current && current.data ? JSON.parse(JSON.stringify(current.data)) : null};
}"""


def timing_utc(timing, offset):
    start, delta = timing.get('startTime', -1), timing.get(offset, -1)
    if start < 0 or delta < 0:
        return None
    return datetime.fromtimestamp((start+delta)/1000, timezone.utc).isoformat(timespec='microseconds')


def matching_request(url, symbol, market):
    parsed = urlparse(url)
    return (parsed.scheme == 'https' and parsed.hostname in ('www.cboe.com', 'ww2.cboe.com')
            and parsed.path.rstrip('/') == f'/json/{market}/book/{symbol}')


class ViewerPages:
    def __init__(self, journal, symbols, market='bzx', *, navigation_concurrency=3,
                 executable_path=None, url_factory=None, request_matcher=matching_request):
        self.journal, self.symbols, self.market = journal, symbols, market
        self.navigation_gate = asyncio.Semaphore(navigation_concurrency)
        self.executable_path = executable_path
        self.url_factory = url_factory or (lambda s: f'https://www.cboe.com/us/equities/market_statistics/book/{s}/')
        self.request_matcher = request_matcher
        self.pages, self.latest, self.requests, self.tasks = {}, {}, {}, set()
        self.handlers = []
        self.fatal = None
        self.playwright = self.browser = self.context = None

    async def __aenter__(self):
        from playwright.async_api import async_playwright
        self.playwright = await async_playwright().start()
        try:
            self.browser = await self.playwright.chromium.launch(headless=True, executable_path=self.executable_path)
            self.context = await self.browser.new_context()
        except BaseException:
            await self.close()
            raise
        return self

    async def __aexit__(self, *args):
        await self.close()

    def launch_task(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)

        def finished(task):
            self.tasks.discard(task)
            if not task.cancelled() and task.exception() is not None:
                self.fatal = task.exception()
        task.add_done_callback(finished)

    def started(self, request, symbol):
        if not self.request_matcher(request.url, symbol, self.market):
            return
        request_id = str(uuid4())
        timing = {'host_request_observed_utc': utc_now(),
                  'host_request_observed_monotonic_ns': monotonic_ns()}
        self.requests[request] = (request_id, timing)
        try:
            self.journal.event('source_request_started', {'id': request_id, 'symbol': symbol,
                                                         'url': request.url, **timing})
        except Exception as exc:
            self.fatal = exc

    async def response_finished(self, request, symbol, failed=False):
        if request not in self.requests:
            return
        response_id, observed = self.requests.pop(request)
        timing = {**observed, 'host_response_observed_utc': utc_now(),
                  'host_response_observed_monotonic_ns': monotonic_ns(),
                  'browser_request_timing_ms': request.timing}
        timing['request_start_utc'] = timing_utc(request.timing, 'requestStart')
        timing['response_end_utc'] = timing_utc(request.timing, 'responseEnd')
        status, body, error, data = None, b'', request.failure if failed else None, None
        if not failed:
            response = await request.response()
            if response is not None:
                status = response.status
                try:
                    body = await asyncio.wait_for(response.body(), timeout=10)
                    if status == 200:
                        data = source_data(json.loads(body), self.market)
                except Exception as exc:
                    error = f'{type(exc).__name__}: {exc}'
        self.journal.response(response_id, symbol, request.url, status, timing, body, error)
        entry = {'response_id': response_id, 'http_status': status, 'timing': timing,
                 'data': data, 'error': error}
        previous = self.latest.get(symbol)
        if previous is None or timing['host_request_observed_monotonic_ns'] >= previous['timing']['host_request_observed_monotonic_ns']:
            self.latest[symbol] = entry

    async def page_for(self, symbol):
        if symbol in self.pages:
            return self.pages[symbol]
        async with self.navigation_gate:
            page = await self.context.new_page()
            self.pages[symbol] = page
            callbacks = {
                'request': lambda req: self.started(req, symbol),
                'requestfinished': lambda req: self.launch_task(self.response_finished(req, symbol)),
                'requestfailed': lambda req: self.launch_task(self.response_finished(req, symbol, True)),
            }
            for event, callback in callbacks.items():
                page.on(event, callback)
                self.handlers.append((page, event, callback))
            navigation = {'symbol': symbol, 'url': self.url_factory(symbol), 'started_utc': utc_now()}
            try:
                response = await page.goto(navigation['url'], wait_until='domcontentloaded', timeout=15000)
                navigation['http_status'] = response.status if response else None
                if response and response.status == 200:
                    await page.wait_for_function(
                        "s => window.book_0 && window.book_0.symbol === s && "
                        "window.book_0.mkts[window.book_0.visibleMkt].data.symbol === s",
                        arg=symbol, timeout=10000)
            except Exception as exc:
                navigation['error'] = f'{type(exc).__name__}: {exc}'
            finally:
                navigation['completed_utc'] = utc_now()
                self.journal.event('navigation', navigation)
            return page

    async def sample(self, symbol):
        if self.fatal is not None:
            raise EvidenceWriteError('Network evidence persistence failed') from self.fatal
        page = await self.page_for(symbol)
        started, tick = utc_now(), monotonic_ns()
        snapshot = await asyncio.wait_for(page.evaluate(SNAPSHOT_SCRIPT), timeout=5)
        snapshot.update(dom_read_started_utc=started, dom_read_completed_utc=utc_now(),
                        dom_read_duration_ns=monotonic_ns()-tick)
        entry = self.latest.get(symbol)
        snapshot['source_response_id'] = entry['response_id'] if entry else None
        snapshot['source_response_timing'] = entry['timing'] if entry else None
        snapshot['source_response_http_status'] = entry['http_status'] if entry else None
        snapshot['source_response_matches_state'] = False
        if entry and entry['data'] is not None and snapshot.get('source_state'):
            try:
                left = decode_state(entry['data'], symbol, self.market)
                right = decode_state(snapshot['source_state'], symbol, self.market)
                snapshot['source_response_matches_state'] = fingerprint(left) == fingerprint(right)
            except ValueError:
                pass
        return snapshot

    async def close(self):
        for page, event, callback in self.handlers:
            page.remove_listener(event, callback)
        self.handlers.clear()
        try:
            if self.tasks:
                await asyncio.gather(*tuple(self.tasks), return_exceptions=True)
            if self.requests:
                self.journal.event('source_requests_incomplete_at_shutdown',
                                   {'ids': [item[0] for item in self.requests.values()]})
            if self.browser:
                await self.browser.close()
        finally:
            if self.playwright:
                await self.playwright.stop()
        if self.fatal is not None:
            raise EvidenceWriteError('Network evidence persistence failed') from self.fatal
