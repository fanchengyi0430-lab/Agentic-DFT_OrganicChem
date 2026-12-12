import itertools
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import UUID

from agentdft.controller import Controller
from agentdft.energy.diagram import review_digest
from agentdft.io import digest, encoded, publish, read_json
from agentdft.verify import load_packages
from tests.sim.test_ts_pilot_example import ENDS, EXAMPLE, SHAPES
from tests.support import ProjectCase


def rehearse(case):
    identifiers = itertools.count(1)
    case.enterContext(patch('agentdft.ledger.uuid4', side_effect=lambda: UUID(int=next(identifiers))))
    run = case.command

    def advance():
        run('sim', 'advance', '--seconds', 6000)
        run('resume')

    def submit(job, *args):
        return run('cluster', 'submit', '--job', job, *args)['attempt']

    def note(name, text):
        path = case.root.parent / name
        path.write_text(text, encoding='utf-8')
        return path

    run('project', 'init', '--plan', EXAMPLE/'plan.json', '--site', EXAMPLE/'rehearsal-site.toml',
        '--replay-dir', EXAMPLE/'replay')
    submit('guess')
    advance()
    held = submit('ts', '--fault', 'job_fails')
    advance()
    run('decide', '--attempt', held, '--verdict', 'transition_state', '--kind', 'retry',
        '--reason-file', note('reason.txt', 'Restart from the third optimization step with a smaller step.'),
        '--recovery-file', note('recovery.json', '{"recipe":"ts_search","step":3}'))
    submit('ts')
    advance()
    for jobs in [('irc_f', 'irc_r'), ENDS]:
        for job in jobs:
            run('job', 'review', '--job', job, '--reason-file', note('review.txt', 'AGREE\nReplay checkpoint.'))
        for job in jobs:
            submit(job)
        advance()
    for job in (*SHAPES, 'ts_sp', 'ave_irc_sp', 'pent_irc_sp'):
        submit(job)
    advance()
    advance()
    ctrl = Controller(case.root)
    with ctrl.ledger.transaction() as db:
        db.execute("UPDATE decisions SET recorded_at='2026-11-22 12:00:00'")
    return ctrl


class ClaisenCrossCheck(ProjectCase):
    @classmethod
    def setUpClass(cls):
        try:
            load_packages()
        except ValueError as exc:
            raise unittest.SkipTest(str(exc)) from exc

    def test_replay_and_publications(self):
        ctrl = rehearse(self)
        results = self.root/'results'
        check_path = results/'cross-check.json'
        report = results/'report.md'

        def packet():
            return Path(self.command('review', 'packet', '--table')['packet'])

        self.command('energies')
        table_bytes = (results/'energy-table.json').read_bytes()
        self.command('report')
        plain_packet = packet()
        # Deterministic report and packet before requesting the optional cross-check.
        self.assertEqual(digest(report.read_bytes()), 'a7c8d37c12e50500eabe734e911fb5f06488c30164c822e9aa256f6a4dff10b7')
        self.assertEqual(digest((plain_packet/'manifest.json').read_bytes()),
                         '886840ba483ac9e20974abea75b1b85e36e4cc7d3cbd1949f93ff97eff36c696')
        self.assertEqual(digest((plain_packet/'REVIEW.md').read_bytes()),
                         '2b0d701d301e360fd1a2df4e79a315307870a92e42d677fbfa646af84f10348c')
        self.assertFalse(check_path.exists())

        check = self.command('energies', '--cross-check')['cross_check']
        self.assertEqual(self.lead('energies', '--cross-check')['cross_check'], check)
        self.assertEqual(check, dict(result='AGREE', agree=8, differ=0, not_checked=0))
        self.assertEqual((results/'energy-table.json').read_bytes(), table_bytes)
        result = read_json(check_path)
        self.assertEqual(result['table_sha256'], review_digest(read_json(results/'energy-table.json')))
        self.assertEqual(len(result['states']), 8)
        self.assertTrue(all(row['result'] == 'AGREE' for row in result['states']))
        with ctrl.ledger.reading() as db:
            self.assertEqual(ctrl.ledger.verified(db, results/'energy-table.json'), table_bytes)
            self.assertEqual(ctrl.ledger.verified(db, check_path), check_path.read_bytes())
            self.assertEqual((self.root/'archive'/digest(check_path.read_bytes())).read_bytes(), check_path.read_bytes())

        self.command('report')
        text = report.read_text(encoding='utf-8')
        self.assertLess(text.index('## Ordered paths'), text.index('## Independent check'))
        self.assertLess(text.index('## Independent check'), text.index('## Conventions'))
        self.assertIn('Overall AGREE (8 agree', text)
        folder = packet()
        with ctrl.ledger.reading() as db:
            for name in ('energy-table.json', 'report.md', 'state-energies.csv', 'differences.csv', 'cross-check.json'):
                self.assertEqual(ctrl.ledger.verified(db, results/name), (results/name).read_bytes())
        self.assertEqual((folder/'results/cross-check.json').read_bytes(), check_path.read_bytes())
        brief = (folder/'REVIEW.md').read_text(encoding='utf-8')
        self.assertIn('Overall AGREE', brief)
        self.assertIn("inspect that state's output", brief)
        manifest = read_json(folder/'manifest.json')
        self.assertEqual(manifest['review_digest'], read_json(plain_packet/'manifest.json')['review_digest'])
        self.assertIn(dict(path='results/cross-check.json', size=check_path.stat().st_size,
                           sha256=digest(check_path.read_bytes())), manifest['files'])
        agreed_bytes = check_path.read_bytes()

        # Publish two artificial check records through the ledger to exercise the report's warning and age checks.
        def replace_check():
            with ctrl.ledger.transaction() as db:
                publish(check_path, encoded(result))
                ctrl.ledger.artifact(db, check_path, 'publication', archive=True)
        result.update(result='DIFFERENT', counts=dict(agree=7, differ=1, not_checked=0))
        row = result['states'][0]
        row.update(result='DIFFERENT', error='reader failed to parse the file')
        replace_check()
        self.command('report')
        self.assertIn(row['name']+' — independent check DIFFERENT. reader failed', report.read_text(encoding='utf-8'))
        result['table_sha256'] = '0'*64
        replace_check()
        self.command('report')
        text = report.read_text(encoding='utf-8')
        self.assertNotIn('## Independent check', text)
        self.assertIn('independent check is out of date and was left out', text)
        self.assertEqual((packet()/'manifest.json').read_bytes(), (plain_packet/'manifest.json').read_bytes())

        # Previously archived bytes still need an explicit republication to become current.
        stale_bytes = check_path.read_bytes()
        check_path.write_bytes(agreed_bytes)
        with ctrl.ledger.reading() as db, self.assertRaisesRegex(ValueError, 'artifact fingerprint mismatch'):
            ctrl.ledger.verified(db, check_path)
        check_path.write_bytes(stale_bytes)
        self.command('energies', '--cross-check')
        self.assertEqual((packet()/'results/cross-check.json').read_bytes(), agreed_bytes)
