"""Evidence-backed Gaussian qualification and site comparison."""
from decimal import Decimal
from itertools import combinations
from math import dist, isfinite, sqrt
import re

from ..codes.gaussian16.parser import H2K, Z_BY_SYMBOL, number, parse
from .planned import spin, spin_density
from .geometry import atom_index as _atom, dot as _dot, sub as _sub, stereo_value, window_value
from ..io import DATA, read_json


def verdict(kind, status, reasons, measurements=None, locations=None, warnings=None, revision=0):
    return dict(schema=1, gate=kind, revision=revision, disposition=status, reasons=reasons,
                warnings=warnings or [], measurements=measurements or {}, locations=locations or {})


def gaussian_diagnostics(checked):
    for check in checked.get('checks', []):
        if check['check'] == 'Gaussian diagnostic' and not check['ok']:
            value = check['value']
            yield from value if isinstance(value, list) else [value]


def coords(rows):
    return [tuple(number(v) for v in row[1:]) for row in rows]


def distances(xyz):
    return [dist(a, b) for a, b in combinations(xyz, 2)]


def compare(minimum, pilot, legacy_expected=None):
    """Compare corresponding atom pairs and sorted modes using the project's pinned reference."""
    m = minimum['measurements']
    deviations, reasons = {}, []
    if not {'energy_hartree', 'final_geometry', 'frequencies_cm1'} <= m.keys():
        reasons.append('missing_minimum_measurements')
    else:
        if pilot['revision'] == 0:
            # Only already-created projects can have this older, two-file reference.
            reference_xyz = legacy_expected['final_xyz']
            reference_modes = legacy_expected['frequencies_cm1']
        else:
            reference_xyz = [r[1:] for r in pilot['reference_final_geometry_angstrom']]
            reference_modes = pilot['reference_frequencies_cm1']
        actual_xyz = coords(m['final_geometry'])
        pairs = {'energy_hartree': ([m['energy_hartree']], [pilot['reference_energy_hartree']]),
                 'distance_angstrom': (distances(actual_xyz), distances(reference_xyz)),
                 'frequency_cm1': (sorted(m['frequencies_cm1']), sorted(reference_modes))}
        for key, (actual, expected) in pairs.items():
            if len(actual) != len(expected) or not actual:
                reasons.append('pilot_count_' + key)
                continue
            deviations[key] = max(abs(a - b) for a, b in zip(actual, expected))
            if deviations[key] > pilot['tolerances'][key]:
                reasons.append('pilot_difference_' + key)
    measurements = {'pilot_max_deviations': deviations}
    for key in ('low_frequencies_before_projection_cm1', 'rotation_translation_residuals_cm1', 'largest_residual_cm1'):
        if key in m:
            measurements[key] = m[key]
    return verdict('comparison', 'HOLD' if reasons else 'PASS', reasons,
                   measurements, minimum['locations'], revision=pilot['revision'])


def _residuals(low, projected, rigid_modes, coordinates):
    """Return the rotations and translations among Gaussian's lowest frequencies before projection.

    The printed rows hold the nine lowest values (fewer for a very small molecule): the rigid-body
    motions together with the lowest vibrations, an imaginary one first. The vibrations are the
    entries that pair most closely, in order, with the lowest projected frequencies; the rest are
    the residuals. Without the complete rows there is no measurement.
    """
    vibrations = len(low) - rigid_modes
    if len(low) != min(coordinates, 9) or low != sorted(low) or not 0 <= vibrations <= len(projected):
        return None
    lowest = sorted(projected)[:vibrations]
    paired = min(combinations(range(len(low)), vibrations),
                 key=lambda kept: sum(abs(low[i] - value) for i, value in zip(kept, lowest)))
    return [value for i, value in enumerate(low) if i not in paired]


class Gate:
    def __init__(self, kind, revision):
        self.rec = verdict(kind, 'PASS', [], revision=revision)
        self.rec['checks'] = []
        self.failures = []

    def check(self, name, ok, value, limit, code, severity='HOLD'):
        self.rec['checks'].append(dict(check=name, ok=bool(ok), value=value, limit=limit))
        if not ok:
            self.failures.append((code, severity))
        return ok

    def finish(self):
        for status in ('ERROR', 'HOLD', 'RETRY'):
            codes = [c for c, severity in self.failures if severity == status]
            if codes:
                self.rec['disposition'] = status
                if status == 'RETRY':
                    self.rec['retry_code'] = codes[0]
                break
        self.rec['reasons'] = list(dict.fromkeys(c for c, _ in self.failures))
        return self.rec


def _basics(g, links, count, rule, exact=False):
    outcomes = rule['termination']
    errors = [e for link in links for e in link['errors']]
    if errors:
        for error in errors:
            code = error['code']
            g.check('Gaussian diagnostic', False, error, 'absent', code, outcomes[code])
        return False
    abnormal = [t for link in links for t in link['terminations'] if t['kind'] == 'error']
    if abnormal:
        return g.check('error termination', False, abnormal, [], 'error_termination', outcomes['error_termination'])
    normals = sum(link['normal'] for link in links)
    if not g.check('completed steps', normals >= count and all(link['normal'] for link in links),
                   normals, count, 'incomplete', outcomes['incomplete']):
        return False
    diagnostics = [e for link in links for e in link.get('parse_errors', [])]
    if diagnostics:
        return g.check('complete geometry records', False, diagnostics, [], 'invalid_evidence', 'ERROR')
    return not exact or g.check('step count', normals == count, normals, count, 'step_count')


def _route(route):
    return ''.join(route.lower().split())


