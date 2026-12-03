"""Rehearse the mapped competitors offline. The table tests use made-up energies only."""
import csv
from copy import deepcopy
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
from agentdft.gates import Gate, _stereo
from agentdft.graph import GATES, compile_graph
from agentdft.io import DATA, digest, read_json
from agentdft.report.pathway import competition_lines
from agentdft.site import allocation, load
from agentdft.transport import helper
from tests.support import ProjectCase

EXAMPLE = DATA/'examples/endo-exo'
PATHS = ('endo','exo')
FIRST = ['cpd','ma','endo_c1','exo_c1','guess_endo','guess_exo']


class EndoExoProject(ProjectCase):
    def setUp(self):
        super().setUp()
        self.command('project','init','--plan',EXAMPLE/'plan.json','--site',EXAMPLE/'rehearsal-site.toml')
        self.ctrl = Controller(self.root)
        self.plan = self.ctrl.plan
        self.species = {s['id']:s for s in self.plan['species']}


class EndoExoExample(EndoExoProject):
    def test_ready_and_rendered_inputs(self):
        self.assertEqual(self.command('next')['ready'],FIRST)
        self.assertEqual(len(self.ctrl.jobs),26)
        site = load(EXAMPLE/'rehearsal-site.toml')
        seconds = 0
        for key,j in self.ctrl.jobs.items():
            sp, source = j['species'], j['input']['type']
            roles = job_roles(j,self.plan,key)
            shape = j['input'].get('file')
            if source != 'checkpoint' and not shape:
                path = 'endo' if 'endo' in sp else 'exo'
                shape = (path+'_c1' if sp == path else 'ts_guess_'+path)+'.xyz'
            rows = xyz_rows((EXAMPLE/shape).read_bytes()) if shape else None
            deck = make_input(j,self.plan,self.ctrl.protocol,roles=roles,rows=rows,from_file=bool(rows))
            resources = j.get('resources',self.plan['resources'])
            self.assertEqual(helper.validate_input(deck,GATES[j['kind']],resources),source=='checkpoint',key)
            if key in FIRST:
                preview = self.ctrl.show_job(key)['input.gjf'].encode('ascii')
                self.assertFalse(helper.validate_input(preview,GATES[j['kind']],resources))
                if j['kind'] == 'constrained_freq':
                    self.assertTrue(preview.endswith(b'\n\nB 1 6 F\nB 4 7 F\n\n'))
            cores, wall = allocation(site,resources)
            seconds += cores*wall
            if j['kind'] in ('constrained_freq','ts'):
                n = 1 if j['kind'] == 'constrained_freq' else 2
                self.assertEqual(j['rung'],n)
                step = next(s for s in self.plan['steps'] if s['id']==j['step'])
                rung = step['rungs'][n-1]
                self.assertEqual((rung['attempt_limit'],rung['core_seconds']),(3,3*cores*wall))
            if sp in PATHS or sp.startswith('ts_'):
                desc, = roles['stereo_descriptors']
                self.assertEqual(desc,dict(kind='ring_relation',ring=[1,4,6,7],a=[5],b=[8,10],
                                           expected='opposite_sides' if 'endo' in sp else 'same_side'))
            else:
                self.assertFalse(roles.get('stereo_descriptors'))
        self.assertEqual(seconds,1670*8*60)
        self.assertEqual(self.plan['estimated_core_hours'],seconds/3600)
        with self.assertRaisesRegex(ValueError,'simulated job requires a pinned replay log'):
            self.ctrl.submit('cpd')
        self.assertEqual(self.ctrl.budget()['reserved'],0)

    def check_stereo(self, key, rows, *, wrong=False):
        j = self.ctrl.jobs[key]
        desc = job_roles(j,self.plan,key)['stereo_descriptors']
        rule = read_json(self.root/'plan/rules/stereo.json')
        gate = Gate('minimum',rule['revision'])
        _stereo(gate,rows,self.species[j['species']]['stereo'],desc,rule,'job')
        verdict = gate.finish()
        self.assertEqual(verdict['disposition'],'HOLD' if wrong else 'PASS')
        self.assertEqual(verdict['reasons'],['stereo_mismatch'] if wrong else [])
        measured = verdict['checks'][0]['value']
        self.assertGreaterEqual(min(map(abs,measured['value'].values())),2*rule['min_ring_offset_angstrom'])
        return measured

    def test_seeds_and_both_frozen_guesses(self):
        for k in ('cpd','ma',*PATHS):
            stem = k+'_c1' if k in PATHS else k
            self.assertEqual((EXAMPLE/(stem+'.xyz')).read_bytes(),(EXAMPLE/'prepared'/k/'seed.xyz').read_bytes())
        for k in PATHS:
            self.check_stereo(k+'_c1',xyz_rows((EXAMPLE/(k+'_c1.xyz')).read_bytes()))
            record = read_json(EXAMPLE/f'ts_guess_{k}.json')
            raw = (EXAMPLE/record['file']).read_bytes()
            self.assertEqual(digest(raw),record['sha256'])
            rows = xyz_rows(raw)
            xyz = [list(map(float,r[1:])) for r in rows]
            for a,b in ((1,6),(4,7)):
                self.assertAlmostEqual(dist(xyz[a-1],xyz[b-1]),2.20,places=8)
            self.assertLess(record['mirror_max_deviation_angstrom'],.12)
            measured = self.check_stereo('guess_'+k,rows)
            self.assertEqual(measured['outcome'],record['ring_relation'])
            for g in ('a','b'):
                self.assertAlmostEqual(measured['value'][g],record['offsets_angstrom'][g])
        for key,filename in [('endo_c1','exo_c1.xyz'),('ts_endo','ts_guess_exo.xyz')]:
            self.check_stereo(key,xyz_rows((EXAMPLE/filename).read_bytes()),wrong=True)

    @unittest.skipUnless(importlib.util.find_spec('rdkit'),'requires the structures extra')
    def test_drawn_adducts_read_back_and_embed(self):
        from rdkit import Chem
        from rdkit.Chem import AllChem
        from agentdft.intake import survey
        folder = self.root.parent
        runpy.run_path(str(EXAMPLE/'make_drawing.py'))['main'](folder)
        drawing = folder/'endo-exo.cdxml'
        self.assertEqual(drawing.read_bytes(),(EXAMPLE/drawing.name).read_bytes())
        self.assertEqual([(o['kind'],o['text']) for o in survey(drawing)['objects']],
                         [('t','+'),('arrow',''),('t','endo'),('t','exo'),('t','Competing Diels–Alder additions')])
        shutil.copyfile(EXAMPLE/'structures.json',folder/'structures.json')
        out = folder/'readback'
        cli.dispatch(cli.parser().parse_args(['structures','read','--request',str(folder/'structures.json'),'--output',str(out)]))
        def files(root):
            return {p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()}
        self.assertEqual(files(out),files(EXAMPLE/'readback'))
        smiles = set()
        for s in read_json(out/'models.json')['species']:
            k = s['id']
            planned = self.species[k]
            for field in ('atoms','atom_ids','stereo','charge','multiplicity','origin','contributor'):
                self.assertEqual(s[field],planned[field])
            self.assertEqual(sorted(sorted(b) for b in s['bonds']),planned['bonds'])
            if k in PATHS:
                smiles.add(read_json(out/k/'facts.json')['isomeric_smiles'])
                mol = Chem.AddHs(Chem.MolFromMolFile(str(out/k/'readback.mol')))
                self.assertEqual(AllChem.EmbedMolecule(mol,randomSeed=20261113),0)
                self.assertEqual(AllChem.MMFFOptimizeMolecule(mol),0)
                rows = [[a.GetSymbol(),*map(str,p)] for a,p in zip(mol.GetAtoms(),mol.GetConformer().GetPositions())]
                self.check_stereo(k+'_c1',rows)
        self.assertEqual(len(smiles),2)
        separated = {tuple(sorted(int(s['atom_ids'][i-1]) for i in b)) for s in (self.species['cpd'],self.species['ma'])
                     for b in s['bonds']}
        for k in PATHS:
            self.assertEqual({tuple(b) for b in self.species[k]['bonds']},separated | {(1,6),(4,7)})
            for sp in ('ts_'+k,'cplx_'+k):
                self.assertEqual({tuple(b) for b in self.species[sp]['bonds']},separated)

    def test_review_packet_and_unresolved_energies(self):
        packet = Path(self.command('review','packet','--plan')['packet'])
        brief = (packet/'REVIEW.md').read_text(encoding='utf8')
        for k in PATHS:
            self.assertIn(f'irc_{k}_f, irc_{k}_r wait for the review of ts_{k}',brief)
            self.assertIn(f'cplx_{k}_irc_min, {k}_irc_min wait for the review of irc_{k}_f, irc_{k}_r',brief)
            for prefix in ('cplx_'+k,k):
                self.assertIn(f'{prefix}_irc_sp waits for the review of {prefix}_irc_min',brief)
        for f in self.plan['structure_sources']:
            self.assertEqual((packet/'plan/sources'/f).read_bytes(),(EXAMPLE/f).read_bytes())
        self.command('energies')
        table = read_json(self.root/'results/energy-table.json')
        self.assertEqual(len(table['differences']),12)
        self.assertTrue(all(d['delta_g'] is None for d in table['differences']))
        self.assertTrue(all(s['barrier'] is None for s in table['steps']))
        c, = table['competitions']
        self.assertEqual((c['status'],c['unresolved']),('unresolved',list(PATHS)))
        self.assertTrue(all(r['difference'] is None and r['barrier'] is None for r in c['branches']))
        self.assertEqual(list(competition_lines(table,{})),
                         ['Competition endo_vs_exo: no difference is given, because endo and exo are not connected.'])

    def test_compile_checks_competitors(self):
        for error in ('reference','step','unknown state','unrelated TS','charge','atoms','spectator','one branch'):
            with self.subTest(error=error), self.assertRaises(ValueError):
                plan = deepcopy(self.plan)
                c, = plan['energy']['competitions']
                branch = c['branches'][1]
                sp = next(s for s in plan['species'] if s['id']=='ts_exo')
                if error == 'reference': plan['steps'][1]['reactant'] = 'cplx_exo_irc'
                if error == 'step': branch['step'] = 'unknown'
                if error == 'unknown state': branch['ts'] = plan['steps'][1]['ts'] = 'unknown'
                if error == 'unrelated TS': branch['ts'] = 'exo_c1'
                if error == 'charge': sp['charge'] = 1
                if error == 'atoms': sp['atoms'].pop()
                if error == 'spectator':
                    state = next(s for s in plan['states'] if s['id']=='ts_exo')
                    state['spectators'].append(dict(species_id='ma',coefficient=1))
                if error == 'one branch': c['branches'].pop()
                compile_graph(plan)


