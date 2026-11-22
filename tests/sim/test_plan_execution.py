import json
import shutil
from unittest.mock import patch

from agentdft.codes.gaussian16.inputs import route_for
from agentdft.controller import Controller
from agentdft.io import DATA, EXAMPLE, read_json
from agentdft.project import initialize
from agentdft.watch import tick
from tests.support import ProjectCase
from tests.unit import test_general_gates as fixtures


class PlanExecutionTests(ProjectCase):
    def plan(self):
        plan = read_json(EXAMPLE / 'plan.json')
        plan['pilot'] = 'offline'
        return plan

    def open_project(self, plan, logs, xyz=None):
        folder = self.root.parent
        path = folder / 'plan.json'
        path.write_text(json.dumps(plan), encoding='utf8')
        (folder / 'ethylene.xyz').write_bytes(xyz or (EXAMPLE / 'ethylene.xyz').read_bytes())
        for name, data in logs.items():
            (folder / (name + '.log')).write_bytes(data)
        initialize(self.root, plan_path=path, replay_dir=folder)
        return Controller(self.root)

    def test_preview_checkpoint_and_watcher_permission(self):
        plan = self.plan()
        sp = plan['jobs']['single_point']
        sp.update(watch_submit=True, reviewer_checkpoint=True)
        sp['input'] = dict(type='checkpoint')
        plan['jobs']['independent'] = dict(plan['jobs']['minimum'], on_pass=[])
        logs = {k: (EXAMPLE / (k + '.fixture')).read_bytes() for k in ('minimum', 'single_point')}
        ctrl = self.open_project(plan, logs)
        preview = ctrl.show_job('minimum')
        self.assertEqual(ctrl.budget()['reserved'], 0)
        attempt = ctrl.submit('minimum')['attempt']
        self.assertEqual(preview, ctrl.show_job('minimum'))
        for name in ('input.gjf', 'job.slurm'):
            self.assertEqual((self.root/'runs'/attempt/name).read_bytes(), preview[name].encode('ascii'))
        ctrl.transport.advance(20)
        self.assertEqual(tick(ctrl)['advanced'], [])
        self.assertEqual(ctrl.job_status()['jobs']['single_point'], 'waiting for reviewer checkpoint')
        ctrl.review_checkpoint('single_point', 'Parent evidence reviewed')
        next_deck = ctrl.show_job('single_point')
        self.assertIn('%oldchk=parent.chk', next_deck['input.gjf'])
        [submission] = tick(ctrl)['advanced']
        self.assertEqual(submission['attempt'], next_deck['attempt'])
        jobs = ctrl.transport.remote / 'jobs'
        self.assertEqual((jobs/submission['attempt']/'parent.chk').read_bytes(), (jobs/attempt/'output.chk').read_bytes())
        self.assertEqual(ctrl.job_status(ready_only=True)['ready'], ['independent'])

    def test_resource_decision_is_validated_before_it_is_recorded(self):
        plan = self.plan()
        job = plan['jobs']['minimum']
        job['resource_ceiling'] = dict(plan['resources'], limit_minutes=15)
        failed = (EXAMPLE/'minimum.fixture').read_bytes() + b'\nout of memory\n'
        ctrl = self.open_project(plan, {'minimum.1': failed, 'minimum.2': (EXAMPLE/'minimum.fixture').read_bytes()})
        attempt = ctrl.submit('minimum')['attempt']
        ctrl.transport.advance(20)
        self.assertEqual(ctrl.poll(attempt)['verdict'], 'RETRY')
        self.assertEqual(ctrl.job_status(ready_only=True)['ready'], [])
        for minutes in (16, 15):
            decision = dict(resources=dict(limit_minutes=minutes))
            if minutes == 16:
                with self.assertRaisesRegex(ValueError, 'ceiling'):
                    ctrl.decide(attempt, 'minimum', 'retry', 'Revised allocation', decision)
            else:
                ctrl.decide(attempt, 'minimum', 'retry', 'Revised allocation', decision)
        preview = ctrl.show_job('minimum')
        retry = ctrl.submit('minimum')['attempt']
        self.assertEqual(preview['attempt'], retry)
        self.assertEqual((self.root/'runs'/attempt/'input.gjf').read_bytes(),
                         (self.root/'runs'/retry/'input.gjf').read_bytes())
        self.assertEqual(ctrl.budget()['reserved'], 3600)
        ctrl.transport.advance(20)
        self.assertEqual(ctrl.poll(retry)['verdict'], 'PASS')

    def failed_search(self, *, kind='ts', max_attempts=3, cap=4, revision=1,
                      diagnostic='Wrong number of Negative eigenvalues: Desired= 1 Actual= 2'):
        plan = self.plan()
        plan.update(protocol_id='m062x-631gd-6311pgdp-gas-tight', protocol_revision=revision, cap_core_hours=cap)
        plan['species'][0].update(atoms=['C']*3, bonds=[])
        job = dict(kind=kind, species='s1', input=dict(type='file', file='ethylene.xyz'), max_attempts=max_attempts)
        plan['jobs'] = {'search': job}
        reference_root = DATA
        if revision == 0:
            reference_root = self.root.parent
            refs = reference_root/'references'
            shutil.copytree(DATA/'references', refs)
            protocol = refs/'protocols'/(plan['protocol_id'] + '.json')
            protocol.write_text(json.dumps(dict(read_json(protocol), revision=0)), encoding='utf8')
            table = read_json(refs/'recovery.json')
            del table['recipes']['ts_search']['after_hold']
            (refs/'recovery.json').write_text(json.dumps(dict(table, revision=0)), encoding='utf8')
        protocol = read_json(reference_root/'references/protocols'/(plan['protocol_id'] + '.json'))
        route = route_for(job, protocol, plan)
        raw = route + '\n-----\n' + fixtures.STATE
        for n in range(1, 4):
            raw += fixtures.frame(1+n/10) + fixtures.ENERGY + f'Step number {n} out of a maximum of 160\n'
        raw += diagnostic + '\nError termination\n'
        with patch('agentdft.project.DATA', reference_root):
            self.ctrl = self.open_project(plan, {'search':raw.encode()}, b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        return self.finish('search', ['job_fails'])

    def test_held_search_restarts_at_named_geometry_through_both_rungs(self):
        result = self.failed_search()
        choice = dict(recipe='ts_search', step=3)
        routes = read_json(self.root/'plan/recovery.json')['routes']
        for rung in ('ts_small', 'ts_noeigen', None):
            self.assertEqual((result['state'], result['verdict']), ('FAILED', 'HOLD'))
            attempt = result['attempt']
            checked = read_json(self.root/'gates'/(attempt+'.json'))
            self.assertEqual(checked['reasons'], ['scheduler_failed', 'wrong_eigenvalues'])
            self.assertEqual(self.ctrl.submit('search')['attempt'], attempt)
            if rung is None:
                with self.assertRaisesRegex(ValueError, 'exhausted'):
                    self.ctrl.decide(attempt, 'transition_state', 'retry', 'Named restart', choice)
                break
            if rung == 'ts_small':
                for invalid in [None, {}, dict(recipe='oscillating'), dict(recipe='ts_search'),
                                dict(recipe='ts_search', step=4)]:
                    with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                        self.ctrl.decide(attempt, 'transition_state', 'retry', 'Named restart', invalid)
            note = self.ctrl.decide(attempt, 'transition_state', 'retry', 'Named restart', choice)
            self.assertEqual(note['kind'], 'retry')
            result = self.finish('search', ['job_fails'])
            self.assertNotEqual(result['attempt'], attempt)
            deck = (self.root/'runs'/result['attempt']/'input.gjf').read_text()
            self.assertIn(routes[rung], deck)
            self.assertIn('\nC 1.3 0.0 0.0\n', deck)
        self.ctrl.decide(attempt, 'transition_state', 'close', 'Both routes exhausted')

    def test_held_search_limits_and_old_pins(self):
        for case, (options, gate, message) in enumerate([(dict(kind='min'), 'minimum', 'requires a transition state'),
                (dict(revision=0), 'transition_state', 'does not apply'),
                (dict(diagnostic=''), 'transition_state', 'does not apply'),
                (dict(max_attempts=1), 'transition_state', 'attempt limit'),
                (dict(cap=2/3), 'transition_state', 'full reservation')]):
            with self.subTest(options=options):
                self.root = self.root.parent/f'project-{case}'
                result = self.failed_search(**options)
                self.assertEqual(result['verdict'], 'HOLD')
                with self.assertRaisesRegex(ValueError, 'eligible recipe'):
                    self.ctrl.decide(result['attempt'], gate, 'retry', 'No recovery selected')
                with self.assertRaisesRegex(ValueError, message):
                    self.ctrl.decide(result['attempt'], gate, 'retry', 'Reviewed', dict(recipe='ts_search', step=3))
                self.ctrl.decide(result['attempt'], gate, 'close', 'Branch closed')

    def test_run_if_uses_qualified_reference_evidence(self):
        plan = self.plan()
        plan['jobs']['second'] = dict(plan['jobs']['minimum'], same_as='minimum', on_pass=[])
        sp = plan['jobs']['single_point']
        sp.update(parent='second', run_if=dict(job='second', key='same_as_reference', equals=False))
        log = (EXAMPLE / 'minimum.fixture').read_bytes()
        ctrl = self.open_project(plan, dict(minimum=log, second=log))
        for key in ('minimum', 'second'):
            attempt = ctrl.submit(key)['attempt']
            ctrl.transport.advance(20)
            self.assertEqual(ctrl.poll(attempt)['verdict'], 'PASS')
        self.assertTrue(read_json(self.root/'gates'/(attempt+'.json'))['measurements']['same_as_reference'])
        self.assertEqual(ctrl.job_status()['jobs']['single_point'], 'skipped')

    def test_two_irc_attempts_and_preauthorized_endpoint(self):
        plan = self.plan()
        plan.update(protocol_id='m062x-631gd-6311pgdp-gas-tight', temperature_k=300)
        plan['species'][0].update(atoms=['C']*3, bonds=[])
        roles = dict(reacting_pairs=[dict(pair=[1, 2], sense='forming')])
        plan['jobs'] = {
            'saddle': dict(kind='ts', species='s1', input=dict(type='file', file='ethylene.xyz'), roles=roles),
            'left': dict(kind='irc', species='s1', parent='saddle', input=dict(type='checkpoint', direction='Forward'), roles=roles),
            'right': dict(kind='irc', species='s1', parent='saddle', input=dict(type='checkpoint', direction='Reverse'), roles=roles),
            'end': dict(kind='min', species='s1', parent='left', input=dict(type='irc_end', side='product'), preauthorized_endpoint=True),
        }
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id'] + '.json'))
        route = route_for(plan['jobs']['saddle'], protocol, plan)
        ts = fixtures.GeneralGates().optimization(route=route, last_x=1.0)
        def direction(x):
            return (fixtures.frame() + fixtures.ENERGY + fixtures.frame(x)
                    + 'SCF Done: E(RHF) = -20.01 A.U.\nThis type of calculation cannot be archived.\n'
                    + fixtures.NORMAL).encode('ascii')
        logs = {'saddle': ts, 'left': direction(1.4), 'right.1': b'Error termination\n',
                'right.2': direction(0.6), 'end': ts}
        ctrl = self.open_project(plan, logs,
                                 b'3\nsynthetic\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        ts_id = ctrl.submit('saddle')['attempt']
        ctrl.transport.advance(20)
        self.assertEqual(ctrl.poll(ts_id)['verdict'], 'PASS')
        self.assertEqual(tick(ctrl)['advanced'], [])
        left, right = (ctrl.submit(key)['attempt'] for key in ('left','right'))
        ctrl.transport.advance(20)
        self.assertIn('qualification', ctrl.poll(left))
        self.assertEqual(ctrl.poll(right)['verdict'], 'RETRY')
        ctrl.decide(right, 'irc', 'retry', 'Rerun the missing direction')
        retry = ctrl.submit('right')['attempt']
        self.assertNotEqual(right, retry)
        ctrl.transport.advance(20)
        self.assertEqual(ctrl.poll(retry)['verdict'], 'PASS')
        self.assertEqual(ctrl.poll(left)['verdict'], 'PASS')
        preview = ctrl.show_job('end')
        self.assertIn('C 0.6 0.0 0.0', preview['input.gjf'])
        self.assertEqual([s['attempt'] for s in tick(ctrl)['advanced']], [preview['attempt']])
