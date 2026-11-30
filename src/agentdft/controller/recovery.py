"""Apply an approved recipe to the failed attempt's route and geometry evidence."""
import re
from ..codes.gaussian16.parser import parse, displace
from ..codes.gaussian16.inputs import final_input_rows, scf_route
from ..gates import gaussian_diagnostics


def optimization_points(raw):
    """Associate an SCF observation with the last printed orientation in that cycle."""
    points = []
    for link in parse(raw):
        if not re.search(r'\bopt\b', link.get('route', ''), re.I):
            continue
        input_frames = [frame for frame in link['frames'] if frame['kind'] == 'Input']
        frames = iter(input_frames or link['frames'])
        following = next(frames, None)
        frame = None
        for energy in link['energies']:
            while following and following['line'] < energy['line']:
                frame = following
                following = next(frames, None)
            if frame:
                points.append((energy['energy'], frame['rows']))
                frame = None
    return points


def lowest_point(raw):
    points = optimization_points(raw)
    if not points:
        raise ValueError('no optimization step with geometry and SCF energy')
    return min(points, key=lambda point: point[0])[1]


def modify_route(route, change, table, direction=None):
    opt = re.search(r'\bOpt(?:=\(([^)]*)\))?(?=\s|$)', route, re.I)
    if change in ('cartesian','recalc_fc','ts_small','ts_noeigen'):
        if not opt:
            raise ValueError('route lacks an optimization')
        if change.startswith('ts_'):
            replacement = table[change]
        else:
            options = (opt[1] or '').split(',') if opt[1] else []
            if change == 'recalc_fc':
                options = [x for x in options if x.lower() != 'calcfc' and not x.lower().startswith('recalcfc=')]
            if table[change].lower() not in [x.lower() for x in options]:
                options.append(table[change])
            replacement = 'Opt=(' + ','.join(options) + ')'
        return route[:opt.start()] + replacement + route[opt.end():]
    if change == 'scf_xqc':
        return scf_route(route, table[change])
    if change in ('one_direction','short_direction'):
        if direction not in ('Forward','Reverse') or not re.search(r'\bIRC=\(',route,re.I):
            raise ValueError('retry needs a named IRC direction')
        route = re.sub(r'\b(?:Forward|Reverse)\b',direction,route,flags=re.I)
        if change == 'short_direction':
            for name, value in table[change].items():
                route = re.sub(name+r'=\d+', name+'='+str(value),route,flags=re.I)
    return route


def recover(table, job, verdict, decision, history, raw, route, rows, resources, ceiling, *, elapsed=None):
    code = decision.get('recipe', verdict.get('retry_code'))
    recipe = table['recipes'].get(code)
    if code == 'resubmit':
        if not (recipe and table['revision'] >= 2 and recipe.get('after_scheduler_hold') and recipe.get('lead_selected')
                and recipe['source'] == 'submitted' and verdict['disposition'] == 'HOLD' and verdict['reasons']
                and all(r.startswith('scheduler_') for r in verdict['reasons'])
                and all(c['ok'] or c['check'] == 'scheduler state' for c in verdict['checks'])):
            raise ValueError('resubmit requires a pinned recipe and a scheduler-only HOLD')
        requested = decision.get('resources', {})
        if (set(decision) - {'recipe','resources'} or not isinstance(requested, dict)
                or ('resources' in decision and set(requested) != {'limit_minutes'})
                or set(requested) - set(recipe['may_change'])):
            raise ValueError('resubmit may only change the time limit')
        old_limit = resources['limit_minutes']
        limit = requested.get('limit_minutes', old_limit)
        if type(limit) != int or limit > ceiling['limit_minutes']:
            raise ValueError('retry outside planned resource ceiling')
        if elapsed is None:
            raise ValueError('resubmit requires settled elapsed seconds')
        if recipe['raise_limit_after_time_limit'] and elapsed >= old_limit * 60 and limit <= old_limit:
            raise ValueError('attempt ran to its time limit; raise limit_minutes to resubmit')
        if requested and limit <= old_limit:
            raise ValueError('a supplied time limit must rise')
        return route, rows, dict(resources, limit_minutes=limit)
    if code == 'follow_imaginary':
        if table['revision'] < 3 or not recipe:
            raise ValueError('follow_imaginary requires recovery table revision 3')
        failed = {c['check'] for c in verdict.get('checks', []) if not c['ok']}
        if not (decision == {'recipe': code} and recipe.get('lead_selected') and job['kind'] in recipe.get('kinds', [])
                and verdict['disposition'] == 'HOLD' and recipe.get('after_hold_reasons') == ['imaginary_frequency']
                and 'imaginary_frequency' in verdict['reasons'] and 'imaginary frequencies' in failed
                and set(verdict['reasons']) <= {'imaginary_frequency', *recipe.get('tolerated_reasons', [])}
                and failed <= {'imaginary frequencies', *recipe.get('tolerated_checks', [])}):
            raise ValueError('follow_imaginary requires a minimum held for an imaginary frequency with every other check passed '
                             '(a missed convergence recheck is tolerated from recovery table revision 4)')
        if history.count(code) >= recipe['max_uses']:
            raise ValueError('follow_imaginary already used twice for this job')
    elif verdict['disposition'] == 'HOLD':
        diagnostics = {error['code'] for error in gaussian_diagnostics(verdict)}
        if not (decision.get('recipe') and recipe and recipe.get('lead_selected') and diagnostics
                and diagnostics.issubset(recipe.get('after_hold', []))):
            raise ValueError('recipe does not apply to this HOLD')
    elif verdict['disposition'] != 'RETRY':
        raise ValueError('recovery requires a RETRY or eligible HOLD verdict')
    if not recipe or (code != verdict.get('retry_code') and not recipe.get('lead_selected')):
        raise ValueError('recipe does not apply to this verdict')
    if ('step' in decision or 'source_attempt' in decision) and code != 'ts_search':
        raise ValueError('only a named transition-state restart selects a step or attempt')
    if code == 'ts_search' and job['kind'] != 'ts':
        raise ValueError('TS search requires a transition state')
    count = history.count(code)
    if code in ('ts_search','irc_direction') and count >= len(recipe['changes']):
        raise ValueError('recovery ladder exhausted')
    changes = recipe['changes']
    change = changes[min(count,len(changes)-1)] if changes else None
    route = modify_route(route, change, table['routes'], job['input'].get('direction'))
    requested = decision.get('resources', {})
    if not isinstance(requested,dict) or set(requested) - resources.keys():
        raise ValueError('unknown retry resources')
    if requested and code not in ('memory','disk','incomplete'):
        raise ValueError('recipe does not change resources')
    if code == 'incomplete' and set(requested) - {'limit_minutes'}:
        raise ValueError('only the time limit may rise')
    updated = dict(resources, **requested)
    if recipe.get('new_resources_required') and updated == resources:
        raise ValueError('resource retry needs changed resources')
    if any(type(value) != int or not 0 < value <= ceiling[k] for k,value in updated.items()):
        raise ValueError('retry outside planned resource ceiling')
    source = recipe['source']
    if source == 'named_step':
        points = optimization_points(raw)
        step = decision.get('step')
        if type(step) != int or not 1 <= step <= len(points):
            raise ValueError('lead must name a step with geometry and energy')
        rows = points[step-1][1]
    elif source == 'lowest':
        rows = lowest_point(raw)
    elif source == 'displace':
        rows = displace(raw, recipe['displacement_angstrom'])
    elif source == 'last' and job['input']['type'] != 'checkpoint':
        rows = final_input_rows(raw)
    return route, rows, updated
