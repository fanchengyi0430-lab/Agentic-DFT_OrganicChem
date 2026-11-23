"""Publish a pathway and its evidence from one ledger snapshot."""
import re
from ..energy.pathway import expression_name, project_table, publish_table, review_line
from ..io import publish
from ..ledger import LEAD_ANSWER, REVIEW_PROGRAM
from . import decision_block


def reviewer_checkpoints(db):
    groups = {}
    for row in db.execute("""SELECT *, json_extract(evidence,'$[#-1]') AS source FROM decisions WHERE actor='reviewer'
                             AND question IN ('Job checkpoint', 'Energy table', 'Plan') ORDER BY rowid"""):
        groups.setdefault(row['reason'], []).append(row)
    lines = ['', '## Reviewer checkpoints', '']
    for reviews in groups.values():
        targets = []
        for review in reviews:
            when = review['recorded_at'] + ' UTC' if review['recorded_at'] else 'time unrecorded'
            target = review['scope'] if review['question'] == 'Job checkpoint' else review['question'].lower()
            target += ' — ' + review['decision'].upper().replace('-', ' ')
            source = review['source']
            if source == LEAD_ANSWER or (isinstance(source, str) and source.startswith(REVIEW_PROGRAM + ' (')):
                target += ', ' + source
            targets.append(f'{target} ({when})')
        lines.extend(['- ' + ', '.join(targets), *decision_block(reviews[0])])
    return lines


