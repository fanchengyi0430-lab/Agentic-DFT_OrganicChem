import json
import sys
import time
from unittest.mock import patch

from agentdft.agent.config import configure
from agentdft.controller import Controller
from agentdft.controller.questions import CLOSE
from agentdft.io import DATA, EXAMPLE, read_json
from agentdft.schema import issues
from agentdft.transport.ssh import AccessError
from agentdft.watch import tick
from agentdft.watch.status import status
from tests.sim import test_plan_execution
from tests.support import ProjectCase


LEAD = """import json, os, sys
from pathlib import Path
mode, source, path = sys.argv[1:]
sys.path.insert(0,source)
os.environ['AGENTDFT_UNATTENDED'] = '1'
from agentdft import cli
packet = json.loads(Path(path).read_bytes())
def run(*args):
    return cli.dispatch(cli.parser().parse_args([*map(str,args),'--project','.']))
def review():
    folder = run('review','packet','--table')['packet']
    run('review','run','--packet',folder)
if mode=='act':
    if packet.get('idle_events'):
        for job in packet['idle_events'][0]['ready']:
            run('cluster','submit','--job',job)
    elif packet.get('answer_events'):
        if run('status')['jobs']['single_point']=='closed':
            review()
        else:
            run('cluster','submit','--job','single_point')
    elif packet['attempt_ids'] and run('status')['jobs']['single_point']=='passed':
        review()
args = [part for event in packet['event_ids'] for part in ('--event',event)]
run('watch','ack','--token',packet['claim_token'],'--handoff','Read the evidence in this packet.',*args)
"""


