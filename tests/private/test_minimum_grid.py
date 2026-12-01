"""Exercise both recorded holds and hypothetical grid continuations offline."""
import json
import shutil

from agentdft.codes.gaussian16.inputs import final_input_rows
from agentdft.codes.gaussian16.parser import displace
from agentdft.controller import Controller
from agentdft.io import DATA, read_json
from agentdft.project import initialize
from tests.support import ProjectCase


class RecordedMinimumRetry(ProjectCase):
    def test_return_to_same_energy_advances_the_grid(self):
        first = list((DATA/'private-fixtures').glob('*/*-1-input.gjf'))
        if not first:
            self.skipTest('Requires two local minimum attempts.')
        source, = first
        base = source.name.removesuffix('1-input.gjf')
        def fixture(n, name):
            return (source.parent/f'{base}{n}-{name}').read_bytes()
        def molecule(deck):
            return [line.split() for line in deck.decode('ascii').split('\n\n')[2].splitlines()[1:]]
        folder = self.root.parent/'example'
        shutil.copytree(DATA/'examples/radical-closure', folder)
        plan = read_json(folder/'plan.json')
        product = plan['steps'][0]['products'][0]['species_id']
        key, job = next((k,j) for k,j in plan['jobs'].items() if j['species']==product
                        and j['kind']=='min' and j['input']['type']=='file')
        # Start the standalone minimum from the recorded end geometry.
        rows = molecule(fixture(1,'input.gjf').replace(b'\r\n', b'\n'))
        (folder/job['input']['file']).write_text('\n'.join([str(len(rows)), 'minimum', *map(' '.join,rows)])+'\n')
        job['max_attempts'] = 4
        (folder/'plan.json').write_text(json.dumps(plan),encoding='utf8')
        raw = fixture(2,'output.log')
        raised = raw.replace(b'Temperature=298.15 Pressure=1', b'Temperature=298.15 Pressure=1 CPHF(Grid=UltraFine)', 1)
        for n,log in enumerate((fixture(1,'output.log'),raw,raised,
                                raised.replace(b'Int=UltraFine',b'Int=SuperFine',1)),1):
            (folder/f'{key}.{n}.log').write_bytes(log)
        initialize(self.root,folder/'rehearsal-site.toml',plan_path=folder/'plan.json',replay_dir=folder)
        self.ctrl = Controller(self.root)
        def retry():
            result = self.finish(key)
            self.assertEqual(result['verdict'],'HOLD')
            self.ctrl.decide(result['attempt'],'minimum','retry','Review the surviving mode.',dict(recipe='follow_imaginary'))
            return self.ctrl.show_job(key)['input.gjf'].encode('ascii')
        displaced = retry()
        self.assertEqual(molecule(displaced),molecule(fixture(2,'input.gjf').replace(b'\r\n',b'\n')))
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
