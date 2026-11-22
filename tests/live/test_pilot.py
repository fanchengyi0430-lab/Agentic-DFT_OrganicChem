"""Exercise the source launcher with isolated private settings and real helper processes."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from agentdft.site.onboarding import named
from tests import ROOT
from tests.live.test_helper import site_policy
from tests.support import ProjectCase


class LauncherCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.remote = self.root.parent/'remote'
        self.remote.mkdir(mode=0o700)
        self.settings = self.root.parent/'settings'
        env = patch.dict(os.environ, DFT_SETTINGS_DIR=str(self.settings), DFT_FAKE_ROOT=str(self.remote))
        env.start()
        self.addCleanup(env.stop)
        self.profile = self.root.parent/'supplied.toml'

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable,'-B',str(ROOT/'dft'),*map(str,args)], capture_output=True, timeout=180)
        self.assertEqual(result.returncode, 0 if ok else 1, (result.stdout, result.stderr))
        value = json.loads(result.stdout)
        self.assertEqual(value['ok'], ok)
        return value['result'] if 'result' in value else value['error']

    def setup_site(self, mode):
        keytype = b'ssh-ed25519'
        key = len(keytype).to_bytes(4,'big') + keytype + (32).to_bytes(4,'big') + bytes(range(32))
        values = dict(site_policy(self.remote), login_mode=mode, cores_per_unit=4, host='offline.invalid', port=2222,
                      host_key='ssh-ed25519 '+base64.b64encode(key).decode(),
                      fingerprint='SHA256:'+base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip('='),
                      ssh_argv=[sys.executable, '-B', str(ROOT/'tests/live/standin.py')], pilot_status='pending')
        self.profile.write_bytes(''.join(k+' = '+json.dumps(v)+'\n' for k,v in values.items()).encode())
        self.cli('site','onboard','--site','demo','--file',self.profile)

    def initialize(self, *options):
        plan = self.cli('project','init','--site','demo','--project',self.root,*options)
        self.cli('cluster','submit','--project',self.root,'--task','minimum',ok=False)
        consent = self.root.parent/'consent.txt'
        consent.write_bytes(plan['required_confirmation'].encode())
        self.cli('plan','approve','--project',self.root,'--user-confirmation-file',consent,'--cap-core-hours',4)

    def pilot(self, *options, step_limit=False):
        self.assertTrue(self.cli('cluster','preflight','--site','demo')['scheduler_visible'])
        self.initialize(*options)

        def decide(attempt, gate, kind, reason):
            note = self.root.parent / 'reason.txt'
            note.write_text(reason, encoding='utf-8')
            return self.cli('decide', '--project', self.root, '--attempt', attempt, '--verdict', gate,
                            '--kind', kind, '--reason-file', note)

        failed = self.cli('cluster','submit','--project',self.root,'--task','minimum')['attempt']
        job = self.remote/'jobs'/failed
        if step_limit:
            log = job/'output.log'
            log.write_bytes(log.read_bytes().split(b'Stationary point found.')[0] + b'Number of steps exceeded\n')
        else:
            (job/'output.log').write_bytes(b' Error termination of stand-in job.\n')
        (job/'completion.exit').write_bytes(b'1\n')
        (self.remote/'finished').touch()
        self.assertEqual(self.cli('cluster','collect','--project',self.root,'--attempt',failed)['verdict'],
                         'RETRY' if step_limit else 'HOLD')
        self.assertEqual(self.cli('cluster','submit','--project',self.root,'--task','minimum')['attempt'], failed)
        if not step_limit:
            reason = self.root.parent/'reason.txt'
            reason.write_text('Repeat after the scheduler failure.')
            invalid = self.root.parent/'recovery.json'
            invalid.write_text('null')
            self.assertIn('JSON object', self.cli('decide','--project',self.root,'--attempt',failed,
                          '--verdict','minimum','--kind','retry','--reason-file',reason,'--recovery-file',invalid,ok=False))
        decide(failed, 'minimum', 'retry', 'The optimization reached its step limit.' if step_limit
               else 'The stand-in simulated an executable failure.')
        for kind in ('minimum','single_point'):
            result = self.cli('cluster','submit','--project',self.root,'--task',kind)
            self.assertEqual(result['state'],'SUBMITTED')
            attempt = result['attempt']
            self.assertEqual(self.cli('cluster','submit','--project',self.root,'--task',kind)['attempt'],attempt)
            if kind == 'minimum':
                self.assertNotEqual(attempt, failed)
                minimum = attempt
                log = self.remote/'jobs'/attempt/'output.log'
                log.write_bytes(log.read_bytes().replace(b'828.3356', b'829.3356'))
            (self.remote/'finished').touch()
            gate = self.cli('cluster','collect','--project',self.root,'--attempt',attempt)
            self.assertEqual(gate['verdict'],'PASS',gate)
            if kind == 'minimum':
                self.assertEqual(gate['comparison'], 'HOLD')
                self.assertFalse(gate['pilot_accepted'])
                self.assertEqual(named('demo')['pilot_status'], 'pending')
            extracted = self.root/'runs'/attempt/'output.chk'
            self.assertEqual(extracted.is_file(),'--no-archive-raw' not in options)
            if extracted.exists():
                self.assertEqual(extracted.read_bytes(),(self.remote/'jobs'/attempt/'output.chk').read_bytes())
        # The dependent job has already passed while acceptance was withheld.
        resolution = decide(minimum, 'comparison', 'explained-difference',
                            'The stand-in shifted the lowest frequency by one wavenumber.')
        self.assertTrue(resolution['pilot_accepted'])
        self.assertEqual(named('demo')['pilot_status'], 'passed')
        self.cli('report','--project',self.root)
        report = (self.root/'results/report.md').read_text(encoding='utf-8')
        self.assertIn('**explained difference**', report)
        self.assertIn('shifted the lowest frequency', report)
        self.assertIn('Lead decision `retry`', report)
        self.assertIn('**PASS**', report)
        self.assertIn('first observation',(self.root/'results/report.md').read_text(encoding='utf-8'))
        self.assertEqual(self.cli('budget','--project',self.root)['spent'],720)
        self.assertEqual(len((self.remote/'submissions').read_text().splitlines()),3)


class DirectTests(LauncherCase):
    def test_pilot_after_scientific_retry(self):
        self.setup_site('direct')
        self.pilot(step_limit=True)

    def test_direct_pilot(self):
        self.setup_site('direct')
        self.pilot('--no-archive-raw','--large-file-bytes','1')
        from agentdft.ledger import Ledger
        with Ledger(self.root).transaction() as db:
            notices = db.execute("SELECT reason FROM decisions WHERE question='Large-file notice'").fetchall()
            self.assertEqual(len(notices),3)
            self.assertTrue(all('Raw archiving is off.' in row[0] and 'output.chk' not in row[0] for row in notices))
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE decision='archive off'").fetchone()[0],1)

        self.assertEqual(set((self.remote/'ssh-calls').read_text().splitlines()),{'BatchMode=yes'})

    def test_planning_accounts_for_overtime_and_rounding(self):
        self.setup_site('direct')
        original = self.profile.read_bytes()
        def with_overtime(seconds):
            self.profile.write_bytes(original.replace(b'overtime_seconds = 0', f'overtime_seconds = {seconds}'.encode()))
            self.cli('site', 'onboard', '--site', 'demo', '--file', self.profile)
        with_overtime(1201)
        self.assertIn('exceed', self.cli('project', 'init', '--site', 'demo', '--project', self.root, ok=False))
        with_overtime(1)
        self.initialize()
        plan = json.loads((self.root / 'plan/plan.json').read_bytes())
        self.assertEqual(plan['estimated_core_hours'], 2 * 4 * 660 / 3600)
        self.assertLess(plan['estimated_core_hours'], plan['cap_core_hours'])

    def test_standin_refuses_unreviewed_inputs(self):
        from agentdft.controller import Controller
        from agentdft.io import digest
        self.setup_site('direct')
        self.initialize()
        ctrl = Controller(self.root)
        attempt = ctrl.submit('minimum')['attempt']
        path = self.remote/'jobs'/attempt
        identity = json.loads((path/'intent.json').read_bytes())['identity']
        deck = (path/'input.gjf').read_bytes()
        batch = (path/'job.slurm').read_bytes()
        for before, after in [(b'Opt Freq', b'External Freq'), (b'0 1', b'@other'),
                              (b'%chk=output.chk', b'%chk=x/output.chk'), (b'0 1', b'0;1')]:
            package = {'input.gjf':deck.replace(before,after), 'job.slurm':batch}
            ident = dict(identity, files={k:digest(v) for k,v in package.items()})
            with self.subTest(after=after), self.assertRaises(ValueError):
                ctrl.transport.submit(ident, package)
        checkpoint = dict(identity, project='f'*32, parent_attempt=attempt, parent_checkpoint_sha256='0'*64,
                          task='single_point')
        data = (b'%chk=output.chk\n%oldchk=parent.chk\n%nprocshared=4\n%mem=4GB\n'
                b'#p M062X/6-311+G(d,p) Int=UltraFine SCF=(Tight,MaxCycle=256) SP Geom=AllCheck Guess=Read\n\n')
        package = {'input.gjf':data,'job.slurm':batch}
        checkpoint['files'] = {k:digest(v) for k,v in package.items()}
        with self.assertRaisesRegex(ValueError,'foreign parent'):
            ctrl.transport.submit(checkpoint, package)

    def test_cancel_and_late_accounting(self):
        self.setup_site('direct')
        self.initialize()
        result = self.cli('cluster','submit','--task','minimum','--project',self.root)
        (self.remote/'missing').touch()
        def observe(action, *args):
            return self.cli('cluster',action,'--project',self.root,'--attempt',result['attempt'],*args)
        self.assertEqual(observe('status')['state'],'RUNNING')
        # A job cancelled before the executable starts may have no Gaussian files.
        for name in ('output.log', 'output.chk', 'completion.exit'):
            (self.remote/'jobs'/result['attempt']/name).unlink()

        self.assertEqual(observe('cancel','--reason','operator request')['verdict'],'HOLD')
        self.assertEqual(self.cli('budget','--project',self.root)['reserved'],2400)
        (self.remote/'missing').unlink()
        observe('status')
        self.assertEqual(self.cli('budget','--project',self.root)['spent'],240)
        account = json.loads((self.root/'runs'/result['attempt']/'accounting.json').read_bytes())
        self.assertEqual((account['allocated_cores'], account['billable_cores'], account['rounded_seconds']), (3,4,60))
