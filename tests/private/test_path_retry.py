"""Replay a local corrector stop through collection, decision and submission."""
from agentdft.io import DATA, read_json
from tests.sim import test_plan_execution, test_radical_closure_example
from tests.support import ProjectCase


class RecordedPathRetry(ProjectCase):
    def test_forward_corrector_stop_uses_the_transition_state_checkpoint(self):
        gates = list((DATA/'private-fixtures').glob('*/irc_f-gate.json'))
        if not gates:
            self.skipTest('Requires local path, input and check fixtures.')
        self.assertEqual(len(gates), 1)
        folder = gates[0].parent
        recorded = read_json(gates[0])
        # The local fixture supplies the failed direction. The qualified TS and both
        # distinct checkpoint files come from the offline doublet simulation.
        plan, _, logs, _ = test_radical_closure_example.MadeUpSpinEvidence.made_up_logs(self)
        for key, direction in [('forward','Forward'), ('reverse','Reverse')]:
            plan['jobs'][key] = dict(kind='irc', species='s1', parent='s',
                                     input=dict(type='checkpoint',direction=direction),
                                     roles=plan['jobs']['s']['roles'])
        logs['forward'] = (folder/'irc_f-output.log').read_bytes()
        self.ctrl = test_plan_execution.PlanExecutionTests.open_project(
            self,plan,logs,b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        parent = self.finish('s')
        self.assertEqual(parent['verdict'],'PASS')
        original = b'IRC=(RCFC,Forward,MaxPoints=80,StepSize=10)'
        self.assertTrue(original in (folder/'irc_f-input.gjf').read_bytes())
        self.assertIn(original.decode(),self.ctrl.show_job('forward')['input.gjf'])
        failed = self.finish('forward',['job_fails'])['attempt']
        check = read_json(self.root/'gates'/(failed+'.json'))
        for evidence in (check, recorded):
            self.assertEqual((evidence['disposition'], evidence['retry_code']),('RETRY','irc_direction'))
            completion, = [c for c in evidence['checks'] if c['check'].endswith(' direction completed')]
            self.assertEqual(completion['value']['points'],[9])
        self.ctrl.decide(failed,'irc','retry','The completed points support a shorter step.')
        retry = self.ctrl.submit('forward')['attempt']
        deck = (self.root/'runs'/retry/'input.gjf').read_text(encoding='ascii')
        self.assertIn('IRC=(RCFC,Forward,MaxPoints=40,StepSize=5)',deck)
        self.assertIn('%oldchk=parent.chk',deck)
        jobs = self.ctrl.transport.remote/'jobs'
        checkpoint = (jobs/retry/'parent.chk').read_bytes()
        self.assertEqual(checkpoint,(jobs/parent['attempt']/'output.chk').read_bytes())
        self.assertNotEqual(checkpoint,(jobs/failed/'output.chk').read_bytes())
