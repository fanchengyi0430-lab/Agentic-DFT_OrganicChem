import tempfile
import unittest
from pathlib import Path

from agentdft.controller import Controller
from agentdft.project import initialize
from tests import ROOT


class ProjectCase(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / '.test-tmp'
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'pilot space β'

    def start(self, cap=None):
        initialize(self.root, cap=cap)
        self.ctrl = Controller(self.root)
        return self.ctrl

    def finish(self, kind, faults=()):
        attempt = self.ctrl.submit(kind, faults)['attempt']
        self.ctrl.transport.advance(18)
        return self.ctrl.poll(attempt)
