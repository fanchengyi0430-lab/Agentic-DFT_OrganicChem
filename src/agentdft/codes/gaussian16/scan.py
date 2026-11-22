"""Associate optimized relaxed-scan points with their own Gaussian iterations."""
import math
import re

STEP = re.compile(r'\s*Step number\s+(\d+) out of a maximum of\s+\d+ on scan point\s+(\d+) out of\s+(\d+)\s*')
SIZES = {'B': 2, 'A': 3, 'D': 4}


def scan_line(scan, natoms):
    kind, atoms = scan['kind'], scan['atoms']
    count, increment = scan['steps'], scan['increment']
    if (kind not in SIZES or len(atoms) != SIZES[kind] or len(set(atoms)) != len(atoms)
            or any(type(a) != int or not 1 <= a <= natoms for a in atoms)
            or type(count) != int or count < 1 or type(increment) not in (float,int)
            or not math.isfinite(increment) or increment == 0):
        raise ValueError('invalid planned scan')
    from decimal import Decimal
    return ' '.join([kind, *map(str,atoms), 'S', str(count), format(Decimal(str(increment)), 'f')])


def scan_points(raw, link):
    lines = raw.decode('latin1').splitlines()
    steps = []
    for line, text in enumerate(lines, 1):
        if 'Step number' in text:
            match = STEP.fullmatch(text)
            if not match:
                raise ValueError('unrecognized scan iteration at line ' + str(line))
            steps.append((line, *map(int, match.groups())))
    points = []
    previous = last_iteration = last_point = 0
    for index, (line, iteration, label, total) in enumerate(steps):
        first_at_point = label != last_point
        if (total != steps[0][3] or label != len(points)+1 or
                iteration != (1 if first_at_point else last_iteration+1)):
            raise ValueError('inconsistent scan iteration or point numbering')
        after = steps[index+1][0] if index+1 < len(steps) else len(lines)+1
        end = min([f['line'] for f in link['frames'] if line < f['line'] < after] + [after])
        own = [e for e in link['energies'] if previous < e['line'] < line]
        if len(own) != 1:
            raise ValueError('scan iteration lacks a unique preceding SCF')
        frames = [f for f in link['frames'] if previous < f['line'] < own[0]['line']]
        standard = [f for f in frames if f['kind'] == 'Standard']
        frame, = standard or [f for f in frames if f['kind'] == 'Input']
        complete = [n for n in range(line+1,end) if lines[n-1].strip() in
                    ('Optimization completed.', 'Optimization completed on the basis of negligible forces.')]
        stationary = [n for n in range(line+1,end) if '-- Stationary point found' in lines[n-1]]
        if complete or stationary:
            table, = [t for t in link['tables'] if line < t['line'] < end]
            if (len(complete) != 1 or len(stationary) != 1 or len(table['items']) != 4
                    or not table['line'] < complete[0] <= stationary[0]):
                raise ValueError('ambiguous scan completion')
            state = next((s for s in reversed(link['states']) if s['line'] <= line), None)
            points.append(dict(number=label, total=total, iteration=iteration, energy=own[0]['energy'],
                               frame_line=frame['line'], energy_line=own[0]['line'], table_line=table['line'],
                               completion_line=complete[0], stationary_line=stationary[0], rows=frame['rows'],
                               state=state))
        previous, last_point, last_iteration = line, label, iteration
    return points
