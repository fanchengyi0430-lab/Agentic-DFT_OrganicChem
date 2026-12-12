"""Composite thermochemistry and balanced differences from qualified state evidence."""
from collections import Counter
from itertools import combinations
import csv
import io
import json
import math
import re

from ..codes.gaussian16.parser import H2K, parse, quasi_rrho_shift
from ..graph import GATES, dependents
from ..io import DATA, digest, encoded, publish, read_json
from .diagram import DISPLACEMENT_LABEL, review_digest
from .checks import duplicate_test, frequency_values, job_level, level_test

R_KCAL = 8.314462618 / 4184
R_L_ATM = 0.08205736608096
FIELDS = ('e', 'h', 'g', 'gq')
UNRESOLVED_DIFFERENCES = ('Rows marked unresolved in differences.csv compare the energies of verified states '
                          'when both sides are available. At least one step involved in each such row has no established barrier.')


def standard_shift(temperature, pressure, concentration):
    if concentration is not None and (not math.isfinite(concentration) or concentration <= 0):
        raise ValueError('concentration must be finite and positive')
    return 0.0 if concentration is None else R_KCAL * temperature * math.log(concentration * R_L_ATM * temperature / pressure)


def atom_corrections(element, temperature, pressure, rules):
    atom = rules['one_atom']
    c = atom['constants']
    mass = atom['masses_amu'][element] * c['atomic_mass_kg']
    kt = c['boltzmann_j_per_k'] * temperature
    q = (2*math.pi*mass*kt/c['planck_j_s']**2)**1.5 * kt / (pressure*c['atm_pa'])
    return 2.5*kt/c['hartree_j'], -kt*math.log(q)/c['hartree_j']


def atom_energy(element, energy, temperature, pressure, rules, concentration=None):
    h,g = atom_corrections(element,temperature,pressure,rules)
    standard = standard_shift(temperature,pressure,concentration)
    gibbs = energy + g + standard / H2K
    return dict(e=energy,h=energy+h,g=gibbs,gq=gibbs,qshift=0.,symmetry_number=1,
                standard_shift_kcal=standard,warnings=[])


def state_energy(small, sp, temperature, pressure, rules, concentration=None, expected_symmetry=None):
    standard = standard_shift(temperature,pressure,concentration)
    thermal = small['thermal']
    if thermal['temperature_k'] != temperature or thermal['pressure_atm'] != pressure:
        # Allow the Gaussian display precision already accepted by the consistency gate.
        from decimal import Decimal
        limits = read_json(DATA / 'references/gates/log_consistency.json')
        for name, target, limit in [('temperature_k', temperature, 'max_temperature_difference_k'),
                                    ('pressure_atm', pressure, 'max_pressure_difference_atm')]:
            if abs(Decimal(str(thermal[name])) - Decimal(str(target))) > Decimal(str(limits[limit])):
                raise ValueError('state has different thermochemical conditions')
    shift = quasi_rrho_shift(small['frequencies'], temperature, rules['reference_frequency_cm1'],
                             rules['average_moment_kg_m2'])
    e = sp['energy']
    h = e + thermal['enthalpy_correction']
    g = e + thermal['gibbs_correction'] + standard / H2K
    symmetry = thermal['symmetry_number']
    warnings = []
    details = {}
    try:
        from ..conformers.symmetry import rotational_number
        expected = rotational_number(small.get('geometry', []))
    except (ImportError, ValueError, ArithmeticError) as exc:
        expected = expected_symmetry
        reason = 'NumPy unavailable' if isinstance(exc, ImportError) else str(exc)
        fallback = ('The comparison uses the plan’s symmetry number.' if expected else
                    'The plan supplies no fallback symmetry number.')
        details['notes'] = [f'Geometry symmetry analysis unavailable ({reason}). {fallback}']
    else:
        details['geometry_symmetry_number'] = expected
        if expected_symmetry is not None and expected != expected_symmetry:
            level = 'lower' if expected < expected_symmetry else 'higher'
            details['notes'] = [f'This shape has {level} rotational symmetry ({expected}) than the shape '
                                f'described in the plan ({expected_symmetry}).']
    if expected is not None and expected != symmetry:
        warnings.append(dict(code='symmetry_number_differs', expected=expected, printed=symmetry,
                             rt_log_ratio_kcal=R_KCAL * temperature * math.log(expected / symmetry)))
    return dict(e=e, h=h, g=g, gq=g+shift, small_g=small['energy']+thermal['gibbs_correction'],
                qshift=shift, symmetry_number=symmetry, standard_shift_kcal=standard, warnings=warnings, **details)


def terms(expr):
    return [[a.strip() for a in term.split('|')] for term in re.split(r'\s+\+\s+', expr.strip())]


def opposite_ions(states, expr):
    charges = [states.get(k,{}).get('charge',0) or 0 for group in terms(expr) for k in group]
    return any(c>0 for c in charges) and any(c<0 for c in charges)


def inventory(states, expr):
    atoms, charge = Counter(), 0
    for alternatives in terms(expr):
        formula = None
        for key in alternatives:
            state = states.get(key)
            if state is None or state.get('atoms') is None or state.get('charge') is None:
                return None
            value = Counter(state['atoms']), state['charge']
            if formula is not None and formula != value:
                raise ValueError('unbalanced alternatives in ' + expr)
            formula = value
        atoms.update(formula[0])
        charge += formula[1]
    return atoms, charge


