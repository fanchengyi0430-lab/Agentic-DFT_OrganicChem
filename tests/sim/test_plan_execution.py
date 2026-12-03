import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

from agentdft.codes.gaussian16.inputs import route_for
from agentdft.controller import Controller
from agentdft.io import DATA, EXAMPLE, digest, read_json
from agentdft.project import initialize
from agentdft.review import build_packet
from agentdft.watch import acknowledge, tick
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

    def test_current_gate_changes_are_reported_without_recording(self):
        self.start()
        attempt = self.finish('minimum')['attempt']
        folder = self.root.parent/'checkout/references/gates'
        folder.mkdir(parents=True)
        (folder/'minimum.json').write_bytes(b'{"id":"minimum","revision":999}')
        with patch('agentdft.controller.DATA',folder.parent.parent):
            current = self.command('gate','check','--attempt',attempt,'--rules','current')
            self.assertFalse(current['same'])
            self.assertEqual((current['recorded']['disposition'],current['disposition']),('PASS','ERROR'))
            changed = next(c for c in current['differences'] if c['check']=='rule revision')
            self.assertIsNone(changed['recorded'])
            self.assertFalse(changed['computed']['ok'])
            self.assertTrue(self.command('gate','check','--attempt',attempt)['same'])

    def test_invalid_structure_sources_refused_at_init(self):
        folder = self.root.parent/'plan'
        folder.mkdir()
        (folder/'drawing.mol').touch()
        (folder/'directory.json').mkdir()
        (self.root.parent/'outside.json').touch()
        if os.name == 'nt':
            from _winapi import CreateJunction
            CreateJunction(str(self.root.parent), str(folder/'linked'))
        else:
            (folder/'linked').symlink_to(self.root.parent, target_is_directory=True)
        plan = self.plan()
        for names, error in [(['absent.xyz'], 'missing'), (['drawing.mol']*2, 'repeated'),
                             (['one/two/three/a.md'], 'invalid'), (['a.chk'], 'invalid'), (['../outside.json'], 'invalid'),
                             (['linked/outside.json'], 'inside the plan folder'), (['directory.json'], 'regular file'),
                             ([1], 'invalid'), ('drawing.mol', 'must be a list'), (['a.md']*65, 'at most 64')]:
            with self.subTest(names=names):
                path = folder/'plan.json'
                path.write_text(json.dumps(dict(plan, structure_sources=names)), encoding='utf8')
                with self.assertRaisesRegex(ValueError, error):
                    initialize(self.root, plan_path=path)
                self.assertFalse(self.root.exists())

    def test_plan_brief_without_checkpoints_reason_or_sources(self):
        self.start()
        folder = Path(self.command('review', 'packet', '--plan')['packet'])
        brief = (folder/'REVIEW.md').read_text(encoding='utf8')
        self.assertIn('The plan gives no reason for this choice.', brief)
        self.assertIn('\n\nNo job in this plan waits for a reviewer.\n\n', brief)
        self.assertNotIn('## What the user supplied', brief)

    def test_packet_publication_retries_only_permission_errors(self):
        self.start()
        original = Path.rename
        delays = []
        def fail_once(path,dest):
            if not delays:
                raise PermissionError('temporarily busy')
            return original(path,dest)
        with patch.object(Path,'rename',fail_once), patch('agentdft.review.time.sleep',delays.append):
            folder = Path(self.command('review','packet','--plan')['packet'])
            self.assertTrue((folder/'manifest.json').is_file())
        self.assertEqual(len(delays),1)
        for error in (PermissionError, FileExistsError):
            delays.clear()
            with patch.object(Path,'rename',side_effect=error) as rename, patch('agentdft.review.time.sleep',delays.append):
                with self.assertRaises(error):
                    build_packet(self.ctrl,'plan')
            self.assertEqual(rename.call_count,5 if error is PermissionError else 1)
            self.assertLessEqual(sum(delays),2)

    def test_mismatched_revision_and_absent_stability_route_refused(self):
        plan = self.plan()
        entry = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        plan['protocol_revision'] = entry['revision'] + 1
        with self.assertRaisesRegex(ValueError, 'protocol revision mismatch'):
            self.open_project(plan, {})
        plan['protocol_revision'] = entry['revision']
        plan['jobs']['test'] = dict(kind='stability', species='s1', parent='minimum', input=dict(type='checkpoint'))
        with self.assertRaisesRegex(ValueError, 'no stability route'):
            self.open_project(plan, {})

    def test_synthetic_open_shell_stability_and_pinned_spin(self):
        plan = self.plan()
        plan.update(protocol_id='m062x-631gd-6311pgdp-gas-tight', temperature_k=300)
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        plan['protocol_revision'] = protocol['revision']
        plan['species'][0].update(atoms=['C']*3, bonds=[[1,2],[1,3],[2,3]], multiplicity=2, charge=1)
        minimum = plan['jobs']['minimum']
        minimum['on_pass'] = ['stable']
        plan['jobs'] = dict(minimum=minimum, stable=dict(kind='stability', species='s1', parent='minimum',
                                                         input=dict(type='checkpoint')))
        xyz = b'3\nsynthetic\nC 0 0 0\nC 1 0 0\nC 0 1 0\n'
        with self.assertRaisesRegex(ValueError, 'closed-shell'):
            self.open_project(plan, {}, xyz)
        plan['protocol_id'] = 'synthetic-doublet'
        protocol.update(id=plan['protocol_id'], valid_classes=['open-shell test'])
        for key in ('opt_freq','single_point'):
            protocol[key]['electronic_state'] = 'doublet'
        refs = self.root.parent/'references'
        shutil.copytree(DATA/'references', refs)
        (refs/'protocols/synthetic-doublet.json').write_text(json.dumps(protocol))
        route = route_for(minimum, protocol, plan)
        log = fixtures.GeneralGates().optimization(route=route, value=120, last_x=1.0)
        spin = b'S**2 before annihilation   0.7612,   after   0.7501\n'
        log = log.replace(fixtures.STATE.encode(), b'Charge = 1 Multiplicity = 2\n')
        log = log.replace(fixtures.ENERGY.encode(), fixtures.ENERGY.encode()+spin)
        stable = (protocol['routes']['stability']+'\n-----\nCharge = 1 Multiplicity = 2\n'+fixtures.frame()+
                  fixtures.ENERGY+spin.decode()+'The wavefunction is stable under the perturbations considered.\n'+fixtures.NORMAL)
        with patch('agentdft.project.DATA', self.root.parent):
            xqc = read_json(refs/'recovery.json')['routes']['scf_xqc']
            failed = spin+b'Convergence failure\nError termination\n'
            logs = {'minimum':log, 'stable.1':failed,
                    'stable.2':stable.replace('SCF=(Tight,MaxCycle=256)', xqc).encode()}
            self.ctrl = self.open_project(plan, logs, xyz)
        self.assertEqual(self.finish('minimum')['verdict'], 'PASS')
        first = self.finish('stable')
        self.assertEqual(first['verdict'], 'RETRY')
        self.ctrl.decide(first['attempt'], 'stability', 'retry', 'Retry SCF at the same checkpoint.')
        preview = self.ctrl.show_job('stable')['input.gjf']
        from agentdft.transport.helper import validate_input
        self.assertTrue(validate_input(preview.encode(), 'stability', plan['resources']))
        self.assertIn(xqc, preview)
        attempt = self.ctrl.submit('stable')['attempt']
        self.ctrl.transport.advance(20)
        pin = self.root/'plan/rules/spin.json'
        original = pin.read_bytes()
        pin.write_bytes(original+b' ')
        with self.assertRaisesRegex(ValueError, 'fingerprint mismatch'):
            self.ctrl.poll(attempt)
        pin.write_bytes(original)
        self.assertEqual(self.ctrl.poll(attempt)['verdict'], 'PASS')
        gate = read_json(self.root/'gates'/(attempt+'.json'))
        self.assertNotIn('energy_hartree', gate['measurements'])
        self.assertTrue(next(c['ok'] for c in gate['checks'] if c['check'] == 'spin contamination'))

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
        ctrl.review_checkpoint('single_point', 'AGREE\nParent evidence reviewed')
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

    def scheduler_project(self, plan):
        logs = {key:(EXAMPLE/('single_point.fixture' if job['kind'] == 'sp' else 'minimum.fixture')).read_bytes()
                for key, job in plan['jobs'].items()}
        self.ctrl = self.open_project(plan, logs)
        return self.ctrl

    def pending_retry(self):
        ctrl = self.scheduler_project(self.plan())
        first = self.finish('minimum',['job_fails'])['attempt']
        decision = ctrl.decide(first,'minimum','retry','Repeat after a scheduler stop.',dict(recipe='resubmit'))
        return first,decision['decision']

    def test_close_supersedes_only_an_unsubmitted_retry(self):
        attempt, previous = self.pending_retry()
        self.lead('cluster','submit','--job','minimum')
        self.ctrl.decide(attempt,'minimum','close','The branch is complete.')
        with self.ctrl.ledger.reading() as db:
            decision = self.ctrl._lead(db,attempt,'minimum')
            self.assertEqual((decision['decision'],decision['supersedes']),('close',previous))
            self.assertEqual(db.execute("SELECT state FROM requests WHERE kind='submit'").fetchone()[0],'refused')
        self.assertEqual(self.ctrl.job_status()['jobs']['minimum'],'closed')

    def test_question_withdraws_pending_retry_until_a_new_decision(self):
        from agentdft.controller import questions
        attempt, previous = self.pending_retry()
        self.lead('cluster','submit','--job','minimum')
        with self.ctrl.ledger.reading() as db:
            queued = db.execute("SELECT * FROM requests WHERE kind='submit' AND state='pending'").fetchone()
        q = questions.chemistry(self.ctrl,['minimum'],'Reassess this attempt.',['resume\n1 core-hour'])['question']
        with self.ctrl.ledger.reading() as db:
            withdrawn = self.ctrl._lead(db,attempt,'minimum')
            self.assertEqual((withdrawn['decision'],withdrawn['supersedes']),('withdraw',previous))
        choice = next(line for line in questions.show(self.ctrl,q).splitlines() if line.startswith('I choose "resume"'))
        answer = self.root.parent/'answer.txt'
        answer.write_text(choice,encoding='utf8')
        questions.answer(self.ctrl,q,answer)
        self.assertEqual(self.ctrl.job_status()['jobs']['minimum'],'HOLD')
        self.ctrl.decide(attempt,'minimum','retry','Resume after the answer.',dict(recipe='resubmit'))
        self.assertEqual(self.ctrl.job_status()['jobs']['minimum'],'ready')
        self.assertEqual(self.ctrl.submit('minimum',request=queued),dict(deferred='request already settled'))

    def test_submitted_retry_remains_bound_after_question_or_close(self):
        from agentdft.controller import questions
        attempt, previous = self.pending_retry()
        retry = self.ctrl.submit('minimum')['attempt']
        with self.assertRaisesRegex(ValueError,'already recorded'):
            self.ctrl.decide(attempt,'minimum','close','Stop this branch.')
        questions.chemistry(self.ctrl,['minimum'],'Reassess the branch.',['resume\n1 core-hour'])
        with self.ctrl.ledger.reading() as db:
            self.assertEqual(self.ctrl._lead(db,attempt,'minimum')['id'],previous)
            self.assertIsNone(self.ctrl._lead(db,retry,'minimum'))

    def test_resubmit_repeats_the_deck_and_only_raises_wall_time(self):
        plan = self.plan()
        plan['jobs']['minimum']['resource_ceiling'] = dict(plan['resources'], limit_minutes=15)
        ctrl = self.scheduler_project(plan)
        choice = dict(recipe='resubmit')
        first = self.finish('minimum', ['job_fails'])['attempt']
        gate = read_json(self.root/'gates'/(first+'.json'))
        self.assertEqual((gate['disposition'], gate['reasons']), ('HOLD', ['scheduler_failed']))
        self.assertTrue(gate['checks'] and all(c['ok'] for c in gate['checks']))
        for extra in [dict(step=1), dict(source_attempt=first), dict(other=True), dict(resources={}),
                      *(dict(resources=r) for r in [dict(cores=2), dict(limit_minutes=15, cores=4),
                                                     dict(limit_minutes=9), dict(limit_minutes=16)])]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                ctrl.decide(first, 'minimum', 'retry', 'Repeat held input', dict(choice, **extra))
        ctrl.decide(first, 'minimum', 'retry', 'Repeat held input', choice)
        receipt = (self.root/'runs'/first/'accounting.json').read_bytes()
        with ctrl.ledger.transaction() as db:
            evidence = json.loads(ctrl._lead(db, first, 'minimum')['evidence'])
            self.assertIn(digest(receipt), evidence)
            self.assertEqual(json.loads(receipt)['core_seconds'], ctrl._attempts(db, 'minimum')[0]['spent'])
        with patch('agentdft.transport.simulated.DURATION', 600):
            second = ctrl.submit('minimum', ['job_fails'])['attempt']
        ctrl.transport.advance(600)
        self.assertEqual(ctrl.poll(second)['verdict'], 'HOLD')
        with self.assertRaisesRegex(ValueError, 'ran to its time limit.*raise limit_minutes'):
            ctrl.decide(second, 'minimum', 'retry', 'Repeat held input', choice)
        ctrl.decide(second, 'minimum', 'retry', 'Allow more time', dict(choice, resources=dict(limit_minutes=15)))
        third = ctrl.submit('minimum')['attempt']
        folder = self.root/'runs'
        decks = [(folder/attempt/'input.gjf').read_bytes() for attempt in (first, second, third)]
        self.assertEqual(decks, [decks[0]]*3)
        scripts = [(folder/attempt/'job.slurm').read_bytes() for attempt in (first, second, third)]
        self.assertEqual(scripts[0], scripts[1])
        self.assertIn(b'#SBATCH --time=15\n', scripts[2])
        self.assertEqual(scripts[0].replace(b'#SBATCH --time=10\n', b'#SBATCH --time=15\n'), scripts[2])

    def test_resubmit_refusals_leave_the_hold_open(self):
        for case, message in [('old pin', 'pinned recipe'), ('science', 'scheduler-only'),
                              ('attempts', 'attempt limit'), ('cap', 'full reservation'), ('accounting', 'settled')]:
            with self.subTest(case=case):
                self.root = self.root.parent/case
                plan = self.plan()
                source = DATA
                if case == 'old pin':
                    source = self.root.parent
                    shutil.copytree(DATA/'references', source/'references')
                    path = source/'references/recovery.json'
                    table = read_json(path)
                    del table['recipes']['resubmit']
                    path.write_text(json.dumps(dict(table, revision=1)), encoding='utf8')
                elif case == 'science':
                    plan['species'][0]['bonds'].pop()
                elif case == 'attempts':
                    plan['jobs']['minimum']['max_attempts'] = 1
                elif case == 'cap':
                    plan['cap_core_hours'] = 2/3
                with patch('agentdft.project.DATA', source):
                    ctrl = self.scheduler_project(plan)
                faults = ['job_fails', 'missing_accounting'] if case == 'accounting' else ['job_fails']
                attempt = self.finish('minimum', faults)['attempt']
                gate = read_json(self.root/'gates'/(attempt+'.json'))
                self.assertEqual((gate['disposition'], gate['reasons']), ('HOLD', ['scheduler_failed']))
                if case == 'science':
                    self.assertTrue(any(not c['ok'] for c in gate['checks']))
                if case == 'cap':
                    ctrl.decide(attempt,'minimum','retry','Repeat after scheduler stop',dict(recipe='resubmit'))
                    with self.assertRaisesRegex(ValueError,'waiting for your answer'):
                        ctrl.submit('minimum')
                    continue
                with self.assertRaisesRegex(ValueError, message):
                    ctrl.decide(attempt, 'minimum', 'retry', 'Repeat after scheduler stop', dict(recipe='resubmit'))
                self.assertEqual(ctrl.job_status()['jobs']['minimum'], 'HOLD')

    def test_resubmit_rechecks_parent_checkpoint_and_reservation(self):
        plan = self.plan()
        plan['jobs']['single_point']['input'] = dict(type='checkpoint')
        plan['jobs']['other'] = dict(plan['jobs']['minimum'], on_pass=[])
        plan['jobs']['competing'] = dict(plan['jobs']['minimum'], on_pass=[])
        plan['jobs']['competing'].update(resources=dict(plan['resources'],limit_minutes=1),
                                       resource_ceiling=dict(plan['resources'],limit_minutes=30))
        plan['cap_core_hours'] = 2.1
        ctrl = self.scheduler_project(plan)
        competing = self.finish('competing',['job_fails'])['attempt']
        parent = self.finish('minimum')['attempt']
        other = self.finish('other')['attempt']
        attempt = ctrl.submit('single_point')['attempt']
        self.assertEqual(ctrl.cancel(attempt, 'External stop')['verdict'], 'HOLD')
        def decide():
            ctrl.decide(attempt, 'single_point', 'retry', 'Repeat after scheduler stop', dict(recipe='resubmit'))
        verdict = ctrl._verdict
        def changed_fingerprint(db, attempt_id, gate):
            checked, fingerprint = verdict(db, attempt_id, gate)
            return checked, 'different verdict' if attempt_id == parent else fingerprint
        def check_changes(operation):
            for override in [patch.object(ctrl, '_qualified_parent', return_value=other),
                             patch.object(ctrl, '_verdict', side_effect=changed_fingerprint),
                             patch.object(ctrl.transport, 'checkpoint_hash', return_value='different checkpoint')]:
                with override, self.assertRaisesRegex(ValueError, 'qualified parent changed; a new input is needed'):
                    operation()
        check_changes(decide)
        decide()
        check_changes(lambda: ctrl.submit('single_point'))
        ctrl.decide(competing,'minimum','retry','Allow a longer scheduler reservation',
                    dict(recipe='resubmit',resources=dict(limit_minutes=30)))
        ctrl.submit('competing')
        with self.assertRaisesRegex(ValueError, 'waiting for running calculations to settle'):
            ctrl.submit('single_point')
        with ctrl.ledger.transaction() as db:
            child, = ctrl._attempts(db, 'single_point')
            self.assertEqual(child['parent'], parent)

    def failed_search(self, *, kind='ts', max_attempts=3, cap=4, revision=None,
                      diagnostic='Wrong number of Negative eigenvalues: Desired= 1 Actual= 2'):
        plan = self.plan()
        plan.update(protocol_id='m062x-631gd-6311pgdp-gas-tight', cap_core_hours=cap)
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
        plan['protocol_revision'] = protocol['revision']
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
            self.assertEqual(checked['revision'], read_json(self.root/'plan/rules/transition_state.json')['revision'])
            self.assertEqual(self.ctrl.submit('search')['attempt'], attempt)
            if rung is None:
                with self.assertRaisesRegex(ValueError, 'exhausted'):
                    self.ctrl.decide(attempt, 'transition_state', 'retry', 'Named restart', choice)
                break
            if rung == 'ts_small':
                for invalid in [None, {}, dict(recipe='resubmit'), dict(recipe='oscillating'), dict(recipe='ts_search'),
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
                if 'cap' in options:
                    self.ctrl.decide(result['attempt'],gate,'retry','Reviewed',dict(recipe='ts_search',step=3))
                    with self.assertRaisesRegex(ValueError,'waiting for your answer'):
                        self.ctrl.submit('search')
                    continue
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
        plan['species'][0].update(atoms=['C']*3, bonds=[[1,2], [1,3], [2,3]])
        roles = dict(reacting_pairs=[dict(pair=[1, 2], sense='forming')])
        plan['jobs'] = {
            'saddle': dict(kind='ts', species='s1', input=dict(type='file', file='ethylene.xyz'), roles=roles),
            'left': dict(kind='irc', species='s1', parent='saddle', input=dict(type='checkpoint', direction='Forward'), roles=roles),
            'right': dict(kind='irc', species='s1', parent='saddle', input=dict(type='checkpoint', direction='Reverse'), roles=roles),
            'end': dict(kind='min', species='s1', parent='left', input=dict(type='irc_end', side='product'), preauthorized_endpoint=True),
        }
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id'] + '.json'))
        plan['protocol_revision'] = protocol['revision']
        route = route_for(plan['jobs']['saddle'], protocol, plan)
        ts = fixtures.GeneralGates().optimization(route=route, last_x=1.0)
        def direction(x):
            return (fixtures.frame() + fixtures.ENERGY + fixtures.frame(x)
                    + 'SCF Done: E(RHF) = -20.01 A.U.\nThis type of calculation cannot be archived.\n'
                    + fixtures.NORMAL).encode('ascii')
        end = fixtures.GeneralGates().optimization(route=route_for(plan['jobs']['end'], protocol, plan),
                                                  value=120, last_x=1.0)
        logs = {'saddle': ts, 'left': direction(1.4), 'right.1': b'Error termination\n',
                'right.2': direction(0.6), 'end': end}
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
        packet = read_json(self.root/tick(ctrl,inbox=True)['packet'])
        acknowledge(ctrl,packet['event_ids'],packet['claim_token'],'Read both directions.')
        for count in (1,2,3):
            stopped = tick(ctrl)
            self.assertEqual(stopped['stopped'],count)
        idle, = stopped['events']
        self.assertEqual(idle['ready'],['right'])
        self.assertEqual(idle['waiting'],{'left':'waiting for the other IRC direction','end':'parent not qualified'})
        retry = ctrl.submit('right')['attempt']
        self.assertNotEqual(right, retry)
        ctrl.transport.advance(20)
        observe = ctrl.transport.status
        def peer_conflict(identity):
            if identity['attempt']==left:
                raise ValueError('scheduler identity conflict: owner')
            return observe(identity)
        with patch.object(ctrl.transport,'status',side_effect=peer_conflict):
            blocked = tick(ctrl)
        self.assertFalse(blocked['advanced'])
        self.assertEqual(blocked['observations'][-1]['qualification'],'waiting for the other IRC direction')
        with ctrl.ledger.reading() as db:
            self.assertFalse(db.execute('SELECT 1 FROM verdict_refs WHERE attempt IN (?,?)',(left,retry)).fetchone())
        self.assertEqual(ctrl.poll(retry)['verdict'], 'PASS')
        jobs = ctrl.job_status()['jobs']
        self.assertEqual((jobs['left'], jobs['right'], jobs['end']), ('passed', 'passed', 'ready'))
        with ctrl.ledger.transaction() as db:
            before = list(db.iterdump())
        for attempt in (left, retry):
            self.assertEqual(ctrl.poll(attempt)['verdict'], 'PASS')
            with ctrl.ledger.transaction() as db:
                for query in ('SELECT COUNT(*) FROM verdict_refs WHERE attempt=?',
                              "SELECT COUNT(*) FROM decisions WHERE question='Qualify irc' AND scope=?",
                              'SELECT COUNT(*) FROM events WHERE attempt=?'):
                    self.assertEqual(db.execute(query, (attempt,)).fetchone()[0], 1)
        with ctrl.ledger.transaction() as db:
            self.assertEqual(list(db.iterdump()), before)
        preview = ctrl.show_job('end')
        self.assertIn('C 0.6 0.0 0.0', preview['input.gjf'])
        self.assertEqual([s['attempt'] for s in tick(ctrl)['advanced']], [preview['attempt']])
        ctrl.transport.advance(20)
        endpoint = preview['attempt']
        with patch.object(ctrl, '_qualified_parent', return_value='replacement') as latest:
            with self.assertRaisesRegex(ValueError, 'qualified parent changed'):
                ctrl.poll(endpoint)
            self.assertEqual(latest.call_args.args[1], 'right')
        self.assertEqual(ctrl.poll(endpoint)['verdict'], 'PASS')
        measurements = read_json(self.root/'gates'/(endpoint+'.json'))['measurements']
        line = direction(0.6).splitlines().index(b'Input orientation:', 1) + 1
        self.assertEqual(measurements['geometry_source'], dict(attempt=retry, job='right', side='product', frame_line=line))
        self.assertEqual(measurements['parent_attempt'], retry)
        with ctrl.ledger.transaction() as db:
            parent = db.execute('SELECT parent,parent_hash FROM attempts WHERE id=?', (endpoint,)).fetchone()
            self.assertEqual(tuple(parent), (retry, digest((self.root/'gates'/(retry+'.json')).read_bytes())))
