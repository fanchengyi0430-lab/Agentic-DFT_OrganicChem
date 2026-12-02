"""Offline ion-pair rehearsal. All energy and log fragments in these tests are made up.

A species of one atom is new in this example. Its single-point log has never been read by this tool, because no such log existed when the reader was written. The first live run tests it.
"""
from argparse import Namespace
import json
from copy import deepcopy
import math
import os
from pathlib import Path
import runpy
import shutil
import unittest
from unittest.mock import patch

from agentdft.codes.gaussian16.inputs import job_roles, make_input, xyz_rows
from agentdft.codes.gaussian16.parser import H2K
from agentdft.controller import Controller
from agentdft.energy.diagram import render, review_digest
from agentdft.energy.pathway import FIELDS, assemble_table, atom_corrections, atom_energy, csv_rows, project_table
from agentdft.gates import evaluate
from agentdft.graph import GATES
from agentdft.intake.commands import execute
from agentdft.io import DATA, digest, read_json
from agentdft.project import check_plan, initialize
from agentdft.report.pathway import competition_lines
from agentdft.site import allocation, load
from agentdft.transport.helper import validate_input
from tests.support import ProjectCase
from tests.unit.test_general_gates import archive, NORMAL

EXAMPLE = DATA/'examples/ion-pair'
SITE = EXAMPLE/'rehearsal-site.toml'
READY = 'cl_sp br_sp nme4 mebr mecl nme4cl nme4br guess_bridge guess_cl_end'.split()
RULES = read_json(DATA/'references/energy.json')
METHODS = 'Free atoms and monatomic ions have no vibrational or rotational contribution; their thermal terms are the ideal-gas translational terms at the stated temperature and pressure.'
CAUTION = ('This is a gas-phase number. Without a solvent the free ions are far less stable than they are in solution, '
           'so an energy measured from the separated ions is not a barrier and says nothing about the reaction in solution. '
           'The barriers in this report are measured from the associated ion pair or from a complex that contains it. The From column of the differences table gives the reference of each.')


