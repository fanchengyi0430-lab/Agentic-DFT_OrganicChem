"""Offline intake, first submissions and energy references of the Diels–Alder pilot."""
import csv
import importlib.util
from math import dist
import os
from pathlib import Path
import runpy
import shutil
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft import cli
from agentdft.codes.gaussian16.inputs import job_roles, make_input, xyz_rows
from agentdft.codes.gaussian16.parser import H2K
from agentdft.controller import Controller
from agentdft.energy.diagram import render
from agentdft.energy.pathway import assemble_table
from agentdft.gates import Gate, _connectivity
from agentdft.graph import GATES
from agentdft.io import DATA, digest, read_json
from agentdft.site import allocation, load
from agentdft.transport import helper
from tests.support import ProjectCase

EXAMPLE = DATA/'examples/diels-alder'
STANDARD = 'Standard state: ideal gas at 1 atm and 298.15 K for each separate molecule; no concentration correction.'


class DielsAlderExample(ProjectCase):
    def setUp(self):
        super().setUp()
        self.command('project','init','--plan',EXAMPLE/'plan.json','--site',EXAMPLE/'rehearsal-site.toml')
        self.ctrl = Controller(self.root)
        self.plan = self.ctrl.plan
        self.species = {s['id']:s for s in self.plan['species']}

    def test_ready_jobs_and_all_rendered_inputs(self):
        first = self.command('next')['ready']
        self.assertEqual(first,['but_c1','eth','chx_c1','guess'])
        self.assertEqual(len(self.ctrl.jobs),15)
        self.assertEqual({k:j['max_attempts'] for k,j in self.ctrl.jobs.items() if j['max_attempts'] != 3},
                         dict(cplx_irc_min=8,chx_irc_min=5))
        self.assertEqual(self.plan['steps'][0]['guides'][2],
                         'Both ends of the reaction path keep the mirror plane of the transition state and are expected to '
                         'optimise first to saddle points for other motions (a boat-shaped cyclohexene; a planar s-cis '
                         'butadiene in the complex). The end minima are then reached by following the imaginary mode (agent).')
        rows_by_species = {k:xyz_rows((EXAMPLE/f).read_bytes()) for k,f in
                           [('but','but_c1.xyz'),('eth','eth.xyz'),('chx','chx_c1.xyz'),('ts','ts_guess.xyz')]}
        rows_by_species['cplx'] = self.separated_rows()
        self.assertTrue(self.ctrl.show_job('guess')['input.gjf'].endswith('\n\nB 1 6 F\nB 4 5 F\n\n'))
        seconds = 0
        site = load(EXAMPLE/'rehearsal-site.toml')
        for key,job in self.ctrl.jobs.items():
            source = job['input']['type']
            rows = None if source == 'checkpoint' else rows_by_species[job['species']]
            deck = make_input(job,self.plan,self.ctrl.protocol,roles=job_roles(job,self.plan,key),rows=rows,
                              from_file=rows is not None,title='DFT '+key)
            resources = job.get('resources',self.plan['resources'])
            self.assertEqual(helper.validate_input(deck,GATES[job['kind']],resources),source == 'checkpoint',key)
            cores,wall = allocation(site,resources)
            seconds += cores*wall
            if key in first:
                preview = self.ctrl.show_job(key)['input.gjf'].encode('ascii')
                self.assertFalse(helper.validate_input(preview,GATES[job['kind']],resources))
        with self.assertRaisesRegex(ValueError,'simulated job requires a pinned replay log'):
            self.ctrl.submit('but_c1')
        self.assertEqual(self.ctrl.budget()['reserved'],0)
        self.assertEqual(seconds,430*8*60)
        self.assertEqual(self.plan['estimated_core_hours'],seconds/3600)

    def separated_rows(self):
        mapped = {}
        for key,name,offset in [('but','but_c1',0),('eth','eth',10)]:
            rows = xyz_rows((EXAMPLE/(name+'.xyz')).read_bytes())
            for index,(element,x,y,z) in zip(self.species[key]['atom_ids'],rows,strict=True):
                mapped[int(index)] = [element,f'{float(x)+offset:.10f}',y,z]
        return [mapped[i] for i in range(1,17)]

    def test_bonding_of_the_encounter_complex(self):
        folder = self.root/'plan/rules'
        rule = read_json(folder/'minimum.json')
        bonds = self.species['cplx']['bonds']
        for rows,expected in [(self.separated_rows(),'PASS'),(xyz_rows((EXAMPLE/'chx_c1.xyz').read_bytes()),'HOLD')]:
            gate = Gate('minimum',rule['revision'])
            _connectivity(gate,rows,bonds,rule,folder)
            result = gate.finish()
            self.assertEqual(result['disposition'],expected)
            if expected == 'HOLD':
                self.assertEqual(result['reasons'],['connectivity_mismatch'])
                failed = result['checks'][0]['value']['failing_pairs']
                self.assertEqual({tuple(f['pair']) for f in failed},{(1,6),(4,5)})

    @unittest.skipUnless(importlib.util.find_spec('rdkit'),'requires the structures extra')
    def test_drawing_reproduces_readback_and_plan(self):
        from agentdft.intake import survey
        folder = self.root.parent
        runpy.run_path(str(EXAMPLE/'make_drawing.py'))['main'](folder)
        drawing = folder/'diels-alder.cdxml'
        self.assertEqual(drawing.read_bytes(),(EXAMPLE/drawing.name).read_bytes())
        self.assertEqual([(o['kind'],o['text']) for o in survey(drawing)['objects']],
                         [('t','+'),('arrow',''),('t','Diels–Alder reaction')])
        shutil.copyfile(EXAMPLE/'structures.json',folder/'structures.json')
        readback = folder/'readback'
        cli.dispatch(cli.parser().parse_args(['structures','read','--request',str(folder/'structures.json'),'--output',str(readback)]))
        expected = {p.relative_to(EXAMPLE/'readback'):p.read_bytes() for p in (EXAMPLE/'readback').rglob('*') if p.is_file()}
        self.assertEqual({p.relative_to(readback):p.read_bytes() for p in readback.rglob('*') if p.is_file()},expected)
        for s in read_json(readback/'models.json')['species']:
            planned = self.species[s['id']]
            for field in ('atoms','atom_ids','charge','multiplicity','origin','contributor','stereo','linear'):
                self.assertEqual(s[field],planned[field])
            self.assertEqual(sorted(sorted(b) for b in s['bonds']),planned['bonds'])
            maps = set(map(int,s['atom_ids']))
            for change in read_json(readback/s['id']/'facts.json')['bond_order_changes']:
                pair = change.split(': ')[1].split('–')
                self.assertTrue(set(map(int,pair)) <= maps)
        step, = self.plan['steps']
        forming = {tuple(b) for b in step['forming']}
        self.assertEqual(forming,{(1,6),(4,5)})
        self.assertEqual(step['breaking'],[])
        bonds = {k:{tuple(b) for b in s['bonds']} for k,s in self.species.items()}
        self.assertEqual(bonds['chx']-forming,bonds['cplx'])
        self.assertEqual(bonds['ts'],bonds['cplx'])
        self.assertEqual(bonds['cplx'],{tuple(int(self.species[k]['atom_ids'][i-1]) for i in b)
                                       for k in ('eth','but') for b in bonds[k]})

    def test_prepared_files_and_frozen_guess(self):
        for key,name in [('but','but_c1'),('eth','eth'),('chx','chx_c1')]:
            self.assertEqual((EXAMPLE/(name+'.xyz')).read_bytes(),(EXAMPLE/'prepared'/key/'seed.xyz').read_bytes())
        raw = (EXAMPLE/'ts_guess.xyz').read_bytes()
        record = read_json(EXAMPLE/'ts_guess.json')
        self.assertEqual(digest(raw),record['sha256'])
        rows = xyz_rows(raw)
        xyz = [list(map(float,r[1:])) for r in rows]
        for r in rows:
            for v in r[1:]:
                self.assertRegex(v,r'^-?\d+\.\d{10}$')
        for a,b in [(1,6),(4,5)]:
            self.assertAlmostEqual(dist(xyz[a-1],xyz[b-1]),2.25,places=8)
        self.assertLess(abs(record['diene_torsion_degrees']),1)
        h1,h2 = record['ethylene_heights_angstrom']
        self.assertGreater(h1*h2,1)
        self.assertLess(record['mirror_max_deviation_angstrom'],.12)

    def test_plan_packet_and_unresolved_energies(self):
        packet = Path(self.command('review','packet','--plan')['packet'])
        brief = (packet/'REVIEW.md').read_text(encoding='utf8')
        self.assertIn('irc_f, irc_r wait for the review of ts',brief)
        self.assertIn('cplx_irc_min, chx_irc_min wait for the review of irc_f, irc_r',brief)
        self.assertIn(self.plan['protocol_reason'],brief)
        sources = {'diels-alder.cdxml','structures.json','ts_guess.json','readback/readback.md'}
        for k in ('but','eth','chx'):
            sources.update((f'prepared/{k}/preparation.json',f'readback/{k}/readback.svg',f'readback/{k}/facts.json'))
        self.assertEqual(set(self.plan['structure_sources']),sources)
        for name in sources:
            self.assertEqual((packet/'plan/sources'/name).read_bytes(),(EXAMPLE/name).read_bytes())
        with (EXAMPLE/'states.csv').open(encoding='utf8',newline='') as f:
            for row in csv.DictReader(f):
                self.assertEqual(row['origin'],self.species[row['species']]['origin'])
        self.command('energies')
        table = read_json(self.root/'results/energy-table.json')
        self.assertTrue(all(s['status']=='unresolved' and s['g'] is None for s in table['states']))
        self.assertEqual(len(table['differences']),8)
        self.assertTrue(all(d['delta_g'] is None for d in table['differences']))
        self.assertIsNone(table['steps'][0]['barrier'])
        self.assertIsNone(table['paths'][0]['highest_span'])
        self.assertEqual(table['conventions']['standard_state'],STANDARD)


