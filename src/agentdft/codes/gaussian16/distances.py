"""Constrained starting geometries. All planned atom numbers are one-based."""
from math import dist as separation, hypot, isfinite


from ...io import DATA, read_json


def preparation_limits():
    return read_json(DATA / 'references/geometry-preparation.json')


def dist(xyz, i, j):
    return separation(xyz[i-1], xyz[j-1])


def sub(x, y):
    return [a-b for a, b in zip(x, y)]


def norm(v):
    return hypot(*v)


def closest_contact(xyz, adjacency, pairs, moving=None):
    excluded = {frozenset(pair) for pair, target in pairs}
    return min((dist(xyz, i, j) for i in adjacency for j in adjacency if i < j
                and j not in adjacency[i] and frozenset((i,j)) not in excluded
                and (moving is None or (i in moving) != (j in moving))), default=float('inf'))


def set_distances(xyz, frozen, move, bonds, limits=None):
    if limits is None:
        limits = preparation_limits()
    pairs = [(tuple(f['pair']), f['target']) for f in frozen]
    moving = set(move['atoms'])
    atoms = set(range(1, len(xyz)+1))
    if not moving or not moving <= atoms:
        raise ValueError('invalid moving group')
    adj = {i: set() for i in atoms}
    for i,j in bonds:
        adj[i].add(j)
        adj[j].add(i)
    cut = {i: set(neighbors) for i,neighbors in adj.items()}
    for (i,j), target in pairs:
        if i == j or not {i,j} <= atoms or not {i,j} & moving or not isfinite(target) or target <= 0:
            raise ValueError('invalid distance target or moving group')
        cut[i].discard(j)
        cut[j].discard(i)
    if move.get('method') == 'relax':
        return _relax_to_distances(xyz, pairs, cut, adj, moving, move.get('contacts', []), limits)
    if any((i in moving) == (j in moving) for (i,j), target in pairs):
        raise ValueError('each target must cross the moving group')
    shift = [0.0]*3
    for _ in range(2000):
        worst = 0.0
        for (i,j), target in pairs:
            m,f = (i,j) if i in moving else (j,i)
            r = [xyz[m-1][k] + shift[k] - xyz[f-1][k] for k in range(3)]
            length = norm(r)
            if not length:
                raise ValueError('coincident frozen atoms')
            worst = max(worst, abs(target-length))
            shift = [shift[k] + (target-length)*r[k]/length for k in range(3)]
        if worst < 1e-10:
            break
    out = [[v + (shift[k] if i in moving else 0) for k,v in enumerate(row)] for i,row in enumerate(xyz,1)]
    outside_target = any(abs(dist(out, *pair)-target) > limits['target_tolerance_angstrom'] for pair,target in pairs)
    if outside_target or closest_contact(out, adj, pairs, moving) < limits['min_translated_contact_angstrom']:
        raise ValueError('distance adjustment cannot preserve the requested geometry')
    return out


def _relax_to_distances(X, pairs, adj, adj0, moving, contacts, limits):
    n = len(X)
    terms = []
    for i in range(1, n + 1):
        depth, frontier = {i: 0}, [i]
        for dd in (1, 2, 3):
            nxt = []
            for a in frontier:
                for b in adj[a]:
                    if b not in depth:
                        depth[b] = dd
                        nxt.append(b)
            frontier = nxt
        terms += [(i, j, dist(X, i, j), {1: 10.0, 2: 4.0, 3: 0.4}[dd]) for j, dd in depth.items() if j > i]
    terms += [(i, j, dist(X, i, j), 1.0) for i, j in contacts]
    start = {q: dist(X, *q) for q, _ in pairs}
    Y = [list(x) for x in X]

    def fg(Z, tp):
        f, g = 0.0, [[0.0, 0.0, 0.0] for _ in range(n)]
        for i, j, d0, w in terms + tp:
            r = sub(Z[i - 1], Z[j - 1])
            d = norm(r)
            f += w * (d - d0) ** 2
            c = 2.0 * w * (d - d0) / d
            for k in range(3):
                g[i - 1][k] += c * r[k]
                g[j - 1][k] -= c * r[k]
        return f, g

    step = 1e-3
    for stage in range(1, 11):                      # raise the targets in ten equal parts
        tp = [(q[0], q[1], start[q] + (L - start[q]) * stage / 10.0, 300.0) for q, L in pairs]
        f, g = fg(Y, tp)
        for _ in range(400):
            for _try in range(30):
                Z = [[Y[a][k] - step * g[a][k] for k in range(3)] if a + 1 in moving else Y[a][:] for a in range(n)]
                f2, g2 = fg(Z, tp)
                if f2 < f:
                    Y, f, g, step = Z, f2, g2, step * 1.3
                    break
                step *= 0.5
            else:
                break
    for _ in range(200):                            # make the target lengths exact
        for (i, j), L in pairs:
            r = sub(Y[i - 1], Y[j - 1])
            c = (L - norm(r)) / (norm(r) * ((i in moving) + (j in moving)))
            for k in range(3):
                if i in moving:
                    Y[i - 1][k] += c * r[k]
                if j in moving:
                    Y[j - 1][k] -= c * r[k]
    for (i, j), L in pairs:
        if abs(dist(Y, i, j) - L) > limits['target_tolerance_angstrom']:
            raise ValueError("could not reach the target distances")
    bond = max((abs(dist(Y, i, j) - d0) for i, j, d0, weight in terms if weight == 10.0), default=0)
    if bond > limits['max_relaxed_bond_change_angstrom'] or closest_contact(Y, adj0, pairs) < limits['min_relaxed_contact_angstrom']:
        raise ValueError('distance adjustment distorts the starting geometry')
    return Y