def _input_routes(raw):
    routes = []
    for deck in re.split(rb'(?im)^[ \t]*--Link1--[ \t]*\r?$', raw):
        match = re.search(rb'(?m)^[ \t]*(#[^\r\n]*(?:\r?\n(?![ \t]*\r?$)[^\r\n]+)*)', deck)
        if not match:
            raise ValueError('missing route in generated input')
        routes.append(match[1].decode())
    return routes


def _pair(pair, count):
    i, j = (_atom(i, count) for i in pair)
    if i == j:
        raise ValueError('self pair')
    return i, j


def _distance(xyz, pair):
    i, j = _pair(pair, len(xyz))
    return dist(xyz[i], xyz[j])


def _bonds(edges, count):
    return {tuple(sorted(_pair(pair, count))) for pair in edges}


def _windows(g, xyz, roles):
    windows = [dict(kind='distance', atoms=w['pair'], min=w['min'], max=w['max'])
               for w in roles.get('distance_windows', [])]
    for window in windows + roles.get('geometry_windows', []):
        try:
            value = window_value(xyz, window)
        except ZeroDivisionError:
            value = None
        lo, hi = window['min'], window['max']
        ok = value is not None and (lo is None or lo <= value) and (hi is None or value <= hi)
        g.check('geometry window', ok, dict(kind=window['kind'], value=value), window, 'geometry_window')


def _stereo(g, rows, labels, descriptors, rule, tag):
    outcomes = {}
    if labels and not descriptors:
        g.check(tag + ' stereo descriptors', False, labels, 'planned descriptors', 'rule_not_authored', 'ERROR')
    xyz = coords(rows)
    for desc in descriptors:
        kind = desc['kind']
        expected = desc['expected']
        classes = {'double_bond': ('cis', 'trans'), 'ring_relation': ('same_side', 'opposite_sides')}
        if expected not in classes.get(kind, (-1, 1)):
            raise ValueError('invalid expected descriptor outcome')
        try:
            value, outcome = stereo_value(xyz, desc, rule)
        except ZeroDivisionError:
            value, outcome = None, None
        limit = expected
        if kind == 'ring_relation':
            atoms = {name: desc[name] for name in ('ring', 'a', 'b')}
            groups = sorted(tuple(sorted(atoms[name])) for name in ('a', 'b'))
            key = (kind, tuple(sorted(atoms['ring'])), *groups)
            limit = dict(expected=expected, min_offset_angstrom=rule['min_ring_offset_angstrom'])
        elif kind == 'double_bond':
            atoms = desc['atoms']
        elif kind == 'chirality':
            atoms = [desc['centre'], *desc['neighbours']]
        else:
            atoms = [desc['atom'], *desc['plane']]
        if kind != 'ring_relation':
            key = (kind, *atoms)
        if key in outcomes and outcomes[key] != outcome:
            raise ValueError('conflicting stereo observations')
        outcomes[key] = outcome
        g.check(tag + ' ' + kind, outcome == expected, dict(value=value, outcome=outcome, atoms=atoms),
                limit, rule['ambiguous_reason'] if outcome is None else rule['mismatch_reason'], rule['failure'])
    return outcomes


def _consistency(g, link, plan, rule, *, thermal=False, tag='job', open_path=False):
    """Compare native evidence within one final execution step."""
    def difference(name, a, b, limit):
        delta = None if a is None or b is None else float(abs(Decimal(str(a)) - Decimal(str(b))))
        g.check(tag + ' ' + name, delta is not None and delta <= rule[limit],
                dict(observed=a, reference=b, difference=delta), rule[limit], rule['failure'], rule['disposition'])

    values = link['thermal']
    if thermal or 'temperature_k' in values or 'pressure_atm' in values:
        difference('temperature', values.get('temperature_k'), plan['temperature_k'], 'max_temperature_difference_k')
        difference('pressure', values.get('pressure_atm'), plan['pressure_atm'], 'max_pressure_difference_atm')
    if thermal or 'gibbs_correction' in values or 'thermal_free_energy' in values:
        total = None
        if 'energy' in link and 'gibbs_correction' in values:
            total = float(Decimal(str(link['energy'])) + Decimal(str(values['gibbs_correction'])))
        difference('Gibbs energy', values.get('thermal_free_energy'), total, 'max_gibbs_residual_hartree')
    archive = link['archives'][-1] if link['archives'] else {}
    if not archive and open_path:
        return
    locations = g.rec['locations'].setdefault('archives', {})
    locations[tag] = archive.get('locations', {})
    difference('archive energy', archive.get('HF'), link.get('energy'), 'max_archive_energy_difference_hartree')
    atoms = archive.get('atoms', [])
    rows = link.get('geometry', [])
    maximum = None
    if rows and [Z_BY_SYMBOL[r[0]] for r in rows] == [a[1] for a in atoms]:
        maximum = max((abs(x-y) for x,y in zip(distances(coords(rows)), distances([a[2:] for a in atoms]))), default=0.0)
    limit = rule['max_archive_geometry_difference_angstrom']
    g.check(tag + ' archive distance matrix', maximum is not None and maximum <= limit,
            maximum, limit, rule['failure'], rule['disposition'])