def _lowest(states, alternatives):
    if all(states.get(k, {}).get('g') is not None for k in alternatives):
        return min(alternatives, key=lambda k: states[k]['g'])


def resolve(states, expr):
    chosen = [_lowest(states, group) for group in terms(expr)]
    return chosen if None not in chosen else None


def expression_name(states, expr):
    parts = []
    for group in terms(expr):
        names = [states.get(k, {}).get('name', k) for k in group]
        if len(group) == 1:
            parts.append(names[0])
        else:
            chosen = _lowest(states, group)
            parts.append(f"{states[chosen].get('name', chosen)} (lowest of {len(group)})" if chosen else
                         'lowest of ' + ' / '.join(names))
    return ' + '.join(parts)


def difference(states, spec):
    left, right = spec['from'], spec['to']
    inventories = [inventory(states, expr) for expr in (left, right)]
    if None not in inventories and inventories[0] != inventories[1]:
        raise ValueError('unbalanced atoms or charge in ' + spec['name'])
    a, b = resolve(states, left), resolve(states, right)
    row = dict(spec, states_used=[a, b] if a and b else None)
    for field in FIELDS:
        row['delta_'+field] = None
        if a and b:
            row['delta_'+field] = math.fsum([states[k][field] for k in b] + [-states[k][field] for k in a]) * H2K
    return row


def pairing_row(states, spec):
    left,right = spec['separated'],spec['associated']
    missing = list(dict.fromkeys(k for expr in (left,right) for group in terms(expr) for k in group
                                 if states.get(k,{}).get('status')!='verified'))
    delta = difference(states,{'name':spec['name'],'from':left,'to':right})
    return dict(spec,separated_name=expression_name(states,left),associated_name=expression_name(states,right),
                status='unresolved' if missing else 'verified',missing_states=missing,
                **{'delta_'+k:None if missing else delta['delta_'+k] for k in FIELDS})


def duplicate_rows(plan, diffs, states, values, rule):
    """Compare each lowest-of group once, and retain membership in each ensemble."""
    config = plan.get('energy', {})
    expressions = [config.get('reference_zero', '')]
    expressions.extend(s[k] for s in plan['steps'] for k in ('reactant', 'product', 'ts') if s.get(k))
    expressions.extend(d[k] for d in diffs for k in ('from', 'to'))
    expressions.extend(expr for p in config.get('paths', []) for expr in p['states'])
    expressions.extend(p[k] for p in config.get('ion_pairing', []) for k in ('separated', 'associated'))
    for c in config.get('competitions', []):
        expressions.extend([c['reference'], *(b['ts'] for b in c['branches'])])
    ensembles = config.get('effective_barriers', [])
    expressions.extend(expr for e in ensembles for expr in e['ts_set'] + e['reactant_set'])
    groups = {}
    for expr in expressions:
        for group in terms(expr):
            if len(group) > 1:
                groups.setdefault(frozenset(group), group)
    qualified = {k: values.get(k, {}) for k, state in states.items() if state.get('status') == 'verified'}
    rows = []
    measured = {}

    def compare(group, label, declared=()):
        for a, b in combinations(group, 2):
            pair = frozenset((a, b))
            mirror = pair in declared
            if not mirror and (a not in qualified or b not in qualified):
                continue
            if pair not in measured:
                measured[pair] = duplicate_test(rule, qualified.get(a, {}), qualified.get(b, {}))
            rows.append(dict(label, pair=[a, b], declared=mirror, **measured[pair]))

    for group in groups.values():
        compare(group, dict(set='lowest_of', members=group))
    for index, spec in enumerate(ensembles):
        declared = {frozenset(p) for p in spec.get('mirror_pairs', [])}
        for side in ('ts_set', 'reactant_set'):
            for expr in spec[side]:
                if expr not in qualified and resolve(states, expr):
                    # A qualified sum or lowest-of expression has no frequency job of its own.
                    qualified[expr] = {}
            compare(spec[side], dict(set=side, barrier=spec['name'], barrier_index=index), declared)
    return rows


def effective_barrier(states, spec, temperature, pairs=()):
    inventories = [inventory(states, k) for k in spec['ts_set'] + spec['reactant_set'] if k in states]
    inventories = [i for i in inventories if i is not None]
    if inventories and any(i != inventories[0] for i in inventories):
        raise ValueError('unbalanced effective barrier ' + spec['name'])
    rt = R_KCAL * temperature
    def ensemble(keys, field):
        values = [states[k][field] for k in keys]
        base = min(values)
        return base, -rt * math.log(math.fsum(math.exp(-(v-base)*H2K/rt) for v in values))
    ts = [k for k in spec['ts_set'] if states.get(k, {}).get('g') is not None]
    rs = [k for k in spec['reactant_set'] if states.get(k, {}).get('g') is not None]
    out = dict(name=spec['name'], ts_used=ts, reactants_used=rs, delta_g=None, delta_gq=None)
    causes = {}
    for pair in pairs:
        if pair['declared'] and pair['result'] != 'DUPLICATE':
            causes.setdefault('mirror_pair_differs', []).append(pair['pair'])
        elif not pair['declared'] and pair['result'] == 'DUPLICATE':
            causes.setdefault('duplicate_candidates', []).append(pair['pair'])
    if causes:
        cause = next(iter(causes))
        return dict(out, cause=cause, pairs=causes[cause], causes=causes)
    if any(states.get(k, {}).get('cause') == 'mixed_level'
           for expr in spec['ts_set'] + spec['reactant_set'] for group in terms(expr) for k in group):
        return dict(out, cause='mixed_level')
    if ts and rs:
        for field in ('g', 'gq'):
            t, dt = ensemble(ts, field)
            r, dr = ensemble(rs, field)
            out['delta_'+field] = (t-r)*H2K + dt-dr
    return out


