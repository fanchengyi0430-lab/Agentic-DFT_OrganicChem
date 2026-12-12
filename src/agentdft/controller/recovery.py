"""Apply an approved recipe to the failed attempt's route and geometry evidence."""
import re
from decimal import Decimal
from ..codes.gaussian16.parser import parse, displace
from ..codes.gaussian16.inputs import final_input_rows, scf_route
from ..gates import gaussian_diagnostics


IMAGINARY = ('small_imaginary', 'follow_imaginary')
GRID_LABELS = {
    'frequency_grid': 'frequencies computed with the second-derivative grid raised to UltraFine',
    'finer_grid': 'optimised and frequencies computed with the SuperFine grid',
}


def grid_setting(route, routes):
    fields = route.lower().split()
    return next((key for key in ('finer_grid', 'frequency_grid')
                 if key in routes and routes[key].lower() in fields), None)


def imaginary_retry(table, verdict, history, previous_energy, route, distance):
    limits = table['imaginary_ladder']
    grid = grid_setting(route, table['routes'])
    if grid == 'finer_grid':
        raise ValueError('The last grid rung has been used. The mode is real or the method cannot settle it.')
    current = verdict.get('measurements', {}).get('energy_hartree')
    modes = next((c['value'] for c in verdict.get('checks', []) if c['check'] == 'imaginary frequencies'), [])
    if not history or history[-1] not in IMAGINARY:
        why = 'the preceding attempt was not an imaginary-mode retry'
    elif not modes or any(abs(v) >= limits['below_imaginary_cm1'] for v in modes):
        why = 'the imaginary modes do not all fall below the soft-mode limit'
    elif current is None or previous_energy is None:
        why = 'two final energies are needed to establish a return to the same point'
    elif (abs(Decimal(str(current)) - Decimal(str(previous_energy))) >
          Decimal(str(limits['max_energy_difference_hartree']))):
        why = 'the final energy changed beyond the same-point limit'
    else:
        why = (f"The last retry returned within {limits['max_energy_difference_hartree']:g} hartree "
               f"and every imaginary mode is below {limits['below_imaginary_cm1']} cm⁻¹.")
        if grid == 'frequency_grid':
            return 'displace', 'finer_grid', f'{why} Displace again and optimise on the SuperFine grid, keeping the UltraFine frequency grid.'
        return 'last', 'frequency_grid', f'{why} Start at the last geometry and compute frequencies on the UltraFine second-derivative grid.'
    return 'displace', None, f'Displace along the imaginary mode by {distance:g} Å because {why}.'


def same_input(first, second):
    """Compare the scientific content of two decks produced by make_input."""
    def parts(deck):
        controls, *sections = deck.decode('ascii').replace('\r\n','\n').strip().split('\n\n')
        route = controls.splitlines()[-1]
        rows = [line.split() for line in sections[1].splitlines()[1:]] if sections else []
        return route, rows
    a, left = parts(first)
    b, right = parts(second)
    return (a == b and len(left) == len(right) and all(
        l[0] == r[0] and all(abs(Decimal(x)-Decimal(y)) <= Decimal('0.0001') for x,y in zip(l[1:],r[1:]))
        for l,r in zip(left,right)))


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


def modify_route(route, change, table, direction=None, *, revision=0):
    if change == 'frequency_grid':
        return route + ' ' + table[change]
    if change == 'finer_grid':
        route, n = re.subn(r'\bInt=UltraFine\b', table[change], route, flags=re.I)
        if n != 1:
            raise ValueError('finer grid recovery requires the UltraFine integration grid')
        return route
    opt = re.search(r'\bOpt(?:=\(([^)]*)\))?(?=\s|$)', route, re.I)
    if change in ('cartesian','recalc_fc','ts_small','ts_noeigen'):
        if not opt:
            raise ValueError('route lacks an optimization')
        if change.startswith('ts_'):
            replacement = table[change]
        else:
            options = (opt[1] or '').split(',') if opt[1] else []
            position = len(options)
            if change == 'recalc_fc':
                # Earlier tables appended RecalcFC, so preserve their rendered decks.
                retained = []
                for option in options:
                    if option.lower() == 'calcfc' or option.lower().startswith('recalcfc='):
                        if revision >= 7:
                            position = min(position, len(retained))
                    else:
                        retained.append(option)
                options = retained
            if table[change].lower() not in [x.lower() for x in options]:
                options.insert(position, table[change])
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


