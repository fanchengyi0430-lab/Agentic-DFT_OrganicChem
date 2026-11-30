"""The prepared doublet example and its offline evidence checks."""
import contextlib
import io
import json
import runpy
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

from agentdft.codes.gaussian16.inputs import job_roles, make_input, route_for, xyz_rows
from agentdft.controller import Controller
from agentdft.energy.pathway import project_table
from agentdft.gates import evaluate
from agentdft.graph import GATES
from agentdft.intake import endpoint, survey
from agentdft.io import DATA, read_json
from agentdft.project import check_plan, initialize
from agentdft.review import build_packet
from agentdft.transport.helper import validate_input
from tests.support import ProjectCase
from tests.sim import test_pathway, test_plan_execution
from tests.unit import test_general_gates as fragments

EXAMPLE = DATA/'examples/radical-closure'
SHAPES = ['hex_c1','hex_c2','hex_c3','cpm_c1','cpm_c2']


class RadicalClosureExample(ProjectCase):
    def setUp(self):
        super().setUp()
        self.plan = read_json(EXAMPLE/'plan.json')
        self.site = EXAMPLE/'rehearsal-site.toml'

    def test_project_ready_decks_and_unresolved_table(self):
        checked = check_plan(EXAMPLE/'plan.json',self.site)
        self.assertEqual(checked['errors'],[])
        self.assertEqual(checked['warnings'],[])
        self.assertEqual(self.plan['cap_core_hours'],150)
        self.assertEqual(checked['estimate_core_hours'],self.plan['estimated_core_hours'])
        initialize(self.root,self.site,plan_path=EXAMPLE/'plan.json')
        ctrl = Controller(self.root)
        self.assertEqual(ctrl.job_status(ready_only=True)['ready'],SHAPES+['guess'])
        self.assertEqual(len(ctrl.jobs),27)
        rungs = self.plan['steps'][0]['rungs']
        self.assertEqual([(r['attempt_limit'],r['core_seconds']) for r in rungs],[(3,50400),(3,64800)])
        self.assertEqual({k:j['rung'] for k,j in ctrl.jobs.items() if 'rung' in j},{'guess':1,'ts':2})
        for key,job in ctrl.jobs.items():
            with self.subTest(job=key):
                source = job['input']
                checkpoint = source['type']=='checkpoint'
                name = source.get('file') or ('ts_guess.xyz' if job['species']=='ts' else job['species']+'_c1.xyz')
                rows = None if checkpoint else xyz_rows((EXAMPLE/name).read_bytes())
                deck = make_input(job,self.plan,ctrl.protocol,roles=job_roles(job,self.plan,key),rows=rows,from_file=bool(rows))
                if key in checked['ready_jobs']:
                    deck = ctrl.show_job(key)['input.gjf'].encode('ascii')
                route, = [s for s in deck.splitlines() if s.startswith(b'#')]
                basis = b'6-311+G(d,p)' if job['kind']=='sp' else b'6-31G(d)'
                self.assertTrue(route.startswith(b'#p UM062X/'+basis+b' '))
                self.assertEqual(b'0 2' in deck.splitlines(),not checkpoint)
                self.assertEqual(validate_input(deck,GATES[job['kind']],job.get('resources',self.plan['resources'])),checkpoint)
        with ctrl.ledger.reading() as db:
            table = project_table(ctrl,db)
        self.assertTrue(all(s['status']=='unresolved' and s['g'] is None for s in table['states']))
        self.assertTrue(all(r['delta_g'] is None for r in table['differences']))
        self.assertIsNone(table['steps'][0]['barrier'])

    def test_ineligible_species_and_missing_stability(self):
        folder = self.root.parent/'example'
        shutil.copytree(EXAMPLE,folder)
        for closed,remove,message in [(False,False,'only admits doublets'),(True,False,'closed-shell species'),
                                      (False,True,'requires a stability job')]:
            plan = read_json(EXAMPLE/'plan.json')
            if remove:
                del plan['jobs']['hex_c1_stab']
                plan['jobs']['hex_c1']['on_pass'].remove('hex_c1_stab')
            elif closed:
                plan.update(protocol_id=plan['protocol_id'][1:],protocol_revision=2)
            else:
                plan['species'][0]['multiplicity']=1
            source = folder/'plan.json'
            source.write_text(json.dumps(plan),encoding='utf8')
            with self.assertRaisesRegex(ValueError,message):
                initialize(self.root,self.site,plan_path=source)
            self.assertTrue(any(message in e['message'] for e in check_plan(source,self.site)['errors']))

    def test_drawing_reproduces_readback_and_declared_centres(self):
        from argparse import Namespace
        from agentdft.intake.commands import execute
        out = self.root.parent
        runpy.run_path(str(EXAMPLE/'make_drawing.py'))['main'](out)
        drawing = out/'radical-closure.cdxml'
        self.assertEqual(drawing.read_bytes(),(EXAMPLE/drawing.name).read_bytes())
        shutil.copyfile(EXAMPLE/'structures.json',out/'structures.json')
        execute(Namespace(action='read',request=out/'structures.json',output=out/'readback'))
        for path in (EXAMPLE/'readback').rglob('*'):
            if path.is_file():
                self.assertEqual(path.read_bytes(),(out/path.relative_to(EXAMPLE)).read_bytes())
        for model,planned,c,fragment in zip(read_json(out/'readback/models.json')['species'],self.plan['species'],[1,6],survey(drawing)['fragments']):
            self.assertEqual({k:planned[k] for k in model},model)
            self.assertEqual((model['charge'],model['multiplicity'],model['radical_centres']),(0,2,[c]))
            self.assertFalse(fragment['guidance_only'])
            self.assertEqual(fragment['flags'],[f'One unpaired electron on C{c}: multiplicity 2. Confirm the radical centre.'])
            self.assertIn(f'Unpaired electron on C{c} (doublet).',(out/'readback/readback.md').read_text(encoding='utf8'))
            svg = (out/'readback'/model['id']/'readback.svg').read_text(encoding='utf8')
            self.assertRegex(svg,fr"<path class='atom-{c-1}' [^>]*fill:#000000;")
        for node,attr in [('12',dict(Radical='Doublet')),('12',dict(Charge='1')),('11',dict(Radical='Triplet',NumHydrogens='1'))]:
            tree = ET.parse(EXAMPLE/drawing.name)
            tree.find(f".//n[@id='{node}']").attrib.update(attr)
            tree.write(drawing)
            request = read_json(EXAMPLE/'structures.json')['species'][0]
            del request['source']['sha256']
            with self.assertRaisesRegex(ValueError,'Radical electrons require review'):
                endpoint(request,out)

    def test_distinct_shapes_and_guess_from_product(self):
        from rdkit import Chem
        from rdkit.Chem.rdMolTransforms import GetDihedralDeg
        import itertools
        angles = []
        for k in SHAPES:
            m = Chem.MolFromXYZFile(str(EXAMPLE/(k+'.xyz')))
            angles.append([GetDihedralDeg(m.GetConformer(),i,i+1,i+2,i+3) for i in range(3)])
        for group in (angles[:3],angles[3:]):
            for a,b in itertools.combinations(group,2):
                self.assertGreater(max(abs((x-y+180)%360-180) for x,y in zip(a,b)),60)
        guess = self.root.parent/'guess'
        with contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(EXAMPLE/'build_ts_guess.py'))['main'](guess)
        for name in ('ts_guess.json','ts_guess.xyz'):
            self.assertEqual((guess/name).read_bytes(),(EXAMPLE/name).read_bytes())
        record = read_json(guess/'ts_guess.json')
        self.assertAlmostEqual(record['forming_pair']['distance_angstrom'],2.25,places=8)
        torsions = record['ring_torsions_degrees']
        self.assertTrue(all(a*b<0 for a,b in zip(torsions,torsions[1:]+torsions[:1])))

    def test_chair_windows_accept_the_guess_and_refuse_a_boat(self):
        from agentdft.gates.geometry import cross, dot, sub, unit, window_value
        windows = self.plan['jobs']['ts']['roles']['geometry_windows']
        self.assertEqual(windows,self.plan['jobs']['guess']['roles']['geometry_windows'])
        self.assertEqual([(w['kind'],w['atoms'],w['min'],w['max']) for w in windows],
                         [('dihedral',[3,4,5,6],115,165),('dihedral',[6,1,2,3],30,80)])
        chair = [[float(v) for v in row[1:]] for row in xyz_rows((EXAMPLE/'ts_guess.xyz').read_bytes())]
        for w in windows:
            self.assertTrue(w['min']+10<=window_value(chair,w)<=w['max']-10)
        # A boat made by geometry alone: the C3 flap (C3, H11, H12) mirrored through the plane of C1, C2, C4, C5.
        centre = [sum(chair[i][k] for i in (0,1,3,4))/4 for k in range(3)]
        normal = unit(cross(sub(chair[3],chair[0]),sub(chair[4],chair[1])))
        boat = [list(p) for p in chair]
        for i in (2,10,11):
            offset = dot(sub(chair[i],centre),normal)
            boat[i] = [x-2*offset*n for x,n in zip(chair[i],normal)]
        self.assertTrue(all(not w['min']<=window_value(boat,w)<=w['max'] for w in windows))


