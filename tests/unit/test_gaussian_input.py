import unittest

from agentdft.codes.gaussian16 import render
from agentdft.io import DATA, EXAMPLE, read_json


class GaussianInputTests(unittest.TestCase):
    """Guards found by the first live pilot: Gaussian refuses integer coordinates."""

    def setUp(self):
        self.plan = read_json(EXAMPLE / 'plan.json')
        self.protocol = read_json(DATA / 'references/protocols' / (self.plan['protocol_id'] + '.json'))

    def geometry(self):
        lines = (EXAMPLE / 'ethylene.xyz').read_bytes().splitlines()
        return b'\n'.join(lines[2:]) + b'\n'

    def test_example_coordinates_have_decimal_points(self):
        text = render('minimum', self.plan, self.protocol, self.geometry()).decode()
        atoms = text.split('\n\n')[2].splitlines()[1:]
        self.assertEqual(len(atoms), 6)
        for line in atoms:
            for value in line.split()[1:]:
                self.assertIn('.', value, line)

    def test_integer_coordinate_is_refused(self):
        bad = self.geometry().replace(b' 0.000000000', b' 0', 1)
        self.assertNotEqual(bad, self.geometry())
        for kind in ('minimum', 'single_point'):
            with self.assertRaises(ValueError):
                render(kind, self.plan, self.protocol, bad)

    def test_empty_geometry_is_refused(self):
        with self.assertRaises(ValueError):
            render('minimum', self.plan, self.protocol, b'\n')
