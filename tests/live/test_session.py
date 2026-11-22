import json
import os
import subprocess
import sys
import time

from agentdft.controller import Controller
from agentdft.session import request
from agentdft.site.onboarding import named
from agentdft.transport.helper import CHUNK
from tests import ROOT
from tests.live.test_pilot import LauncherCase


class SessionTests(LauncherCase):
    def open(self):
        proc = subprocess.Popen([sys.executable,'-B',str(ROOT/'dft'),'session','open','--site','demo'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def cleanup():
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=20)
            proc.stdout.close()
            proc.stderr.close()
        self.addCleanup(cleanup)
        info = self.settings/'demo/session.json'
        deadline = time.monotonic()+45
        while not info.exists():
            if proc.poll() is not None:
                self.fail(proc.communicate())
            self.assertLess(time.monotonic(),deadline,'broker startup timeout')
            time.sleep(0.1)
        self.assertTrue(self.cli('session','status','--site','demo')['connected'])
        return proc

    def close(self, proc):
        self.assertFalse(self.cli('session','close','--site','demo')['connected'])
        self.assertEqual(proc.wait(timeout=15),0)
        self.assertFalse((self.settings/'demo/session.json').exists())

    def test_session_pilot_and_wrong_key(self):
        self.setup_site('session')
        proc = self.open()
        info = json.loads((self.settings/'demo/session.json').read_bytes())
        # Give a separate process the public address only, without a descriptor or key.
        probe = """import sys
from multiprocessing import AuthenticationError, connection
try:
    connection.Client(sys.argv[1], authkey=b'unrelated-key').close()
except AuthenticationError:
    sys.exit(0)
sys.exit(1)
"""
        env = {k: v for k, v in os.environ.items() if k != 'DFT_SETTINGS_DIR'}
        denied = subprocess.run([sys.executable, '-B', '-c', probe, info['address']],
                                env=env, capture_output=True, timeout=20)
        self.assertEqual(denied.returncode, 0, denied.stderr)
        with self.assertRaisesRegex(ValueError,'unsupported'):
            request(named('demo'), {'op':'arbitrary'})
        self.pilot()
        self.close(proc)
        self.assertEqual((self.remote/'ssh-calls').read_text().splitlines(),['BatchMode=no'])

    def test_interrupted_transfer_resumes_at_saved_offset(self):
        self.setup_site('session')
        proc = self.open()
        self.initialize()
        result = self.cli('cluster','submit','--project',self.root,'--task','minimum')
        attempt = result['attempt']
        (self.remote/'interrupt-transfer').touch()
        (self.remote/'finished').touch()
        args = ['cluster','collect','--project',self.root,'--attempt',attempt]
        failed = self.cli(*args, ok=False)
        self.assertEqual(failed['state'],'ACCESS_REQUIRED')
        self.assertIn('Sign in again',failed['escalation'])
        proc.wait(timeout=20)
        folder = self.root/'runs'/attempt
        self.assertEqual(next(folder.glob('output.chk.*.partial')).stat().st_size,CHUNK)
        with Controller(self.root).ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM decisions WHERE decision='escalate'").fetchone()[0],1)
            self.assertEqual(db.execute('SELECT state,collected FROM attempts').fetchone()[:],('COMPLETED',0))
        fresh = self.open()
        self.assertEqual(self.cli(*args)['verdict'],'PASS')
        offsets = (self.remote/'offsets').read_text().splitlines()
        self.assertEqual(offsets[:3],['0',str(CHUNK),str(CHUNK)])
        self.assertEqual((folder/'output.chk').read_bytes(),(self.remote/'jobs'/attempt/'output.chk').read_bytes())
        self.assertFalse(list(folder.glob('*.partial')))
        self.assertEqual(len((self.remote/'submissions').read_text().splitlines()),1)
        self.close(fresh)

    def test_session_cancel(self):
        self.setup_site('session')
        self.initialize()
        result = self.cli('cluster','submit','--project',self.root,'--task','minimum',ok=False)
        self.assertEqual(result['state'],'ACCESS_REQUIRED')
        self.assertEqual(Controller(self.root).budget()['reserved'],0)
        proc = self.open()
        attempt = self.cli('cluster','submit','--project',self.root,'--task','minimum')['attempt']
        self.assertEqual(self.cli('cluster','status','--project',self.root,'--attempt',attempt)['state'],'RUNNING')
        held = self.cli('cluster','cancel','--project',self.root,'--attempt',attempt,'--reason','operator request')
        self.assertEqual(held['verdict'],'HOLD')
        self.close(proc)