class IonPairExample(ProjectCase):
    def setUp(self):
        super().setUp()
        self.plan = read_json(EXAMPLE/'plan.json')
        self.species = {s['id']:s for s in self.plan['species']}
        self.protocol = read_json(DATA/'references/protocols'/(self.plan['protocol_id']+'.json'))

    def open(self, replay=None):
        initialize(self.root,SITE,plan_path=EXAMPLE/'plan.json',replay_dir=replay)
        self.ctrl = Controller(self.root)

    def test_ready_jobs_routes_reservations_and_checkpoints(self):
        check = check_plan(EXAMPLE/'plan.json',SITE)
        self.assertEqual((check['errors'],check['warnings'],check['ready_jobs']),([],[],READY))
        self.open()
        self.assertEqual(self.command('next')['ready'],READY)
        self.assertEqual(len(self.ctrl.jobs),30)
        self.assertEqual(len(check['reviewer_checkpoints']),12)
        seconds = 0
        for key,job in self.ctrl.jobs.items():
            roles = job_roles(job,self.plan,key)
            src = job['input']
            path = 'bridge' if 'bridge' in key else 'cl_end'
            rows = None if src['type']=='checkpoint' else xyz_rows((EXAMPLE/src.get('file','ts_guess_'+path+'.xyz')).read_bytes())
            deck = make_input(job,self.plan,self.protocol,rows=rows,roles=roles,from_file=bool(rows))
            if key in READY:
                deck = self.ctrl.show_job(key)['input.gjf'].encode('ascii')
            resources = job.get('resources',self.plan['resources'])
            self.assertEqual(validate_input(deck,GATES[job['kind']],resources),src['type']=='checkpoint')
            cores,wall = allocation(load(SITE),resources)
            seconds += cores*wall
            if key.startswith('guess_'):
                # The chloride-end guess also holds the cation by its distance to the bromide.
                held = b'B 7 3 F\n' if key=='guess_cl_end' else b''
                self.assertTrue(deck.endswith(b'\n\nB 1 2 F\nB 1 3 F\n'+held+b'\n'))
            if 'rung' in job:
                rung = next(s for s in self.plan['steps'] if s['id']==job['step'])['rungs'][job['rung']-1]
                self.assertEqual(rung['core_seconds'],rung['attempt_limit']*cores*wall)
                self.assertEqual(roles['core_atoms'],list(range(1,7)))
                self.assertEqual([r['atom'] for r in roles['nontransferring_atoms']],list(range(12,24)))
        self.assertEqual((seconds/3600,check['estimate_core_hours'],check['cap_core_hours']),(2290*8/60,seconds/3600,400))
        packet = Path(self.command('review','packet','--plan')['packet'])
        brief = (packet/'REVIEW.md').read_text(encoding='utf8')
        for name in ['chloride','bromide']:
            self.assertIn(name+': one atom. Single point only; its thermal terms are computed by the tool (ideal-gas translation).',brief)
        for item in self.plan['structure_sources']:
            self.assertEqual((packet/'plan/sources'/item).read_bytes(),(EXAMPLE/item).read_bytes())

    def test_reproduce_symmetry_guesses_and_mapped_readback(self):
        out = self.root.parent
        for name in ('make_drawing','build_structures','build_ts_guess'):
            runpy.run_path(str(EXAMPLE/(name+'.py')))['main'](out)
        shutil.copyfile(EXAMPLE/'structures.json',out/'structures.json')
        execute(Namespace(action='read',request=out/'structures.json',output=out/'readback'))
        for f in out.rglob('*'):
            if f.is_file():
                self.assertEqual(f.read_bytes(),(EXAMPLE/f.relative_to(out)).read_bytes(),f.name)
        models = read_json(out/'readback/models.json')['species']
        self.assertEqual(len(models),7)
        from rdkit import Chem
        for s in models:
            k = s['id']
            record = read_json(out/'prepared'/k/'preparation.json')
            raw = (out/(k+'.xyz')).read_bytes()
            self.assertEqual(raw,(out/'prepared'/k/'seed.xyz').read_bytes())
            self.assertEqual(record['sha256'],digest(raw))
            self.assertLess(record['max_deviation_angstrom'],1e-6)
            self.assertEqual([r[0] for r in xyz_rows(raw)],s['atoms'])
            self.assertEqual({f:self.species[k][f] for f in s},s)
            seed, = Chem.SDMolSupplier(str(out/'prepared'/k/'seed.sdf'),removeHs=False)
            self.assertEqual(Chem.GetFormalCharge(seed),s['charge'])
            self.assertEqual([str(a.GetAtomMapNum()) for a in seed.GetAtoms()],s['atom_ids'])
            for r,p in zip(xyz_rows(raw),seed.GetConformer().GetPositions(),strict=True):
                self.assertLess(math.dist(list(map(float,r[1:])),p),1e-8)
        for path,targets in [('bridge',[2.31,2.48]),('cl_end',[2.19,2.60])]:
            record = read_json(out/f'ts_guess_{path}.xyz.json')
            rows = xyz_rows((out/record['file']).read_bytes())
            seed = xyz_rows((EXAMPLE/record['source']).read_bytes())
            xyz = [list(map(float,r[1:])) for r in rows]
            source = [list(map(float,r[1:])) for r in seed]
            for i in (0,3,4,5):
                self.assertEqual(xyz[i],source[i])
            shifts = [[a-b for a,b in zip(p,q)] for p,q in zip(xyz[6:],source[6:])]
            frozen = self.plan['jobs']['guess_'+path]['roles']['frozen_pairs']
            if path=='cl_end':
                # The cation moves as one rigid body, by less than 0.001 angstrom, onto the held distance.
                self.assertLess(record['cation_shift_angstrom'],1e-3)
                for shift in shifts:
                    self.assertLess(math.dist(shift,shifts[0]),3e-8)
                self.assertAlmostEqual(math.dist(xyz[6],xyz[2]),record['held_target_angstrom'],places=7)
                self.assertEqual(frozen[2:],[dict(pair=record['held_pair'],target=record['held_target_angstrom'])])
            else:
                self.assertEqual(shifts,[[0.,0.,0.]]*17)
                self.assertEqual(len(frozen),2)
            for i,target in enumerate(targets,1):
                self.assertAlmostEqual(math.dist(xyz[0],xyz[i]),target,places=8)
            windows = self.plan['jobs']['guess_'+path]['roles']['geometry_windows']
            for key in ['ts_'+path,'ts_'+path+'_sp']:
                self.assertEqual(windows,self.plan['jobs'][key]['roles']['geometry_windows'])
            for w in windows:
                i,j = w['atoms']
                self.assertLess(w['min'],math.dist(xyz[i-1],xyz[j-1]))
                self.assertGreater(w['max'],math.dist(xyz[i-1],xyz[j-1]))
            for side,parts in [('r',('nme4cl','mebr')),('p',('nme4br','mecl'))]:
                bonds = {tuple(sorted(int(s['atom_ids'][i-1]) for i in pair)) for k in parts
                         for s in [self.species[k]] for pair in s['bonds']}
                self.assertEqual(bonds,set(map(tuple,self.species[f'cplx_{side}_{path}']['bonds'])))

    def test_one_atom_and_reference_validation(self):
        out = self.root.parent/'example'
        shutil.copytree(EXAMPLE,out)
        def errors(edit,change_csv=False):
            plan = deepcopy(self.plan)
            edit(plan)
            (out/'plan.json').write_text(json.dumps(plan),encoding='utf8')
            if change_csv:
                with (out/'changes.csv').open('a') as f:
                    f.write('pairing,nme4 + cl,nme4cl\n')
            return ' '.join(e['message'] for e in check_plan(out/'plan.json',SITE)['errors'])
        def change(field,value):
            return lambda p:p['species'][0].update({field:value})
        for f,v,phrase in [('multiplicity',2,'cl: a species of one atom must be closed-shell in this version'),
                           ('atoms',['He'],'cl: no mass is on file for element He; add it to references/energy.json before planning this atom'),
                           ('linear',True,'linear false'),('bonds',[[1,1]],'empty bonds'),('stereo',['1R'],'empty bonds')]:
            self.assertIn(phrase,errors(change(f,v)))
        self.assertIn('cl: a species of one atom takes a single point only',errors(lambda p:p['jobs']['cl_sp'].update(kind='min')))
        self.assertIn('single point needs its reference geometry parent',errors(lambda p:p['jobs']['mecl_sp'].update(parent=None,input=dict(type='file',file='mecl.xyz'))))
        rule = ': separated ions of opposite charge cannot be the zero of a gas-phase profile. Use the associated ion pair, and declare the separated ions under energy.ion_pairing.'
        bad = 'nme4 + cl + mebr'
        for place,edit in [('energy.reference_zero',lambda p:p['energy'].update(reference_zero=bad)),
                           ('path bridge',lambda p:p['energy']['paths'][0]['states'].__setitem__(0,bad)),
                           ('competition cation_position',lambda p:p['energy']['competitions'][0].update(reference=bad))]:
            self.assertIn(place+rule,errors(edit))
        def pair(**kw):
            return lambda p:p['energy']['ion_pairing'][0].update(kw)
        self.assertIn('unbalanced atoms or charge',errors(pair(associated='nme4br')))
        phrase = 'ion pairing chloride: the separated side needs a cation and an anion as separate species, and the associated side must combine them'
        self.assertIn(phrase,errors(pair(separated='nme4cl')))
        self.assertIn(phrase,errors(pair(associated='nme4 + cl')))
        self.assertIn('changes row pairing: it starts from or ends at separated ions of opposite charge; declare the ion pairing under energy.ion_pairing',
                      errors(lambda p:p['energy'].pop('ion_pairing'),change_csv=True))

    def test_atomic_thermal_terms(self):
        for el,g in [('Cl',-.015023),('Br',-.016176),('F',-.014159)]:
            h,actual = atom_corrections(el,298.15,1,RULES)
            self.assertEqual((round(h,6),round(actual,6)),(.002360,g))
        t,p = 350.,.5
        h,g = atom_corrections('Br',t,p,RULES)
        na,k,hp,eh = 6.02214076e23,1.380649e-23,6.62607015e-34,4.3597447222071e-18
        r = na*k
        z = (2*math.pi*78.91834*1.66053906660e-27*k*t/hp**2)**1.5*(k*t/(101325*p))
        enthalpy = 2.5*r*t
        entropy = r*(math.log(z)+2.5)
        self.assertAlmostEqual(h,enthalpy/(na*eh),places=14)
        self.assertAlmostEqual(g,(enthalpy-t*entropy)/(na*eh),places=14)
        state = atom_energy('Br',-100,t,p,RULES,1.)
        self.assertAlmostEqual(state['g'],-100+g+state['standard_shift_kcal']/H2K)
        self.assertGreater(state['standard_shift_kcal'],0)
        self.assertEqual(state['gq'],state['g'])

    def test_made_up_atom_evidence_and_publications(self):
        # Construct test fragments in memory. No log here is a Gaussian observation.
        route = self.protocol['routes']['sp']
        ar = archive([['Cl',0,0,0]],-100).replace('0,1\\','-1,1\\')
        raw = (route+'\n-----\nCharge = -1 Multiplicity = 1\nSCF Done: E(RM062X) = -100 A.U.\n'+ar+NORMAL).encode()
        def gate(data):
            return evaluate('single_point',data,self.plan,self.protocol,roles=dict(species_id='cl'))
        self.assertEqual(gate(raw)['disposition'],'PASS')
        frame = b'Input orientation:\n-----\nCenter Atomic Atomic Coordinates\nNumber Number Type X Y Z\n-----\n1 17 0 0.0 0.0 0.0\n-----\n'
        with_frame = raw.replace(b'SCF Done:',frame+b'NAtoms= 1\nSCF Done:')
        self.assertEqual(gate(with_frame)['disposition'],'PASS')
        self.assertIn('atom_order',gate(with_frame.replace(b'1 17 0',b'1 35 0'))['reasons'])
        self.assertIn('atom_order',gate(with_frame.replace(b'NAtoms= 1',b'NAtoms= 2'))['reasons'])
        for a,b in [(b'Cl,',b'Br,'),(b'Cl,0,0,0',b'Cl,0,0,0\\Cl,1,0,0'),(b'-1 Multiplicity',b'0 Multiplicity'),
                    (b'Multiplicity = 1',b'Multiplicity = 3'),(b'HF=-100',b'HF=-101'),(b'SCF Done:',b'Gone:'),
                    (b'6-311+G(d,p)',b'6-31G(d)'),(NORMAL.encode(),b'')]:
            self.assertNotEqual(gate(raw.replace(a,b))['disposition'],'PASS',(a,b))
        (self.root.parent/'cl_sp.log').write_bytes(raw)
        self.open(self.root.parent)
        self.assertEqual(self.finish('cl_sp')['verdict'],'PASS')
        with self.ctrl.ledger.reading() as db:
            state = next(s for s in project_table(self.ctrl,db)['states'] if s['id']=='cl')
        self.assertEqual((state['status'],state['frequency_kind'],state['symmetry_number']),('verified','atom',1))
        self.assertEqual(state['evidence']['thermal'],'computed: references/energy.json one_atom')
        self.assertIn('attempt',state['evidence']['single_point'])
        self.assertEqual(state['gq'],state['g'])
        self.command('report','--si','--structures','--plain-decisions')
        for filename,phrase in [('report.md','one atom, computed thermal terms'),('si/supporting-information.md',METHODS),
                                ('structures/cl.svg','Cl1'),('decisions.md','A single atom needs only an electronic energy calculation.')]:
            self.assertIn(phrase,(self.root/'results'/filename).read_text(encoding='utf8'))
        self.assertIn('cl_sp',(self.root/'results/si/evidence.csv').read_text(encoding='utf8'))
        packet = Path(self.command('review','packet','--table')['packet'])
        self.assertEqual((packet/'jobs/cl_sp/1/output.log').read_bytes(),raw)

    def test_single_point_placement_window_holds_the_other_geometry(self):
        def fragments(path):
            rows = xyz_rows((EXAMPLE/f'ts_guess_{path}.xyz').read_bytes())
            atomic_numbers = {'C':6,'N':7,'H':1,'Cl':17,'Br':35}
            orientation = 'Input orientation:\n-----\nCenter Atomic Atomic Coordinates\nNumber Number Type X Y Z\n-----\n'
            orientation += ''.join(f"{i} {atomic_numbers[r[0]]} 0 {' '.join(r[1:])}\n" for i,r in enumerate(rows,1))
            return (self.protocol['routes']['sp']+'\n-----\nCharge = 0 Multiplicity = 1\n'+orientation+'-----\n'
                    +'SCF Done: E(RM062X) = -100 A.U.\n'+archive(rows,-100)+NORMAL).encode()
        job = self.plan['jobs']['ts_cl_end_sp']
        for path,status in [('cl_end','PASS'),('bridge','HOLD')]:
            raw = fragments(path)
            gate = evaluate('single_point',raw,self.plan,self.protocol,parent_raw=raw,roles=job_roles(job,self.plan,'ts_cl_end_sp'))
            self.assertEqual(gate['disposition'],status,gate['reasons'])
            self.assertEqual(gate['reasons'],['geometry_window'] if status=='HOLD' else [])

    def test_made_up_single_point_must_carry_the_generated_route(self):
        # Made-up fragments. A single point of a molecule reads the geometry and the wavefunction of its parent's checkpoint.
        job = self.plan['jobs']['mebr_sp']
        roles = job_roles(job,self.plan,'mebr_sp')
        deck = make_input(job,self.plan,self.protocol,roles=roles)
        self.assertIn(b'%oldchk=parent.chk',deck.splitlines())
        generated = self.protocol['routes']['sp']+' Geom=AllCheck Guess=Read'
        self.assertIn(generated.encode(),deck.splitlines())
        rows = xyz_rows((EXAMPLE/'mebr.xyz').read_bytes())
        orientation = 'Input orientation:\n-----\nCenter Atomic Atomic Coordinates\nNumber Number Type X Y Z\n-----\n'
        orientation += ''.join(f"{i} {dict(C=6,H=1,Br=35)[r[0]]} 0 {' '.join(r[1:])}\n" for i,r in enumerate(rows,1))
        def log(route):
            return (route+'\n-----\nCharge = 0 Multiplicity = 1\n'+orientation+'-----\n'
                    +'SCF Done: E(RM062X) = -100 A.U.\n'+archive(rows,-100)+NORMAL).encode()
        def gate(route,**kw):
            return evaluate('single_point',log(route),self.plan,self.protocol,parent_raw=log(route),roles=roles,**kw)
        self.assertEqual(gate(generated,input_bytes=deck)['disposition'],'PASS')
        fresh = gate(self.protocol['routes']['sp'],input_bytes=deck)
        self.assertEqual((fresh['disposition'],fresh['reasons']),('ERROR',['input_mismatch']))
        # Without the generated input on file there is nothing to compare with.
        self.assertEqual(gate(self.protocol['routes']['sp'])['disposition'],'PASS')
        # Which plans carry this revision of the rule: one-atom species, a placement competition, or an open shell.
        for example,revision in [('ion-pair',2),('radical-closure',2),('endo-exo',1),('diels-alder',1)]:
            root = self.root.parent/('rule-'+example)
            initialize(root,DATA/'examples'/example/'rehearsal-site.toml',plan_path=DATA/'examples'/example/'plan.json')
            self.assertEqual(read_json(root/'plan/rules/single_point.json')['revision'],revision,example)

    def made_up_table(self, *, higher=False, missing=False, gap=2., disconnected=False):
        states,ends = {},{}
        rows = csv_rows((EXAMPLE/'states.csv').read_bytes())
        for row in rows:
            k,s = row['state'],self.species[row['species']]
            level = {'nme4cl':10. if higher else -10.,'ts_bridge':5.,'ts_cl_end':5.+gap}.get(k,0.)
            states[k] = dict(id=k,name=row['name'],origin=s['origin'],atoms=s['atoms'],charge=s['charge'],
                             status='verified',small_job=row['small_job'],warnings=[],
                             frequency_kind='ts' if k.startswith('ts_') else 'atom' if len(s['atoms'])==1 else 'min',
                             **dict.fromkeys(FIELDS,level/H2K))
            if k=='ts_cl_end':
                states[k]['gq'] -= .5/H2K
            if k=='nme4cl':
                states[k]['gq'] *= .95
            if missing and k=='cl':
                states[k].update(status='unresolved',**dict.fromkeys(FIELDS))
            if k.endswith('_irc'):
                path = 'bridge' if 'bridge' in k else 'cl_end'
                side = 'reactant' if k.startswith('cplx_r_') else 'product'
                if not (disconnected and path=='cl_end' and side=='product'):
                    ends[k] = ('ts_'+path,'substitution_'+path,side)
        diffs = csv_rows((EXAMPLE/'changes.csv').read_bytes())
        diffs.append({'name':'chloride_association','from':'nme4 + cl','to':'nme4cl'})
        return assemble_table(dict(self.plan,question='Made-up ion-pair energies for testing.'),self.protocol,RULES,
                              self.ctrl.budget(),states,diffs,ends)

    def test_made_up_pairings_report_review_and_fingerprint(self):
        self.open()
        for higher,missing,phrase in [(False,False,'below'),(True,False,'above'),(False,True,None)]:
            table = self.made_up_table(higher=higher,missing=missing)
            row = table['ion_pairing'][0]
            if missing:
                self.assertEqual((row['status'],row['missing_states']),('unresolved',['cl']))
                self.assertTrue(all(row['delta_'+f] is None for f in FIELDS))
                expected = 'Ion pairing chloride: no value is given, because chloride is not verified.'
            else:
                self.assertAlmostEqual(row['delta_g'],10 if higher else -10)
                expected = (f'Ion pairing chloride: tetramethylammonium chloride lies 10.00 kcal/mol {phrase} '
                            'tetramethylammonium + chloride in free energy (quasi-harmonic 9.50). '+CAUTION)
            with patch('agentdft.report.pathway.project_table',return_value=table):
                self.command('report')
            with patch('agentdft.review.project_table',return_value=table):
                packet = Path(self.command('review','packet','--table')['packet'])
            report = (self.root/'results/report.md').read_text(encoding='utf8')
            brief = (packet/'REVIEW.md').read_text(encoding='utf8')
            self.assertIn(expected,report.splitlines())
            self.assertIn('| chloride_association (separated ions, gas phase) |',report)
            self.assertIn('| reaction_of_the_free_anions |',report)
            self.assertIn(expected,brief.splitlines())
            self.assertIn('Is every barrier measured from the associated ion pair or from a complex that contains it, and is every number that starts from separated ions presented as an ion-pairing energy and not as a barrier?',brief)
            fingerprint = review_digest(table)
            row['delta_g'] = 12.
            self.assertNotEqual(fingerprint,review_digest(table))

    def test_made_up_placement_outcomes(self):
        self.open()
        for gap,disconnected in [(2.,False),(.4,False),(2.,True)]:
            table = self.made_up_table(gap=gap,disconnected=disconnected)
            states = {s['id']:s for s in table['states']}
            if disconnected:
                expected = ("Counterion placement cation_position: no difference is given, because chloride-end is not connected. "
                            "The lead's note under that step says how its search ended.")
            else:
                expected = (f'Counterion placement cation_position: the bridging transition state lies {gap:.2f} kcal/mol below the chloride-end '
                            'transition state (difference of the two barriers from tetramethylammonium chloride + bromomethane, '
                            f'quasi-harmonic {gap-.5:.2f}). Both placements lead to the same products, so the lower one is the barrier of this reaction at this level.')
                if gap<1.:
                    expected += ' The two placements are too close to call at this level.'
            self.assertEqual(list(competition_lines(table,states)),[expected])
        table = self.made_up_table()
        with patch.dict(os.environ,MPLCONFIGDIR=str(self.root.parent/'fonts')):
            figure = self.root.parent/'placement.svg'
            render(table,figure,from_project=True)
            self.assertIn('bridging TS 2.00 kcal/mol below chloride-end TS',figure.read_text(encoding='utf8'))
        comp, = table['competitions']
        comp['kind']='products'
        explicit = list(competition_lines(table,states))
        del comp['kind']
        self.assertEqual(explicit,list(competition_lines(table,states)))
        self.assertIn('product would form',explicit[0])
