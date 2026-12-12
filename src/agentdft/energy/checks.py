"""Read-only comparisons of the Gaussian observations used by one energy table."""
from collections import Counter
from decimal import Decimal

ROUTE_FIELDS = ('method_basis', 'grid', 'solvation', 'dispersion')


def frequency_values(step):
    thermal = step['thermal']
    return dict(electronic=step.get('energy'), enthalpy=thermal.get('thermal_enthalpy'),
                free_energy=thermal.get('thermal_free_energy'),
                rotational=step.get('rotational_constants_ghz'))


def duplicate_test(rule, left, right):
    """Compare printed frequency-job quantities at the precision of the printed numbers."""
    def delta(a, b):
        return abs(Decimal(str(a)) - Decimal(str(b)))

    differences = {}
    for field in ('electronic', 'enthalpy', 'free_energy'):
        a, b = left.get(field), right.get(field)
        differences[field + '_hartree'] = delta(a, b) if a is not None and b is not None else None
    a, b = left.get('rotational'), right.get('rotational')
    rotation = None
    if a and b and len(a) == len(b) == 3:
        rotation = sum(delta(x, y)**2 for x, y in zip(a, b)).sqrt()
    result = 'NOT TESTED'
    if rotation is not None and None not in differences.values():
        same = (max(differences.values()) < Decimal(str(rule['max_energy_difference_hartree']))
                and rotation < Decimal(str(rule['max_rotational_difference_ghz'])))
        result = 'DUPLICATE' if same else 'DISTINCT'
    differences['rotational_ghz'] = rotation
    return dict(result=result, differences={k: float(v) if v is not None else None
                                            for k, v in differences.items()})


def route_values(route):
    words = route.lower().split()
    method = next((w for w in words if '/' in w and '=' not in w), 'none')
    return (method, *(next((w for w in words if w.startswith(prefix)), 'none')
                      for prefix in ('int', 'scrf', 'empiricaldispersion')))


def job_level(steps):
    build = next(((s['build'], s['build_date']) for s in steps if 'build' in s), None)
    routes = tuple(sorted({route_values(s['route']) for s in steps if s.get('route')}))
    return dict(build=build, routes=routes)


def _common(values):
    counts = Counter(values).most_common(2)
    if counts and (len(counts) == 1 or counts[0][1] > counts[1][1]):
        return counts[0][0]


def _routes(values):
    return [dict(zip(ROUTE_FIELDS, route)) for route in values] if values is not None else None


def level_test(rule, jobs):
    """Count each contributing job once, including when multiple states use its output."""
    jobs = list(jobs)
    unique = {(j['kind'], j.get('attempt', j['job'])): j for j in jobs}
    builds = [j['build'] for j in unique.values() if j['build']]
    build = _common(builds)
    common = {kind: _common(j['routes'] for j in unique.values() if j['kind'] == kind)
              for kind in sorted({j['kind'] for j in jobs})}
    differing, missing = [], []
    for j in jobs:
        program = j['build']
        identity = {k: j[k] for k in ('state', 'job', 'attempt', 'kind') if k in j}
        if not program:
            missing.append(identity)
        if (program and program != build) or j['routes'] != common[j['kind']]:
            differing.append(dict(identity, build=program[0] if program else None,
                                  date=program[1] if program else None, routes=_routes(j['routes'])))
    return dict(result='DIFFERENT' if differing else 'SAME', build=build[0] if build else None,
                date=build[1] if build else None, routes={k: _routes(v) for k, v in common.items()},
                differing=differing, missing_build=missing, on_difference=rule['on_difference'])
