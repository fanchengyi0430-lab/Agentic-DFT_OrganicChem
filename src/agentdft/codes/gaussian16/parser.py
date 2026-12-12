"""Gaussian execution steps and native observations with one-based source lines."""
import hashlib
import math
import re
from pathlib import Path
from bisect import bisect_right
from itertools import accumulate

NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[DdEe][-+]?\d+)?"
SYMBOLS = ("X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
           "Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
           "Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th "
           "Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split()
Z_BY_SYMBOL = {s: i for i, s in enumerate(SYMBOLS)}
LABELS = ("Maximum Force", "RMS Force", "Maximum Displacement", "RMS Displacement")


def number(value):
    v = float(value.replace('D', 'E').replace('d', 'e'))
    if not math.isfinite(v):
        raise ValueError('Non-finite numeric evidence')
    return v

THERMAL = {
    'Zero-point correction': 'zero_point',
    'Thermal correction to Energy': 'energy_correction',
    'Thermal correction to Enthalpy': 'enthalpy_correction',
    'Thermal correction to Gibbs Free Energy': 'gibbs_correction',
    'Sum of electronic and zero-point Energies': 'electronic_plus_zpe',
    'Sum of electronic and thermal Energies': 'thermal_energy',
    'Sum of electronic and thermal Enthalpies': 'thermal_enthalpy',
    'Sum of electronic and thermal Free Energies': 'thermal_free_energy',
}

H2K = 627.5094740631

def quasi_rrho_shift(freqs, T, w0=100.0, Bav=1e-44):
    """G(quasi-RRHO, Grimme, cutoff w0 cm-1) minus G(RRHO) in hartree; real modes only."""
    h, kB, c, R = 6.62607015e-34, 1.380649e-23, 2.99792458e10, 8.314462618
    dS = 0.0
    for w in (f for f in freqs if f > 0):
        x = h * c * w / (kB * T)
        occupation = math.exp(-x) / -math.expm1(-x)
        s_ho = R * (x * occupation - math.log(-math.expm1(-x)))
        mu = h / (8 * math.pi ** 2 * c * w)
        mu = mu * Bav / (mu + Bav)
        s_fr = R * (0.5 + math.log(math.sqrt(8 * math.pi ** 3 * mu * kB * T / h ** 2)))
        wt = 1.0 / (1.0 + (w0 / w) ** 4)
        dS += (wt * s_ho + (1 - wt) * s_fr) - s_ho
    return -T * dS / 4184.0 / H2K


def sha(data):
    return hashlib.sha256(data).hexdigest()


# Gaussian wraps an archive record at 70 characters, wherever that falls. The
# record ends with a backslash and '@', and the wrap can fall between the two.
ARCHIVE_END = re.compile(r'\\(?:\r?\n[ \t]*)?@')


def _complete_native_archive_spans(text):
    """Exclude only complete, parseable native archives, never cross a job boundary.

    Gaussian may wrap its archived route onto a fresh '#' line. That archival
    copy is not a new execution route. Incomplete/malformed records are retained
    as ordinary text, so they cannot hide a later job or waive completeness gates.
    """
    starts = list(re.finditer(r'^[ \t]*1\\1\\', text, re.M))
    spans = []
    for index, start in enumerate(starts):
        found = ARCHIVE_END.search(text, start.end())
        end = found.end() if found else -1
        if end < 0 or (index + 1 < len(starts) and starts[index + 1].start() < end):
            continue
        segment = text[start.start():end]
        # Native records are contiguous wrapped lines, not execution headers.
        if re.search(r'\n[ \t]*\r?\n|^[ \t]*-{5,}[ \t]*$|'
                     r'^[ \t]*(?:Normal termination|Error termination|Link1:|Entering Gaussian)',
                     segment, re.M):
            continue
        compact = ''.join(line.strip() for line in segment.splitlines())
        sections = compact.split('\\\\')
        parsed = archives(segment)
        if (len(sections) >= 4 and sections[1].lstrip().startswith('#') and
                len(parsed) == 1 and parsed[0]['parse_error'] is None and parsed[0]['atoms']):
            spans.append((start.start(), end))
    return spans


def archives(text, first_line=None):
    """Read complete native archive records; do not reinterpret their chemistry."""
    result = []
    for match in re.finditer(r'^\s*1\\1\\.*?' + ARCHIVE_END.pattern, text, re.M | re.S):
        pieces = [line.strip() for line in match[0].splitlines()]
        compact = ''.join(pieces)
        ends = list(accumulate(map(len, pieces)))
        def source_line(position):
            return (first_line or 1) + bisect_right(ends, position)
        parts = compact.split('\\\\')
        item = {'offset': match.start(), 'record_sha256': sha(compact.encode()),
                'header': parts[0], 'complete': True, 'atoms': [], 'parse_error': None}
        try:
            item['job_type'] = parts[0].split('\\')[3]
            coordinate = next(part for part in parts if re.match(r'^-?\d+,\d+\\', part))
            coord_pos = compact.index(coordinate)
            locations = {'job_type': source_line(compact.index(item['job_type'])),
                         'state': source_line(coord_pos), 'atoms': []}
            item['locations'] = locations
            fields = coordinate.split('\\')
            item['charge'], item['multiplicity'] = map(int, fields[0].split(','))
            for j, token in enumerate(fields[1:], 1):
                coord_pos = compact.index('\\' + token, coord_pos) + 1
                locations['atoms'].append(source_line(coord_pos))
                fields_atom = token.split(',')
                if len(fields_atom) not in (4, 5):
                    raise ValueError('Unsupported archive atom record')
                symbol = fields_atom[0]
                if symbol not in Z_BY_SYMBOL or symbol == 'X':
                    raise ValueError('Unsupported archive element or isotope label')
                item['atoms'].append([j, Z_BY_SYMBOL[symbol], *[number(v) for v in fields_atom[-3:]]])
            for key in ('HF', 'RMSD', 'RMSF', 'ZeroPoint', 'Thermal', 'ETot', 'HTot', 'GTot'):
                found = re.search(r'(?:^|\\)' + key + r'=('+NUMBER+r')(?:\\|$)', compact)
                if found:
                    item[key] = number(found[1])
                    locations[key] = source_line(found.start(1))
            found = re.search(r'\\NImag=(\d+)(?:\\|$)', compact)
            item['NImag'] = int(found[1]) if found else None
            if found:
                locations['NImag'] = source_line(found.start(1))
        except (ValueError, StopIteration, IndexError) as exc:
            item['parse_error'] = type(exc).__name__
        result.append(item)
    return result


ERRORS = {
    'max_steps': r'Number of steps exceeded',
    'internal_coordinates': r'Linear angle in Tors|Error in internal coordinate system|FormBX had a problem|Tors failed',
    'scf_failure': r'Convergence failure|SCF has not converged',
    'memory': r'galloc|malloc failed|out of memory|not enough memory',
    'disk': r'Erroneous write|Erroneous read|No space left on device|disk full',
    'wrong_eigenvalues': r'Wrong number of Negative eigenvalues',
}
ERROR = re.compile('|'.join(f'(?P<{code}>{pattern})' for code, pattern in ERRORS.items()), re.I)
ROW = re.compile(r'(Maximum|RMS)\s+(Force|Displacement)\s+(\S+)\s+(\S+)\s+(YES|NO)')
SCF = re.compile(r'SCF Done:\s+E\(([^)]+)\)\s*=\s*(' + NUMBER + ')')
ROUTE = re.compile(r'^#[PpNnTt]?(?:\s|$)')


def _route_start(lines, i):
    # IRC progress counters also start with a hash; only route echoes are delimited.
    if not ROUTE.match(lines[i].strip()) or lines[i].strip().upper().startswith('# OF '):
        return False
    return i == 0 or not lines[i-1].strip() or lines[i-1].strip().startswith('-----')


def _orientation(lines, index, first):
    rows = []
    for pos in range(index + 5, len(lines)):
        fields = lines[pos].split()
        if lines[pos].strip().startswith('-----') and rows:
            return dict(line=first + index, kind=lines[index].strip().split()[0],
                        rows=rows, row_lines=[first + index + 5, first + pos - 1])
        if len(fields) != 6 or fields[0] != str(len(rows) + 1):
            break
        z = int(fields[1])
        if not 0 < z < len(SYMBOLS):
            break
        for token in fields[3:]:
            number(token)
        rows.append([SYMBOLS[z], *fields[3:]])
    raise ValueError(f'incomplete orientation at line {first + index}')


def _checkpoint_cartesians(lines, index, first):
    """Gaussian can print the checkpoint geometry before the first IRC predictor."""
    rows = []
    for raw in lines[index + 1:]:
        fields = [s.strip() for s in raw.split(',')]
        if len(fields) != 5 or fields[0] not in Z_BY_SYMBOL or not re.fullmatch(r'-?\d+', fields[1]):
            break
        for token in fields[2:]:
            number(token)
        rows.append([fields[0], *fields[2:]])
    if rows:
        return dict(rows=rows, line=first + index, row_lines=[first + index + 1, first + index + len(rows)])


def _mode_rows(lines, index, first, frame, values):
    """Read contiguous Atom/AN rows. Column triplets belong to one mode each."""
    vectors = [[] for _ in values]
    elements, row_lines = [], []
    for pos in range(index + 1, len(lines)):
        fields = lines[pos].split()
        if len(fields) != 2 + 3 * len(values) or fields[0] != str(len(elements) + 1):
            break
        z = int(fields[1])
        elements.append(SYMBOLS[z] if 0 < z < len(SYMBOLS) else None)
        row_lines.append(first + pos)
        for k, group in enumerate(vectors):
            group.append([number(x) for x in fields[2 + 3*k:5 + 3*k]])
    complete = frame and elements == [r[0] for r in frame['rows']]
    for mode, group in zip(values, vectors):
        mode.update(vectors=group, vector_lines=row_lines, complete=bool(complete))


def _step(lines, first, archive_records):
    data = dict(normal=False, flags={}, convergence={}, frequencies=[], thermal={}, locations={},
                frames=[], tables=[], energies=[], modes=[], spectra=[], points=[], directions=[], frozen=[],
                errors=[], archives=archive_records, terminations=[], states=[])
    loc = data['locations']
    frame = group = mode_frame = None
    low_row = None
    reading_frozen = False
    for i, raw in enumerate(lines):
        line = raw.strip()
        n = first + i
        if not line:
            reading_frozen = False
            continue
        if line == 'Cite this work as:':
            block = []
            for entry in lines[i+1:]:
                if re.fullmatch(r'\s*\*{4,}\s*', entry):
                    data['citation'] = ' '.join(block)
                    break
                if entry.strip():
                    block.append(entry.strip())
        elif line.startswith('Gaussian 16') and (m := re.search(r'(?:G16Rev|Revision )([A-Z]\.\d+)', line)):
            data['revision'] = m[1]
            if build := re.fullmatch(r'Gaussian 16:\s+(\S+)\s+(\d{1,2}-[A-Za-z]{3}-\d{4})', line):
                data['build'], data['build_date'] = build.groups()
        elif line.startswith('#') and _route_start(lines, i):
            pieces = [line]
            for j in range(i + 1, len(lines)):
                tail = lines[j].strip()
                if not tail or tail.startswith('-----'):
                    break
                # Gaussian wrap consumes one indentation space, also inside words.
                pieces.append(lines[j][1:] if lines[j].startswith(' ') else tail)
            data['route'] = ''.join(pieces)
            loc['route'] = n
        elif line.startswith('Structure from the checkpoint file:'):
            loc['structure_from_checkpoint'] = n
        elif (line.startswith('Redundant internal coordinates found in file.')
              and 'structure_from_checkpoint' in loc and not data['frames'] and 'checkpoint_geometry' not in data):
            checkpoint = _checkpoint_cartesians(lines, i, first)
            if checkpoint:
                data['checkpoint_geometry'] = checkpoint
                loc['checkpoint_geometry'] = checkpoint['row_lines']
        elif line in ('Standard orientation:', 'Input orientation:'):
            try:
                frame = _orientation(lines, i, first)
            except (ValueError, IndexError) as exc:
                frame = None
                data.pop('geometry', None)
                data.setdefault('parse_errors', []).append(dict(line=n, error=str(exc)))
                continue
            data['frames'].append(frame)
            data['geometry'] = frame['rows']
            loc['geometry'] = frame['row_lines']
        elif line == 'Mulliken charges and spin densities:':
            rows = []
            for pos in range(i+2,len(lines)):
                fields = lines[pos].split()
                if len(fields)!=4 or fields[0]!=str(len(rows)+1) or fields[1] not in Z_BY_SYMBOL:
                    break
                try:
                    density = number(fields[3])
                except ValueError:
                    break
                rows.append(dict(atom=int(fields[0]),element=fields[1],density=density,line=first+pos))
            data['spin_densities'] = rows
        elif line.startswith('S**2 before annihilation') and (m := re.match(r'S\*\*2 before annihilation\s+('+NUMBER+r'),', line)):
            data['spin_before'] = dict(value=number(m[1]), line=n)
        elif '<S**2>' in line and (m := re.search(r'<S\*\*2>\s*=\s*('+NUMBER+r')', line)):
            data['spin_expectation'] = dict(value=number(m[1]), line=n)
        elif line == 'The wavefunction is stable under the perturbations considered.' or line.startswith('The wavefunction has an'):
            data.setdefault('stability', []).append(dict(statement=line, line=n, stable=line.startswith('The wavefunction is stable')))
        elif line.startswith('Number of steps in this run=') and (m := re.fullmatch(
                r'Number of steps in this run=\s*(\d+)\s+maximum allowed number of steps=\s*(\d+)\.?', line)):
            data['step_allocation'] = dict(in_this_run=int(m[1]), maximum_allowed=int(m[2]), line=n)
        elif line.startswith('SCF Done:'):
            m = SCF.match(line)
            if m:
                data['energy'], data['scf_method'] = number(m[2]), m[1]
                data['printed_energy'] = m[2]
                data['energies'].append(dict(line=n, energy=data['energy'], method=m[1]))
                loc['energy'] = n
        elif line.startswith('NAtoms=') and (m := re.match(r'NAtoms=\s*(\d+)\b',line)):
            data.setdefault('atom_counts',[]).append(int(m[1]))
        elif line.startswith('Charge') and (m := re.match(r'Charge\s*=\s*(-?\d+)\s+Multiplicity\s*=\s*(\d+)', line)):
            data['state'] = list(map(int, m.groups()))
            data['states'].append(dict(line=n, value=data['state']))
            loc['state'] = n
        elif line.startswith('Item') and 'Converged?' in line:
            data['flags'], data['convergence'], loc['flags'] = {}, {}, {}
            data['tables'].append(dict(line=n, items=data['convergence'], locations=loc['flags']))
        elif line.startswith(('Maximum', 'RMS')) and (m := ROW.fullmatch(line)) and data['tables']:
            key = m[1] + ' ' + m[2]
            measured = m[3] if re.fullmatch(r'\*+', m[3]) else number(m[3])
            data['convergence'][key] = dict(value=measured, threshold=number(m[4]), flag=m[5],
                                            unit='not stated in convergence table')
            data['flags'][key], loc['flags'][key] = m[5], n
        elif line.startswith('Predicted change in Energy=') and data['tables']:
            data['tables'][-1].update(predicted_change=number(line.split('=')[1]), predicted_line=n)
        elif 'Stationary point found' in line:
            data['stationary'], loc['stationary'] = True, n
        elif line == 'Full mass-weighted force constant matrix:':
            low_row = None
        elif line.startswith('Low frequencies ---'):
            fields = line.split('---', 1)[1].split()
            if low_row is None:
                low_row = (n, fields)
            else:
                low_row[1].extend(fields)
        elif line.startswith('Harmonic frequencies'):
            # The unprojected rows precede this heading: rotations and translations with the lowest vibrations.
            data.pop('low_frequencies', None)
            loc.pop('low_frequencies', None)
            if low_row is not None:
                low_line, fields = low_row
                low_row = None
                try:
                    values = [number(v) for v in fields]
                except ValueError:
                    values = []
                if 5 <= len(values) <= 9:
                    data['low_frequencies'], loc['low_frequencies'] = values, low_line
            mode_frame = frame
            data['mode_frame'] = frame
            group = None
            data['frequencies'], data['modes'], loc['frequencies'] = [], [], []
            data['spectra'].append(dict(line=n, frame_line=frame['line'] if frame else None, modes=data['modes']))
        elif re.match(r'^Frequencies\s+--\s', line):
            values = [number(v) for v in line.split('--', 1)[1].split()]
            data['frequencies'].extend(values)
            loc.setdefault('frequencies', []).extend([n] * len(values))
            group = [dict(frequency=v, line=n, vectors=[], complete=False) for v in values]
            data['modes'].extend(group)
        elif group and re.match(r'Atom\s+AN\s+X\s+Y\s+Z', line):
            _mode_rows(lines, i, first, mode_frame, group)
            group = None
        elif line.startswith('Full point group'):
            data['point_group'], loc['point_group'] = line.split()[3].capitalize(), n
            data['printed_point_group'] = line.split()[3]
        elif line.startswith('NBasis='):
            data['basis_functions'], loc['basis_functions'] = int(line.partition('=')[2].split()[0]), n
        elif line.startswith('Standard basis:'):
            data['basis'], loc['basis'] = line.split()[2], n
        elif line == '- Thermochemistry -':
            data['thermal'], loc['thermochemistry'] = {}, n
        elif line.startswith('Temperature') and (m := re.match(r'Temperature\s+('+NUMBER+r') Kelvin\.\s+Pressure\s+('+NUMBER+r') Atm', line)):
            data['thermal'].update(temperature_k=number(m[1]), pressure_atm=number(m[2]))
            loc['temperature_pressure'] = n
        elif line.upper().startswith('ROTATIONAL CONSTANTS (GHZ):'):
            fields = line.partition(':')[2].split()
            data['rotational_constants_ghz'] = ([number(v) for v in fields]
                                                if len(fields) == 3 and all(re.fullmatch(NUMBER, v) for v in fields)
                                                else None)
        elif line.startswith('Rotational symmetry number'):
            data['thermal']['symmetry_number'], loc['symmetry_number'] = number(line.split()[-1]), n
            data['printed_symmetry'] = line.split()[-1]
        elif line.startswith(('Thermal correction', 'Zero-point correction', 'Sum of electronic')):
            label, _, value = line.partition('=')
            if label.strip() in THERMAL:
                key = THERMAL[label.strip()]
                data['thermal'][key], loc[key] = number(value.split()[0]), n
                data.setdefault('printed_corrections', {})[key] = value.split()[0]
        elif line == 'This type of calculation cannot be archived.':
            loc['unarchivable'] = n
        elif line.startswith('Normal termination of Gaussian'):
            data['terminations'].append(dict(kind='normal', line=n))
            loc['normal'] = n
        elif line.startswith('Error termination'):
            data['terminations'].append(dict(kind='error', line=n, text=line))
            data['error_termination'], loc['error_termination'] = True, n
        elif line.startswith('The following ModRedundant input section has been read'):
            reading_frozen = True
            data['modredundant'] = []
            loc['modredundant'] = n
        elif reading_frozen and re.match(r'^[BADLXYZ]\s', line, re.I):
            data['modredundant'].append(dict(line=n, text=line))
            m = re.fullmatch(r'B\s+(\d+)\s+(\d+)(?:\s+'+NUMBER+r')?\s+F', line, re.I)
            if m:
                data['frozen'].append(dict(pair=[int(m[1]), int(m[2])], line=n))
        elif line.startswith('Energy From Chk'):
            data['checkpoint_energy'], loc['checkpoint_energy'] = number(line.partition('=')[2].strip().split()[0]), n
        elif line.startswith('Point Number:') and (m := re.match(r'Point Number:\s*(\d+)\s+Path Number:\s*(\d+)', line)):
            data['points'].append(dict(point=int(m[1]), path=int(m[2]), line=n,
                                       frame_line=frame['line'] if frame else None, energy=data.get('energy'),
                                       energy_line=loc.get('energy')))
        elif 'path direction' in line and (m := re.search(r'in (FORWARD|REVERSE) path direction', line, re.I)):
            data['directions'].append(dict(direction=m[1].lower(), line=n))
        elif re.search(r'Maximum number of corrector steps exce+ded', line, re.I):
            loc['corrector_stop'] = n
        elif (line[0].isalpha() or line.startswith('--')) and (m := ERROR.search(line)):
            data['errors'].append(dict(code=m.lastgroup, line=n, text=line))
    if data['tables']:
        last = data['tables'][-1]
        loc['convergence_table'] = last['line']
        if 'predicted_line' in last:
            loc['predicted_change'] = last['predicted_line']
    if data.get('mode_frame'):
        loc['mode_geometry'] = data['mode_frame']['row_lines']
        loc['mode_vectors'] = [m.get('vector_lines', []) for m in data['modes']]
    if data['frozen']:
        loc['frozen_pairs'] = [p['line'] for p in data['frozen']]
    if data['points']:
        loc['irc_points'] = [{k: p[k] for k in ('path', 'point', 'line', 'frame_line', 'energy_line')}
                             for p in data['points']]
    if data['thermal'].get('temperature_k') and data['frequencies']:
        data['quasi_rrho_shift_hartree'] = quasi_rrho_shift(data['frequencies'], data['thermal']['temperature_k'])
    tail = next((s.strip() for s in reversed(lines) if s.strip()), '')
    data['normal'] = tail.startswith('Normal termination of Gaussian')
    if 'energy' in data:
        thermal = data['thermal']
        for correction, total in [('zero_point', 'electronic_plus_zpe'), ('energy_correction', 'thermal_energy'),
                                  ('enthalpy_correction', 'thermal_enthalpy'), ('gibbs_correction', 'thermal_free_energy')]:
            if correction in thermal and total in thermal:
                data.setdefault('thermal_residuals_hartree', {})[total] = thermal[total] - thermal[correction] - data['energy']
    return data


def parse(raw):
    """Return execution steps in order. Complete native archives cannot supply execution headers."""
    if isinstance(raw, (str, Path)):
        raw = Path(raw).read_bytes()
    text = raw.decode('utf-8', errors='replace').replace('\r\n', '\n')
    lines = text.splitlines()
    records = []
    if '1\\1\\' in text:
        offsets = [0] + [m.end() for m in re.finditer('\n', text)]
        for start, end in _complete_native_archive_spans(text):
            first, last = bisect_right(offsets, start), bisect_right(offsets, end - 1)
            record, = archives(text[start:end], first)
            record.update(offset=start, line=first, end_line=last)
            records.append(record)
            lines[first-1:last] = [''] * (last-first+1)
    starts, seen_route = [0], False
    for i, raw_line in enumerate(lines):
        line = raw_line.lstrip()
        if line.startswith(('Link1:  Proceeding', 'Link1: Proceeding', 'Entering Gaussian System')):
            if i and any(s.strip() for s in lines[starts[-1]:i]):
                boundary = i-1 if lines[i-1].lstrip().startswith('(Enter ') else i
                starts.append(boundary)
            seen_route = False
        if line.startswith('#') and _route_start(lines, i):
            if seen_route:
                starts.append(i)
            seen_route = True
    return [_step(lines[a:b], a+1, [r for r in records if a < r['line'] <= b])
            for a,b in zip(starts, starts[1:] + [len(lines)])]


def geometry_bytes(rows):
    return ''.join(' '.join(row) + '\n' for row in rows).encode('ascii')


def extract(raw, name='last'):
    """Select first, last, frequency, Input, Standard, or a one-based orientation header line."""
    links = parse(raw)
    if name == 'frequency':
        for link in reversed(links):
            if link.get('mode_frame'):
                return link['mode_frame']['rows']
        raise ValueError('frequency geometry not found')
    frames = [frame for link in links for frame in link['frames']]
    if name == 'first' and frames:
        return frames[0]['rows']
    for frame in reversed(frames):
        if name in ('last', frame['kind'], frame['line']):
            return frame['rows']
    raise ValueError(f'geometry not found: {name}')


def displace(raw, displacement_angstrom):
    """Scale each imaginary mode to the requested maximum atomic displacement in its printed frame."""
    link = next((s for s in reversed(parse(raw)) if s['modes']), None)
    if not link or not link.get('mode_frame'):
        raise ValueError('missing frequency geometry')
    rows = link['mode_frame']['rows']
    xyz = [[number(v) for v in row[1:]] for row in rows]
    for mode in link['modes']:
        if mode['frequency'] >= 0:
            continue
        if not mode['complete']:
            raise ValueError('incomplete displacement vectors')
        scale = max(math.hypot(*v) for v in mode['vectors'])
        if not scale:
            raise ValueError('zero displacement vector')
        for atom, vector in zip(xyz, mode['vectors']):
            for k in range(3):
                atom[k] += displacement_angstrom * vector[k] / scale
    return [[row[0], *(format(v, '.10f') for v in atom)] for row, atom in zip(rows, xyz)]


def displaced_geometries(raw, amplitude):
    """Return both senses of the one imaginary mode, in its printed frame."""
    links = parse(raw)
    modes = [(link, mode) for link in links for mode in link['modes'] if mode['frequency'] < 0]
    if len(modes) != 1:
        raise ValueError('displaced_ends requires exactly one imaginary mode')
    link, mode = modes[0]
    if not link.get('mode_frame') or not mode['complete']:
        raise ValueError('displaced_ends requires complete imaginary mode vectors')
    norm = math.hypot(*(v for vector in mode['vectors'] for v in vector))
    if not norm:
        raise ValueError('zero imaginary mode vector')
    geometries = {}
    for sense, sign in (('plus', 1), ('minus', -1)):
        geometries[sense] = [
            [row[0], *(str(number(x) + sign * amplitude * v / norm)
                       for x, v in zip(row[1:], vector))]
            for row, vector in zip(link['mode_frame']['rows'], mode['vectors'])]
    return geometries, mode['frequency']


def displacement_side(geometries, step):
    """Assign the plus sense only when all one-based reacting pairs agree."""
    coordinates = {sense: [list(map(number, row[1:])) for row in rows]
                   for sense, rows in geometries.items()}
    votes, distances = set(), []
    for kind in ('forming', 'breaking'):
        for a, b in step.get(kind, []):
            pair = {sense: math.dist(xyz[a-1], xyz[b-1]) for sense, xyz in coordinates.items()}
            distances.append(dict(kind=kind, pair=[a, b], **pair))
            if pair['plus'] == pair['minus']:
                votes.add('ambiguous')
            elif (pair['plus'] < pair['minus']) == (kind == 'forming'):
                votes.add('product')
            else:
                votes.add('reactant')
    return (votes.pop() if len(votes) == 1 else 'ambiguous'), distances


def read_geometry(path):
    """Read elements and Cartesian coordinates from a log, XYZ or Gaussian input."""
    raw = Path(path).read_bytes()
    if any(marker in raw for marker in (b'Entering Gaussian System', b'Standard orientation:', b'Input orientation:')):
        rows = extract(raw)
    else:
        lines = raw.decode().splitlines()
        if lines and lines[0].strip().isdigit():
            count = int(lines[0])
            rows = [s.split() for s in lines[2:2+count]]
            if len(rows) != count:
                raise ValueError('incomplete XYZ geometry')
        else:
            rows = []
            for line in lines:
                m = re.fullmatch(r'\s*([A-Za-z]{1,2})(?:\([^)]*\))?\s+('+NUMBER+r')\s+('+NUMBER+r')\s+('+NUMBER+r')\s*', line)
                if m:
                    rows.append(m.groups())
                elif rows:
                    break
    if not rows or any(len(row) != 4 or row[0].capitalize() not in Z_BY_SYMBOL for row in rows):
        raise ValueError('unrecognized Cartesian geometry')
    return [r[0].capitalize() for r in rows], [[number(v) for v in r[1:]] for r in rows]