def _connectivity(g, rows, edges, rule, gate_dir):
    radii = read_json(gate_dir / rule['radii'])['radii']
    symbols, xyz = [r[0] for r in rows], coords(rows)
    if any(s not in radii for s in symbols):
        raise FileNotFoundError('radius')
    intended = _bonds(edges, len(rows))
    failures, bonded, nonbonded = [], [], []
    for i, j in combinations(range(len(rows)), 2):
        scale = dist(xyz[i], xyz[j]) / (radii[symbols[i]] + radii[symbols[j]])
        (bonded if (i, j) in intended else nonbonded).append(scale)
        ok = (rule['min_bond_scale'] <= scale <= rule['max_bond_scale'] if (i,j) in intended
              else scale >= rule['min_nonbond_scale'])
        if not ok:
            failures.append(dict(pair=[i+1,j+1], scale=scale))
    measured = dict(min_bond_scale=min(bonded, default=None), max_bond_scale=max(bonded, default=None),
                    min_nonbond_scale=min(nonbonded, default=None), failing_pairs=failures)
    g.check('intended bonds and nonbonded contacts', not failures, measured,
            {k:rule[k] for k in ('min_bond_scale','max_bond_scale','min_nonbond_scale')}, 'connectivity_mismatch')
    if g.rec['gate'] == 'minimum' and rule['revision'] >= 3:
        definition = rule['bonded_definition']
        measured = bonded_cases(rows, edges, definition, read_json(gate_dir / definition['radii']))
        g.check('bonded definition', not measured['failing_pairs'], measured, definition['bonded'],
                definition['failure_reason'])


def bonded_cases(rows, edges, rule, radii):
    """Return the planned bond and unplanned contact closest to crossing their limits."""
    symbols, xyz = [row[0] for row in rows], coords(rows)
    vdw, cov = radii['van_der_waals'], radii['covalent']
    if any(s not in vdw or s not in cov for s in symbols):
        raise FileNotFoundError('radius')
    intended = _bonds(edges, len(rows))
    longest = closest = None
    failures = []
    for i, j in combinations(range(len(rows)), 2):
        a, b = symbols[i], symbols[j]
        limit = max(rule['van_der_waals_fraction'] * (vdw[a] + vdw[b]),
                    rule['covalent_fraction'] * (cov[a] + cov[b]))
        distance = dist(xyz[i], xyz[j])
        planned = (i, j) in intended
        case = dict(pair=[i+1, j+1], intended=planned, distance_angstrom=distance,
                    limit_angstrom=limit, ratio=distance/limit)
        if planned and (longest is None or case['ratio'] > longest['ratio']):
            longest = case
        if not planned and (closest is None or case['ratio'] < closest['ratio']):
            closest = case
        if (distance < limit) != planned:
            failures.append(case)
    return dict(longest_planned=longest, closest_unplanned=closest, failing_pairs=failures)


def _recheck(g, opt, freq, rule):
    table = freq['tables'][-1] if freq['tables'] else {}
    flags = freq['flags']
    complete = len(flags) == 4
    stationary = [bool(step.get('stationary')) for step in (opt, freq)]
    misses = [k for k, v in flags.items() if v == 'NO']
    de = table.get('predicted_change')
    limit = rule['max_predicted_change_hartree']
    waived = (complete and stationary[0] and misses and all('Displacement' in k for k in misses)
              and all(flags.get(k) == 'YES' for k in ('Maximum Force', 'RMS Force'))
              and de is not None and abs(de) <= limit)
    if waived:
        g.rec['warnings'].append(rule['waiver_note'])
    g.check('frequency geometry convergence', (complete and not misses and all(stationary)) or waived,
            dict(flags=flags, stationary=stationary, predicted_change=de),
            dict(requirement=rule['recheck'], waiver=rule['waiver'], displacement_waiver=limit), rule['recheck_retry_code'], 'RETRY')


def _mode_pattern(g, freq, mode, roles, rule):
    if not g.check('complete mode in frequency frame', mode['complete'], mode['line'], 'one vector per atom',
                   'mode_vectors'):
        return
    pairs = roles['reacting_pairs']
    if not pairs:
        raise ValueError('reaction mode needs reacting pairs')
    xyz = coords(freq['mode_frame']['rows'])
    d = mode['vectors']
    n2 = [_dot(row, row) for row in d]
    total = sum(n2)
    if not total:
        raise ValueError('zero displacement vector')

    def projection(pair):
        i, j = _pair(pair, len(d))
        axis = _sub(xyz[i], xyz[j])
        length = dist(xyz[i], xyz[j])
        return _dot(_sub(d[i], d[j]), axis) / (length * sqrt(total))

    def share(atoms):
        return sum(n2[_atom(i, len(d))] for i in set(atoms)) / total

    core = set(roles.get('core_atoms', []))
    signs = []
    for entry in pairs:
        value = projection(entry['pair'])
        core.update(entry['pair'])
        signs.append(value * {'forming':1, 'breaking':-1}[entry['sense']])
        g.check('reacting pair projection', abs(value) >= rule['min_projection'],
                dict(pair=entry['pair'], projection=value), rule['min_projection'], 'mode_projection')
    g.check('reaction mode signs', all(v > 0 for v in signs) or all(v < 0 for v in signs),
            signs, rule['signs'], 'mode_signs')
    g.check('reacting core share', share(core) >= rule['min_core_share'], share(core), rule['min_core_share'], 'mode_core')
    for group in roles.get('spectator_groups', []):
        value = share(group)
        g.check('spectator share', value <= rule['max_spectator_share'], dict(atoms=group, share=value),
                rule['max_spectator_share'], 'mode_spectator')
    for entry in roles.get('nontransferring_atoms', []):
        atom = entry['atom']
        value = projection([atom, entry['attached_to']])
        g.check('nontransferring atom stretch', abs(value) <= rule['max_stretch'],
                dict(atom=atom, projection=value), rule['max_stretch'], 'mode_stretch')
        g.check('nontransferring atom share', share([atom]) <= rule['max_atom_share'],
                dict(atom=atom, share=share([atom])), rule['max_atom_share'], 'mode_atom')