def write_pathway(ctrl, db, history, entries):
    table = project_table(ctrl, db)
    decisions = [dict(row) for row in db.execute("SELECT * FROM decisions WHERE actor='lead' ORDER BY rowid")]
    table.update(verdict_history=entries, lead_decisions=decisions)
    conventions, budget = table['conventions'], table['budget']
    states = {s['id']:s for s in table['states']}
    def name(expr):
        return expression_name(states, expr)
    def fmt(x, decimals=2):
        return '' if x is None else f'{x:.{decimals}f}'
    def cell(s):
        return str(s).replace('|', '\\|').replace('\n', ' ')
    verified = sum(s['status'] == 'verified' for s in table['states'])
    summary = [f"The calculations verified {verified} of {len(states)} states."]
    if table['steps']:
        for status, label in [('verified', 'resolved'), ('unresolved', 'unresolved')]:
            steps = [s['id'] for s in table['steps'] if s['status'] == status]
            if steps:
                verb = 'is' if len(steps) == 1 else 'are'
                names = ', '.join(steps[:-1]) + ' and ' + steps[-1] if len(steps) > 1 else steps[0]
                summary.append(f"{'Step' if len(steps) == 1 else 'Steps'} {names} {verb} {label}.")
            else:
                summary.append(f"No steps are {label}.")
        if any(s['status'] == 'unresolved' for s in table['steps']):
            summary.append('No barrier is given for an unresolved step.')
    else:
        summary.append('The plan contains no elementary steps.')
    lines = ['# Pathway report', '', table['question'], '', ' '.join(summary), '',
             'Review status — ' + review_line(table) + '.', '', '## States', '',
             '| State | Origin | Qualification | E (Eh) | H (Eh) | G harmonic (Eh) | G quasi-harmonic (Eh) | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |',
             '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for s in table['states']:
        lines.append('| ' + ' | '.join([cell(name(s['id'])),cell(s['origin']),s['status'],
                                        *[fmt(s[k], 9) for k in ('e','h','g','gq')],
                                        *[fmt(s['delta_'+k]) for k in ('e','h','g','gq')]]) + ' |')
    zero = conventions['reference_zero']
    if states[zero]['status'] == 'unresolved':
        lines += ['', f"The relative columns are blank because the reference zero ({name(zero)}) is unresolved."]
    for s in table['states']:
        if s.get('fill_from'):
            lines += ['', f"{s['name']} — {cell(s['fill_from'])}"]
        for warning in s['warnings']:
            lines += ['', f"{s['name']} — {warning['code']}. Printed {warning['printed']}, expected {warning['expected']}, "
                          f"RT ln(expected/printed) {fmt(warning['rt_log_ratio_kcal'])} kcal/mol."]
    lines += ['', '## Differences and elementary barriers', '',
              '| Difference | From | To | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |',
              '|---|---|---|---:|---:|---:|---:|']
    for row in table['differences']:
        lines.append('| ' + ' | '.join([cell(row['name']),cell(name(row['from'])),cell(name(row['to'])),
                                       *[fmt(row['delta_'+k]) for k in ('e','h','g','gq')]]) + ' |')
    lines.append('')
    displayed = {e['lead_decision']['id'] for e in entries if 'lead_decision' in e}
    labels = {'Assess unresolved step': 'Lead assessment', 'Lead note on resolved step': 'Lead note'}
    for step in table['steps']:
        label = f"{step['id']} ({name(step['reactant'])} → {name(step['product'])})"
        if step['status'] == 'verified':
            lines.append(f"- {label} — {name(step['reactant'])} → {name(step['ts'])}, ΔG‡ {fmt(step['barrier'])} kcal/mol.")
        else:
            missing = ', '.join(map(name, step['missing_states']))
            lines.append(f"- {label} — barrier unresolved." + (f" No qualified energy yet for: {missing}." if missing else ''))
        for decision in decisions:
            if decision['scope'] == step['id'] and decision['question'] in labels:
                lines.extend(['', '  ' + labels[decision['question']], *decision_block(decision)])
                displayed.add(decision['id'])
    lines += ['', '## Ordered paths', '']
    for path in table['paths']:
        span = path['highest_span']
        value = f"{name(span['minimum'])} → {name(span['ts'])}, {fmt(span['kcal'])} kcal/mol" if span else 'incomplete'
        lines.append(f"- {path['id']} — {' → '.join(map(name, path['states']))}. Highest forward span — {value}.")
    for row in table['effective']:
        lines.append(f"- {row['name']} — Boltzmann effective barrier {fmt(row['delta_g'])} kcal/mol "
                     f"({', '.join(map(name, row['ts_used']))} over {', '.join(map(name, row['reactants_used']))}).")
    lines += ['', '## Conventions', '', f"Temperature {conventions['temperature_k']} K and gas pressure "
              f"{conventions['pressure_atm']} atm. Reference zero {name(zero)}.",
              'Absolute energies are in hartree. Differences and barriers are in kcal/mol.',
              'Each large-basis single point uses the enthalpy and Gibbs corrections of its own frequency job.',
              'Harmonic free energies are accompanied by the real-mode quasi-harmonic entropy interpolation at the stated reference frequency.',
              f"Reference frequency {conventions['reference_frequency_cm1']} cm⁻¹. "
              f"Average rotor inertia {conventions['average_moment_kg_m2']:g} kg m².",
              f"Conformer treatment — {conventions['conformer']}. Symmetry numbers are used as printed.", '']
    lines.extend(f"- {s['name']}: {s['symmetry_number']:g}" for s in table['states'] if s.get('symmetry_number'))
    lines.append('')
    c = conventions['concentration_mol_l']
    lines.append(f'Concentration standard state {c} mol/L. Each separated species contributes RT ln(C°RT/p°).'
                 if c is not None else 'Gas-phase pressure standard state.')
    if any('|' in expr for expr in states) or any('|' in d[k] for d in table['differences'] for k in ('from', 'to')):
        lines.append('A state written “lowest of N” is the alternative with the lowest harmonic free energy among N qualified alternatives, and it stays unresolved until all N are qualified.')
    lines += ['', f"Core-hours used {budget['spent']/3600:.3f} of {budget['cap']/3600:g}.", '', *history]
    for d in decisions:
        if d['id'] not in displayed:
            lines.extend(['', f"- {d['question']} — {d['scope']}", *decision_block(d)])
    lines.extend(reviewer_checkpoints(db))
    lines.extend(['', '## Lead decision history', ''])
    for d in decisions:
        when = d['recorded_at'] + ' UTC' if d['recorded_at'] else 'time unrecorded'
        first = re.split(r'(?<=[.!?])\s+|\n\s*\n', d['reason'], maxsplit=1)[0]
        lines.append(f"- {when} — {d['actor']}, {d['decision']} ({d['scope']}). "
                     f"{' '.join(first.split())} [Full reason](#decision-{d['id']})")
    publish_table(ctrl, db, table)
    dest = ctrl.root/'results/report.md'
    publish(dest, ('\n'.join(lines)+'\n').encode())
    ctrl.ledger.artifact(db, dest, 'publication', archive=True)
    return {'report':'results/report.md', 'table':'results/energy-table.json'}
