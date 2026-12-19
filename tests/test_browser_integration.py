"""Real browser + local invented source; no internet/financial observations."""
import asyncio
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.parse import urlparse
import zlib

from fixtures import html, state
from cboe_finance_scraper.collection.browser import ViewerPages
from cboe_finance_scraper.collection.contract import DEFAULT_CONTRACT, load_contract
from cboe_finance_scraper.collection.parsing import parse_snapshot
from cboe_finance_scraper.collection.runner import capture_one
from cboe_finance_scraper.collection.store import Journal


@unittest.skipUnless(os.getenv('CBOE_TEST_BROWSER_BINARY'), 'Set CBOE_TEST_BROWSER_BINARY for real local-browser integration')
class BrowserIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_pages_real_network_evidence_and_failed_page_preserve_success(self):
        visits=[]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass

            def do_GET(self):
                visits.append(self.path)
                symbol=self.path.rstrip('/').split('/')[-1]
                if self.path.startswith('/json/'):
                    payload=json.dumps({'success':True,'data':{'bzx':state(symbol)}}).encode()
                    self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(payload)
                    return
                if symbol=='DENIED':
                    self.send_response(403);self.end_headers();self.wfile.write(b'<html>Access denied, synthetic fixture</html>')
                    return
                page=html(state(symbol))+'''<script>
                window.book_0={symbol:SYMBOL,visibleMkt:'bzx',mkts:{bzx:{data:{}}}};
                async function refresh(){
                  const response=await fetch('/json/bzx/book/'+SYMBOL);
                  const payload=await response.json();
                  window.book_0.mkts.bzx.data=payload.data.bzx;
                }
                refresh();setInterval(refresh,500);
                </script>'''.replace('SYMBOL',json.dumps(symbol))
                self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(page.encode())

        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            journal=Journal(Path(tmp)/'run',create=True)
            host=f'http://127.0.0.1:{server.server_port}'
            provider=ViewerPages(journal,['AAPL','MSFT','DENIED'],executable_path=os.environ['CBOE_TEST_BROWSER_BINARY'],
                url_factory=lambda symbol:host+'/book/'+symbol,
                request_matcher=lambda url,symbol,market:urlparse(url).hostname=='127.0.0.1' and urlparse(url).path==f'/json/{market}/book/{symbol}')
            async with provider:
                await asyncio.gather(provider.sample('AAPL'),provider.sample('MSFT'))
                await asyncio.sleep(.2)  # let the real requestfinished body tasks commit
                first=await provider.sample('AAPL')
                parsed=parse_snapshot(first,'AAPL','bzx')
                self.assertTrue(first['source_response_matches_state'])
                self.assertIsNotNone(first['source_response_timing']['response_end_utc'])
                await asyncio.sleep(.6)
                second=await provider.sample('AAPL')
                self.assertEqual(parsed['book_content_sha256'],parse_snapshot(second,'AAPL','bzx')['book_content_sha256'])
                contract=load_contract(DEFAULT_CONTRACT)
                at=datetime.now(timezone.utc)
                await capture_one(journal,provider,contract,'AAPL',0,at,asyncio.Semaphore(1))
                await capture_one(journal,provider,contract,'DENIED',0,at,asyncio.Semaphore(1))
                self.assertEqual(visits.count('/book/AAPL'),1)
                self.assertEqual(visits.count('/book/MSFT'),1)
                self.assertFalse(any(path.endswith('/DENIED') and path.startswith('/json/') for path in visits))
                self.assertEqual(len(provider.pages),3)
            self.assertFalse(provider.browser.is_connected())
            self.assertEqual({row['symbol']:row['status'] for row in journal.attempts()}, {'AAPL':'captured','DENIED':'rejected'})
            with journal.connection() as con:
                records=con.execute('SELECT status,timing_json,body_zlib FROM responses').fetchall()
                self.assertGreaterEqual(len(records),2)
                self.assertTrue(all(status==200 and json.loads(zlib.decompress(body))['success'] for status,timing,body in records))
                self.assertTrue(all(json.loads(timing)['browser_request_timing_ms']['responseEnd']>=0 for status,timing,body in records))
                self.assertEqual(con.execute('SELECT count(*) FROM captures').fetchone()[0],2)
            if os.getenv('CBOE_TEST_ARTIFACT'):
                Path(os.environ['CBOE_TEST_ARTIFACT']).write_text(json.dumps({
                    'status':'local_browser_integration_passed','financial_data_used':False,
                    'document_navigations':{symbol:visits.count('/book/'+symbol) for symbol in ('AAPL','MSFT','DENIED')},
                    'source_network_responses_saved':len(records),'attempt_statuses':journal.counts(),
                    'browser_closed':not provider.browser.is_connected(),
                    'two_day_pilot_completed':False},indent=2)+'\n')


if __name__=='__main__':unittest.main()