def _optimization(g, kind, links, plan, species, roles, rule, gate_dir, routes, consistency, stereo):
    expected = routes[0] if routes else ''
    # The frequency link can print a different allocation for its recheck.
    for link in links:
        route = link.get('route', '')
        if 'step_allocation' not in link or (route and not re.search(r'\bOpt\b', route, re.I)):
            continue
        allocation = link['step_allocation'].copy()
        allocation['applied'] = min(allocation['in_this_run'], allocation['maximum_allowed'])
        request = re.search(r'\bOpt=\([^)]*\bMaxCycles=(\d+)', route, re.I)
        if request:
            allocation['requested'] = int(request[1])
        g.rec['measurements']['optimization_step_limit'] = allocation
        for error in link['errors']:
            if error['code'] == 'max_steps':
                error['step_limit'] = allocation
    constrained = kind == 'constrained'
    with_freq = not constrained or any(re.search(r'\bfreq\b', route, re.I) for route in routes)
    required = roles.get('required_terminations', rule.get('normal_terminations', 1 + int(with_freq)))
    if required < (1 + int(with_freq)):
        raise ValueError('too few planned terminations')
    if not _basics(g, links, required, rule):
        return
    if kind == 'minimum':
        radii = read_json(gate_dir / rule['radii'])['radii']
        if any(s not in radii for s in species['atoms']):
            raise FileNotFoundError('radius')
    # The final frequency step and its own optimization must both supply evidence.
    opt = links[-2] if with_freq else links[-1]
    freq = links[-1]
    echoes = [s.get('route', '') for s in links]
    matched = bool(routes) and all(routes) and [_route(r) for r in echoes[:len(routes)]] == [_route(r) for r in routes]
    if len(routes) == 1 and with_freq:
        matched = matched and len(links) == 2 and re.search(r'\bfreq\b', echoes[-1], re.I)
    else:
        matched = matched and len(echoes) == len(routes)
    if not g.check('generated input route', matched, echoes, routes, 'input_mismatch', rule['route_mismatch']):
        return
    if not constrained:
        g.check('optimization table recorded', len(opt['flags']) == 4, opt['convergence'],
                'four printed flags', 'incomplete_optimization_table', 'ERROR')
        _recheck(g, opt, freq, rule)
    else:
        g.check('optimization stationary point', opt.get('stationary'), opt['locations'].get('stationary'),
                True, 'stationary_point_missing')
    _consistency(g, freq, plan, consistency, thermal=with_freq)
    if not constrained:
        if re.search(r'\bopt\s*=\s*(?:tight\b|\([^)]*\btight\b)', expected, re.I):
            threshold = opt['convergence'].get('Maximum Force', {}).get('threshold')
            g.check('tight maximum force threshold', threshold == rule['tight_force_threshold'],
                    threshold, rule['tight_force_threshold'], 'tight_threshold')
    rows = freq['geometry']
    xyz = coords(rows)
    g.check('planned atom order', [r[0] for r in rows] == species['atoms'], [r[0] for r in rows],
            species['atoms'], 'atom_order')
    _windows(g, xyz, roles)
    _stereo(g, rows, species.get('stereo', []),
            species.get('stereo_descriptors', []) + roles.get('stereo_descriptors', []), stereo, 'job')
    if constrained:
        frozen = roles['frozen_pairs']
        if not frozen:
            raise ValueError('missing planned frozen pairs')
        found = sorted(sorted(p['pair']) for p in opt['frozen'])
        want = sorted(sorted(p['pair']) for p in frozen)
        g.check('echoed frozen pairs', found == want, found, want, 'frozen_pairs')
        initial = coords(opt['frames'][0]['rows'])
        for entry in frozen:
            final = _distance(xyz, entry['pair'])
            delta = abs(final - entry['target'])
            g.check('frozen target error', delta <= rule['max_frozen_error_angstrom'],
                    dict(pair=entry['pair'], error=delta), rule['max_frozen_error_angstrom'], 'frozen_distance')
            drift = abs(final - _distance(initial, entry['pair']))
            g.check('frozen distance drift', drift <= rule['max_frozen_error_angstrom'],
                    dict(pair=entry['pair'], drift=drift), rule['max_frozen_error_angstrom'], 'frozen_distance')
    if not with_freq:
        return
    m = g.rec['measurements']
    m.update(final_geometry=rows, opt_flags=opt['flags'], frequency_flags=freq['flags'],
             opt_convergence=opt['convergence'], frequency_convergence=freq['convergence'],
             frequencies_cm1=freq['frequencies'], thermochemistry=freq['thermal'])
    for key in ('basis_functions', 'thermal_residuals_hartree', 'quasi_rrho_shift_hartree'):
        if key in freq:
            m[key] = freq[key]
    if not constrained:
        m['energy_hartree'] = freq['energy']
        thermal = freq['thermal']
        if not all(key in thermal for key in ('enthalpy_correction','symmetry_number')):
            raise ValueError('incomplete thermochemistry')
    rigid_modes = 5 if species['linear'] else 6
    count = 3 * len(rows) - rigid_modes
    if 'low_frequencies' in freq:
        m['low_frequencies_before_projection_cm1'] = freq['low_frequencies']
        residuals = _residuals(freq['low_frequencies'], freq['frequencies'], rigid_modes, 3 * len(rows))
        if residuals is not None:
            m.update(rotation_translation_residuals_cm1=residuals, largest_residual_cm1=max(residuals, key=abs))
    g.check('mode count', len(freq['modes']) == count, len(freq['modes']), count, 'mode_count')
    imaginary = [m for m in freq['modes'] if m['frequency'] < 0]
    values = [m['frequency'] for m in imaginary]
    if kind == 'minimum':
        edges = roles.get('intended_bonds', species['bonds'])
        _connectivity(g, rows, edges, rule, gate_dir)
        m['bonds'] = edges
        soft = all(abs(v) < rule['small_imaginary_cm1'] for v in values)
        g.check('imaginary frequencies', not imaginary, values, [], 'small_imaginary' if soft else 'imaginary_frequency',
                rule['small_imaginary'] if soft else rule['other_imaginary'])
    else:
        big = [m for m in imaginary if abs(m['frequency']) >= rule['min_imaginary_cm1']]
        ok = len(big) == 1 and (constrained or len(imaginary) == rule['imaginary_count'])
        g.check('reaction frequency', ok, values, dict(count=1, min_magnitude=rule['min_imaginary_cm1']), 'imaginary_count')
        if len(big) == 1:
            _mode_pattern(g, freq, big[0], roles, rule)