class MadeUpSpinEvidence(ProjectCase):
    def made_up_logs(self):
        plan,logs = test_pathway.PathwayCase.pathway_inputs(self)
        plan.update(protocol_id='u'+plan['protocol_id'],protocol_revision=1)
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        species = plan['species'][0]
        species.update(multiplicity=2,radical_centres=[1])
        for k in ('a','s','b'):
            plan['jobs'][k+'_stab']=dict(kind='stability',species=species['id'],parent=k,input=dict(type='checkpoint'))
            route = route_for(plan['jobs'][k+'_stab'],protocol,plan)
            logs[k+'_stab']=(route+'\n-----\n'+fragments.STATE+fragments.frame()+fragments.ENERGY+
                             'The wavefunction is stable under the perturbations considered.\n'+fragments.NORMAL).encode()
        logs['b_stab']=logs['b_stab'].replace(b'is stable under the perturbations considered',b'has an internal instability')
        density = (b'Mulliken charges and spin densities:\n              1          2\n'
                   b' 1 C -0.10 0.80\n 2 C 0.05 -0.10\n 3 C 0.05 0.30\n')
        summed = density.replace(b'densities:',b'densities with hydrogens summed into heavy atoms:').replace(b'0.80',b'0.10')
        for k,raw in logs.items():
            raw = raw.replace(b'#p M062X/',b'#p UM062X/').replace(b'E(RHF)',b'E(UM062X)').replace(b'E(RM062X)',b'E(UM062X)')
            raw = raw.replace(b'#N HF/test Freq',b'#N UM062X/6-31G(d) Freq')
            raw = raw.replace(b'Multiplicity = 1',b'Multiplicity = 2')
            logs[k]=raw.replace(b'SCF Done:',density+summed+b'S**2 before annihilation 0.7800, after 0.7501\nSCF Done:')
        return plan,protocol,logs,density

    def test_made_up_location_contamination_and_revision_one(self):
        plan,protocol,logs,block = self.made_up_logs()
        job = plan['jobs']['a']
        roles = dict(species_id=job['species'],route=route_for(job,protocol,plan))
        def check(raw,**kwargs):
            return evaluate('minimum',raw,plan,protocol,roles=roles,**kwargs)
        raw = logs['a']
        opt,freq = raw.split(fragments.NORMAL.encode(),1)
        def last(changed):
            return opt+fragments.NORMAL.encode()+changed
        plan['species'][0].update(atom_ids=['11','22','33'],radical_centres=[11])
        good = check(raw)
        self.assertEqual(good['disposition'],'PASS',good['reasons'])
        self.assertEqual(good['measurements']['largest_spin_densities'][0]['map'],'11')
        self.assertEqual([r['atom'] for r in good['measurements']['largest_spin_densities']],[1,3,2])
        for changed,disposition,reason in [(freq.replace(block,block+block.replace(b'0.80',b'0.10').replace(b'0.30',b'1.00')),'HOLD','spin_location'),
                                           (freq.replace(block,b''),'ERROR','spin_density_not_reported'),
                                           (freq.replace(b'0.7800',b'0.8251'),'HOLD','spin_contamination'),
                                           (freq.replace(b'E(UM062X)',b'E(RM062X)'),'HOLD','level_mismatch')]:
            gate = check(last(changed))
            self.assertEqual((gate['disposition'],gate['reasons']),(disposition,[reason]))
        rules = self.root.parent/'rules'
        shutil.copytree(DATA/'references/gates',rules)
        old = read_json(rules/'spin.json')
        del old['location']
        (rules/'spin.json').write_text(json.dumps(dict(old,revision=1)))
        gate = check(last(freq.replace(block,b'')),gate_dir=rules)
        self.assertEqual(gate['disposition'],'PASS')
        self.assertNotIn('spin_location',gate['measurements'])

    def test_made_up_failed_step_keeps_its_retry(self):
        plan,protocol,logs,_ = self.made_up_logs()
        job = plan['jobs']['a']
        roles = dict(species_id=job['species'],route=route_for(job,protocol,plan))
        opt = logs['a'].split(fragments.NORMAL.encode(),1)[0]
        # The optimisation stops before its frequency step: the location test waits for that step.
        for marker,code in [(' -- Number of steps exceeded','max_steps'),('Convergence failure','scf_failure')]:
            gate = evaluate('minimum',opt+(marker+'\nError termination\n').encode(),plan,protocol,roles=roles)
            self.assertEqual((gate['disposition'],gate['retry_code'],gate['reasons']),('RETRY',code,[code]))
            self.assertNotIn('spin_location',gate['measurements'])
        # The job stops before any SCF result: no S² was printed, and the termination decides.
        early = opt.split(b'Mulliken charges')[0]+b'galloc\nError termination\n'
        gate = evaluate('minimum',early,plan,protocol,roles=roles)
        self.assertEqual((gate['disposition'],gate['retry_code'],gate['reasons']),('RETRY','memory',['memory']))
        rules = self.root.parent/'rules'
        shutil.copytree(DATA/'references/gates',rules)
        old = read_json(rules/'spin.json')
        del old['location']
        (rules/'spin.json').write_text(json.dumps(dict(old,revision=1)))
        gate = evaluate('minimum',early,plan,protocol,roles=roles,gate_dir=rules)
        self.assertEqual((gate['disposition'],gate['reasons']),('ERROR',['spin_not_reported','memory']))

    def test_made_up_stability_lineage_report_si_and_review(self):
        plan,protocol,logs,_ = self.made_up_logs()
        plan['jobs']['asp']['reviewer_checkpoint']=True
        self.ctrl = test_plan_execution.PlanExecutionTests.open_project(self,plan,logs,
            b'3\nmade-up\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        def states():
            with self.ctrl.ledger.reading() as db:
                return {s['id']:s for s in project_table(self.ctrl,db)['states']}
        self.assertEqual(self.finish('a')['verdict'],'PASS')
        packet = Path(build_packet(self.ctrl,'job',['asp'])['packet'])
        answer = self.root.parent/'answer'
        answer.write_text('AGREE\nMade-up evidence for the checkpoint.')
        self.command('review','record','--packet',packet,'--answer-file',answer)
        self.assertEqual(self.finish('asp')['verdict'],'PASS')
        self.assertEqual(states()['a']['fill_from'],'wavefunction stability not yet tested')
        a = self.finish('a_stab')
        self.assertEqual(a['verdict'],'PASS')
        self.assertEqual(states()['a']['status'],'verified')
        for job in ('b','bsp','b_stab'):
            self.assertEqual(self.finish(job)['verdict'],'HOLD' if job=='b_stab' else 'PASS')
        self.assertEqual(states()['b']['fill_from'],'wavefunction stability test did not pass')
        self.assertIsNone(states()['b']['g'])
        self.command('report','--si')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        self.assertIn('Open-shell states: the expectation value of S² before annihilation lies between 0.780 and 0.780 (expected 0.750, limit 0.825); the wavefunction stability test at the geometry level passed for 1 of 3 states.',report)
        self.assertIn('The unpaired electron sits on the planned atom in 2 of 2 minima.',report)
        si = (self.root/'results/si/supporting-information.md').read_text(encoding='utf8')
        self.assertIn('Open-shell species were treated with the unrestricted formalism; the expectation value of S² before annihilation was at most 0.780 (expected 0.750). The stability of each wavefunction was tested at the geometry level.',si)
        self.assertIn('s2_before',(self.root/'results/si/energies.csv').read_text().splitlines()[0])
        for kind,jobs in [('table',[]),('job',['asp'])]:
            packet = Path(build_packet(self.ctrl,kind,jobs)['packet'])
            text = (packet/'REVIEW.md').read_text(encoding='utf8')
            self.assertIn('S² 0.780, 0.780; largest spin densities: C1 0.800, C3 0.300, C2 -0.100; stability: PASS',text)
            self.assertTrue((packet/'jobs/a_stab/1/check.json').is_file())
        with self.ctrl.ledger.transaction() as db:
            db.execute('UPDATE attempts SET parent_hash=? WHERE id=?',('0'*64,a['attempt']))
        self.assertIsNone(states()['a']['g'])
