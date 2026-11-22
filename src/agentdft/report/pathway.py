"""Publish a pathway and its evidence from one ledger snapshot."""
from ..energy.pathway import project_table, publish_table
from ..io import publish


def write_pathway(ctrl, db, history, entries):
    table = project_table(ctrl, db)
    decisions = [dict(row) for row in db.execute("SELECT * FROM decisions WHERE actor='lead' ORDER BY rowid")]
    table.update(verdict_history=entries, lead_decisions=decisions)
    conventions, budget = table['conventions'], table['budget']
    def fmt(x):
        return '' if x is None else f'{x:.2f}'
    def cell(s):
        return str(s).replace('|', '\\|').replace('\n', ' ')
    lines = ['# Pathway report', '', table['question'], '', 'Awaiting independent review.', '',
             '## States', '', '| State | Origin | Qualification | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic |',
             '|---|---|---|---:|---:|---:|---:|']
    for s in table['states']:
        lines.append('| ' + ' | '.join([cell(s['name']),cell(s['origin']),s['status'],
                                        *[fmt(s['delta_'+k]) for k in ('e','h','g','gq')]]) + ' |')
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
        lines.append('| ' + ' | '.join([cell(row['name']),cell(row['from']),cell(row['to']),
                                       *[fmt(row['delta_'+k]) for k in ('e','h','g','gq')]]) + ' |')
    lines.append('')
    for step in table['steps']:
        label = f"{step['id']} ({step['reactant']} → {step['product']})"
        if step['status'] == 'verified':
            lines.append(f"- {label} — {step['reactant']} → {step['ts']}, ΔG‡ {fmt(step['barrier'])} kcal/mol.")
        else:
            lines.append(f"- {label} — barrier unresolved.")
            for decision in decisions:
                if decision['scope'] == step['id'] and decision['question'] == 'Assess unresolved step':
                    lines.append('  ' + decision['reason'])
    lines += ['', '## Ordered paths', '']
    for path in table['paths']:
        span = path['highest_span']
        value = f"{span['minimum']} → {span['ts']}, {fmt(span['kcal'])} kcal/mol" if span else 'incomplete'
        lines.append(f"- {path['id']} — {' → '.join(path['states'])}. Highest forward span — {value}.")
    for row in table['effective']:
        lines.append(f"- {row['name']} — Boltzmann effective barrier {fmt(row['delta_g'])} kcal/mol "
                     f"({', '.join(row['ts_used'])} over {', '.join(row['reactants_used'])}).")
    lines += ['', '## Conventions', '', f"Temperature {conventions['temperature_k']} K and gas pressure "
              f"{conventions['pressure_atm']} atm. Reference zero {conventions['reference_zero']}.",
              'Absolute energies are in hartree. Differences and barriers are in kcal/mol.',
              'Each large-basis single point uses the enthalpy and Gibbs corrections of its own frequency job.',
              'Harmonic free energies are accompanied by the real-mode quasi-harmonic entropy interpolation at the stated reference frequency.',
              f"Reference frequency {conventions['reference_frequency_cm1']} cm⁻¹. "
              f"Average rotor inertia {conventions['average_moment_kg_m2']:g} kg m².",
              f"Conformer treatment — {conventions['conformer']}. Symmetry numbers are used as printed.",
              ', '.join(f"{s['name']} {s['symmetry_number']:g}" for s in table['states'] if s.get('symmetry_number'))]
    c = conventions['concentration_mol_l']
    lines.append(f'Concentration standard state {c} mol/L. Each separated species contributes RT ln(C°RT/p°).'
                 if c is not None else 'Gas-phase pressure standard state.')
    lines += ['', f"Core-hours used {budget['spent']/3600:.3f} of {budget['cap']/3600:g}.", '', *history,
              '', '## Lead decision history', '']
    lines.extend(f"- {d['scope']} — {d['decision']}. {d['reason']}" for d in decisions)
    publish_table(ctrl, db, table)
    dest = ctrl.root/'results/report.md'
    publish(dest, ('\n'.join(lines)+'\n').encode())
    ctrl.ledger.artifact(db, dest, 'publication', archive=True)
    return {'report':'results/report.md', 'table':'results/energy-table.json'}
