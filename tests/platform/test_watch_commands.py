import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import plistlib
import shlex
import subprocess
from unittest.mock import patch

from agentdft import cli
from agentdft.watch import tick
from agentdft.watch.registration import registration
from agentdft.watch.status import status
from tests.support import ProjectCase


class WatchCommands(ProjectCase):
    def setUp(self):
        super().setUp()
        self.start()
        self.os_call = self.enterContext(patch('agentdft.watch.registration.run_scheduler'))
        self.outcome(0)

    def outcome(self, code, error=''):
        self.os_call.return_value = subprocess.CompletedProcess([],code,'',error)

    def test_platform_commands(self):
        label = 'org.agentdft.watch.'+self.ctrl.project
        for platform in ('win32','darwin'):
            opts = dict(platform=platform,home=self.root.parent,uid=501)
            plist = self.root.parent/'Library/LaunchAgents'/(label+'.plist')
            expected = ([['schtasks','/Create','/TN',label,'/XML',str(self.root/'watch/watch-task.xml')],
                         ['schtasks','/Query','/TN',label],['schtasks','/Delete','/TN',label,'/F']] if platform=='win32' else
                        [['launchctl','bootstrap','gui/501',str(plist)],['launchctl','print','gui/501/'+label],
                         ['launchctl','bootout','gui/501/'+label]])
            for action,argv in zip(('install','status','uninstall'),expected):
                with self.subTest(platform=platform,action=action):
                    result = registration(self.ctrl,action,**opts,wake=True,max_running=2,lease_seconds=90)
                    self.os_call.assert_called_with(argv)
                    self.assertEqual(result['registered'],action!='uninstall')
                    if platform=='darwin' and action=='install':
                        self.assertEqual(plist.read_bytes(),(self.root/'watch/watch-agent.plist').read_bytes())
                        self.assertEqual(plistlib.loads(plist.read_bytes())['ProgramArguments'][-5:],
                                         ['--wake','--lease-seconds','90','--max-running','2'])
            self.assertFalse(plist.exists())
        for platform,code,reason in [('win32',1,'ERROR: The system cannot find the file specified.'),('darwin',113,'')]:
            self.outcome(code,reason)
            for action in ('status','uninstall'):
                self.assertIs(registration(self.ctrl,action,platform=platform,uid=501,home=self.root.parent)['registered'],False)

    def test_failure_exit_and_fallback(self):
        self.outcome(1,'Access is denied.')
        for platform in ('win32','darwin'):
            def local(ctrl,action,**opts):
                return registration(ctrl,action,platform=platform,uid=501,home=self.root.parent,**opts)
            with patch('agentdft.cli.registration',local):
                for action in ('install','uninstall'):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(cli.main(['watch',action,'--project',str(self.root)]),3)
                    argv = self.os_call.call_args.args[0]
                    expected = subprocess.list2cmdline(argv) if platform=='win32' else shlex.join(argv)
                    if platform=='darwin' and action=='uninstall':
                        plist = self.root.parent/'Library/LaunchAgents'/('org.agentdft.watch.'+self.ctrl.project+'.plist')
                        expected += ' && '+shlex.join(['rm','-f',str(plist)])
                    self.assertEqual(out.getvalue().splitlines()[-2:],
                                     ['The watcher is '+('still' if action=='uninstall' else 'not')+' registered. Run this in your own terminal:',expected])
                self.assertEqual(self.command('watch','status')['registered'],'unknown')

    def test_report_after_review_of_an_incomplete_table(self):
        f = self.root.parent/'answer.txt'
        f.write_text('The energy table is incomplete.')
        self.command('review-table','--answer','cannot-tell','--reason-file',f)
        first = tick(self.ctrl)['published']
        self.assertIn('CANNOT TELL',(self.root/'results/report.md').read_text(encoding='utf8'))
        self.finish('minimum')
        self.finish('single_point')
        self.assertNotIn('published',tick(self.ctrl))
        self.command('review-table','--answer','cannot-tell','--reason-file',f)
        self.assertNotEqual(tick(self.ctrl)['published']['table_sha256'],first['table_sha256'])
        self.assertNotIn('published',tick(self.ctrl))

    def test_tick_status_and_review_publication(self):
        attr = dict(registered=False,task_name='test')
        fresh = status(self.ctrl,attr)
        self.assertIn('not registered',fresh['advice'])
        self.assertIsNone(fresh['last_tick'])
        path = self.root/'watch/tick.log'
        path.write_text(json.dumps(dict(time='2000-01-01T00:00:00+00:00',observations=0))+'\n')
        self.assertIn('has not run since',status(self.ctrl,dict(attr,registered=True))['advice'])
        attempt = self.ctrl.submit('minimum')['attempt']
        with self.assertRaisesRegex(ValueError,'not collected'):
            self.ctrl.check_gate(attempt,'pinned')
        self.ctrl.transport.advance(60)
        tick(self.ctrl)
        self.finish('single_point')
        self.assertEqual(status(self.ctrl,attr)['last_successful_observation']['result']['attempt'],attempt)
        f = self.root.parent/'answer.txt'
        f.write_text('Review the current table.')
        for answer in ('disagree','cannot-tell','agree'):
            self.command('review-table','--answer',answer,'--reason-file',f)
            if answer=='disagree':
                with self.ctrl.ledger.transaction() as db:
                    db.execute('UPDATE events SET launched=1,expires=?',(self.ctrl.transport.now+60,))
                self.assertNotIn('published',tick(self.ctrl))
                self.ctrl.transport.advance(120)
            result = tick(self.ctrl)
            self.assertIn('published',result)
            self.assertIn(answer.upper().replace('-',' '),(self.root/'results/report.md').read_text(encoding='utf8'))
            self.assertTrue((self.root/'results/energy-diagram.svg').is_file())
            self.assertNotIn('published',tick(self.ctrl))
        # A lead can publish first. A later tick leaves the publication alone.
        self.command('review-table','--answer','disagree','--reason-file',f)
        tick_result = status(self.ctrl,attr)
        self.assertFalse(tick_result['finished'])
        self.command('report')
        with patch('agentdft.report.write',side_effect=AssertionError), patch('agentdft.report.project_diagram',side_effect=AssertionError):
            self.assertNotIn('published',tick(self.ctrl))
        self.assertTrue(status(self.ctrl,attr)['finished'])
        advice = status(self.ctrl,dict(attr,registered=True))['advice']
        self.assertIn('dft watch uninstall',advice)
        self.assertEqual(sum(json.loads(line).get('notice')==advice for line in path.read_bytes().splitlines()),1)
        with self.ctrl.ledger.reading() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE state='finished'").fetchone()[0],1)
        from agentdft.watch.status import project_table
        with patch('agentdft.watch.status.project_table', wraps=project_table) as assemble:
            tick(self.ctrl)
            assemble.assert_not_called()
            with self.ctrl.ledger.transaction() as db:
                self.ctrl.ledger.decision(db,'lead','Completion note',[],'record','Checked publication','project','finished')
            tick(self.ctrl)
            assemble.assert_called_once()
            tick(self.ctrl)
            assemble.assert_called_once()
        self.os_call.assert_not_called()

    def test_start_statistics_cover_only_the_last_day(self):
        attr = dict(registered=False)
        interval = 'longest_start_interval_seconds_24h'
        held = 'starts_lock_held_24h'
        fresh = status(self.ctrl, attr)
        self.assertNotIn(interval, fresh)
        self.assertNotIn(held, fresh)
        now = datetime.now(timezone.utc)
        path = self.root/'watch/tick-starts.log'
        records = [(90000, 'started'), (90000, 'lock held'), (300, 'started'),
                   (161, 'started'), (161, 'lock held'), (101, 'started')]
        path.write_text(''.join(json.dumps(dict(time=(now-timedelta(seconds=age)).isoformat(),
                                                pid=1,event=event))+'\n' for age,event in records))
        result = self.command('watch','status')
        self.assertEqual((result[interval], result[held]), (139, 1))
