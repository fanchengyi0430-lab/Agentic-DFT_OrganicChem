import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from threading import Barrier
from unittest.mock import patch

from agentdft.cli import main
from agentdft.controller import Controller
from agentdft.io import read_json
from agentdft.watch import acknowledge, queued, tick, validate_wake
from agentdft.ledger.locking import writer
from tests.support import ProjectCase


class ContinuityTests(ProjectCase):
    def test_downtime_recovers_each_job_once_via_resume(self):
        from agentdft.io import EXAMPLE
        from agentdft.project import initialize
        plan = read_json(EXAMPLE/'plan.json')
        plan['pilot'] = 'continuity'
        plan['jobs']['repeat'] = dict(plan['jobs']['minimum'],on_pass=[])
        config = self.root.parent/'plan.json'
        config.write_text(json.dumps(plan))
        (self.root.parent/'ethylene.xyz').write_bytes((EXAMPLE/'ethylene.xyz').read_bytes())
        for key in ('minimum','repeat'):
            (self.root.parent/(key+'.log')).write_bytes((EXAMPLE/'minimum.fixture').read_bytes())
        initialize(self.root, plan_path=config, replay_dir=self.root.parent)
        c = Controller(self.root)
        first = c.submit('minimum', ['lost_reply'])['attempt']
        second = c.submit('repeat')['attempt']
        c.transport.advance(100)
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['resume', '--project', str(self.root)]), 0)
        result = json.loads(output.getvalue())['result']
        self.assertEqual({r['attempt'] for r in result['observations']}, {first, second})
        self.assertEqual(result['budget']['spent'], 144)
        self.assertTrue(all(e['disposition'] == 'PASS' for e in result['events']))
        packet = read_json(c.root / result['packet'])
        with self.assertRaisesRegex(ValueError, 'invalid event claim'):
            acknowledge(c, packet['event_ids'], 'wrong', 'receipt')
        acknowledge(c, packet['event_ids'], packet['claim_token'], 'Lead accepted both minimum verdicts')
        acknowledge(c, packet['event_ids'], packet['claim_token'], 'Idempotent replay')
        result = tick(Controller(self.root))
        self.assertEqual((result['observations'], result['events']), ([], []))
        with c.ledger.transaction() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0], 2)

    def test_failing_wake_remains_queued_then_delivers_literal_argv(self):
        c = self.start()
        c.submit('minimum')
        c.transport.advance(20)
        result = tick(c, [sys.executable, '-B', '-c', 'raise SystemExit(3)', '{packet}'])
        self.assertEqual(result['wake'], 'failed')
        self.assertEqual(len(queued(c)), 1)
        c.transport.advance(3)
        wake_script = c.root / 'observer.py'
        wake_script.write_text("import sys,json,pathlib\np=pathlib.Path(sys.argv[1])\n"
                               "pathlib.Path('observed.json').write_text(json.dumps([p.name, sys.argv[2]]))\n")
        literal = 'spaces & $ literal'
        ok = tick(c, [sys.executable, '-B', str(wake_script), '{packet}', literal])
        self.assertEqual(ok['wake'], 'launched')
        self.assertEqual(read_json(c.root / 'observed.json'), [Path(ok['packet']).name, literal])
        self.assertEqual(len(queued(c)), 1)
        self.assertNotIn('packet', tick(c, inbox=True))

    def test_racing_ticks_do_not_double_collect(self):
        c = self.start()
        c.submit('minimum')
        c.transport.advance(18)
        start = Barrier(2)
        def worker(_):
            start.wait()
            return tick(c)
        with patch.object(c.transport, 'collect', wraps=c.transport.collect) as collect:
            with ThreadPoolExecutor(2) as ex:
                list(ex.map(worker, range(2)))
            self.assertEqual(collect.call_count, 1)
        self.assertEqual(len(queued(c)), 1)
        self.assertEqual(c.budget()['spent'], 72)

    def test_writer_lock_and_whole_argument(self):
        c = self.start()
        with writer(c.root) as locked:
            self.assertTrue(locked)
            self.assertTrue(tick(c)['busy'])
        for argv in [['relative', '{packet}'], [sys.executable, 'prefix{packet}'], [sys.executable]]:
            with self.assertRaises(ValueError):
                validate_wake(argv)

    def test_pending_transfer_and_late_evidence_share_event(self):
        c = self.start()
        c.submit('minimum', ['partial_transfer', 'missing_accounting'])
        c.transport.advance(20)
        first = tick(c, inbox=True)
        p = read_json(c.root / first['packet'])
        self.assertEqual(p['collection_state'], ['pending'])
        acknowledge(c, p['event_ids'], p['claim_token'], 'Receipt of pending transfer')
        second = tick(c, inbox=True)
        p2 = read_json(c.root / second['packet'])
        self.assertEqual(p2['collection_state'], ['collected'])
        self.assertEqual(p2['event_ids'], p['event_ids'])
        self.assertNotEqual(p2['claim_token'], p['claim_token'])
        self.assertEqual(second['budget']['reserved'], 2400)
