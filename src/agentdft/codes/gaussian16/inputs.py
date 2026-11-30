"""Build ASCII Gaussian input from a plan job and its qualified source."""
from math import dist
import re

from .parser import Z_BY_SYMBOL, number, parse
from .distances import preparation_limits, set_distances


def minimum(routes, plan, source):
    return routes['min'].format(T=plan['temperature_k'], P=plan['pressure_atm'])


def constrained(routes, plan, source):
    return routes['constrained']


def constrained_freq(routes, plan, source):
    return routes['constrained_freq'].format(T=plan['temperature_k'], P=plan['pressure_atm'])


def transition_state(routes, plan, source):
    if source['type'] == 'checkpoint':
        raise ValueError('a transition state requires fresh Cartesian coordinates')
    return routes['ts'].format(T=plan['temperature_k'], P=plan['pressure_atm'])


def irc(routes, plan, source):
    if source['type'] != 'checkpoint' or source.get('direction') not in ('Forward', 'Reverse'):
        raise ValueError('IRC needs a checkpoint and one named direction')
    return routes['irc'].format(fc='RCFC' if source.get('force_constants', True) else 'CalcFC',
                                direction=source['direction'])


def scf_route(route, keyword):
    if re.search(r'\bSCF=\([^)]*\)', route, re.I):
        return re.sub(r'\bSCF=\([^)]*\)', keyword, route, flags=re.I)
    return route + ' ' + keyword


def single_point(routes, plan, source):
    route = routes['sp']
    if source['type'] == 'checkpoint':
        route += ' Geom=AllCheck Guess=Read'
    return route


def scan(routes, plan, source):
    return routes['scan']


ROUTES = dict(min=minimum, sp=single_point, ts=transition_state, constrained=constrained,
              constrained_freq=constrained_freq, irc=irc, scan=scan)


def route_for(job, protocol, plan):
    kind = job['kind']
    routes = protocol.get('routes')
    if kind == 'stability':
        if not routes or not routes.get(kind) or job['input']['type'] != 'checkpoint':
            raise ValueError('stability requires a protocol route and a checkpoint')
        return routes[kind]
    if routes is None:
        level = protocol['single_point' if kind == 'sp' else 'opt_freq']
        prefix = '# ' + level['functional'].replace('-', '') + '/' + level['basis'] + ' '
        task = {'sp': 'SP NoSymm', 'min': 'Opt Freq Temperature={T} Pressure={P}'}[kind]
        routes = {kind: prefix + task + ' Int=' + protocol['grid']}
    return ROUTES[kind](routes, plan, job['input'])


def xyz_rows(raw):
    lines = raw.decode('ascii').splitlines()
    if len(lines) < 3 or len(lines) != int(lines[0]) + 2:
        raise ValueError('invalid XYZ atom count')
    return [line.split() for line in lines[2:]]


def job_roles(job, plan, key):
    roles = dict(plan.get('job_roles', {}).get(key, {}), **job.get('roles', {}))
    roles['species_id'] = job['species']
    if job['kind'] == 'scan':
        roles['scan'] = job['scan']
    if job.get('step'):
        step, = [s for s in plan['steps'] if s['id'] == job['step']]
        roles.setdefault('reacting_pairs', [dict(pair=p, sense=s) for s in ('forming','breaking') for p in step[s]])
    return roles


def make_input(job, plan, protocol, *, roles, rows=None, from_file=False, route=None, resources=None, title='DFT calculation', limits=None):
    kind = job['kind']
    checkpoint = job['input']['type'] == 'checkpoint'
    if (kind in ('irc','stability') and not checkpoint) or (checkpoint and kind not in ('irc','sp','stability')):
        raise ValueError('incompatible checkpoint source')
    r = resources or job.get('resources', plan['resources'])
    lines = ['%chk=output.chk', '%nprocshared=' + str(r['cores']), '%mem=' + str(r['gaussian_gb']) + 'GB']
    if checkpoint:
        lines.append('%oldchk=parent.chk')
    lines += [route or route_for(job, protocol, plan), '']
    if checkpoint:
        if rows is not None:
            raise ValueError('checkpoint input has no molecule section')
        return ('\n'.join(lines)+'\n').encode('ascii')
    species, = [s for s in plan['species'] if s['id'] == job['species']]
    if not rows or [row[0] for row in rows] != species['atoms']:
        raise ValueError('geometry does not match planned atom order')
    xyz = []
    for row in rows:
        if len(row) != 4 or row[0] not in Z_BY_SYMBOL or row[0] == 'X':
            raise ValueError('invalid atom or Cartesian coordinates')
        xyz.append([number(str(v)) for v in row[1:]])
    frozen = roles.get('frozen_pairs', []) if kind in ('constrained', 'constrained_freq') else []
    if kind in ('constrained', 'constrained_freq') and not frozen:
        raise ValueError('a constrained input needs frozen distances')
    original_xyz = xyz
    if frozen:
        if limits is None:
            limits = preparation_limits()
        if 'move' in job:
            xyz = set_distances(xyz, frozen, job['move'], roles.get('intended_bonds', species['bonds']), limits)
        else:
            for f in frozen:
                i,j = f['pair']
                if min(i,j) < 1 or i == j or max(i,j) > len(xyz) or abs(dist(xyz[i-1], xyz[j-1])-f['target']) > limits['target_tolerance_angstrom']:
                    raise ValueError('adjusting a frozen distance requires planned moving atoms')
    lines += [title, '', '%d %d' % (species['charge'], species['multiplicity'])]
    for row, original, coords in zip(rows, original_xyz, xyz):
        if from_file or coords != original:
            lines.append('%-2s %16.10f %16.10f %16.10f' % (row[0], *coords))
        else:
            if any(not re.fullmatch(r'[-+]?\d+\.\d+', str(v)) for v in row[1:]):
                raise ValueError('Gaussian needs decimal coordinates')
            lines.append(' '.join(map(str,row)))
    lines.append('')
    if kind == 'scan':
        from .scan import scan_line
        lines += [scan_line(job['scan'], len(rows)), '']
    if frozen:
        lines.extend('B %d %d F' % tuple(f['pair']) for f in frozen)
        lines.append('')
    return ('\n'.join(lines)+'\n').encode('ascii')


def final_input_rows(raw):
    """Carry the last input orientation into the next Cartesian deck when printed."""
    return final_input_geometry(parse(raw))


def final_input_geometry(links):
    frames = [f for step in links for f in step['frames']]
    if not frames:
        raise ValueError('no final geometry found')
    return next((f['rows'] for f in reversed(frames) if f['kind'] == 'Input'), frames[-1]['rows'])


def endpoint_frame(raw, endpoint):
    link, = parse(raw)
    if endpoint['line'] == link['locations'].get('geometry'):
        return link['frames'][-1]
    for point in link['points']:
        if point['line'] == endpoint['line']:
            for frame in link['frames']:
                if frame['line'] == point['frame_line']:
                    return frame
    raise ValueError('IRC endpoint has no corresponding source geometry')


def endpoint_rows(raw, endpoint):
    return endpoint_frame(raw, endpoint)['rows']