class MadeUpAssociationTable(ProjectCase):
    def setUp(self):
        super().setUp()
        self.command('project','init','--plan',EXAMPLE/'plan.json','--site',EXAMPLE/'rehearsal-site.toml')
        self.ctrl = Controller(self.root)

    def table(self, *, below=False, missing=False, one_molecule=False, companion=False):
        fixture = read_json(DATA/'tests/fixtures/made-up-association-table.json')
        states = {}
        for s in fixture['states']:
            k = s['id']
            level = s['made_up_kcal']/H2K
            if k == 'complex':
                if missing:
                    level = None
                elif below:
                    level = fixture['complex_below_reference_kcal']/H2K
            states[k] = dict(id=k,name=s['name'],atoms=s['atoms'],charge=0,small_job=k,warnings=[],
                             origin='agent-proposed' if k == 'complex' else 'user-described',
                             status='unresolved' if level is None else 'verified',
                             frequency_kind='ts' if k=='t' else 'min',**dict.fromkeys(('e','h','g','gq'),level))
        step, = fixture['steps']
        if one_molecule:
            step['reactant'] = fixture['paths'][0]['states'][0] = fixture['differences'][0]['from'] = 'complex'
        if companion:
            for side in ('reactant','product','ts'):
                step[side] += ' + b'
            fixture['paths'][0]['states'] = [step['reactant'],step['product']]
            fixture['differences'][0].update({'from':step['reactant'],'to':step['product']})
        plan = dict(self.ctrl.plan,question=fixture['mode'],steps=[step],
                    energy=dict(reference_zero=step['reactant'],paths=fixture['paths']))
        return assemble_table(plan,self.ctrl.protocol,read_json(self.root/'plan/energy.json'),self.ctrl.budget(),
                              states,fixture['differences'],fixture['irc_ends'])

    def test_sum_and_connected_reference_above_and_below(self):
        for below,direction,barrier,reaction in [(False,'above',8,-5),(True,'below',12,-1)]:
            with self.subTest(direction=direction):
                table = self.table(below=below)
                step, = table['steps']
                ref = step['energy_reference']['reactant']
                self.assertEqual(table['zero_reference'],ref)
                self.assertEqual(ref['chosen'],dict(id='a2 + b',name='A2 + B'))
                self.assertEqual(ref['irc_end'],dict(id='complex',name='Complex'))
                self.assertAlmostEqual(ref['gap_kcal'],-2 if below else 2)
                self.assertEqual(table['differences'][0]['states_used'],[['a2','b'],['p']])
                self.assertAlmostEqual(table['paths'][0]['highest_span']['kcal'],10)
                expected = (f"- join — ΔG‡ 10.00 kcal/mol from A2 (lowest of 2) + B to Saddle. From the IRC end "
                            f"(`complex`), 2.00 kcal/mol {direction} the chosen reactant, ΔG‡ is {barrier:.2f} kcal/mol. "
                            f"ΔG −3.00 kcal/mol from A2 + B to Product (IRC end `p`, gap 0.00 kcal/mol). "
                            f"Between the IRC ends, ΔG −{abs(reaction):.2f} kcal/mol.")
                with patch('agentdft.report.pathway.project_table',return_value=table):
                    self.command('report')
                report = (self.root/'results/report.md').read_text(encoding='utf8')
                self.assertIn(expected,report.splitlines())
                self.assertIn(STANDARD,report.splitlines())
                self.assertEqual(table['conventions']['standard_state'],STANDARD)
                from agentdft.report.si import methods, relative_energies
                records = [dict(state=s,kind='minimum' if s['frequency_kind']=='min' else 'transition state',
                                species=s,revisions=['C.01'],citation=None,tight=True,connected=False)
                           for s in table['states'] if 'frequency_kind' in s]
                paragraph,_ = methods(table,records,read_json(DATA/'references/si.json'))
                self.assertIn(STANDARD,paragraph)
                relative = '\n'.join(relative_energies(table))
                self.assertIn('Reference zero A2 (lowest of 2) + B.',relative)
                self.assertIn('| test reaction | A2 (lowest of 2) + B | Product | -3.00 | -3.00 | -3.00 | -3.00 |',relative)
                with patch('agentdft.review.project_table',return_value=table):
                    packet = Path(self.command('review','packet','--table')['packet'])
                self.assertIn('## Step energy references\n\n'+expected+'\n\n'+STANDARD,
                              (packet/'REVIEW.md').read_text(encoding='utf8'))
                if importlib.util.find_spec('matplotlib'):
                    labels = self.diagram_text(table)
                    for line in (f'Zero is A2 + B. The IRC end lies 2.00 kcal/mol {direction} it.', STANDARD,
                                 'join ΔG A2 (lowest of 2) + B → Product = −3.0',
                                 'join ΔG‡ A2 (lowest of 2) + B → Saddle = 10.0',
                                 'Highest forward span A2 (lowest of 2) + B → Saddle = 10.0'):
                        self.assertIn(line,labels)

    def diagram_text(self,table):
        path = self.root.parent/'made-up.svg'
        with patch.dict(os.environ,MPLCONFIGDIR=str(self.root.parent/'fonts')):
            render(table,path,from_project=True)
        nodes = ElementTree.parse(path).iter('{http://www.w3.org/2000/svg}text')
        return ' '.join(' '.join(n.text for n in nodes).split())

    def test_fixed_companion_stays_beside_the_irc_end_once(self):
        table = self.table(companion=True)
        ref = table['steps'][0]['energy_reference']
        self.assertEqual(ref['reactant']['chosen']['id'],'a2 + b + b')
        self.assertEqual(ref['reactant']['irc_end']['id'],'complex + b')
        self.assertEqual(ref['product']['irc_end']['id'],'p + b')
        self.assertAlmostEqual(ref['irc_barrier_kcal'],8)

    def test_unqualified_complex_leaves_the_step_unresolved(self):
        table = self.table(missing=True)
        step, = table['steps']
        self.assertEqual((step['status'],step['barrier'],step['missing_states']),('unresolved',None,['complex']))
        self.assertIsNone(step['energy_reference']['reactant']['irc_end'])
        self.assertIsNone(table['paths'][0]['highest_span'])

    def test_one_molecule_differences_keep_the_original_conventions(self):
        table = self.table(one_molecule=True)
        self.assertNotIn('standard_state',table['conventions'])
        with patch('agentdft.report.pathway.project_table',return_value=table):
            self.command('report')
        self.assertNotIn(STANDARD,(self.root/'results/report.md').read_text(encoding='utf8'))
        if importlib.util.find_spec('matplotlib'):
            self.assertNotIn(STANDARD,self.diagram_text(table))
