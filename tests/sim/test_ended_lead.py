from datetime import datetime, timedelta, timezone
import json
from subprocess import CompletedProcess
import sys
from unittest.mock import Mock, patch

from agentdft.controller import Controller
from agentdft.io import read_json
from agentdft.watch import acknowledge, tick
from agentdft.watch.stopped import stop_progress
from tests.support import ProjectCase


class EndedLead(ProjectCase):
    def setUp(self):
        super().setUp()
        self.start()
        self.finish('minimum')
        self.wake = [sys.executable, '{packet}']
        self.probe = Mock(return_value='ended')
        self.enterContext(patch('agentdft.watch.subprocess.run', return_value=CompletedProcess([], 0, '', '')))
        self.first = self.launch()

    def launch(self):
        result = self.check()
        self.assertEqual(result['wake'], 'launched')
        path = self.root/result['packet']
        self.receipt = path.with_suffix('.launch.json')
        self.write_receipt(age=61)
        return read_json(path)

    def write_receipt(self, age):
        stamp = datetime.now(timezone.utc) - timedelta(seconds=age)
        self.receipt.write_text(json.dumps(dict(pid=42, program=sys.executable, time=stamp.isoformat())))

    def check(self):
        return tick(self.ctrl, self.wake, lead_probe=self.probe)

    def claim(self):
        with self.ctrl.ledger.reading() as db:
            return tuple(db.execute('SELECT launched,token,expires,deliveries FROM events WHERE id=?',
                                    (self.first['event_ids'][0],)).fetchone())

    def test_ended_lead_is_released_and_woken_again(self):
        with self.ctrl.ledger.reading() as db:
            progress = stop_progress(db)
        result = tick(self.ctrl, lead_probe=self.probe)  # Observation alone handles the ended claim.
        ended = dict(token=self.first['claim_token'], pid=42)
        self.assertEqual(result['lead_ended'], ended)
        self.assertEqual(json.loads((self.root/'watch/tick.log').read_bytes().splitlines()[-1])['lead_ended'], ended)
        self.assertEqual(self.claim(), (0, None, self.ctrl.transport.now+60, 1))
        with self.ctrl.ledger.reading() as db:
            self.assertEqual(stop_progress(db), progress)
        with self.assertRaisesRegex(ValueError, 'invalid event claim'):
            acknowledge(self.ctrl, self.first['event_ids'], self.first['claim_token'], 'Too late.')
        self.ctrl.transport.advance(59)
        self.assertNotIn('packet', self.check())
        self.ctrl.transport.advance(1)
        self.ctrl = Controller(self.root)
        second = self.launch()
        self.assertEqual(second['event_ids'], self.first['event_ids'])
        self.assertNotEqual(second['claim_token'], self.first['claim_token'])
        self.assertEqual(self.claim()[3], 2)

    def test_reused_pid_is_an_ended_lead(self):
        self.probe.return_value = 'another process'
        self.assertIn('lead_ended', self.check())
        (pid, launched), = [call.args for call in self.probe.call_args_list]
        self.assertEqual(pid, 42)
        self.assertEqual(launched.isoformat(), read_json(self.receipt)['time'])
        self.assertEqual(self.claim()[:2], (0, None))

    def test_receipt_without_a_program_is_still_checked(self):
        stamp = datetime.now(timezone.utc) - timedelta(seconds=61)
        self.receipt.write_text(json.dumps(dict(pid=42, time=stamp.isoformat())))
        self.assertIn('lead_ended', self.check())

    def test_mixed_claim_backs_off_per_event_and_holds_together_on_third_delivery(self):
        self.check()
        self.finish('single_point')
        self.ctrl.transport.advance(60)
        self.assertEqual(len(self.launch()['event_ids']), 2)
        self.check()
        with self.ctrl.ledger.reading() as db:
            waits = list(map(tuple, db.execute(
                'SELECT deliveries,expires-? FROM events ORDER BY id', (self.ctrl.transport.now,))))
        self.assertEqual(waits, [(2, 120), (1, 60)])
        self.ctrl.transport.advance(120)
        packet = self.launch()
        self.assertIn('lead_question', self.check())
        with self.ctrl.ledger.reading() as db:
            held = list(map(tuple,db.execute(
                'SELECT deliveries,launched FROM events WHERE token=? ORDER BY id', (packet['claim_token'],))))
        self.assertEqual(held, [(3, 1), (2, 1)])

    def test_alive_or_inconclusive_probe_preserves_claim(self):
        claim = self.claim()
        for state, failure in [('alive', None), ('unknown', None), (None, RuntimeError('cannot inspect'))]:
            self.probe.return_value, self.probe.side_effect = state, failure
            result = self.check()
            self.assertNotIn('lead_ended', result)
            self.assertNotIn('packet', result)
            self.assertEqual(self.claim(), claim)
        self.assertEqual(self.probe.call_count, 3)

    def test_missing_young_or_unreadable_receipt_preserves_claim(self):
        claim = self.claim()
        self.write_receipt(age=10)
        self.assertNotIn('packet', self.check())
        self.receipt.unlink()
        self.assertNotIn('packet', self.check())
        self.receipt.write_text('{')
        self.assertNotIn('packet', self.check())
        self.probe.assert_not_called()
        self.assertEqual(self.claim(), claim)

    def third_end(self):
        for delay in (60, 120):
            self.assertIn('lead_ended', self.check())
            self.assertEqual(self.claim()[2], self.ctrl.transport.now+delay)
            self.ctrl.transport.advance(delay)
            self.launch()
        original = self.claim()
        result = self.check()
        self.assertEqual(self.claim(), original)
        self.assertNotIn('packet', result)
        return result['lead_question']

    def test_third_end_opens_one_question_and_answer_retries(self):
        number = self.third_end()
        self.ctrl = Controller(self.root)
        for _ in range(5):
            result = self.check()
            self.assertNotIn('packet', result)
            self.assertNotIn('lead_question', result)
            self.assertNotIn('stopped_question', result)
        question, = self.command('status')['questions']
        self.assertEqual((question['id'], question['kind'], question['state']), (number, 'lead', 'open'))
        notice = self.command('watch','status')['stopped_notice']
        self.assertIn(str(number), notice)
        self.assertIn('signed in', notice)
        line = self.answer(number)
        again = self.launch()
        self.assertEqual(again['attempt_ids'], self.first['attempt_ids'])
        event, = again['answer_events']
        self.assertEqual((event['question'], event['answer']), (number, line))
        self.assertEqual(self.claim()[3], 4)

    def answer(self, number):
        answer = self.root/'choice.txt'
        from agentdft.controller.questions import show
        line, = [s for s in show(self.ctrl,number).splitlines() if s.startswith('I choose')]
        answer.write_text(line)
        self.command('escalation','answer','--id',number,'--user-confirmation-file',answer)
        return line

    def test_unanswered_third_end_keeps_ordinary_expiry(self):
        number = self.third_end()
        self.ctrl.transport.advance(3600)
        self.assertNotIn('packet', self.check())
        self.assertEqual(self.claim()[:2], (0, None))
        self.ctrl.transport.advance(8)
        self.assertEqual(self.launch()['event_ids'], self.first['event_ids'])
        self.assertNotIn('lead_question', self.check())
        self.assertEqual(len(self.command('status')['questions']), 1)
        self.answer(number)
        self.probe.return_value = 'alive'
        self.assertNotIn('packet', self.check())  # An answer cannot displace a live successor.
        self.probe.return_value = 'ended'
        self.assertEqual(self.launch()['answer_events'][0]['question'], number)
        self.assertEqual(len(self.command('status')['questions']), 1)
