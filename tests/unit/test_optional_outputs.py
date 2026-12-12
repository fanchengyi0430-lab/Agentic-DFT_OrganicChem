import ast
from math import cos, pi, sin
import unittest
from agentdft.codes.gaussian16.parser import ERRORS
from agentdft.controller import TERMINAL
from agentdft.io import DATA, read_json
from agentdft.report.decisions import wording
from agentdft.report.structures import view
from agentdft.report.si import methods


class OptionalOutputTests(unittest.TestCase):
    def test_wording_covers_checks_recipes_decisions_and_checkpoints(self):
        wording_file = read_json(DATA/'references/plain-language.json')
        expected = set(ERRORS) | {'scheduler_'+s.lower() for s in TERMINAL if s!='COMPLETED'}
        for path in (DATA/'references/gates').glob('*.json'):
            rule = read_json(path)
            expected.update(rule.get('termination',{}))
            expected.update(v for k,v in rule.get('location',{}).items() if k.endswith('_reason'))
            expected.update(v for k,v in rule.items() if k.endswith(('_reason','_retry_code')))
        expected.update({'inconsistent_log', 'missing_minimum_measurements',
                         'displaced_sides_ambiguous', 'displaced_end_not_below_ts'})
        for label in ('energy_hartree','distance_angstrom','frequency_cm1'):
            expected.update(prefix+label for prefix in ('pilot_count_','pilot_difference_'))
        kinds = {'retry','close','explained-difference','agree','disagree','cannot-tell','PASS','HOLD','RETRY','ERROR'}
        for path in (DATA/'src/agentdft').rglob('*.py'):
            for c in ast.walk(ast.parse(path.read_bytes())):
                if not isinstance(c,ast.Call) or not isinstance(c.func,ast.Attribute) or len(c.args)<5:
                    continue
                code = c.args[4]
                if c.func.attr=='check' and path.parent.name=='gates':
                    options = [code.body,code.orelse] if isinstance(code,ast.IfExp) else [code]
                    expected.update(v.value for v in options if isinstance(v,ast.Constant))
                if c.func.attr=='decision' and isinstance(code,ast.Constant):
                    kinds.add(code.value)
        for key,codes in [('reasons',expected),('recipes',read_json(DATA/'references/recovery.json')['recipes']),
                          ('decisions',kinds),('checkpoints',{'plan','ts','irc','table','job'})]:
            self.assertEqual(set(wording_file[key]),set(codes))
            for phrase in wording_file[key].values():
                self.assertLessEqual(len(phrase.split()),30)
            self.assertEqual(wording(wording_file,key,'NEW'),'(no plain wording on file for NEW)')

    def test_ring_and_orientation_invariance(self):
        ring = [(cos(i*pi/3),sin(i*pi/3),0) for i in range(6)]
        choice,xy = view(['C']*6,ring)
        self.assertEqual(choice,1)
        self.assertTrue(all(abs(z)<1e-9 for x,y,z in xy))
        for xyz in [ring,[*ring[:4],(.4,.6,1),(-1,-.2,.3)]]:
            rotated = [(2+z,-1+x*cos(.81)-y*sin(.81),4+x*sin(.81)+y*cos(.81)) for x,y,z in xyz]
            first,second = [view(['C']*6,p) for p in [xyz,rotated]]
            self.assertEqual(first[0],second[0])
            for a,b in zip(first[1],second[1]):
                for x,y in zip(a,b):
                    self.assertAlmostEqual(x,y,places=8)

    def test_state_specific_methods_and_references(self):
        ref = read_json(DATA/'references/si.json')
        protocol = read_json(DATA/'references/protocols/m062x-631gd-6311pgdp-gas-tight.json')
        protocol.update(solvent=dict(model='PCM',name='water'),dispersion='example correction')
        protocol['opt_freq']['basis']='Example'
        protocol['single_point']['basis']='6-31G(d)'
        records = [dict(state=dict(name=name,gq=None),revisions=[v],citation=None,kind='transition state',
                        tight=tight,connected=tight,species=dict(atoms=['Cl'])) for name,v,tight in [('A','C.01',True),('B','B.01',False)]]
        table = dict(protocol=protocol,conventions=dict(temperature_k=300,pressure_atm=1),states=[],differences=[])
        paragraph,refs = methods(table,records,ref)
        for phrase in ('For A, all calculations','For B, all calculations','For A, tight optimization','For A, each transition state was connected',
                       'with the PCM solvent model for water','Dispersion: example correction.'):
            self.assertIn(phrase,paragraph)
        self.assertIn('(no reference on file for Example)',refs)
        self.assertIn(ref['citations']['third_period']['6-31G(d)'],refs)
        self.assertTrue(set(ref['citations']['irc'])<=set(refs))
