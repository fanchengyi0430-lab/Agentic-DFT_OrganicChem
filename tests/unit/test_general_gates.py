import unittest

from agentdft.codes.gaussian16.parser import displace, extract, parse
from agentdft.gates import evaluate
from agentdft.io import EXAMPLE, read_json


def frame(x=1.0, orientation='Input'):
    return (f'{orientation} orientation:\n-----\nCenter Atomic Atomic Coordinates\n'
            f'Number Number Type X Y Z\n-----\n1 6 0 0.0 0.0 0.0\n2 6 0 {x} 0.0 0.0\n'
            '3 6 0 0.0 1.0 0.0\n-----\n')


TABLE = ('Item Value Threshold Converged?\nMaximum Force 0.0 0.000015 YES\n'
         'RMS Force 0.0 0.000010 YES\nMaximum Displacement 0.0 0.000060 YES\n'
         'RMS Displacement 0.0 0.000040 YES\n')
STATE = 'Charge = 0 Multiplicity = 1\n'
NORMAL = 'Normal termination of Gaussian 16.\n'
ENERGY = 'SCF Done: E(RHF) = -20.0 A.U.\n'
THERMAL = ('- Thermochemistry -\nTemperature 300 Kelvin. Pressure 1 Atm.\nRotational symmetry number 1.\n'
           'Thermal correction to Enthalpy= 0.1\nThermal correction to Gibbs Free Energy= 0.01\nSum of electronic and thermal Free Energies= -19.99\n')


def archive(rows, energy):
    coords = '\\'.join(','.join(map(str, row)) for row in rows)
    return ' 1\\1\\sim\\Freq\\RHF\\test\\\\# HF/test\\\\model\\\\0,1\\' + coords + '\\\\HF=' + str(energy) + '\\\\\\@\n'


def final_archive(x):
    return archive([['C',0,0,0], ['C',x,0,0], ['C',0,1,0]], -20.0)


def spectrum(y=-1, value=-120):
    return ('Harmonic frequencies (cm**-1)\n'
            f' Frequencies -- {value} 20 30\n Atom AN X Y Z X Y Z X Y Z\n'
            '1 6 0 0 0 1 0 0 0 1 0\n2 6 1 0 0 0 1 0 1 0 0\n'
            f'3 6 0 {y} 0 0 1 0 0 0 1\n')