def _delta_g(states, left, right):
    if left and right:
        return difference(states, {'name':'reference comparison', 'from':left, 'to':right})['delta_g']


def _side_reference(states, expr, ends, ts=None):
    def qualified(keys):
        if keys and all(states.get(k, {}).get('g') is not None for k in keys):
            return dict(id=' + '.join(keys), name=' + '.join(states[k].get('name', k) for k in keys))
    chosen = qualified(resolve(states, expr))
    groups = terms(expr)
    candidates = {k for k in ends if states[k].get('g') is not None}
    end = None
    if candidates:
        matches = [candidates.intersection(group) for group in groups]
        if any(matches) and all(len(m) <= 1 for m in matches):
            # Preserve the companions of an end named in a reference term.
            end = qualified([next(iter(m)) if m else _lowest(states, group) for group,m in zip(groups,matches)])
        elif len(candidates) == 1:
            # The end can cover several separate reactants. Only a companion also
            # present at the TS stays separate alongside that end.
            key, = candidates
            keys = [key]
            if ts and inventory(states,key) != inventory(states,expr):
                for group in terms(ts):
                    if group in groups:
                        keys.append(_lowest(states,group))
                        groups.remove(group)
            end = qualified(keys)
    return dict(expression=expr, chosen=chosen, irc_end=end,
                gap_kcal=_delta_g(states, chosen and chosen['id'], end and end['id']))


def _energy_reference(states, reactant, product, ts):
    left = reactant['irc_end'] and reactant['irc_end']['id']
    right = product['irc_end'] and product['irc_end']['id']
    return dict(reactant=reactant, product=product, reaction_kcal=_delta_g(states, reactant['expression'], product['expression']),
                irc_barrier_kcal=_delta_g(states, left, ts),
                irc_reaction_kcal=_delta_g(states, left, right))


def pathways(states, steps, paths, irc_ends=None, unresolved=(), competing=(), displacements=None):
    rows = {}
    for step in steps:
        a, b, t = step['reactant'], step['product'], step.get('ts')
        if t and step.get('ts_sought') is False:
            raise ValueError('step with a transition state cannot be marked unsought')
        for expr, saddle_count in ((a, 0), (b, 0), (t, 1)):
            members = resolve(states, expr) if expr else None
            kinds = [states[k].get('frequency_kind') for k in members or []]
            if kinds and all(kinds) and kinds.count('ts') != saddle_count:
                raise ValueError('frequency job kind disagrees with pathway role: ' + expr)
        change = difference(states, {'name':step['id'], 'from':a, 'to':b})
        barrier = difference(states, {'name':step['id'], 'from':a, 'to':t})['delta_g'] if t else None
        complete = barrier is not None and change['delta_g'] is not None and step['id'] not in unresolved
        missing = dict.fromkeys(k for expr in (a, b, t) if expr for group in terms(expr) for k in group
                                if states.get(k, {}).get('g') is None)
        ts_states = (resolve(states,t) or [k for group in terms(t) for k in group]) if t else []
        ts_jobs = {states[k].get('small_job') for k in ts_states if k in states}
        ends = {k:side for k,(parent,source_step,side) in (irc_ends or {}).items()
                if source_step in (None,step['id']) and (not t or parent in ts_jobs)}
        displaced = (displacements or {}).get(step['id'])
        if displaced and not displaced['path_connected']:
            complete = False
        sides = {}
        for side, expr in [('reactant',a), ('product',b)]:
            keys = [k for k in ends if ends[k] == side]
            sides[side] = _side_reference(states, expr, keys, t)
            if displaced:
                sides[side]['path_evidence'] = 'displacement'
            followed = [k for k in keys if states[k].get('followed_imaginary_cm1')]
            if followed:
                sides[side]['followed_imaginary_ends'] = followed
            if (keys or step['id'] in competing) and not sides[side]['irc_end']:
                complete = False
                missing.update(dict.fromkeys(k for k in keys if states[k].get('g') is None))
        reference = _energy_reference(states, sides['reactant'], sides['product'], t)
        if step['id'] in unresolved or ((displaced or step['id'] in competing) and not complete):
            reference['irc_barrier_kcal'] = None
        rows[step['id']] = dict(step, ts=t if complete else None, planned_ts=t, barrier=barrier if complete else None,
                                delta_g=change['delta_g'], status='verified' if complete else 'unresolved',
                                missing_states=list(missing), energy_reference=reference)
        if displaced:
            rows[step['id']].update(displaced)
        if step['id'] in unresolved:
            rows[step['id']]['closed'] = True
    if not paths:
        # A step is an ordered segment. Join segments only in an order the plan supplies.
        named = {}
        for step in steps:
            for key in step.get('paths') or [step['id']]:
                path = named.setdefault(key, dict(id=key, states=[step['reactant']], steps=[]))
                if path['states'][-1] != step['reactant']:
                    raise ValueError('supply an ordered state list for path ' + key)
                path['steps'].append(step['id'])
                path['states'].append(step['product'])
        paths = list(named.values())
    ordered = []
    for path in paths:
        ids, segments = path['states'], path['steps']
        if not ids or len(ids) != len(segments)+1 or any(k not in states for k in ids):
            raise ValueError('invalid ordered path')
        spans = []
        complete = True
        for i, key in enumerate(segments):
            step = rows[key]
            if (step['reactant'], step['product']) != tuple(ids[i:i+2]):
                raise ValueError('ordered path endpoints disagree')
            if step['status'] == 'verified':
                for j, prior in enumerate(ids[:i+1]):
                    if states[prior].get('g') is not None:
                        spans.append(((states[step['ts']]['g']-states[prior]['g'])*H2K, j, i))
            else:
                complete = False
        high = max(spans, key=lambda item:item[0]) if complete and spans else None
        span = None
        if high:
            kcal, j, i = high
            start, finish = rows[segments[j]], rows[segments[i]]
            reference = _energy_reference(states, start['energy_reference']['reactant'],
                                          finish['energy_reference']['product'], finish['ts'])
            span = dict(kcal=kcal, minimum=ids[j], ts=finish['ts'], energy_reference=reference)
        ordered.append(dict(path, highest_span=span))
    return list(rows.values()), ordered


