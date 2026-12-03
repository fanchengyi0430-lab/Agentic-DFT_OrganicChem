import importlib.util
import json
import os
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
from unittest.mock import patch

from agentdft import cli
from agentdft.agent.config import configure
from agentdft.controller import Controller, WATCHER_ONLY
from agentdft.io import DATA, EXAMPLE, digest, read_json
from agentdft.ledger import Ledger
from agentdft.ledger.locking import writer
from agentdft.project import initialize
from agentdft.site.onboarding import CONNECTION, policy
from agentdft.transport.ssh import AccessError
from agentdft.watch import acknowledge, tick
from tests.support import ProjectCase


class WatchRequests(ProjectCase):
    def configure(self, role, code):
        path = self.root.parent/(role+'.json')
        path.write_text(json.dumps([sys.executable,'-B','-X','utf8','-c',code,'{prompt}']))
        configure(role,path)

    def request(self, job):
        return self.lead('cluster','submit','--job',job)['request']

    def review(self, packet):
        return self.lead('review','run','--packet',packet)['request']

    def wait_review(self, request):
        deadline = time.monotonic()+20
        while time.monotonic()<deadline:
            with self.ctrl.ledger.transaction() as db:
                row = db.execute('SELECT * FROM requests WHERE id=?',(request,)).fetchone()
            if row['state'] not in ('pending','launched'):
                return row['state'],json.loads(row['result'])
            time.sleep(0.05)
        self.fail('review worker did not finish')

    def test_claisen_lead_requests_retry_review_and_released_jobs(self):
        example = DATA/'examples/ts-pilot'
        initialize(self.root,example/'rehearsal-site.toml',plan_path=example/'plan.json',replay_dir=example/'replay')
        c = self.ctrl = Controller(self.root)
        self.configure('reviewer', "import os,sys;assert 'AGENTDFT_UNATTENDED' not in os.environ and not sys.stdin.read();print('AGREE')")
        self.configure('lead', """import json, os, pathlib, sys
from unittest.mock import patch
p = pathlib.Path.cwd()
def field(name):
    return next(s.removeprefix(name) for s in sys.argv[1].splitlines() if s.startswith(name))
sys.path.insert(0,str(pathlib.Path(field('Repository: '))/'src'))
from agentdft import cli
def run(*args):
    return cli.dispatch(cli.parser().parse_args([*map(str,args),'--project',str(p)]))
assert os.environ['AGENTDFT_UNATTENDED']=='1' and not sys.stdin.read()
packet = json.loads(pathlib.Path(field('Event packet: ')).read_bytes())
event, = packet['request_events']
assert event['kind']=='review' and event['detail']['answer']=='AGREE'
with patch('agentdft.controller.named',side_effect=PermissionError), patch('agentdft.controller.SshTransport',side_effect=AssertionError), patch('agentdft.controller.SimulatedTransport',side_effect=AssertionError):
    for job in ('irc_f','irc_r'):
        assert job in run('next')['ready']
        assert run('job','show','--job',job)['input.gjf']
        assert run('cluster','submit','--job',job)['request']
    args = [arg for i in packet['event_ids'] for arg in ('--event',i)]
    run('watch','ack','--token',packet['claim_token'],'--handoff','Requested both reviewed IRC directions.',*args)
(p/'lead-finished').touch()
""")
        self.assertIsNone(self.lead('resume')['last_watcher_tick'])
        self.assertIn('guess',self.lead('next')['ready'])
        self.assertTrue(self.lead('job','show','--job','guess')['input.gjf'])
        self.request('guess')
        with self.assertRaisesRegex(ValueError,'already pending'):
            self.request('guess')
        self.assertEqual(self.lead('status')['mode'],'unattended')
        self.assertEqual(c.budget()['reserved'],0)
        guess, = tick(c)['advanced']
        c.transport.advance(600)
        self.assertEqual(tick(c)['events'][0]['disposition'],'PASS')
        inbox = self.lead('resume')
        self.assertEqual(inbox['last_watcher_tick'],json.loads((self.root/'watch/tick.log').read_bytes().splitlines()[-1])['time'])
        packet = read_json(self.root/inbox['packet'])
        self.assertEqual(packet['attempt_ids'],[guess['attempt']])
        self.lead('watch','ack','--event',packet['event_ids'][0],'--token',packet['claim_token'],'--handoff','Guess passed.')
        with self.assertRaisesRegex(ValueError,'faults'):
            self.lead('cluster','submit','--job','ts','--fault','job_fails')
        self.request('ts')
        first, = tick(c)['advanced']
        c.transport.advance(600)
        tick(c)
        held = self.lead('status')['attempts']['ts']
        self.assertEqual((held['attempt'],held['disposition']),(first['attempt'],'HOLD'))
        with self.assertRaisesRegex(ValueError,'HOLD'):
            self.request('ts')
        reason = self.root/'reason.txt'
        reason.write_text('Restart from optimization step 3 using the smaller step.')
        self.assertTrue(self.lead('job','assess','--step','claisen','--reason-file',reason)['decision'])
        with self.assertRaisesRegex(ValueError,'a planned scan successor'):
            self.lead('job','select-point','--job','ts','--point',1,'--reason-file',reason)
        recipe = self.root/'recovery.json'
        recipe.write_text('{"recipe":"ts_search","step":3}')
        self.lead('decide','--attempt',held['attempt'],'--verdict','transition_state','--kind','retry',
                  '--reason-file',reason,'--recovery-file',recipe)
        self.request('ts')
        retry, = tick(c)['advanced']
        self.assertNotEqual(retry['attempt'],held['attempt'])
        c.transport.advance(600)
        tick(c)
        self.assertEqual(self.lead('status')['attempts']['ts']['disposition'],'PASS')
        packet = self.lead('review','packet','--job','irc_f','--job','irc_r')
        self.assertFalse(list(Path(packet['packet']).rglob('site-policy.json')))
        review = self.review(packet['packet'])
        with self.assertRaisesRegex(ValueError,'already pending'):
            self.review(packet['packet'])
        self.assertNotIn('irc_f',self.lead('next')['ready'])
        self.assertEqual(tick(c)['review_launches'],[review])
        state,answer = self.wait_review(review)
        self.assertEqual((state,answer['answer']),('done','AGREE'))
        self.assertEqual(Path(answer['answer_file']).read_text().strip(),'AGREE')
        with c.ledger.transaction() as db:
            evidence = [json.loads(r[0]) for r in db.execute("SELECT evidence FROM decisions WHERE actor='reviewer'")]
            self.assertEqual(len(evidence),2)
            self.assertTrue(all(packet['sha256'] in e and 'configured reviewer' in e[-1] for e in evidence))
        delivery = self.command('watch','tick','--wake')
        self.assertEqual(delivery['wake'],'launched')
        packet = read_json(self.root/delivery['packet'])
        self.assertEqual(packet['job_event_ids'] + [packet['request_events'][0]['event_id']],packet['event_ids'])
        deadline = time.monotonic()+20
        while not (self.root/'lead-finished').exists() and time.monotonic()<deadline:
            time.sleep(0.05)
        self.assertTrue((self.root/'lead-finished').exists(), (self.root/'reviews'/('wake-'+packet['claim_token']+'.log')).read_text())
        self.assertEqual(len(tick(c)['advanced']),2)
        self.assertEqual([self.lead('status')['attempts'][j]['state'] for j in ('irc_f','irc_r')],['RUNNING']*2)
        for command, key in [('energies','table'),('report','report')]:
            self.assertTrue((self.root/self.lead(command)[key]).is_file())
        with patch.dict(os.environ, MPLCONFIGDIR=str(self.root.parent/'fonts')):
            if importlib.util.find_spec('matplotlib') is None:
                with self.assertRaises(ModuleNotFoundError):
                    self.lead('diagram')
            else:
                diagram = self.lead('diagram')
                self.assertTrue((self.root/'results'/diagram['svg']).is_file())

    def test_running_limit_orders_requests_and_preauthorized_successor(self):
        plan = read_json(EXAMPLE/'plan.json')
        plan['pilot'] = 'offline'
        plan['jobs']['single_point']['watch_submit'] = True
        plan['jobs']['other'] = dict(plan['jobs']['minimum'],on_pass=[])
        from tests.sim.test_plan_execution import PlanExecutionTests
        logs = {k:(EXAMPLE/('single_point.fixture' if k=='single_point' else 'minimum.fixture')).read_bytes() for k in plan['jobs']}
        c = PlanExecutionTests.open_project(self,plan,logs)
        for name in ('minimum','other'):
            self.request(name)
        self.assertFalse(tick(c,max_running=0)['advanced'])
        for expected in ('minimum','other','single_point'):
            result = tick(c,max_running=1)
            only, = result['advanced']
            self.assertEqual(only['attempt'],self.lead('status')['attempts'][expected]['attempt'])
            self.assertFalse(tick(c,max_running=1)['advanced'])
            c.transport.advance(20)
        self.assertEqual([r['state'] for r in self.lead('status')['requests']],['done','done'])

    def test_idle_access_probes_are_five_minutes_apart(self):
        c = self.start()
        c.escalate(AccessError('Sign in again.'))
        with patch.object(type(c.transport),'preflight',side_effect=[AccessError('Sign in again.'),{}]) as probe:
            for seconds in (0,60,60):
                c.transport.advance(seconds)
                result = tick(Controller(self.root))
                self.assertIn('cluster_access',result)
            self.assertEqual(probe.call_count,1)
            c.transport.advance(180)
            self.assertNotIn('cluster_access',tick(Controller(self.root)))
            self.assertEqual(probe.call_count,2)
        self.assertEqual(c.job_status()['questions'][0]['state'],'answered')

    def test_refusal_and_access_failure(self):
        c = self.start()
        request = self.request('minimum')
        with patch.object(c.transport,'preflight',side_effect=AccessError('Sign in again.')):
            for _ in range(2):
                result = tick(c)
                self.assertEqual(result['observations'][0]['state'],'ACCESS_REQUIRED')
                self.assertEqual(result['events'],[dict(event_id=1,question=1,kind='access')])
        inbox = self.lead('resume')
        packet = read_json(self.root/inbox['packet'])
        acknowledge(c,packet['event_ids'],packet['claim_token'],'Read sign-in question.')
        self.assertEqual(self.lead('status')['requests'][0]['state'],'pending')
        c.submit('minimum')
        event, = tick(c)['events']
        self.assertEqual((event['request'],event['target'],event['outcome']),(request,'minimum','refused'))
        self.assertIn('already started',event['detail']['reason'])
        packet = read_json(self.root/self.lead('resume')['packet'])
        self.assertEqual(packet['request_events'],[event])
        acknowledge(c,packet['event_ids'],packet['claim_token'],'Read refusal.')
        self.assertFalse(tick(c)['events'])

    def test_live_lead_uses_only_pinned_project_policy(self):
        from tests.live.test_helper import site_policy
        site = dict(site_policy(self.root.parent/'remote'), host='offline.invalid', port=22,
                    host_key='unused',fingerprint='private-fingerprint',pilot_status='pending')
        with patch('agentdft.project.named',return_value=site), patch('agentdft.controller.named',return_value=site):
            init = initialize(self.root,site_name=site['id'])
            c = Controller(self.root)
        path = self.root/'watch/site-policy.json'
        snapshot = read_json(path)
        self.assertEqual(snapshot,dict(policy(site),policy_sha256=c.plan['site']['policy_sha256'],
                                       host_sha256=digest(site['host'].lower().encode())))
        self.assertFalse(set(CONNECTION).intersection(snapshot))
        self.assertFalse(path.stat().st_mode & stat.S_IWUSR)
        self.assertIn('minimum',self.lead('next')['ready'])
        self.assertEqual(self.lead('job','show','--job','minimum'),c.show_job('minimum'))
        with self.assertRaises((ValueError,FileNotFoundError)):
            self.request('minimum')
        confirmation = self.root/'confirmation.txt'
        confirmation.write_text(init['required_confirmation'])
        args = ('plan','approve','--user-confirmation-file',str(confirmation),'--cap-core-hours','4')
        for value in ('1','0','false'):
            with self.subTest(value=value), patch.dict(os.environ,AGENTDFT_UNATTENDED=value), \
                    patch('agentdft.cli.Controller',side_effect=AssertionError):
                with self.assertRaises(ValueError) as refused:
                    cli.dispatch(cli.parser().parse_args([*args,'--project',str(self.root)]))
                self.assertEqual(str(refused.exception),"Plan approval is the user's; an unattended lead cannot record it.")
        self.assertFalse((self.root/'plan/approval.txt').exists())
        with patch.dict(os.environ,AGENTDFT_UNATTENDED=''), patch('agentdft.controller.named',return_value=site):
            self.assertTrue(self.command(*args)['approved'])
        self.request('minimum')
        for command in [('cluster','status','--attempt','x'),('cluster','collect','--attempt','x'),
                        ('cluster','preflight','--site','demo'),('watch','tick')]:
            with self.assertRaises(ValueError) as refused:
                self.lead(*command)
            self.assertEqual(str(refused.exception),WATCHER_ONLY)
        for action in ('open','status','close'):
            with patch.dict(os.environ,AGENTDFT_UNATTENDED='1'), patch('agentdft.cli.named',side_effect=PermissionError):
                with self.assertRaisesRegex(ValueError,'The watcher does this'):
                    cli.dispatch(cli.parser().parse_args(['session',action,'--site','demo']))
        path.chmod(0o600)
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError,'fingerprint mismatch'):
            self.lead('status')
        with patch('agentdft.controller.named',return_value=site):
            Controller(self.root)
        self.assertEqual(read_json(path),snapshot)

    def test_access_failure_after_intent_reconciles_one_submission(self):
        c = self.start()
        self.request('minimum')
        submit = c.transport.submit
        def lost_access(*args, **kwargs):
            submit(*args,**kwargs)
            raise AccessError('Connection lost after admission.')
        with patch.object(c.transport,'submit',side_effect=lost_access) as remote:
            self.assertEqual(tick(c)['observations'][-1]['state'],'ACCESS_REQUIRED')
            self.assertEqual(self.lead('status')['requests'][0]['state'],'pending')
            self.assertFalse(tick(c)['advanced'])
            remote.assert_called_once()
        status = self.lead('status')
        self.assertEqual(status['requests'][0]['result']['attempt'],status['attempts']['minimum']['attempt'])
        self.assertEqual((status['requests'][0]['state'],status['attempts']['minimum']['count']),('done',1))

    def test_worker_failure_delivers_reason(self):
        c = self.start()
        self.configure('reviewer',"raise SystemExit(7)")
        request = self.review(self.lead('review','packet','--plan')['packet'])
        tick(c)
        state,detail = self.wait_review(request)
        self.assertEqual(state,'failed')
        self.assertIn('non-zero status 7',detail['reason'])
        event, = tick(c)['events']
        self.assertEqual((event['request'],event['outcome'],event['detail']),(request,state,detail))

    def test_watcher_refuses_missing_or_invalid_reviewer(self):
        from agentdft.agent import wake
        c = self.start()
        packet = self.lead('review','packet','--plan')['packet']
        reason = 'No reviewer program is configured on this computer; the user sets one up with dft agent configure --role reviewer.'
        self.configure('lead',"print('received')")
        settings_file = Path(os.environ['DFT_SETTINGS_DIR'])/'agents.json'
        settings = read_json(settings_file)
        for reviewer in (None, {'argv':[]}, {'argv':[str(self.root/'missing.exe'),'{prompt}']}):
            with self.subTest(reviewer=reviewer):
                settings_file.write_text(json.dumps(settings if reviewer is None else dict(settings,reviewer=reviewer)))
                request = self.review(packet)
                self.assertEqual(self.lead('status')['requests'][-1]['state'],'pending')
                with patch('agentdft.agent.detached') as launch:
                    result = tick(c)
                    launch.assert_not_called()
                self.assertEqual(result['review_launches'],[])
                event, = result['events']
                self.assertEqual((event['request'],event['kind'],event['target'],event['outcome'],event['detail']),
                                 (request,'review',Path(packet).relative_to(c.root).as_posix(),'refused',{'reason':reason}))
                delivery = self.lead('resume')
                path = c.root/delivery['packet']
                inbox = read_json(path)
                self.assertEqual(inbox['request_events'],[event])
                with patch('agentdft.agent.detached') as launch:
                    launch.return_value.pid = 1
                    wake(c,path,None)
                    self.assertIn('No reviewer program is configured',launch.call_args.args[0][-1])
                self.lead('watch','ack','--token',inbox['claim_token'],'--event',event['event_id'],'--handoff',reason)

    def test_review_refusal_survives_missing_lead(self):
        c = self.start()
        request = self.review(self.lead('review','packet','--plan')['packet'])
        with self.assertRaisesRegex(ValueError,'No lead program is configured'):
            tick(c,configured_lead=True)
        event, = self.lead('resume')['events']
        self.assertEqual((event['request'],event['outcome']),(request,'refused'))

    def test_reviewer_removed_between_claim_and_worker(self):
        from agentdft.watch.requests import run_review
        c = self.start()
        self.configure('reviewer',"print('AGREE')")
        request = self.review(self.lead('review','packet','--plan')['packet'])
        with patch('agentdft.agent.detached') as launch:
            self.assertEqual(tick(c)['review_launches'],[request])
        token = launch.call_args.args[-1]['AGENTDFT_REVIEW_CLAIM']
        (Path(os.environ['DFT_SETTINGS_DIR'])/'agents.json').unlink()
        with patch.dict(os.environ,AGENTDFT_REVIEW_CLAIM=token), self.assertRaisesRegex(ValueError,'No reviewer program') as refused:
            run_review(c.root,request)
        event, = tick(c)['events']
        self.assertEqual((event['request'],event['outcome'],event['detail']),(request,'refused',{'reason':str(refused.exception)}))

    def test_review_lease_duplicate_and_invalidated_packet(self):
        from agentdft.agent import detached
        c = self.start()
        packet = self.lead('review','packet','--plan')['packet']
        self.configure('reviewer',"print('AGREE')")
        request = self.review(packet)
        def crash(argv, cwd, stream, env):
            # Exit in the detached worker after consuming its claim, before it can record an answer.
            code = ("import os,sys;from unittest.mock import patch;sys.path.insert(0,sys.argv[1]);"
                    "from agentdft.watch.requests import run_review;"
                    "patch('agentdft.agent.invoke_reviewer',side_effect=lambda *a,**k:os._exit(17)).start();"
                    "run_review(sys.argv[2],int(sys.argv[3]))")
            child = detached([sys.executable,'-B','-c',code,str(DATA/'src'),str(cwd),argv[-1]],cwd,stream,env)
            self.assertEqual(child.wait(timeout=15),17)
            return child
        with patch('agentdft.agent.detached',side_effect=crash) as launch:
            self.assertEqual(tick(c)['review_launches'],[request])
            token = launch.call_args.args[-1]['AGENTDFT_REVIEW_CLAIM']
            with self.assertRaisesRegex(ValueError,'already pending or launched'):
                self.review(packet)
            c.transport.advance(2099)
            self.assertFalse(tick(c)['events'])
            c.transport.advance(1)
            expired, = tick(c)['events']
            self.assertEqual((expired['outcome'],expired['request']),('failed',request))
            self.assertIn('did not finish',expired['detail']['reason'])
            launch.assert_called_once()
        with patch.dict(os.environ,AGENTDFT_REVIEW_CLAIM=token), self.assertRaisesRegex(ValueError,'no current launch claim'):
            cli.dispatch(cli.parser().parse_args(['review','run','--project',str(c.root),'--request',str(request)]))
        other = self.review(packet)
        file = Path(packet)/'REVIEW.md'
        file.chmod(0o600)
        file.write_text('changed')
        failure = tick(c)
        self.assertFalse(failure['review_launches'])
        self.assertEqual(failure['events'][-1]['request'],other)
        self.assertIn('mismatch',failure['events'][-1]['detail']['reason'])
        with c.ledger.transaction() as db:
            self.assertFalse(db.execute("SELECT 1 FROM decisions WHERE actor='reviewer'").fetchone())

    def test_no_console_log_and_rotation(self):
        c = self.start()
        path = c.root/'watch/tick.log'
        previous = b'{"time":"older tick"}\n'
        path.write_bytes(previous*(999999//len(previous)))
        with patch.multiple(sys, stdin=None, stdout=None, stderr=None):
            self.assertEqual(cli.main(['watch','tick','--project',str(c.root)]),0)
            self.assertEqual(cli.main(['watch','tick','--max-running','-1','--project',str(c.root)]),1)
        with writer(c.root):
            self.assertTrue(tick(c)['busy'])
        lines = path.read_bytes().splitlines()
        self.assertLess(path.stat().st_size,1_000_000)
        self.assertGreater(path.stat().st_size,400000)
        self.assertEqual(lines[0],previous.strip())
        normal,error,busy = map(json.loads,lines[-3:])
        self.assertEqual(normal,dict(time=normal['time'],started=normal['started'],seconds=normal['seconds'],
                                     busy=False,observations=0,submissions=0,review_launches=0,wake='none'))
        starts = [json.loads(line) for line in (c.root/'watch/tick-starts.log').read_bytes().splitlines()]
        self.assertEqual([line['started'] for line in (normal,error,busy)], [s['time'] for s in starts])
        self.assertGreaterEqual(normal['seconds'], 0)
        self.assertEqual(normal['seconds'], round(normal['seconds'], 2))
        self.assertIn('max-running',error['error'])
        self.assertTrue(busy['busy'])

    def test_start_precedes_lock_and_contention_has_no_completion(self):
        c = self.start()
        folder = c.root/'watch'
        path = folder/'tick-starts.log'
        def check_start(root, **kwargs):
            if kwargs.get('filename') == '.tick.lock':
                start = json.loads(path.read_bytes())
                self.assertEqual((start['event'], start['pid']), ('started', os.getpid()))
            return writer(root, **kwargs)
        with writer(folder, filename='.tick.lock'), patch('agentdft.watch.writer', side_effect=check_start):
            self.assertTrue(tick(c)['busy'])
        start, held = map(json.loads, path.read_bytes().splitlines())
        self.assertEqual(held, dict(start, event='lock held'))
        self.assertFalse((folder/'tick.log').exists())
        # If the diagnostic cannot be opened, the tick still runs.
        path.unlink()
        path.mkdir()
        self.assertFalse(tick(c)['busy'])
        self.assertEqual(len((folder/'tick.log').read_bytes().splitlines()), 1)

    def test_windowless_tick_starts_both_detached_programs(self):
        c = self.start()
        self.configure('reviewer',"print('CANNOT TELL')")
        self.configure('lead',"from pathlib import Path;Path('lead-finished').touch()")
        request = self.review(self.lead('review','packet','--plan')['packet'])
        python = Path(sys.executable)
        windowless = python.with_name('pythonw.exe')
        args = [str(windowless if windowless.is_file() else python),'-B','-c',
                'import runpy,sys;sys.stdin=sys.stdout=sys.stderr=None;sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name="__main__")',
                str(DATA/'dft'),'watch','tick','--project',str(c.root)]
        subprocess.run(args,check=True,timeout=30)
        state,detail = self.wait_review(request)
        self.assertEqual((state,detail['answer']),('done','CANNOT TELL'))
        subprocess.run([*args,'--wake'],check=True,timeout=30)
        lines = (c.root/'watch/tick.log').read_bytes().splitlines()
        self.assertEqual((json.loads(lines[0])['review_launches'],json.loads(lines[-1])['wake']),(1,'launched'))
        deadline = time.monotonic()+10
        while not (c.root/'lead-finished').exists() and time.monotonic()<deadline:
            time.sleep(0.05)
        self.assertTrue((c.root/'lead-finished').exists())
        if os.name == 'nt':
            # The venv launcher keeps the wake log open until it observes its child's exit.
            import _winapi
            receipt, = (c.root/'reviews').glob('events-*.launch.json')
            try:
                handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, read_json(receipt)['pid'])
            except OSError as exc:
                if exc.winerror != 87:  # An exited process may already have disappeared.
                    raise
            else:
                try:
                    self.assertEqual(_winapi.WaitForSingleObject(handle, 10000), _winapi.WAIT_OBJECT_0)
                finally:
                    _winapi.CloseHandle(handle)

    def test_migrate_copy_of_version_four_with_live_event_claim(self):
        c = self.start()
        self.finish('minimum')
        result = tick(c,inbox=True)
        copy = self.root.parent/'copy'
        shutil.copytree(c.root,copy)
        ledger = Ledger(copy)
        with closing(sqlite3.connect(ledger.path)) as db, db:
            db.execute('DROP TABLE watch_stop')
            db.execute('DROP TABLE status_errors')
            db.execute('ALTER TABLE events DROP COLUMN detail')
            db.execute('DROP INDEX question_event')
            db.execute('ALTER TABLE events DROP COLUMN question')
            db.execute('DROP INDEX request_event')
            db.execute('ALTER TABLE events DROP COLUMN request')
            db.execute('DROP TABLE requests')
            db.execute('PRAGMA user_version=4')
            old = db.execute('SELECT * FROM events').fetchall()
        with ledger.transaction() as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 7)
            self.assertEqual([tuple(r)[:-3] for r in db.execute('SELECT * FROM events')],old)
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
        claim = read_json(copy/result['packet'])
        acknowledge(Controller(copy),claim['event_ids'],claim['claim_token'],'Received across migration.')
