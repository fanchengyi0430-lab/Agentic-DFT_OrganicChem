import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import time
from threading import Barrier
from unittest.mock import patch

from agentdft.cli import main
from agentdft.controller import Controller
from agentdft.io import read_json
from agentdft.watch import acknowledge, queued, tick, validate_wake
from agentdft.ledger.locking import writer
from tests.support import ProjectCase


class ContinuityTests(ProjectCase):
    def test_outage_stops_polling_and_submission_until_access_returns(self):
        from agentdft.io import EXAMPLE
        from agentdft.transport.ssh import AccessError
        from tests.sim.test_plan_execution import PlanExecutionTests
        plan = read_json(EXAMPLE/'plan.json')
        plan['pilot'] = 'offline'
        plan['jobs']['single_point']['watch_submit'] = True
        for task in ('other', 'third'):
            plan['jobs'][task] = dict(plan['jobs']['minimum'], on_pass=[])
        logs = {key:(EXAMPLE/('single_point.fixture' if key == 'single_point' else 'minimum.fixture')).read_bytes()
                for key in plan['jobs']}
        c = self.ctrl = PlanExecutionTests.open_project(self, plan, logs)
        self.finish('minimum')
        ids = [c.submit(key)['attempt'] for key in ('other','third')]
        c.transport.advance(20)
        with patch.object(c.transport,'status',side_effect=AccessError('Sign in again.')) as status:
            for i in range(5):
                result = tick(c,inbox=i==4)
                self.assertEqual(len(result['observations']),1)
                self.assertEqual(result['advanced'],[])
                self.assertRegex(result['cluster_access'],r'^Cluster access needed since \d{4}-.* UTC$')
                self.assertEqual(self.command('status')['cluster_access'],result['cluster_access'])
                c.transport.advance(60)
            self.assertEqual(status.call_count,5)
        with c.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE question='Restore cluster access'").fetchone()[0],1)
        result = tick(c)
        self.assertTrue(set(ids) <= {e['attempt'] for e in result['events'] if e.get('disposition') == 'PASS'})
        self.assertEqual(len(result['advanced']),1)
        self.assertNotIn('cluster_access',self.command('status'))
        with patch.object(c.transport,'status',side_effect=AccessError('Sign in again.')):
            self.assertIn('cluster_access',tick(c))
        with c.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE question='Restore cluster access'").fetchone()[0],2)

    def test_downtime_recovers_each_job_once_via_resume(self):
        from agentdft.io import EXAMPLE
        from agentdft.project import initialize
        plan = read_json(EXAMPLE/'plan.json')
        plan['pilot'] = 'continuity'
        plan['jobs']['repeat'] = dict(plan['jobs']['minimum'],on_pass=[])
        config = self.root.parent/'plan.json'
        config.write_text(json.dumps(plan))
        (self.root.parent/'ethylene.xyz').write_bytes((EXAMPLE/'ethylene.xyz').read_bytes())
        for key in ('minimum','repeat'):
            (self.root.parent/(key+'.log')).write_bytes((EXAMPLE/'minimum.fixture').read_bytes())
        initialize(self.root, plan_path=config, replay_dir=self.root.parent)
        c = Controller(self.root)
        first = c.submit('minimum', ['lost_reply'])['attempt']
        second = c.submit('repeat')['attempt']
        c.transport.advance(100)
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['resume', '--project', str(self.root)]), 0)
        result = json.loads(output.getvalue())['result']
        self.assertEqual({r['attempt'] for r in result['observations']}, {first, second})
        self.assertEqual(result['budget']['spent'], 144)
        self.assertTrue(all(e['disposition'] == 'PASS' for e in result['events']))
        packet = read_json(c.root / result['packet'])
        with self.assertRaisesRegex(ValueError, 'invalid event claim'):
            acknowledge(c, packet['event_ids'], 'wrong', 'receipt')
        acknowledge(c, packet['event_ids'], packet['claim_token'], 'Lead accepted both minimum verdicts')
        acknowledge(c, packet['event_ids'], packet['claim_token'], 'Idempotent replay')
        result = tick(Controller(self.root))
        self.assertEqual((result['observations'], result['events']), ([], []))
        with c.ledger.transaction() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0], 2)

    def test_failing_wake_remains_queued_then_delivers_literal_argv(self):
        c = self.start()
        c.submit('minimum')
        c.transport.advance(20)
        result = tick(c, [sys.executable, '-B', '-c', 'raise SystemExit(3)', '{packet}'])
        self.assertEqual(result['wake'], 'failed')
        self.assertEqual(len(queued(c)), 1)
        c.transport.advance(3)
        wake_script = c.root / 'observer.py'
        wake_script.write_text("import sys,json,pathlib\np=pathlib.Path(sys.argv[1])\n"
                               "pathlib.Path('observed.json').write_text(json.dumps([p.name, sys.argv[2]]))\n")
        literal = 'spaces & $ literal'
        ok = tick(c, [sys.executable, '-B', str(wake_script), '{packet}', literal])
        self.assertEqual(ok['wake'], 'launched')
        self.assertEqual(read_json(c.root / 'observed.json'), [Path(ok['packet']).name, literal])
        self.assertEqual(len(queued(c)), 1)
        self.assertNotIn('packet', tick(c, inbox=True))

    def test_detached_lead_acknowledges_while_new_events_reach_inbox(self):
        from agentdft.io import DATA, EXAMPLE
        from tests.sim.test_plan_execution import PlanExecutionTests
        plan = read_json(EXAMPLE/'plan.json')
        plan['pilot'] = 'offline'
        plan['jobs']['other'] = dict(plan['jobs']['minimum'], on_pass=[])
        logs = {key:(EXAMPLE/('single_point.fixture' if key == 'single_point' else 'minimum.fixture')).read_bytes()
                for key in plan['jobs']}
        c = self.ctrl = PlanExecutionTests.open_project(self, plan, logs)
        self.finish('minimum')
        self.finish('other')
        script = self.root.parent/'lead.py'
        script.write_text("""import json, os, pathlib, shlex, subprocess, sys, time
p = pathlib.Path.cwd()
prompt = sys.argv[1]
assert os.environ['AGENTDFT_UNATTENDED'] == '1'
assert os.environ['DFT_TEST_INHERITED'] == 'preserved'
def field(name):
    return next(s[len(name):] for s in prompt.splitlines() if s.startswith(name))
packet = pathlib.Path(field('Event packet: '))
events = field('Events: ').split()
token = field('Claim token: ')
assert pathlib.Path(field('Project folder: ')) == p and packet.parent == p/'reviews'
assert pathlib.Path(field('Repository: ')).joinpath('SKILL.md').is_file()
assert '{' not in prompt and '}' not in prompt
data = json.loads(packet.read_bytes())
assert list(map(int,events)) == data['event_ids'] and token == data['claim_token']
(p/'started').touch()
deadline = time.monotonic()+30
while not (p/'finish').exists() and time.monotonic() < deadline:
    time.sleep(0.05)
args = ['watch','ack','--project',str(p),'--token',token,'--handoff','Synthetic lead handoff']
for event in events:
    args.extend(['--event',event])
command = field('Run the command as: ')
cmd = command+' '+subprocess.list2cmdline(args) if os.name=='nt' else shlex.split(command)+args
subprocess.run(cmd, check=True, shell=False)
(p/'done').touch()
""")
        argv = self.root.parent/'agent.json'
        argv.write_text(json.dumps([sys.executable,'-B',str(script),'{prompt}']))
        wake = self.root.parent/'wake.json'
        wake.write_text(json.dumps([sys.executable,'-B',str(DATA/'dft'),'agent','wake','--project',str(c.root),
                                    '--agent-argv',str(argv),'--packet','{packet}']))
        def wait_for(name, log):
            deadline = time.monotonic()+10
            while not (c.root/name).exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue((c.root/name).exists(), log.read_text(errors='replace'))
        start = time.monotonic()
        with patch.dict('os.environ', DFT_TEST_INHERITED='preserved', AGENTDFT_UNATTENDED=''):
            result = self.command('watch','tick','--wake-argv',wake,'--lease-seconds',900)
        self.assertLess(time.monotonic()-start, 8)
        self.assertEqual(result['wake'], 'launched')
        packet = c.root/result['packet']
        claim = read_json(packet)
        receipt = read_json(packet.with_suffix('.launch.json'))
        log = c.root/receipt['log']
        self.assertEqual(receipt['program'], sys.executable)
        self.assertGreater(receipt['pid'], 0)
        self.assertNotIn('Claim token:', json.dumps(receipt))
        try:
            wait_for('started', log)
            self.assertEqual(len(claim['event_ids']), 2)
            c.transport.advance(125)
            self.finish('single_point')
            self.assertNotIn('packet', self.command('watch','tick','--wake-argv',wake))
            inbox = self.command('resume')
            self.assertEqual(len(inbox['events']), 3)
            pending = read_json(c.root/inbox['packet'])
            self.assertTrue(set(pending['event_ids']).isdisjoint(claim['event_ids']))
            self.assertEqual(len(pending['event_ids']), 1)
            acknowledge(c, pending['event_ids'], pending['claim_token'], 'Inbox handoff')
        finally:
            (c.root/'finish').touch()
            wait_for('done', log)
        self.assertEqual(queued(c), [])
        self.assertNotIn('packet', self.command('watch','tick','--wake-argv',wake))
        with c.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE reason='Synthetic lead handoff'").fetchone()[0], 2)

    def test_expired_launch_backs_off_then_redelivers_and_rejects_stale_packet(self):
        from agentdft.agent import wake
        c = self.start()
        self.finish('minimum')
        launcher = [sys.executable, '-B', '-c', 'pass', '{packet}']
        result = tick(c, launcher, lease_seconds=5)
        self.assertEqual(result['wake'], 'launched')
        first = c.root/result['packet']
        c.transport.advance(5)
        self.assertNotIn('packet', tick(c, launcher))
        c.transport.advance(2)
        again = tick(c, launcher)
        second = read_json(c.root/again['packet'])
        self.assertEqual(second['event_ids'], read_json(first)['event_ids'])
        self.assertNotEqual(second['claim_token'], read_json(first)['claim_token'])
        with self.assertRaisesRegex(ValueError, 'current claim'):
            wake(c, first, None)
        with self.assertRaisesRegex(ValueError, 'event packet'):
            wake(c, c.root/'plan/plan.json', None)

    def test_failed_agent_start_and_collection_during_a_launch(self):
        from agentdft.io import DATA
        c = self.start()
        c.submit('minimum', ['partial_transfer'])
        c.transport.advance(20)
        config = self.root.parent/'agent.json'
        config.write_text(json.dumps([str(self.root/'missing.exe'),'{prompt}']))
        failure = [sys.executable,'-B',str(DATA/'dft'),'agent','wake','--project',str(c.root),
                   '--agent-argv',str(config),'--packet','{packet}']
        self.assertEqual(tick(c, failure)['wake'], 'failed')
        self.assertTrue(queued(c))
        c.transport.advance(3)
        launcher = [sys.executable,'-B','-c','pass','{packet}']
        claim = read_json(c.root/tick(c, launcher)['packet'])
        acknowledge(c, claim['event_ids'], claim['claim_token'], 'Collected evidence')
        self.assertFalse(queued(c))

    def test_pending_collection_keeps_the_running_lead_claim(self):
        c = self.start()
        c.submit('minimum', ['partial_transfer'])
        c.transport.advance(20)
        launcher = [sys.executable,'-B','-c','pass','{packet}']
        first = read_json(c.root/tick(c, launcher)['packet'])
        self.assertEqual(first['collection_state'], ['pending'])
        self.assertNotIn('packet', tick(c, launcher))
        acknowledge(c, first['event_ids'], first['claim_token'], 'Transfer was pending')
        newer = read_json(c.root/tick(c, inbox=True)['packet'])
        self.assertEqual(newer['event_ids'], first['event_ids'])
        self.assertEqual(newer['collection_state'], ['collected'])

    def test_racing_ticks_do_not_double_collect(self):
        c = self.start()
        c.submit('minimum')
        c.transport.advance(18)
        start = Barrier(2)
        def worker(_):
            start.wait()
            return tick(c)
        with patch.object(c.transport, 'collect', wraps=c.transport.collect) as collect:
            with ThreadPoolExecutor(2) as ex:
                list(ex.map(worker, range(2)))
            self.assertEqual(collect.call_count, 1)
        self.assertEqual(len(queued(c)), 1)
        self.assertEqual(c.budget()['spent'], 72)

    def test_writer_lock_and_whole_argument(self):
        c = self.start()
        with writer(c.root) as locked:
            self.assertTrue(locked)
            self.assertTrue(tick(c)['busy'])
        for argv in [['relative', '{packet}'], [sys.executable, 'prefix{packet}'], [sys.executable]]:
            with self.assertRaises(ValueError):
                validate_wake(argv)

    def test_pending_transfer_and_late_evidence_share_event(self):
        c = self.start()
        c.submit('minimum', ['partial_transfer', 'missing_accounting'])
        c.transport.advance(20)
        first = tick(c, inbox=True)
        p = read_json(c.root / first['packet'])
        self.assertEqual(p['collection_state'], ['pending'])
        acknowledge(c, p['event_ids'], p['claim_token'], 'Receipt of pending transfer')
        second = tick(c, inbox=True)
        p2 = read_json(c.root / second['packet'])
        self.assertEqual(p2['collection_state'], ['collected'])
        self.assertEqual(p2['event_ids'], p['event_ids'])
        self.assertNotEqual(p2['claim_token'], p['claim_token'])
        self.assertEqual(second['budget']['reserved'], 2400)
