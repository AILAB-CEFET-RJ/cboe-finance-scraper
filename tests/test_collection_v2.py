import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4
from unittest.mock import patch
import zlib

from fixtures import html, snapshot, state
from cboe_finance_scraper.collection.browser import matching_request, timing_utc
from cboe_finance_scraper.collection.calendar import session, parse_utc
from cboe_finance_scraper.collection.cli import main
from cboe_finance_scraper.collection.contract import DEFAULT_CONTRACT, decode_marker, load_contract, pilot_gaps
from cboe_finance_scraper.collection.parsing import decode_state, InvalidCapture, parse_snapshot
from cboe_finance_scraper.collection.runner import assess_two_days, capture_one, run_schedule, slots_due_to_skip, summarize
from cboe_finance_scraper.collection.store import Journal, writer_lease


class ParserTests(unittest.TestCase):
    def test_named_fields_survive_reordered_cells_and_any_header_count(self):
        data = snapshot()
        expected = parse_snapshot(data, 'AAPL', 'bzx')
        data['html'] = html(data['source_state'], order=(5, 1, 2, 3, 4, 0), headers=5)
        self.assertEqual(parse_snapshot(data, 'AAPL', 'bzx'), expected)
        self.assertEqual(expected['book'][0]['shares'], 200)
        self.assertEqual(expected['trades'][0]['shares'], 40)

    def test_source_dom_and_viewer_identity_each_must_match(self):
        for field in ('viewer_symbol', 'viewer_market'):
            data = snapshot(); data[field] = 'WRONG'
            with self.assertRaises(InvalidCapture):parse_snapshot(data, 'AAPL', 'bzx')
        data = snapshot(); data['source_state']['symbol'] = 'MSFT'
        with self.assertRaises(InvalidCapture):parse_snapshot(data, 'AAPL', 'bzx')
        for old,new in [('value="AAPL"','value="MSFT"'),('marketType="bzx"','marketType="byx"')]:
            data = snapshot(); data['html'] = data['html'].replace(old,new)
            with self.assertRaises(InvalidCapture):parse_snapshot(data, 'AAPL', 'bzx')

    def test_missing_nonfinite_fractional_and_zero_quantities_reject(self):
        for value in (None, float('nan'), float('inf'), 0, -1, 1.5, True, '', '1,5'):
            with self.subTest(value=value):
                data = state(); data['asks'][0][0] = value
                with self.assertRaises(InvalidCapture):decode_state(data, 'AAPL', 'bzx')

    def test_depth_order_crossed_and_extreme_spread_reject(self):
        variants = []
        data = state();data['asks'].pop();variants.append(data)
        data = state();data['bids'].reverse();variants.append(data)
        data = state();data['asks'][0][1] = 100.09;variants.append(data)
        data = state();data['asks'] = [[200,200+i] for i in range(5)];variants.append(data)
        for data in variants:
            with self.assertRaises(InvalidCapture):decode_state(data,'AAPL','bzx')

    def test_missing_dom_field_rejects_and_never_copies_old_values(self):
        data = snapshot()
        data['html'] = data['html'].replace('book-viewer__ask-shares','removed',1)
        with self.assertRaises(InvalidCapture):parse_snapshot(data,'AAPL','bzx')
        data = snapshot();data['html'] = data['html'].replace('>204<','>999<',1)
        with self.assertRaises(InvalidCapture):parse_snapshot(data,'AAPL','bzx')

    def test_invalid_trade_time_rejects_and_book_side_is_not_aggressor(self):
        data = state();data['trades'][0][0] = '24:00:00'
        with self.assertRaises(InvalidCapture):decode_state(data,'AAPL','bzx')
        parsed = parse_snapshot(snapshot(),'AAPL','bzx')
        self.assertTrue(all(row['aggressor'] is None and row['event_date'] is None for row in parsed['trades']))

    def test_repolling_changes_no_source_identity_or_book_content_hash(self):
        first = decode_state(state(),'AAPL','bzx')
        second = state();second['timestamp'] = '10:00:00';second['trades'][0][0] = '09:59:59'
        second = decode_state(second,'AAPL','bzx')
        self.assertEqual(first['book_content_sha256'],second['book_content_sha256'])
        self.assertIsNone(second['source_event_id'])
        self.assertFalse(second['liquidity_renewal_identified'])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/'run'
        self.journal = Journal(self.root,create=True)

    def begin(self, slot=0):
        uid = str(uuid4());self.journal.begin(uid,slot,'AAPL','2025-03-03T14:30:00+00:00');return uid

    def test_commit_survives_another_failure_and_reopen(self):
        one = self.begin();self.journal.finish(one,'captured',{'ok':True},snapshot=snapshot())
        two = self.begin(1);self.journal.finish(two,'rejected',{'error':'bad'},snapshot={'html':'invalid payload'})
        reopened = Journal(self.root)
        self.assertEqual([x['status'] for x in reopened.attempts()],['captured','rejected'])
        with reopened.connection() as con:
            raw = con.execute('SELECT html_zlib FROM captures WHERE attempt_id=?',(two,)).fetchone()[0]
            self.assertEqual(zlib.decompress(raw),b'invalid payload')

    def test_identical_commit_retry_is_idempotent_and_conflict_is_refused(self):
        uid = self.begin();data = snapshot()
        self.journal.finish(uid,'captured',{'ok':True},snapshot=data)
        self.journal.finish(uid,'captured',{'ok':True},snapshot=data)
        with self.assertRaises(ValueError):self.journal.finish(uid,'captured',{'ok':False},snapshot=data)
        self.assertEqual(len(self.journal.attempts()),1)

    def test_recovery_preserves_success_and_marks_only_unfinished(self):
        uid = self.begin();self.journal.finish(uid,'captured',{})
        self.begin(1)
        self.assertEqual(self.journal.recover(),1)
        self.assertEqual(self.journal.recover(),0)
        self.assertEqual([x['status'] for x in self.journal.attempts()],['captured','interrupted'])

    def test_second_process_lease_is_refused(self):
        with writer_lease(self.root):
            with self.assertRaises(RuntimeError):
                with writer_lease(self.root):pass
        with writer_lease(self.root):pass

    def test_transactional_concurrent_commits_keep_every_record(self):
        def write(slot):
            journal = Journal(self.root);uid=str(uuid4())
            journal.begin(uid,slot,'AAPL','2025-03-03T14:30:00+00:00')
            journal.finish(uid,'captured',{'slot':slot})
        with ThreadPoolExecutor(max_workers=4) as workers:list(workers.map(write,range(20)))
        self.assertEqual(len(self.journal.attempts()),20)

    def test_corrupt_or_existing_journal_is_not_silently_replaced(self):
        with self.assertRaises(FileExistsError):Journal(self.root,create=True)
        bad = Path(self.tmp.name)/'bad';bad.mkdir();path=bad/'captures.sqlite3'
        original=b'invented corrupt database';path.write_bytes(original)
        with self.assertRaises(sqlite3.DatabaseError):Journal(bad)
        self.assertEqual(path.read_bytes(),original)

    def test_unknown_valid_sqlite_schema_is_preserved_byte_for_byte(self):
        bad=Path(self.tmp.name)/'unknown';bad.mkdir();path=bad/'captures.sqlite3'
        con=sqlite3.connect(path);con.execute('CREATE TABLE metadata(key TEXT,value TEXT)')
        con.execute('INSERT INTO metadata VALUES (?,?)',('schema_version','99'));con.commit();con.close()
        before=path.read_bytes()
        with self.assertRaises(ValueError):Journal(bad)
        self.assertEqual(path.read_bytes(),before)

    def test_immutable_metadata_and_unique_slot_reject_conflicts(self):
        self.journal.set_metadata('contract',{'x':1})
        with self.assertRaises(ValueError):self.journal.set_metadata('contract',{'x':2})
        self.begin()
        with self.assertRaises(sqlite3.IntegrityError):self.begin()

    def test_retired_legacy_writers_fail_before_any_file_access(self):
        from cboe_finance_scraper.collect.crawler import CBOECrawler
        from cboe_finance_scraper.helpers.save_data import save_to_df,save_to_mysql
        for fn in (CBOECrawler([],{}).get_html,save_to_df,save_to_mysql):
            with self.assertRaises(RuntimeError):fn()


