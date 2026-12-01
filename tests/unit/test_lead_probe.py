"""Ask the operating system about a real child process, as the watcher does for a launched lead."""
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys
import unittest

from agentdft.watch.lead import process_state


class LeadProbe(unittest.TestCase):
    def test_running_reused_and_ended_process(self):
        child = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'], stdin=subprocess.PIPE)
        try:
            written = datetime.now(timezone.utc)  # The receipt is written after the launch.
            self.assertEqual(process_state(child.pid, written), 'alive')
            if os.name == 'nt':
                # The same ID under a receipt from an hour earlier belongs to a later process.
                self.assertEqual(process_state(child.pid, written - timedelta(hours=1)), 'another process')
        finally:
            child.stdin.close()
            child.wait(30)
        self.assertEqual(process_state(child.pid, written), 'ended')
