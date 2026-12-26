import unittest
from unittest.mock import patch
from pathlib import Path
from publish_generated import PublicationError
from ws_daily_check import check, run


class DailyHealth(unittest.TestCase):
    def setUp(self):
        self.report = dict(asof_utc='2026-12-26T14:00:00+00:00',
                           quality=dict(latest_match='2026-12-13'), predictions=[])
        self.row = dict(status='REFRESHED', checked_at_utc='2026-12-26T12:00:00+00:00',
                        cached_match_count=4, fresh_match_count=4)
        self.refresh = dict(errors=[], elite_checked=1, new_completed_matches=0,
                            tournament_refreshes=[self.row])

    def test_quiet(self):
        check(self.report, self.refresh)
        self.report['predictions'] = [{}]
        with self.assertRaises(ValueError):
            check(self.report, self.refresh)
        self.report['quality']['latest_match'] = '2026-12-19'
        check(self.report, self.refresh)

    def test_bad_refresh(self):
        for changes in [dict(errors=['timeout']), dict(new_completed_matches=1),
                        dict(tournament_refreshes=[]), dict(elite_checked=2)]:
            with self.assertRaises(ValueError):
                check(self.report, self.refresh | changes)
        for changes in [dict(checked_at_utc='2026-12-24T12:00:00+00:00'),
                        dict(status='EMPTY_RESPONSE'), dict(fresh_match_count=3)]:
            with self.assertRaises(ValueError):
                check(self.report, self.refresh | dict(tournament_refreshes=[self.row | changes]))

    @patch('ws_daily_check.validate')
    @patch('ws_daily_check.git')
    @patch('ws_daily_check.subprocess.run')
    @patch('ws_daily_check.send')
    def test_retry(self, send, calc, git, validate):
        conflict = PublicationError('PUBLICATION_DEFERRED: changed')
        send.side_effect = [conflict, None]
        run(Path.cwd())
        calc.assert_called_once()
        validate.assert_called_once_with(calc.call_args.kwargs['cwd'])
        self.assertEqual(send.call_count, 2)
        send.side_effect = [conflict, conflict]
        with self.assertRaises(PublicationError):
            run(Path.cwd())
        send.side_effect = PublicationError('push rejected')
        with self.assertRaises(PublicationError):
            run(Path.cwd())
        self.assertEqual(calc.call_count, 2)
