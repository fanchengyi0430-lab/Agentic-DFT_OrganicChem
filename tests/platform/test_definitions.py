import os
import plistlib
import sys
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft.io import digest, encoded
from agentdft.site.onboarding import matches_binding, named, settings
from agentdft.watch.definitions import generate
from tests.support import ProjectCase


class DefinitionTests(ProjectCase):
    def test_legacy_plan_binding_survives_pilot_acceptance(self):
        site = dict(id='demo', port=22, pilot_status='pending')
        approved = digest(encoded(site))
        passed = dict(site, pilot_status='passed')
        self.assertTrue(matches_binding(passed, approved))
        self.assertFalse(matches_binding(dict(passed, port=2222), approved))

    def test_platform_settings_and_explicit_override(self):
        home = self.root.parent
        env = dict(USERPROFILE=str(home), LOCALAPPDATA=str(home / 'old'))
        with patch.dict(os.environ, env), patch.object(Path, 'home', return_value=home):
            os.environ.pop('DFT_SETTINGS_DIR', None)
            with patch.object(sys, 'platform', 'darwin'):
                self.assertEqual(settings(), home / 'Library/Application Support/agentdft')
            with patch.object(sys, 'platform', 'win32'):
                self.assertEqual(settings(), home / '.agentdft')
                old = home / 'old/agentdft/demo/site.toml'
                old.parent.mkdir(parents=True)
                old.touch()
                with self.assertRaisesRegex(ValueError, 'dft site onboard') as error:
                    named('demo')
                self.assertIn(str(old), str(error.exception))
                self.assertFalse((settings() / 'demo/site.toml').exists())
                os.environ['DFT_SETTINGS_DIR'] = str(home / 'override')
                self.assertEqual(settings(), home / 'override')

    def test_file_only_definitions(self):
        self.start()
        folder = self.root / 'definitions'
        wake = self.root / 'private args.json'
        result = generate(folder, self.root, sys.executable, ['-B', 'dft'], wake, lease_seconds=900)
        self.assertFalse(result['registered'])
        win = ElementTree.parse(folder / 'watch-task.xml')
        self.assertEqual(win.findtext('.//{*}Command'), sys.executable)
        self.assertIn('--wake-argv', win.findtext('.//{*}Arguments'))
        self.assertIn('--lease-seconds 900', win.findtext('.//{*}Arguments'))
        self.assertIsNotNone(win.find('.//{*}LogonTrigger'))
        mac = plistlib.loads((folder / 'watch-agent.plist').read_bytes())
        self.assertEqual(mac['ProgramArguments'], [sys.executable, '-B', 'dft', 'watch', 'tick',
                                                   '--project', str(self.root), '--wake-argv', str(wake), '--lease-seconds', '900'])
        self.assertTrue(mac['RunAtLoad'])
