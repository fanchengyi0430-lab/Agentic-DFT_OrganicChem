"""Independent, read-only comparison of the evidence behind an energy table."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from importlib import import_module, metadata
import io
from itertools import combinations
import logging
import math
from pathlib import Path
import sys

from ..codes.gaussian16.parser import H2K, SYMBOLS, Z_BY_SYMBOL, parse
from ..energy.diagram import review_digest
from ..energy.pathway import terms
from ..io import digest


@contextmanager
def _quiet():
    previous = logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            yield
    finally:
        logging.disable(previous)


def load_packages():
    """Preflight the optional readers before a command opens the project for writing."""
    packages = {}
    with _quiet():
        for name in ('cclib', 'goodvibes'):
            try:
                packages[name] = import_module(name)
            except (Exception, SystemExit) as exc:
                windows = (r'.venv\Scripts\python.exe -m pip install --no-deps --only-binary :all: '
                           r'--require-hashes -r bootstrap\windows-x64-verify.lock')
                mac = ('.venv/bin/python -m pip install --no-deps --only-binary :all: '
                       '--require-hashes -r bootstrap/macos-arm64-verify.lock')
                install = {'win32': windows, 'darwin': mac}.get(sys.platform, f'Windows: {windows}  Apple silicon: {mac}')
                raise ValueError(f'Cannot import {name} ({exc}). Install the cross-check packages with {install}') from None
        try:
            packages['pymsym'] = import_module('pymsym')
        except (Exception, SystemExit):
            packages['pymsym'] = None
    return packages


@contextmanager
def _output(root, evidence):
    attempt = evidence['attempt']
    if not attempt or Path(attempt).name != attempt or attempt in ('.', '..'):
        raise ValueError('invalid attempt in table evidence')
    path = root / 'runs' / attempt / 'output.log'
    if path.resolve() != path:
        raise ValueError('output path does not match the recorded attempt')
    raw = path.read_bytes()
    if digest(raw) != evidence['log_sha256']:
        raise ValueError(f'output hash differs from the table for attempt {attempt}')
    yield path, parse(raw)[-1]
    # Both libraries open paths themselves. Reject a replacement during their read.
    if path.read_bytes() != raw:
        raise ValueError(f'output changed during the check for attempt {attempt}')


def _measurement(tool, other, difference, tolerance, unit, reason=None):
    if difference is not None and not math.isfinite(difference):
        raise ValueError('non-finite comparison')
    result = dict(tool=tool, other=other, difference=difference, tolerance=tolerance, unit=unit,
                  agree=difference is not None and difference <= tolerance)
    if reason:
        result['reason'] = reason
    return result


def _scalar(tool, other, tolerance, unit):
    return _measurement(tool, other, abs(tool - other), tolerance, unit)


def _frequencies(tool, other, tolerance):
    tool, other = sorted(tool), sorted(map(float, other))
    if not all(map(math.isfinite, tool + other)):
        raise ValueError('non-finite frequency')
    if len(tool) != len(other):
        return _measurement(tool, other, None, tolerance, 'cm⁻¹', 'frequency counts differ')
    largest = max((abs(a-b) for a, b in zip(tool, other)), default=0.)
    return _measurement(tool, other, largest, tolerance, 'cm⁻¹')


def _geometry(rows, data, tolerance):
    tool = dict(elements=[row[0] for row in rows], xyz=[list(map(float, row[1:])) for row in rows])
    other = dict(elements=[SYMBOLS[z] for z in data.atomnos], xyz=data.atomcoords[-1].tolist())
    if len(other['xyz']) != len(other['elements']) or any(len(p) != 3 for p in other['xyz']):
        raise ValueError('incomplete cclib final geometry')
    if not all(math.isfinite(v) for p in other['xyz'] for v in p):
        raise ValueError('non-finite coordinate')
    if tool['elements'] != other['elements']:
        return _measurement(tool, other, None, tolerance, 'Å', 'element sequences differ')
    def distance(geometry, i, j):
        return math.dist(geometry['xyz'][i], geometry['xyz'][j])
    largest = max((abs(distance(tool, i, j) - distance(other, i, j))
                   for i, j in combinations(range(len(rows)), 2)), default=0.)
    return _measurement(tool, other, largest, tolerance, 'Å')


def _skip(reason):
    return dict(status='not checked', reason=reason)


def _energy(data, cclib):
    if data is None:
        raise ValueError('cclib could not read the output')
    return float(cclib.parser.utils.convertor(data.scfenergies[-1], 'eV', 'hartree'))


def _check_species(state, root, rules, settings, packages, checks, conventions):
    cclib = packages['cclib']
    tol = rules['tolerances']
    energy_tol = tol['electronic_energy_hartree']
    evidence = state['evidence']
    if 'minimum' in evidence:
        # The ethylene report publishes its pilot table with these historical evidence names.
        evidence = {role: dict(evidence[key], log_sha256=evidence[key]['output_sha256'])
                    for role, key in [('frequency', 'minimum'), ('single_point', 'single_point')]}
        state = dict(state, symmetry_number=conventions['symmetry_number'], standard_shift_kcal=0.)
    with _output(root, evidence['single_point']) as (path, sp):
        energy = _energy(cclib.io.ccread(str(path)), cclib)
        checks['single_point_energy'] = _scalar(sp['energy'], energy, energy_tol, 'Eh')
        checks['table_energy'] = _scalar(state['e'], energy, energy_tol, 'Eh')

    if len(state.get('atoms') or []) == 1:
        for key in ('frequency_energy', 'cclib_frequencies', 'geometry', 'goodvibes_frequencies',
                    'enthalpy_correction', 'gibbs_correction', 'quasi_harmonic_shift',
                    'printed_symmetry_number', 'geometry_symmetry_number'):
            checks[key] = _skip(rules['not_checked']['one_atom'])
        return

    with _output(root, evidence['frequency']) as (path, small):
        data = cclib.io.ccread(str(path))
        checks['frequency_energy'] = _scalar(small['energy'], _energy(data, cclib), energy_tol, 'Eh')
        frequencies = small['frequencies']
        checks['cclib_frequencies'] = _frequencies(frequencies, data.vibfreqs, tol['frequency_cm1'])
        checks['geometry'] = _geometry(small['geometry'], data, tol['interatomic_distance_angstrom'])
        thermo = packages['goodvibes'].compute_thermo(str(path), **settings)
        checks['goodvibes_frequencies'] = _frequencies(
            frequencies, (thermo.im_frequency_wn or []) + (thermo.frequency_wn or []), tol['frequency_cm1'])
        for name, tool, other in (
                ('enthalpy_correction', (state['h'] - state['e']) * H2K, thermo.enthalpy - thermo.scf_energy),
                ('gibbs_correction', (state['g'] - state['e']) * H2K - state['standard_shift_kcal'],
                 thermo.gibbs_free_energy - thermo.scf_energy),
                ('quasi_harmonic_shift', state['qshift'] * H2K, thermo.qh_gibbs_free_energy - thermo.gibbs_free_energy)):
            checks[name] = _scalar(tool, other * H2K, tol[name + '_kcal_mol'], 'kcal/mol')
        checks['printed_symmetry_number'] = _scalar(state['symmetry_number'], thermo.symmno, 0, 'count')

    geometry = checks['geometry']['tool']
    if packages['pymsym'] is None:
        symmetry = _skip(rules['not_checked']['symmetry_from_geometry'])
    elif state.get('geometry_symmetry_number') is None:
        symmetry = _skip('The table has no geometry symmetry number.')
    else:
        numbers = [Z_BY_SYMBOL[s] for s in geometry['elements']]
        try:
            found = int(packages['pymsym'].get_symmetry_number(numbers, geometry['xyz']))
        except (Exception, SystemExit) as exc:
            symmetry = _skip('pymsym could not analyse this geometry: ' + ' '.join(f'{type(exc).__name__}: {exc}'.split()))
        else:
            symmetry = _scalar(state['geometry_symmetry_number'], found, 0, 'count')
    checks['geometry_symmetry_number'] = symmetry


def compare(table, root, rules, energy_rules, *, packages=None):
    """Return a JSON-ready result without opening a ledger or publishing files."""
    packages = packages if packages is not None else load_packages()
    versions = {name: (getattr(module, '__version__', None) or metadata.version(name)) if module else None
                for name, module in packages.items()}
    root = Path(root).resolve()
    temperature = table['conventions']['temperature_k']
    pressure = table['conventions']['pressure_atm']
    constants = packages['goodvibes'].constants
    gv = rules['goodvibes_settings']
    if gv['enthalpy_treatment'] != 'harmonic' or gv['symmetry_number'] != 'as printed in the output file':
        raise ValueError('the cross-check requires harmonic enthalpy and the printed symmetry number')
    settings = dict(QS=gv['entropy_treatment'], QH=False, s_freq_cutoff=energy_rules['reference_frequency_cm1'],
                    inertia=gv['average_moment'].split(',')[0], freq_scale_factor=gv['frequency_scale_factor'],
                    zpe_scale_factor=gv['zero_point_scale_factor'], symm=False, temperature=temperature,
                    concentration=pressure * constants.ATMOS / (constants.GAS_CONSTANT * temperature))
    rows = []
    with _quiet():
        for state in table['states']:
            if terms(state['id']) != [[state['id']]]:
                continue
            checks = {}
            row = dict(id=state['id'], name=state['name'], checks=checks)
            rows.append(row)
            if state['status'] != 'verified':
                row.update(result='NOT CHECKED', reason='state is ' + state['status'])
                continue
            try:
                _check_species(state, root, rules, settings, packages, checks, table['conventions'])
            except (Exception, SystemExit) as exc:
                row.update(result='DIFFERENT', error=' '.join(f'{type(exc).__name__}: {exc}'.split()))
            else:
                row['result'] = 'DIFFERENT' if any(c.get('agree') is False for c in checks.values()) else 'AGREE'
    counts = {key: sum(r['result'] == label for r in rows) for key, label in
              [('agree', 'AGREE'), ('differ', 'DIFFERENT'), ('not_checked', 'NOT CHECKED')]}
    return dict(schema=1, table_sha256=review_digest(table), rules_revision=rules['revision'], packages=versions,
                settings=settings, temperature_k=temperature, pressure_atm=pressure, states=rows,
                result='DIFFERENT' if counts['differ'] else 'AGREE', counts=counts)