def recover(table, job, verdict, decision, history, raw, route, rows, resources, ceiling, *, elapsed=None,
            previous_energy=None):
    code = decision.get('recipe', verdict.get('retry_code'))
    recipe = table['recipes'].get(code)
    if code == 'displaced_ends':
        raise ValueError('displaced_ends replaces an IRC pair and cannot create a retry attempt')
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
        return route, rows, dict(resources, limit_minutes=limit), None
    ladder = table['revision'] >= 6 and code in IMAGINARY and job['kind'] == 'min'
    if code == 'follow_imaginary':
        if table['revision'] < 3 or not recipe:
            raise ValueError('follow_imaginary requires recovery table revision 3')
        failed = {c['check'] for c in verdict.get('checks', []) if not c['ok']}
        keys = {'recipe', 'resources'} if ladder and decision.get('resources') else {'recipe'}
        if not (set(decision) <= keys and recipe.get('lead_selected') and job['kind'] in recipe.get('kinds', [])
                and verdict['disposition'] == 'HOLD' and recipe.get('after_hold_reasons') == ['imaginary_frequency']
                and 'imaginary_frequency' in verdict['reasons'] and 'imaginary frequencies' in failed
                and set(verdict['reasons']) <= {'imaginary_frequency', *recipe.get('tolerated_reasons', [])}
                and failed <= {'imaginary frequencies', *recipe.get('tolerated_checks', [])}):
            raise ValueError('follow_imaginary requires a minimum held for an imaginary frequency with every other check passed '
                             '(a missed convergence recheck is tolerated from recovery table revision 4)')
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
    source = recipe['source']
    preview = None
    if code == 'lowest_step' and table['revision'] < 8:
        raise ValueError('lowest_step requires recovery table revision 8')
    if code in ('lowest_step', 'oscillating') and table['revision'] >= 7:
        if job['kind'] != 'min' or verdict.get('retry_code') != 'max_steps':
            raise ValueError(f'{code} requires a minimum with a max_steps RETRY')
        if count:
            raise ValueError(f'{code} has already been used for this job')
        if code == 'lowest_step':
            description = 'Start at the lowest-energy optimisation step on the same route.'
            if re.search(r'\bCalcFC\b', route, re.I):
                description += ' CalcFC calculates fresh force constants at the new geometry.'
        else:
            if table['revision'] >= 8 and 'lowest_step' not in history:
                raise ValueError('oscillating requires a lowest_step restart first for this job')
            description = ('Start at the lowest-energy optimisation step and '
                           'recalculate the force constants every 20 steps (RecalcFC=20).')
        preview = dict(kind=code, description=description)
    if ladder:
        source, change, preview = imaginary_retry(table, verdict, history, previous_energy, route,
                                                  recipe['displacement_angstrom'])
        preview = dict(kind=change or 'displace', description=preview)
    if code == 'follow_imaginary' and count >= recipe['max_uses']:
        raise ValueError(f"follow_imaginary has reached its limit of {recipe['max_uses']} uses for this job")
    route = modify_route(route, change, table['routes'], job['input'].get('direction'), revision=table['revision'])
    requested = decision.get('resources', {})
    if not isinstance(requested,dict) or set(requested) - resources.keys():
        raise ValueError('unknown retry resources')
    if change in GRID_LABELS and 'resources' in decision:
        if (set(requested) != {'limit_minutes'} or type(requested['limit_minutes']) != int
                or requested['limit_minutes'] <= resources['limit_minutes']):
            raise ValueError('a grid retry may only raise the time limit')
    elif requested and code not in ('memory','disk','incomplete'):
        raise ValueError('recipe does not change resources')
    if code == 'incomplete' and set(requested) - {'limit_minutes'}:
        raise ValueError('only the time limit may rise')
    updated = dict(resources, **requested)
    if recipe.get('new_resources_required') and updated == resources:
        raise ValueError('resource retry needs changed resources')
    if any(type(value) != int or not 0 < value <= ceiling[k] for k,value in updated.items()):
        raise ValueError('retry outside planned resource ceiling')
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
    return route, rows, updated, preview
