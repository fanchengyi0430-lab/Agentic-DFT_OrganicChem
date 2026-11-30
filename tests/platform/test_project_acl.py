import ctypes
import os
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from agentdft.review import record
from agentdft.site.onboarding import private_dir, sid
from agentdft.transport.ssh import SshTransport
from tests.support import ProjectCase


def dacl(path):
    adv = ctypes.windll.advapi32
    sd = ctypes.c_void_p()
    error = adv.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(sd))
    if error:
        raise ctypes.WinError(error)
    try:
        sddl = ctypes.c_wchar_p()
        if not adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 4, ctypes.byref(sddl), None):
            raise ctypes.WinError()
        try:
            return sddl.value
        finally:
            ctypes.windll.kernel32.LocalFree(sddl)
    finally:
        ctypes.windll.kernel32.LocalFree(sd)


@skipUnless(os.name == 'nt', 'Windows directory and file access lists')
class ProjectAccessTests(ProjectCase):
    def assert_acl(self, path, *, protected=False, principals=None):
        control, entries = dacl(path).split('(', 1)
        self.assertIn(control, ('D:P','D:PAI') if protected else ('D:','D:AI'), path)
        flags = ('OICI' if path.is_dir() else '') + ('' if protected else 'ID')
        self.assertCountEqual(entries.removesuffix(')').split(')('),
            [f'A;{flags};FA;;;{who}' for who in principals or (sid(),'SY','BA')], path)

    def test_project_and_published_evidence(self):
        ctrl = self.start()
        self.assert_acl(self.root, protected=True)
        self.finish('minimum')
        packet = self.lead('review','packet','--plan')
        answer = record(ctrl,packet['packet'],'AGREE',expected_packet=packet['sha256'])
        report = self.lead('report')
        for path in (self.root/'watch/site-policy.json', self.root/report['report'], Path(answer['answer_file']),
                     Path(packet['packet'])/'manifest.json'):
            self.assertTrue(path.is_file(), path)
        for path in self.root.rglob('*'):
            with self.subTest(path=path.relative_to(self.root)):
                self.assert_acl(path)
        settings = self.root.parent/'settings'
        private_dir(settings)
        self.assert_acl(settings, protected=True, principals=[sid()])

    def test_collection_stage_inherits_and_cleans_up_on_error(self):
        self.start()
        transport = SshTransport({'login_mode':'session'},self.root)
        def receive(exchange, identity, destination, *args):
            self.assert_acl(destination)
            partial = destination/'output.log'
            partial.touch()
            partial.chmod(0o444)
            self.assert_acl(partial)
            raise ValueError('interrupted collection')
        with patch.object(transport,'_receive',side_effect=receive) as called, self.assertRaisesRegex(ValueError,'interrupted collection'):
            transport.collect({})
        self.assertFalse(called.call_args.args[2].exists())
