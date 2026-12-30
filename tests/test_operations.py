from contextlib import redirect_stdout, redirect_stderr
from datetime import date, datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock, Mock

from cboe_finance_scraper.collection.cli import main
from cboe_finance_scraper.collection.operations import Health, audit, session_window, verify
from cboe_finance_scraper.collection.store import Journal
from cboe_finance_scraper.collection.calendar import slot_count

GOOD = b'{"synchronized":true,"maxerror_us":300000}'


class SupervisedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.reader = self.root / 'clock'
        self.reader.write_text('synthetic')
        self.health = Health(self.root, self.reader, 5)
        self.day = date(2026, 12, 21)
        self.args = ['session', '--date', str(self.day), '--output', str(self.root),
                     '--clock-reader', str(self.reader)]
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.free = self.enterContext(patch('shutil.disk_usage', return_value=Mock(free=10*2**30)))
        self.clock = self.enterContext(patch('subprocess.check_output', return_value=GOOD))

    def test_calendar_and_denominators(self):
        window, start, end = session_window(self.day)
        self.assertEqual(slot_count(start, end, 5), 4872)
        self.assertEqual(start.hour, 14)
        self.assertEqual(session_window(date(2026, 7, 6))[1].hour, 13)
        for day in [date(2026, 12, 25), date(2026, 12, 24)]:
            with self.assertRaises(ValueError):
                session_window(day)

    def test_clock_loss(self):
        self.clock.return_value = b'{"synchronized":false,"maxerror_us":0}'
        self.assertEqual(self.health.sample('during')['failure'], 'unsynchronized_clock')

    def test_jump(self):
        self.health.wall -= timedelta(seconds=3)
        self.assertEqual(self.health.sample('during')['failure'], 'clock_jump')

    def test_reserve(self):
        self.free.return_value.free = 6*2**30
        self.assertEqual(self.health.sample('before')['failure'], 'low_disk')

    def test_corrupt_body(self):
        journal = Journal(self.root, create=True)
        journal.response('1', 'AAPL', 'local', 200, {}, b'test')
        self.assertEqual(audit(journal)['responses_without_request'], 1)
        with journal.connection() as con:
            con.execute("UPDATE responses SET body_sha256='bad'")
        with self.assertRaises(ValueError):
            audit(journal)

    def test_no_late_start(self):
        args = self.args.copy()
        args[2] = '2020-03-02'
        self.assertEqual(main(args), 2)
        self.assertFalse((self.root / args[2]).exists())

    def test_failure_resume_completion_and_tampering(self):
        window, start, end = session_window(self.day)
        now = Mock()
        now.now.return_value = start - timedelta(minutes=2)
        folder = self.root / str(self.day)
        with patch('cboe_finance_scraper.collection.cli.datetime', now), \
                patch('cboe_finance_scraper.collection.cli.ViewerPages', return_value=AsyncMock()), \
                patch('cboe_finance_scraper.collection.cli.run_schedule') as run:
            run.side_effect = RuntimeError('synthetic crash')
            self.assertEqual(main(self.args), 2)
            self.assertFalse((folder/'manifest.json').exists())
            run.side_effect = None
            self.assertEqual(main(self.args + ['--resume']), 0)
            self.assertEqual(main(self.args + ['--resume']), 2)
        self.assertEqual(verify(folder)['status'], 'verified')
        report = json.loads((folder/'report.json').read_text())
        self.assertFalse(report['pilot_day_accepted'])
        self.assertFalse(report['training_ready'])
        self.assertEqual(report['planned_asset_slots'], 87696)
        self.assertEqual(report['regular_slots'], 4680)
        self.assertEqual(report['excluded_regular_points_by_asset']['AAPL'], {'no_response': 4680})
        (folder/'report.json').write_text('{}')
        with self.assertRaises(ValueError):
            verify(folder)

    def test_inventory_missing_short_day_and_holiday(self):
        from cboe_finance_scraper.collection.operations import inventory
        result = inventory(self.root, date(2026, 12, 23), date(2026, 12, 27))
        self.assertEqual(result['scheduled'], 2)
        self.assertEqual(result['passing_days'], 0)
        self.assertTrue(result['days'][1]['early_close'])
        self.assertEqual(result['days'][0]['status'], 'missing')
