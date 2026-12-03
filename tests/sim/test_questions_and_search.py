"""Branch-local user questions, settlement projections and the planned search ladder."""
from contextlib import closing, redirect_stdout
from io import StringIO
import itertools
import json
import shutil
import sqlite3
from unittest.mock import patch
from uuid import UUID

from agentdft import cli
from agentdft.controller import Controller
from agentdft.controller.questions import CLOSE
from agentdft.graph import compile_graph
from agentdft.io import EXAMPLE, digest, read_json
from agentdft.watch import acknowledge, tick
from tests.sim import test_plan_execution as replay
from tests.sim.test_pathway import PathwayCase


class QuestionsAndSearch(PathwayCase):
    def project(self, *, cap=10, rungs=None, energy=True, checkpoints=()):
        plan, logs = self.pathway_inputs(checkpoints=checkpoints)
        plan['steps'] = plan['steps'][:1]
        plan['energy']['paths'] = plan['energy']['paths'][:1]
        if not energy:
            del plan['energy']
        plan.update(cap_core_hours=cap)
        plan['resources']['limit_minutes'] = 15
        plan['jobs']['s'].update(step='primary',resources=dict(plan['resources'],limit_minutes=30))
        for k in ('b','bsp'):
            plan['jobs'][k]['resources'] = dict(plan['resources'],cores=2)
        if rungs:
            plan['steps'][0]['rungs'] = [dict(name=name,attempt_limit=n,core_seconds=seconds)
                                         for name,n,seconds in rungs]
            plan['jobs']['s']['rung'] = len(rungs)
            plan['jobs']['first'] = dict(plan['jobs']['s'],rung=1)
            logs['first'] = logs['s']
            for key, direction in [('forward','Forward'),('reverse','Reverse')]:
                plan['jobs'][key] = dict(kind='irc',species='s1',parent='s',step='primary',
                                         input=dict(type='checkpoint',direction=direction))
            plan['jobs']['end'] = dict(kind='min',species='s1',parent='reverse',input=dict(type='irc_end',side='product'))
        with patch('agentdft.ledger.uuid4',side_effect=[UUID(int=1),UUID(int=2)]):
            self.ctrl = replay.PlanExecutionTests.open_project(self,plan,logs,b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        return self.ctrl

    def file(self, name, text):
        path = self.root.parent/name
        path.write_bytes(text.encode())
        return path

    def show(self, number):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(['escalation','show','--project',str(self.root),'--id',str(number)]),0)
        return out.getvalue().rstrip('\n')

    def call(self, *args):
        return cli.dispatch(cli.parser().parse_args([*map(str,args),'--project',str(self.root)]))

    def answer(self, number, line):
        return self.call('escalation','answer','--id',number,'--user-confirmation-file',self.file('answer.txt',line+'\n'))

    def assess(self, reason):
        return self.call('job','assess','--step','primary','--reason-file',self.file('assessment.txt',reason))

    def report(self):
        self.command('report')
        return (self.root/'results/report.md').read_text(encoding='utf8')

    def projection(self):
        c = self.project(cap=3)
        self.assertFalse(c.job_status().get('questions'))
        self.finish('a')
        q, = c.job_status()['questions']
        expected = (f"Question {q['id']} (cap, open)\nAt full reservations the remaining calculations need 5 core-hours "
                    "and 2.98 of the approved 3 remain. The calculations up to asp still fit.\n"
                    "Affected jobs: s, ssp\n\nraise the cap to at least 6 core-hours\n"
                    "3 core-hours for the stopped branch at full reservations\n"
                    f"I raise the cap to 6 core-hours for project {c.project} plan {digest((self.root/'plan/plan.json').read_bytes())}\n\n"
                    f'{CLOSE}\n0 additional core-hours\nI choose "{CLOSE}" for question {q["id"]} of project {c.project}')
        self.assertEqual(self.show(q['id']),expected)
        return c,q

    def test_projected_cap_wakes_once_and_only_the_user_can_raise_it(self):
        c,q = self.projection()
        n = q['id']
        wait = f'waiting for your answer to question {n}'
        self.assertEqual(self.command('next')['waiting'],dict(s=wait,ssp=wait))
        with self.assertRaisesRegex(ValueError,wait):
            c.submit('s')
        self.assertEqual(c.submit('b')['state'],'RUNNING')
        with patch('agentdft.watch.subprocess.run') as wake:
            wake.return_value.returncode = 0
            result = tick(c,wake=[str(self.root/'fake.exe'),'{packet}'])
            packet = read_json(self.root/result['packet'])
            self.assertEqual(packet['question_events'],[dict(event_id=n,question=n,kind='cap')])
            acknowledge(c,packet['event_ids'],packet['claim_token'],'Other jobs can continue.')
            self.assertNotIn('packet',tick(c,wake=[str(self.root/'fake.exe'),'{packet}']))
            wake.assert_called_once()
        line = next(s for s in self.show(n).splitlines() if s.startswith('I raise'))
        for invalid in (line.replace('to 6','to 5'),line.replace(c.project,'wrong'),line+'\nextra',line+' '):
            with self.assertRaises(ValueError):
                self.answer(n,invalid)
        with self.assertRaisesRegex(ValueError,'unattended'):
            self.lead('escalation','answer','--id',n,'--user-confirmation-file',self.file('raise.txt',line))
        self.answer(n,line.replace('to 6','to 7'))
        inbox = self.command('resume')
        answered, = read_json(c.root/inbox['packet'])['answer_events']
        self.assertEqual((answered['question'],answered['answer']),(n,line.replace('to 6','to 7')))
        self.assertIn('Request again what was refused',answered['message'])
        self.assertEqual(c.budget()['cap'],7*3600)
        self.assertIn('s',self.command('next')['ready'])
        q, = c.job_status()['questions']
        self.assertEqual((q['state'],q['actor']),('answered','user'))
        self.assertEqual(read_json(c.root/'plan/plan.json')['cap_core_hours'],3)

    def test_cap_close_marks_step_and_breaks_diagram(self):
        c,q = self.projection()
        self.answer(q['id'],self.show(q['id']).splitlines()[-1])
        status = c.job_status()
        self.assertEqual(status['jobs']['s'],'closed')
        self.assertEqual(status['closed']['ssp'],f"closed by the user's answer to question {q['id']}")
        self.assertIn('step primary is unresolved: record an assessment with dft job assess',status['unresolved'])
        self.assertIn('No assessment has been recorded yet.',self.report())
        with self.assertRaisesRegex(ValueError,'LEAN: CONTINUE or LEAN: STOP'):
            self.assess('Investigate the other conformer.')
        self.assess('LEAN: CONTINUE\nInvestigate the other conformer.')
        report = self.report()
        self.assertIn('No transition state was established for this step, so no barrier is reported.', report.splitlines())
        self.assertIn("The lead agent's assessment: further search looks worthwhile.",report)
        self.assertNotIn('Part of this work is waiting',report)
        self.command('diagram')
        self.assertIn('barrier unresolved',(c.root/'results/energy-diagram.svg').read_text(encoding='utf8'))
        table = read_json(c.root/'results/energy-table.json')
        self.assertIsNone(table['steps'][0]['barrier'])
        self.assertIsNone(table['paths'][0]['highest_span'])

    def test_closed_step_with_verified_saddle_names_missing_states(self):
        self.project(cap=30, rungs=[('saddle search', 2, 14400)])
        for key in ('s', 'ssp'):
            self.assertEqual(self.finish(key)['verdict'], 'PASS')
        open_step = self.report()
        self.assertNotIn('The transition state is verified.', open_step)
        self.assertNotIn('No transition state was established', open_step)
        question = self.call('escalation','open','--kind','chemistry','--job','reverse',
                             '--found-file',self.file('found.txt','The endpoint needs review.'),
                             '--choice-file',self.file('choice.txt','inspect the endpoint\n1 core-hour'))['question']
        self.answer(question,self.show(question).splitlines()[-1])
        report = self.report()
        self.assertIn('The transition state is verified. The state table lacks a qualified energy for '
                      '“Reactant chair” and “Product minimum”. No barrier is reported because the step is not connected.',
                      report.splitlines())
        self.assertNotIn('No transition state was established', report)

    def test_direct_cap_groups_jobs_and_retains_question_on_refusal(self):
        c = self.project(cap=0.5)
        with self.assertRaisesRegex(ValueError,'waiting for your answer'):
            c.submit('s')
        q, = c.job_status()['questions']
        self.assertEqual(q['roots'],['a','s'])
        self.assertEqual(q['jobs'],['a','asp','s','ssp'])
        self.assertEqual(q['found'],'The next calculation (a) needs up to 1 core-hours and 0.5 of the approved 0.5 remain.')
        self.assertEqual(q['minimum'],5)
        self.assertEqual(c.submit('b')['state'],'RUNNING')
        with self.assertRaisesRegex(ValueError,'stated minimum'):
            self.answer(q['id'],f"I raise the cap to 5 core-hours for project {c.project} plan "
                        + digest((c.root/'plan/plan.json').read_bytes()))
        updated, = c.job_status()['questions']
        self.assertEqual((updated['id'],updated['minimum']),(q['id'],6))

    def cap_jobs(self, cap, **minutes):
        plan = dict(read_json(EXAMPLE/'plan.json'), pilot='offline', cap_core_hours=cap)
        template = dict(plan['jobs']['minimum'],on_pass=[])
        plan['jobs'] = {k:dict(template,resources=dict(plan['resources'],limit_minutes=m)) for k,m in minutes.items()}
        logs = {k:(EXAMPLE/'minimum.fixture').read_bytes() for k in minutes}
        self.ctrl = replay.PlanExecutionTests.open_project(self,plan,logs)
        return self.ctrl

    def test_pending_reservation_releases_without_a_cap_question(self):
        c = self.cap_jobs(1,first=10,second=10)
        self.lead('cluster','submit','--job','first')
        self.lead('cluster','submit','--job','second')
        first, = tick(c)['advanced']
        wait = 'waiting for running calculations to settle'
        self.assertEqual(self.command('next')['waiting'],{'second':wait})
        self.assertEqual(self.command('status')['jobs']['second'],wait)
        with self.assertRaisesRegex(ValueError,wait):
            c.submit('second')
        self.assertFalse(tick(c)['events'])  # The second request stays pending.
        c.transport.advance(18)
        c.poll(first['attempt'])
        self.assertIn('second',self.command('next')['ready'])
        second, = tick(c)['advanced']
        self.assertEqual(second['state'],'RUNNING')
        self.assertNotIn('questions',c.job_status())

    def test_cap_question_opens_with_a_reservation_when_release_cannot_help(self):
        c = self.cap_jobs(1,first=5,second=16)
        # Hold the expensive job until the first is actually running.
        from agentdft.controller import questions
        n = questions.chemistry(c,['second'],'Check the supplied geometry.',['continue\n1 core-hour'])['question']
        c.submit('first')
        self.answer(n,next(line for line in self.show(n).splitlines() if line.startswith('I choose "continue"')))
        q, = [q for q in c.job_status()['questions'] if q['kind']=='cap']
        self.assertEqual(q['roots'],['second'])
        self.assertEqual(c.budget()['reserved'],1200)

    def test_projected_cap_accounts_for_possible_release(self):
        c = self.cap_jobs(1.5,running=10,settling=1,early=10,late=10)
        running = c.submit('running')['attempt']
        self.finish('settling')
        self.assertEqual(c.budget()['reserved'],2400)
        self.assertNotIn('questions',c.job_status())
        self.assertIn('early',self.command('next')['ready'])
        self.assertEqual(self.command('next')['waiting']['late'],'waiting for running calculations to settle')
        c.poll(running)
        self.assertNotIn('waiting',self.command('next'))
        self.assertNotIn('questions',c.job_status())

    def test_projection_only_questions_jobs_that_still_exceed_the_released_budget(self):
        c = self.cap_jobs(1.5,running=10,settling=1,early=10,late=10,last=10)
        c.submit('running')
        self.finish('settling')
        status = c.job_status()
        q, = status['questions']
        self.assertEqual(q['roots'],['last'])
        self.assertTrue(q['found'].endswith('The calculations up to early still fit.'))
        self.assertEqual(status['jobs']['early'],'ready')
        self.assertEqual(status['jobs']['late'],'waiting for running calculations to settle')
        self.assertEqual(status['jobs']['last'],f"waiting for your answer to question {q['id']}")
        self.assertEqual((q['kind'],c.budget()['reserved']),('cap',2400))

    def test_cap_raise_preserves_live_plan_approval(self):
        from agentdft.project import initialize
        from tests.live.test_helper import site_policy
        site = dict(site_policy(self.root.parent/'remote'),host='offline.invalid',port=22,
                    host_key='unused',fingerprint='offline',pilot_status='passed')
        plan = dict(read_json(EXAMPLE/'plan.json'),pilot='offline',cap_core_hours=0.5)
        config = self.file('plan.json',json.dumps(plan))
        (config.parent/'ethylene.xyz').write_bytes((EXAMPLE/'ethylene.xyz').read_bytes())
        with patch('agentdft.project.named',return_value=site), patch('agentdft.controller.named',return_value=site):
            init = initialize(self.root,site_name=site['id'],plan_path=config)
            c = Controller(self.root)
            self.assertNotIn('questions',c.job_status())
            original = init['required_confirmation']
            self.command('plan','approve','--cap-core-hours',0.5,'--user-confirmation-file',self.file('consent.txt',original))
            q, = c.job_status()['questions']
            line = next(s for s in self.show(q['id']).splitlines() if s.startswith('I raise'))
            self.answer(q['id'],line)
            self.assertEqual(c.budget()['cap'],2*3600)
            with c.ledger.transaction() as db:
                self.assertEqual(c.ledger.verified(db,c.root/'plan/approval.txt'),original.encode())
                decisions = list(db.execute("SELECT decision,reason FROM decisions WHERE actor='user' ORDER BY rowid"))
                self.assertEqual([tuple(d) for d in decisions],[('approve','0.5 core-hours'),('raise cap',line)])

    def test_chemistry_choices_and_report(self):
        c = self.project()
        text = 'The proposed saddle changes the supplied connectivity.'
        args = ['escalation','open','--kind','chemistry','--found-file',self.file('found.txt',text)]
        choices = ['--choice-file',self.file('one.txt','try another conformer\n2 core-hours'),
                   '--choice-file',self.file('two.txt','use the proposed structure\n1 core-hour')]
        for invalid in [[],['--job','absent'],['--job','s','--choice-file',self.file('empty.txt',' ')]]:
            with self.assertRaises(ValueError):
                self.call(*args,*invalid,*choices)
        with self.assertRaisesRegex(ValueError, 'Each choice must be something the lead can carry out'):
            self.call(*args,'--job','s')
        with self.assertRaisesRegex(ValueError,'cannot be waived'):
            self.call(*args,'--job','s','--choice-file',self.file('waive.txt','waive the failed gate\n0 core-hours'))
        n = self.call(*args,'--job','s',*choices)['question']
        lines = [f'Question {n} (chemistry, open)',text,'Affected jobs: s, ssp']
        for name,cost in [('try another conformer','2 core-hours'),('use the proposed structure','1 core-hour'),
                          (CLOSE,'0 additional core-hours')]:
            lines.extend(['',name,cost,f'I choose "{name}" for question {n} of project {c.project}'])
        self.assertEqual(self.show(n),'\n'.join(lines))
        self.assertEqual(set(self.command('next')['ready']),{'a','b'})
        report = self.report()
        self.assertIn('Part of this work is waiting for your answer: see "Questions that stopped part of the work".',report)
        self.assertIn('not answered yet',report)
        for invalid in (lines[-1].replace(CLOSE,'skip gate'),lines[-1].replace('question 1','question 9')):
            with self.assertRaisesRegex(ValueError,'confirmation'):
                self.answer(n,invalid)
        self.answer(n,lines[6])
        self.assertIn('s',self.command('next')['ready'])
        self.assertIn('Answered by user on',self.report())

    def move(self, n, because):
        return self.call('search','advance','--step','primary','--rung',n,'--because',because,
                         '--reason-file',self.file('reason.txt','The planned search is complete.'))

    def test_rung_order_reservations_and_exhaustion(self):
        c = self.project(cap=20,rungs=[('guided guess',1,14400),('alternative',3,7200)])
        self.assess('A note while the search is running.')
        self.assertEqual(c.job_status()['jobs']['s'],'waiting for rung 1')
        with self.assertRaisesRegex(ValueError,'allowance remains'):
            self.move(1,'exhausted')
        first = self.finish('first',['job_fails'])['attempt']
        c.decide(first,'transition_state','retry','Repeat after scheduler stop',dict(recipe='resubmit'))
        with self.assertRaisesRegex(ValueError,'rung allowance used'):
            c.submit('first')
        self.assertEqual(c.job_status()['jobs']['first'],'rung allowance used')
        self.move(1,'exhausted')
        with self.assertRaisesRegex(ValueError,'no longer open'):
            self.move(1,'not-applicable')
        attempt = c.submit('s',['job_fails'])['attempt']
        self.assertEqual(c.job_status()['rungs']['primary'][1]['reserved'],7200)
        c.transport.advance(18)
        c.poll(attempt)
        c.decide(attempt,'transition_state','retry','Repeat after scheduler stop',dict(recipe='resubmit'))
        with self.assertRaisesRegex(ValueError,'rung allowance used'):
            c.submit('s')
        self.move(2,'exhausted')
        self.assertEqual([c.job_status()['jobs'][j] for j in ('ssp','forward','reverse','end')],['closed']*4)
        self.assertNotIn('questions',c.job_status())
        report = self.report()
        for line in ('| 1. guided guess | 1 of 1 | 0.02 of 4 | left | The planned search is complete. |',
                     '| 2. alternative | 1 of 3 | 0.02 of 2 | left | The planned search is complete. |',
                     'No transition state was established for this step, so no barrier is reported.',
                     'No assessment has been recorded yet.'):
            self.assertIn(line,report)
        self.assertIn('Lead note (recorded while the search was still going)',report)
        self.assertNotIn('recorded before the step was connected',report)
        for invalid in (' LEAN: STOP','LEAN: CONTINUE ','\nLEAN: STOP','Lean: STOP'):
            with self.assertRaisesRegex(ValueError,'first line'):
                self.assess(invalid)
        self.assess('LEAN: STOP\nBoth attempts failed.')
        self.assertIn("The lead agent's assessment: further search does not look worthwhile.",self.report())

    def guess_project(self, second=False):
        from agentdft.project import initialize
        example = EXAMPLE.parent/'ts-pilot'
        if second:
            example = shutil.copytree(example,self.root.parent/'example')
            plan = read_json(example/'plan.json')
            plan['jobs']['other_guess'] = dict(plan['jobs']['guess'],on_pass=[])
            (example/'plan.json').write_text(json.dumps(plan),encoding='utf8')
            shutil.copyfile(example/'replay/guess.1.log',example/'replay/other_guess.1.log')
        initialize(self.root,example/'rehearsal-site.toml',plan_path=example/'plan.json',replay_dir=example/'replay')
        self.ctrl = Controller(self.root)
        return self.ctrl

    def test_completed_guess_rung_can_only_be_left_implicitly(self):
        c = self.guess_project()
        self.assertEqual(self.finish('guess')['verdict'],'PASS')
        reason = self.file('reason.txt','No further search is planned.')
        with self.assertRaisesRegex(ValueError,'this search rung is no longer open'):
            self.call('search','advance','--step','claisen','--rung',1,'--because','exhausted','--reason-file',reason)
        self.call('search','advance','--step','claisen','--rung',2,'--because','no-reason-to-continue','--reason-file',reason)
        self.assertEqual([r['state'] for r in c.job_status()['rungs']['claisen']],['completed','left'])

    def test_mixed_guess_verdicts_leave_the_decision_to_the_lead(self):
        c = self.guess_project(second=True)
        self.assertEqual(self.finish('guess')['verdict'],'PASS')
        self.assertEqual(c.job_status()['jobs']['ts'],'waiting for rung 1')
        self.assertNotEqual(self.finish('other_guess',['job_fails'])['verdict'],'PASS')
        self.assertEqual(c.job_status()['jobs']['ts'],'waiting for rung 1')
        rung = c.job_status()['rungs']['claisen'][0]
        self.assertEqual((rung['state'],rung['attempts'],rung['attempt_limit']),('open',2,3))
        self.call('search','advance','--step','claisen','--rung',1,'--because','no-reason-to-continue',
                  '--reason-file',self.file('reason.txt','Use the guess that passed.'))
        self.assertIn('ts',self.command('next')['ready'])
        self.assertIn('| 1. frozen-distance guess | 2 of 3 | 0.08 of 10 | left | Use the guess that passed. |',self.report())

    def test_success_skips_later_rung(self):
        c = self.project(cap=20,rungs=[('guided guess',2,14400),('alternative',1,7200)],checkpoints=('s',))
        c.review_checkpoint('first', 'AGREE')
        self.finish('first')
        self.assertEqual([r['state'] for r in c.job_status()['rungs']['primary']],['succeeded','not needed'])
        self.assertEqual(c.job_status()['jobs']['s'],'skipped')
        with self.assertRaisesRegex(ValueError, 'already skipped'):
            c.close_checkpoint(['s'], 'The first rung succeeded.')

    def test_search_report_before_energy_jobs_are_planned(self):
        self.project(cap=20,rungs=[('guided guess',2,14400)],energy=False)
        self.assess('The search is under way.')
        self.move(1,'not-applicable')
        self.assess('LEAN: STOP\nNo supported guess remains.')
        report = self.report()
        self.assertIn('| 1. guided guess | 0 of 2 | 0 of 4 | left |',report)
        self.assertIn('No supported guess remains.',report)

    def test_early_note_on_connected_step(self):
        c = self.project()
        self.finish('s')
        self.assess('The saddle passed. Check the connection next.')
        for job in ('a','asp','ssp','b','bsp'):
            self.finish(job)
        with self.assertRaisesRegex(ValueError,'^this step is not unresolved: write the note without a LEAN line$'):
            self.assess('LEAN: STOP\nThe connection is verified.')
        report = self.report()
        self.assertIn('Lead note (recorded before the step was connected)',report)
        self.assertNotIn('Lead assessment',report)

    def test_report_and_diagram_without_questions_match_pre_question_bytes(self):
        ids = itertools.count(1)
        with patch('agentdft.ledger.uuid4',side_effect=lambda:UUID(int=next(ids))):
            c = self.start()
            self.finish('minimum')
            self.finish('single_point')
            with c.ledger.transaction() as db:
                db.execute("UPDATE decisions SET recorded_at='2026-11-22 12:00:00'")
            self.command('report')
            self.command('diagram')
        for name,expected in [('report.md','0a2f33b83b58033809fecf46ef507bf94e22ba94146afe8a613030f22545ba70'),
                              ('energy-diagram.svg','4400bd84af196c735d6b331d2c97f182effaa324abeffcd3d7691b074f248ff6'),
                              ('energy-diagram.png','49c34fe1d8499c527be847246c8715869fee906a8b1fae996deee4756ab74981')]:
            self.assertEqual(digest((c.root/'results'/name).read_bytes()),expected)

    def test_untracked_and_legacy_access_migration(self):
        c = self.project()
        report = self.report()
        self.assertIn('Search allowances were not tracked for this step.',report)
        self.assertNotIn('Questions that stopped',report)
        with closing(sqlite3.connect(c.ledger.path)) as db, db:
            db.execute('DROP TABLE watch_stop')
            db.execute('DROP TABLE status_errors')
            db.execute('ALTER TABLE events DROP COLUMN detail')
            db.execute('DROP INDEX question_event')
            db.execute('ALTER TABLE events DROP COLUMN question')
            db.execute('PRAGMA user_version=5')
        self.assertEqual(self.report(),report)
        self.assertEqual(tick(Controller(c.root),inbox=True)['events'],[])
        with closing(sqlite3.connect(c.ledger.path)) as db, db:
            db.execute('DROP TABLE watch_stop')
            db.execute('DROP TABLE status_errors')
            db.execute('ALTER TABLE events DROP COLUMN detail')
            db.execute('DROP INDEX question_event')
            db.execute('ALTER TABLE events DROP COLUMN question')
            db.execute('PRAGMA user_version=5')
            c.ledger.decision(db,'controller','Restore cluster access',[],'escalate','Sign in again.',c.project,'reconcile')
        q, = self.command('status')['questions']
        self.assertEqual((q['kind'],q['found']),('access','Sign in again.'))
        self.assertIn(q['found'],self.report())
        self.assertEqual(tick(c,inbox=True)['events'][0]['question'],q['id'])
        self.assertEqual(self.command('status')['questions'][0]['state'],'answered')

    def test_rung_validation(self):
        plan,_ = self.pathway_inputs()
        plan['steps'][0]['rungs'] = [dict(name='guess',attempt_limit=2,core_seconds=7200)]
        plan['jobs']['s'].update(rung=1,step='primary')
        plan['jobs']['scan'] = dict(plan['jobs']['s'])
        for value in (0,2,True,None):
            if value is None:
                del plan['jobs']['scan']['rung']
            else:
                plan['jobs']['scan']['rung'] = value
            with self.assertRaisesRegex(ValueError,'rung'):
                compile_graph(plan)
