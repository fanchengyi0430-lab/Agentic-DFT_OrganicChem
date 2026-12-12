"""Settle an exhausted IRC pair and bind the planned end jobs to the TS evidence."""
import json
from decimal import Decimal

from ..codes.gaussian16.inputs import job_roles
from ..codes.gaussian16.parser import displaced_geometries, displacement_side, parse
from ..gates import coords, distances
from ..graph import REPLACED
from ..io import digest, encoded
from .recovery import modify_route


QUESTION = 'Replace IRC directions by displacement'
UNSAFE = {'irc_start', 'atom_order', 'irc_energy', 'irc_ambiguous'}


def selections(db):
    return [json.loads(row[0])[0] for row in db.execute(
        "SELECT evidence FROM decisions WHERE actor='lead' AND question=? ORDER BY rowid", (QUESTION,))]


def for_end(db, jobs, key):
    if jobs[key]['input']['type'] == 'irc_end':
        return next((s for s in selections(db) if key in s['ends']), None)


def endpoint(selection, raw, side):
    if digest(raw) != selection['log_sha256']:
        raise ValueError('displaced transition-state log changed')
    geometries, frequency = displaced_geometries(raw, selection['amplitude'])
    sense = 'plus' if side == selection['plus_side'] else 'minus'
    origin = dict(attempt=selection['ts_attempt'], job=selection['ts_job'], recipe='displaced_ends',
                  sense=sense, amplitude=selection['amplitude'], side=side, imaginary_frequency_cm1=frequency)
    return origin, geometries[sense]


def exhausted(attempts):
    return (len(attempts) == 2 and attempts[0]['next_recipe'] == 'irc_direction'
            and all(a['gate']['disposition'] == 'RETRY' and a['gate'].get('retry_code') == 'irc_direction'
                    for a in attempts))


def waiting_side(gate):
    return (gate.get('disposition') == 'HOLD' and gate['reasons'] == ['irc_direction']
            and len(gate['measurements'].get('sides', [])) == 1
            and all(c['ok'] or c['check'] == 'both sides reached' for c in gate['checks']))


def completed_corrector_stop(gate):
    return waiting_side(gate) and any(c['check'].endswith(' direction completed') and c['ok']
                                      and not c['value']['normal'] and c['value']['stop_line']
                                      for c in gate['checks'])


def check_directions(chosen, partner):
    reached = []
    for attempts in (chosen, partner):
        sides = set()
        for entry in attempts:
            gate = entry['gate']
            bad = UNSAFE.intersection(gate['reasons'])
            if bad:
                raise ValueError('unsafe IRC evidence: ' + ', '.join(sorted(bad)))
            sides.update(entry.get('point_sides', ()))
            endpoints = gate['measurements'].get('sides', [])
            if len(endpoints) > 1:
                raise ValueError('an IRC attempt reached both sides or the wrong side')
            sides.update(s['side'] for s in endpoints)
        reached.append(sides)
    if any(len(sides) > 1 for sides in reached) or reached[0] & reached[1]:
        raise ValueError('an IRC direction reached the wrong side')
    if not exhausted(chosen):
        raise ValueError('chosen direction needs two irc_direction RETRY attempts including the short_direction retry')
    if not exhausted(partner):
        last = partner[-1]['gate'] if partner else {}
        if not waiting_side(last):
            raise ValueError('partner must have exhausted its retry or completed one side waiting for its partner')


def stopped_point_sides(raw, saddle, step, rules):
    # The IRC gate returns before inspecting coordinates when the point count is short.
    # Reuse the start tolerances and inspect the completed points, excluding corrector trials.
    link, = parse(raw)
    frames = link['frames']
    expected = saddle['geometry']
    symbols = [r[0] for r in expected]
    if any([r[0] for r in frame['rows']] != symbols for frame in frames):
        raise ValueError('unsafe IRC evidence: atom_order')
    start = link.get('checkpoint_geometry') or next(iter(frames), None)
    if start:
        if [r[0] for r in start['rows']] != symbols:
            raise ValueError('unsafe IRC evidence: atom_order')
        errors = [abs(a-b) for a, b in zip(distances(coords(expected)), distances(coords(start['rows'])))]
        if errors and max(errors) > rules['max_start_difference_angstrom']:
            raise ValueError('unsafe IRC evidence: irc_start (geometry)')
    if 'checkpoint_energy' in link:
        difference = abs(Decimal(str(link['checkpoint_energy'])) - Decimal(str(saddle['energy'])))
        if difference > Decimal(str(rules['max_start_difference_hartree'])):
            raise ValueError('unsafe IRC evidence: irc_start (checkpoint energy)')
    points = [p for p in link['points'] if p['point'] > 0]
    if len({p['path'] for p in points}) > 1:
        raise ValueError('an IRC attempt followed both directions')
    by_line = {f['line']: f['rows'] for f in frames}
    sides = set()
    for point in points:
        if point['frame_line'] in by_line:
            side, _ = displacement_side(dict(plus=by_line[point['frame_line']], minus=expected), step)
            if side != 'ambiguous':
                sides.add(side)
    return sides


