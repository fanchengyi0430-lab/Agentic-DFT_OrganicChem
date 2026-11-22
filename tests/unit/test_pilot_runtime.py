import subprocess
import unittest

from agentdft.codes.gaussian16.parser import parse
from agentdft.gates import compare, evaluate
from agentdft.io import DATA, EXAMPLE, SIM_SITE, read_json
from agentdft.site import load
from agentdft.schedulers.slurm import render


class RuntimeTests(unittest.TestCase):
    def test_complete_pilot_log(self):
        raw = (DATA / 'tests/fixtures/ethylene-full.fixture').read_bytes()
        self.assertGreater(raw.count(b'Standard orientation:'), 4)
        self.assertEqual(raw.count(b'Converged?'), 4)
        plan = read_json(EXAMPLE / 'plan.json')
        protocol = read_json(DATA / 'references/protocols' / (plan['protocol_id'] + '.json'))
        gate = evaluate('minimum', raw, plan, protocol)
        self.assertEqual(gate['disposition'], 'PASS', gate)
        pilot = read_json(DATA / 'references/pilots/ethylene.json')
        comparison = compare(gate, pilot)
        self.assertEqual(comparison['disposition'], 'PASS', comparison)
        self.assertEqual(set(comparison['measurements']['pilot_max_deviations'].values()), {0.0})
        self.assertEqual((EXAMPLE / 'minimum.fixture').read_bytes(), raw)
        self.assertEqual(plan['resources'], pilot['resources'])
        expected = read_json(EXAMPLE / 'expected.json')
        freq = parse(raw)[1]
        geometry = [[r[0], *map(float, r[1:])] for r in freq['geometry']]
        self.assertEqual(geometry, pilot['reference_final_geometry_angstrom'])
        self.assertEqual([r[1:] for r in geometry], expected['final_xyz'])
        self.assertEqual(freq['frequencies'], expected['frequencies_cm1'])
        self.assertEqual(freq['energy'], expected['electronic_energy_hartree'])
        self.assertEqual(freq['point_group'], pilot['expected_point_group'])
        self.assertEqual(freq['thermal']['symmetry_number'], pilot['expected_symmetry_number'])
        for key, value in pilot['reference_thermochemistry_hartree'].items():
            self.assertEqual(freq['thermal'][key], value)
        indices = gate['locations']['links'][1]['frequencies']
        self.assertEqual(len(indices), 12)
        self.assertTrue(all(b'Frequencies --' in raw.splitlines()[i-1] for i in indices))

    def test_checkout_bytes(self):
        names = subprocess.check_output(['git', 'ls-files', '-co', '--exclude-standard', '-z'], cwd=DATA)
        output = subprocess.run(['git', 'check-attr', '-z', '--stdin', 'eol'], cwd=DATA,
                                input=names, stdout=subprocess.PIPE, check=True).stdout
        fields = output.rstrip(b'\0').split(b'\0')
        for name, attr, value in zip(fields[::3], fields[1::3], fields[2::3]):
            self.assertEqual(value, b'crlf' if name.endswith(b'.cmd') else b'lf', name)
            if not name.endswith(b'.cmd'):
                data = (DATA / name.decode('utf-8')).read_bytes()
                if b'\0' not in data:
                    self.assertNotIn(b'\r\n', data, name)

    def test_runtime_policy(self):
        site = dict(load(SIM_SITE), login_mode='direct', root_variable='DEMO_ROOT', root_value='/lab/demo',
                    constraint='fast&wide', nodes=['compute-a'], scratch_policy='node_temp')
        del site['account']
        script = render(site, read_json(EXAMPLE / 'plan.json')['resources'], 'a'*32)
        self.assertTrue(script.startswith(b'#!/bin/bash -l\n'))
        self.assertNotIn(b'\r', script)
        self.assertNotIn(b'--account', script)
        for term in (b'--constraint=fast&wide', b'--nodelist=compute-a', b'SLURMD_NODENAME',
                     b'jobs/' + b'a'*32, b'SLURM_TMPDIR', b'mktemp -d', b'trap finish EXIT', b'completion.exit'):
            self.assertIn(term, script)
        self.assertLess(script.index(b'module load'), script.index(b'export DEMO_ROOT='))
        self.assertLess(script.index(b'export DEMO_ROOT='), script.index(b'source '))
        self.assertLess(script.index(b'source '), script.index(b'< input.gjf'))
