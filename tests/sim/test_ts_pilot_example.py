"""The transition-state example must stay loadable: its plan, structures and energy lists."""
import hashlib
import json
import re
from math import dist

from agentdft.codes.gaussian16.inputs import job_roles, make_input, xyz_rows
from agentdft.controller import Controller
from agentdft.graph import GATES
from agentdft.io import DATA, read_json
from agentdft.project import initialize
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

    def test_structures_match_the_plan(self):
        species = {s['id']: s for s in self.plan['species']}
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

    def test_energy_lists_build_an_unresolved_table(self):
        from agentdft.energy.pathway import export
        export(self.ctrl)
        table = json.loads((self.root / 'results/energy-table.json').read_text(encoding='utf8'))
        named = {s['id']: s for s in table['states']}
        self.assertEqual(named['ts']['name'], 'chair TS')
        self.assertTrue(all(s['status'] == 'unresolved' and s['g'] is None for s in table['states']))
        self.assertTrue(all(row['delta_g'] is None for row in table['differences']))
        self.assertEqual(table['steps'][0]['status'], 'unresolved')
        self.assertIsNone(table['paths'][0]['highest_span'])
