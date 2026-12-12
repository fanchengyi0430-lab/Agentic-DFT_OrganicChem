"""Read only the evidence of the finished projects. Never open a controller."""
from pathlib import Path
import unittest

from agentdft.io import read_json, digest
from tests.private.test_cross_check import MANIFEST, listing
from tests.unit.test_displacement import compare_paths


def measurements(test, root):
    plan = read_json(root/'plan/plan.json')
    table = read_json(root/'results/energy-table.json')
    for state in table['states']:
        if state.get('frequency_kind') != 'ts' or state['status'] != 'verified':
            continue
        freq = state['evidence']['frequency']
        raw = (root/'runs'/freq['attempt']/'output.log').read_bytes()
        test.assertEqual(digest(raw), freq['log_sha256'])
        job = state['small_job']
        step = next(s for s in plan['steps'] if s['id'] == plan['jobs'][job]['step'])
        directions = []
        for entry in table['verdict_history']:
            if (entry['verdict'], entry['disposition']) != ('irc', 'PASS') or plan['jobs'][entry['job']]['parent'] != job:
                continue
            gate = read_json(root/entry['path'])
            side, = [s['side'] for s in gate['measurements']['sides'] if s['attempt'] == entry['attempt']]
            directions.append(((root/'runs'/entry['attempt']/'output.log').read_bytes(), side))
        yield compare_paths(test, raw, step, directions)


@unittest.skipUnless(MANIFEST.is_file(), 'private finished-project manifest is unavailable')
class FinishedDisplacements(unittest.TestCase):
    def test_six_modes_and_twelve_directions(self):
        projects = [Path(p) for p in read_json(MANIFEST)['projects'].values()]
        self.assertEqual(len(projects), 5)
        results = []
        for root in projects:
            before = listing(root)
            self.addCleanup(lambda r=root, b=before: self.assertEqual(listing(r), b))
            results.extend(measurements(self, root))
        self.assertEqual(len(results), 6)
        moves = [m for m, _ in results]
        self.assertAlmostEqual(min(moves), 0.127, delta=0.001)
        self.assertAlmostEqual(max(moves), 0.236, delta=0.001)
