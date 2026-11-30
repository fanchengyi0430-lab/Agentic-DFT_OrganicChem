from agentdft.codes.gaussian16.inputs import route_for
from agentdft.gates import evaluate
from agentdft.io import DATA, EXAMPLE, read_json
from tests.sim import test_plan_execution as replay
from tests.support import ProjectCase
from tests.unit import test_general_gates as f


class RelaxedScanTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.plan = read_json(EXAMPLE/'plan.json')
        self.plan.update(pilot='offline', protocol_id='m062x-631gd-6311pgdp-gas-tight', temperature_k=300)
        self.plan['species'][0].update(atoms=['C']*3, bonds=[[1,2],[1,3],[2,3]])
        self.spec = dict(kind='B', atoms=[1,2], steps=1, increment=0.1)
        scan = dict(kind='scan',species='s1',input=dict(type='file',file='ethylene.xyz'),scan=self.spec)
        self.plan['jobs'] = dict(sweep=scan,saddle=dict(kind='ts',species='s1',parent='sweep',input=dict(type='scan_point')))
        self.protocol = read_json(DATA/'references/protocols'/(self.plan['protocol_id']+'.json'))
        self.plan['protocol_revision'] = self.protocol['revision']
        self.route = route_for(scan,self.protocol,self.plan)

    def scan_log(self,end):
        log = (self.route+'\n-----\n'+f.STATE+'The following ModRedundant input section has been read:\n B 1 2 S 1 0.1\n\n')
        for n,x,energy in [(1,1.0,-20.0),(2,end,-19.97)]:
            log += (f.frame(x)+f'SCF Done: E(RHF) = {energy} A.U.\n'
                    +f'Step number 1 out of a maximum of 100 on scan point {n} out of 2\n'
                    +f.TABLE+'Optimization completed.\n -- Stationary point found.\n')
        return (log+f.NORMAL).encode()

    def test_target_and_lead_selection(self):
        ctrl = replay.PlanExecutionTests.open_project(self,self.plan,{'sweep':self.scan_log(1.1)},
                                                      b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        self.ctrl = ctrl
        deck = ctrl.show_job('sweep')['input.gjf']
        self.assertIn('B 1 2 S 1 0.1',deck)
        result = self.finish('sweep')
        self.assertEqual(result.get('verdict'),'PASS',result)
        gate = read_json(self.root/'gates'/(result['attempt']+'.json'))
        self.assertIn('scan_high_point 2',gate['warnings'])
        self.assertEqual(gate['measurements']['highest_energy_points'], [2])
        self.assertNotIn('saddle',ctrl.job_status(ready_only=True)['ready'])
        with self.assertRaisesRegex(ValueError,'unknown scan point'):
            ctrl.select_scan_point('saddle',3,'Review completed')
        reason = self.root/'reason.txt'
        reason.write_text('Start the search from the first frame')
        selected = self.lead('job','select-point','--job','saddle','--point',1,'--reason-file',reason)
        self.assertEqual(selected,dict(job='saddle',point=1,attempt=result['attempt']))
        self.assertIn('saddle',ctrl.job_status(ready_only=True)['ready'])
        self.assertIn('C 1.0 0.0 0.0',ctrl.show_job('saddle')['input.gjf'])

    def test_off_target_point_is_held(self):
        result = evaluate('scan',self.scan_log(1.15),self.plan,self.protocol,
                          roles=dict(route=self.route,scan=dict(self.spec,start=1.0)))
        self.assertEqual(result['disposition'],'HOLD',result['reasons'])
        self.assertIn('scan_coordinate',result['reasons'])