def _matrix(g, rows, parent):
    symbols = [r[0] for r in rows]
    expected = [r[0] for r in parent]
    if not g.check('parent atom order', bool(expected) and symbols == expected, symbols, expected, 'geometry_mismatch'):
        return None
    diffs = [abs(a-b) for a,b in zip(distances(coords(rows)), distances(coords(parent)))]
    return sqrt(sum(v*v for v in diffs) / len(diffs)) if diffs else 0.0, max(diffs, default=0.0)


def _fixed_geometry(g, links, protocol, rule, parent, plan, consistency, input_bytes, gate_dir, species, roles):
    if not _basics(g, links, rule['normal_terminations'], rule, exact=True):
        return
    link = links[-1]
    stability = rule['id'] == 'stability'
    route = link.get('route', '').lower()
    atom = not stability and rule['revision']==2 and not parent and len(species['atoms'])==1
    if atom:
        archive = link['archives'][-1] if link['archives'] else {}
        expected = species['atoms']
        atoms = archive.get('atoms',[])
        g.check('one planned atom', [a[1] for a in atoms]==[Z_BY_SYMBOL[expected[0]]] and
                all(n==1 for n in link.get('atom_counts',[])) and
                all([r[0] for r in f['rows']]==expected for f in link['frames']),
                dict(archive_atomic_numbers=[a[1] for a in atoms],printed_counts=link.get('atom_counts',[]),
                     orientations=len(link['frames'])),expected,'atom_order')
        state = [archive.get('charge'),archive.get('multiplicity')]
        g.check('archive electronic state',species['multiplicity']==1 and state==[species['charge'],1],
                state,[species['charge'],1],'electronic_state_mismatch')
        # For one atom there are no interatomic distances. An orientation is optional.
        if not link.get('geometry') and len(atoms)==1:
            from ..codes.gaussian16.parser import SYMBOLS
            link = dict(link,geometry=[[SYMBOLS[atoms[0][1]],*map(str,atoms[0][2:])]])
    if stability:
        from ..codes.gaussian16.inputs import scf_route
        base = protocol['routes']['stability']
        wanted = _input_routes(input_bytes) if input_bytes else [base]
        allowed = [_route(base)]
        if _route(route) != allowed[0] and input_bytes:
            recovery = read_json(gate_dir.parent / 'recovery.json')
            allowed.append(_route(scf_route(base, recovery['routes']['scf_xqc'])))
        g.check('generated stability route', _route(route) in allowed and [_route(route)] == [_route(r) for r in wanted],
                route, wanted, 'input_mismatch', 'ERROR')
        statements = link.get('stability', [])
        g.check('wavefunction stability', bool(statements) and all(s['stable'] for s in statements), statements, 'stable',
                'wavefunction_unstable' if statements else 'stability_not_reported', 'HOLD' if statements else 'ERROR')
    else:
        _consistency(g, link, plan, consistency)
        level = protocol['single_point']
        wanted = (level['functional'].replace('-', '') + '/' + level['basis']).lower()
        prefix = 'u' if level.get('electronic_state')=='unrestricted doublet' else '[ru]?'
        level_ok = re.search(r'(?<![\w-])' + prefix + re.escape(wanted) + r'(?=\s|$)', route)
        g.check('single-point level and keywords', level_ok and not re.search(r'\b(?:opt|freq)\b', route),
                route, wanted, 'single_point_level_mismatch')
        if rule['revision']==2 and input_bytes:
            generated = _input_routes(input_bytes)
            g.check('generated single-point route', [_route(route)] == [_route(r) for r in generated],
                    route, generated, 'input_mismatch', rule['route_mismatch'])
    if g.check('SCF converged', 'energy' in link, link.get('energy'), 'SCF Done', 'scf_not_converged') and not stability:
        g.rec['measurements']['energy_hartree'] = link['energy']
    rows = link['checkpoint_geometry']['rows'] if stability and 'checkpoint_geometry' in link else link['geometry']
    if (not stability and rule['revision']==2 and roles.get('geometry_windows') and
            any(c.get('kind')=='placement' for c in plan.get('energy',{}).get('competitions',[]))):
        _windows(g,coords(rows),{'geometry_windows':roles['geometry_windows']})
    if atom:
        g.rec['measurements']['final_geometry'] = rows
        return
    result = _matrix(g, rows, parent)
    if result:
        g.check('parent distance matrix', result[1] <= rule['max_geometry_difference_angstrom'], result[1],
                rule['max_geometry_difference_angstrom'], 'geometry_mismatch')


