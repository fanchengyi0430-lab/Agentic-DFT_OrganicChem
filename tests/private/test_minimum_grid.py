"""Replay the two held minima, the one-state pilot and hypothetical grid continuations."""
import json
import shutil

from agentdft.codes.gaussian16.inputs import final_input_rows
from agentdft.codes.gaussian16.parser import displace
from agentdft.controller import Controller
from agentdft.io import DATA, read_json
from agentdft.project import initialize
from tests.support import ProjectCase


def molecule(deck):
    return [line.split() for line in deck.decode('ascii').replace('\r\n','\n').split('\n\n')[2].splitlines()[1:]]


class RecordedMinimumRetry(ProjectCase):
    def fixtures(self, folder):
        source = DATA/'private-fixtures'/folder
        if not source.is_dir():
            self.skipTest('Requires the local minimum attempts.')
        first, = source.glob('*-1-input.gjf')
        prefix = first.name.removesuffix('1-input.gjf')
        return lambda n, name: (source/f'{prefix}{n}-{name}').read_bytes()

    def replay(self, fixture, logs):
        folder = self.root.parent/'example'
        shutil.copytree(DATA/'examples/radical-closure', folder)
        plan = read_json(folder/'plan.json')
        product = plan['steps'][0]['products'][0]['species_id']
        key, job = next((k,j) for k,j in plan['jobs'].items() if j['species']==product
                        and j['kind']=='min' and j['input']['type']=='file')
        # Start the standalone minimum from the recorded end geometry.
        rows = molecule(fixture(1,'input.gjf'))
        (folder/job['input']['file']).write_text('\n'.join([str(len(rows)), 'minimum', *map(' '.join,rows)])+'\n')
        job['max_attempts'] = len(logs)
        (folder/'plan.json').write_text(json.dumps(plan),encoding='utf8')
        for n,log in enumerate(logs,1):
            (folder/f'{key}.{n}.log').write_bytes(log)
        initialize(self.root,folder/'rehearsal-site.toml',plan_path=folder/'plan.json',replay_dir=folder)
        self.ctrl = Controller(self.root)
        return key

    def test_return_to_same_energy_advances_the_grid(self):
        fixture = self.fixtures('radical-product-end-2026-11-30')
        raw = fixture(2,'output.log')
        raised = raw.replace(b'Temperature=298.15 Pressure=1', b'Temperature=298.15 Pressure=1 CPHF(Grid=UltraFine)', 1)
        key = self.replay(fixture, [fixture(1,'output.log'),raw,raised,
                                    raised.replace(b'Int=UltraFine',b'Int=SuperFine',1)])
        def retry():
            result = self.finish(key)
            self.assertEqual(result['verdict'],'HOLD')
            self.ctrl.decide(result['attempt'],'minimum','retry','Review the surviving mode.',dict(recipe='follow_imaginary'))
            return self.ctrl.show_job(key)['input.gjf'].encode('ascii')
        displaced = retry()
        self.assertEqual(molecule(displaced),molecule(fixture(2,'input.gjf')))
        frequency = retry()
        self.assertIn(b'Int=UltraFine',frequency)
        self.assertIn(b'CPHF(Grid=UltraFine)',frequency)
        self.assertEqual(molecule(frequency),final_input_rows(raw))
        finer = retry()
        self.assertIn(b'Int=SuperFine',finer)
        self.assertIn(b'CPHF(Grid=UltraFine)',finer)
        self.assertEqual(molecule(finer),displace(raw,.25))
        with self.assertRaisesRegex(ValueError,'real or the method cannot settle it'):
            retry()

    def test_attended_pilot_checks(self):
        fixture = self.fixtures('cpm-end-pilot-2026-11-30')
        key = self.replay(fixture, [fixture(n,'output.log') for n in (1,2,3)])
        # On the default grid the first value before projection is the soft mode itself, not a rotation.
        for n, (verdict, first, residuals, largest) in enumerate([
                ('HOLD', -63.6008, [-8.6610, 0.0006, 0.0007, 0.0010, 12.8048, 29.2295], 29.2295),
                ('HOLD', -63.6371, [-8.6635, -0.0004, 0.0003, 0.0007, 12.8051, 29.2209], 29.2209),
                ('PASS', -12.0391, [-12.0391, -0.0007, -0.0004, 0.0004, 4.9232, 12.5197], 12.5197)], 1):
            with self.subTest(attempt=n):
                result = self.finish(key)
                checked = read_json(self.root/'gates'/(result['attempt']+'.json'))
                recorded = json.loads(fixture(n,'gate.json'))
                for field in ('disposition','reasons','warnings'):
                    self.assertEqual(checked[field], recorded[field])
                self.assertEqual(checked['disposition'], verdict)
                m = checked['measurements']
                low = m['low_frequencies_before_projection_cm1']
                self.assertEqual((len(low), low[0]), (9, first))
                self.assertEqual(m['rotation_translation_residuals_cm1'], residuals)
                self.assertEqual(m['largest_residual_cm1'], largest)
                if n == 3:
                    self.assertEqual(m['recovery_grid'], recorded['measurements']['recovery_grid'])
                else:
                    self.assertNotIn('recovery_grid', m)
                    self.ctrl.decide(result['attempt'],'minimum','retry','Review the surviving mode.',
                                     dict(recipe='follow_imaginary'))