def check_short_route(ctrl, db, key, direction, routes):
    if not exhausted(direction):
        return

    def route(attempt):
        deck = ctrl.ledger.verified(db, ctrl.root/'runs'/attempt['attempt']/'input.gjf')
        return next(line for line in deck.decode('ascii').splitlines() if line.startswith('#'))

    expected = modify_route(route(direction[0]), 'short_direction', routes, ctrl.jobs[key]['input']['direction'])
    if route(direction[1]) != expected:
        raise ValueError(f'{key}: the second attempt did not use the short_direction route')


def direction_history(ctrl, db, key, ts_attempt, saddle, step, rules, *, allow_wait):
    rows = ctrl._attempts(db, key)
    # The original verdict has already checked that role overrides only tighten these limits.
    limits = dict(rules, **job_roles(ctrl.jobs[key], ctrl.plan, key).get('limits', {}))
    direction = []
    pending = None
    if ctrl.jobs[key].get('reviewer_checkpoint'):
        latest = db.execute("SELECT decision FROM decisions WHERE actor='reviewer' AND question='Job checkpoint' "
                            "AND scope=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
        if not latest or latest[0] not in ('agree', 'proceed'):
            raise ValueError('the parent transition state requires agreement at its planned checkpoint')
    for row in rows:
        ident = row['id']
        if row['parent'] != ts_attempt:
            raise ValueError('IRC attempt belongs to another transition-state attempt')
        if not row['collected'] or row['spent'] is None or row['state'] not in ('COMPLETED', 'FAILED'):
            raise ValueError(f'{key}: direction is not terminal, collected and settled')
        if db.execute('SELECT 1 FROM verdict_refs WHERE attempt=?', (ident,)).fetchone():
            gate, fingerprint = ctrl._verdict(db, ident, 'irc')
        elif allow_wait and ident == rows[-1]['id']:
            # The normal paired check defers writing this verdict until its peer qualifies.
            computed = ctrl._evaluate_attempt(db, row, ctrl.root/'plan/rules', [], directions=[ident], displaced_side=True)
            gate = computed[0]
            if not waiting_side(gate):
                raise ValueError(f'{key}: partner is not waiting with a completed one-side IRC check')
            fingerprint = digest(encoded(gate))
            pending = (row, *computed)
        else:
            raise ValueError(f'{key}: direction has no completed one-side verdict')
        lead = ctrl._lead(db, ident, 'irc')
        next_recipe = None
        if lead and lead['decision'] == 'retry':
            next_recipe = next((v['recovery']['recipe'] for v in json.loads(lead['evidence'])
                                if isinstance(v, dict) and 'recovery' in v), None)
        if ident == rows[-1]['id'] and lead and lead['decision'] != 'withdraw':
            raise ValueError(f'{key}: latest direction has an outstanding lead decision')
        point_sides = set()
        if gate.get('retry_code') == 'irc_direction' and not UNSAFE.intersection(gate['reasons']):
            raw = ctrl.ledger.verified(db, ctrl.root/'runs'/ident/'output.log')
            point_sides = stopped_point_sides(raw, saddle, step, limits)
        direction.append(dict(attempt=ident, verdict_sha256=fingerprint, gate=gate,
                              next_recipe=next_recipe, point_sides=point_sides))
    return direction, pending


def reaction_step(ctrl, db, ts, pair):
    steps = ctrl.plan['steps']
    names = {ctrl.jobs[k]['step'] for k in (ts, *pair) if ctrl.jobs[k].get('step')}
    if not names and len(steps) == 1:
        return steps[0]
    if not names and 'energy' in ctrl.plan:
        from ..energy.pathway import csv_rows, terms
        path = ctrl.root/'plan'/ctrl.plan['energy']['states_file']
        saddles = {r['state'] for r in csv_rows(ctrl.ledger.verified(db, path)) if r['small_job'] == ts}
        names = {s['id'] for s in steps if any(saddles.intersection(g) for g in terms(s.get('ts') or ''))}
    if len(names) != 1:
        raise ValueError('the IRC pair and transition state must identify one planned reaction step')
    return next(s for s in steps if s['id'] in names)


def select(ctrl, db, attempt, task, choice, reason):
    table_raw = ctrl.ledger.verified(db, ctrl.root/'plan/recovery.json')
    table = json.loads(table_raw)
    recipe = table['recipes'].get('displaced_ends')
    if table['revision'] < 9 or not (recipe and recipe.get('lead_selected')):
        raise ValueError('displaced_ends requires pinned recovery table revision 9 or higher')
    job = ctrl.jobs[task]
    if choice != {'recipe': 'displaced_ends'} or job['kind'] != 'irc':
        raise ValueError('select displaced_ends alone through an IRC direction')
    ts = job['parent']
    peer = job.get('partner') or next(k for k, j in ctrl.jobs.items() if j['kind'] == 'irc'
                                      and j['parent'] == ts and j['input']['direction'] != job['input']['direction'])
    pair = (task, peer)
    step = reaction_step(ctrl, db, ts, pair)
    step_id = step['id']
    if sum(s['step'] == step_id for s in selections(db)) >= recipe['max_uses_per_step']:
        raise ValueError('displaced_ends has already been used for this step')
    records = ctrl._records(db)
    if not records.get(ts, {}).get('passed'):
        raise ValueError('displaced_ends requires a passed parent transition state')
    ts_attempt = records[ts]['attempt']
    ts_raw = ctrl.ledger.verified(db, ctrl.root/'runs'/ts_attempt/'output.log')
    geometries, _ = displaced_geometries(ts_raw, recipe['amplitude'])
    side, distances = displacement_side(geometries, step)
    if side == 'ambiguous':
        raise ValueError('displaced_sides_ambiguous: the two sides of the reaction mode could not be told apart from the reacting bonds')
    step_directions = {k for k, j in ctrl.jobs.items() if j['kind'] == 'irc' and
                       (j['parent'] == ts or (j.get('step') or ctrl.jobs[j['parent']].get('step')) == step_id)}
    ends = {k: j['input']['side'] for k, j in ctrl.jobs.items()
            if j['input']['type'] == 'irc_end' and (j.get('parent') in step_directions or j.get('step') == step_id)}
    if sorted(ends.values()) != ['product', 'reactant'] or any(
            k in records or ctrl.jobs[k]['parent'] not in pair or ctrl.jobs[k]['kind'] != 'min' for k in ends):
        raise ValueError('displaced_ends needs exactly one unattempted end minimum for each side')
    ctrl.require_open_checkpoints(db, [*pair, *ends])
    directions, pending = {}, []
    saddle = parse(ts_raw)[-1]
    rules = json.loads(ctrl.ledger.verified(db, ctrl.root/'plan/rules/irc.json'))
    for key in pair:
        history, waiting = direction_history(ctrl, db, key, ts_attempt, saddle, step, rules, allow_wait=key == peer)
        check_short_route(ctrl, db, key, history, table['routes'])
        directions[key] = history
        if waiting:
            pending.append(waiting)
    if records.get(task, {}).get('attempt') != attempt:
        raise ValueError('displaced_ends requires the latest attempt of the chosen IRC job')
    check_directions(directions[task], directions[peer])
    for row, gate, path, raw in pending:
        ctrl._record_verdict(db, row, gate, path, raw)
    evidence = dict(step=step_id, ts_job=ts, ts_attempt=ts_attempt, log_sha256=digest(ts_raw),
                    chosen_attempt=attempt, amplitude=recipe['amplitude'], plus_side=side, pairs=distances,
                    recovery_sha256=digest(table_raw), min_drop_kcal_mol=recipe['min_drop_kcal_mol'],
                    ends=ends, directions={k: [{f: a[f] for f in ('attempt', 'verdict_sha256')} for a in attempts]
                                           for k, attempts in directions.items()})
    key = ctrl.ledger.decision(db, 'lead', QUESTION, [evidence], 'displaced_ends', reason, step_id,
                               ', '.join(pair) + ': ' + REPLACED)
    ctrl._job_states(db)
    return dict(decision=key, attempt=attempt, verdict='irc', kind='retry', recipe='displaced_ends',
                settled=list(pair))