def _level(link):
    # A generated AllCheck frequency route repeats the electronic level.
    match = re.search(r'(?:^|\s)([^\s/]+/[^\s]+)', link.get('route', '').lower())
    return [link.get('scf_method'), link.get('basis', '').lower() or (match[1].split('/',1)[1] if match else None)]


def _same_minimum(g, link, parent, bonds, parent_bonds, rule):
    result = _matrix(g, link['geometry'], parent['geometry'])
    n = len(link['geometry'])
    here = _bonds(bonds, n)
    there = _bonds(parent_bonds, len(parent['geometry']))
    g.check('intended bonds', here == there, sorted(here), sorted(there), 'bond_mismatch')
    if result:
        for key, value in zip(('max_rms_angstrom', 'max_difference_angstrom'), result):
            g.check(key, value <= rule[key], value, rule[key], 'distinct_geometry')
    level, other = _level(link), _level(parent)
    g.check('electronic level', all(level) and level == other, level, other, 'level_mismatch')
    delta = abs(link['energy'] - parent['energy']) * H2K
    g.check('energy difference', delta <= rule['max_energy_difference_kcal_mol'], delta,
            rule['max_energy_difference_kcal_mol'], 'distinct_energy')


def _scan(g, raw, links, plan, species, roles, rule, gate_dir, input_bytes):
    from ..codes.gaussian16.scan import scan_line, scan_points
    from .geometry import angle, dihedral, points
    link, = links
    spec = roles['scan']
    minimum = read_json(gate_dir / 'minimum.json')
    if not _basics(g, links, 1, minimum):
        return
    expected = _input_routes(input_bytes) if input_bytes else [roles.get('route', '')]
    if not g.check('generated input route', [_route(link['route'])] == [_route(r) for r in expected],
                   link['route'], expected, 'input_mismatch', 'ERROR'):
        return
    planned = scan_line(spec, len(species['atoms'])).split()
    echo = [row['text'].split() for row in link.get('modredundant', [])]
    valid = len(echo) == 1 and echo[0][:-1] == planned[:-1] and number(echo[0][-1]) == number(planned[-1])
    g.check('scan record', valid, echo, planned, 'scan_input', 'ERROR')
    profile = scan_points(raw, link)
    g.check('optimized scan points', len(profile) == spec['steps']+1 and all(p['total'] == spec['steps']+1 for p in profile),
            len(profile), spec['steps']+1, 'scan_point_count')
    def coordinate(rows):
        xyz = points(coords(rows), spec['atoms'], len(spec['atoms']))
        return {'B':dist, 'A':angle, 'D':dihedral}[spec['kind']](*xyz)
    if 'start' in spec:
        start = spec['start']
    elif input_bytes:
        sections = re.split(r'\n\s*\n', input_bytes.decode('ascii').replace('\r', '').strip())
        start = coordinate([line.split() for line in sections[2].splitlines()[1:]])
    else:
        raise ValueError('scan requires an initial target or a submitted molecule')
    tol = rule['bond_tolerance_angstrom' if spec['kind'] == 'B' else 'coordinate_tolerance_degrees']
    evidence = []
    for point in profile:
        rows = point['rows']
        target = start + (point['number']-1)*spec['increment']
        observed = coordinate(rows)
        error = observed-target
        if spec['kind'] == 'D':
            error = (error+180) % 360 - 180
        g.check('scan coordinate', abs(error) <= tol, dict(point=point['number'], measured=observed, target=target),
                tol, 'scan_coordinate')
        symbols = [r[0] for r in rows]
        g.check('scan atom order', symbols == species['atoms'], symbols, species['atoms'], 'atom_order')
        state = point['state']
        expected_state = [species['charge'],species['multiplicity']]
        g.check('scan electronic state', state and state['value'] == expected_state, state, expected_state, 'electronic_state_mismatch')
        _connectivity(g, rows, roles.get('intended_bonds', species['bonds']), minimum, gate_dir)
        _windows(g, coords(rows), roles)
        rise = (point['energy']-profile[0]['energy'])*H2K
        evidence.append(dict({k:v for k,v in point.items() if k != 'rows'}, coordinate=observed,
                             target=target, rise_kcal=rise, flagged=rise > rule['flag_rise_kcal_mol']))
        if evidence[-1]['flagged']:
            g.rec['warnings'].append('scan_high_point ' + str(point['number']))
    g.rec['measurements']['scan_points'] = evidence
    if evidence:
        maximum = max(p['energy'] for p in evidence)
        g.rec['measurements']['highest_energy_points'] = [p['number'] for p in evidence if p['energy'] == maximum]


def _irc_ends(g, link, rule, tag):
    points = {}
    for p in link['points']:
        if p['point'] > 0:
            points[p['path']] = p
    term = link['terminations']
    stop = link['locations'].get('corrector_stop')
    corrector = (stop and len(term) == 1 and term[0]['kind'] == 'error'
                 and term[0]['line'] == stop+1 and re.search(r'\bl123\.exe\b', term[0]['text'], re.I))
    normal = link['normal'] and not link.get('error_termination')
    if not g.check(tag + ' direction completed', normal or (corrector and points and
                   list(points.values())[-1]['point'] >= rule['min_completed_points']),
                   dict(normal=normal, stop_line=stop, points=[p['point'] for p in points.values()]),
                   rule['end'], 'irc_incomplete'):
        return []
    if normal and len(points) <= 1:
        return [(link['geometry'], link['energy'], link['locations']['geometry'])]
    frames = {f['line']: f for f in link['frames']}
    return [(frames[p['frame_line']]['rows'], p['energy'], p['line']) for p in points.values()]