def competition_table(spec, states, steps):
    rows = []
    for branch in spec['branches']:
        step = steps[branch['step']]
        barrier = difference(states, {'name':spec['name'], 'from':spec['reference'], 'to':branch['ts']})
        rows.append(dict(branch, status=step['status'], barrier=step['barrier'],
                         barrier_qh=barrier['delta_gq'] if step['status'] == 'verified' else None,
                         difference=None, difference_qh=None))
    missing = [r['label'] for r in rows if r['status'] != 'verified']
    lowest = None
    if not missing:
        best = min(rows, key=lambda r:r['barrier'])
        lowest = best['label']
        for r in rows:
            gap = difference(states, {'name':spec['name'], 'from':best['ts'], 'to':r['ts']})
            r.update(difference=gap['delta_g'], difference_qh=gap['delta_gq'])
    return dict(spec, branches=rows, lowest=lowest, status='unresolved' if missing else 'verified', unresolved=missing)


def csv_rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline='')))


def stability_result(ctrl, db, small_job, attempt):
    jobs = {k for k,j in ctrl.jobs.items() if j['kind']=='stability' and j.get('parent')==small_job
            and j['species']==ctrl.jobs[small_job]['species']}
    if not jobs:
        return dict(status='not planned')
    result = dict(status='not yet tested')
    for a in db.execute('''SELECT a.* FROM attempts a JOIN verdict_refs v ON a.id=v.attempt
                           WHERE a.parent=? AND a.collected=1 ORDER BY a.rowid''',(attempt,)):
        if a['task'] not in jobs:
            continue
        _, parent_hash = ctrl._verdict(db,attempt,GATES[ctrl.jobs[small_job]['kind']])
        if a['parent_hash']!=parent_hash:
            continue
        checked, sha = ctrl._verdict(db,a['id'],'stability')
        result = dict(status=checked['disposition'],job=a['task'],attempt=a['id'],verdict_sha256=sha)
        if checked['disposition']=='PASS':
            raw = ctrl.ledger.verified(db,ctrl.root/'runs'/a['id']/'output.log')
            result['log_sha256'] = digest(raw)
            break
    return result


def displacement_checks(records):
    """Compare frequency-job SCF energies independently of composite energies or SP availability."""
    results = {}
    for record in records.values():
        selected = record.get('displacement')
        if not selected or selected['step'] in results:
            continue
        saddle = records[selected['ts_job']]['measurements']['energy_hartree']
        drops = {}
        for end, side in selected['ends'].items():
            minimum = records.get(end, {})
            measurements = minimum.get('measurements', {})
            if minimum.get('passed') and measurements.get('same_as_reference') is not False:
                drops[side] = (saddle - measurements['energy_hartree']) * H2K
        ok = len(drops) == 2 and min(drops.values()) >= selected['min_drop_kcal_mol']
        results[selected['step']] = dict(path_evidence='displacement', path_connected=ok,
                                         end_drops_kcal_mol=drops, min_drop_kcal_mol=selected['min_drop_kcal_mol'])
        if not ok:
            results[selected['step']]['cause'] = 'displaced_end_not_below_ts'
    return results


def displaced_name(name):
    name = re.sub(r'(?i)IRC[ -]end', 'displaced end', name)
    return re.sub(r'(?i)(?<![a-z0-9])connected(?![a-z0-9])', 'displaced_ends', name)


