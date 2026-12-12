"""Claisen replay with two early corrector stops and displaced starting decks."""
import importlib.util
from pathlib import Path
import re
import shutil

from agentdft.codes.gaussian16.parser import displaced_geometries, displacement_side
from agentdft.controller import Controller
from agentdft.energy.diagram import DISPLACEMENT_LABEL
from agentdft.io import digest, read_json
from agentdft.project import initialize
from agentdft.review import build_packet, record
from tests.sim.test_ts_pilot_example import ENDS, EXAMPLE, SHAPES
from tests.support import ProjectCase


class DisplacedClaisen(ProjectCase):
    def setup_replay(self, both=False, high=False):
        replay = self.root.parent/'replay'
        shutil.copytree(EXAMPLE/'replay', replay)
        for job in (('irc_f', 'irc_r') if both else ('irc_f',)):
            first = replay/(job+'.1.log')
            lines = first.read_bytes().splitlines(keepends=True)
            end = next(i for i, line in enumerate(lines) if re.match(rb' *Point Number: *4 ', line))
            stop = next(i for i, line in enumerate(lines) if b'Maximum number of corrector steps exceded' in line)
            early = b''.join(lines[:end+1]+lines[stop:])
            first.write_bytes(early)
            (replay/(job+'.2.log')).write_bytes(early.replace(b'MaxPoints=80', b'MaxPoints=40')
                                                .replace(b'StepSize=10', b'StepSize=5'))
        if high:
            path = replay/(ENDS[0]+'.1.log')
            path.write_bytes(path.read_bytes().replace(b'-270.', b'-269.'))
        initialize(self.root, EXAMPLE/'rehearsal-site.toml', plan_path=EXAMPLE/'plan.json', replay_dir=replay)
        self.ctrl = Controller(self.root)
        self.assertEqual(self.finish('guess')['verdict'], 'PASS')
        held = self.finish('ts', ['job_fails'])
        self.ctrl.decide(held['attempt'], 'transition_state', 'retry', 'Restart at step three.',
                         dict(recipe='ts_search', step=3))
        self.ts = self.finish('ts')['attempt']
        for job in ('irc_f', 'irc_r'):
            self.ctrl.review_checkpoint(job, 'AGREE')
        if not both:
            self.awaiting = self.finish('irc_r', ['job_fails'] if high else ())
            self.assertIn('qualification', self.awaiting)
        for job in (('irc_r', 'irc_f') if both else ('irc_f',)):
            first = self.finish(job, ['job_fails'])
            self.assertEqual(first['verdict'], 'RETRY')
            self.ctrl.decide(first['attempt'], 'irc', 'retry', 'Use the short step.')
            last = self.finish(job, ['job_fails'])
            self.assertEqual(last['verdict'], 'RETRY')
        self.last = last['attempt']

    def replace(self):
        recipe, reason = (self.root.parent/n for n in ('choice.json', 'reason.txt'))
        recipe.write_text('{"recipe":"displaced_ends"}')
        reason.write_text('Both short paths moved the reacting bonds downhill in one sense.')
        return self.lead('decide', '--kind', 'retry', '--verdict', 'irc', '--attempt', self.last,
                         '--reason-file', reason, '--recovery-file', recipe)

    def finish_ends(self):
        status = self.ctrl.job_status()
        for key in ('irc_f', 'irc_r'):
            self.assertEqual(status['jobs'][key], 'replaced by displacement')
            self.assertTrue(self.ctrl.submit(key)['reused'])
        packet = Path(build_packet(self.ctrl, 'job', ENDS)['packet'])
        self.assertIn('Check four things', (packet/'REVIEW.md').read_text(encoding='utf8'))
        info, = (packet/'displacement').glob('*.json')
        decision = read_json(info)
        for key, attempts in decision['directions'].items():
            for i, a in enumerate(attempts, 1):
                self.assertEqual(digest((packet/'jobs'/key/str(i)/'check.json').read_bytes()), a['verdict_sha256'])
        record(self.ctrl, packet, 'AGREE\nBoth starts have the expected reacting-bond changes.')
        raw = (self.root/'runs'/self.ts/'output.log').read_bytes()
        geometries, freq = displaced_geometries(raw, 0.3)
        plus, _ = displacement_side(geometries, self.ctrl.plan['steps'][0])
        for key in ENDS:
            side = self.ctrl.jobs[key]['input']['side']
            sense = 'plus' if side == plus else 'minus'
            ident = self.ctrl.submit(key)['attempt']
            self.assertEqual(self.ctrl.budget()['reserved'], self.ctrl.cost(key, {}))
            deck = (self.root/'runs'/ident/'input.gjf').read_text()
            self.assertEqual([line.split() for line in deck.splitlines() if re.match(r'^[CHO] ', line)],
                             geometries[sense])
            self.ctrl.transport.advance(20)
            self.assertEqual(self.ctrl.poll(ident)['verdict'], 'PASS')
            gate = read_json(self.root/'gates'/(ident+'.json'))
            self.assertEqual(gate['measurements']['geometry_source'],
                             dict(job='ts', attempt=self.ts, recipe='displaced_ends', amplitude=0.3,
                                  side=side, sense=sense, imaginary_frequency_cm1=freq))
            self.assertTrue(self.ctrl.check_gate(ident, 'pinned')['same'])
        for job in (*SHAPES, 'ts_sp', 'ave_irc_sp', 'pent_irc_sp', *(k+'_sp' for k in SHAPES)):
            self.assertEqual(self.finish(job)['verdict'], 'PASS')
        self.command('report', '--si', '--plain-decisions')
        return read_json(self.root/'results/energy-table.json')['steps'][0]

    def test_one_completed_side(self):
        self.setup_replay()
        self.replace()
        step = self.finish_ends()
        self.assertEqual((step['status'], step['path_evidence']), ('verified', 'displacement'))
        self.assertGreater(min(step['end_drops_kcal_mol'].values()), 1)
        results = self.root/'results'
        report = (results/'report.md').read_text(encoding='utf8')
        self.assertIn('The transition state and both end minima passed their checks.', report)
        self.assertIn(DISPLACEMENT_LABEL, report)
        self.assertIn(DISPLACEMENT_LABEL, (results/'differences.csv').read_text())
        si = (results/'si/supporting-information.md').read_text(encoding='utf8')
        self.assertIn('quick reaction coordinate method', si)
        self.assertIn('Goodman, J. M.; Silva, M. A.', si)
        if importlib.util.find_spec('matplotlib'):
            self.command('diagram')
            self.assertIn(DISPLACEMENT_LABEL, (results/'energy-diagram.svg').read_text(encoding='utf8'))
        for path in results.rglob('*'):
            if path.suffix in ('.md', '.csv', '.svg'):
                text = path.read_text(encoding='utf8')
                self.assertNotRegex(text.replace(DISPLACEMENT_LABEL, ''), r'(?i)IRC[ -]end|\bconnected\b', path.name)

    def test_both_directions_exhausted(self):
        self.setup_replay(both=True)
        self.assertEqual(set(self.replace()['settled']), {'irc_f', 'irc_r'})
        with self.assertRaisesRegex(ValueError, 'already been used'):
            self.replace()
        self.assertEqual(self.finish_ends()['status'], 'verified')

    def test_displaced_ends_take_the_planned_full_reservation(self):
        self.setup_replay(both=True)
        budget = self.ctrl.budget()
        self.replace()
        self.assertEqual(self.ctrl.budget(), budget)
        status = self.ctrl.job_status()
        self.assertTrue(all(status['jobs'][key] == 'waiting for reviewer checkpoint' for key in ENDS))
        for job in ENDS:
            self.ctrl.review_checkpoint(job, 'AGREE')
        with self.ctrl.ledger.transaction() as db:
            cost = self.ctrl.cost(ENDS[0], self.ctrl._records(db))
            db.execute('UPDATE project SET cap=?', (budget['spent'] + cost - 1,))
        status = self.ctrl.job_status()
        question, = [q for q in status['questions'] if q['state'] == 'open' and q['kind'] == 'cap']
        self.assertTrue(set(ENDS).issubset(question['jobs']))
        with self.assertRaisesRegex(ValueError, 'waiting for your answer'):
            self.ctrl.submit(ENDS[0])
        self.assertEqual(self.ctrl.budget()['reserved'], 0)

    def test_high_displaced_end(self):
        self.setup_replay(high=True)
        self.replace()
        step = self.finish_ends()
        self.assertEqual((step['status'], step['cause'], step['barrier']),
                         ('unresolved', 'displaced_end_not_below_ts', None))
        self.assertTrue(self.ctrl.check_gate(self.awaiting['attempt'], 'pinned')['same'])
        self.assertLess(step['end_drops_kcal_mol']['reactant'], 0)
        table = read_json(self.root/'results/energy-table.json')
        self.assertIsNone(table['paths'][0]['highest_span'])
        self.assertEqual(table['differences'][0]['status'], 'unresolved')
