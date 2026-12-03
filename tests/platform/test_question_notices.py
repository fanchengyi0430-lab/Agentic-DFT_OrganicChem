import json
import os
import plistlib
import subprocess
import sys
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft.controller import Controller
from agentdft.controller.questions import chemistry, show
from agentdft.io import read_json
from agentdft.watch import notices, tick
from agentdft.watch.status import status
from tests.support import ProjectCase


class QuestionNotices(ProjectCase):
    def setUp(self):
        super().setUp()
        self.start()
        self.enterContext(patch.dict(os.environ, AGENTDFT_NOTICE='on', SystemRoot='SYSTEM'))
        self.enterContext(patch.object(notices.sys, 'platform', 'win32'))
        self.capture = self.root.parent/'delivery'
        self.capture.mkdir()
        program = self.root.parent/'capture.py'
        program.write_text("""import json, os, sys, tempfile
with tempfile.NamedTemporaryFile(mode='w', dir=sys.argv[1], encoding='utf8', delete=False) as stream:
    print(json.dumps([os.getenv('AGENTDFT_NOTICE_TITLE'), os.getenv('AGENTDFT_NOTICE_BODY'), sys.argv[2:]]), file=stream)
""")
        build = notices.notice_command

        def fake(platform, title, body):
            argv, env = build(platform, title, body)
            return [sys.executable, '-B', str(program), str(self.capture), *argv[1:]], env

        self.command_builder = self.enterContext(patch.object(notices, 'notice_command', side_effect=fake))

    def open_question(self):
        return chemistry(self.ctrl, ['minimum'], 'Private findings stay in the project.',
                         ['Continue\nWithin the cap.'])['question']

    def deliveries(self):
        return [read_json(p) for p in self.capture.iterdir()]

    def test_open_questions_once_across_ticks_and_restarts(self):
        answered = self.open_question()
        file = self.root/'answer.txt'
        file.write_text(next(line for line in show(self.ctrl, answered).splitlines() if line.startswith('I choose')))
        self.command('escalation','answer','--id',answered,'--user-confirmation-file',file)
        first, second = self.open_question(), self.open_question()
        expected = [dict(question=q, state='shown') for q in (first, second)]
        self.assertEqual(tick(self.ctrl)['question_notices'], expected)
        self.assertEqual(json.loads((self.root/'watch/tick.log').read_bytes().splitlines()[-1])['question_notices'], expected)
        for _ in range(3):
            self.assertNotIn('question_notices', tick(Controller(self.root)))
        self.assertEqual(set(read_json(self.root/'watch/notices.json')), {str(first), str(second)})
        self.assertEqual(len(self.deliveries()), 2)
        for title, body, argv in self.deliveries():
            self.assertEqual(title, notices.TITLE)
            self.assertIn(self.root.name, body)
            self.assertIn('chemistry: Question for the user', body)
            self.assertIn('Run: dft status --project', body)
            self.assertNotIn(str(self.root.parent), body)
            self.assertNotIn('Private findings', body)

    def test_literal_title_reaches_the_notifier(self):
        # Existing opening titles are one line. Even a future title with a line break is data.
        title = """Choose "one" & <two>
'more' """ + 'x'*130
        def open_with_title():
            with self.ctrl.ledger.transaction() as db:
                key = self.ctrl.ledger.decision(db,'lead',title,[dict(roots=[], jobs=[], steps=[], choices=[])],
                                                'escalate','Private evidence.',self.ctrl.project,'wait for the user')
                db.execute("INSERT INTO events(state,question) VALUES('chemistry',?)", (key,))
        open_with_title()
        tick(self.ctrl)
        (heading, body, argv), = self.deliveries()
        self.assertEqual(heading, notices.TITLE)
        self.assertIn('chemistry: '+title[:120]+'\nRun:', body)
        self.assertEqual(argv, ['-NoProfile','-NonInteractive','-WindowStyle','Hidden','-Command',notices.POWERSHELL])
        self.assertNotIn(title[:16], ' '.join(argv))
        with patch.object(notices.sys, 'platform', 'darwin'):
            open_with_title()
            tick(self.ctrl)
        argv, = [args for _, _, args in self.deliveries() if args[0]=='-e']
        self.assertEqual(argv[:3], ['-e', notices.APPLESCRIPT, notices.TITLE])
        self.assertIn('chemistry: '+title[:120]+'\nRun:', argv[3])

    def test_failed_delivery_retries_then_stops(self):
        q = self.open_question()
        self.command_builder.side_effect = lambda *args: ([sys.executable, '-c', 'raise SystemExit(7)'], None)
        for attempt in range(1, 4):
            result = tick(Controller(self.root))
            self.assertFalse(result['busy'])
            self.assertNotIn('error', result)
            self.assertEqual(result['question_notices'], [dict(question=q, state='failed', reason='exit status 7')])
            self.assertEqual(read_json(self.root/'watch/notices.json')[str(q)]['attempts'], attempt)
        self.assertNotIn('question_notices', tick(self.ctrl))
        self.assertEqual(self.command_builder.call_count, 3)
        self.assertEqual(status(self.ctrl, dict(registered=True))['failed_notices'],
                         [dict(question=q, attempts=3, reason='exit status 7')])

    def test_missing_and_timed_out_programs_leave_collection_intact(self):
        attempt = self.ctrl.submit('minimum')['attempt']
        self.ctrl.transport.advance(20)
        q = self.open_question()
        self.command_builder.side_effect = lambda *args: ([str(self.root/'absent')], None)
        result = tick(self.ctrl)
        self.assertEqual(result['question_notices'][0]['reason'], 'notifier unavailable')
        self.assertTrue(any(e.get('attempt')==attempt and e['collected'] for e in result['events']))
        self.command_builder.side_effect = lambda *args: ([sys.executable, '-c', 'import time; time.sleep(5)'], None)
        with patch.object(notices, 'TIMEOUT', .1):
            self.assertEqual(tick(self.ctrl)['question_notices'], [dict(question=q, state='failed', reason='timed out')])
        self.command_builder.side_effect = lambda *args: ([sys.executable, '-c', 'pass'], None)
        self.assertEqual(tick(self.ctrl)['question_notices'], [dict(question=q, state='shown')])
        self.assertFalse(status(self.ctrl, dict(registered=True))['failed_notices'])

    def test_switches_and_unsupported_platform(self):
        q = self.open_question()
        off = [dict(question=q, state='off')]
        self.assertEqual(self.command('watch','tick','--no-notice')['question_notices'], off)
        with patch.dict(os.environ, AGENTDFT_NOTICE='off'):
            self.assertEqual(tick(self.ctrl)['question_notices'], off)
            self.assertEqual(status(self.ctrl, dict(registered=True))['desktop_notices'], 'off')
        with patch.object(notices.sys, 'platform', 'linux'):
            self.assertEqual(tick(self.ctrl)['question_notices'], off)
        self.command_builder.assert_not_called()
        self.assertIn('question_notices', tick(self.ctrl))

    def test_install_writes_both_definitions_and_reports_the_setting(self):
        with patch('agentdft.watch.registration.run_scheduler', return_value=subprocess.CompletedProcess([],0,'','')):
            for options, setting in [(('--no-notice',), 'off'), ((), 'on')]:
                self.command('watch','install',*options)
                folder = self.root/'watch'
                win = ElementTree.parse(folder/'watch-task.xml').findtext('.//{*}Arguments')
                mac = plistlib.loads((folder/'watch-agent.plist').read_bytes())['ProgramArguments']
                for args in (win.split(), mac):
                    self.assertEqual('--no-notice' in args, bool(options))
                self.assertEqual(self.command('watch','status')['desktop_notices'], setting)

    def test_restart_after_an_unconfirmed_handoff(self):
        q = self.open_question()
        path = self.root/'watch/notices.json'
        path.write_text(json.dumps({str(q): dict(state='sending', attempts=1, time='earlier tick')}))
        self.assertEqual(status(self.ctrl, dict(registered=True))['failed_notices'],
                         [dict(question=q, attempts=1, reason='delivery not confirmed')])
        # The interrupted delivery is tried again and counts as an attempt.
        self.assertEqual(tick(Controller(self.root))['question_notices'], [dict(question=q, state='shown')])
        self.assertEqual(self.command_builder.call_count, 1)
        self.assertEqual(read_json(path)[str(q)]['attempts'], 2)
        self.assertFalse(status(self.ctrl, dict(registered=True))['failed_notices'])
        # Three interrupted deliveries end the attempts.
        path.write_text(json.dumps({str(q): dict(state='sending', attempts=3, time='earlier tick')}))
        self.assertNotIn('question_notices', tick(Controller(self.root)))
        self.assertEqual(self.command_builder.call_count, 1)