def project_table(ctrl, db):
    plan = ctrl.plan
    config = plan.get('energy', {})
    if config:
        def load_csv(key):
            return csv_rows(ctrl.ledger.verified(db, ctrl.root/'plan'/config[key]))
        definitions, diffs = load_csv('states_file'), load_csv('differences_file')
    elif plan.get('pilot') == 'ethylene':
        definitions = [dict(state=plan['states'][0]['id'], small_job='minimum', sp_job='single_point')]
        diffs = []
    else:
        raise ValueError('the plan needs energy states and differences files')
    if not definitions:
        raise ValueError('empty states file')
    rules_file = ctrl.root/'plan/energy.json'
    if (config or rules_file.exists() or
            db.execute("SELECT 1 FROM artifacts WHERE path='plan/energy.json' LIMIT 1").fetchone()):
        rules = json.loads(ctrl.ledger.verified(db, rules_file))
    else:
        # Site pilots predating the energy pin use the original energy conventions.
        rules = dict(read_json(DATA/'references/energy.json'), revision=1)
    new_checks = rules['revision'] >= 2
    levels, frequencies = {}, {}
    records = ctrl._records(db)
    species = {s['id']:s for s in plan['species']}
    defs = {r['state']:r for r in definitions}
    if len(defs) != len(definitions):
        raise ValueError('duplicate energy state')
    samples = {}
    def sample(job_id, kinds):
        if job_id not in ctrl.jobs:
            return None
        job = ctrl.jobs[job_id]
        if job['kind'] not in kinds:
            raise ValueError('incompatible energy job kind for ' + job_id)
        if not records.get(job_id, {}).get('passed'):
            return None
        if job_id not in samples:
            attempt = records[job_id]['attempt']
            _, gate_hash = ctrl._verdict(db, attempt, GATES[job['kind']])
            row = db.execute('SELECT parent,parent_hash FROM attempts WHERE id=?',(attempt,)).fetchone()
            raw = ctrl.ledger.verified(db, ctrl.root/'runs'/attempt/'output.log')
            steps = parse(raw)
            if new_checks:
                levels[attempt] = job_level(steps)
                if job['kind'] in ('min', 'ts'):
                    frequencies[job_id] = frequency_values(steps[-1])
            samples[job_id] = (steps[-1], dict(attempt=attempt, verdict_sha256=gate_hash, log_sha256=digest(raw)), row)
        return samples[job_id]
    states = {}
    for key, definition in defs.items():
        small_id, sp_id = definition.get('small_job'), definition.get('sp_job')
        sid = definition.get('species') or next((ctrl.jobs[j]['species'] for j in (small_id, sp_id) if j in ctrl.jobs), None)
        spc = species[sid] if sid else dict(atoms=None, charge=None, origin='plan')
        if any(ctrl.jobs[j]['species'] != sid for j in (small_id,sp_id) if j in ctrl.jobs):
            raise ValueError('state jobs refer to different species')
        row = dict(id=key, name=definition.get('name') or key, atoms=spc['atoms'], charge=spc['charge'],
                   origin=definition.get('origin') or spc['origin'], fill_from=definition.get('fill_from', ''),
                   status='unresolved', warnings=[], frequency_kind=ctrl.jobs.get(small_id, {}).get('kind'),
                   e=None, h=None, g=None, gq=None, evidence={}, small_job=small_id, sp_job=sp_id)
        small, large = sample(small_id, ('min','ts')), sample(sp_id, ('sp',))
        if spc['atoms'] and len(spc['atoms'])==1:
            row['frequency_kind'] = 'atom'
            if large:
                row.update(atom_energy(spc['atoms'][0],large[0]['energy'],plan['temperature_k'],plan['pressure_atm'],
                                       rules,config.get('concentration_mol_l')))
                row.update(status='verified',evidence=dict(single_point=large[1],thermal='computed: references/energy.json one_atom'))
            states[key] = row
            continue
        needs_stability = 'stability' in ctrl.protocol
        if needs_stability or spc.get('multiplicity',1)>1:
            record = records.get(small_id,{})
            stability = stability_result(ctrl,db,small_id,record.get('attempt'))
            row['stability'] = stability
            if spc.get('multiplicity',1)>1:
                row['multiplicity'] = spc['multiplicity']
                measurements = record.get('measurements',{})
                for field in ('s2_before','s2_expected','s2_limit','largest_spin_densities','spin_location'):
                    if field in measurements:
                        row[field] = measurements[field]
            if needs_stability and stability['status']!='PASS':
                row['fill_from'] = ('wavefunction stability not yet tested' if stability['status']=='not yet tested'
                                    else 'wavefunction stability test did not pass')
        if small and large and (not needs_stability or stability['status']=='PASS'):
            if (large[2]['parent'],large[2]['parent_hash']) != (small[1]['attempt'],small[1]['verdict_sha256']):
                raise ValueError('single point belongs to a different frequency attempt')
            row.update(state_energy(small[0], large[0], plan['temperature_k'], plan['pressure_atm'], rules,
                                    config.get('concentration_mol_l'), spc.get('expected_symmetry_number')))
            row.update(status='verified', evidence=dict(frequency=small[1], single_point=large[1]))
            if grid := records[small_id]['measurements'].get('recovery_grid'):
                row['recovery_grid'] = grid
            if needs_stability:
                row['evidence']['stability'] = stability
            if 'followed_imaginary_cm1' in records[small_id]:
                row['followed_imaginary_cm1'] = records[small_id]['followed_imaginary_cm1']
                if not config:
                    row['name'] = spc['name']
        states[key] = row
    level_jobs = []
    for state in states.values():
        if not new_checks or state['status'] != 'verified':
            continue
        for kind in ('frequency', 'single_point', 'stability'):
            evidence = state['evidence'].get(kind)
            if not evidence:
                continue
            attempt = evidence['attempt']
            if attempt not in levels:
                raw = ctrl.ledger.verified(db, ctrl.root/'runs'/attempt/'output.log')
                levels[attempt] = job_level(parse(raw))
            name = evidence.get('job') or state['small_job' if kind == 'frequency' else 'sp_job']
            level_jobs.append(dict(state=state['id'], job=name, attempt=attempt, kind=kind, **levels[attempt]))
    irc_ends = {}
    for key, definition in defs.items():
        job = ctrl.jobs.get(definition.get('small_job'), {})
        if job.get('kind') == 'min' and job['input']['type'] == 'irc_end':
            irc = ctrl.jobs[job['parent']]
            step = irc.get('step')
            selected = records.get(job['parent'], {}).get('displacement')
            if selected:
                step = selected['step']
                states[key]['name'] = displaced_name(states[key]['name'])
            irc_ends[key] = (irc['parent'], step, job['input']['side'])
    from ..controller.questions import questions
    from ..search import allowances, closures
    closed, unresolved = closures(ctrl, db, allowances(ctrl, db), questions(ctrl, db), describe_rungs=True)
    # A job the lead closed, and every job behind it, will not deliver its state.
    for job, record in records.items():
        if record.get('closed'):
            for key in dependents(ctrl.jobs, [job]):
                closed.setdefault(key, f"the lead closed {job} after its {record['disposition']} verdict")
    closed_states = [key for key, row in states.items() if row.get('g') is None
                     and (row.get('small_job') in closed or row.get('sp_job') in closed)]
    displacements = displacement_checks(records)
    table = assemble_table(plan, ctrl.protocol, rules, ctrl.ledger.budget(db), states, diffs, irc_ends, unresolved,
                           closed_states, level_jobs=level_jobs, displacements=displacements,
                           frequency_data={k: frequencies.get(row['small_job'], {}) for k, row in states.items()})
    for step in table['steps']:
        if step['status'] == 'unresolved':
            _connection_evidence(step, ctrl.jobs, records, states, closed)
    review = _table_review(db, review_digest(table))
    if review and review['matches']:
        table['review'] = 'energy table reviewed by a fresh reviewer: ' + review['decision'].upper().replace('-', ' ')
        table['reviewed_at'] = review['recorded_at']
    elif review:
        table['review'] = 'the energy table changed after its review'
    return table


