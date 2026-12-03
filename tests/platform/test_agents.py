from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import time
from unittest.mock import patch

from agentdft import cli
from agentdft.agent.config import CHECK_PROMPT
from agentdft.io import read_json
from agentdft.watch.lead import process_state
from tests.support import ProjectCase


class AgentSettings(ProjectCase):
    def call(self, *args, ok=True):
        out = StringIO()
        with redirect_stdout(out):
            code = cli.main(list(map(str,args)))
        self.assertEqual(code, 0 if ok else 1, out.getvalue())
        return json.loads(out.getvalue())

    def configure(self, role, argv, ok=True):
        path = self.root.parent/(role+'.json')
        path.write_text(json.dumps(argv))
        return self.call('agent','configure','--role',role,'--argv-file',path,ok=ok)

    def test_settings_and_refusals(self):
        before = self.call('agent','show')['result']
        self.assertEqual([before[r] for r in ('lead','reviewer')], ['not configured']*2)
        dest = Path(before['path'])
        self.assertFalse(dest.exists())
        argv = [sys.executable,'-B','{prompt}']
        for role in ('lead','reviewer'):
            result = self.configure(role,argv)['result']
            self.assertEqual((result['role'],result['argv'],result['path']), (role,argv,str(dest)))
            self.assertTrue(result['configured'].endswith('+00:00'))
        saved = dest.read_bytes()
        self.assertEqual(set(json.loads(saved)), {'schema','lead','reviewer'})
        self.assertEqual(self.call('agent','show')['result']['reviewer']['argv'],argv)
        for name in ('CMD.EXE','PowerShell.exe','pwsh.exe','bash.exe','sh','wsl.exe','wscript.exe','cscript.exe','wrap.cmd'):
            self.configure('lead',[str(self.root.parent/name),'{prompt}'],ok=False)
        for args in (['{project}','{prompt}'],['x{prompt}'],['{prompt}','{prompt}'],[]):
            self.configure('lead',[sys.executable,*args],ok=False)
        with patch.dict(os.environ,AGENTDFT_UNATTENDED='1'):
            self.assertIn('unattended',self.configure('lead',argv,ok=False)['error'])
        self.assertEqual(dest.read_bytes(),saved)

    def test_check_in_empty_temporary_folder(self):
        scratch = self.root.parent/'system-temp'
        scratch.mkdir()
        script = self.root.parent/'check.py'
        self.configure('lead',[sys.executable,'-B',str(script),'{prompt}'])
        path = Path(self.call('agent','show')['result']['path'])
        saved = path.read_bytes()
        args = ['agent','check','--role','lead']
        self.assertNotIn('exit_code',self.call(*args)['result'])
        with patch.object(tempfile,'tempdir',str(scratch)), patch('agentdft.agent.config.DATA', self.root.parent/'checkout'):
            for code,rc,line,ok in [("print('\\n> **READY**')",0,'',True), ("print('wait\\nREADY')",0,'wait',False),
                                    ("print('READY');sys.exit(2)",2,'READY',False), ('import time;time.sleep(10)',None,'',False)]:
                script.write_text('import pathlib,sys\np=pathlib.Path.cwd()\n'
                    f'assert p.parent == pathlib.Path({str(scratch)!r}) and not list(p.iterdir())\n'
                    f'assert not sys.stdin.read() and sys.argv[1] == {CHECK_PROMPT!r}\n'+code,encoding='utf-8')
                result = self.call(*args,'--try','--timeout-seconds',1 if rc is None else 15,ok=ok)['result']
                self.assertEqual((result['exit_code'],result['first_line']), (rc,line))
                self.assertGreater(result['seconds'],0)
                self.assertEqual(list(scratch.iterdir()),[])
        self.assertEqual(path.read_bytes(),saved)

    def test_configured_wake_prompt_and_lease(self):
        c = self.start()
        self.finish('minimum')
        project = ['--project',c.root]
        missing = self.call('watch','tick',*project,'--wake',ok=False)['error']
        self.assertIn('No lead program is configured',missing)
        packet = self.command('review','packet','--plan')['packet']
        self.assertEqual(self.call('review','run',*project,'--packet',packet,ok=False)['error'],
            'No reviewer program is configured on this computer; the user sets one up with dft agent configure --role reviewer.')
        argv = [sys.executable,'-B','-X','utf8','-c',"import sys;print(sys.argv[1])",'{prompt}']
        self.configure('lead',argv)
        for reviewer in (False,True):
            if reviewer:
                self.configure('reviewer',argv)
                c.transport.advance(20)
            result = self.command('watch','tick','--wake','--lease-seconds',5)
            self.assertEqual(result['wake'],'launched')
            receipt = read_json((c.root/result['packet']).with_suffix('.launch.json'))
            self.addCleanup(self.wait_for_exit, receipt)
            log = c.root/receipt['log']
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                raw = log.read_bytes() if log.exists() else b''
                if b'acknowledgement is how' in raw:
                    prompt = raw.decode('utf-8')
                    break
                time.sleep(0.05)
            else:
                self.fail('The launched lead did not write the wake prompt within 60 seconds.')
            if reviewer:
                dft = next(s.removeprefix('Run the command as: ') for s in prompt.splitlines() if s.startswith('Run the command as: '))
                expected = (f'A reviewer program is configured on this computer. Request it with `{dft} review run '
                    f'--project "{c.root}" --packet PACKET_FOLDER`: the watcher starts it within about a minute, '
                    'records its answer itself, and wakes you with that answer as a new event. Only AGREE '
                    'releases the jobs. After DISAGREE or CANNOT TELL, record what you found with `dft job assess` and do '
                    'not request another review of the same checkpoint.')
            else:
                expected = 'No reviewer program is configured on this computer. Open a question for the user with dft escalation open so they can configure a reviewer or close the branch.'
            self.assertIn(expected,prompt)
            self.assertNotIn('packet',self.command('watch','tick','--wake'))
        folder = self.root.parent/'definitions'
        self.command('watch','definitions','--output',folder,'--executable',sys.executable,'--prefix','dft','--wake')
        args = plistlib.loads((folder/'watch-agent.plist').read_bytes())['ProgramArguments']
        self.assertEqual(args,[sys.executable,'dft','watch','tick','--project',str(c.root),'--wake'])
        for command in ('tick','definitions'):
            self.assertIn('not allowed',self.call('watch',command,'--wake','--wake-argv','file',ok=False)['error'])

    def wait_for_exit(self, receipt):
        deadline = time.monotonic() + 60
        launched = datetime.fromisoformat(receipt['time'])
        while process_state(receipt['pid'], launched) not in ('ended', 'another process'):
            if time.monotonic() >= deadline:
                self.fail('The launched lead did not exit within 60 seconds.')
            time.sleep(0.05)
