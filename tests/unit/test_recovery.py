import unittest
from math import dist
from agentdft.controller.recovery import recover
from agentdft.io import DATA, read_json
from tests.unit import test_general_gates as fixtures


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.table = read_json(DATA/'references/recovery.json')
        self.route = '#p M062X/6-31G(d) SCF=(Tight,MaxCycle=256) Opt=(TS,Tight,CalcFC,MaxCycles=160)'
        self.raw = (self.route+'\n-----\n'+fixtures.frame(1.1)+'SCF Done: E(RHF) = -21.0 A.U.\n'
                    +fixtures.frame(1.2)+'SCF Done: E(RHF) = -20.0 A.U.\n'+fixtures.spectrum()).encode()

    def apply(self, code, history=(), **choice):
        job = dict(kind='ts',input=dict(type='parent'))
        route = self.route
        if code=='irc_direction':
            job = dict(kind='irc',input=dict(type='checkpoint',direction='Forward'))
            route = 'IRC=(RCFC,Forward,MaxPoints=80,StepSize=10)'
        return recover(self.table, job, dict(disposition='RETRY', retry_code=code), choice, history,
                       self.raw,route,None,dict(limit_minutes=10),dict(limit_minutes=20))

    def test_recipes(self):
        for code in ('max_steps','freq_recheck','incomplete','internal_coordinates'):
            route,rows,_ = self.apply(code)
            self.assertEqual(route,self.route)
            self.assertEqual(rows[1][1],'1.2')
        self.assertIn('Cartesian',self.apply('internal_coordinates',['internal_coordinates'])[0])
        self.assertIn('XQC,MaxCycle=512',self.apply('scf_failure')[0])
        self.assertEqual(self.apply('small_imaginary')[1],
                         [['C','0.0000000000','0.0000000000','0.0000000000'],
                          ['C','1.3000000000','0.0000000000','0.0000000000'],
                          ['C','0.0000000000','0.9000000000','0.0000000000']])
        route,rows,_ = self.apply('max_steps',recipe='oscillating')
        self.assertIn('RecalcFC=20',route)
        self.assertEqual(rows[1][1],'1.1')
        for history, option in [([], 'MaxStep=10'), (['ts_search'], 'NoEigenTest')]:
            self.assertIn(option,self.apply('max_steps',history,recipe='ts_search',step=1)[0])
        with self.assertRaises(ValueError):
            self.apply('max_steps',recipe='ts_search')
        for code in ('memory','disk'):
            with self.assertRaises(ValueError):
                self.apply(code)
            self.assertEqual(self.apply(code,resources=dict(limit_minutes=15))[2]['limit_minutes'],15)
        with self.assertRaises(ValueError):
            self.apply('incomplete',resources=dict(limit_minutes=21))

    def test_irc_direction_ladder_is_pinned(self):
        code = 'irc_direction'
        short = 'IRC=(RCFC,Forward,MaxPoints=40,StepSize=5)'
        self.assertEqual(self.table['revision'], 5)
        self.assertEqual(self.apply(code)[0], short)
        with self.assertRaisesRegex(ValueError, '^recovery ladder exhausted$'):
            self.apply(code, [code])
        self.table['revision'] = 4
        self.table['recipes'][code]['changes'] = ['one_direction', 'short_direction']
        self.assertEqual(self.apply(code)[0], 'IRC=(RCFC,Forward,MaxPoints=80,StepSize=10)')
        self.assertEqual(self.apply(code, [code])[0], short)

    def follow(self, *, kind='min', disposition='HOLD', reasons=None, bonds=True, history=(), recheck=True, imaginary=True, **extra):
        checks = [dict(check='imaginary frequencies',ok=not imaginary,value=[-120] if imaginary else []),
                  dict(check='frequency geometry convergence',ok=recheck),
                  dict(check='intended bonds and nonbonded contacts',ok=bonds)]
        verdict = dict(disposition=disposition, reasons=['imaginary_frequency'] if reasons is None else reasons, checks=checks)
        route = '# HF/test Opt=Tight Freq'
        raw = fixtures.GeneralGates().optimization(route=route, last_x=1.0)
        raw = raw.replace(b'2 6 1 0 0 0 1 0', b'2 6 3 4 0 0 1 0')
        return recover(self.table, dict(kind=kind,input=dict(type='irc_end')), verdict, dict(recipe='follow_imaginary', **extra),
                       history, raw, route, None, dict(cores=4), dict(cores=4))

    def test_follow_imaginary_uses_the_pinned_displacement(self):
        for prior in ([], ['follow_imaginary'], ['small_imaginary']*2):
            route, rows, resources = self.follow(history=prior)
            self.assertEqual((route, resources), ('# HF/test Opt=Tight Freq', dict(cores=4)))
            distances = [dist(list(map(float, row[1:])), xyz) for row,xyz in zip(rows, [(0,0,0),(1,0,0),(0,1,0)])]
            for measured, expected in zip(distances, [0,0.25,0.05]):
                self.assertAlmostEqual(measured, expected)

    def test_follow_imaginary_refusals(self):
        refused = '^follow_imaginary requires a minimum held for an imaginary frequency with every other check passed '
        for case in [dict(kind='ts'), dict(reasons=['imaginary_frequency','connectivity_mismatch']),
                     dict(bonds=False), dict(disposition='RETRY'), dict(resources={}), dict(step=1), dict(source_attempt='old')]:
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, refused):
                self.follow(**case)
        with self.assertRaisesRegex(ValueError, '^follow_imaginary already used twice for this job$'):
            self.follow(history=['follow_imaginary']*2)
        missed = dict(reasons=['freq_recheck','imaginary_frequency'], recheck=False)
        self.assertEqual(self.follow(**missed)[0], '# HF/test Opt=Tight Freq')
        for case in [dict(reasons=['freq_recheck'], recheck=False, imaginary=False), dict(missed, bonds=False),
                     dict(reasons=['freq_recheck','imaginary_frequency','connectivity_mismatch'], recheck=False),
                     dict(missed, recheck=True, imaginary=False)]:
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, refused):
                self.follow(**case)
        recipe = self.table['recipes']['follow_imaginary']
        tolerated = {key: recipe.pop(key) for key in ('tolerated_reasons','tolerated_checks')}
        with self.assertRaisesRegex(ValueError, refused):
            self.follow(**missed)
        self.assertEqual(self.follow()[0], '# HF/test Opt=Tight Freq')
        recipe.update(tolerated)
        self.table['recipes']['follow_imaginary']['lead_selected'] = False
        with self.assertRaisesRegex(ValueError, refused):
            self.follow()

    def test_follow_imaginary_requires_revision_and_recipe(self):
        revision = '^follow_imaginary requires recovery table revision 3$'
        self.table['revision'] = 2
        with self.assertRaisesRegex(ValueError, revision):
            self.follow()
        del self.table['recipes']['follow_imaginary']
        with self.assertRaisesRegex(ValueError, revision):
            self.follow()
        self.table['revision'] = 3
        with self.assertRaisesRegex(ValueError, revision):
            self.follow()
