"""Comparison boundaries and failures, independent of installed optional wheels."""
import contextlib
import io
import json
import logging
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agentdft import cli, verify
from agentdft.codes.gaussian16.parser import H2K
from agentdft.io import DATA, digest, read_json
from tests.support import ProjectCase


class Comparison(ProjectCase):
    def setUp(self):
        super().setUp()
        self.rules = read_json(DATA/'references/verify.json')
        self.energy = read_json(DATA/'references/energy.json')
        self.evidence = {}
        for role in ('frequency', 'single_point'):
            path = self.root/'runs'/role/'output.log'
            path.parent.mkdir(parents=True)
            raw = role.encode()
            path.write_bytes(raw)
            self.evidence[role] = dict(attempt=role, log_sha256=digest(raw))
        self.state = dict(id='ab', name='AB', status='verified', atoms=['H','Cl'], e=-1., h=-1., g=-1.+2/H2K,
                          standard_shift_kcal=2., qshift=0., evidence=self.evidence,
                          symmetry_number=1, geometry_symmetry_number=1)
        self.table = dict(conventions=dict(temperature_k=325., pressure_atm=2.), states=[self.state])
        self.xyz = [[0.,0.,0.], [0.,0.,1.]]
        rows = [[atom, *xyz] for atom, xyz in zip(self.state['atoms'], self.xyz)]
        self.enterContext(patch.object(verify, 'parse', return_value=[
            dict(energy=-1., frequencies=[-20., 400.], geometry=rows)]))
        self.cclib = SimpleNamespace(scfenergies=[-100., -10.], vibfreqs=[-20., 400.], atomnos=[1,17],
                                     atomcoords=[SimpleNamespace(tolist=lambda: self.xyz)])
        convert = Mock(side_effect=lambda value, source, dest: value / 10.)
        self.ccread = Mock(return_value=self.cclib)
        self.thermo = SimpleNamespace(enthalpy=-1., scf_energy=-1., gibbs_free_energy=-1., qh_gibbs_free_energy=-1.,
                                      frequency_wn=[400.], im_frequency_wn=[-20.], symmno=1)
        self.compute = Mock(return_value=self.thermo)
        self.packages = dict(
            cclib=SimpleNamespace(__version__='1', io=SimpleNamespace(ccread=self.ccread),
                                  parser=SimpleNamespace(utils=SimpleNamespace(convertor=convert))),
            goodvibes=SimpleNamespace(__version__='2', compute_thermo=self.compute,
                                     constants=SimpleNamespace(ATMOS=101.325, GAS_CONSTANT=8.3144621)),
            pymsym=None)

    def compare(self):
        return verify.compare(self.table, self.root, self.rules, self.energy, packages=self.packages)

    def test_tolerance_boundaries_through_both_readers(self):
        targets = [
            ('electronic_energy_hartree', 'frequency_energy', self.cclib, 'scfenergies', lambda d: [-20., (-1.+d)*10.]),
            ('frequency_cm1', 'cclib_frequencies', self.cclib, 'vibfreqs', lambda d: [-20.+d, 400.]),
            ('frequency_cm1', 'goodvibes_frequencies', self.thermo, 'frequency_wn', lambda d: [400.+d]),
            ('interatomic_distance_angstrom', 'geometry', self.cclib, 'atomcoords',
             lambda d: [SimpleNamespace(tolist=lambda: [[0.,0.,0.], [1.+d,0.,0.]])]),
            ('enthalpy_correction_kcal_mol', 'enthalpy_correction', self.thermo, 'enthalpy', lambda d: -1.+d/H2K),
            ('gibbs_correction_kcal_mol', 'gibbs_correction', self.thermo, 'gibbs_free_energy', lambda d: -1.+d/H2K),
            ('quasi_harmonic_shift_kcal_mol', 'quasi_harmonic_shift', self.thermo, 'qh_gibbs_free_energy',
             lambda d: -1.+d/H2K),
        ]
        for tolerance, key, module, field, change in targets:
            limit = self.rules['tolerances'][tolerance]
            for scale in (0.999, 1.001):
                delta = scale * limit
                with self.subTest(key=key, scale=scale), patch.object(module, field, change(delta)):
                    if key == 'gibbs_correction':
                        self.thermo.qh_gibbs_free_energy = self.thermo.gibbs_free_energy
                    try:
                        result = self.compare()
                    finally:
                        self.thermo.qh_gibbs_free_energy = -1.
                    row = result['states'][0]
                    check = row['checks'][key]
                    self.assertEqual(result['result'], 'AGREE' if scale < 1 else 'DIFFERENT')
                    self.assertEqual(check['agree'], scale < 1)
                    self.assertEqual(check['tolerance'], limit)
                    self.assertAlmostEqual(check['difference'], delta, delta=1e-10)
                    self.assertIn('tool', check)
                    self.assertIn('other', check)

    def test_settings_pressure_pre_concentration_corrections_and_symmetry(self):
        check = self.compare()
        self.assertEqual(check['result'], 'AGREE')
        self.assertEqual(self.compute.call_args.kwargs, dict(
            QS='grimme', QH=False, s_freq_cutoff=100, inertia='global', freq_scale_factor=1.,
            zpe_scale_factor=1., symm=False, temperature=325., concentration=2.*101.325/(325.*8.3144621)))
        self.assertEqual(check['settings'], self.compute.call_args.kwargs)
        self.assertEqual(check['states'][0]['checks']['geometry_symmetry_number'],
                         dict(status='not checked', reason=self.rules['not_checked']['symmetry_from_geometry']))
        self.thermo.symmno = 2
        self.assertFalse(self.compare()['states'][0]['checks']['printed_symmetry_number']['agree'])
        self.packages['cclib'].parser.utils.convertor.assert_called_with(-10., 'eV', 'hartree')

    def test_pymsym_geometry_and_changed_count(self):
        sym = SimpleNamespace(__version__='stand-in', get_symmetry_number=Mock(return_value=1))
        with patch.dict(sys.modules, dict(self.packages, pymsym=sym)):
            self.packages = verify.load_packages()
            self.assertEqual(self.compare()['result'], 'AGREE')
            sym.get_symmetry_number.assert_called_once_with([1,17], self.xyz)
            sym.get_symmetry_number.return_value = 2
            row = self.compare()['states'][0]
            self.assertEqual(row['result'], 'DIFFERENT')
            self.assertEqual(row['checks']['geometry_symmetry_number']['difference'], 1)

    def test_one_atom_unresolved_and_combined_states(self):
        self.state.update(atoms=['Cl'])
        self.table['states'] += [dict(self.state, id='b', status='unresolved'),
                                 dict(self.state, id='ab|b'), dict(self.state, id='ab + b')]
        result = self.compare()
        first, second = result['states']
        self.assertEqual(result['counts'], dict(agree=1, differ=0, not_checked=1))
        self.assertEqual(second['reason'], 'state is unresolved')
        self.assertEqual(first['checks']['quasi_harmonic_shift']['reason'], self.rules['not_checked']['one_atom'])
        self.ccread.assert_called_once()
        self.compute.assert_not_called()
        self.state.update(e=-1.1)
        row = self.compare()['states'][0]
        self.assertFalse(row['checks']['table_energy']['agree'])
        self.assertTrue(row['checks']['single_point_energy']['agree'])

    def test_ethylene_report_table_evidence(self):
        self.table['conventions']['symmetry_number'] = 1
        self.state.update(g=-1., evidence={key: dict(attempt=role, output_sha256=self.evidence[role]['log_sha256'])
                          for key, role in [('minimum', 'frequency'), ('single_point', 'single_point')]})
        for key in ('atoms', 'standard_shift_kcal', 'symmetry_number'):
            del self.state[key]
        self.assertEqual(self.compare()['result'], 'AGREE')
        self.state['evidence']['minimum']['output_sha256'] = 'f'*64
        self.assertIn('hash differs', self.compare()['states'][0]['error'])

    def test_mode_count_and_atom_sequence_are_required(self):
        self.cclib.vibfreqs = [400.]
        self.thermo.im_frequency_wn = []
        self.cclib.atomnos = [17,1]
        row = self.compare()['states'][0]
        self.assertEqual(row['result'], 'DIFFERENT')
        for key in ('geometry', 'cclib_frequencies', 'goodvibes_frequencies'):
            self.assertFalse(row['checks'][key]['agree'])
            self.assertIn('reason', row['checks'][key])

    def test_hash_mismatch_refuses_file_before_parsing(self):
        self.evidence['single_point']['log_sha256'] = 'f'*64
        row = self.compare()['states'][0]
        self.assertEqual(row['result'], 'DIFFERENT')
        self.assertIn('hash differs', row['error'])
        self.ccread.assert_not_called()
        verify.parse.assert_not_called()

    def test_reader_error_is_one_line_and_next_state_is_checked(self):
        def fail(*args, **kwargs):
            print('reader output')
            logging.error('reader log')
            raise RuntimeError('bad\nfile')
        self.compute.side_effect = fail
        self.table['states'].append(dict(self.state, id='cl', atoms=['Cl']))
        with contextlib.redirect_stderr(io.StringIO()) as stderr, contextlib.redirect_stdout(io.StringIO()) as stdout:
            result = self.compare()
        self.assertEqual(result['states'][0]['error'], 'RuntimeError: bad file')
        self.assertEqual(result['counts'], dict(agree=1, differ=1, not_checked=0))
        self.assertEqual(stdout.getvalue()+stderr.getvalue(), '')


