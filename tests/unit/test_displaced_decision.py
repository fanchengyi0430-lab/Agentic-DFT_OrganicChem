"""Exercise the step decision with an in-memory verdict index and bound attempt histories."""
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import Mock, patch

from agentdft.controller import displacement
from agentdft.io import DATA, digest, encoded, read_json


class DisplacedDecisionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE decisions(actor, question, scope, decision, evidence);
            CREATE TABLE verdict_refs(attempt);
        """)
        example = DATA/'examples/ts-pilot'
        self.ctrl = Mock(root=Path('.'), plan=read_json(example/'plan.json'))
        self.ctrl.jobs = self.ctrl.plan['jobs']
        self.ctrl.ledger.decision.return_value = 'decision'
        self.table = read_json(DATA/'references/recovery.json')
        self.files = {
            Path('runs/ts1/output.log'): (example/'replay/ts.2.log').read_bytes(),
            Path('plan/rules/irc.json'): (DATA/'references/gates/irc.json').read_bytes(),
            Path('runs/f1/input.gjf'): b'# IRC=(Forward,MaxPoints=80,StepSize=10)',
            Path('runs/f2/input.gjf'): b'# IRC=(Forward,MaxPoints=40,StepSize=5)',
            Path('runs/f1/output.log'): b' Error termination',
            Path('runs/f2/output.log'): b' Error termination',
            Path('runs/r1/output.log'): b' Error termination',
        }
        self.ctrl.ledger.verified.side_effect = lambda db, p: (encoded(self.table) if p == Path('plan/recovery.json')
                                                              else self.files[p])
        self.records = dict(ts=dict(attempt='ts1', passed=True), irc_f=dict(attempt='f2'), irc_r=dict(attempt='r1'))
        self.ctrl._records.return_value = self.records
        def row(ident):
            return dict(id=ident, parent='ts1', collected=True, spent=100, state='COMPLETED')
        self.attempts = dict(irc_f=[row('f1'), row('f2')], irc_r=[row('r1')])
        self.ctrl._attempts.side_effect = lambda db, key: self.attempts[key]
        self.gates = {ident: dict(disposition='RETRY', retry_code='irc_direction', reasons=['irc_incomplete'],
                                  measurements={'sides': []}, checks=[]) for ident in ('f1', 'f2')}
        self.gates['r1'] = dict(disposition='HOLD', reasons=['irc_direction'], checks=[],
                                measurements={'sides': [dict(side='reactant')]})
        self.ctrl._verdict.side_effect = lambda db, ident, gate: (self.gates[ident], digest(encoded(self.gates[ident])))
        self.db.executemany('INSERT INTO verdict_refs VALUES(?)', [(k,) for k in self.gates])
        self.db.executemany("INSERT INTO decisions VALUES('reviewer','Job checkpoint',?,'agree','[]')",
                            [(k,) for k in self.attempts])
        first = dict(decision='retry', evidence=json.dumps([{'recovery': {'recipe': 'irc_direction'}}]))
        self.ctrl._lead.side_effect = lambda db, ident, gate: first if ident == 'f1' else None

    def select(self):
        return displacement.select(self.ctrl, self.db, 'f2', 'irc_f', {'recipe': 'displaced_ends'}, 'Downhill.')

    def refused(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.select()
        self.ctrl.ledger.decision.assert_not_called()

    def test_acceptance_binds_inputs_and_both_verdict_histories(self):
        self.assertEqual(self.select()['settled'], ['irc_f', 'irc_r'])
        detail, = self.ctrl.ledger.decision.call_args.args[3]
        self.assertEqual(detail['ts_attempt'], 'ts1')
        self.assertEqual(detail['log_sha256'], digest(self.files[Path('runs/ts1/output.log')]))
        self.assertEqual(detail['recovery_sha256'], digest(encoded(self.table)))
        self.assertEqual((detail['amplitude'], len(detail['pairs'])), (0.3, 2))
        for attempts in detail['directions'].values():
            for a in attempts:
                self.assertEqual(a['verdict_sha256'], digest(encoded(self.gates[a['attempt']])))

    def test_revision_8_even_with_recipe_present(self):
        self.table['revision'] = 8
        self.refused('revision 9')

    def test_parent_must_pass(self):
        self.records['ts']['passed'] = False
        self.refused('passed parent transition state')

    def test_parent_must_supply_mode(self):
        self.files[Path('runs/ts1/output.log')] = b'No frequency data'
        self.refused('exactly one imaginary mode')

    def test_chosen_direction_requires_short_retry(self):
        self.files[Path('runs/f2/input.gjf')] = self.files[Path('runs/f1/input.gjf')]
        self.refused('short_direction route')
        self.attempts['irc_f'].pop(0)
        self.refused('chosen direction needs two')

    def test_partner_must_be_settled(self):
        row = self.attempts['irc_r'][0]
        for state in ('RUNNING', 'PENDING'):
            row['state'] = state
            self.refused('not terminal')
        row['state'] = 'COMPLETED'
        self.gates['r1'] = self.gates['f1']
        self.refused('partner must have exhausted')
        self.gates['r1'] = dict(disposition='HOLD', reasons=['scheduler_failed'], checks=[], measurements={})
        self.refused('partner must have exhausted')

    def test_bad_attempt_at_any_position_refuses(self):
        for ident in self.gates:
            for reason in displacement.UNSAFE:
                with patch.dict(self.gates[ident], reasons=[reason]):
                    self.refused(reason)
        measures = self.gates['f1']['measurements']
        measures['sides'] = [dict(side='reactant')]
        self.refused('wrong side')
        measures['sides'].append(dict(side='product'))
        self.refused('both sides')

    def test_short_points_on_the_same_side_as_the_completed_partner(self):
        replay = DATA/'examples/ts-pilot/replay/irc_r.1.log'
        lines = replay.read_bytes().splitlines(keepends=True)
        end = next(i for i, line in enumerate(lines) if b'Point Number:   4 ' in line)
        self.files[Path('runs/f1/output.log')] = b''.join(lines[:end+1])
        self.refused('wrong side')

    def test_side_votes_must_agree(self):
        self.ctrl.plan['steps'][0]['forming'].append([3, 4])
        self.refused('displaced_sides_ambiguous')

    def test_exactly_one_unattempted_end_per_side(self):
        jobs = self.ctrl.jobs
        with patch.dict(self.records, ave_irc_min=dict(count=1)):
            self.refused('unattempted end')
        with patch.dict(jobs, extra=jobs['ave_irc_min']):
            self.refused('exactly one')
        del jobs['ave_irc_min']
        self.refused('exactly one')

    def test_step_limit_includes_partner_decisions(self):
        self.db.execute("INSERT INTO decisions VALUES('lead',?,'claisen','displaced_ends',?)",
                        (displacement.QUESTION, json.dumps([{'step': 'claisen'}])))
        self.refused('already been used')
