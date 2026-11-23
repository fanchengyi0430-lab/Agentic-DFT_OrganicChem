from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import unittest
from unittest.mock import Mock

from bootstrap.install import IMPORTS, install, interpreter
from tests import ROOT
from tests.support import ProjectCase


class EnvironmentInstall(ProjectCase):
    def setUp(self):
        super().setUp()
        self.root.mkdir()
        self.pin = ROOT/'bootstrap/runtime-windows-x64.json'
        self.lock = ROOT/'bootstrap/windows-x64.lock'
        self.enterContext(redirect_stdout(StringIO()))

    def test_locked_install_and_reuse(self):
        def fake(args, **kwargs):
            if args[1:3] == ['-m','venv']:
                exe = interpreter(Path(args[-1]))
                exe.parent.mkdir()
                exe.touch()
        for source in (None,self.root.parent/'wheels'):
            checkout = self.root/('online' if source is None else 'local')
            checkout.mkdir()
            stale = checkout/'.venv-interrupted.partial'
            stale.mkdir()
            runner = Mock(side_effect=fake)
            install(checkout,self.pin,self.lock,source,True,runner)
            runner.assert_not_called()
            self.assertEqual(list(checkout.iterdir()),[stale])
            install(checkout,self.pin,self.lock,source,runner=runner)
            commands = [c.args[0] for c in runner.call_args_list]
            part = Path(commands[0][-1])
            self.assertNotEqual(part,stale)
            exe = str(interpreter(part))
            self.assertEqual(commands,[[sys.executable,'-m','venv',str(part)],
                [exe,'-m','pip','install','--no-deps','--only-binary',':all:','--require-hashes','-r',str(self.lock),
                 *(['--no-index','--find-links',str(source)] if source else [])],
                [exe,'-c',IMPORTS],[exe,str(checkout/'dft'),'--help']])
            runner.reset_mock()
            install(checkout,self.pin,self.lock,source,runner=runner)
            self.assertEqual(runner.call_args.args[0],[str(interpreter(checkout/'.venv')),'-c',IMPORTS])
            self.assertEqual(runner.call_count,1)
            runner.side_effect = subprocess.CalledProcessError(1,'import')
            with self.assertRaisesRegex(ValueError,'failed its import check'):
                install(checkout,self.pin,self.lock,runner=runner)
            self.assertTrue(stale.is_dir())

    def test_unknown_environment_and_interruption(self):
        target = self.root/'.venv'
        target.mkdir()
        run = Mock()
        for marked in (False,True):
            if marked:
                (target/'agentdft-env.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'Move or delete') as exc:
                install(self.root,self.pin,self.lock,runner=run)
            self.assertIn(str(target),str(exc.exception))
            run.assert_not_called()
        (target/'agentdft-env.json').unlink()
        target.rmdir()
        run.side_effect = [None,subprocess.CalledProcessError(2,'pip')]
        with self.assertRaises(subprocess.CalledProcessError):
            install(self.root,self.pin,self.lock,runner=run)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_renamed_venv_imports_its_own_package(self):
        stage, target = self.root/'stage',self.root/'.venv'
        subprocess.run([sys.executable,'-m','venv','--without-pip',stage],check=True)
        relative = subprocess.check_output([interpreter(stage),'-I','-c',
            'import sys,sysconfig,pathlib;print(pathlib.Path(sysconfig.get_path("purelib")).relative_to(sys.prefix))'],text=True).strip()
        (stage/relative/'local_probe.py').write_text('VALUE = 42')
        stage.rename(target)
        subprocess.run([interpreter(target),'-I','-B','-c',
            'import sys,pathlib,local_probe;assert local_probe.VALUE == 42 and pathlib.Path(local_probe.__file__).is_relative_to(sys.argv[1])',
            str(target)],check=True)
        if os.name == 'nt':
            launcher = shutil.copy2(ROOT/'dft.cmd',self.root)
            (self.root/'dft').write_text("import local_probe,sys\nassert sys.argv[1:] == ['two words']\nsys.exit(7)")
            result = subprocess.run(['cmd.exe','/d','/c','call',launcher,'two words'],cwd=self.root.parent)
            self.assertEqual(result.returncode,7)


@unittest.skipUnless(os.name=='nt','Windows bootstrap')
class WindowsInstall(ProjectCase):
    def setUp(self):
        super().setUp()
        self.checkout = self.root.parent/'clone space'
        self.checkout.mkdir()
        shutil.copy2(ROOT/'install.cmd',self.checkout)
        self.bootstrap = self.checkout/'bootstrap'
        self.bootstrap.mkdir()
        for name in ('install-windows.ps1','windows-x64.lock','runtime-windows-x64.json'):
            shutil.copy2(ROOT/'bootstrap'/name,self.bootstrap)
        self.table = self.bootstrap/'runtime-windows-x64.json'
        self.pin = json.loads(self.table.read_bytes())
        self.base = self.root.parent/'runtime'
        self.profile = self.root.parent/'profile'
        self.env = dict(os.environ, USERPROFILE=str(self.profile), AGENTDFT_RUNTIME_DIR=str(self.base))
        self.source = self.root.parent/'offline files'

    def launch(self, *args, ok=True):
        # A fixed command name also exercises a clone whose directory contains spaces.
        result = subprocess.run(['cmd.exe','/d','/c',r'.\install.cmd',*map(str,args)],cwd=self.checkout,
                                env=self.env, stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=45)
        output = result.stdout.decode('oem',errors='replace')
        self.assertEqual(result.returncode,0 if ok else 1,output)
        return output

    def test_dry_run_paths_and_no_writes(self):
        before = set(self.root.parent.rglob('*'))
        for base,options in [(self.base,[]),(self.profile/'.agentdft-runtime',['--from',self.source])]:
            if options:
                del self.env['AGENTDFT_RUNTIME_DIR']
            output = self.launch('--dry-run',*options)
            for value in [base/self.pin['folder']/'python/python.exe',base/self.pin['download_folder']/self.pin['file'],
                          self.checkout/'.venv', self.pin['sha256'],self.source/self.pin['file'] if options else self.pin['url'],
                          'site onboard','agent configure','--require-hashes']:
                self.assertIn(str(value),output)
        self.assertEqual(set(self.root.parent.rglob('*')),before)

    def test_refuses_unknown_runtime(self):
        target = self.base/self.pin['folder']
        target.mkdir(parents=True)
        for marker in (False,True):
            if marker:
                (target/'agentdft-runtime.json').write_text('{"sha256":"wrong"}')
            before = set(self.root.parent.rglob('*'))
            output = self.launch('--from',self.source,ok=False)
            self.assertIn('Move or delete',output)
            self.assertIn(str(target),output)
            self.assertEqual(set(self.root.parent.rglob('*')),before)

    def test_bad_checksum_discards_only_new_download(self):
        self.source.mkdir()
        (self.source/self.pin['file']).write_bytes(b'incorrect')
        cache = self.base/self.pin['download_folder']
        cache.mkdir(parents=True)
        prior = cache/'old.partial'
        prior.write_text('interrupted')
        self.assertIn('checksum does not match',self.launch('--from',self.source,ok=False))
        self.assertEqual(list(cache.iterdir()),[prior])
        self.assertEqual(prior.read_text(),'interrupted')
        self.assertFalse((self.base/self.pin['folder']).exists())

    def test_offline_archive_handoff_cache_and_marked_reuse(self):
        # Under the test pin, hand off to an inert script using a venv redirector.
        self.source.mkdir()
        archive = self.source/'test-runtime.tar.gz'
        fixture = self.root.parent/'fixture-runtime'
        subprocess.run([sys.executable,'-m','venv','--without-pip',fixture],check=True)
        with tarfile.open(archive,'w:gz') as tar:
            tar.add(fixture/'pyvenv.cfg',arcname='python/pyvenv.cfg')
            tar.add(interpreter(fixture),arcname='python/python.exe')
        self.pin.update(file=archive.name,sha256=sha256(archive.read_bytes()).hexdigest())
        self.table.write_text(json.dumps(self.pin))
        (self.bootstrap/'install.py').write_text('import json,sys\nprint("FAKE HANDOFF "+json.dumps(sys.argv[1:]))')
        stale = self.base/(self.pin['folder']+'.interrupted.partial')
        stale.mkdir(parents=True)
        (stale/'sentinel').touch()
        target = self.base/self.pin['folder']
        for expected in ('Copy ', 'Reuse the verified archive', 'Reuse the verified runtime'):
            output = self.launch('--from',self.source)
            self.assertIn(expected,output)
            args = json.loads(next(s[13:] for s in output.splitlines() if s.startswith('FAKE HANDOFF ')))
            self.assertEqual(args,['--runtime',str(self.table),'--lock',str(self.bootstrap/'windows-x64.lock'),'--from',str(self.source)])
            self.assertEqual(json.loads((target/'agentdft-runtime.json').read_bytes()),dict(file=archive.name,sha256=self.pin['sha256']))
            if expected == 'Copy ':
                archive.unlink()
                target.rename(self.base/'prior-install')
        self.assertTrue((stale/'sentinel').is_file())