class GeneralGates(unittest.TestCase):
    route = '# HF/test Opt=(TS,Tight) Freq'
    pairs = [dict(pair=[1,2], sense='forming'), dict(pair=[1,3], sense='breaking')]

    def setUp(self):
        self.species = dict(atoms=['C']*3, charge=0, multiplicity=1, stereo=[], linear=False, bonds=[])
        self.plan = dict(species=[self.species], temperature_k=300, pressure_atm=1)
        self.roles = dict(route=self.route, reacting_pairs=self.pairs)

    def optimization(self, route=None, frozen='', second=True, y=-1, value=-120, last_x=1.3):
        route = route or self.route
        opt = route + '\n-----\n' + STATE + frozen + frame() + ENERGY + TABLE + 'Stationary point found.\n' + final_archive(1.0) + NORMAL
        if second:
            opt += (' (Enter engine/l1.exe)\n Link1:  Proceeding to internal job step number 2.\n-----\n'
                    '#N HF/test Freq\n-----\n' + STATE + frame(1, 'Standard') + ENERGY + spectrum(y, value)
                    + THERMAL + TABLE + 'Stationary point found.\n' + frame(last_x) + final_archive(last_x) + NORMAL)
        return opt.encode()

    def gate(self, kind, raw, **options):
        return evaluate(kind, raw, self.plan, {}, roles=self.roles, **options)

    def test_mode_projection_and_frame(self):
        good = self.gate('transition_state', self.optimization())
        self.assertEqual(good['disposition'], 'PASS', good['reasons'])
        bad = self.gate('transition_state', self.optimization(y=1))
        self.assertEqual(bad['disposition'], 'HOLD')
        self.assertIn('mode_signs', bad['reasons'])
        self.roles.update(spectator_groups=[[2]], nontransferring_atoms=[dict(atom=2, attached_to=1)])
        held = self.gate('transition_state', self.optimization())
        self.assertTrue({'mode_spectator','mode_stretch','mode_atom'} <= set(held['reasons']))

    def test_residuals_follow_the_last_spectrum_without_changing_the_check(self):
        header = b'Harmonic frequencies'
        # Before projection the reaction mode comes first and pushes one rotation onto the second row.
        low = b'Low frequencies --- -121.0 -12.0 -0.1 0.0 0.1 4.9\nLow frequencies --- 12.5 21.0 30.5\n'
        earlier = b'Low frequencies --- -63 0 0 0 1 2\n' + spectrum().encode()
        original = self.optimization()
        baseline = self.gate('transition_state', original)
        first_row_only = low.splitlines(keepends=True)[0]
        for row in (low, first_row_only, b'', low.replace(b'-12.0',b'******')):
            raw = original.replace(header, earlier + row + header)
            checked = self.gate('transition_state', raw)
            for key in ('disposition', 'warnings', 'reasons'):
                self.assertEqual(checked[key], baseline[key])
            m = checked['measurements']
            if row == low:
                self.assertEqual(m['low_frequencies_before_projection_cm1'], [-121, -12, -.1, 0, .1, 4.9, 12.5, 21, 30.5])
                self.assertEqual(m['rotation_translation_residuals_cm1'], [-12, -.1, 0, .1, 4.9, 12.5])
                self.assertEqual(m['largest_residual_cm1'], 12.5)
                line = checked['locations']['links'][-1]['low_frequencies']
                self.assertEqual(raw.splitlines()[line-1], low.splitlines()[0])
            else:
                # An incomplete set cannot separate the vibrations from the residuals.
                self.assertEqual('low_frequencies_before_projection_cm1' in m, row == first_row_only)
                self.assertNotIn('rotation_translation_residuals_cm1', m)
                self.assertNotIn('largest_residual_cm1', m)

    def test_spin_per_step_prefers_pre_annihilation(self):
        self.species['multiplicity'] = 2
        raw = self.optimization().replace(b'Multiplicity = 1', b'Multiplicity = 2')
        preferred = b'S**2 before annihilation   0.7612,   after   0.7501\n'
        fallback = b'<S**2>= 0.7600 S= 0.5055\n'
        raw = raw.replace(ENERGY.encode(), ENERGY.encode()+fallback)
        raw = raw.replace(fallback, preferred.replace(b'0.7612', b'0.9000')+preferred+fallback, 1)
        gate = self.gate('transition_state', raw)
        self.assertEqual(gate['disposition'], 'PASS', gate['reasons'])
        checks = [c['value'] for c in gate['checks'] if c['check'] == 'spin contamination']
        self.assertEqual([c['value'] for c in checks], [0.7612,0.76])
        for check in checks:
            self.assertIn(b'S**2', raw.splitlines()[check['line']-1])
        boundary = raw.replace(preferred, preferred.replace(b'0.7612', b'0.8250'))
        self.assertEqual(self.gate('transition_state', boundary)['disposition'], 'PASS')
        held = self.gate('transition_state', boundary.replace(b'0.8250', b'0.8251'))
        self.assertEqual((held['disposition'], held['reasons']), ('HOLD', ['spin_contamination']))
        missing = self.gate('transition_state', raw.replace(fallback,b''))
        self.assertEqual((missing['disposition'], missing['reasons']), ('ERROR', ['spin_not_reported']))

    def test_open_shell_gates_include_missing_spin_and_irc_direction_lines(self):
        self.species['multiplicity'] = 3
        for kind in ('minimum','constrained','single_point','scan','stability'):
            gate = self.gate(kind, (ENERGY+'Error termination\n').encode())
            self.assertEqual(gate['disposition'], 'ERROR')
            self.assertIn('spin_not_reported', gate['reasons'])
            # Spin rule, revision 2: a step that stopped before any SCF result is judged by its termination.
            self.assertNotIn('spin_not_reported', self.gate(kind, b'Error termination\n')['reasons'])
        directions = dict(forward=b'<S**2>= 2.02 S= 1.0\n', reverse=(ENERGY+'Error termination\n').encode())
        irc = self.gate('irc', self.optimization(), directions=directions)
        spin = [c for c in irc['checks'] if c['check'] == 'spin contamination']
        self.assertEqual([(c['ok'], c['value']['attempt'], c['value']['line']) for c in spin],
                         [(True,'forward',1),(False,'reverse',None)])

    def test_stability_statements_and_geometry(self):
        route = '#p M062X/6-31G(d) Int=UltraFine SCF=(Tight,MaxCycle=256) Stable Geom=AllCheck Guess=Read'
        protocol = dict(routes=dict(stability=route))
        parent = self.optimization(last_x=1.0)
        def evaluate_log(statement, geometry=1.0, echo=route):
            log = (echo+'\n-----\n'+STATE+frame(geometry)+ENERGY+statement+'\n'+NORMAL).encode()
            return evaluate('stability', log, self.plan, protocol, parent_raw=parent)
        stable = 'The wavefunction is stable under the perturbations considered.'
        gate = evaluate_log(stable)
        self.assertEqual(gate['disposition'], 'PASS', gate['reasons'])
        self.assertNotIn('energy_hartree', gate['measurements'])
        unrestricted = 'The wavefunction has an RHF -> UHF instability.'
        internal = 'The wavefunction has an internal instability.'
        first_line = len((route+'\n-----\n'+STATE+frame()+ENERGY).splitlines())+1
        for statements in ([unrestricted], [internal], [stable, unrestricted], [unrestricted, stable]):
            with self.subTest(statements=statements):
                gate = evaluate_log('\n'.join(statements))
                self.assertEqual((gate['disposition'],gate['reasons']), ('HOLD',['wavefunction_unstable']))
                value = next(c['value'] for c in gate['checks'] if c['check'] == 'wavefunction stability')
                self.assertEqual(value, [dict(statement=s, line=n, stable=s == stable) for n,s in enumerate(statements, first_line)])
        missing = evaluate_log('')
        self.assertEqual((missing['disposition'],missing['reasons']), ('ERROR',['stability_not_reported']))
        self.assertIn('geometry_mismatch', evaluate_log(stable, 1.2)['reasons'])
        self.assertIn('input_mismatch', evaluate_log(stable, echo=route.replace('Stable','SP'))['reasons'])

    def test_extract_and_displace(self):
        raw = self.optimization()
        self.assertEqual(extract(raw)[1][1], '1.3')
        self.assertEqual(float(extract(raw, 'Standard')[1][1]), 1)
        parsed = parse(raw)[1]
        first_line = parsed['mode_frame']['line']
        self.assertEqual(extract(raw, first_line), extract(raw, 'Standard'))
        result = displace(raw, 0.1)
        self.assertAlmostEqual(float(result[1][1]), 1.1)
        self.assertAlmostEqual(float(result[2][2]), 0.9)
        truncated = raw.replace(b'3 6 0 -1 0 ', b'4 6 0 -1 0 ')
        with self.assertRaises(ValueError):
            displace(truncated, 0.1)
        self.assertIn('mode_vectors', self.gate('transition_state', truncated)['reasons'])

    def test_constrained_with_and_without_frequency(self):
        base = '# HF/test Opt=ModRedundant'
        self.roles['frozen_pairs'] = [dict(pair=[1,2], target=1.0)]
        frozen = 'The following ModRedundant input section has been read:\n B 2 1 F\n\n'
        for second in (False, True):
            route = base + (' Freq' if second else '')
            self.roles['route'] = route
            raw = self.optimization(route, frozen, second, value=-50, last_x=1.0)
            measured = self.gate('constrained', raw.replace(b'Harmonic frequencies',
                b'Low frequencies --- -51 -19 0 0 0 3\nLow frequencies --- 8 21 30\nHarmonic frequencies'))
            self.assertEqual(measured['disposition'], 'PASS')
            self.assertEqual(measured['measurements'].get('largest_residual_cm1'), -19 if second else None)
            mismatch = self.gate('constrained', raw.replace(b'Opt=ModRedundant', b'Opt=Tight'))
            self.assertEqual((mismatch['disposition'], mismatch['reasons']), ('ERROR', ['input_mismatch']))
            self.assertIn('frozen_pairs', self.gate('constrained', raw.replace(b'B 2 1 F', b'B 2 3 F'))['reasons'])
            self.roles['frozen_pairs'][0]['target'] = 1.01
            self.assertIn('frozen_distance', self.gate('constrained', raw)['reasons'])
            self.roles['frozen_pairs'][0]['target'] = 1.0

    def test_constrained_stationarity_drift_and_frequency_evidence(self):
        route = '# HF/test Opt=ModRedundant Freq'
        self.roles.update(route=route, frozen_pairs=[dict(pair=[1, 2], target=1.0)])
        frozen = 'The following ModRedundant input section has been read:\n B 2 1 F\n\n'
        opt, freq = self.optimization(route, frozen, last_x=1.0).split(NORMAL.encode(), 1)
        freq = freq.replace(b'0.000060 YES', b'0.000060 NO').replace(b'Stationary point found.', b'')
        def check(first=opt, second=freq):
            return self.gate('constrained', first + NORMAL.encode() + second)
        passed = check()
        self.assertEqual(passed['disposition'], 'PASS', passed['reasons'])
        self.assertEqual(passed['measurements']['frequency_flags']['Maximum Displacement'], 'NO')
        self.assertNotIn('frequency geometry convergence', [row['check'] for row in passed['checks']])
        self.assertIn('stationary_point_missing', check(opt.replace(b'Stationary point found.', b''))['reasons'])
        self.assertIn('frozen_distance', check(opt.replace(frame().encode(), frame(1.01).encode()))['reasons'])
        extra_mode = freq.replace(b'Frequencies -- -120 20 30', b'Frequencies -- -120 20 30 40')
        self.assertIn('mode_count', check(second=extra_mode)['reasons'])

    def test_printed_optimization_step_limit(self):
        allocation = b' Number of steps in this run=    100 maximum allowed number of steps=    138.\n'
        route = '# HF/test Opt=(CalcFC,MaxCycles=100) Freq'
        self.roles['route'] = route
        raw = self.optimization(route).replace(STATE.encode(), allocation + STATE.encode(), 1)
        # A frequency recheck has its own much smaller allocation.
        raw = raw.replace(b'#N HF/test Freq\n-----\n', b'#N HF/test Freq\n-----\n'
                          + allocation.replace(b'100', b'2').replace(b'138', b'2'))
        limit = self.gate('transition_state', raw)['measurements']['optimization_step_limit']
        self.assertEqual(limit, dict(line=3, in_this_run=100, maximum_allowed=138, applied=100, requested=100))
        stop = raw.split(TABLE.encode(), 1)[0] + b'Number of steps exceeded\n'
        for kind in ('minimum', 'transition_state', 'constrained'):
            checked = self.gate(kind, stop)
            self.assertEqual((checked['disposition'], checked['retry_code'], checked['reasons']),
                             ('RETRY', 'max_steps', ['max_steps']))
            self.assertEqual(checked['measurements']['optimization_step_limit'], limit)
            diagnostic, = [c['value'] for c in checked['checks'] if c['check'] == 'Gaussian diagnostic']
            self.assertEqual(diagnostic['step_limit'], limit)

    def test_termination_route_and_stricter_limits(self):
        raw = self.optimization()
        for marker, code in [(' -- Number of steps exceeded', 'max_steps'), ('FormBX had a problem', 'internal_coordinates'),
                             ('Convergence failure', 'scf_failure'), ('galloc', 'memory'), ('Erroneous write', 'disk')]:
            result = self.gate('transition_state', raw.replace(NORMAL.encode(), (marker+'\nError termination\n').encode()))
            self.assertEqual((result['disposition'], result['retry_code']), ('RETRY', code))
        for marker in ('Wrong number of Negative eigenvalues','Error termination'):
            self.assertEqual(self.gate('transition_state', raw.replace(NORMAL.encode(), marker.encode()))['disposition'], 'HOLD')
        v = self.gate('transition_state', raw, input_bytes=b'%chk=file\n# HF/other Opt Freq\n\nTitle\n')
        self.assertEqual((v['disposition'], v['reasons']), ('ERROR', ['input_mismatch']))
        self.roles['limits'] = {'min_projection': 0.05}
        self.assertEqual(self.gate('transition_state', raw)['disposition'], 'ERROR')
        self.roles['limits'] = {'min_projection': 0.8}
        self.assertIn('mode_projection', self.gate('transition_state', raw)['reasons'])

    def test_native_archive_route_and_vector_locations(self):
        raw = self.optimization()
        record = b' 1\\1\\node\\Freq\\RHF\\test\\C3\\\\\n # HF/other Freq\\\\title\\\\0,1\\C,0.,0.,0.\\\\HF=-20.0\\\\\\@\n'
        raw = raw.replace(NORMAL.encode(), record + NORMAL.encode())
        links = parse(raw)
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]['archives'][-1]['HF'], -20)
        self.assertEqual(links[0]['route'], self.route)
        self.assertTrue(links[1]['modes'][0]['complete'])
        self.assertIn('Atom AN', raw.decode().splitlines()[links[1]['modes'][0]['vector_lines'][0]-2])

    def test_archive_end_mark_wrapped_onto_its_own_line(self):
        # Gaussian wraps a record at 70 characters. The wrap can fall between the last backslash and '@'.
        raw = self.optimization()
        whole = self.gate('transition_state', raw)
        self.assertEqual(whole['disposition'], 'PASS', whole['reasons'])
        counts = [len(link['archives']) for link in parse(raw)]
        for newline in (b'\n', b'\r\n'):
            for wrapped in (raw.replace(b'\\@\n', b'\\' + newline + b' @\n'),
                            (b'\\' + newline + b' @\n').join(raw.rsplit(b'\\@\n', 1))):
                self.assertNotEqual(wrapped, raw)
                links = parse(wrapped)
                self.assertEqual([len(link['archives']) for link in links], counts)
                self.assertEqual(links[-1]['archives'][-1]['HF'], -20)
                result = self.gate('transition_state', wrapped)
                self.assertEqual((result['disposition'], result['reasons']), ('PASS', []))

    def test_same_minimum(self):
        raw = self.optimization()
        self.roles['parent_bonds'] = []
        v = self.gate('same_minimum', raw, parent_raw=raw)
        self.assertEqual((v['disposition'], v['measurements']['outcome']), ('PASS', 'SAME'))
        other = self.optimization(last_x=2.0).replace(b'-20.0', b'-20.01').replace(b'-19.99', b'-20.0')
        v = self.gate('same_minimum', raw, parent_raw=other)
        self.assertEqual((v['disposition'], v['measurements']['outcome']), ('HOLD', 'DISTINCT'))
        self.assertIn('distinct_structure', v['reasons'])
        self.assertTrue({'distinct_energy','distinct_geometry'} <= set(v['reasons']))
        self.roles['parent_bonds'] = [[1,2]]
        self.assertIn('bond_mismatch', self.gate('same_minimum', raw, parent_raw=raw)['reasons'])

    def test_irc_direction_and_corrector_cut(self):
        self.roles['reacting_pairs'] = self.pairs[:1]
        ts = (frame() + ENERGY + final_archive(1.0) + NORMAL).encode()
        def direction(x, stopped=False, points=10, start_x=1.0):
            data = ('Energy From Chk = -20.0\n' + frame(start_x) + 'SCF Done: E(RHF) = -20.001 A.U.\n' + frame(x) + 'SCF Done: E(RHF) = -20.01 A.U.\n'
                    + f'Point Number: {points} Path Number: 1\n')
            end = (frame(1.0) + ENERGY + 'Maximum number of corrector steps exceded.\n'
                   'Error termination via Lnk1e in engine/l123.exe\n') if stopped else 'This type of calculation cannot be archived.\n' + NORMAL
            return (data + end).encode()
        a, b = direction(0.6, True), direction(1.4)
        grp = {'attempt-b':b, 'attempt-a':a}
        result = self.gate('irc', ts, directions=grp)
        self.assertEqual(result['disposition'], 'PASS', result['reasons'])
        self.assertEqual([s['side'] for s in result['measurements']['sides']], ['reactant','product'])
        self.assertIn('irc_direction', self.gate('irc', ts, directions={'a':a,'b':a})['reasons'])
        self.assertIn('irc_incomplete', self.gate('irc', ts, directions={'a':direction(0.5,True,9),'b':b})['reasons'])
        self.assertIn('irc_start', self.gate('irc', ts, directions={'a':a,'b':b.replace(b'Chk = -20.0', b'Chk = -21.0')})['reasons'])

        without = {k: v.replace(b'Energy From Chk = -20.0\n', b'') for k,v in grp.items()}
        result = self.gate('irc', ts, directions=without)
        self.assertEqual(result['disposition'], 'PASS', result['reasons'])
        self.assertAlmostEqual(result['measurements']['sides'][0]['drop'], 0.009 * 627.5094740631)
        bad_start = direction(1.4, start_x=1.01)
        for log in (bad_start, bad_start.replace(b'Energy From Chk = -20.0\n', b'')):
            self.assertIn('irc_start', self.gate('irc', ts, directions={'a':a, 'b':log})['reasons'])

    def test_checkpoint_structure_before_irc_predictor(self):
        self.roles['reacting_pairs'] = self.pairs[:1]
        ts = (frame() + ENERGY + final_archive(1) + NORMAL).encode()
        start = ('Structure from the checkpoint file: "job.chk"\n' + STATE +
                 'Redundant internal coordinates found in file.  (old form).\n'
                 'C,0,0,0,0\nC,0,1,0,0\nC,0,0,1,0\n\n'
                 'Energy From Chk = -20.0\nPoint Number: 0 Path Number: 1\n')
        def path(x):
            return (start + frame(x) + 'SCF Done: E(RHF) = -20.01 A.U.\n'
                    'Point Number: 1 Path Number: 1\nThis type of calculation cannot be archived.\n' + NORMAL).encode()
        directions = {'a': path(1.4), 'b': path(0.6)}
        good = self.gate('irc', ts, directions=directions)
        self.assertEqual(good['disposition'], 'PASS', good['reasons'])
        lines = good['locations']['directions']['a']['checkpoint_geometry']
        self.assertEqual(directions['a'].splitlines()[lines[0]-1:lines[1]][-1], b'C,0,0,1,0')
        directions['a'] = directions['a'].replace(b'C,0,1,0,0', b'C,0,1.1,0,0')
        self.assertIn('irc_start', self.gate('irc', ts, directions=directions)['reasons'])

    def test_consistency_with_final_step(self):
        raw = self.optimization()
        for before, after, name in [
                (b'Temperature 300 Kelvin', b'Temperature 300.0006 Kelvin', 'temperature'),
                (b'Pressure 1 Atm', b'Pressure 1.000006 Atm', 'pressure'),
                (b'Energies= -19.99', b'Energies= -19.990002', 'Gibbs energy'),
                (b'HF=-20.0', b'HF=-20.000002', 'archive energy'),
                (b'C,1.3,0,0', b'C,1.301,0,0', 'archive distance matrix')]:
            with self.subTest(check=name):
                bad = self.gate('transition_state', raw.replace(before, after))
                self.assertEqual((bad['disposition'], bad['reasons']), ('ERROR', ['inconsistent_log']))
                self.assertIn('job ' + name, [row['check'] for row in bad['checks'] if not row['ok']])
        at_limits = raw.replace(b'Temperature 300 Kelvin', b'Temperature 300.0005 Kelvin')
        at_limits = at_limits.replace(b'Pressure 1 Atm', b'Pressure 1.000005 Atm')
        at_limits = at_limits.replace(b'Energies= -19.99', b'Energies= -19.9900015')
        at_limits = at_limits.replace(b'HF=-20.0', b'HF=-20.000001')
        self.assertEqual(self.gate('transition_state', at_limits)['disposition'], 'PASS')

    def test_step_attribution_for_recheck(self):
        raw = self.optimization()
        opt, freq = raw.split(NORMAL.encode(), 1)
        with_miss = opt.replace(b'0.000060 YES', b'0.000060 NO')
        self.assertEqual(self.gate('transition_state', with_miss + NORMAL.encode() + freq)['disposition'], 'PASS')
        without_second = freq.replace(b'Stationary point found.', b'')
        duplicate_first = opt.replace(b'Stationary point found.', b'Stationary point found.\nStationary point found.')
        verdict = self.gate('transition_state', duplicate_first + NORMAL.encode() + without_second)
        self.assertEqual((verdict['disposition'], verdict['retry_code']), ('RETRY', 'freq_recheck'))
        missed = without_second.replace(b'0.000060 YES', b'0.000060 NO')
        missed = missed.replace(b'0.000040 YES', b'0.000040 NO\nPredicted change in Energy=-1.000000D-09')
        result = self.gate('transition_state', with_miss + NORMAL.encode() + missed)
        self.assertEqual((result['disposition'], result['warnings']), ('PASS', ['freq_displacement_waived']))
        outside = missed.replace(b'-1.000000D-09', b'-1.000001D-09')
        result = self.gate('transition_state', with_miss + NORMAL.encode() + outside)
        self.assertEqual((result['disposition'], result['retry_code']), ('RETRY', 'freq_recheck'))

    def test_pilot_small_imaginary_and_signed_zero(self):
        plan = read_json(EXAMPLE/'plan.json')
        protocol = dict(single_point=dict(functional='M062X', basis='6-311+G(d,p)'))
        raw = (EXAMPLE/'minimum.fixture').read_bytes()
        soft = evaluate('minimum', raw.replace(b'828.3356', b'-49.9'), plan, protocol)
        self.assertEqual((soft['disposition'], soft['retry_code']), ('RETRY','small_imaginary'))
        sp = (EXAMPLE/'single_point.fixture').read_bytes().replace(b'-0.000000', b'0.000000')
        result = evaluate('single_point', sp, plan, protocol, parent_raw=raw)
        self.assertEqual(result['disposition'], 'PASS')

    def test_explicit_frequency_route_and_intermediate_table(self):
        route = '# HF/test Opt=(TS,Tight)'
        expected = (route + '\n\nTitle\n\n--Link1--\n#N HF/test Freq\n\n').encode()
        raw = self.optimization(route)
        earlier = TABLE.replace('0.0 0.000015 YES', '******** 0.000015 NO')
        raw = raw.replace(TABLE.encode(), (earlier + TABLE).encode(), 1)
        links = parse(raw)
        self.assertEqual(links[0]['tables'][0]['items']['Maximum Force']['value'], '********')
        self.assertEqual(self.gate('transition_state', raw, input_bytes=expected)['disposition'], 'PASS')
        mismatch = self.gate('transition_state', raw, input_bytes=expected.replace(b'#N HF/test', b'#N HF/other'))
        self.assertEqual(mismatch['reasons'], ['input_mismatch'])
        missing = raw[:raw.index(b'1 6 0 0.0')] + b'1 6'
        self.assertEqual(self.gate('transition_state', missing)['retry_code'], 'incomplete')

    def test_linear_mode_count_and_distance_window(self):
        plan = dict(self.plan, species=[dict(self.species, atoms=['H','H'], linear=True, bonds=[[1,2]])])
        raw = self.optimization().replace(b'3 6 0 0.0 1.0 0.0\n', b'')
        raw = raw.replace(b'1 6 0 0.0',b'1 1 0 0.0').replace(b'2 6 0 1 0.0', b'2 1 0 0.74 0.0')
        raw = raw.replace(b'2 6 0 1.0', b'2 1 0 0.74').replace(b'2 6 0 1.3', b'2 1 0 0.74')
        start, end = raw.index(b' Frequencies --'), raw.index(THERMAL.encode())
        raw = raw[:start] + b' Frequencies -- 120\n Atom AN X Y Z\n1 1 -1 0 0\n2 1 1 0 0\n' + raw[end:]
        route = self.route.replace('TS,Tight','Tight')
        raw = raw.replace(self.route.encode(), route.encode())
        raw = raw.replace(final_archive(1.3).encode(), archive([['H',0,0,0],['H',0.74,0,0]], -20).encode())
        roles = dict(route=route, distance_windows=[dict(pair=[1,2],min=0.70,max=0.80)])
        good = evaluate('minimum', raw, plan, {}, roles=roles)
        self.assertEqual(good['disposition'], 'PASS', good['reasons'])
        for extra in (b'', b' 120.0'):
            low = b'Low frequencies --- -9.0 -2.0 0.1 0.5 4.0' + extra
            checked = evaluate('minimum', raw.replace(b'Harmonic frequencies',low+b'\nHarmonic frequencies'),
                               plan, {}, roles=roles)
            m = checked['measurements']
            if extra:
                # Two atoms give six values: five rigid-body residuals and the stretch.
                self.assertEqual(m['rotation_translation_residuals_cm1'], [-9,-2,.1,.5,4])
                self.assertEqual(m['largest_residual_cm1'], -9)
            else:
                self.assertEqual(m['low_frequencies_before_projection_cm1'], [-9,-2,.1,.5,4])
                self.assertNotIn('rotation_translation_residuals_cm1', m)
            self.assertEqual(checked['disposition'], 'PASS')
        roles['distance_windows'][0]['max'] = 0.72
        self.assertIn('geometry_window', evaluate('minimum', raw, plan, {}, roles=roles)['reasons'])
        self.assertIn('incomplete', self.gate('transition_state', b'')['reasons'])
