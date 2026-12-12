"""Duplicate and level decisions at their pinned thresholds and publication boundaries."""
import itertools
import shutil
import unittest
from unittest.mock import patch
from uuid import UUID

from agentdft.codes.gaussian16.parser import parse
from agentdft.energy.checks import duplicate_test, job_level, level_test
from agentdft.energy.pathway import assemble_table, duplicate_rows, terms
from agentdft.gates import Gate, _connectivity
from agentdft.io import DATA, digest, encoded, read_json
from agentdft.plan_check import inspect_plan
from agentdft.report.pathway import level_lines
from tests.support import ProjectCase


RULES = read_json(DATA/'references/energy.json')
OLD = DATA/'tests/fixtures/pass36'
VALUES = dict(electronic=-100.0, enthalpy=-99.9, free_energy=-99.95, rotational=[1., 2., 3.])
LEVEL = '#P HF/Small int=Fine SCRF=Water empiricaldispersion=GD3'
BUILD = 'ES64L-G16RevC.01'
DATE = '3-Jul-2019'


def job(state, kind='frequency', route=LEVEL, build=BUILD):
    return dict(state=state, job=state + '-' + kind, kind=kind,
                **job_level([dict(route=route, build=build, build_date=DATE)]))


class EnergyChecks(unittest.TestCase):
    def test_duplicate_limits_and_missing_quantities(self):
        for changes, expected in [({}, 'DUPLICATE'), (dict(electronic=-99.9999), 'DISTINCT'),
                                  (dict(enthalpy=-99), 'DISTINCT'), (dict(free_energy=-99), 'DISTINCT'),
                                  (dict(rotational=[1.1, 2., 3.]), 'DISTINCT'),
                                  (dict(rotational=[1.08, 2.08, 3.]), 'DISTINCT'),
                                  (dict(rotational=None), 'NOT TESTED')]:
            with self.subTest(changes=changes):
                row = duplicate_test(RULES['duplicates'], VALUES, dict(VALUES, **changes))
                self.assertEqual(row['result'], expected)
                self.assertEqual(len(row['differences']), 4)

    def test_printed_constants_and_build(self):
        raw = b'Gaussian 16:  ES64L-G16RevC.01  3-Jul-2019\nRotational constants (GHZ): 1 2 3\n'
        for suffix, expected in [(b'', [1, 2, 3]), (b'6 5 4', [6, 5, 4]), (b'4 3', None), (b'1 *** 3', None)]:
            step, = parse(raw + (b'Rotational constants (GHZ): ' + suffix if suffix else b''))
            self.assertEqual((step['build'], step['build_date']), (BUILD, DATE))
            self.assertEqual(step['rotational_constants_ghz'], expected)

    def test_level_steps_and_kinds(self):
        steps = [dict(route=LEVEL, build=BUILD, build_date=DATE), dict(route='#P Freq HF/Small')]
        a = job_level(steps)
        self.assertEqual(a, job_level([*reversed(steps), steps[0]]))
        self.assertIn(('hf/small', 'none', 'none', 'none'), a['routes'])
        jobs = [job('a'), job('b', route=LEVEL.lower()), job('a', 'single_point', '#p HF/Large')]
        self.assertEqual(level_test(RULES['level'], jobs)['result'], 'SAME')

    def test_build_plurality_tie_and_shared_job(self):
        jobs = [job(s, build=BUILD if s in 'ab' else 'other') for s in 'abcd']
        for n, marked in [(3, {'c'}), (4, set('abcd'))]:
            actual = level_test(RULES['level'], jobs[:n] + [dict(jobs[0], state='e')])
            self.assertEqual(actual['result'], 'DIFFERENT')
            expected = marked | ({'e'} if 'a' in marked else set())
            self.assertEqual({j['state'] for j in actual['differing']}, expected)

    def test_differing_single_point_withholds_relative_energy(self):
        jobs = [job(s) for s in 'abc'] + [job(s, 'single_point', '# HF/' + ('B' if s == 'c' else 'A'))
                                         for s in 'abc']
        table = self.table(jobs=jobs)
        a, b, c = table['states']
        self.assertEqual([a['status'], b['status'], c['status']], ['verified', 'verified', 'unresolved'])
        self.assertEqual(c['cause'], 'mixed_level')
        self.assertIsNone(c['delta_g'])
        self.assertIsNone(table['differences'][0]['delta_g'])
        self.assertEqual(table['effective'][0]['cause'], 'mixed_level')
        self.assertEqual([j['job'] for j in table['level']['differing']], ['c-single_point'])
        self.assertIn('differs for c.', level_lines(table)[0])

    def table(self, *, mirror=False, values=None, jobs=()):
        spec = dict(name='candidate shapes', ts_set=['a', 'b'], reactant_set=['c'])
        if mirror:
            spec['mirror_pairs'] = [['b', 'a']]
        plan = dict(energy=dict(reference_zero='a', effective_barriers=[spec]), steps=[], question='test',
                    temperature_k=298.15, pressure_atm=1)
        protocol = dict(thermochemistry={}, solvent=dict(phase='gas'))
        states = {k:dict(id=k, origin='plan', name=k, atoms=['C'], charge=0, status='verified',
                         e=-1, h=-1, g=-1, gq=-1) for k in 'abc'}
        return assemble_table(plan, protocol, RULES, {}, states, [{'name':'change', 'from':'a', 'to':'c'}],
                              {}, frequency_data=values or {}, level_jobs=jobs)

    def test_duplicate_barrier(self):
        row, = self.table(values=dict(a=VALUES, b=VALUES))['effective']
        self.assertEqual((row['cause'], row['pairs']), ('duplicate_candidates', [['a', 'b']]))
        self.assertIsNone(row['delta_g'])
        self.assertIsNone(row['delta_gq'])

    def test_declared_mirror_pair(self):
        table = self.table(mirror=True, values=dict(a=VALUES, b=VALUES))
        row, = table['effective']
        self.assertEqual(row['ts_used'], ['a', 'b'])
        self.assertAlmostEqual(row['delta_g'], -0.41068, places=4)
        self.assertEqual(row['delta_gq'], row['delta_g'])
        self.assertTrue(table['duplicates'][0]['declared'])

    def test_ensemble_expression_has_no_frequency_job_and_repeated_candidate_is_tested(self):
        spec = dict(name='set', ts_set=['a + b', 'b + a'], reactant_set=['a', 'a'])
        plan = dict(steps=[], energy=dict(effective_barriers=[spec]))
        states = {k: dict(status='verified', g=-1) for k in 'ab'}
        pairs = duplicate_rows(plan, [], states, {'a': VALUES}, RULES['duplicates'])
        self.assertEqual([(p['set'], p['result']) for p in pairs],
                         [('ts_set', 'NOT TESTED'), ('reactant_set', 'DUPLICATE')])

    def test_declared_pair_differs_or_cannot_be_tested(self):
        for other in (dict(VALUES, enthalpy=-99), {}):
            row, = self.table(mirror=True, values=dict(a=VALUES, b=other))['effective']
            self.assertEqual(row['cause'], 'mirror_pair_differs')
            self.assertIsNone(row['delta_g'])
            self.assertIsNone(row['delta_gq'])