def _connection_evidence(step, jobs, records, states, closed):
    """Read the geometry checks independently of single points and reference energies."""
    if not step['planned_ts']:
        return
    saddles = {states[k].get('small_job') for group in terms(step['planned_ts']) for k in group
               if k in states and states[k]['frequency_kind'] == 'ts'}
    passed = {k for k in records if records[k].get('passed')}
    if not saddles.intersection(passed):
        return
    step['ts_passed'] = True
    ends = {}
    for key in passed:
        job = jobs[key]
        if job['kind'] != 'min' or job['input']['type'] != 'irc_end' or job['parent'] not in passed:
            continue
        irc = jobs[job['parent']]
        if irc['parent'] not in saddles or irc.get('step', step['id']) != step['id']:
            continue
        # The IRC gate records the same two passing direction attempts for either parent.
        pair = frozenset(side['attempt'] for side in records[job['parent']]['measurements']['sides'])
        ends.setdefault(pair, set()).add(job['input']['side'])
    if step.get('path_evidence') != 'displacement':
        step['path_connected'] = any(sides == {'reactant', 'product'} for sides in ends.values())
    if step['path_connected']:
        reasons = {}
        references = {k for side in ('reactant', 'product') for group in terms(step[side]) for k in group}
        for key in step['missing_states']:
            state = states[key]
            cause = next((closed[j] for j in (state['small_job'], state['sp_job']) if j in closed), '')
            if not cause and state.get('cause') == 'mixed_level':
                cause = state['fill_from']
            if not cause and state.get('stability', {}).get('status') not in (None, 'PASS', 'not planned'):
                cause = state['fill_from']
            if not cause and key in references:
                cause = 'reference state without a qualified energy'
            if cause:
                reasons[key] = cause
        step['missing_energy_reasons'] = reasons


def _reference_variant(expr, reference):
    """The same molecules, possibly reordered or with fewer alternative conformers."""
    groups = [set(group) for group in terms(expr)]
    refs = [set(group) for group in terms(reference)]
    if len(groups) != len(refs):
        return False
    owners = {}
    def assign(i, seen):
        for j, ref in enumerate(refs):
            if j not in seen and groups[i] <= ref:
                seen.add(j)
                if j not in owners or assign(owners[j], seen):
                    owners[j] = i
                    return True
        return False
    return all(assign(i, set()) for i in range(len(groups)))


def _difference_status(rows, steps, states, irc_ends, closed_states=()):
    verified, unresolved, displaced = [], {}, []
    for step in steps:
        roles = {side:[step[side]] for side in ('reactant','product')}
        saddle = step['planned_ts']
        parents = set()
        if saddle:
            roles['ts'] = [saddle]
            parents = {states[k].get('small_job') for group in terms(saddle) for k in group if k in states}
        for key,(parent,step_id,side) in irc_ends.items():
            if step_id in (None,step['id']) and (not saddle or parent in parents):
                roles[side].append(key)
        for side in ('reactant','product'):
            end = step['energy_reference'][side]['irc_end']
            if end:
                roles[side].append(end['id'])
        if step.get('path_evidence') == 'displacement':
            displaced.append((step, roles))
        if step['status'] == 'verified':
            verified.append(roles)
        else:
            unresolved[step['id']] = roles

    def matches(expr, refs):
        return any(_reference_variant(expr, ref) for ref in refs)

    def spans(row, roles):
        return any(matches(row['from'], roles[a]) and matches(row['to'], roles[b])
                   for a,b in (('reactant','product'), ('product','reactant')))

    closed = {step['id']: set(step['missing_states']) for step in steps if step.get('closed')}
    gone = set(closed_states)
    for row in rows:
        connected = any(spans(row, roles) for roles in verified)
        missing = [step_id for step_id, roles in unresolved.items()
                   if any(matches(row[k], roles.get('ts', ())) for k in ('from','to'))
                   or (not connected and spans(row, roles))]
        status = 'unresolved' if missing else ('verified' if row['states_used'] else 'awaiting states')
        if status == 'awaiting states':
            # A state of a closed branch will not arrive. The row is unresolved, not awaited.
            lacking = {k for side in ('from','to') for group in terms(row[side]) for k in group
                       if states.get(k, {}).get('g') is None}
            missing = [step_id for step_id, absent in closed.items() if absent & lacking]
            if missing or lacking & gone:
                status = 'unresolved'
        row['status'] = status
        for step, roles in displaced:
            refs = [expr for group in roles.values() for expr in group]
            if all(matches(row[col], refs) for col in ('from', 'to')):
                row['name'] = displaced_name(row['name'])
                if step['path_connected'] and status == 'verified':
                    row['path_label'] = DISPLACEMENT_LABEL
        if missing:
            row['unresolved_steps'] = missing


