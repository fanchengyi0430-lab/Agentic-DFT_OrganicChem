"""The standalone helper regression suite also runs with the older interpreter."""
import ast
import base64
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests import ROOT

spec = importlib.util.spec_from_file_location('standalone', ROOT/'src/agentdft/transport/helper.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def site_policy(remote):
    return dict(id='demo', user='demo-user', partition='demo-cpu', module='demo/runtime', revision='demo',
                executable='/demo/program', root_variable='g16root', root_value='/demo/root', profile='/demo/init',
                scratch='/demo/scratch', scratch_policy='node_temp', login_mode='direct', scheduler='slurm',
                remote_root=remote.as_posix()[len(remote.drive):], bounded_charges=True, round_seconds=60,
                overtime_seconds=0, cores_per_unit=1, cores_max=4, minutes_max=30, memory_gb_max=6)


class HelperTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT/'.test-tmp'
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.remote = Path(tmp.name)/'remote'
        self.site = site_policy(self.remote)
        with patch.object(h, 'owner', return_value='demo-user'):
            self.helper = h.Helper(self.site)
        self.r = dict(cores=4, gaussian_gb=4, slurm_gb=6, limit_minutes=10, nodes=1, tasks=1)
        self.attempt = 'a'*32
        self.package = {'job.slurm': h.render_batch(self.site, self.r, self.attempt),
                        'input.gjf': (b'%chk=output.chk\n%nprocshared=4\n%mem=4GB\n'
                                      b'# M062X/6-31G(d) Opt Freq Temperature=298 Pressure=1 Int=ultrafine\n\n'
                                      b'Ethylene pilot minimum\n\n0 1\n' +
                                      b''.join(bytes([c])+b' 0.0 1.0 0.0\n' for c in b'CCHHHH') + b'\n')}
        self.ident = dict(attempt=self.attempt, project='b'*32, intent='c'*32, task='minimum', account=None,
                          owner=self.site['user'], site='demo', workdir='jobs/'+self.attempt, seconds=600, cores=4,
                          resources=self.r, files={k:h.sha(v) for k,v in self.package.items()})

    def submit(self):
        return self.helper.submit(self.ident, {k:base64.b64encode(v).decode() for k,v in self.package.items()})

    def test_rendered_chloride_single_point(self):
        from agentdft.codes.gaussian16.inputs import make_input, xyz_rows
        example = ROOT/'examples/ion-pair'
        plan = json.loads((example/'plan.json').read_bytes())
        protocol = json.loads((ROOT/'references/protocols'/(plan['protocol_id']+'.json')).read_bytes())
        job = plan['jobs']['cl_sp']
        deck = make_input(job,plan,protocol,title='DFT cl_sp',roles={},from_file=True,
                          rows=xyz_rows((example/job['input']['file']).read_bytes()))
        self.assertFalse(h.validate_input(deck,'single_point',plan['resources']))

    def test_scan_records_have_one_bounded_coordinate(self):
        deck = self.package['input.gjf'].replace(b'Opt Freq Temperature=298 Pressure=1', b'Opt=(ModRedundant,CalcFC,MaxCycles=100)')
        for line in (b'B 1 2 S 5 -0.1', b'A 1 2 3 S 10 1.5', b'D 1 2 3 4 S 12 5'):
            h.validate_input(deck + line + b'\n\n', 'scan', self.r)
        for line in (b'B 1 2 3 S 2 1', b'B 1 7 S 2 1', b'A 1 2 2 S 2 1', b'B 1 2 S 2 0',
                     b'B 1 2 S 2 0.1; other', b'B 1 2 F', b'B 1 2 S 2 1\nB 2 3 S 2 1'):
            with self.subTest(record=line), self.assertRaises(ValueError):
                h.validate_input(deck + line + b'\n\n', 'scan', self.r)

    def test_integer_in_any_cartesian_column_rejected_before_intent(self):
        row = b'C 0.0 1.0 0.0'
        for column in (1, 2, 3):
            fields = row.split()
            fields[column] = b'0'
            data = self.package['input.gjf'].replace(row, b' '.join(fields), 1)
            with self.subTest(column=column), self.assertRaisesRegex(ValueError, 'coordinate'):
                h.validate_input(data, 'minimum', self.r)
        h.validate_input(self.package['input.gjf'], 'minimum', self.r)

    def test_general_input_allow_list(self):
        original = self.package['input.gjf']
        for before, after in [(b'Opt Freq', b'Opt External Freq'), (b'0 1', b'@input'),
                              (b'%chk=output.chk', b'%chk=folder/output.chk'), (b'pilot minimum', b'pilot ;'),
                              (b'%mem=4GB', b'%subst=other'), (b'Opt Freq', b'Opt=(Tight,Other) Freq'),
                              (b'0 1', b'--Link1--')]:
            with self.subTest(after=after), self.assertRaises(ValueError):
                h.validate_input(original.replace(before, after), 'minimum', self.r)

    def test_unrestricted_level_is_admitted_only_as_written(self):
        original = self.package['input.gjf']
        h.validate_input(original.replace(b'# M062X/', b'# UM062X/').replace(b'0 1', b'0 2'), 'minimum', self.r)
        for level in (b'# UM062X/6-311+G(d,p) ', b'# UB3LYP/6-31G(d) ', b'# ROM062X/6-31G(d) ', b'# UM062XX/6-31G(d) '):
            with self.subTest(level=level), self.assertRaises(ValueError):
                h.validate_input(original.replace(b'# M062X/6-31G(d) ', level), 'minimum', self.r)

    def test_minimum_grid_routes(self):
        route = '#p M062X/6-31G(d) Opt Freq '
        for grid in ('Int=UltraFine CPHF(Grid=UltraFine)', 'Int=SuperFine CPHF(Grid=UltraFine)'):
            h.validate_route(route+grid, 'minimum', False)
            h.validate_route(route+grid.swapcase(), 'minimum', False)
        for grid in ('Int=SuperFine', 'CPHF(Grid=UltraFine)', 'Int=Fine CPHF(Grid=UltraFine)',
                     'Int=UltraFine CPHF(Grid=UltraFine) CPHF(Grid=UltraFine)',
                     'Int=UltraFine Int=SuperFine CPHF(Grid=UltraFine)',
                     'Int=UltraFine CPHF=(Grid=UltraFine)', 'Int=UltraFine CPHF(Grid=Fine)',
                     'Int=UltraFine CPHF(Grid=UltraFine,Separate)', 'Int(SuperFine) CPHF(Grid=UltraFine)'):
            with self.subTest(grid=grid), self.assertRaises(ValueError):
                h.validate_route(route+grid, 'minimum', False)

    def test_grid_changes_are_specific_to_minima(self):
        for task, level, options, checkpoint in (
            ('transition_state','6-31G(d)','Opt=(TS,Tight) Freq',False),
            ('single_point','6-311+G(d,p)','SP NoSymm',False),
            ('constrained','6-31G(d)','Opt=(ModRedundant) Freq',False),
            ('scan','6-31G(d)','Opt=(ModRedundant)',False),
            ('irc','6-31G(d)','IRC=(RCFC,Forward) Geom=AllCheck Guess=Read',True),
            ('stability','6-31G(d)','SCF=(Tight,MaxCycle=256) Stable Geom=AllCheck Guess=Read',True),
        ):
            route = '#p M062X/'+level+' {} '+options
            h.validate_route(route.format('Int=UltraFine'),task,checkpoint)
            for grid in ('Int=UltraFine CPHF(Grid=UltraFine)', 'Int=SuperFine', 'Int=SuperFine CPHF(Grid=UltraFine)'):
                with self.subTest(task=task, grid=grid), self.assertRaises(ValueError):
                    h.validate_route(route.format(grid),task,checkpoint)

    def test_checkpoint_copy_bound_to_project_and_inventory(self):
        with patch.object(h.subprocess, 'run', return_value=subprocess.CompletedProcess([],0,b'981',b'')):
            self.submit()
            parent = self.helper.folder(self.ident)
            (parent / 'output.chk').write_bytes(b'checkpoint bytes')
            checkpoint = h.file_hash(parent / 'output.chk')
            (parent / 'inventory.json').write_text(json.dumps({'output.chk': {'sha256': checkpoint}}))
            self.ident.update(attempt='d'*32, workdir='jobs/'+'d'*32, task='irc', parent_attempt=self.attempt,
                              parent_checkpoint_sha256=checkpoint, project='e'*32)
            self.package['input.gjf'] = (b'%chk=output.chk\n%oldchk=parent.chk\n%nprocshared=4\n%mem=4GB\n'
                b'#p M062X/6-31G(d) Int=UltraFine SCF=(Tight,MaxCycle=256) '
                b'IRC=(RCFC,Forward,MaxPoints=80,StepSize=10) Geom=AllCheck Guess=Read\n\n')
            self.package['job.slurm'] = h.render_batch(self.site,self.r,self.ident['attempt'])
            self.ident['files'] = {k:h.sha(v) for k,v in self.package.items()}
            with self.assertRaisesRegex(ValueError, 'foreign parent'):
                self.submit()
            self.ident['project'] = 'b'*32
            self.submit()
            folder = self.helper.folder(self.ident)
            self.assertEqual((folder/'parent.chk').read_bytes(), b'checkpoint bytes')
            self.assertIn(checkpoint+'  parent.chk', (folder/'package.sha256').read_text())

    def test_helper_grammar_and_frames(self):
        ast.parse(Path(h.__file__).read_text('utf-8'), feature_version=(3, 6))
        blob = bytes(range(256))
        self.assertEqual(h.read_frame(io.BytesIO(h.frame(blob))), blob)
        for raw, error in [(b'\xff'*4, ValueError), (h.frame(blob)[:-1], EOFError)]:
            with self.assertRaises(error):
                h.read_frame(io.BytesIO(raw))

    def test_rejects_untyped_scripts_and_paths(self):
        for key,value in [('attempt','../../elsewhere'),('workdir','../jobs'),('owner','foreign')]:
            with self.assertRaises(ValueError):
                self.helper.folder(dict(self.ident, **{key:value}))
        for key in self.package:
            original = self.package[key]
            self.package[key] += b'echo unreviewed\n'
            self.ident['files'][key] = h.sha(self.package[key])
            with self.assertRaises(ValueError):
                self.submit()
            self.package[key] = original
            self.ident['files'][key] = h.sha(original)
        self.assertFalse((self.remote/'jobs').exists())
        with self.assertRaises(ValueError):
            self.helper.dispatch({'op':'command','identity':self.ident})

    def test_idempotency_receipt_identity_and_accounting(self):
        with patch.object(h.subprocess, 'run', return_value=subprocess.CompletedProcess([],0,b'781;demo\n',b'')) as call:
            self.assertEqual(self.submit()['scheduler_id'], '781')
            self.assertEqual(call.call_count, 1)
            self.assertFalse(any(k.startswith('SBATCH_') for k in call.call_args.kwargs['env']))
        name = self.helper.marker(self.ident)
        prefix = '|'.join(('781','demo-user','default','demo-cpu',name,self.site['remote_root']+'/'+self.ident['workdir']))
        with patch.object(h,'run',side_effect=[prefix+'|RUNNING','']):
            self.assertEqual(self.submit()['state'], 'RUNNING')
        with patch.object(h,'run',side_effect=[prefix.replace('demo-user','foreign')+'|RUNNING','']):
            with self.assertRaisesRegex(ValueError,'identity conflict'):
                self.helper.dispatch(dict(op='cancel',identity=self.ident,scheduler_id='781',reason='test'))
        with patch.object(h,'run',side_effect=['',prefix+'|CANCELLED|4||0:0']):
            self.assertIsNone(self.helper.status(self.ident)['accounting'])
        with patch.object(h,'run',side_effect=['',prefix+'|FAILED|4|19|1:0']):
            self.assertEqual(self.helper.status(self.ident)['accounting'],dict(cores=4,elapsed=19))

    def test_lost_scheduler_response_holds_intent(self):
        with patch.object(h.subprocess,'run',side_effect=subprocess.TimeoutExpired('sbatch',1)):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.submit()
        with patch.object(h,'run',return_value=''):
            self.assertEqual(self.submit()['state'],'UNCERTAIN')

    def test_configured_account_must_match_both_rows(self):
        self.site['account'] = self.ident['account'] = 'demo-account'
        self.package['job.slurm'] = h.render_batch(self.site, self.r, self.attempt)
        self.ident['files']['job.slurm'] = h.sha(self.package['job.slurm'])
        with patch.object(h.subprocess, 'run', return_value=subprocess.CompletedProcess([],0,b'829',b'')):
            self.submit()
        prefix = '|'.join(('829', 'demo-user', 'demo-account', 'demo-cpu', self.helper.marker(self.ident),
                           self.site['remote_root'] + '/' + self.ident['workdir']))
        rows = [prefix+'|PENDING', prefix+'|PENDING|4|0|0:0']
        with patch.object(h, 'run', side_effect=rows):
            self.assertEqual(self.helper.status(self.ident)['state'], 'PENDING')
        for n in range(2):
            wrong = rows[:]
            wrong[n] = wrong[n].replace('demo-account', '')
            with patch.object(h, 'run', side_effect=wrong), self.assertRaisesRegex(ValueError, 'account'):
                self.helper.status(self.ident)

    def test_queue_and_history_identity(self):
        with patch.object(h.subprocess, 'run', side_effect=subprocess.TimeoutExpired('sbatch', 1)):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.submit()
        path = self.site['remote_root'] + '/' + self.ident['workdir']
        queue = ['829', 'demo-user', '(null)', 'demo-cpu', self.helper.marker(self.ident), path, 'RUNNING']
        history = queue[:] + ['4','0','0:0']
        history[2] = ''
        with patch.object(h, 'run', side_effect=['|'.join(queue), '|'.join(history)]):
            self.assertEqual(self.helper.status(self.ident)['state'], 'RUNNING')
        for column, label in [(0, 'job number'), (4, 'job name'), (5, 'working directory')]:
            mismatch = history[:]
            mismatch[column] += '1'
            with self.subTest(column=label), patch.object(h, 'run', side_effect=['|'.join(queue), '|'.join(mismatch)]):
                with self.assertRaisesRegex(ValueError, label):
                    self.helper.status(self.ident)


    def test_existing_helper_must_match_before_serving(self):
        source = Path(h.__file__).read_bytes()
        config = dict(site=self.site, serve=False)
        with patch.object(h, 'owner', return_value='demo-user'):
            installed = h.install(source, config)
            installed.write_bytes(source.replace(b'Gaussian', b'BadBytes', 1))
            raw = h.frame(json.dumps(config).encode())
            with self.assertRaisesRegex(ValueError, 'installed helper'):
                h.bootstrap(source, io.BytesIO(raw), io.BytesIO())

    def test_reconcile_without_receipt_and_reject_duplicate_allocations(self):
        with patch.object(h.subprocess, 'run', side_effect=subprocess.TimeoutExpired('sbatch', 1)):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.submit()
        name = self.helper.marker(self.ident)
        prefix = '|'.join(('829', 'demo-user', 'default', 'demo-cpu', name,
                           self.site['remote_root'] + '/' + self.ident['workdir']))
        record = prefix + '|FAILED|4|23|1:0'
        with patch.object(h, 'run', side_effect=['', record]) as queries:
            self.assertEqual(self.helper.status(self.ident)['scheduler_id'], '829')
            self.assertTrue(all(name in call.args[0] for call in queries.call_args_list))
        with patch.object(h, 'run', side_effect=['', record + '\n' + record]):
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                self.helper.status(self.ident)
