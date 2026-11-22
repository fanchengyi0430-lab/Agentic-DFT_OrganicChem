import unittest
from agentdft.controller.recovery import recover
from agentdft.io import DATA, read_json
from tests.unit.test_general_gates import frame, spectrum


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.table = read_json(DATA/'references/recovery.json')
        self.route = '#p M062X/6-31G(d) SCF=(Tight,MaxCycle=256) Opt=(TS,Tight,CalcFC,MaxCycles=160)'
        self.raw = (self.route+'\n-----\n'+frame(1.1)+'SCF Done: E(RHF) = -21.0 A.U.\n'
                    +frame(1.2)+'SCF Done: E(RHF) = -20.0 A.U.\n'+spectrum()).encode()

    def apply(self, code, history=(), **choice):
        job = dict(kind='ts',input=dict(type='parent'))
        route = self.route
        if code=='irc_direction':
            job = dict(kind='irc',input=dict(type='checkpoint',direction='Reverse'))
            route = 'IRC=(RCFC,Reverse,MaxPoints=80,StepSize=10)'
        return recover(self.table, job, dict(disposition='RETRY', retry_code=code), choice, history,
                       self.raw,route,None,dict(limit_minutes=10),dict(limit_minutes=20))

    def test_recipes(self):
        for code in ('max_steps','freq_recheck','incomplete','internal_coordinates'):
            route,rows,_ = self.apply(code)
            self.assertEqual(route,self.route)
            self.assertEqual(rows[1][1],'1.2')
        self.assertIn('Cartesian',self.apply('internal_coordinates',['internal_coordinates'])[0])
        self.assertIn('XQC,MaxCycle=512',self.apply('scf_failure')[0])
        self.assertNotEqual(float(self.apply('small_imaginary')[1][1][1]),1.2)
        route,rows,_ = self.apply('max_steps',recipe='oscillating')
        self.assertIn('RecalcFC=20',route)
        self.assertEqual(rows[1][1],'1.1')
        for history, option in [([], 'MaxStep=10'), (['ts_search'], 'NoEigenTest')]:
            self.assertIn(option,self.apply('max_steps',history,recipe='ts_search',step=1)[0])
        with self.assertRaises(ValueError):
            self.apply('max_steps',recipe='ts_search')
        self.assertIn('Reverse,MaxPoints=80',self.apply('irc_direction')[0])
        self.assertIn('MaxPoints=40,StepSize=5',self.apply('irc_direction',['irc_direction'])[0])
        for code in ('memory','disk'):
            with self.assertRaises(ValueError):
                self.apply(code)
            self.assertEqual(self.apply(code,resources=dict(limit_minutes=15))[2]['limit_minutes'],15)
        with self.assertRaises(ValueError):
            self.apply('incomplete',resources=dict(limit_minutes=21))