def assemble_table(plan, protocol, rules, budget, states, diffs, irc_ends, unresolved=(), closed_states=(),
                   *, frequency_data=None, level_jobs=(), displacements=None):
    """Assemble reference expressions and comparisons from the individual state energies."""
    config = plan.get('energy', {})
    states = {k:dict(row) for k,row in states.items()}
    checks = {}
    if rules.get('revision', 0) >= 2:
        checks['duplicates'] = duplicate_rows(plan, diffs, states, frequency_data or {}, rules['duplicates'])
        checks['level'] = level_test(rules['level'], level_jobs)
        for job in checks['level']['differing']:
            states[job['state']].update(status='unresolved', cause='mixed_level',
                                        fill_from='Gaussian build or level of theory differs across jobs',
                                        **dict.fromkeys(FIELDS))
    zero = config.get('reference_zero', next(iter(states)))
    expressions = [zero, *(s[k] for s in plan['steps'] for k in ('reactant','product','ts') if s.get(k))]
    for expr in dict.fromkeys(expressions):
        if expr in states:
            continue
        formula = inventory(states, expr)
        chosen = resolve(states, expr)
        members = [k for group in terms(expr) for k in group]
        origins = {states.get(k, {}).get('origin', 'plan') for k in chosen or members}
        origin = origins.pop() if len(origins) == 1 else 'plan'
        if any(states.get(k, {}).get('origin') == 'agent-proposed' for k in members):
            origin = 'agent-proposed'
        states[expr] = dict(id=expr, name=expression_name(states, expr), atoms=list(formula[0].elements()) if formula else None,
                            charge=formula[1] if formula else None,
                            origin=origin, status='verified' if chosen else 'unresolved', warnings=[],
                            evidence=dict(states_used=chosen), **{k:math.fsum(states[s][k] for s in chosen)
                                                                if chosen else None for k in FIELDS})
    reference_inventory = inventory(states, zero)
    comparisons = [(d['from'],d['to']) for d in diffs]
    comparisons.extend((s['reactant'],s[k]) for s in plan['steps'] for k in ('product','ts') if s.get(k))
    comparisons.extend((p['separated'],p['associated']) for p in config.get('ion_pairing',[]))
    for ensemble in config.get('effective_barriers', []):
        comparisons.extend((t,r) for t in ensemble['ts_set'] for r in ensemble['reactant_set'])
    for state in states.values():
        comparable = reference_inventory is not None and inventory(states, state['id']) == reference_inventory
        if comparable:
            comparisons.append((zero,state['id']))
        for field in FIELDS:
            value, ref = state[field], states[zero][field]
            state['delta_'+field] = (value-ref)*H2K if comparable and value is not None and ref is not None else None
    competitions = config.get('competitions', [])
    competing = {b['step'] for c in competitions for b in c['branches']}
    steps, paths = pathways(states, plan['steps'], config.get('paths', []), irc_ends, unresolved, competing, displacements)
    zero_members = [k for group in terms(zero) for k in group if k in irc_ends]
    zero_ref = _side_reference(states, zero, zero_members)
    if not zero_ref['irc_end']:
        # Match the reference to its step, including a zero that names the winning shape directly.
        matches = [s['energy_reference'][side] for s in steps for side in ('reactant','product')]
        matches = [r for r in matches if r['irc_end'] and (r['expression'] == zero or
                   (zero_ref['chosen'] and r['chosen'] == zero_ref['chosen']))]
        if len({r['irc_end']['id'] for r in matches}) == 1:
            zero_ref.update(irc_end=matches[0]['irc_end'], gap_kcal=matches[0]['gap_kcal'])
    displaced_refs = [step['energy_reference'][side] for step in steps if step.get('path_evidence') == 'displacement'
                      for side in ('reactant', 'product')]
    if any(r['irc_end'] == zero_ref['irc_end'] and (r['irc_end'] or r['expression'] == zero) for r in displaced_refs):
        zero_ref['path_evidence'] = 'displacement'
    c = dict(protocol['thermochemistry'], units='kcal/mol', absolute_units='hartree', reference_zero=zero,
             temperature_k=plan['temperature_k'], pressure_atm=plan['pressure_atm'],
             concentration_mol_l=config.get('concentration_mol_l'), symmetry='Gaussian printed numbers',
             reference_frequency_cm1=rules['reference_frequency_cm1'], average_moment_kg_m2=rules['average_moment_kg_m2'],
             low_frequency='harmonic and quasi-harmonic free energies shown together')
    if any(s.get('frequency_kind')=='atom' for s in states.values()):
        c.update(thermal_source="each molecule's own opt/freq; ideal-gas translation for single atoms",
                 symmetry='Gaussian printed numbers for molecules; 1 for single atoms')
    if any(len(terms(left)) != len(terms(right)) for left,right in comparisons):
        c['standard_state'] = (f"Standard state: ideal gas at {c['pressure_atm']:g} atm and {c['temperature_k']} K "
                               "for each separate molecule; no concentration correction." if c['concentration_mol_l'] is None else
                               f"Concentration standard state {c['concentration_mol_l']} mol/L. Each separated species contributes RT ln(C°RT/p°).")
    table = dict(schema=1, review='awaiting independent review', question=plan['question'], states=list(states.values()),
                steps=steps, paths=paths, conventions=c, protocol=protocol, budget=budget,
                zero_reference=zero_ref,
                differences=[difference(states,d) for d in diffs],
                effective=[effective_barrier(states, spec, plan['temperature_k'],
                                             [p for p in checks.get('duplicates', []) if p.get('barrier_index') == i])
                           for i, spec in enumerate(config.get('effective_barriers', []))], **checks)
    if config.get('ion_pairing'):
        table['ion_pairing'] = [pairing_row(states,spec) for spec in config['ion_pairing']]
    if protocol['solvent']['phase']=='gas':
        for row in table['differences']:
            if any(opposite_ions(states,row[k]) for k in ('from','to')):
                row['note'] = 'separated ions, gas phase'
    if competitions:
        by_step = {s['id']:s for s in steps}
        table['competitions'] = [competition_table(c,states,by_step) for c in competitions]
        unresolved = set(unresolved) | {k for k in competing if by_step[k]['status'] != 'verified'}
    _difference_status(table['differences'], steps, states, irc_ends or {}, closed_states)
    if displacements:
        unresolved = set(unresolved) | {s['id'] for s in steps if s['id'] in displacements and s['status'] != 'verified'}
    if unresolved:
        saddles = {k for s in steps if s['id'] in unresolved and s['planned_ts'] for group in terms(s['planned_ts'])
                   for k in group if states.get(k,{}).get('frequency_kind') == 'ts'}
        for row in table['effective']:
            if any(saddles.intersection(group) for k in row['ts_used'] for group in terms(k)):
                row.update(delta_g=None, delta_gq=None)
    return table