class OptionalPackages(ProjectCase):
    def test_missing_package_preflight_writes_nothing(self):
        self.start()
        def snapshot():
            return {p.relative_to(self.root): (p.stat().st_size, p.stat().st_mtime_ns)
                    for p in self.root.rglob('*') if p.is_file()}
        before = snapshot()
        doc = (DATA/'docs/CROSS-CHECK.md').read_text(encoding='utf-8').splitlines()
        install = next(line for line in doc if line.startswith('.venv') and
                       ('windows' if sys.platform == 'win32' else 'macos') in line)
        for name in ('goodvibes', 'cclib'):
            blocked = {'cclib': SimpleNamespace(), 'goodvibes': SimpleNamespace(), name: None}
            with self.subTest(name=name), patch.dict(sys.modules, blocked), contextlib.redirect_stdout(io.StringIO()) as out:
                rc = cli.main(['energies', '--project', str(self.root), '--cross-check'])
                error = json.loads(out.getvalue())['error']
                self.assertEqual(rc, 1)
                self.assertIn('Cannot import '+name, error)
                self.assertIn(install, error)
                self.assertEqual(snapshot(), before)

    def test_default_commands_never_import_optional_readers(self):
        self.start()
        self.finish('minimum')
        script = """import sys
class Block:
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'goodvibes', 'cclib', 'pymsym'}:
            raise AssertionError(fullname)
sys.meta_path.insert(0, Block())
import agentdft
from agentdft.cli import main
assert main(['energies', '--project', sys.argv[1]]) == 0
assert main(['report', '--project', sys.argv[1]]) == 0
assert main(['review', 'packet', '--table', '--project', sys.argv[1]]) == 0
"""
        env = dict(os.environ, PYTHONPATH=str(DATA/'src'))
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(self.root)],
                              env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
