"""Read finished tables, qualified logs and verdicts without opening their ledgers."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest

from agentdft.codes.gaussian16.inputs import job_roles
from agentdft.codes.gaussian16.parser import parse
from agentdft.energy.checks import frequency_values, job_level, level_test
from agentdft.energy.pathway import duplicate_rows
from agentdft.gates import evaluate
from agentdft.io import DATA, digest, read_json
from tests.private.test_cross_check import MANIFEST, listing


def table_checks(root, rules):
    plan = read_json(root/'plan/plan.json')
    table = read_json(root/'results/energy-table.json')
    states = {s['id']: s for s in table['states']}
    jobs, frequencies = [], {}
    for state in states.values():
        if state['status'] != 'verified':
            continue
        for kind in ('frequency', 'single_point', 'stability'):
            evidence = state['evidence'].get(kind)
            if not evidence:
                continue
            attempt = evidence['attempt']
            raw = (root/'runs'/attempt/'output.log').read_bytes()
            if digest(raw) != evidence['log_sha256']:
                raise AssertionError('stored energy evidence changed')
            steps = parse(raw)
            name = evidence.get('job') or state['small_job' if kind == 'frequency' else 'sp_job']
            jobs.append(dict(state=state['id'], job=name, attempt=attempt, kind=kind, **job_level(steps)))
            if kind == 'frequency':
                frequencies[state['id']] = frequency_values(steps[-1])
    with (root/'plan'/plan['energy']['differences_file']).open(encoding='utf-8-sig', newline='') as stream:
        pairs = duplicate_rows(plan, list(csv.DictReader(stream)), states, frequencies, rules['duplicates'])
    return pairs, level_test(rules['level'], jobs)


def minimum_checks(root):
    plan = read_json(root/'plan/plan.json')
    protocol = read_json(root/'plan/protocol.json')
    history = read_json(root/'results/energy-table.json')['verdict_history']
    jobs = {entry['attempt']: entry['job'] for entry in history}
    with TemporaryDirectory() as tmp:
        rules = Path(tmp)/'rules'
        shutil.copytree(root/'plan/rules', rules)
        for name in ('minimum.json', 'bonded_radii.json'):
            shutil.copyfile(DATA/'references/gates'/name, rules/name)
        for gate in (root/'gates').glob('*.json'):
            old = read_json(gate)
            if (old['gate'], old['disposition']) != ('minimum', 'PASS'):
                continue
            key = jobs[gate.stem]
            run = root/'runs'/gate.stem
            yield evaluate('minimum', (run/'output.log').read_bytes(), plan, protocol,
                           input_bytes=(run/'input.gjf').read_bytes(), gate_dir=rules,
                           roles=job_roles(plan['jobs'][key], plan, key))


@unittest.skipUnless(MANIFEST.is_file(), 'private finished-project manifest is unavailable')
class FinishedChecks(unittest.TestCase):
    def setUp(self):
        self.projects = [Path(p) for p in read_json(MANIFEST)['projects'].values()]
        self.assertEqual(len(self.projects), 5)
        for root in self.projects:
            before = listing(root)
            self.addCleanup(lambda r=root, b=before: self.assertEqual(listing(r), b))

    def test_table_checks(self):
        total = 0
        duplicates = []
        owners = 0
        rules = read_json(DATA/'references/energy.json')
        for root in self.projects:
            pairs, level = table_checks(root, rules)
            with self.subTest(comparison='level', project=self.projects.index(root)+1):
                self.assertEqual((level['result'], level['build'], level['date'], level['missing_build']),
                                 ('SAME', 'ES64L-G16RevC.01', '3-Jul-2019', []))
            lowest = [p for p in pairs if p['set'] == 'lowest_of']
            self.assertTrue(all(p['result'] in ('DISTINCT', 'DUPLICATE') for p in lowest))
            total += len({frozenset(p['pair']) for p in lowest})
            hits = [frozenset(p['pair']) for p in pairs if p['result'] == 'DUPLICATE']
            owners += bool(hits)
            duplicates.extend(hits)
        self.assertEqual((total, owners), (21, 1))
        self.assertCountEqual(duplicates, [frozenset(('endo_irc', 'endo_c1')), frozenset(('exo_irc', 'exo_c1'))])

    def test_passing_minima(self):
        bonds, contacts = [], []
        for index, root in enumerate(self.projects, 1):
            with self.subTest(project=index):
                count = 0
                for result in minimum_checks(root):
                    self.assertEqual((result['revision'], result['disposition']), (3, 'PASS'), result['reasons'])
                    check, = [c for c in result['checks'] if c['check'] == 'bonded definition']
                    self.assertTrue(check['ok'])
                    cases = check['value']
                    if cases['longest_planned']:
                        bonds.append(cases['longest_planned']['ratio'])
                    if cases['closest_unplanned']:
                        contacts.append(cases['closest_unplanned']['ratio'])
                    count += 1
                self.assertGreater(count, 0)
        self.assertEqual(round(100 * max(bonds)), 94)
        self.assertEqual(round(100 * min(contacts)), 132)
