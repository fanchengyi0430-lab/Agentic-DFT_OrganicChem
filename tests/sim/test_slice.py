import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from agentdft.controller import Controller
from agentdft.energy.pathway import review_table
from agentdft.ledger import ATTEMPTS
from agentdft.io import EXAMPLE, digest, read_json
from agentdft.project import initialize
from agentdft.report import write
from tests.support import ProjectCase


class SliceTests(ProjectCase):
    def retry_project(self, cap=None):
        raw = (EXAMPLE/'minimum.fixture').read_bytes().split(b'Stationary point found.')[0]
        (self.root.parent/'minimum.log').write_bytes(raw + b'Number of steps exceeded\n')
        initialize(self.root, cap=cap, replay_dir=self.root.parent)
        self.ctrl = Controller(self.root)
        return self.ctrl

    def test_complete_ethylene(self):
        c = self.start()
        m = self.finish('minimum')
        self.assertEqual((m['verdict'], m['comparison'], m['pilot_accepted']), ('PASS', 'PASS', True))
        with self.assertRaisesRegex(ValueError, 'does not apply'):
            c.decide(m['attempt'], 'minimum', 'retry', 'Repeat passing work')
        self.assertEqual(self.finish('single_point')['verdict'], 'PASS')
        review_table(c, 'agree', 'The composite uses the qualified minimum.')
        write(c)
        table = read_json(self.root / 'results/energy-table.json')
        row = table['states'][0]
        self.assertAlmostEqual(row['g'], -78.600000 + 0.030889)
        self.assertAlmostEqual(row['h'], -78.600000 + 0.055723)
        self.assertEqual(table['conventions']['temperature_k'], 298)
        self.assertEqual(row['evidence']['minimum']['attempt'], m['attempt'])
        report = (self.root / 'results/report.md').read_text(encoding='utf-8')
        self.assertIn('synthetic', report)
        self.assertIn('energy table reviewed by a fresh reviewer: AGREE', report)
        self.assertIn('energy table — AGREE, answer supplied by the lead', report)
        self.assertEqual(c.budget()['spent'], 144)
        self.assertEqual(c.budget()['reserved'], 0)
        with c.ledger.transaction() as db:
            for item in db.execute('SELECT * FROM artifacts'):
                self.assertTrue((c.root / item['location']).is_file())
                self.assertEqual(len(c.ledger.verified(db, c.root / item['path'])), item['size'])

    def test_passing_comparison_cannot_qualify_a_failed_minimum(self):
        c = self.start()
        a = c.submit('minimum')['attempt']
        folder = c.transport.remote / 'jobs' / a
        log = folder / 'output.log'
        data = log.read_bytes().replace(b'Multiplicity = 1', b'Multiplicity = 3')
        self.assertNotEqual(log.read_bytes(), data)
        log.write_bytes(data)
        job = read_json(folder / 'job.json')
        job['sha256'] = digest(data)
        (folder / 'job.json').write_text(json.dumps(job), encoding='utf-8')
        c.transport.advance(18)
        result = c.poll(a)
        self.assertEqual((result['verdict'], result['comparison'], result['pilot_accepted']), ('HOLD', 'PASS', False))
        with self.assertRaisesRegex(ValueError, 'qualified'):
            c.submit('single_point')

    def test_cap_before_submission(self):
        c = self.start(2399)
        with self.assertRaisesRegex(ValueError, 'waiting for your answer to question'):
            c.submit('minimum')
        self.assertEqual(c.budget()['reserved'], 0)
        self.assertFalse((c.transport.remote / 'jobs').exists())

    def test_spend_counts_at_admission(self):
        c = self.start(2400)
        self.finish('minimum')
        with self.assertRaisesRegex(ValueError, 'waiting for your answer to question'):
            c.submit('single_point')

    def test_outstanding_and_late_accounting(self):
        c = self.start(2500)
        attempt = self.finish('minimum', ['missing_accounting'])['attempt']
        self.assertEqual(c.budget()['reserved'], 2400)
        with self.assertRaisesRegex(ValueError, 'waiting for running calculations to settle'):
            c.submit('single_point')
        (c.transport.remote / 'jobs' / attempt / 'accounting.ready').touch()
        c.poll(attempt)
        c.poll(attempt)
        self.assertEqual(c.budget()['spent'], 72)
        self.assertNotIn('questions',c.job_status())
        self.assertEqual(c.submit('single_point')['state'], 'RUNNING')

    def test_existing_ledger_preserves_identity_reservation_and_evidence(self):
        c = self.start()
        a = c.submit('minimum', ['lost_reply'])['attempt']
        with closing(sqlite3.connect(c.ledger.path)) as db, db:
            original = db.execute('SELECT * FROM attempts').fetchone()
            db.execute('DROP TABLE watch_stop')
            db.execute('DROP TABLE status_errors')
            db.execute('ALTER TABLE events DROP COLUMN detail')
            db.execute('DROP TABLE comparison_refs')
            db.execute(ATTEMPTS.replace('CREATE TABLE attempts(', 'CREATE TABLE legacy(')
                       .replace('task TEXT NOT NULL', 'task TEXT UNIQUE NOT NULL'))
            db.execute('INSERT INTO legacy SELECT * FROM attempts')
            db.execute('DROP TABLE attempts')
            db.execute('ALTER TABLE legacy RENAME TO attempts')
            db.execute('ALTER TABLE decisions DROP COLUMN recorded_at')
            db.execute('ALTER TABLE events DROP COLUMN launched')
            db.execute('ALTER TABLE events DROP COLUMN updated')
            db.execute('DROP INDEX question_event')
            db.execute('ALTER TABLE events DROP COLUMN question')
            db.execute('DROP INDEX request_event')
            db.execute('ALTER TABLE events DROP COLUMN request')
            db.execute('DROP TABLE requests')
            db.execute('PRAGMA user_version=1')
        with c.ledger.transaction() as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 7)
            self.assertIsNone(db.execute('SELECT recorded_at FROM decisions').fetchone()[0])
            self.assertEqual(tuple(db.execute('SELECT * FROM attempts').fetchone()), original)
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
        self.assertEqual(c.submit('minimum')['attempt'], a)
        c.transport.advance(18)
        self.assertEqual(c.poll(a)['comparison'], 'PASS')
        self.assertEqual(c.budget()['spent'], 72)

    def test_lost_reply_no_resubmission(self):
        c = self.start()
        a = c.submit('minimum', ['lost_reply'])
        self.assertEqual(a['state'], 'UNCERTAIN')
        with self.assertRaisesRegex(ValueError, 'no recorded verdict'):
            c.decide(a['attempt'], 'minimum', 'retry', 'Missing scheduler reply')
        self.assertEqual(c.submit('minimum')['attempt'], a['attempt'])
        self.assertEqual(c.poll(a['attempt'])['state'], 'RUNNING')
        self.assertEqual(len(list((c.transport.remote / 'jobs').iterdir())), 1)
        c.transport.advance(18)
        self.assertEqual(c.poll(a['attempt'])['verdict'], 'PASS')

    def test_failed_job_has_cost_and_blocks_successor(self):
        c = self.start()
        result = self.finish('minimum', ['job_fails'])
        self.assertEqual((result['state'], result['verdict']), ('FAILED', 'HOLD'))
        self.assertEqual(c.budget()['spent'], 72)
        with self.assertRaisesRegex(ValueError, 'no measured difference'):
            c.decide(result['attempt'], 'comparison', 'explained-difference', 'No Gaussian measurements')
        with self.assertRaisesRegex(ValueError, 'qualified'):
            c.submit('single_point')

    def test_retry_waits_for_accounting_and_stays_within_task_limit(self):
        self.check_retry_accounting_and_limit(self.start(), 'HOLD')

    def test_scientific_retry_waits_for_accounting_and_stays_within_task_limit(self):
        # A progressing optimization reaches a new geometry at each step limit.
        raw = (EXAMPLE/'minimum.fixture').read_bytes().split(b'Stationary point found.')[0]
        for n, coordinate in [(2,b'0.663820'),(3,b'0.664020')]:
            (self.root.parent/f'minimum.{n}.log').write_bytes(raw.replace(b'0.663620',coordinate)
                                                             + b'Number of steps exceeded\n')
        self.check_retry_accounting_and_limit(self.retry_project(), 'RETRY')

    def check_retry_accounting_and_limit(self, c, expected):
        failed = self.finish('minimum', ['job_fails', 'missing_accounting'])['attempt']
        self.assertEqual(c.submit('minimum')['attempt'], failed)
        with self.assertRaisesRegex(ValueError, 'does not apply'):
            c.decide(failed, 'minimum', 'explained-difference', 'an explanation')
        note = c.decide(failed, 'minimum', 'retry', 'Investigated failed run')
        self.assertFalse(note['pilot_accepted'])
        with self.assertRaisesRegex(ValueError, 'settled'):
            c.submit('minimum')
        (c.transport.remote / 'jobs' / failed / 'accounting.ready').touch()
        c.poll(failed)
        with ThreadPoolExecutor(2) as pool:
            attempts = list(pool.map(lambda _: c.submit('minimum', ['job_fails']), range(2)))
        self.assertNotEqual(failed, attempts[0]['attempt'])
        self.assertEqual(attempts[0]['attempt'], attempts[1]['attempt'])
        c.transport.advance(18)
        second = c.poll(attempts[0]['attempt'])
        self.assertEqual(second['verdict'], expected)
        c.decide(second['attempt'], 'minimum', 'retry', 'Retry after settlement')
        third = self.finish('minimum', ['job_fails'])
        c.decide(third['attempt'], 'minimum', 'retry', 'Review attempt limit')
        with self.assertRaisesRegex(ValueError, 'attempt limit'):
            c.submit('minimum')
        self.assertEqual(c.budget()['spent'], 216)
        with c.ledger.transaction() as db:
            decision = db.execute('SELECT * FROM decisions WHERE id=?', (note['decision'],)).fetchone()
            self.assertEqual((decision['scope'], decision['actor']), (failed, 'lead'))
            self.assertIn(digest((c.root / 'gates' / (failed + '.json')).read_bytes()),
                          json.loads(decision['evidence']))

    def test_retry_reserves_with_spend_and_rejects_unsupported_decisions(self):
        self.check_retry_reservation(self.start(2400))

    def test_scientific_retry_reserves_with_spend(self):
        self.check_retry_reservation(self.retry_project(2400))

    def check_retry_reservation(self, c):
        a = self.finish('minimum', ['job_fails'])['attempt']
        with self.assertRaisesRegex(ValueError, 'written reason'):
            c.decide(a, 'minimum', 'retry', ' ')
        c.decide(a, 'minimum', 'retry', 'Reviewed failure')
        with self.assertRaisesRegex(ValueError, 'waiting for your answer to question'):
            c.submit('minimum')
        self.assertEqual(c.budget()['reserved'], 0)

    def test_scheduler_repeat_uses_last_input_and_requires_scheduler_only_reasons(self):
        (self.root.parent/'minimum.2.log').write_bytes(b'Error termination of stand-in job.\n')
        (self.root.parent/'minimum.3.log').write_bytes(b'Wrong number of Negative eigenvalues: Desired= 1 Actual= 2\n')
        c = self.retry_project()
        first = self.finish('minimum', ['job_fails'])
        self.assertEqual(first['verdict'], 'RETRY')
        c.decide(first['attempt'], 'minimum', 'retry', 'Reached the step limit')
        second = self.finish('minimum', ['job_fails'])
        self.assertEqual(second['verdict'], 'HOLD')
        with self.assertRaisesRegex(ValueError, 'eligible recipe'):
            c.decide(second['attempt'], 'minimum', 'retry', 'Empty recovery selection', {})
        c.decide(second['attempt'], 'minimum', 'retry', 'Repeat after the scheduler failure')
        third = self.finish('minimum', ['job_fails'])
        decks = [(self.root/'runs'/r['attempt']/'input.gjf').read_bytes() for r in (first,second,third)]
        self.assertNotEqual(decks[0], decks[1])
        self.assertEqual(decks[1], decks[2])
        gate = read_json(self.root/'gates'/(third['attempt']+'.json'))
        self.assertEqual(gate['reasons'], ['scheduler_failed','wrong_eigenvalues'])
        with self.assertRaisesRegex(ValueError, 'eligible recipe'):
            c.decide(third['attempt'], 'minimum', 'retry', 'Repeat despite the Gaussian diagnostic')

    def test_close_and_report_held_attempt(self):
        c = self.start()
        a = self.finish('minimum', ['job_fails'])['attempt']
        close = c.decide(a, 'minimum', 'close', 'Ended this branch')
        self.assertEqual(c.decide(a, 'minimum', 'close', 'Ended this branch'), close)
        with self.assertRaisesRegex(ValueError, 'already recorded'):
            c.decide(a, 'minimum', 'retry', 'Conflicting decision')
        with self.assertRaisesRegex(ValueError, 'already recorded'):
            c.decide(a, 'minimum', 'close', 'Conflicting reason')
        self.assertEqual(c.submit('minimum')['attempt'], a)
        write(c)
        self.assertIn('Ended this branch', (c.root / 'results/report.md').read_text(encoding='utf-8'))
        with self.assertRaisesRegex(ValueError, 'qualified'):
            c.submit('single_point')

    def test_partial_transfer_is_recoverable(self):
        c = self.start()
        r = self.finish('minimum', ['partial_transfer'])
        self.assertEqual(r['collection'], 'pending')
        self.assertFalse((c.root / 'runs' / r['attempt'] / 'output.log').exists())
        self.assertEqual(c.poll(r['attempt'])['verdict'], 'PASS')
        self.assertEqual(c.budget()['spent'], 72)

    def test_cancel_own_active_job(self):
        c = self.start()
        a = c.submit('minimum')['attempt']
        c.transport.advance(3)
        with c.ledger.transaction() as db:
            row = db.execute('SELECT * FROM attempts').fetchone()
        for key in ('project', 'account', 'site', 'owner', 'workdir', 'intent'):
            ident = json.loads(row['identity'])
            ident[key] += 'other'
            with self.assertRaises(ValueError):
                c.transport.cancel(ident, row['scheduler_id'], 'test')
        with self.assertRaises(ValueError):
            c.transport.cancel(json.loads(row['identity']), 'different', 'test')
        self.assertEqual(c.cancel(a, 'stop simulation')['state'], 'CANCELLED')
        self.assertEqual(c.budget()['spent'], 12)

    def test_racing_submission_and_claim_ownership(self):
        c = self.start()
        with ThreadPoolExecutor(2) as ex:
            attempts = list(ex.map(c.submit, ['minimum', 'minimum']))
        self.assertEqual(len({r['attempt'] for r in attempts}), 1)
        a = attempts[0]['attempt']
        token = c.ledger.claim(a)
        self.assertIsNone(c.ledger.claim(a))
        with c.ledger.transaction() as db:
            with self.assertRaisesRegex(ValueError, 'stale'):
                c.ledger.require_claim(db, a, token + 'x')

    def test_tampered_parent_blocks_single_point(self):
        c = self.start()
        m = self.finish('minimum')
        (c.root / 'runs' / m['attempt'] / 'output.log').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            c.submit('single_point')