class BondedDefinition(unittest.TestCase):
    def test_new_limit_in_minima_only(self):
        folder = DATA/'references/gates'
        for el, distance, edges, passes in [('H', 0.74, [], False), ('C', 1.85, [[1, 2]], False),
                                            ('C', 1.54, [[1, 2]], True)]:
            rows = [[el, '0', '0', '0'], [el, str(distance), '0', '0']]
            for kind, path in [('minimum', OLD), ('minimum', folder), ('scan', folder)]:
                rule = read_json(path/'minimum.json')
                gate = Gate(kind, rule['revision'])
                _connectivity(gate, rows, edges, rule, folder)
                verdict = gate.finish()
                added = kind == 'minimum' and path == folder
                self.assertEqual(len(verdict['checks']), 1 + added)
                self.assertEqual(verdict['disposition'], 'HOLD' if added and not passes else 'PASS')
                if added and not passes:
                    self.assertEqual(verdict['reasons'], ['connectivity_mismatch'])
                    case, = verdict['checks'][-1]['value']['failing_pairs']
                    self.assertEqual((case['pair'], case['distance_angstrom']), ([1, 2], distance))


class PinnedChecks(ProjectCase):
    def test_old_pilot_bytes(self):
        checkout = self.root.parent/'historical'
        shutil.copytree(DATA/'references', checkout/'references')
        for target in ('energy.json', 'gates/minimum.json'):
            shutil.copyfile(OLD/target.split('/')[-1], checkout/'references'/target)
        ids = itertools.count(1)
        with patch('agentdft.project.DATA', checkout), patch('agentdft.ledger.uuid4', side_effect=lambda: UUID(int=next(ids))):
            self.start()
            # A project created at revision 2 had no pinned bonded-radius file.
            (self.root/'plan/rules/bonded_radii.json').unlink()
            attempt = self.finish('minimum')['attempt']
            self.finish('single_point')
            with patch('agentdft.conformers.symmetry.rotational_number', return_value=4):
                self.command('energies')
        self.assertEqual(digest((self.root/'gates'/(attempt + '.json')).read_bytes()),
                         '2c0f46a996b6bcb82278a0ca3edf6f4a35148cdb176663d283cc709662a1f38b')
        self.assertEqual(digest((self.root/'results/energy-table.json').read_bytes()),
                         '5cc83928df836dd96d79be227d8c1c420b537fbbf673f9d1a0568ef6fb2d0c24')

    def test_mirror_plan(self):
        example = DATA/'examples/ts-pilot'
        plan = read_json(example/'plan.json')
        saddle = plan['steps'][0]['ts']
        first, second = terms(plan['steps'][0]['reactant'])[0][:2]
        spec = dict(name='ensemble', ts_set=[saddle], reactant_set=[first, second])
        plan['energy']['effective_barriers'] = [spec]
        folder = self.root.parent/'plan'
        shutil.copytree(example, folder, ignore=shutil.ignore_patterns('replay'))
        for pair, valid in [([first, second], True), ([saddle, first], False),
                            ([first, first], False), ([first, 'unknown'], False)]:
            spec['mirror_pairs'] = [pair]
            path = folder/'plan.json'
            path.write_bytes(encoded(plan))
            result = inspect_plan(path)[0]
            self.assertEqual(result['ok'], valid, result['errors'])