class MadeUpCompetitionTable(EndoExoProject):
    def table(self, gap=2.0, *, disconnected=False, competition=True, third=False):
        plan = deepcopy(self.plan)
        plan['question'] = 'Made-up energies for testing the barrier comparison.'
        config = plan['energy']
        if not competition:
            del config['competitions']
        states, ends = {}, {}
        with (EXAMPLE/'states.csv').open(encoding='utf8',newline='') as f:
            for row in csv.DictReader(f):
                k,sp = row['state'],self.species[row['species']]
                level = {'ts_endo':10.004,'ts_exo':10.004+gap,'cplx_endo_irc':2.43,'cplx_exo_irc':3.02}.get(k,0.0)
                states[k] = dict(id=k,name=row['name'],atoms=sp['atoms'],charge=0,small_job=row['small_job'],
                                 origin=sp['origin'],status='verified',warnings=[],
                                 frequency_kind='ts' if k.startswith('ts_') else 'min',
                                 **dict.fromkeys(('e','h','g','gq'),level/H2K))
                if k=='ts_exo':
                    states[k]['gq'] -= .5/H2K
                if k.endswith('_irc'):
                    side = 'reactant' if k.startswith('cplx_') else 'product'
                    path = 'endo' if 'endo' in k else 'exo'
                    if not (disconnected and path=='exo' and side=='product'):
                        ends[k] = ('ts_'+path,path+'_addition',side)
        if third:
            step = dict(plan['steps'][0],id='third_addition',ts='third_ts')
            plan['steps'].append(step)
            config['paths'].append(dict(config['paths'][0],id='third',steps=[step['id']]))
            config['competitions'][0]['branches'].append(dict(label='third',ts=step['ts'],step=step['id']))
            states['third_ts'] = dict(states['ts_endo'],id='third_ts',small_job='third_ts',
                                      **dict.fromkeys(('e','h','g','gq'),13.004/H2K))
            for k in ('cplx_endo_irc','endo_irc'):
                states[k+'_third'] = dict(states[k],id=k+'_third')
                ends[k+'_third'] = ('third_ts',step['id'],ends[k][-1])
        with (EXAMPLE/'changes.csv').open(encoding='utf8',newline='') as f:
            diffs = list(csv.DictReader(f))
        return assemble_table(plan,self.ctrl.protocol,read_json(self.root/'plan/energy.json'),
                              self.ctrl.budget(),states,diffs,ends)

    def test_exact_competition_in_report_and_review(self):
        for gap,quasi,ratio in [(2.,'1.50','29'),(.4,'-0.10','2.0')]:
            with self.subTest(gap=gap):
                table = self.table(gap)
                c, = table['competitions']
                self.assertEqual((c['status'],c['lowest'],c['unresolved']),('verified','endo',[]))
                a,b = c['branches']
                self.assertAlmostEqual(a['barrier'],10.004)
                self.assertAlmostEqual(b['barrier_qh'],10.004+gap-.5)
                self.assertAlmostEqual(b['difference'],gap)
                expected = (f'Competition endo_vs_exo: the endo transition state lies {gap:.2f} kcal/mol below the exo '
                            'transition state (difference of the two barriers from cyclopentadiene + maleic anhydride, '
                            f'quasi-harmonic {quasi}). If both additions were irreversible and this difference were exact, '
                            f'the endo product would form about {ratio} times as fast as the exo product at 298.15 K. '
                            'A change of 0.5 kcal/mol in the difference changes that ratio by a factor of about 2.3. '
                            'This level of theory has not been validated for differences this small.')
                if gap < 1:
                    expected += ' A difference this small is too close to call at this level.'
                with patch('agentdft.report.pathway.project_table',return_value=table):
                    self.command('report')
                with patch('agentdft.review.project_table',return_value=table):
                    packet = Path(self.command('review','packet','--table')['packet'])
                for output in (self.root/'results/report.md', packet/'REVIEW.md'):
                    lines = output.read_text(encoding='utf8').splitlines()
                    self.assertIn(expected,lines)
                    self.assertGreater(lines.index(expected),next(i for i,s in enumerate(lines) if s.startswith('- exo_addition')))

    def test_disconnected_branch_and_undeclared_competition(self):
        table = self.table(disconnected=True)
        c, = table['competitions']
        self.assertEqual((c['status'],c['lowest'],c['unresolved']),('unresolved',None,['exo']))
        self.assertAlmostEqual(c['branches'][0]['barrier'],10.004)
        self.assertIsNone(c['branches'][1]['barrier'])
        self.assertIsNone(table['steps'][1]['energy_reference']['irc_barrier_kcal'])
        self.assertTrue(all(b['difference'] is None and b['difference_qh'] is None for b in c['branches']))
        for d in table['differences']:
            if 'ts_exo' in (d['from'],d['to']):
                self.assertEqual(d['status'],'unresolved')
                if d['states_used']:
                    self.assertIsNotNone(d['delta_g'])
        self.assertEqual(list(competition_lines(table,{})),
                         ['Competition endo_vs_exo: no difference is given, because exo is not connected.'])
        self.assertNotIn('competitions',self.table(competition=False))

    def test_three_branches_order_and_whole_number_ratio(self):
        table = self.table(third=True)
        table['protocol'] = dict(table['protocol'],status='vetted')
        lines = list(competition_lines(table,{s['id']:s for s in table['states']}))
        self.assertEqual(len(lines),2)
        self.assertIn('3.00 kcal/mol below the third transition state',lines[1])
        self.assertIn('about 158 times as fast',lines[1])
        self.assertNotIn('not been validated',lines[1])
        table = self.table(gap=-2)
        self.assertEqual(table['competitions'][0]['lowest'],'exo')
        table = self.table(gap=1.996)
        self.assertAlmostEqual(table['competitions'][0]['branches'][1]['difference'],1.996)

    @unittest.skipUnless(importlib.util.find_spec('matplotlib'),'requires the diagram extra')
    def test_diagram_labels_both_saddles_and_their_irc_offsets(self):
        path = self.root.parent/'made-up.svg'
        with patch.dict(os.environ,MPLCONFIGDIR=str(self.root.parent/'fonts')):
            render(self.table(),path,from_project=True)
        tree = ElementTree.parse(path)
        ns = {'svg':'http://www.w3.org/2000/svg'}
        labels = [node.text for node in tree.findall('.//svg:text',ns)]
        self.assertIn('endo TS 2.00 kcal/mol below exo TS',' '.join(labels))
        self.assertIn('Zero is cyclopentadiene + maleic anhydride.', labels)
        styles = []
        for panel, k, gap in zip(('axes_1','axes_2'), PATHS, ('2.43', '3.02')):
            self.assertEqual(labels.count(k),1)
            self.assertIn(k+' TS', labels)
            axis = tree.find(f".//*[@id='{panel}']")
            self.assertIn(f'The IRC end lies {gap} kcal/mol above it.', list(axis.itertext()))
            group = next(n for n in tree.iter() if n.get('id','').startswith('connection-'+k+'-'))
            style = group.find('svg:path',ns).get('style')
            styles.append(next(s for s in style.split(';') if 'stroke-dasharray' in s))
        self.assertEqual(*styles)