class CalendarContractTests(unittest.TestCase):
    def test_weekend_holiday_special_closure_and_early_close(self):
        self.assertIsNone(session(date(2026,12,19)))
        self.assertIsNone(session(date(2026,12,25)))
        self.assertIsNone(session(date(2025,1,9)))
        early=session(date(2026,12,24))
        self.assertTrue(early['early_close'])
        self.assertEqual(parse_utc(early['close_utc']).hour,18)

    def test_dst_changes_utc_and_brazil_open_but_not_ny_open(self):
        before=session(date(2026,3,6));after=session(date(2026,3,9))
        self.assertEqual(parse_utc(before['open_utc']).hour,14)
        self.assertEqual(parse_utc(after['open_utc']).hour,13)
        self.assertIn('09:30:00',before['open_new_york']);self.assertIn('09:30:00',after['open_new_york'])
        self.assertIn('11:30:00',before['open_sao_paulo']);self.assertIn('10:30:00',after['open_sao_paulo'])

    def test_unverified_source_clock_remains_uninterpreted(self):
        contract=load_contract(DEFAULT_CONTRACT)
        self.assertIsNone(decode_marker('09:30:05',contract,date(2025,3,3)))
        self.assertIn('source_clock_kind',pilot_gaps(contract,None))
        self.assertNotIn('book_row_semantics_and_evidence',pilot_gaps(contract,None))
        self.assertEqual(contract['book_row_semantics'],'price_level')
        self.assertEqual(contract['book_row_evidence_rule'],'11.22(k)')

    def test_explicit_certified_clock_rule_and_dst_ambiguity(self):
        contract=load_contract(DEFAULT_CONTRACT)
        contract['clock']={'kind':'publication','timezone':'America/New_York',
                           'format':'%H:%M:%S','date_rule':'session_date','evidence':'synthetic-test-only'}
        self.assertEqual(decode_marker('09:30:05',contract,date(2025,3,3)),'2025-03-03T14:30:05+00:00')
        for day,clock in [(date(2026,11,1),'01:30:00'),(date(2026,3,8),'02:30:00')]:
            with self.assertRaises(ValueError):decode_marker(clock,contract,day)

    def test_cli_preflight_does_not_declare_pilot_and_pilot_gates_before_writes(self):
        output=io.StringIO()
        with redirect_stdout(output):self.assertEqual(main(['preflight','--date','2026-12-21']),0)
        self.assertFalse(json.loads(output.getvalue())['source_prerequisites_met'])
        with tempfile.TemporaryDirectory() as tmp,redirect_stderr(io.StringIO()):
            dest=Path(tmp)/'not_created'
            self.assertEqual(main(['pilot','--date','2026-12-21','--output',str(dest)]),2)
            self.assertFalse(dest.exists())

    def test_network_time_is_utc_and_never_confused_with_refresh_delay(self):
        self.assertEqual(timing_utc({'startTime':0,'responseEnd':1000},'responseEnd'),'1970-01-01T00:00:01.000000+00:00')
        self.assertIsNone(timing_utc({'startTime':0,'responseEnd':-1},'responseEnd'))
        self.assertTrue(matching_request('https://www.cboe.com/json/bzx/book/AAPL','AAPL','bzx'))
        self.assertFalse(matching_request('https://example.org/json/bzx/book/AAPL','AAPL','bzx'))

    def test_nonfinite_clock_uncertainty_is_not_a_verified_clock(self):
        for value in (float('nan'),float('inf'),-1):
            with self.assertRaises(ValueError):pilot_gaps(load_contract(DEFAULT_CONTRACT),value)

    def test_reporting_nonexistent_directory_does_not_create_it(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stderr(io.StringIO()):
            dest=Path(tmp)/'absent'
            self.assertEqual(main(['report','--output',str(dest)]),2)
            self.assertFalse(dest.exists())


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.journal=Journal(Path(self.tmp.name)/'run',create=True)
        self.contract=load_contract(DEFAULT_CONTRACT)

    def source_response(self, uid, received, available, data=None):
        with patch('cboe_finance_scraper.collection.store.utc_now',return_value=available.isoformat()):
            self.journal.response(uid,'AAPL','https://www.cboe.com/json/bzx/book/AAPL',200,
                {'response_end_utc':received.isoformat()},json.dumps({'success':True,'data':data or state()}).encode())

    def short_plan(self):
        window=session(date(2025,3,3));opening=parse_utc(window['open_utc'])
        start=opening-timedelta(seconds=5)
        self.journal.set_metadata('plan',{'mode':'collect','symbols':['AAPL'],'session':window,
            'start_utc':start.isoformat(),'end_utc':(opening+timedelta(seconds=10)).isoformat(),
            'interval_seconds':5,'host_clock_uncertainty_seconds':None})
        self.journal.set_metadata('contract',self.contract)
        return start,opening

    async def confirm_schema(self, start, opening):
        class Provider:
            async def sample(self,symbol):return snapshot(symbol,at=(opening-timedelta(seconds=4)).isoformat())
        await capture_one(self.journal,Provider(),self.contract,'AAPL',0,start,asyncio.Semaphore(1))

    async def test_success_is_retained_when_another_asset_fails_parsing(self):
        class Provider:
            async def sample(self,symbol):
                data=snapshot(symbol)
                if symbol=='MSFT':data['source_state']['asks'][0][0]=0
                return data
        at=parse_utc('2025-03-03T14:30:00+00:00')
        await asyncio.gather(*(capture_one(self.journal,Provider(),self.contract,symbol,0,at,asyncio.Semaphore(2))
                               for symbol in ('AAPL','MSFT')))
        self.assertEqual({x['symbol']:x['status'] for x in self.journal.attempts()},{'AAPL':'captured','MSFT':'rejected'})
        with self.journal.connection() as con:self.assertEqual(con.execute('SELECT count(*) FROM captures').fetchone()[0],2)

    async def test_cancelled_attempt_preserves_prior_commit(self):
        class Provider:
            async def sample(self,symbol):
                if symbol=='MSFT':raise asyncio.CancelledError()
                return snapshot(symbol)
        at=parse_utc('2025-03-03T14:30:00+00:00');gate=asyncio.Semaphore(1)
        await capture_one(self.journal,Provider(),self.contract,'AAPL',0,at,gate)
        with self.assertRaises(asyncio.CancelledError):
            await capture_one(self.journal,Provider(),self.contract,'MSFT',0,at,gate)
        self.assertEqual([x['status'] for x in self.journal.attempts()],['captured','interrupted'])

    async def test_past_slots_are_recorded_as_missed_and_not_recaptured(self):
        class Provider:
            async def sample(self,symbol):raise AssertionError('Past points cannot be recaptured')
        end=datetime.now(timezone.utc)-timedelta(seconds=1);start=end-timedelta(seconds=20)
        await run_schedule(self.journal,Provider(),self.contract,['AAPL','MSFT'],start,end,5)
        self.assertEqual(len(self.journal.attempts()),8)
        self.assertTrue(all(row['status']=='missed' for row in self.journal.attempts()))
        await run_schedule(self.journal,Provider(),self.contract,['AAPL','MSFT'],start,end,5)
        self.assertEqual(len(self.journal.attempts()),8)

    async def test_fresh_dom_read_of_old_response_does_not_improve_coverage(self):
        start,opening=self.short_plan()
        self.source_response('synthetic-response',opening-timedelta(seconds=60),opening-timedelta(seconds=59))
        await self.confirm_schema(start,opening)
        result=summarize(self.journal)
        self.assertEqual(result['valid_regular_points_by_asset']['AAPL'],0)
        self.assertEqual(result['planned_asset_slots'],3)
        self.assertEqual(result['unrecorded_asset_slots'],2)
        self.assertFalse(result['full_session_eligibility_assessed']);self.assertFalse(result['pilot_day_accepted'])

    async def test_fresh_verified_transport_counts_but_unfinished_diagnostic_is_not_pilot(self):
        start,opening=self.short_plan()
        self.source_response('synthetic-response',opening-timedelta(seconds=4.5),opening-timedelta(seconds=4.4))
        await self.confirm_schema(start,opening)
        report=summarize(self.journal)
        self.assertEqual(report['valid_regular_points_by_asset']['AAPL'],2)
        self.assertEqual(report['jointly_valid_regular_points'],2)
        self.assertFalse(report['pilot_day_accepted'])

    async def test_response_available_after_point_cannot_fill_that_point(self):
        start,opening=self.short_plan()
        self.source_response('old',opening-timedelta(seconds=60),opening-timedelta(seconds=59))
        await self.confirm_schema(start,opening)
        self.source_response('new',opening+timedelta(seconds=.01),opening+timedelta(seconds=.02))
        self.assertEqual(summarize(self.journal)['valid_regular_points_by_asset']['AAPL'],1)

    async def test_recent_invalid_response_does_not_resurrect_previous_good_state(self):
        start,opening=self.short_plan()
        self.source_response('good',opening-timedelta(seconds=4.5),opening-timedelta(seconds=4.4))
        await self.confirm_schema(start,opening)
        invalid=state();invalid['asks']=[]
        self.source_response('invalid',opening-timedelta(seconds=1),opening-timedelta(seconds=.9),invalid)
        self.assertEqual(summarize(self.journal)['valid_regular_points_by_asset']['AAPL'],0)

    def test_deadline_skips_are_absolute(self):
        self.assertEqual(slots_due_to_skip(20,10,5),2)
        self.assertEqual(slots_due_to_skip(14,10,5),0)

    def test_two_diagnostic_days_cannot_be_declared_an_accepted_pilot(self):
        journals=[]
        for number,day in enumerate((date(2025,3,3),date(2025,3,4))):
            journal=Journal(Path(self.tmp.name)/str(number),create=True)
            window=session(day)
            journal.set_metadata('plan',{'mode':'collect','symbols':['AAPL'],'session':window,
                'start_utc':window['open_utc'],'end_utc':window['close_utc'],'interval_seconds':5,
                'host_clock_uncertainty_seconds':None})
            journal.set_metadata('contract',self.contract);journal.set_metadata('code_sha256',{'synthetic':'same'})
            journals.append(journal)
        self.assertFalse(assess_two_days(journals)['pilot_completed_two_days'])
        with self.assertRaises(ValueError):assess_two_days([journals[0],journals[0]])


if __name__=='__main__':unittest.main()
