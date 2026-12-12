"""The transition-state example must stay loadable: its plan, structures and energy lists."""
import csv
import hashlib
import importlib.util
import json
import os
import re
import itertools
from math import dist
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
from xml.etree import ElementTree

from agentdft.codes.gaussian16.inputs import job_roles, make_input, xyz_rows
from agentdft.controller import Controller
from agentdft.energy.diagram import review_digest
from agentdft.energy.pathway import project_table
from agentdft.graph import GATES
from agentdft.io import DATA, read_json
from agentdft.project import initialize
from agentdft.review import build_packet
from agentdft.transport import helper
from tests.support import ProjectCase

EXAMPLE = DATA / 'examples/ts-pilot'


class TransitionStatePilotExample(ProjectCase):
    def setUp(self):
        super().setUp()
        self.plan = read_json(EXAMPLE / 'plan.json')
        initialize(self.root, EXAMPLE / 'rehearsal-site.toml', plan_path=EXAMPLE / 'plan.json')
        self.ctrl = Controller(self.root)

    def test_first_jobs_are_ready_and_previews_pass_the_cluster_check(self):
        ready = self.ctrl.job_status(ready_only=True)['ready']
        self.assertEqual(ready, ['ave_c1', 'ave_c2', 'pent_c1', 'pent_c2', 'pent_c3', 'guess'])
        for key in ready:
            job = self.ctrl.jobs[key]
            preview = self.ctrl.show_job(key)
            deck = preview['input.gjf'].encode('ascii')
            self.assertFalse(helper.validate_input(deck, GATES[job['kind']], job.get('resources', self.plan['resources'])))
        self.assertTrue(self.ctrl.show_job('guess')['input.gjf'].endswith('\n\nB 1 6 F\nB 3 4 F\n\n'))
        self.assertEqual(self.ctrl.budget()['reserved'], 0)

    def test_every_job_renders_an_input_the_cluster_check_accepts(self):
        protocol = read_json(self.root / 'plan/protocol.json')
        stand_in = dict(ave='ave_c1.xyz', pent='pent_c1.xyz', ts='ts_guess.xyz')
        for key, job in self.ctrl.jobs.items():
            source = job['input']['type']
            rows = None
            if source != 'checkpoint':
                name = job['input']['file'] if source == 'file' else stand_in[job['species']]
                rows = xyz_rows((EXAMPLE / name).read_bytes())
            deck = make_input(job, self.plan, protocol, roles=job_roles(job, self.plan, key), rows=rows,
                              from_file=rows is not None, title='DFT ' + key)
            resources = job.get('resources', self.plan['resources'])
            self.assertEqual(helper.validate_input(deck, GATES[job['kind']], resources), source == 'checkpoint', key)

    def test_stability_deck_from_the_ts_checkpoint(self):
        from agentdft.graph import compile_graph
        job = dict(kind='stability', species='ts', parent='ts', input=dict(type='checkpoint'))
        self.plan['jobs']['stable'] = job
        self.assertEqual(compile_graph(self.plan)['stable'], job)
        deck = make_input(job, self.plan, self.ctrl.protocol, roles={})
        self.assertTrue(helper.validate_input(deck, 'stability', self.plan['resources']))
        self.assertIn(b'%oldchk=parent.chk', deck)
        for before, after in [(b'Stable',b'Stable=Opt'), (b'#p',b'#'), (b'Guess=Read',b'Guess=Mix'),
                              (b'6-31G(d)',b'6-311+G(d,p)'), (b'%oldchk=parent.chk\n',b'')]:
            with self.assertRaises(ValueError):
                helper.validate_input(deck.replace(before, after), 'stability', self.plan['resources'])
        for parent, source in [('guess','checkpoint'), ('ts','parent')]:
            job.update(parent=parent, input=dict(type=source))
            with self.assertRaisesRegex(ValueError, 'stability requires'):
                compile_graph(self.plan)

    def test_structures_match_the_plan(self):
        species = {s['id']: s for s in self.plan['species']}
        with (EXAMPLE/'states.csv').open(encoding='utf8', newline='') as stream:
            for row in csv.DictReader(stream):
                self.assertEqual(row['origin'], species[row['species']]['origin'], row['state'])
        for s in species.values():
            if s['origin'] == 'user-drawn':
                self.assertNotIn('inferred_from_literature', s)
        atoms = species['ave']['atoms']
        self.assertTrue(all(s['atoms'] == atoms and (s['charge'], s['multiplicity']) == (0, 1) for s in species.values()))
        step, = self.plan['steps']
        bonds = {key: {tuple(sorted(b)) for b in s['bonds']} for key, s in species.items()}
        forming, breaking = tuple(step['forming'][0]), tuple(step['breaking'][0])
        self.assertEqual(bonds['ave'] - bonds['pent'], {breaking})
        self.assertEqual(bonds['pent'] - bonds['ave'], {forming})
        self.assertEqual(bonds['ts'], bonds['ave'] & bonds['pent'])
        models = {s['id']: s for s in read_json(EXAMPLE / 'readback/models.json')['species']}
        for key in ('ave', 'pent'):
            self.assertEqual(models[key]['atoms'], atoms)
            self.assertEqual({tuple(sorted(b)) for b in models[key]['bonds']}, bonds[key])
        for key, job in self.ctrl.jobs.items():
            if job['input']['type'] != 'file':
                continue
            text = (EXAMPLE / job['input']['file']).read_text(encoding='ascii')
            rows = [line.split() for line in text.splitlines()[2:]]
            self.assertEqual([r[0] for r in rows], atoms, key)
            self.assertTrue(all(re.fullmatch(r'-?\d+\.\d{10}', v) for r in rows for v in r[1:]), key)
        record = read_json(EXAMPLE / 'ts_guess.json')
        raw = (EXAMPLE / 'ts_guess.xyz').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), record['sha256'])
        xyz = [[float(v) for v in line.split()[1:]] for line in raw.decode('ascii').splitlines()[2:]]
        frozen = {tuple(f['pair']): f['target'] for f in self.plan['jobs']['guess']['roles']['frozen_pairs']}
        self.assertEqual(set(frozen), {forming, breaking})
        for (i, j), target in frozen.items():
            self.assertAlmostEqual(dist(xyz[i-1], xyz[j-1]), target, delta=1e-6)
        self.assertEqual(record['shape'], 'chair')

    def test_plan_sources_and_review_brief(self):
        folder = Path(self.command('review', 'packet', '--plan')['packet'])
        manifest = read_json(folder/'manifest.json')
        radii = 'plan/rules/bonded_radii.json'
        self.assertIn(radii, [f['path'] for f in manifest['files']])
        self.assertEqual((folder/radii).read_bytes(), (DATA/'references/gates/bonded_radii.json').read_bytes())
        files = {f['path']:f for f in manifest['files'] if f['path'].startswith('plan/sources/')}
        self.assertEqual(set(files), {'plan/sources/'+name for name in self.plan['structure_sources']})
        with self.ctrl.ledger.transaction() as db:
            for name in self.plan['structure_sources']:
                path = 'plan/sources/'+name
                data = (EXAMPLE/name).read_bytes()
                sha = hashlib.sha256(data).hexdigest()
                row = db.execute('SELECT role,retention,location FROM artifacts WHERE path=? AND sha256=?', (path, sha)).fetchone()
                self.assertEqual(tuple(row), ('simulation-input','archived','archive/'+sha))
                for copy in (self.root/path, self.root/row['location'], folder/path):
                    self.assertEqual(copy.read_bytes(), data)
                self.assertEqual(files[path], dict(path=path, size=len(data), sha256=sha))
        brief = (folder/'REVIEW.md').read_text(encoding='utf8')
        self.assertEqual(brief[brief.index('## Protocol'):brief.index('## Answer')], f"""## Protocol

`m062x-631gd-6311pgdp-gas-tight`, revision 2. The lead's reason: {self.plan['protocol_reason']}

The routes of the protocol entry are templates. A job whose input is `checkpoint` reads its parent's checkpoint, which the generated input names in `%oldchk`. For a single point the tool also adds `Geom=AllCheck Guess=Read` to the route, so its geometry and its starting wavefunction are the parent's. `dft job show` prints the exact input of a job.

## Reviewer checkpoints in this plan

A job can start when its `parent` has passed and every job that lists it under `on_pass` has passed. A job with the input `irc_end` starts from the last point of the reaction path on the side it names. It can start only when both directions of the IRC pair have passed, and the tool tells the two sides apart by how the forming and breaking distances changed from the transition state to each end, not by the name of the direction. A job marked `reviewer_checkpoint` does not start, even then, until a reviewer's agreement has been recorded for it.

- irc_f, irc_r wait for the review of ts
- ave_irc_min, pent_irc_min wait for the review of irc_f, irc_r

The final energy table has its own review, and the report shows its status.

After an IRC direction exhausts its short-step retry, a lead decision can instead release both end minima from the displaced transition state. Their planned reviewer checkpoints still apply.

## What the user supplied

The files under `plan/sources/` are what the user supplied and the tool's records of reading and preparing the structures. Compare the plan's species with them.

""")
        source = self.root/'plan/sources/readback/ave/facts.json'
        source.write_bytes(b'x' * source.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'artifact fingerprint mismatch'):
            build_packet(self.ctrl, 'plan')

    def test_drawing_reproduces_the_endpoint_readback(self):
        import runpy
        from agentdft.intake import survey
        from agentdft.intake.commands import structure_set
        runpy.run_path(str(EXAMPLE/'make_drawing.py'))['main'](self.root.parent)
        file = self.root.parent/'claisen.cdxml'
        self.assertEqual(file.read_bytes(),(EXAMPLE/file.name).read_bytes())
        result = survey(file)
        self.assertEqual([(f['fragment_id'],f['flags'],f['isomeric_smiles'],f['formula']) for f in result['fragments']],
                         [('10',[],'C=CCOC=C','C5H8O'),('40',[],'C=CCCC=O','C5H8O')])
        self.assertEqual([(obj['kind'],obj['text']) for obj in result['objects']], [('arrow',''),('t','Claisen rearrangement')])
        _, records, changes = structure_set(read_json(EXAMPLE/'structures.json'),file.parent)
        models = read_json(EXAMPLE/'readback/models.json')
        self.assertEqual(changes,models['reaction_changes'])
        for item in models['species']:
            facts = records[item['id']]
            self.assertEqual(facts['species'],item)
            self.assertEqual(facts['source_sha256'],result['sha256'])
            self.assertEqual((item['origin'],item['contributor']),('user-drawn','user'))
            self.assertEqual([a['parent_map'] for a in facts['atoms'][6:]],[1,1,2,4,4,5,6,6])

    def test_energy_lists_build_an_unresolved_table(self):
        from agentdft.energy.pathway import export
        export(self.ctrl)
        table = json.loads((self.root / 'results/energy-table.json').read_text(encoding='utf8'))
        named = {s['id']: s for s in table['states']}
        self.assertEqual(named['ts']['name'], 'chair TS')
        self.assertTrue(all(s['status'] == 'unresolved' and s['g'] is None for s in table['states']))
        self.assertEqual(named[table['conventions']['reference_zero']]['origin'], 'user-drawn')
        self.assertTrue(all(row['delta_g'] is None for row in table['differences']))
        self.assertEqual(table['steps'][0]['status'], 'unresolved')
        self.assertIsNone(table['paths'][0]['highest_span'])