def _table_review(db, fingerprint):
    return db.execute("""SELECT *, json_extract(evidence,'$[0]')=? AS matches FROM decisions
                         WHERE actor='reviewer' AND question='Energy table'
                         ORDER BY matches DESC, rowid DESC LIMIT 1""", (fingerprint,)).fetchone()


def review_line(table):
    when = table.get('reviewed_at')
    return table['review'] + (f' ({when} UTC)' if when else '')


def review_table(controller, answer, reason):
    if answer not in ('agree', 'disagree', 'cannot-tell') or not reason.strip():
        raise ValueError('a table review answer and written reason are required')
    with controller.ledger.transaction() as db:
        return record_table(controller, db, answer, reason)


def record_table(controller, db, answer, reason, evidence=(), expected=None, *, reviewer_program=None):
    fingerprint = review_digest(project_table(controller, db))
    if expected is not None and fingerprint != expected:
        raise ValueError('the energy table changed after the packet was built')
    prior = _table_review(db, fingerprint)
    decision = controller.ledger.decision(db, 'reviewer', 'Energy table', [fingerprint, *evidence], answer, reason,
        controller.project, 'review on changed table', supersedes=prior['id'] if prior and prior['matches'] else None,
        reviewer_program=reviewer_program)
    return dict(decision=decision, table_sha256=fingerprint)


def publish_table(controller, db, table):
    dest = controller.root/'results/energy-table.json'
    publish(dest, encoded(table))
    artifacts = {'results/energy-table.json': controller.ledger.artifact(db, dest, 'publication', archive=True)}
    spin = ['s2_before'] if any(s.get('multiplicity',1)>1 for s in table['states']) else []
    annotations = [k for k in ('recovery_grid','notes') if any(s.get(k) for s in table['states'])]
    for filename, rows, cols, decimals in (
            ('state-energies.csv', table['states'], ['id','origin','status',*FIELDS,*spin,'warnings',*annotations], 9),
            ('differences.csv', table['differences'], ['name','from','to',*['delta_'+k for k in FIELDS],'status'], 2)):
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, lineterminator='\n')
        if any('path_label' in row for row in rows):
            cols = [*cols, 'path_label']
        writer.writerow(cols)
        for row in rows:
            values = [row.get(c) for c in cols]
            writer.writerow([format(v, f'.{decimals}f') if isinstance(v, float) else
                             json.dumps(v, sort_keys=True) if isinstance(v, list) else v for v in values])
        dest = controller.root/'results'/filename
        publish(dest, stream.getvalue().encode())
        artifacts['results/'+filename] = controller.ledger.artifact(db, dest, 'publication', archive=True)
    return artifacts


def export(controller, *, packages=None):
    with controller.ledger.transaction() as db:
        table = project_table(controller, db)
        if packages is not None:
            controller.ledger.track_publications(db)
        publish_table(controller, db, table)
        result = {'table':'results/energy-table.json', 'states':len(table['states'])}
        if packages is not None:
            from ..verify.publication import publish_check
            result['cross_check'] = publish_check(controller, db, table, packages)
    return result
