import os
import plistlib
import sys
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft.io import digest, encoded
from agentdft.site.onboarding import matches_binding, named, settings
from agentdft.watch.definitions import generate
from tests import ROOT
from tests.support import ProjectCase


class DefinitionTests(ProjectCase):
    def test_mac_template_matches_generated_definition(self):
        self.start()
        folder = self.root/'definitions'
        executable = self.root/'dft'
        self.command('watch', 'definitions', '--output', folder, '--executable', executable, '--wake', '--max-running', '2')
        actual = plistlib.loads((folder/'watch-agent.plist').read_bytes())
        template = ROOT/'bootstrap/watch-templates/watch-agent.plist'
        expected = plistlib.loads(template.read_bytes())
        from agentdft.project import project_id
        expected['Label'] = expected['Label'].replace('PROJECT_ID', project_id(self.root))
        values = {'DFT_EXECUTABLE':str(executable), 'PROJECT_DIRECTORY':str(self.root), 'N':'2'}
        expected['ProgramArguments'] = [values.get(word, word) for word in expected['ProgramArguments']]
        self.assertEqual(actual, expected)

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
        python = self.root/'python.exe'
        python.touch()
        python.with_name('pythonw.exe').touch()
        with patch.dict(os.environ, USERDOMAIN='DOMAIN', USERNAME='user'):
            result = generate(folder, self.root, python, ['-B', 'dft'], wake, lease_seconds=900, max_running=2)
        self.assertFalse(result['registered'])
        raw = (folder/'watch-task.xml').read_bytes()
        self.assertTrue(raw.startswith(b'\xff\xfe' + '<?xml version="1.0" encoding="UTF-16"?>'.encode('utf-16-le')))
        win = ElementTree.parse(folder / 'watch-task.xml')
        self.assertEqual(win.findtext('.//{*}Command'), str(python.with_name('pythonw.exe')))
        ns = '{http://schemas.microsoft.com/windows/2004/02/mit/task}'
        triggers = win.findall(ns+'Triggers/*')
        self.assertEqual([t.tag for t in triggers], [ns+'RegistrationTrigger', ns+'LogonTrigger'])
        registration, logon = triggers
        for trigger, children in [(registration, ['Repetition','Enabled']), (logon, ['Repetition','Enabled','UserId'])]:
            self.assertEqual([n.tag for n in trigger], [ns+name for name in children])
            self.assertEqual([(n.tag,n.text) for n in trigger.find(ns+'Repetition')], [(ns+'Interval','PT1M')])
            self.assertEqual(trigger.findtext(ns+'Enabled'), 'true')
        self.assertEqual(logon.findtext(ns+'UserId'), r'DOMAIN\user')
        self.assertEqual(win.findtext('.//{*}Principal/{*}UserId'), r'DOMAIN\user')
        for key,value in [('LogonType','InteractiveToken'), ('RunLevel','LeastPrivilege'),
                          ('DisallowStartIfOnBatteries','false'), ('StopIfGoingOnBatteries','false'),
                          ('MultipleInstancesPolicy','IgnoreNew'), ('ExecutionTimeLimit','PT30M'), ('StartWhenAvailable','true')]:
            self.assertEqual(win.findtext('.//{*}'+key),value)
        self.assertEqual(win.findtext('.//{*}Settings/{*}Enabled'),'true')
        self.assertIn('--max-running 2', win.findtext('.//{*}Arguments'))
        self.assertIn('--wake-argv', win.findtext('.//{*}Arguments'))
        self.assertIn('--lease-seconds 900', win.findtext('.//{*}Arguments'))
        mac = plistlib.loads((folder / 'watch-agent.plist').read_bytes())
        self.assertEqual(mac['ProgramArguments'], [str(python), '-B', 'dft', 'watch', 'tick',
                            '--project', str(self.root), '--wake-argv', str(wake), '--lease-seconds', '900', '--max-running', '2'])
        self.assertTrue(mac['RunAtLoad'])
