import contextlib
import io
import json
import os
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft import cli
from agentdft.codes.gaussian16.inputs import route_for
from agentdft.energy.pathway import difference, effective_barrier, pathways, state_energy
from agentdft.io import DATA, EXAMPLE, read_json
from tests.support import ProjectCase
from tests.sim import test_plan_execution as replay
from tests.unit import test_general_gates as f


class PathwayTests(ProjectCase):
    def command(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main([*args, '--project', str(self.root)])
        self.assertEqual(rc, 0, out.getvalue())
        return json.loads(out.getvalue())['result']

    def open_pathway(self, zero='a'):
        plan = read_json(EXAMPLE / 'plan.json')
        plan.update(pilot='offline', protocol_id='m062x-631gd-6311pgdp-gas-tight', temperature_k=300)
        bonds = [[1,2], [2,3], [1,3]]
        plan['species'][0].update(atoms=['C']*3, bonds=bonds, expected_symmetry_number=2)
        plan['jobs'] = {}
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        logs = {}
        folder = self.root.parent
        state_rows = ['state,small_job,sp_job,species,origin,name']
        names = dict(a='Reactant chair', s='Chair saddle', b='Product minimum')
        for name, kind, energy in [('a','min',-20.1), ('s','ts',-20.08), ('b','min',-20.12)]:
            job = dict(kind=kind, species='s1', input=dict(type='file', file='ethylene.xyz'))
            if kind == 'ts':
                job['roles'] = dict(reacting_pairs=[dict(pair=[1,2],sense='forming')])
            sp = dict(kind='sp', species='s1', parent=name, input=dict(type='parent'))
            plan['jobs'].update({name:job, name+'sp':sp})
            logs[name] = f.GeneralGates().optimization(route=route_for(job,protocol,plan),
                                                       value=-120 if kind=='ts' else 120,last_x=1.0)
            coords = [['C',0,0,0],['C',1,0,0],['C',0,1,0]]
            logs[name+'sp'] = (route_for(sp,protocol,plan)+'\n-----\n'+f.STATE+f.frame()
                                +f'SCF Done: E(RM062X) = {energy} A.U.\n'+f.archive(coords,energy)+f.NORMAL).encode()
            origin = 'agent-proposed' if name=='b' else 'user-described'
            state_rows.append(f'{name},{name},{name}sp,s1,{origin},{names[name]}')
        paths = []
        steps = []
        for key, details in [('primary',dict(ts='s')), ('alternate',{}), ('association',dict(ts_sought=False))]:
            steps.append(dict(id=key, reactant='a', product='b', reactants=plan['states'][0]['terms'],
                              products=plan['states'][0]['terms'], paths=[key], forming=[], breaking=[],
                              guides=[], rungs=[], **details))
            paths.append(dict(id=key, states=['a','b'], steps=[key]))
        plan['steps'] = steps
        plan['energy'] = dict(states_file='states.csv', differences_file='changes.csv', reference_zero=zero, paths=paths)
        if zero == 'missing':
            state_rows.append('missing,,,s1,user-described,Reference conformer')
            plan['jobs']['search'] = dict(plan['jobs']['s'])
            logs['search'] = b'Wrong number of Negative eigenvalues: Desired= 1 Actual= 2\nError termination\n'
        (folder/'states.csv').write_text('\n'.join(state_rows)+'\n')
        (folder/'changes.csv').write_text('name,from,to\nreaction,a,b\npair,a|b + s,b + s\n')
        self.ctrl = replay.PlanExecutionTests.open_project(self, plan, logs, b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        return plan

    def test_qualified_three_state_pathway_and_unresolved_branch(self):
        plan = self.open_pathway()
        folder = self.root.parent
        self.command('energies')
        pending = read_json(self.root/'results/energy-table.json')
        self.assertTrue(all(s['status'] == 'unresolved' and s['g'] is None for s in pending['states']))
        self.assertIsNone(pending['differences'][0]['delta_g'])
        for key in plan['jobs']:
            verdict = self.finish(key)
            self.assertEqual(verdict.get('verdict'), 'PASS', verdict)
        self.command('energies')
        table = read_json(self.root/'results/energy-table.json')
        self.assertEqual([s['status'] for s in table['states']], ['verified']*3)
        self.assertEqual(table['states'][1]['warnings'][0]['code'], 'symmetry_number_differs')
        self.assertAlmostEqual(table['steps'][0]['barrier'], 0.02*627.509474, places=5)
        self.assertEqual(table['paths'][0]['highest_span']['minimum'], 'a')
        self.assertIsNone(table['paths'][1]['highest_span'])
        self.assertAlmostEqual(table['differences'][0]['delta_g'], -0.02*627.509474, places=5)
        reason = folder/'reason.txt'
        reason.write_text('The alternate saddle remains under review.')
        self.command('job','assess','--step','alternate','--reason-file',str(reason))
        self.command('report')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        for word in ('agent-proposed',reason.read_text(),'Core-hours','symmetry_number_differs'):
            self.assertIn(word,report)
        with patch.dict(os.environ, MPLCONFIGDIR=str(folder/'fonts')):
            self.command('diagram')
        svg = ' '.join(ElementTree.parse(self.root/'results/profile.svg').getroot().itertext())
        for label in ('agent-proposed','barrier unresolved','no transition state sought','300 K','1 atm','[0.0]'):
            self.assertIn(label, svg)
        self.assertTrue((self.root/'results/profile.png').read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))

    def test_partial_report_preserves_energies_evidence_and_lead_paragraphs(self):
        plan = self.open_pathway('missing')
        for job in plan['jobs']:
            if job != 'search':
                self.assertEqual(self.finish(job)['verdict'], 'PASS')
        held = self.finish('search', ['job_fails'])
        self.assertEqual(held['verdict'], 'HOLD')
        reason = 'The search stopped early. The last Hessian had two negative modes.\n\nThe geometry drifted.\n\nClose this attempt.'
        assessment = 'The alternate path remains unresolved.\n\nOnly one geometry was tried.\n\nA new conformer may help.'
        self.ctrl.decide(held['attempt'], 'transition_state', 'close', reason)
        note = self.root.parent/'assessment.txt'
        note.write_text(assessment)
        self.command('job','assess','--step','alternate','--reason-file',str(note))
        self.command('report')
        table = read_json(self.root/'results/energy-table.json')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        opening, rest = report.split('## States')
        self.assertIn(plan['question']+'\n\nThe calculations verified 3 of 4 states.', opening)
        self.assertIn('Step primary is resolved. Steps alternate and association are unresolved. '
                      'No barrier is given for an unresolved step.\n\nReview status — '+table['review'], opening)
        for state in table['states'][:3]:
            absolute = ' | '.join(f'{state[k]:.9f}' for k in ('e','h','g','gq'))
            self.assertIn(f"| {state['name']} | {state['origin']} | verified | {absolute} |  |  |  |  |", rest)
            self.assertIn(f"\n- {state['name']}: 1\n", rest)
        self.assertIn('relative columns are blank because the reference zero (Reference conformer) is unresolved.', rest)
        self.assertIn('| reaction | Reactant chair | Product minimum |', rest)
        self.assertIn(r'| pair | Reactant chair \| Product minimum + Chair saddle | Product minimum + Chair saddle |', rest)
        self.assertIn('[search, transition state]', rest)
        self.assertIn(f"**HOLD** — `{held['attempt']}`", rest)
        self.assertIn('Wrong number of Negative eigenvalues: Desired= 1 Actual= 2', rest)
        body, history = rest.split('## Lead decision history')
        for decision, full in zip(table['lead_decisions'], [reason, assessment], strict=True):
            self.assertIn('  > ' + full.replace('\n\n', '\n  >\n  > '), body)
            self.assertEqual(report.count(full.split('\n\n')[-1]), 1)
            anchor = 'decision-' + decision['id']
            self.assertIn(f'id="{anchor}"', body)
            self.assertIn(f"{decision['recorded_at']} UTC — lead, {decision['decision']}", history)
            self.assertIn(full.split('.')[0]+f'. [Full reason](#{anchor})', history)

    def test_balance_and_missing_states(self):
        states = {'a':dict(charge=0,atoms=['H'],g=None), 'b':dict(charge=1,atoms=['H'],g=None)}
        with self.assertRaisesRegex(ValueError,'unbalanced'):
            difference(states,dict(name='charge',**{'from':'a','to':'b'}))
        with self.assertRaisesRegex(ValueError,'unbalanced'):
            effective_barrier(states,dict(name='ensemble',ts_set=['a'],reactant_set=['b']),300)
        states['b'].update(charge=0,atoms=['C'])
        with self.assertRaisesRegex(ValueError,'unbalanced'):
            difference(states,dict(name='atoms',**{'from':'a','to':'b'}))
        self.assertIsNone(difference(states,{'name':'missing','from':'a','to':'c'})['delta_g'])

    def test_sums_alternatives_and_largest_preceding_rise(self):
        from agentdft.codes.gaussian16.parser import H2K
        def level(g, atoms):
            return dict(e=g,h=g,g=g,gq=g,atoms=atoms,charge=0)
        states = {k:level(g,['H','H']) for k,g in [('a',0),('b',0.02),('c',-0.01),('t',0.03),('u',0.04)]}
        states.update(x=level(-0.6,['H']), y=level(0.5,['H']))
        row = difference(states, {'name':'sum','from':'x + y','to':'a|b'})
        self.assertEqual(row['states_used'], [['x','y'],['a']])
        self.assertAlmostEqual(row['delta_g'],0.1*H2K)
        states['b']['g'] = None
        self.assertIsNone(difference(states, {'name':'pending','from':'x + y','to':'a|b'})['delta_g'])
        states['b']['g'] = 0.02
        steps = [dict(id='one',reactant='a',product='b',ts='t',paths=['route']),
                 dict(id='two',reactant='b',product='c',ts='u',paths=['route'])]
        _, ordered = pathways(states,steps,[])
        span = ordered[0]['highest_span']
        self.assertEqual((span['minimum'],span['ts']),('a','u'))
        self.assertAlmostEqual(span['kcal'],0.04*H2K)

    def test_standard_state_and_printed_symmetry(self):
        from agentdft.codes.gaussian16.parser import H2K, parse
        from agentdft.energy.pathway import R_KCAL, R_L_ATM
        import math
        frame = parse(f.GeneralGates().optimization())[-1]
        def energy(**args):
            return state_energy(frame,frame,300,1,read_json(DATA/'references/energy.json'),**args)
        base = energy()
        alternative = energy(concentration=1,expected_symmetry=2)
        warn, = alternative['warnings']
        self.assertEqual((warn['printed'],warn['expected']), (1,2))
        self.assertAlmostEqual(warn['rt_log_ratio_kcal'],R_KCAL*300*math.log(2))
        self.assertAlmostEqual((alternative['g']-base['g'])*H2K,R_KCAL*300*math.log(R_L_ATM*300))
        self.assertEqual(energy(expected_symmetry=2)['g'],base['g'])
