import unittest

from agentdft.codes.gaussian16.inputs import make_input
from agentdft.codes.gaussian16.distances import set_distances
from agentdft.io import DATA, read_json


class JobInputs(unittest.TestCase):
    def test_layouts(self):
        p = dict(species=[dict(id='gas', atoms=['H','H'], bonds=[[1,2]], charge=0, multiplicity=1)],
                 resources=dict(cores=2,gaussian_gb=1), temperature_k=300,pressure_atm=1)
        protocol = read_json(DATA/'references/protocols/m062x-631gd-6311pgdp-gas-tight.json')
        rows = [['H','0.000000','0.000000','0.000000'],['H','0.700000','0.000000','0.000000']]
        for kind in ('min','constrained','constrained_freq','ts','irc','sp'):
            job = dict(kind=kind,species='gas',input=dict(type='file'),move=dict(atoms=[2]))
            if kind == 'irc':
                job['input'] = dict(type='checkpoint',direction='Reverse',force_constants=False)
            deck = make_input(job,p,protocol,roles=dict(frozen_pairs=[dict(pair=[1,2],target=0.8)]),
                              rows=None if kind=='irc' else rows,from_file=kind!='sp').decode()
            self.assertIn('#p M062X/',deck)
            if kind=='irc':
                self.assertIn('%oldchk=parent.chk',deck)
                self.assertIn('IRC=(CalcFC,Reverse',deck)
                self.assertEqual(len(deck.strip().split('\n\n')),1)
            elif kind.startswith('constrained'):
                self.assertIn('0.8000000000',deck)
                self.assertTrue(deck.endswith('\nB 1 2 F\n\n'))
            elif kind=='sp':
                self.assertIn('0.700000 ',deck)
            else:
                self.assertIn('0.7000000000',deck)
        guess = dict(kind='constrained', species='gas', input=dict(type='parent'), move=dict(atoms=[2]))
        deck = make_input(guess, p, protocol, roles=dict(frozen_pairs=[dict(pair=[1,2], target=0.8)]), rows=rows)
        self.assertIn(b'H 0.000000 0.000000 0.000000\n', deck)
        self.assertIn(b'0.8000000000', deck)
        xyz = set_distances([[0,0,0],[1,0,0]], [dict(pair=[1,2],target=0.8)], dict(method='relax',atoms=[2]), [])
        self.assertEqual(xyz[0],[0,0,0])
        self.assertAlmostEqual(xyz[1][0],0.8)
