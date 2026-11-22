import unittest
from math import cos, dist, pi, sin

from agentdft.gates import evaluate
from tests.unit.test_general_gates import archive, ENERGY, NORMAL, STATE


class StereoAndWindowTests(unittest.TestCase):
    route = '# HF/test Opt=ModRedundant'
    orthogonal = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]

    def setUp(self):
        self.species = dict(id='model', atoms=['C'] * 4, bonds=[], charge=0, multiplicity=1, stereo=[])
        self.plan = dict(species=[self.species], temperature_k=300, pressure_atm=1)

    def log(self, xyz):
        rows = ''.join(f'{i} 6 0 {x} {y} {z}\n' for i, (x, y, z) in enumerate(xyz, 1))
        return (self.route + '\n-----\n' + STATE + 'The following ModRedundant input section has been read:\n'
                ' B 1 2 F\n\nInput orientation:\n-----\nCenter Atomic Atomic Coordinates\n'
                'Number Number Type X Y Z\n-----\n' + rows + '-----\n' + ENERGY + 'Stationary point found.\n'
                + archive([['C', *r] for r in xyz], -20) + NORMAL).encode()

    def constrained(self, xyz, **options):
        roles = dict(route=self.route, frozen_pairs=[dict(pair=[1, 2], target=dist(xyz[0], xyz[1]))], **options)
        return evaluate('constrained', self.log(xyz), self.plan, {}, roles=roles)

    def check_descriptor(self, desc, good, wrong, ambiguous):
        self.species.update(stereo=['planned'], stereo_descriptors=[desc])
        for xyz, status, reasons in [(good, 'PASS', []), (wrong, 'HOLD', ['stereo_mismatch']),
                                     (ambiguous, 'HOLD', ['stereo_ambiguous'])]:
            with self.subTest(desc=desc['kind'], xyz=xyz):
                verdict = self.constrained(xyz)
                self.assertEqual((verdict['disposition'], verdict['reasons']), (status, reasons))
                row = next(c for c in verdict['checks'] if c['check'] == 'job ' + desc['kind'])
                self.assertIsNotNone(row['value']['value'])

    def test_chirality(self):
        base = self.orthogonal[:3]
        self.check_descriptor(dict(kind='chirality', centre=1, neighbours=[2, 3, 4], expected=1),
                              self.orthogonal, base + [(0, 0, -1)], base + [(1, 1, 0.01)])

    def test_face(self):
        base = self.orthogonal[:3]
        self.check_descriptor(dict(kind='face', atom=4, plane=[1, 2, 3], expected=1),
                              base + [(0, 0, 0.30)], base + [(0, 0, -1)], base + [(0, 0, 0.29)])

    def test_double_bond(self):
        axis = [(0, 1, 0), (0, 0, 0), (1, 0, 0)]
        cis, trans, intermediate = [axis + [tip] for tip in [(1, 1, 0), (1, -1, 0), (1, 0, 1)]]
        for label, good, wrong in [('cis', cis, trans), ('trans', trans, cis)]:
            self.check_descriptor(dict(kind='double_bond', atoms=[1, 2, 3, 4], expected=label),
                                  good, wrong, intermediate)

    def test_ring_relation(self):
        def rotate_and_translate(x, y, z):
            u = cos(0.6)*x + sin(0.6)*z
            v = -sin(0.6)*x + cos(0.6)*z
            return (3 + u, 2 + cos(0.8)*y - sin(0.8)*v, -4 + sin(0.8)*y + cos(0.8)*v)

        for n in (5, 6):
            angles = [2*pi*i/n for i in range(n)]
            # The pucker is orthogonal to both in-plane coordinates: the fitted plane is z=0.
            ring = [rotate_and_translate(cos(t), sin(t), 0.2*cos(2*t)) for t in angles]
            self.species['atoms'] = ['C'] * (n+3)
            for ref, near, far, expected, reason in [
                    (0.6, -0.1, 0.9, 'same_side', None),
                    (0.6, 0.1, -0.9, 'opposite_sides', None),
                    (0.6, 0.1, -0.9, 'same_side', 'stereo_mismatch'),
                    (0.6, -0.8, 0.9, 'opposite_sides', 'stereo_ambiguous'),
                    (0.2, 0.7, 0.9, 'same_side', 'stereo_ambiguous')]:
                with self.subTest(n=n, ref=ref, near=near, far=far, expected=expected):
                    xyz = ring + [rotate_and_translate(x, 0, z) for x, z in enumerate((ref, near, far))]
                    desc = dict(kind='ring_relation', ring=list(range(1, n+1)), a=[n+1], b=[n+2, n+3],
                                expected=expected)
                    verdict = self.constrained(xyz, stereo_descriptors=[desc])
                    self.assertEqual(verdict['disposition'], 'HOLD' if reason else 'PASS')
                    self.assertEqual(verdict['reasons'], [reason] if reason else [])
                    row = next(c for c in verdict['checks'] if c['check'] == 'job ring_relation')
                    offsets = row['value']['value']
                    self.assertAlmostEqual(abs(offsets['a']), abs(ref))
                    self.assertAlmostEqual(abs(offsets['b']), abs((near + far)/2))

    def test_ring_offset_boundary_and_plane_degeneracy(self):
        desc = dict(kind='ring_relation', ring=[1, 2, 3], a=[4], b=[5], expected='opposite_sides')
        xyz = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, -0.30), (0, 0, 0.30)]
        self.species['atoms'] = ['C'] * len(xyz)
        self.assertEqual(self.constrained(xyz, stereo_descriptors=[desc])['disposition'], 'PASS')
        xyz[2] = (2, 0, 0)
        self.assertEqual(self.constrained(xyz, stereo_descriptors=[desc])['reasons'], ['stereo_ambiguous'])

    def test_planned_windows(self):
        cases = [(dict(kind='distance', atoms=[1, 2]), 1), (dict(kind='angle', atoms=[2, 1, 3]), 90),
                 (dict(kind='dihedral', atoms=[2, 1, 3, 4]), 90),
                 (dict(kind='angle_sum', centre=1, neighbours=[2, 3, 4]), 270)]
        for window, expected in cases:
            for lower, status in [(expected - 0.5, 'PASS'), (expected + 0.5, 'HOLD')]:
                with self.subTest(window=window['kind'], lower=lower):
                    result = self.constrained(self.orthogonal, geometry_windows=[dict(window, min=lower, max=expected+1)])
                    self.assertEqual(result['disposition'], status, result['reasons'])
                    self.assertEqual(result['reasons'], ['geometry_window'] if status == 'HOLD' else [])
                    row = next(c for c in result['checks'] if c['check'] == 'geometry window')
                    self.assertAlmostEqual(row['value']['value'], expected)

    def test_mirror_minimum_identity(self):
        desc = dict(kind='chirality', centre=1, neighbours=[2, 3, 4], expected=1)
        raw = self.log(self.orthogonal)
        mirror = self.log(self.orthogonal[:3] + [(0, 0, -1)])
        roles = dict(intended_bonds=[], parent_bonds=[], stereo_descriptors=[desc])
        for parent, sign, outcome in [(raw, 1, 'SAME'), (mirror, -1, 'DISTINCT')]:
            roles['parent_stereo_descriptors'] = [dict(desc, expected=sign)]
            result = evaluate('same_minimum', raw, self.plan, {}, roles=roles, parent_raw=parent)
            self.assertEqual(result['measurements']['outcome'], outcome)
            self.assertEqual(result['disposition'], 'PASS' if outcome == 'SAME' else 'HOLD')
            if sign == -1:
                self.assertEqual(result['reasons'], ['stereo_mismatch', 'distinct_structure'])
