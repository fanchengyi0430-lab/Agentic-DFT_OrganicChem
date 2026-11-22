from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from agentdft.notices import large_files
from agentdft.project import initialize
from agentdft.controller import Controller
from tests.support import ProjectCase


class NoticeTests(ProjectCase):
    def test_inclusive_file_and_collection_thresholds(self):
        items = {'output.log': {'size': 3}, 'output.chk': {'size': 7}}
        dest = Path('destination')
        def notice(threshold, archive=True):
            return large_files(items, {'large_file_bytes': threshold, 'archive_raw': archive}, dest)
        self.assertIsNone(notice(11))
        with patch('agentdft.notices.shutil.disk_usage', return_value=SimpleNamespace(free=22)):
            self.assertEqual(notice(10, False), 'Large calculation files (2 files) will use 10 bytes at destination. '
                             'Raw archiving is off. Available space is 22 bytes.')
        with patch('agentdft.notices.shutil.disk_usage', side_effect=OSError('unavailable')):
            self.assertEqual(notice(7), 'Large calculation files (output.chk) will use 10 bytes at destination. '
                             'Raw archiving is on. Available space is unknown.')

    def test_notice_commits_before_interrupted_transfer_and_is_deduplicated(self):
        initialize(self.root, large_file_bytes=1)
        ctrl = Controller(self.root)
        attempt = ctrl.submit('minimum', ['partial_transfer'])['attempt']
        ctrl.transport.advance(18)
        self.assertEqual(ctrl.poll(attempt)['collection'],'pending')
        self.assertFalse((self.root/'runs'/attempt/'output.log').exists())
        with ctrl.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE decision='notify'").fetchone()[0],1)
        self.assertEqual(ctrl.poll(attempt)['verdict'],'PASS')
        with ctrl.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE decision='notify'").fetchone()[0],1)
