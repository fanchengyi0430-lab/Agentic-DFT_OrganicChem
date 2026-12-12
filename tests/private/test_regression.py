"""Replay recorded verdicts using local, unpublished plan and log evidence."""
import hashlib
import unittest
from pathlib import Path

from agentdft.gates import evaluate
from agentdft.io import read_json
from tests import ROOT

FIXTURES = ROOT / 'private-fixtures'
INDEX = FIXTURES / 'index.json'


def replay(entry, case):
    parent = entry.get('parent')

    def verified(path):
        raw = Path(path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry['sha256'][path]:
            raise ValueError('Regression log differs from its indexed digest')
        return raw

    options = dict(roles=case['roles'], parent_attempt=entry.get('parent_attempt'))
    if entry.get('input_deck'):
        options['input_bytes'] = verified(entry['input_deck'])
    if parent and entry['kind'] != 'irc':
        options['parent_raw'] = verified(parent)
    if entry['kind'] == 'irc':
        options['directions'] = {f'{i+1} {attempt}': verified(path) for i, (attempt, path) in
                                 enumerate(zip(entry['direction_attempts'], entry['directions'], strict=True))}
    raw = verified(entry.get('ts_log', entry['log']))
    return evaluate(entry['kind'], raw, case['plan'], case['protocol'], **options)


def recorded_test(entry, case, index):
    def check():
        result = replay(entry, case)
        expected = entry['recorded']
        if entry['kind'] == 'same_minimum':
            outcome = entry['source_result']
            unittest.TestCase().assertEqual(result['measurements'].get('outcome'), outcome, (index, result['reasons']))
            expected = {'SAME': 'PASS', 'DISTINCT': 'HOLD'}[outcome]
        if 'expected_difference' in entry:
            known = entry['expected_difference']
            unittest.TestCase().assertTrue(known['cause'])
            unittest.TestCase().assertEqual(known['class'], 'unexpressed_ring_label')
            unittest.TestCase().assertEqual(result['disposition'], 'ERROR')
            unittest.TestCase().assertCountEqual(result['reasons'], known['reasons'])
            failed = [c for c in result['checks'] if not c['ok']]
            if entry['kind'] == 'minimum' and result['revision'] >= 3:
                # These historical fixtures predate the second connectivity line.
                # Its failing pairs in these cases are exactly the already recorded contacts.
                expected_pairs = [p['pair'] for c in known['failed']
                                  if c['check'] == 'intended bonds and nonbonded contacts'
                                  for p in c['value']['failing_pairs']]
                new = [c for c in failed if c['check'] == 'bonded definition']
                unittest.TestCase().assertCountEqual([p['pair'] for c in new for p in c['value']['failing_pairs']],
                                                     expected_pairs)
                failed = [c for c in failed if c['check'] != 'bonded definition']
            unittest.TestCase().assertCountEqual(failed, known['failed'])
            return
        if expected in ('ESCALATE', 'USER_OK_NEEDED'):
            expected = 'HOLD'
        unittest.TestCase().assertEqual(result['disposition'], expected, (index, entry['kind'], result['reasons']))
    return unittest.FunctionTestCase(check, description=f"Recorded {entry['kind']} case {index}")


def load_tests(loader, tests, pattern):
    if not INDEX.exists():
        def unavailable():
            raise unittest.SkipTest('Private regression needs private-fixtures/index.json.')
        return unittest.TestSuite([unittest.FunctionTestCase(unavailable)])
    cases = read_json(FIXTURES / 'roles.json')
    return unittest.TestSuite(recorded_test(e, cases.get(e.get('role_key')), i)
                              for i, e in enumerate(read_json(INDEX), 1))
