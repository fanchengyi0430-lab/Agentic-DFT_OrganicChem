"""Compare a unit-normalised mode with independent observations on the IRC."""
from itertools import combinations
from math import dist
from statistics import mean
import unittest
from unittest.mock import patch

from agentdft.codes.gaussian16.parser import displaced_geometries, displacement_side, parse
from agentdft.io import DATA, read_json


def matrix(rows):
    return [dist(a, b) for a, b in combinations([list(map(float, row[1:])) for row in rows], 2)]


def compare_paths(test, raw, step, directions):
    geometries, frequency = displaced_geometries(raw, 0.3)
    side, _ = displacement_side(geometries, step)
    test.assertNotEqual(side, 'ambiguous')
    test.assertLess(frequency, 0)
    frame = next(link['mode_frame']['rows'] for link in parse(raw) if link.get('mode_frame'))
    movements = [dist(list(map(float, a[1:])), list(map(float, b[1:])))
                 for a, b in zip(frame, geometries['plus'])]
    test.assertAlmostEqual(sum(v*v for v in movements), 0.3**2)
    comparisons = []
    for log, expected in directions:
        frames = [frame for link in parse(log) for frame in link['frames']]
        observed = matrix(frames[min(12, len(frames)-1)]['rows'])
        distances = {sense: mean((a-b)**2 for a, b in zip(observed, matrix(rows)))**0.5
                     for sense, rows in geometries.items()}
        test.assertNotEqual(distances['plus'], distances['minus'])
        test.assertEqual(distances['plus'] < distances['minus'], side == expected)
        comparisons.append(sorted(distances.values()))
    test.assertEqual(len(comparisons), 2)
    return max(movements), comparisons


class DisplacementTests(unittest.TestCase):
    def test_public_directions(self):
        example = DATA/'examples/ts-pilot'
        plan = read_json(example/'plan.json')
        def log(job):
            return (example/'replay'/(job+'.log')).read_bytes()
        movement, _ = compare_paths(self, log('ts.2'), plan['steps'][0],
                                    [(log('irc_f.1'), 'product'), (log('irc_r.1'), 'reactant')])
        self.assertTrue(0.126 <= movement <= 0.237)

    def test_one_complete_nonzero_mode(self):
        rows = [['H', '0', '0', '0'], ['H', '1', '0', '0']]
        mode = dict(frequency=-10, complete=True, vectors=[[3, 0, 0], [0, 4, 0]])
        link = dict(mode_frame=dict(rows=rows), modes=[mode])
        with patch('agentdft.codes.gaussian16.parser.parse', return_value=[link]):
            geometries, freq = displaced_geometries(b'', 0.3)
            for sense, sign in [('plus', 1), ('minus', -1)]:
                self.assertEqual(float(geometries[sense][0][1]), sign*0.18)
                self.assertEqual(float(geometries[sense][1][2]), sign*0.24)
            for modes in ([], [mode, mode], [dict(mode, complete=False)]):
                link['modes'] = modes
                with self.assertRaises(ValueError):
                    displaced_geometries(b'', 0.3)

    def test_frequency_energy_drop_threshold(self):
        from agentdft.energy.pathway import H2K, displacement_checks
        selection = dict(step='step', ts_job='ts', ends={'a': 'reactant', 'b': 'product'}, min_drop_kcal_mol=1)
        records = dict(ts=dict(measurements={'energy_hartree': 0.0}), direction=dict(displacement=selection))
        for drop, qualifies in ((0.9999, False), (1, True), (1.0001, True)):
            for end in selection['ends']:
                records[end] = dict(passed=True, measurements={'energy_hartree': -drop/H2K})
            self.assertEqual(displacement_checks(records)['step']['path_connected'], qualifies)
        records['b']['passed'] = False
        self.assertEqual(displacement_checks(records)['step']['cause'], 'displaced_end_not_below_ts')

    def test_pair_votes(self):
        def geom(*xs):
            return [['H', str(x), '0', '0'] for x in xs]
        for xs, side in [((0, 1, 4), 'product'), ((0, 3, 4), 'reactant'),
                         ((0, 1, 2), 'ambiguous'), ((0, 2, 4), 'ambiguous')]:
            actual, pairs = displacement_side(dict(plus=geom(*xs), minus=geom(0, 2, 4)),
                                              dict(forming=[[1, 2]], breaking=[[2, 3]]))
            self.assertEqual((actual, len(pairs)), (side, 2))