SHAPES = ('ave_c1', 'ave_c2', 'pent_c1', 'pent_c2', 'pent_c3')
ENDS = ('ave_irc_min', 'pent_irc_min')
JOBS = {'guess', 'ts', 'irc_f', 'irc_r', 'ts_sp', 'ave_irc_sp', 'pent_irc_sp',
        *ENDS, *SHAPES, *(job + '_sp' for job in SHAPES)}
DIFFERENCES = """name,from,to,delta_e,delta_h,delta_g,delta_gq,status
barrier_connected,ave_irc,ts,30.55,29.18,31.87,31.31,verified
reaction_connected,ave_irc,pent_irc,-17.68,-17.78,-17.64,-17.76,verified
reverse_barrier_connected,pent_irc,ts,48.23,46.96,49.50,49.07,verified
ave_c1_vs_connected,ave_irc,ave_c1,-1.96,-1.73,-0.88,-1.24,verified
ave_c2_vs_connected,ave_irc,ave_c2,-2.42,-2.19,-1.14,-1.50,verified
pent_c1_vs_connected,pent_irc,pent_c1,-0.93,-0.93,-0.76,-0.86,verified
pent_c2_vs_connected,pent_irc,pent_c2,-1.02,-1.00,-0.50,-0.71,verified
pent_c3_vs_connected,pent_irc,pent_c3,0.37,0.42,0.25,0.32,verified
barrier_from_lowest_reactant,ave_irc|ave_c1|ave_c2,ts,32.97,31.37,33.00,32.81,verified
barrier_from_located_shapes,ave_c1|ave_c2,ts,32.97,31.37,33.00,32.81,verified
reaction_between_located_shapes,ave_c1|ave_c2,pent_c1|pent_c2|pent_c3,-16.19,-16.52,-17.26,-17.12,verified
reaction_lowest_to_lowest,ave_irc|ave_c1|ave_c2,pent_irc|pent_c1|pent_c2|pent_c3,-16.19,-16.52,-17.26,-17.12,verified
"""


