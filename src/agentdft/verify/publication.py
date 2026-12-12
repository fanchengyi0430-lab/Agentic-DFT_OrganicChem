"""Publish or display the optional comparison without changing the reviewed table."""
import json

from ..energy.diagram import review_digest
from ..io import DATA, encoded, publish, read_json
from . import compare

FILE = 'results/cross-check.json'


def publish_check(controller, db, table, packages):
    path = controller.root / 'plan/energy.json'
    energy_rules = (json.loads(controller.ledger.verified(db, path)) if path.exists()
                    else read_json(DATA/'references/energy.json'))
    check = compare(table, controller.root, read_json(DATA/'references/verify.json'), energy_rules, packages=packages)
    dest = controller.root / FILE
    publish(dest, encoded(check))
    controller.ledger.artifact(db, dest, 'publication', archive=True)
    return dict(result=check['result'], **check['counts'])


def read_check(controller, db):
    path = controller.root / FILE
    if path.is_file():
        return controller.ledger.verified(db, path)


def _cell(checks, *names):
    values = [checks[name] for name in names if name in checks]
    measured = [v for v in values if v.get('difference') is not None]
    parts = []
    if measured:
        worst = max(measured, key=lambda v: v['difference'])
        if worst['unit'] == 'count':
            parts.append('equal' if worst['difference'] == 0 else f"{worst['tool']:g} here, {worst['other']:g} there")
        else:
            parts.append(f"{worst['difference']:.4g} {worst['unit']}")
    for value in values:
        if value.get('agree') is False and value['difference'] is None:
            parts.append(value['reason'])
    return ', '.join(parts) or 'not checked'


def report_sections(controller, db, table):
    """Return state warnings and the section to insert after the energy tables."""
    raw = read_check(controller, db)
    if raw is None:
        return [], []
    check = json.loads(raw)
    if check['table_sha256'] != review_digest(table):
        return [], ['The independent check is out of date and was left out.', '']
    s = check['settings']
    versions = ', '.join(f'{k} {v}' for k, v in check['packages'].items() if v)
    lines = ['## Independent check', '',
             'This tool, cclib and GoodVibes read the same Gaussian output files. Each cell is the largest difference '
             'between this tool and the other two programs. Agreement checks the reading and the arithmetic, not the method.', '',
             f"{versions}. Grimme entropy at {s['s_freq_cutoff']:g} cm⁻¹, {s['inertia']} inertia, harmonic enthalpy, "
             f"frequency and ZPE scale factors {s['freq_scale_factor']:g} and {s['zpe_scale_factor']:g}, "
             f"printed symmetry, {s['temperature']:g} K, {check['pressure_atm']:g} atm "
             f"({s['concentration']:.8g} mol/L).", '',
             '| State | Energy (max) | Frequencies (max) | Geometry (max) | Enthalpy correction | Gibbs correction | '
             'Quasi-harmonic shift | Symmetry number (printed / geometry) | Result |',
             '|---|---:|---:|---:|---:|---:|---:|---|---|']
    warnings = []
    for row in check['states']:
        c = row['checks']
        status = row['result']
        if status == 'DIFFERENT':
            reason = row.get('error') or ', '.join(k.replace('_', ' ') for k, v in c.items() if v.get('agree') is False)
            warnings.append(f"{row['name']} — independent check DIFFERENT. {reason}")
        elif status == 'NOT CHECKED':
            status += ' (' + row['reason'] + ')'
        cells = [row['name'], _cell(c, 'single_point_energy', 'table_energy', 'frequency_energy'),
                 _cell(c, 'cclib_frequencies', 'goodvibes_frequencies'), _cell(c, 'geometry'),
                 _cell(c, 'enthalpy_correction'), _cell(c, 'gibbs_correction'), _cell(c, 'quasi_harmonic_shift'),
                 _cell(c, 'printed_symmetry_number') + ' / ' + _cell(c, 'geometry_symmetry_number'), status]
        lines.append('| ' + ' | '.join(cell.replace('|', '\\|').replace('\n', ' ') for cell in cells) + ' |')
    n = check['counts']
    lines += ['', f"Overall {check['result']} ({n['agree']} agree, {n['differ']} differ, {n['not_checked']} not checked).", '']
    return warnings, lines
