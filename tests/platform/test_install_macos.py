from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import unittest

from tests import ROOT
from tests.support import ProjectCase


SH = shutil.which('sh')
if not SH and os.name == 'nt':
    for base in ('ProgramFiles', 'ProgramFiles(x86)'):
        candidate = Path(os.environ.get(base, ''))/'Git/bin/sh.exe'
        if candidate.is_file():
            SH = str(candidate)
            break

NOTE = ('Note: this installer has been prepared for Apple silicon Macs but has not yet been run on one '
        'by its authors. If a step fails, the message says which one; please report it.')


@unittest.skipUnless(SH, 'macOS bootstrap tests need POSIX sh or Git for Windows sh.exe')
class MacInstall(ProjectCase):
    def setUp(self):
        super().setUp()
        self.checkout = self.root.parent/'clone space'
        self.bootstrap = self.checkout/'bootstrap'
        self.bootstrap.mkdir(parents=True)
        for name in ('install.sh', 'dft'):
            shutil.copy2(ROOT/name, self.checkout)
        shutil.copy2(ROOT/'bootstrap/macos-arm64.lock', self.bootstrap)
        self.table = self.bootstrap/'runtime-macos-arm64.json'
        self.pin = json.loads((ROOT/'bootstrap'/self.table.name).read_bytes())
        self.pin.update(file='test-runtime.tar.gz', url='https://example.org/test-runtime.tar.gz')
        self.source = self.checkout/'offline files'
        self.source.mkdir()
        self.archive = self.source/self.pin['file']
        self.payload = b'#!/bin/sh\nprintf "arg=<%s>\\n" "$@"\n'
        with tarfile.open(self.archive, 'w:gz') as tar:
            entry = tarfile.TarInfo('python/bin/python3')
            entry.mode = 0o755
            entry.size = len(self.payload)
            tar.addfile(entry, BytesIO(self.payload))
        self.pin_archive()
        self.base = self.checkout/'runtime space'
        self.target = self.base/self.pin['folder']
        self.cache = self.base/self.pin['download_folder']/self.pin['file']
        self.env = dict(os.environ, AGENTDFT_RUNTIME_DIR=self.base.name,
                        AGENTDFT_TEST_MODE='1', AGENTDFT_TEST_UNAME='Darwin-arm64')
        if os.name == 'nt':
            # Git's bin/sh.exe also needs its sibling usr/bin utilities on PATH.
            sh_dir = Path(SH).parent
            self.env['PATH'] = os.pathsep.join(map(str, [sh_dir, sh_dir.parent/'usr/bin', self.env['PATH']]))

    def pin_archive(self):
        self.pin['sha256'] = sha256(self.archive.read_bytes()).hexdigest()
        self.table.write_text(json.dumps(self.pin, indent=2))

    def launch(self, *args, ok=True):
        result = subprocess.run([SH, 'install.sh', *args], cwd=self.checkout, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
        output = result.stdout.decode('utf-8', errors='replace')
        self.assertEqual(result.returncode, 0 if ok else 1, output)
        if '--dry-run' not in args:
            self.assertEqual(output.splitlines()[0], NOTE)
            self.assertEqual(output.count(NOTE), 1)
        return output

    def test_dry_run_with_and_without_offline_source(self):
        before = {p:p.stat().st_mtime_ns for p in self.checkout.rglob('*')}
        for args, fetch in (([], 'Download '+self.pin['url']), (['--from',self.source.name], 'Copy ')):
            output = self.launch('--dry-run', *args)
            for step in (fetch, self.pin['sha256'], 'Unpack ', 'agentdft-runtime.json', 'install.py',
                         '-m venv', '--require-hashes', 'rdkit, numpy and matplotlib', 'agentdft-env.json',
                         'Make ', 'site onboard'):
                self.assertIn(step, output)
            self.assertEqual('--no-index --find-links' in output, bool(args))
            self.assertNotIn(NOTE, output)
        self.assertEqual({p:p.stat().st_mtime_ns for p in self.checkout.rglob('*')}, before)

    def test_checksum_failure_leaves_no_partial(self):
        self.archive.write_bytes(b'wrong')
        stale = self.cache.parent/'old.partial'
        stale.parent.mkdir(parents=True)
        stale.touch()
        self.assertIn('The checksum does not match', self.launch('--from', self.source.name, ok=False))
        self.assertEqual(list(self.base.rglob('*.partial')), [stale])
        self.assertFalse(self.cache.exists())
        self.assertFalse(self.target.exists())

    def test_preview_default_runtime_and_existing_environment(self):
        del self.env['AGENTDFT_RUNTIME_DIR']
        self.env['HOME'] = 'test-home'
        env = self.checkout/'.venv'
        (env/'bin').mkdir(parents=True)
        (env/'bin/python').touch()
        self.assertIn('incomplete or belongs to another installation', self.launch('--dry-run', ok=False))
        lock = self.bootstrap/'macos-arm64.lock'
        marker = dict(runtime_sha256=self.pin['sha256'], lock_sha256=sha256(lock.read_bytes()).hexdigest())
        (env/'agentdft-env.json').write_text(json.dumps(marker))
        output = self.launch('--dry-run')
        self.assertIn('test-home/.agentdft-runtime/', output)
        self.assertIn('Check imports with ', output)
        self.assertFalse((self.checkout/'test-home').exists())

    def test_interrupted_unpack_never_publishes(self):
        self.archive.write_bytes(self.archive.read_bytes()[:27])
        self.pin_archive()
        output = self.launch('--from', self.source.name, ok=False)
        self.assertIn('Could not unpack the interpreter', output)
        self.assertTrue(self.cache.is_file())
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.base.iterdir()), [self.cache.parent])

    def test_foreign_runtime(self):
        self.target.mkdir(parents=True)
        marker = self.target/'agentdft-runtime.json'
        python = self.target/'python/bin/python3'
        for file, executable in ((None, False), ('some-other-file', True), (self.pin['file'], False)):
            if file:
                marker.write_text(json.dumps(dict(file=file, sha256=self.pin['sha256'])))
            if executable:
                python.parent.mkdir(parents=True)
                python.touch()
            else:
                python.unlink(missing_ok=True)
            self.assertIn('incomplete or belongs to another installation. Move or delete it before installing.',
                          self.launch('--from', self.source.name, ok=False))
            self.assertFalse(self.cache.exists())

        python.touch()
        marker.write_text(json.dumps(dict(file=self.pin['file'], sha256=self.pin['sha256']))[:-1])
        self.assertIn('incomplete or belongs to another installation', self.launch('--from', self.source.name, ok=False))

    def test_offline_handoff_cache_and_runtime_reuse(self):
        for step, args in [('Copy ', []), ('Reuse the verified archive', []),
                           ('Reuse the verified runtime', []), ('Reuse the verified runtime', ['--dry-run'])]:
            output = self.launch('--from', self.source.name, *args)
            self.assertIn(step, output)
            received = [line[5:-1] for line in output.splitlines() if line.startswith('arg=<')]
            clone = received[2].removesuffix('/bootstrap/install.py')
            self.assertEqual(received, ['-I', '-B', clone+'/bootstrap/install.py',
                '--runtime', clone+'/bootstrap/'+self.table.name, '--lock', clone+'/bootstrap/macos-arm64.lock',
                '--from', clone+'/'+self.source.name, *args])
            marker = self.target/'agentdft-runtime.json'
            self.assertEqual(json.loads(marker.read_bytes()), dict(file=self.archive.name, sha256=self.pin['sha256']))
            if step == 'Copy ':
                self.archive.unlink()
                self.target.rename(self.base/'previous')
        # Exercise the installed source launcher from outside the checkout.
        exe = self.checkout/'.venv/bin/python'
        exe.parent.mkdir(parents=True)
        exe.write_bytes(self.payload)
        exe.chmod(0o755)
        output = subprocess.check_output([SH, '-c', '"./clone space/dft" "two words"'], env=self.env,
                                         cwd=self.checkout.parent, text=True)
        self.assertEqual(output.splitlines(), ['arg=<./clone space/dft>', 'arg=<two words>'])

    def test_platform_refusals_and_test_only_override(self):
        intel = ('This version supports Apple silicon Macs only: the structure toolkit it pins '
                 '(RDKit 2026.9.1) is not published for Intel Macs.')
        for platform, error in [('Darwin-x86_64', intel), ('Linux-arm64', 'This launcher requires macOS.')]:
            self.env['AGENTDFT_TEST_UNAME'] = platform
            self.assertIn(error, self.launch('--from', self.source.name, ok=False).splitlines())
        del self.env['AGENTDFT_TEST_MODE']
        actual = subprocess.check_output([SH, '-c', 'echo "$(uname -s)-$(uname -m)"'], env=self.env, text=True).strip()
        output = self.launch('--dry-run', ok=actual == 'Darwin-arm64')
        self.assertIn({'Darwin-arm64':'Download ', 'Darwin-x86_64':intel}.get(actual, 'This launcher requires macOS.'), output)
        self.assertFalse(self.base.exists())
