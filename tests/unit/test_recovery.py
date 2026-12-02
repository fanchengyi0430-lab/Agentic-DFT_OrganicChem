import unittest
from math import dist
from agentdft.codes.gaussian16.inputs import final_input_rows, route_for
from agentdft.codes.gaussian16.parser import displace
from agentdft.controller.recovery import recover, same_input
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
            route,rows,_,_ = self.apply(code)
            self.assertEqual(route,self.route)
            self.assertEqual(rows[1][1],'1.2')
        self.assertIn('Cartesian',self.apply('internal_coordinates',['internal_coordinates'])[0])
        self.assertIn('XQC,MaxCycle=512',self.apply('scf_failure')[0])
        self.assertEqual(self.apply('small_imaginary')[1],
                         [['C','0.0000000000','0.0000000000','0.0000000000'],
                          ['C','1.3000000000','0.0000000000','0.0000000000'],
                          ['C','0.0000000000','0.9000000000','0.0000000000']])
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

    def test_lowest_step_then_oscillating(self):
        route = 'Opt=(Tight,CalcFC,MaxCycles=200)'
        def retry(recipe, history=(), kind='min', code='max_steps', disposition='RETRY'):
            return recover(self.table, dict(kind=kind, input=dict(type='file')),
                           dict(disposition=disposition, retry_code=code, checks=[]),
                           dict(recipe=recipe), history, self.raw, route, None, {}, {})
        for recipe, history, expected in [('lowest_step', [], route),
                                          ('oscillating', ['lowest_step'], route.replace('CalcFC', 'RecalcFC=20'))]:
            changed, rows, _, preview = retry(recipe, history)
            self.assertEqual((changed, rows[1][1], preview['kind']), (expected, '1.1', recipe))
            with self.assertRaisesRegex(ValueError, 'already been used'):
                retry(recipe, [*history, recipe])
            for kind in ('ts', 'constrained', 'constrained_freq'):
                with self.assertRaisesRegex(ValueError, 'minimum'):
                    retry(recipe, history, kind=kind)
            with self.assertRaisesRegex(ValueError, 'max_steps'):
                retry(recipe, history, code='scf_failure')
            with self.assertRaisesRegex(ValueError, 'HOLD'):
                retry(recipe, history, disposition='HOLD')
        with self.assertRaisesRegex(ValueError, 'lowest_step.*first'):
            retry('oscillating')
        self.table['revision'] = 7
        with self.assertRaisesRegex(ValueError, 'revision 8'):
            retry('lowest_step')

    def test_oscillating_recipe_is_pinned(self):
        self.table['revision'] = 7
        del self.table['recipes']['lowest_step']
        job = dict(kind='min', input=dict(type='file'))
        route = 'Opt=(Tight,CalcFC,MaxCycles=200)'
        def retry(code, history=()):
            return recover(self.table, job, dict(disposition='RETRY', retry_code=code),
                           dict(recipe='oscillating'), history, self.raw, route, None, {}, {})
        changed, rows, _, preview = retry('max_steps')
        self.assertEqual(changed, 'Opt=(Tight,RecalcFC=20,MaxCycles=200)')
        self.assertEqual(rows[1][1], '1.1')
        self.assertEqual(preview['kind'], 'oscillating')
        with self.assertRaisesRegex(ValueError, 'max_steps'):
            retry('scf_failure')
        for kind in ('ts', 'constrained'):
            job['kind'] = kind
            with self.assertRaisesRegex(ValueError, 'minimum'):
                retry('max_steps')
        self.table['revision'] = 6
        changed, rows, _, preview = retry('max_steps', ['oscillating'])
        self.assertEqual((changed, rows[1][1], preview), ('Opt=(Tight,MaxCycles=200,RecalcFC=20)', '1.1', None))

    def test_irc_direction_ladder_is_pinned(self):
        code = 'irc_direction'
        short = 'IRC=(RCFC,Forward,MaxPoints=40,StepSize=5)'
        self.assertEqual(self.table['revision'], 8)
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
            route, rows, resources, _ = self.follow(history=prior)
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
        with self.assertRaisesRegex(ValueError, 'limit of 3 uses'):
            self.follow(history=['follow_imaginary']*3)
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

    def test_both_imaginary_recipes_share_the_protocol_grid_ladder(self):
        job = dict(kind='min',input=dict(type='file'))
        limits = dict(limit_minutes=20)
        def build(route, code, history, previous, value, minutes=None):
            held = code == 'follow_imaginary'
            gate = dict(disposition='HOLD' if held else 'RETRY', reasons=['imaginary_frequency' if held else code],
                        retry_code=None if held else code, measurements=dict(energy_hartree=-20),
                        checks=[dict(check='imaginary frequencies',ok=False,value=[value])])
            choice = dict(recipe=code)
            if minutes is not None:
                choice['resources'] = dict(limit_minutes=minutes)
            return recover(self.table,job,gate,choice,history,self.raw,route,None,dict(limit_minutes=10),
                           limits,previous_energy=previous)
        for path in (DATA/'references/protocols').glob('*.json'):
            base = route_for(job,read_json(path),dict(temperature_k=300,pressure_atm=1))
            for first,second in [('follow_imaginary','small_imaginary'),('small_imaginary','follow_imaginary'),
                                 ('small_imaginary','small_imaginary'),('follow_imaginary','follow_imaginary')]:
                with self.subTest(protocol=path.stem,first=first,second=second):
                    mode = -49.9 if second == 'small_imaginary' else -50.7
                    route,rows,_,preview = build(base,first,[],None,-50.7 if first=='follow_imaginary' else -49.9)
                    self.assertEqual((route,rows,preview['kind']), (base,displace(self.raw,self.table['recipes'][first]['displacement_angstrom']),'displace'))
                    route,rows,res,preview = build(base,second,[first],-20.000001,mode,20)
                    self.assertEqual(route,base+' CPHF(Grid=UltraFine)')
                    self.assertEqual((rows,res,preview['kind']),(final_input_rows(self.raw),limits,'frequency_grid'))
                    finer,rows,_,preview = build(route,second,[first,second],-20,mode,11)
                    self.assertEqual(finer,route.replace('Int=UltraFine','Int=SuperFine').replace('Int=ultrafine','Int=SuperFine'))
                    self.assertEqual(rows,displace(self.raw,self.table['recipes'][second]['displacement_angstrom']))
                    self.assertEqual(preview['kind'],'finer_grid')
                    with self.assertRaisesRegex(ValueError,'real or the method cannot settle it'):
                        build(finer,first,[first,second,second],-20,mode)
                    self.assertEqual(build(base,second,[first],-20.0000011,mode)[3]['kind'],'displace')
                    for minutes in (9,10,21):
                        with self.assertRaises(ValueError):
                            build(base,second,[first],-20,mode,minutes)
            self.assertEqual(build(base,'follow_imaginary',['small_imaginary'],-20,-100)[3]['kind'],'displace')
            self.assertEqual(build(base,'small_imaginary',['small_imaginary','resubmit'],-20,-49)[3]['kind'],'displace')

    def test_repeat_coordinate_tolerance_is_inclusive(self):
        deck = b'%chk=output.chk\n# route\n\nminimum\n\n0 1\nH 1.0 0.0 0.0\n\n'
        self.assertTrue(same_input(deck,deck.replace(b'1.0',b'1.0001')))
        self.assertFalse(same_input(deck,deck.replace(b'1.0',b'1.00010001')))
        self.assertFalse(same_input(deck,deck.replace(b'# route',b'# other')))