def _irc(g, ts, directions, roles, rule, plan, consistency):
    xyz = coords(ts['geometry'])
    symbols = [r[0] for r in ts['geometry']]
    pairs = roles['reacting_pairs']
    if not pairs:
        raise ValueError('missing main reacting pair')
    sides = set()
    endpoints = []
    for tag, link in directions:
        ends = _irc_ends(g, link, rule, tag)
        if not ends:
            continue
        _consistency(g, link, plan, consistency, tag=tag,
                     open_path=bool(link.get('error_termination') or 'unarchivable' in link['locations']))
        frames = link['frames']
        first = link.get('checkpoint_geometry', frames[0])['rows']
        start_matrix = _matrix(g, first, ts['geometry'])
        limit = rule['max_start_difference_angstrom']
        g.check(tag + ' start geometry', start_matrix is not None and start_matrix[1] <= limit,
                start_matrix[1] if start_matrix else None, limit, 'irc_start')
        if 'checkpoint_energy' in link:
            start = link['checkpoint_energy']
            limit = rule['max_start_difference_hartree']
            g.check(tag + ' checkpoint energy', abs(Decimal(str(start)) - Decimal(str(ts['energy']))) <= Decimal(str(limit)),
                    [start, ts['energy']], limit, 'irc_start')
        else:
            start = link['energies'][0]['energy']
        if link.get('error_termination') and link['points']:
            frames = [f for f in frames if f['line'] < link['points'][-1]['line']]
        changed = [f['line'] for f in frames if [r[0] for r in f['rows']] != symbols]
        g.check(tag + ' path atom order', not changed, changed, 'unchanged from TS', 'atom_order')
        for rows, energy, line in ends:
            if not g.check(tag + ' atom order', [r[0] for r in rows] == symbols, [r[0] for r in rows],
                           symbols, 'atom_order'):
                continue
            drop = (start - energy) * H2K
            g.check(tag + ' energy drop', drop >= rule['min_drop_kcal_mol'], drop,
                    rule['min_drop_kcal_mol'], 'irc_energy')
            end_xyz = coords(rows)
            changes = [_distance(end_xyz, p['pair']) - _distance(xyz, p['pair']) for p in pairs]
            directed = [d * {'forming':-1,'breaking':1}[p['sense']] for d,p in zip(changes,pairs)]
            main = directed[0]
            ok = abs(main) >= rule['min_main_change_angstrom'] and all(main*v > 0 for v in directed)
            if g.check(tag + ' bond changes', ok, changes, rule['min_main_change_angstrom'], 'irc_direction'):
                side = 'product' if main > 0 else 'reactant'
                sides.add(side)
                endpoints.append(dict(attempt=tag, side=side, line=line, changes=changes, drop=drop))
    g.check('both sides reached', sides == {'reactant','product'}, sorted(sides), ['product','reactant'], 'irc_direction')
    g.rec['measurements']['sides'] = endpoints


REVISIONS = dict(minimum=3, single_point=2, constrained=3, transition_state=1, irc=1, same_minimum=1, scan=0, stability=1)


def _limits(rule, overrides):
    for key, value in overrides.items():
        small_mode = key == 'small_imaginary_cm1'
        if (key not in rule or not (small_mode or key.startswith(('min_', 'max_'))) or
                type(value) not in (float,int) or not isfinite(value) or value < 0):
            raise ValueError('invalid job limit: ' + key)
        if (key.startswith('min_') and value < rule[key]) or ((small_mode or key.startswith('max_')) and value > rule[key]):
            raise ValueError('job limit relaxes authored rule: ' + key)
        rule[key] = value


