"""Plan-indexed Cartesian measurements. All atom numbers supplied by a plan are one-based."""
from itertools import combinations
from math import acos, atan2, copysign, degrees, dist, fsum, hypot, ulp


def atom_index(i, count):
    if type(i) is not int or not 1 <= i <= count:
        raise ValueError('atom index outside the planned geometry')
    return i - 1


def sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(a, b):
    return [a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0]]


def unit(v):
    length = hypot(*v)
    return [x/length for x in v]


def angle(a, b, c):
    cosine = dot(unit(sub(a, b)), unit(sub(c, b)))
    return degrees(acos(max(-1.0, min(1.0, cosine))))


def dihedral(a, b, c, d):
    axis = unit(sub(c, b))
    def perpendicular(v):
        projection = dot(v, axis)
        return sub(v, [projection*x for x in axis])
    v, w = perpendicular(sub(a, b)), perpendicular(sub(d, c))
    if not hypot(*cross(sub(a, b), sub(c, b))) or not hypot(*cross(sub(d, c), sub(c, b))):
        raise ZeroDivisionError('undefined dihedral')
    return degrees(atan2(dot(cross(axis, v), w), dot(v, w)))


def points(xyz, atoms, count):
    if len(atoms) != count or len(set(atoms)) != count:
        raise ValueError('wrong number of distinct atoms')
    return [xyz[atom_index(i, len(xyz))] for i in atoms]


def principal_frame(centered):
    """Eigenvalues and axes of the centered scatter matrix, by Jacobi rotations."""
    axes = range(3)
    matrix = [[fsum(p[i]*p[j] for p in centered) for j in axes] for i in axes]
    vectors = [[float(i == j) for j in axes] for i in axes]
    # Roundoff of the scatter matrix sets the precision of its eigendirections.
    precision = ulp(sum(matrix[i][i] for i in axes))
    while True:
        p, q = max(combinations(axes, 2), key=lambda ij: abs(matrix[ij[0]][ij[1]]))
        off = matrix[p][q]
        if abs(off) <= precision:
            break
        slope = (matrix[q][q] - matrix[p][p]) / (2 * off)
        tangent = copysign(1 / (abs(slope) + hypot(1, slope)), slope)
        cosine = 1 / hypot(1, tangent)
        sine = tangent * cosine
        matrix[p][p] -= tangent * off
        matrix[q][q] += tangent * off
        matrix[p][q] = matrix[q][p] = 0.0
        k = 3 - p - q  # Remaining axis of this 3-by-3 matrix.
        x, y = matrix[k][p], matrix[k][q]
        matrix[k][p] = matrix[p][k] = cosine*x - sine*y
        matrix[k][q] = matrix[q][k] = sine*x + cosine*y
        for row in vectors:
            x, y = row[p], row[q]
            row[p], row[q] = cosine*x - sine*y, sine*x + cosine*y
    return [matrix[i][i] for i in axes],list(zip(*vectors)),precision


def _plane_normal(centered):
    values, vectors, precision = principal_frame(centered)
    first, second, _ = sorted(range(3), key=values.__getitem__)
    if values[second] - values[first] <= precision:
        return None
    return unit(vectors[first])


def _ring_relation(xyz, desc, minimum):
    ring, a, b = (points(xyz, desc[k], len(desc[k])) for k in ('ring', 'a', 'b'))
    if len(ring) < 3 or not a or not b:
        raise ValueError('ring relation needs at least three ring atoms and two nonempty groups')
    centre = [fsum(values) / len(ring) for values in zip(*ring)]
    normal = _plane_normal([sub(p, centre) for p in ring])
    if normal is None:
        return None, None
    offsets = {name: fsum(dot(sub(p, centre), normal) for p in group) / len(group)
               for name, group in [('a', a), ('b', b)]}
    if min(abs(v) for v in offsets.values()) < minimum:
        return offsets, None
    return offsets, 'same_side' if offsets['a'] * offsets['b'] > 0 else 'opposite_sides'


def window_value(xyz, window):
    kind = window['kind']
    if kind == 'angle_sum':
        centre, *other = points(xyz, [window['centre'], *window['neighbours']], 4)
        return sum(angle(a, centre, b) for a, b in combinations(other, 2))
    if kind == 'angle':
        return angle(*points(xyz, window['atoms'], 3))
    if kind == 'dihedral':
        return abs(dihedral(*points(xyz, window['atoms'], 4)))
    if kind == 'distance':
        return dist(*points(xyz, window['atoms'], 2))
    raise ValueError('unknown geometry window kind')


def stereo_value(xyz, descriptor, rule):
    """Return the measured offsets or angle and the assigned stereo class."""
    kind = descriptor['kind']
    if kind == 'ring_relation':
        return _ring_relation(xyz, descriptor, rule['min_ring_offset_angstrom'])
    if kind == 'double_bond':
        value = abs(dihedral(*points(xyz, descriptor['atoms'], 4)))
        if value <= rule['max_cis_degrees']:
            return value, 'cis'
        if value >= rule['min_trans_degrees']:
            return value, 'trans'
        return value, None
    if kind == 'face':
        p, a, b, c = points(xyz, [descriptor['atom'], *descriptor['plane']], 4)
        value = dot(sub(p, a), unit(cross(sub(b, a), sub(c, a))))
        minimum = rule['min_face_distance_angstrom']
    elif kind == 'chirality':
        centre, *neighbors = points(xyz, [descriptor['centre'], *descriptor['neighbours']], 4)
        u, v, w = [unit(sub(n, centre)) for n in neighbors]
        value = dot(u, cross(v, w))
        minimum = rule['min_chirality_magnitude']
    else:
        raise ValueError('unknown stereo descriptor')
    return value, (1 if value > 0 else -1) if abs(value) >= minimum else None