class StoppedRun(ProjectCase):
    def wake(self, mode='ack'):
        return [sys.executable, '-B', '-c', LEAD, mode, str(DATA/'src'), '{packet}']

    def begin(self):
        c = self.start()
        self.finish('minimum')
        self.assertEqual(tick(c,self.wake())['wake'],'launched')
        return c

    def configure_reviewer(self):
        file = self.root.parent/'reviewer.json'
        file.write_text(json.dumps([sys.executable,'-B','-c',"print('AGREE\\nChecked the simulated table.')",'{prompt}']))
        configure('reviewer',file)

    def finish_report(self):
        deadline = time.monotonic()+30
        while time.monotonic()<deadline:
            self.ctrl.transport.advance(20)
            result = tick(self.ctrl,self.wake('act'))
            self.assertNotEqual(result.get('wake'),'failed',result)
            if 'notice' in result:
                break
            time.sleep(.1)
        else:
            self.fail('The simulation did not finish.')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        self.assertIn('AGREE',report)
        for _ in range(4):
            result = tick(self.ctrl,self.wake())
            self.assertFalse(result['events'])
            self.assertNotIn('stopped',result)
        return report

    def test_idle_handoff_reaches_user_once(self):
        c = self.begin()
        for count in (1,2,3):
            result = tick(Controller(c.root),self.wake())
            self.assertEqual(result['stopped'],count)
            self.assertEqual(json.loads((c.root/'watch/tick.log').read_bytes().splitlines()[-1])['stopped'],count)
        packet = read_json(c.root/result['packet'])
        self.assertEqual(list(issues(packet,document='event-packet.schema.json')),[])
        idle, = packet['idle_events']
        self.assertEqual((idle['ready'],idle['waiting']),(['single_point'],{}))
        self.assertEqual(idle['event_id'],result['idle_event'])
        self.assertEqual(result['wake'],'launched')
        self.assertIn('waiting for the lead',self.command('status')['stopped_notice'])
        self.assertEqual(status(c,dict(registered=True))['stopped_notice'],self.command('status')['stopped_notice'])
        for count in (1,2,3):
            result = tick(Controller(c.root),self.wake())
            self.assertEqual(result['stopped'],count)
            self.assertNotIn('wake',result)
        number = result['stopped_question']
        state = self.command('status')
        question, = state['questions']
        self.assertEqual((question['id'],question['state'],question['jobs']),(number,'open',['single_point']))
        self.assertIn('single_point',question['found'])
        self.assertIn('Read the evidence in this packet.',question['found'])
        self.assertIn(CLOSE,dict(question['choices']))
        self.assertIn('waiting for the user',state['stopped_notice'])
        self.assertEqual(status(c,dict(registered=True))['stopped_notice'],state['stopped_notice'])
        for _ in range(7):
            result = tick(c,self.wake())
            self.assertFalse(result['events'])
            self.assertNotIn('wake',result)
        with c.ledger.reading() as db:
            self.assertEqual(list(map(tuple,db.execute("SELECT deliveries FROM events WHERE state='idle'"))),[(1,)])
            self.assertEqual(db.execute('SELECT count(*) FROM events WHERE question IS NOT NULL').fetchone()[0],1)

    def test_idle_request_runs_to_reviewed_report(self):
        c = self.begin()
        self.configure_reviewer()
        for _ in range(3):
            result = tick(c,self.wake('act'))
        self.assertIn('idle_event',result)
        self.assertEqual(result['wake'],'launched')
        self.assertEqual(self.command('status')['requests'][0]['state'],'pending')
        self.finish_report()
        self.assertEqual(c.job_status()['jobs']['single_point'],'passed')
        self.assertNotIn('questions',c.job_status())

    def test_new_attempt_starts_a_new_stop_if_report_is_still_pending(self):
        c = self.begin()
        for _ in range(3):
            first = tick(c,self.wake())
        self.assertIn('idle_event',first)
        self.assertEqual(self.finish('single_point')['verdict'],'PASS')
        self.assertEqual(tick(c,self.wake())['wake'],'launched')
        for count in (1,2,3):
            second = tick(c)
            self.assertEqual(second['stopped'],count)
        event, = second['events']
        self.assertNotEqual(event['event_id'],first['idle_event'])
        self.assertEqual((event['ready'],event['waiting']),([],{}))
        self.assertIn('table review',event['message'])
        for _ in range(4):
            pending = tick(c)
            self.assertEqual(pending['events'],[event])
            self.assertNotIn('stopped',pending)
        self.assertNotIn('questions',c.job_status())
        self.command('report')
        self.assertTrue(status(c,dict(registered=True))['finished'])
        self.assertNotIn('stopped_notice',self.command('status'))

    def answered_run(self, close):
        c = self.begin()
        self.configure_reviewer()
        found = c.root/'found.txt'
        found.write_text('The single point needs a decision.')
        choice = c.root/'choice.txt'
        choice.write_text('continue with the single point\nWithin the approved cap.')
        number = self.lead('escalation','open','--kind','chemistry','--job','single_point',
                           '--found-file',found,'--choice-file',choice)['question']
        self.assertEqual(tick(c,self.wake())['wake'],'launched')
        for _ in range(5):
            self.assertNotIn('stopped',tick(c,self.wake()))
        from agentdft.controller.questions import show
        selection = CLOSE if close else 'continue with the single point'
        line, = [s for s in show(c,number).splitlines() if s.startswith(f'I choose "{selection}"')]
        file = c.root/'answer.txt'
        file.write_text(line)
        self.command('escalation','answer','--id',number,'--user-confirmation-file',file)
        for _ in range(4):
            self.assertNotIn('stopped',tick(c))  # Unacknowledged answer.
        result = tick(c,self.wake('act'))
        self.assertEqual(result['wake'],'launched')
        packet = read_json(c.root/result['packet'])
        self.assertEqual(list(issues(packet,document='event-packet.schema.json')),[])
        event, = packet['answer_events']
        self.assertEqual((event['question'],event['answer']),(number,line))
        self.assertIn(line,self.finish_report())
        self.assertEqual(c.job_status()['jobs']['single_point'],'closed' if close else 'passed')
        with c.ledger.reading() as db:
            self.assertEqual(list(map(tuple,db.execute("SELECT deliveries FROM events WHERE state='answer'"))),[(1,)])

    def test_chosen_option_wakes_lead_and_continues(self):
        self.answered_run(False)

    def test_closed_branch_wakes_lead_and_finishes(self):
        self.answered_run(True)

    def test_unstarted_and_missing_access_never_idle(self):
        c = self.start()
        for _ in range(4):
            self.assertNotIn('stopped',tick(c))
        self.finish('minimum')
        self.assertEqual(tick(c,self.wake())['wake'],'launched')
        with patch.object(c.transport,'preflight',side_effect=AccessError('Sign in again.')):
            for _ in range(7):
                c.transport.advance(65)
                result = tick(c,self.wake())
                self.assertIn('cluster_access',result)
                self.assertNotIn('stopped',result)
        self.assertEqual([q['kind'] for q in c.job_status()['questions']], ['access'])

    def test_failed_site_check_reaches_the_idle_packet(self):
        c = self.begin()
        with patch.object(c.transport,'preflight',side_effect=ValueError('site check failed')):
            for _ in range(3):
                result = tick(c,self.wake())
        self.assertEqual(result['wake'],'launched')
        event, = read_json(c.root/result['packet'])['idle_events']
        self.assertIn('site check failed',event['message'])

    def test_one_status_error_does_not_block_other_work(self):
        plan = read_json(EXAMPLE/'plan.json')
        plan['pilot'] = 'offline'
        for name in ('other','ready'):
            plan['jobs'][name] = dict(plan['jobs']['minimum'],on_pass=[])
        logs = {k:(EXAMPLE/'minimum.fixture').read_bytes() for k in ('minimum','other','ready')}
        c = test_plan_execution.PlanExecutionTests.open_project(self,plan,logs)
        first, other = [c.submit(job)['attempt'] for job in ('minimum','other')]
        self.lead('cluster','submit','--job','ready')
        self.configure_reviewer()
        packet = self.lead('review','packet','--plan')['packet']
        review = self.lead('review','run','--packet',packet)['request']
        found = c.root/'finding.txt'
        found.write_text('Choose whether to continue the dependent single point.')
        choice = c.root/'choice.txt'
        choice.write_text('continue the single point\nWithin the approved cap.')
        self.lead('escalation','open','--kind','chemistry','--job','single_point',
                  '--found-file',found,'--choice-file',choice)
        observe = c.transport.status
        def status_once(identity):
            if identity['attempt']==first:
                raise ValueError('scheduler identity conflict: owner')
            return observe(identity)
        with patch.object(c.transport,'status',side_effect=status_once), patch('agentdft.agent.detached') as launch:
            result = tick(c,self.wake())
        launch.assert_called_once()
        self.assertEqual(result['review_launches'],[review])
        self.assertEqual(result['wake'],'launched')
        failed, seen = result['observations']
        self.assertEqual(failed,dict(attempt=first,error='scheduler identity conflict: owner',consecutive=1))
        self.assertEqual((seen['attempt'],seen['state']),(other,'RUNNING'))
        self.assertEqual(len(result['advanced']),1)
        self.assertEqual(json.loads((c.root/'watch/tick.log').read_bytes().splitlines()[-1])['status_errors'],[failed])
        with c.ledger.reading() as db:
            self.assertEqual(tuple(db.execute('SELECT collected,spent FROM attempts WHERE id=?',(first,)).fetchone()),(0,None))
        self.assertTrue({first,other} <= {o['attempt'] for o in tick(c)['observations'] if o['state']=='RUNNING'})

    def test_fifth_identical_status_error_opens_one_question(self):
        c = self.start()
        attempt = c.submit('minimum')['attempt']
        observe = c.transport.status
        for error in ('first conflict','another conflict',None,*['same conflict']*7):
            with patch.object(c.transport,'status',side_effect=ValueError(error) if error else observe):
                result = tick(c)
            if error and result['observations'][0]['consecutive']==5:
                number = result['observations'][0]['question']
            elif 'question' in result['observations'][0]:
                self.fail('Premature or duplicate status question.')
        q, = c.job_status()['questions']
        self.assertEqual((q['id'],q['attempt'],q['state']),(number,attempt,'open'))
        self.assertIn('same conflict',q['found'])
