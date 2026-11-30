from pathlib import Path
import unittest

from agentdft.codes.gaussian16 import parse, render
from agentdft.codes.gaussian16.parser import geometry_bytes
from agentdft.gates import compare, evaluate
from agentdft.io import DATA, EXAMPLE, SIM_SITE, read_json
from agentdft.project import select_protocol
from agentdft.schedulers.slurm import render as slurm
from agentdft.site import allocation, load


class ScienceTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_json(EXAMPLE / 'plan.json')
        self.protocol = read_json(DATA / 'references/protocols' / (self.plan['protocol_id'] + '.json'))
        self.raw = (EXAMPLE / 'minimum.fixture').read_bytes()

    def minimum(self, raw=None, **kw):
        return evaluate('minimum', raw if raw is not None else self.raw, self.plan, self.protocol, **kw)

    def test_source_locations(self):
        opt, freq = parse(self.raw)
        lines = self.raw.decode().splitlines()
        self.assertIn('Stationary point found', lines[opt['locations']['stationary'] - 1])
        self.assertIn('Gibbs Free Energy=', lines[freq['locations']['gibbs_correction'] - 1])
        self.assertEqual(freq['thermal']['thermal_free_energy'], -78.505950)
        self.assertEqual(len(freq['locations']['frequencies']), 12)
        self.assertEqual(len(opt['flags']), 4)
        self.assertEqual(opt['convergence']['Maximum Force'],
                         dict(value=0.000052, threshold=0.000450, flag='YES', unit='not stated in convergence table'))

    def test_imaginary_frequency(self):
        v = self.minimum(self.raw.replace(b'828.3356', b'-81.0'))
        self.assertEqual(v['disposition'], 'HOLD')
        self.assertIn('imaginary_frequency', v['reasons'])

    def test_truncated_log(self):
        r = self.minimum(self.raw[:self.raw.rfind(b'Normal termination')])
        self.assertEqual((r['disposition'], r['retry_code']), ('RETRY', 'incomplete'))

    def test_connectivity(self):
        self.plan['species'][0]['bonds'].pop()
        self.assertIn('connectivity_mismatch', self.minimum()['reasons'])
        self.assertEqual(self.minimum()['disposition'], 'HOLD')

    def test_frequency_flags(self):
        pos = self.raw.index(b'Link1:')
        prefix, freq = self.raw[:pos], self.raw[pos:]
        held = self.minimum(prefix + freq.replace(b'0.000450     YES', b'0.000450     NO'))
        self.assertEqual((held['disposition'], held['retry_code']), ('RETRY', 'freq_recheck'))
        miss = freq.replace(b'0.001800     YES', b'0.001800     NO')
        refused = self.minimum(prefix + miss)
        self.assertEqual((refused['disposition'], refused['retry_code']), ('RETRY', 'freq_recheck'))
        passed = self.minimum(prefix + miss.replace(b'-3.528346D-08', b'-1.000000D-09'))
        self.assertEqual((passed['disposition'], passed['warnings']), ('PASS', ['freq_displacement_waived']))

    def test_unknown_rules(self):
        for kind in ('minimum','single_point','constrained','transition_state','irc','same_minimum','spin'):
            self.assertEqual(evaluate(kind, b'', self.plan, self.protocol, gate_dir=EXAMPLE)['reasons'], ['rule_not_authored'])
        self.assertEqual(self.minimum(gate_dir=EXAMPLE)['reasons'], ['rule_not_authored'])
        sp = self.plan['species'][0]
        sp['stereo'] = ['R']
        self.assertEqual(self.minimum()['reasons'], ['rule_not_authored'])
        sp['stereo'] = []
        sp['atoms'][0] = 'Xe'
        self.assertEqual(self.minimum()['reasons'], ['rule_not_authored'])

    def test_pilot_comparisons(self):
        minimum = self.minimum()
        self.assertEqual(minimum['disposition'], 'PASS')
        for key in ('frequency_cm1', 'energy_hartree', 'distance_angstrom'):
            pilot = read_json(DATA / 'references/pilots/ethylene.json')
            if key == 'frequency_cm1':
                pilot['reference_frequencies_cm1'][0] += 1
            elif key == 'energy_hartree':
                pilot['reference_energy_hartree'] += 0.00001
            else:
                pilot['reference_final_geometry_angstrom'][0][3] += 0.01
            result = compare(minimum, pilot)
            self.assertIn('pilot_difference_' + key, result['reasons'])
            self.assertEqual(result['disposition'], 'HOLD')

    def test_sp_input_route_and_state(self):
        raw = (EXAMPLE / 'single_point.fixture').read_bytes()
        geom = geometry_bytes(parse(self.raw)[1]['geometry'])
        gjf = render('single_point', self.plan, self.protocol, geom)
        for log, parent, reason, status in [
                (raw, geom.replace(b'0.663620', b'0.765432'), 'geometry_mismatch', 'HOLD'),
                # Revision 2 of the rule: a route that differs from the generated input is an error of its own.
                (raw.replace(b'6-311+', b'6-311'), geom, 'input_mismatch', 'ERROR'),
                (raw.replace(b'Multiplicity = 1', b'Multiplicity = 3'), geom, 'electronic_state_mismatch', 'HOLD'),
                (raw.replace(b'SCF Done', b'SCF Fail'), geom, 'scf_not_converged', 'ERROR')]:
            v = evaluate('single_point', log, self.plan, self.protocol, input_bytes=gjf, parent_geometry=parent)
            self.assertIn(reason, v['reasons'])
            self.assertEqual(v['disposition'], status)
        smaller = raw.replace(b'6-311+', b'6-311')
        v = evaluate('single_point', smaller, self.plan, self.protocol, input_bytes=gjf, parent_geometry=geom)
        self.assertEqual(sorted(v['reasons']), ['input_mismatch', 'single_point_level_mismatch'])
        # Without the generated input on file the level check stands alone.
        v = evaluate('single_point', smaller, self.plan, self.protocol, parent_geometry=geom)
        self.assertEqual((v['disposition'], v['reasons']), ('HOLD', ['single_point_level_mismatch']))

    def test_renderers_and_protocol_eligibility(self):
        site = load(SIM_SITE)
        r = self.plan['resources']
        script = slurm(site, r)
        self.assertTrue(script.startswith(b'#!/bin/bash\n'))
        self.assertNotIn(b'\r', script)
        self.assertIn(site['profile'].encode(), script)
        self.assertIn(b'--mem=6G', script)
        geom = b'C 0.0 0.0 0.0\n'  # Gaussian refuses integer coordinates; see test_gaussian_input
        gjf = render('minimum', self.plan, self.protocol, geom)
        for term in (b'M062X/6-31G(d)', b'298', b'Int=ultrafine', b'%mem=4GB', b'%nprocshared=4'):
            self.assertIn(term, gjf)
        with self.assertRaises(ValueError):
            load(DATA / 'profiles/site.template.toml')
        with self.assertRaises(ValueError):
            allocation(site, dict(r, cores=5))
        for status, pilot in [('draft', True), ('pilot', False)]:
            with self.assertRaises(ValueError):
                select_protocol(dict(status=status), repository_pilot=pilot)
        self.assertEqual(select_protocol(dict(status='vetted'), repository_pilot=False)['status'], 'vetted')