def evaluate(kind, raw, plan, protocol, *, input_bytes=b'', parent_geometry=b'', gate_dir=None,
             roles=None, parent_raw=None, directions=None, parent_attempt=None):
    """Judge one job. IRC receives the TS log and a mapping of attempt names to direction logs."""
    gate_dir = gate_dir or DATA / 'references/gates'
    g = Gate(kind, 0)
    try:
        if kind not in REVISIONS:
            raise FileNotFoundError(kind)
        rule = read_json(gate_dir / (kind + '.json'))
        g.rec['revision'] = rule['revision']
        revisions = {'single_point': (1, 2), 'minimum': (2, 3)}.get(kind, (REVISIONS[kind],))
        if rule['id'] != kind or rule['revision'] not in revisions:
            g.check('rule revision', False, rule['revision'], REVISIONS[kind], 'unsupported_rule', 'ERROR')
            return g.finish()
        roles = roles if roles is not None else plan.get('job_roles', {}).get(kind, {})
        consistency = read_json(gate_dir / 'log_consistency.json')
        stereo = read_json(gate_dir / 'stereo.json') if kind in ('minimum','constrained','transition_state','same_minimum') else {}
        dependencies = [('log_consistency', consistency, 0)]
        if stereo:
            dependencies.append(('stereo', stereo, 1))
        for name, dependency, revision in dependencies:
            if dependency['id'] != name or dependency['revision'] != revision:
                g.check(name + ' revision', False, dependency['revision'], revision, 'unsupported_rule', 'ERROR')
                return g.finish()
        for key, value in roles.get('limits', {}).items():
            target = next((r for r in (rule, consistency, stereo) if key in r), rule)
            _limits(target, {key: value})
        if 'species_id' in roles:
            species, = [s for s in plan['species'] if s['id'] == roles['species_id']]
        else:
            species, = plan['species']
        spin_rule = None
        if species['multiplicity'] > 1 and kind != 'same_minimum':
            spin_rule = read_json(gate_dir / 'spin.json')
            if spin_rule['id'] != 'spin' or spin_rule['revision'] not in (1,2):
                g.check('spin revision', False, spin_rule['revision'], [1,2], 'unsupported_rule', 'ERROR')
                return g.finish()
        if parent_attempt is not None:
            g.rec['measurements']['parent_attempt'] = parent_attempt
        if roles.get('parent_attempt') is not None:
            if not g.check('parent attempt', roles['parent_attempt'] == parent_attempt, parent_attempt,
                           roles['parent_attempt'], 'parent_mismatch', 'ERROR'):
                return g.finish()
        links = parse(raw)
        g.rec['locations']['links'] = [link['locations'] for link in links]
        if spin_rule and kind != 'irc':
            spin(g, links, species['multiplicity'], spin_rule)
            if spin_rule['revision']==2 and kind in ('minimum','transition_state') and len(links)>=2 and links[-1]['normal']:
                spin_density(g,links[-1],species,spin_rule['location'],kind=='minimum')
        level = protocol.get('single_point' if kind=='single_point' else 'opt_freq',{})
        if kind in ('single_point','minimum','transition_state') and level.get('electronic_state')=='unrestricted doublet':
            wanted = ['U'+level['functional'].replace('-','').upper(),level['basis'].lower()]
            for link in links:
                if link['normal'] and 'energy' in link:
                    actual = _level(link)
                    g.check('unrestricted electronic level',actual==wanted,actual,wanted,'level_mismatch')
        if kind == 'scan':
            _scan(g, raw, links, plan, species, roles, rule, gate_dir, input_bytes)
        elif kind == 'irc':
            logs = []
            for tag, direction in (directions or {}).items():
                evidence = parse(direction)
                if spin_rule:
                    spin(g, evidence, species['multiplicity'], spin_rule, tag)
                if not g.check(tag + ' execution step', len(evidence) == 1, len(evidence), 1, 'irc_ambiguous'):
                    continue
                logs.append((tag, evidence[0]))
                g.rec['locations'].setdefault('directions', {})[tag] = evidence[0]['locations']
            try:
                _consistency(g, links[-1], plan, consistency, thermal=bool(links[-1]['modes']), tag='TS')
                _irc(g, links[-1], logs, roles, rule, plan, consistency)
            except (IndexError, KeyError, TypeError) as exc:
                g.check('IRC evidence', False, str(exc), 'identifiable sides', 'irc_ambiguous')
        elif kind == 'same_minimum':
            parent = parse(parent_raw)[-1]
            g.rec['locations']['parent'] = parent['locations']
            parent_species = species
            if 'parent_species_id' in roles:
                parent_species, = [s for s in plan['species'] if s['id'] == roles['parent_species_id']]
            descriptors = species.get('stereo_descriptors', []) + roles.get('stereo_descriptors', [])
            parent_descriptors = parent_species.get('stereo_descriptors', []) + roles.get('parent_stereo_descriptors', [])
            for name, step in [('job', links[-1]), ('parent', parent)]:
                _consistency(g, step, plan, consistency, thermal=bool(step['modes']), tag=name)
            here = _stereo(g, links[-1]['geometry'], species.get('stereo', []), descriptors, stereo, 'job')
            there = _stereo(g, parent['geometry'], parent_species.get('stereo', []), parent_descriptors, stereo, 'parent')
            if here and there:
                g.check('same stereo outcomes', here == there, sorted(here.items()), sorted(there.items()), 'stereo_mismatch')
            _same_minimum(g, links[-1], parent, roles.get('intended_bonds', species['bonds']),
                          roles['parent_bonds'], rule)
            if not any(severity == 'ERROR' for _, severity in g.failures):
                outcome = 'DISTINCT' if g.failures else 'SAME'
                g.rec['measurements']['outcome'] = outcome
                g.check('same minimum', outcome == 'SAME', outcome, 'SAME', rule['distinct_reason'], rule['outcomes'][outcome])
        else:
            if kind in ('single_point','stability'):
                parent = parse(parent_raw)[-1] if parent_raw is not None else {}
                parent_rows = parent.get('geometry') or [s.split() for s in parent_geometry.decode().splitlines()]
                if parent:
                    g.rec['locations']['parent'] = parent['locations']
                _fixed_geometry(g, links, protocol, rule, parent_rows, plan, consistency, input_bytes, gate_dir,species,roles)
            else:
                routes = _input_routes(input_bytes) if input_bytes else roles.get('routes', [roles.get('route', '')])
                _optimization(g, kind, links, plan, species, roles, rule, gate_dir, routes, consistency, stereo)
            if not any(code in rule['termination'] for code, _ in g.failures):
                expected_state = [species['charge'], species['multiplicity']]
                states = [s['value'] for link in links for s in link['states']]
                g.check('charge and multiplicity', states and all(s == expected_state for s in states),
                        states, expected_state, 'electronic_state_mismatch')
    except FileNotFoundError:
        g.check('authored rule available', False, None, kind, 'rule_not_authored', 'ERROR')
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError) as exc:
        g.check('usable evidence', False, str(exc), 'complete job and plan evidence', 'invalid_evidence', 'ERROR')
    return g.finish()