class PilotRehearsal(ProjectCase):
    def test_published_logs(self):
        logs = list((EXAMPLE/'replay').iterdir())
        self.assertEqual({p.name for p in logs}, {job+'.1.log' for job in JOBS} | {'ts.2.log'})
        for path in logs:
            with self.subTest(log=path.name):
                data = path.read_bytes()
                self.assertTrue(data.isascii() and data.endswith(b'\n') and b'\r' not in data)
                self.assertIsNone(re.search(rb'/opt/|/home/|GINC-(?!NODE)', data, re.I))

    def test_cli_walkthrough(self):
        self.walkthrough(9)

    def test_cli_walkthrough_pinned_revision_8(self):
        self.walkthrough(8)

    def walkthrough(self, revision):
        # A report includes project-specific decision IDs, attempt IDs and review times.
        identifiers = itertools.count(1)
        self.enterContext(patch('agentdft.ledger.uuid4',side_effect=lambda:UUID(int=next(identifiers))))
        scheduler_ids = itertools.count(1)
        self.enterContext(patch('agentdft.transport.simulated.uuid4', side_effect=lambda: UUID(int=next(scheduler_ids))))
        command = self.command
        def submit(job, *fault):
            return command('cluster', 'submit', '--job', job, *fault)['attempt']
        def resume(seconds):
            command('sim', 'advance', '--seconds', seconds)
            return command('resume')
        def reason(file, text):
            path = self.root.parent/file
            path.write_text(text, encoding='utf8')
            return path
        def gate(attempt):
            return read_json(self.root/'gates'/(attempt+'.json'))

        command('project', 'init', '--plan', EXAMPLE/'plan.json', '--site', EXAMPLE/'rehearsal-site.toml',
                '--replay-dir', EXAMPLE/'replay')
        if revision == 8:
            ctrl = Controller(self.root)
            with ctrl.ledger.transaction() as db:
                pin = self.root/'plan/recovery.json'
                pin.write_bytes((DATA/'tests/fixtures/recovery-8.json').read_bytes())
                ctrl.ledger.artifact(db, pin, 'recovery-rules', archive=True)
        self.assertEqual(command('next')['ready'], [*SHAPES, 'guess'])
        guess = submit('guess')
        resume(600)
        self.assertEqual(gate(guess)['disposition'], 'PASS')
        first = submit('ts', '--fault', 'job_fails')
        resume(600)
        held = command('status')['attempts']['ts']['attempt']
        self.assertEqual(first, held)
        verdict = gate(held)
        self.assertEqual((verdict['disposition'], verdict['reasons']), ('HOLD', ['scheduler_failed', 'wrong_eigenvalues']))
        command('decide', '--attempt', held, '--verdict', 'transition_state', '--kind', 'retry',
                '--reason-file', reason('restart.txt', 'Restart from the third optimization step with a smaller step.'),
                '--recovery-file', reason('recovery.json', '{"recipe":"ts_search","step":3}'))
        ts = submit('ts')
        resume(600)
        for attempt in (guess, ts):
            verdict = gate(attempt)
            self.assertEqual(verdict['disposition'], 'PASS')
            for kind, count in [('spectator share', 2), ('nontransferring atom stretch', 8), ('nontransferring atom share', 8)]:
                self.assertEqual([c['ok'] for c in verdict['checks'] if c['check'] == kind], [True]*count)

        rungs = command('status')['rungs']['claisen']
        self.assertEqual([(r['state'],r['attempts'],r['spent'],r['reserved']) for r in rungs],
                         [('completed',1,144,0),('succeeded',2,288,0)])
        directions = ('irc_f', 'irc_r')
        r1 = reason('ts-review.txt', 'AGREE\nThe imaginary mode follows the forming and breaking bonds.')
        for job in directions:
            command('job', 'review', '--job', job, '--reason-file', r1)
        ircs = {job:submit(job, '--fault', 'job_fails') for job in directions}
        resume(6000)
        ctrl = Controller(self.root)
        jobs = ctrl.job_status()['jobs']
        self.assertEqual([jobs[j] for j in directions], ['passed']*2)
        self.assertEqual([jobs[j] for j in ENDS], ['waiting for reviewer checkpoint']*2)
        packet = command('review', 'packet', '--job', ENDS[0], '--job', ENDS[1])['packet']
        contents = Path(packet)
        self.assertFalse((contents/'plan/sources').exists())
        self.assertEqual({p.name for p in (contents/'jobs').iterdir()}, {'guess','ts',*directions})
        self.assertEqual({p.name for p in (contents/'jobs/ts').iterdir()}, {'1','2'})
        self.assertIn('the IRC before the end minima', (contents/'REVIEW.md').read_text(encoding='utf-8'))
        r2 = reason('irc-review.txt', 'AGREE\nThe two directions reach opposite sides of the reaction.')
        for job in ENDS:
            command('job', 'review', '--job', job, '--reason-file', r2)
        attempts = {job:submit(job) for job in (*SHAPES, 'ts_sp', *ENDS)}
        resume(6000)
        for job, direction, side, line in [(ENDS[0], 'irc_r', 'reactant', 10447), (ENDS[1], 'irc_f', 'product', 8274)]:
            m = gate(attempts[job])['measurements']
            self.assertEqual(m['parent_attempt'], ircs[direction])
            self.assertEqual(m['geometry_source'], dict(job=direction, attempt=ircs[direction], side=side, frame_line=line))
        resume(6000)
        self.assertEqual(ctrl.job_status()['jobs'], dict.fromkeys(JOBS, 'passed'))

        def snapshot():
            return {p.relative_to(self.root):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in self.root.rglob('*') if p.is_file()}
        before = snapshot()
        for path in (self.root/'gates').glob('*.json'):
            result = command('gate','check','--attempt',path.stem)
            self.assertTrue(result['same'],(path.stem,result['differences']))
        current = command('gate','check','--attempt',held,'--rules','current')
        self.assertEqual((current['rules'],current['same']),('current',True))
        self.assertEqual(snapshot(),before)
        log = self.root/'runs'/held/'output.log'
        data = log.read_bytes()
        log.write_bytes(data+b'changed')
        with self.assertRaisesRegex(ValueError,'the collected files changed since collection'):
            ctrl.check_gate(held,'pinned')
        log.write_bytes(data)

        command('energies')
        results = self.root/'results'
        # Measured on the unmodified d138967 walkthrough with the same deterministic IDs.
        self.assertEqual(hashlib.sha256((results/'energy-table.json').read_bytes()).hexdigest(),
                         'e24d9657c19d044815ecf037fc186487bcfa27c96bdb096294e3cbc59f233db4')
        gates = b''.join(p.read_bytes() for p in sorted((self.root/'gates').glob('*.json')))
        self.assertEqual(hashlib.sha256(gates).hexdigest(), 'dbbcb3b0169424105bb7ebe202bab54cb57c265924f4c933e8fb9cdeac8e91a1')
        self.assertEqual((results/'differences.csv').read_bytes(), DIFFERENCES.encode('ascii'))
        table = read_json(results/'energy-table.json')
        self.assertEqual(table['level']['result'], 'SAME')
        # The changes CSV also compares two subsets of the complete groups.
        self.assertEqual(len(table['duplicates']), 13)
        self.assertEqual(len({frozenset(p['pair']) for p in table['duplicates']}), 9)
        self.assertTrue(all(p['result'] == 'DISTINCT' for p in table['duplicates']))
        step, = table['steps']
        self.assertEqual((step['id'], step['status'], round(step['barrier'], 2), round(step['delta_g'], 2)),
                         ('claisen', 'verified', 33.00, -17.26))
        names = {s['id']:s['name'] for s in table['states']}
        self.assertEqual((names[step['reactant']], names[step['product']]),
                         ('allyl vinyl ether, shape 2 (lowest of 3)', '4-pentenal, shape 1 (lowest of 4)'))
        ref = step['energy_reference']
        self.assertEqual(table['paths'][0]['highest_span']['energy_reference'], ref)
        self.assertEqual(table['zero_reference'], ref['reactant'])
        for side, chosen, end, gap in [('reactant','ave_c2','ave_irc',1.14),('product','pent_c1','pent_irc',0.76)]:
            self.assertEqual(ref[side]['chosen'], dict(id=chosen,name=names[chosen]))
            self.assertEqual(ref[side]['irc_end'], dict(id=end,name=names[end]))
            self.assertEqual(round(ref[side]['gap_kcal'],2), gap)
        with patch.dict(ctrl.plan['energy'],reference_zero='ave_c2'), ctrl.ledger.transaction() as db:
            self.assertEqual(project_table(ctrl,db)['zero_reference'],dict(ref['reactant'], expression='ave_c2'))
        self.assertEqual([round(ref[k],2) for k in ('irc_barrier_kcal','reaction_kcal','irc_reaction_kcal')],
                         [31.87,-17.26,-17.64])
        for file, sha in [('differences.csv','64f83887f40026e4e10bf59476c3da088768059160f918090e60e2f916c4b3f8'),
                          ('state-energies.csv','b7f62051237b827272876950412ac59ac2357119f63c41a1072ec86f5f291ecb')]:
            self.assertEqual(hashlib.sha256((results/file).read_bytes()).hexdigest(),sha)
        # Apply the pre-annotation fingerprint algorithm to the same attempt IDs and evidence.
        legacy = json.loads((results/'energy-table.json').read_bytes())
        for key in ('review','budget','zero_reference'):
            del legacy[key]
        del legacy['steps'][0]['energy_reference'], legacy['paths'][0]['highest_span']['energy_reference']
        old_digest = hashlib.sha256(json.dumps(legacy,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(review_digest(table),old_digest)
        command('report')
        packet = Path(command('review','packet','--table')['packet'])
        self.assertFalse((packet/'plan/sources').exists())
        self.assertEqual(read_json(packet/'manifest.json')['review_digest'],old_digest)
        review = command('review-table', '--answer', 'agree', '--reason-file',
                reason('table-review.txt', 'AGREE\nThe qualified shapes and the connected endpoints support the reported differences.'))
        self.assertEqual(review['table_sha256'],old_digest)
        with ctrl.ledger.transaction() as db:
            db.execute("UPDATE decisions SET recorded_at='2026-11-22 12:00:00'")
        command('report')
        report = (results/'report.md').read_text(encoding='utf8')
        self.assertIn('Review status — energy table reviewed by a fresh reviewer: AGREE',report)
        step_line, path_line = [line for line in report.splitlines() if line.startswith(('- claisen —','- chair —'))]
        for line in (step_line,path_line):
            for phrase in ('33.00 kcal/mol','allyl vinyl ether, shape 2','1.14 kcal/mol','ave_irc','31.87 kcal/mol',
                           '−17.26 kcal/mol','4-pentenal, shape 1','0.76 kcal/mol','pent_irc','−17.64 kcal/mol'):
                self.assertIn(phrase,line)
        self.assertIn(step_line,(packet/'REVIEW.md').read_text(encoding='utf8'))
        if importlib.util.find_spec('matplotlib') is not None:
            from matplotlib.figure import Figure
            from tests.unit.test_diagram import check_label_extents
            draw = Figure.draw
            def measure(fig, renderer):
                draw(fig, renderer)
                check_label_extents(self,fig,renderer)
            with patch.dict(os.environ, MPLCONFIGDIR=str(self.root.parent/'fonts')), patch.object(Figure,'draw',measure):
                command('diagram')
            labels = [n.text for n in ElementTree.parse(results/'energy-diagram.svg').iter('{http://www.w3.org/2000/svg}text')]
            self.assertTrue(any(s.startswith('Energy table reviewed') for s in labels))
            self.assertIn('Free-energy profile relative to ' + names[step['reactant']], ' '.join(labels))
            self.assertIn('Zero is allyl vinyl ether, shape 2. The IRC end lies 1.14 kcal/mol above it.', ' '.join(labels))
            for label in ('allyl vinyl ether, shape 2', '(lowest of 3)', '4-pentenal, shape 1', '(lowest of 4)'):
                self.assertIn(label, labels)
            self.assertNotIn('|', ' '.join(labels))
        self.assertFalse(any((results/n).exists() for n in ('si','structures','decisions.md')))
        original = {p.name:p.read_bytes() for p in results.iterdir() if p.is_file()}
        pins = {'report.md':'e1db74688474d833ca00d82e5bfab7867a3525a93c7bc2006fa34042a45f332a',
                'energy-diagram.svg':'7fca2b3bb1234ee1adf81c4834dec88a8769de08e0616b4e9f8b1548a07d631a',
                'energy-diagram.png':'a88b1bb871fa9c7bb227f47b3fcd982b5e6bfbc1c30b881d3d5f32f06e64e78b'}
        if revision == 8:
            pins['energy-table.json'] = '85e80eceb839aa6c5ed88c741403bc0fefc7a536c8aa4c53afc2df767e5aa194'
        for name in pins.keys() & original.keys():
            self.assertEqual(hashlib.sha256(original[name]).hexdigest(),pins[name],name)
        command('report','--si','--structures','--plain-decisions')
        self.assertEqual(original,{n:(results/n).read_bytes() for n in original})
        si = results/'si'
        self.assertEqual({p.name for p in si.iterdir()},
                         {'supporting-information.md','energies.csv','coordinates.xyz','frequencies.csv','evidence.csv'})
        def csv_rows(name):
            with (si/name).open(encoding='utf8',newline='') as f:
                return list(csv.DictReader(f))
        actual = csv_rows('energies.csv')
        physical = [s for s in table['states'] if 'frequency' in s['evidence']]
        self.assertEqual([r['structure'] for r in actual],[s['name'] for s in physical])
        xyz = iter((si/'coordinates.xyz').read_text(encoding='utf8').splitlines())
        freq = csv_rows('frequencies.csv')
        for r,s in zip(actual,physical):
            for col,key in [('electronic_energy','e'),('enthalpy','h'),('gibbs_energy','g'),('quasi_harmonic_gibbs_energy','gq')]:
                self.assertEqual(float(r[col]),s[key])
            evidence = gate(s['evidence']['frequency']['attempt'])['measurements']
            for col,key in [('zero_point_correction','zero_point'),('enthalpy_correction','enthalpy_correction'),('gibbs_correction','gibbs_correction')]:
                self.assertEqual(float(r[col]),evidence['thermochemistry'][key])
            self.assertEqual([float(f['frequency_cm1']) for f in freq if f['structure']==s['name']],evidence['frequencies_cm1'])
            count = int(next(xyz))
            self.assertTrue(next(xyz).startswith(s['name']+' | '))
            atoms = [next(xyz).split() for _ in range(count)]
            self.assertEqual([a[0] for a in atoms],s['atoms'])
            from agentdft.codes.gaussian16.inputs import final_input_rows
            parent = self.root/'runs'/s['evidence']['frequency']['attempt']/'output.log'
            self.assertEqual([[float(v) for v in a[1:]] for a in atoms],
                             [[round(float(v),6) for v in a[1:]] for a in final_input_rows(parent.read_bytes())])
        self.assertEqual(list(xyz),[])
        evidence = csv_rows('evidence.csv')
        self.assertEqual({r['job'] for r in evidence},JOBS)
        self.assertEqual(len({r['attempt'] for r in evidence}),20)
        for r in evidence:
            self.assertEqual(r['log_sha256'],hashlib.sha256((self.root/'runs'/r['attempt']/'output.log').read_bytes()).hexdigest())
            self.assertEqual(r['verdict'],read_json(self.root/r['gate'])['disposition'])
            self.assertIn('table: AGREE',r['review_answers'])
        methods,rest = (si/'supporting-information.md').read_text(encoding='utf8').split('## Computational methods\n\n')[1].split('\n\n## References\n\n')
        numbers = [int(n) for group in re.findall(r'\[([\d, ]+)\]',methods) for n in group.split(',')]
        self.assertEqual(numbers,list(range(1,11)))
        self.assertEqual(re.findall(r'^(\d+)\. ',rest,re.M),[str(n) for n in numbers])
        reference = read_json(self.root/'plan/si.json')['methods']
        expected = [reference['gaussian'].format(revision='C.01'),
                    reference['geometry'].format(functional='M06-2X [2]',basis='6-31G(d) [3, 4]',grid='ultrafine'),
                    *[reference[k] for k in ('tight','minimum','ts')],
                    reference['irc'].replace('[4]','[5, 6, 7]'),
                    reference['electronic'].format(sp_functional='M06-2X',sp_basis='6-311+G(d,p) [8, 9]'),
                    reference['thermal'].format(temperature=298.15,pressure=1),
                    reference['quasi'].format(reference_frequency=100).replace('[5]','[10]'),
                    reference['shapes'],reference['no_dispersion']]
        self.assertEqual(methods,' '.join(expected))
        images = results/'structures'
        self.assertEqual({p.stem for p in images.glob('*.svg')},{s['id'] for s in physical})
        for s in physical:
            svg = ElementTree.parse(images/(s['id']+'.svg'))
            self.assertEqual(len(svg.findall('.//{*}circle')),len(s['atoms']))
            if s['id']=='ts':
                dashed = svg.findall('.//{*}line[@stroke-dasharray]')
                self.assertEqual(len(dashed),4)  # Two depth-ordered halves for each reacting pair.
                for pair in [(1,6),(3,4)]:
                    coords = final_input_rows((self.root/'runs'/s['evidence']['frequency']['attempt']/'output.log').read_bytes())
                    d = dist(*(list(map(float,coords[i-1][1:])) for i in pair))
                    self.assertIn(f'{d:.2f} Å',[n.text for n in svg.findall('.//{*}text')])
                    self.assertIn(f'{d:.2f} Å',svg.find('{*}desc').text)
        log = (results/'decisions.md').read_text(encoding='utf8')
        for phrase in ('authorized another attempt','The repeated calculation finished','held for a decision',
                       '> Restart from the third optimization step with a smaller step.', 'agreed at all 3 checkpoints'):
            self.assertIn(phrase,log)
        self.assertEqual(log.count('— the reviewer agent'),3)
        files = [*si.iterdir(),*images.iterdir(),results/'decisions.md']
        first = {p:p.read_bytes() for p in files}
        with ctrl.ledger.transaction() as db:
            forbidden = [ctrl.site[k] for k in ('host','user','partition','remote_root')]+[r[0] for r in db.execute('SELECT scheduler_id FROM attempts')]
            for p,raw in first.items():
                self.assertEqual(raw,ctrl.ledger.verified(db,p))
                self.assertFalse(any(s.lower().encode() in raw.lower() for s in forbidden))
                self.assertNotRegex(raw,rb'(?i)/(?:home|tmp)/|[a-z]:\\')
        command('report','--si','--structures','--plain-decisions')
        self.assertEqual(first,{p:p.read_bytes() for p in files})
