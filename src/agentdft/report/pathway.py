"""Publish a pathway and its evidence from one ledger snapshot."""
import json
import re
from decimal import Decimal
from ..energy.pathway import R_KCAL, UNRESOLVED_DIFFERENCES, expression_name, project_table, publish_table, review_line
from ..graph import dependents
from ..io import publish
from ..ledger import LEAD_ANSWER, REVIEW_PROGRAM
from ..controller.questions import hours, questions
from ..search import CHECKPOINT_CLOSE, allowances, closures
from .decisions import checkpoint_answer, checkpoint_note
from . import bind_report, decision_block, question_section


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


def _group_handoffs(decisions):
    rows, groups = [], {}
    for d in decisions:
        if d['question'] != 'Accept event handoff':
            rows.append(d)
            continue
        second = d['recorded_at'][:19] if d['recorded_at'] else d['id']
        key = (d['actor'], d['question'], d['reason'], second)
        if key not in groups:
            groups[key] = []
            rows.append(dict(d, events=groups[key]))
        groups[key].append(json.loads(d['evidence'])[0])
    return rows


def _comparison_text(states, ref, barrier, ts, *, span=False):
    def kcal(value):
        return f'{value:.2f}'.replace('-', '−') + ' kcal/mol'
    a, b = ref['reactant'], ref['product']
    left, right = (expression_name(states, side['expression']) for side in (a,b))
    lines = []
    if barrier is not None:
        lines.append(f"Highest forward span — {left} → {ts}, {kcal(barrier)}." if span else
                     f"ΔG‡ {kcal(barrier)} from {left} to {ts}.")
    if a['irc_end']:
        end = f"the IRC end (`{a['irc_end']['id']}`)"
        if a['gap_kcal'] is not None:
            end += (', the same state (gap 0.00 kcal/mol)' if a['chosen']['id'] == a['irc_end']['id'] else
                    f", {kcal(abs(a['gap_kcal']))} {'below' if a['gap_kcal'] < 0 else 'above'} the chosen reactant")
        if ref['irc_barrier_kcal'] is not None:
            quantity = 'the span' if span else 'ΔG‡'
            lines.append(f"From {end}, {quantity} is {kcal(ref['irc_barrier_kcal'])}.")
        elif a['gap_kcal'] is not None:
            lines.append(f"The connected reactant is {end}.")
    if b['gap_kcal'] is not None:
        end = b['irc_end']['id']
        right += (f" (IRC end `{end}`, gap 0.00 kcal/mol)" if b['chosen']['id'] == end else
                  f", {kcal(abs(b['gap_kcal']))} {'above' if b['gap_kcal'] < 0 else 'below'} the IRC end (`{end}`)")
    if ref['reaction_kcal'] is not None:
        lines.append(f"ΔG {kcal(ref['reaction_kcal'])} from {a['chosen']['name']} to {right}.")
    elif b['gap_kcal'] is not None:
        lines.append(f"The product reference is {right}.")
    if ref['irc_reaction_kcal'] is not None:
        lines.append(f"Between the IRC ends, ΔG {kcal(ref['irc_reaction_kcal'])}.")
    for side, label in ((a,'reactant'),(b,'product')):
        if ('|' in side['expression'] or ' + ' in side['expression']) and not side['irc_end']:
            lines.append(f"The IRC-end {label} comparison is unavailable.")
    return ' '.join(lines)


def report_steps(ctrl, db, table):
    """Include direct job closures in the wording without changing the reviewed table."""
    steps = table['steps']
    if not any(s['missing_states'] and not s.get('closed') for s in steps):
        return steps
    roots = [job for job, record in ctrl._records(db).items() if record.get('closed')]
    if not roots:
        return steps
    blocked = dependents(ctrl.jobs, roots)
    unavailable = {s['id'] for s in table['states'] if s.get('small_job') in blocked or s.get('sp_job') in blocked}
    return [dict(s, closed=True) if s['missing_states'] and unavailable.issuperset(s['missing_states']) else s
            for s in steps]


# What the checks found. A reviewer may still have objected to one of these structures, so this is not called connected.
PATH_CHECKED = 'The transition state, both directions of its reaction path and both end minima passed their checks.'


def unresolved_reason(step, states):
    if step.get('path_connected'):
        sentences = ['barrier unresolved. ' + PATH_CHECKED]
        reasons = step['missing_energy_reasons']
        for key in step['missing_states']:
            cause = f" ({reasons[key]})" if key in reasons else ''
            sentences.append(f"{expression_name(states, key)} lacks a qualified energy{cause}.")
        return ' '.join(sentences)
    missing = ', '.join(expression_name(states, key) for key in step['missing_states'])
    yet = '' if step.get('closed') else ' yet'
    return 'barrier unresolved.' + (f" No qualified energy{yet} for: {missing}." if missing else '')


def step_line(step, states):
    a, b = (expression_name(states, step[k]) for k in ('reactant','product'))
    ref = step['energy_reference']
    if step['status'] == 'unresolved':
        ref = dict(ref, irc_barrier_kcal=None)
    label = f"{step['id']} ({a} → {b})"
    if step['status'] == 'verified' and ref['reactant']['irc_end'] and ref['product']['irc_end']:
        label = step['id']
    text = _comparison_text(states, ref, step['barrier'], expression_name(states,step['ts']) if step['ts'] else None)
    if step['status'] != 'verified':
        text = unresolved_reason(step,states) + ' ' + text
    return f"- {label} — {text.rstrip()}"


def pairing_lines(table, states):
    for row in table.get('ion_pairing',[]):
        prefix = f"Ion pairing {row['name']}: "
        if row['status']!='verified':
            names = [expression_name(states,k) for k in row['missing_states']]
            who = ', '.join(names[:-1])+' and '+names[-1] if len(names)>1 else names[0]
            yield prefix+f"no value is given, because {who} {'are' if len(names)>1 else 'is'} not verified."
            continue
        gap = row['delta_g']
        sign = -1 if gap<=0 else 1
        yield (prefix+f"{row['associated_name']} lies {abs(gap):.2f} kcal/mol {'below' if sign<0 else 'above'} "
               f"{row['separated_name']} in free energy (quasi-harmonic {sign*row['delta_gq']:.2f}). "
               "This is a gas-phase number. Without a solvent the free ions are far less stable than they are in solution, "
               "so an energy measured from the separated ions is not a barrier and says nothing about the reaction in solution. "
               "The barriers in this report are measured from the associated ion pair or from a complex that contains it. The From column of the differences table gives the reference of each.")


def competition_lines(table, states):
    temperature = table['conventions']['temperature_k']
    def ratio(gap):
        value = (Decimal(str(gap)) / Decimal(str(R_KCAL * temperature))).exp()
        return format(value, '.1f' if value < Decimal('9.95') else '.0f')
    for c in table.get('competitions', []):
        placement = c.get('kind')=='placement'
        prefix = f"{'Counterion placement' if placement else 'Competition'} {c['name']}: "
        missing = c['unresolved']
        if missing:
            connected = {s['id'] for s in table['steps'] if s.get('path_connected')}
            if any(b['step'] in connected for b in c['branches'] if b['label'] in missing):
                reasons = []
                for branch in c['branches']:
                    if branch['label'] not in missing:
                        continue
                    step = next(s for s in table['steps'] if s['id'] == branch['step'])
                    if branch['step'] in connected:
                        reasons.append(f"{branch['label']} — {unresolved_reason(step, states)}")
                    else:
                        reasons.append(f"{branch['label']} is not connected.")
                yield prefix + "no difference is given. " + ' '.join(reasons)
                continue
            names = ', '.join(missing[:-1]) + ' and ' + missing[-1] if len(missing) > 1 else missing[0]
            text = prefix + f"no difference is given, because {names} {'are' if len(missing) > 1 else 'is'} not connected."
            yield text + (" The lead's note under that step says how its search ended." if placement else '')
            continue
        a = c['lowest']
        for branch in c['branches']:
            b, gap = branch['label'], branch['difference']
            if b == a:
                continue
            text = (prefix + f"the {a} transition state lies {gap:.2f} kcal/mol below the {b} transition state "
                    f"(difference of the two barriers from {expression_name(states,c['reference'])}, quasi-harmonic "
                    f"{branch['difference_qh']:.2f}).")
            if placement:
                text += ' Both placements lead to the same products, so the lower one is the barrier of this reaction at this level.'
                if gap < 1.0:
                    text += ' The two placements are too close to call at this level.'
                yield text
                continue
            text += (f" If both additions were irreversible and this difference were exact, "
                    f"the {a} product would form about {ratio(gap)} times as fast as the {b} product at {temperature} K. "
                    f"A change of 0.5 kcal/mol in the difference changes that ratio by a factor of about {ratio(.5)}.")
            if table['protocol'].get('status') != 'vetted':
                text += ' This level of theory has not been validated for differences this small.'
            if gap < 1.0:
                text += ' A difference this small is too close to call at this level.'
            yield text


def imaginary_note(state, side=None):
    if state.get('recovery_grid'):
        return f"{state['name']} — {state['recovery_grid']} after the soft imaginary mode survived a displacement."
    values = '; then '.join(', '.join(f'{abs(v):.1f}i' for v in group) for group in state['followed_imaginary_cm1'])
    subject = f'The {side} end of the reaction path' if side else state['name']
    minimum = f"The minimum reported as {state['name']}" if side else 'The reported minimum'
    return (f'{subject} first optimised to a saddle point for another motion ({values} cm⁻¹). '
            f'{minimum} was reached by moving the atoms along that mode and optimising again.')


def imaginary_notes(steps, states):
    ends, step_notes = set(), {}
    for step in steps:
        notes = []
        for side in ('reactant','product'):
            for key in step['energy_reference'][side].get('followed_imaginary_ends', []):
                notes.append(imaginary_note(states[key], side))
                ends.add(key)
        step_notes[step['id']] = notes
    other = [imaginary_note(s) for k,s in states.items() if k not in ends
             and (s.get('followed_imaginary_cm1') or s.get('recovery_grid'))]
    return step_notes, other


def _cell(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def lead_decisions(db):
    decisions = [dict(row) for row in db.execute("SELECT * FROM decisions WHERE actor='lead' ORDER BY rowid")]
    for decision in decisions:
        if decision['question'] == CHECKPOINT_CLOSE:
            decision['checkpoint_note'] = checkpoint_note(db, decision)
            decision['checkpoint_answer'] = checkpoint_answer(db, decision)
    return decisions


def step_history(lines, step, ladder, unresolved, decisions, displayed, *, states=None):
    labels = {'Assess unresolved step': 'Lead assessment', 'Lead note on resolved step': 'Lead note'}
    if ladder:
        lines.extend(['','| Rung | Attempts used of allowed | Core-hours used of allowed | Outcome | Reason |',
                      '|---|---:|---:|---|---|'])
        for n,r in enumerate(ladder,1):
            reason = _cell(r['reason'])
            used = hours(r['spent'] + r['reserved'])
            lines.append(f"| {n}. {_cell(r['name'])} | {r['attempts']} of {r['attempt_limit']} | {used} of "
                         f"{hours(r['core_seconds'])} | {r['state']} | {reason} |")
    else:
        lines.extend(['','Search allowances were not tracked for this step.'])
    if unresolved and not step.get('path_connected'):
        if states is None:
            lines.extend(['', 'This step is unresolved. No barrier is reported.'])
        elif step.get('ts_passed'):
            paragraph = 'The transition state is verified.'
            missing = [f'“{expression_name(states, key)}”' for key in step['missing_states']]
            if missing:
                paragraph += ' The state table lacks a qualified energy for ' + ' and '.join(missing) + '.'
            lines.extend(['', paragraph + ' No barrier is reported because the step is not connected.'])
        else:
            lines.extend(['','No transition state was established for this step, so no barrier is reported.'])
    if unresolved:
        assessments = [d for d in decisions if d['scope']==step['id'] and d['question']=='Assess closed step']
        if assessments:
            d = assessments[-1]
            first, _, body = d['reason'].partition('\n')
            finding = 'looks worthwhile' if first == 'LEAN: CONTINUE' else 'does not look worthwhile'
            lines.extend([f"The lead agent's assessment: further search {finding}.",
                          '',body, f'<a id="decision-{d["id"]}"></a>'])
            displayed.add(d['id'])
        else:
            lines.append('No assessment has been recorded yet.')
    for decision in decisions:
        if decision['question'] == CHECKPOINT_CLOSE:
            detail, = json.loads(decision['evidence'])
            if step['id'] in detail['steps']:
                lines.extend(['', decision['checkpoint_note'], '', *decision['checkpoint_answer']])
        if decision['scope'] == step['id'] and decision['question'] in labels:
            label = labels[decision['question']]
            if label == 'Lead assessment' and (step['status']=='verified' or unresolved):
                label = ('Lead note (recorded while the search was still going)' if unresolved else
                         'Lead note (recorded before the step was connected)')
            lines.extend(['', '  ' + label, *decision_block(decision)])
            displayed.add(decision['id'])


def spin_summary(states):
    radicals = [s for s in states if s.get('multiplicity',1)>1]
    for multiplicity in sorted({s['multiplicity'] for s in radicals}):
        group = [s for s in radicals if s['multiplicity']==multiplicity]
        measured = [s for s in group if s.get('s2_before') is not None]
        passed = sum(s['stability']['status']=='PASS' for s in group)
        if measured:
            values = [s['s2_before'] for s in measured]
            yield (f"Open-shell states: the expectation value of S² before annihilation lies between {min(values):.3f} "
                   f"and {max(values):.3f} (expected {measured[0]['s2_expected']:.3f}, limit {measured[0]['s2_limit']:.3f}); "
                   f"the wavefunction stability test at the geometry level passed for {passed} of {len(group)} states.")
        else:
            yield f"Open-shell states: no spin expectation value is available. The wavefunction stability test at the geometry level passed for {passed} of {len(group)} states."
    located = [s['spin_location'] for s in radicals if 'spin_location' in s]
    if located:
        yield f"The unpaired electron sits on the planned atom in {sum(r['passed'] for r in located)} of {len(located)} minima."


def write_pathway(ctrl, db, history, entries, flags=()):
    table = project_table(ctrl, db)
    decisions = lead_decisions(db)
    table.update(verdict_history=entries, lead_decisions=decisions)
    decisions = _group_handoffs(decisions)
    conventions, budget = table['conventions'], table['budget']
    states = {s['id']:s for s in table['states']}
    step_notes, other_notes = imaginary_notes(table['steps'], states)
    def name(expr):
        return expression_name(states, expr)
    def fmt(x, decimals=2):
        return '' if x is None else f'{x:.{decimals}f}'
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
    atoms = any(s.get('frequency_kind')=='atom' for s in states.values())
    spin_column = any(s.get('multiplicity',1)>1 for s in table['states'])
    if spin_column:
        lines[-2] += ' S² |'
        lines[-1] += '---:|'
    for s in table['states']:
        lines.append('| ' + ' | '.join([_cell(name(s['id'])),_cell(s['origin']),s['status']+
                                        (' (one atom, computed thermal terms)' if s.get('frequency_kind')=='atom' else ''),
                                        *[fmt(s[k], 9) for k in ('e','h','g','gq')],
                                        *[fmt(s['delta_'+k]) for k in ('e','h','g','gq')]]) + ' |')
        if spin_column:
            lines[-1] += ' '+fmt(s.get('s2_before'),3)+' |'
    for sentence in spin_summary(table['states']):
        lines.extend(['',sentence])
    zero = conventions['reference_zero']
    if states[zero]['status'] == 'unresolved':
        lines += ['', f"The relative columns are blank because the reference zero ({name(zero)}) is unresolved."]
    for s in table['states']:
        if s.get('fill_from'):
            lines += ['', f"{s['name']} — {_cell(s['fill_from'])}"]
        lines.extend(f"\n{s['name']} — {note}" for note in s.get('notes', []))
        for warning in s['warnings']:
            lines += ['', f"{s['name']} — {warning['code']}. Printed {warning['printed']}, expected {warning['expected']}, "
                          f"RT ln(expected/printed) {fmt(warning['rt_log_ratio_kcal'])} kcal/mol."]
    for note in other_notes:
        lines += ['', note]
    lines += ['', '## Differences and elementary barriers', '',
              '| Difference | From | To | ΔE | ΔH | ΔG harmonic | ΔG quasi-harmonic | Status |',
              '|---|---|---|---:|---:|---:|---:|---|']
    for row in table['differences']:
        lines.append('| ' + ' | '.join([_cell(row['name'])+(' ('+row['note']+')' if row.get('note') else ''),_cell(name(row['from'])),_cell(name(row['to'])),
                                       *[fmt(row['delta_'+k]) for k in ('e','h','g','gq')],row['status']]) + ' |')
    if any(row['status'] == 'unresolved' for row in table['differences']):
        lines.extend(['',UNRESOLVED_DIFFERENCES])
    lines.append('')
    for line in pairing_lines(table,states):
        lines.extend([line,''])
    displayed = {e['lead_decision']['id'] for e in entries if 'lead_decision' in e}
    ladders, asked = allowances(ctrl,db), questions(ctrl,db)
    _, unresolved = closures(ctrl, db, ladders, asked)
    for step in report_steps(ctrl, db, table):
        lines.extend([step_line(step,states), *step_notes[step['id']]])
        step_history(lines,step,ladders.get(step['id'],[]),step['id'] in unresolved,decisions,displayed,states=states)
    for line in competition_lines(table, states):
        lines.extend(['', line])
    lines += ['', '## Ordered paths', '']
    for path in table['paths']:
        span = path['highest_span']
        if span:
            ref = span['energy_reference']
            text = _comparison_text(states, ref, span['kcal'], name(span['ts']), span=True)
            if len(path['steps']) > 1:
                text = ' → '.join(map(name, path['states'])) + '. ' + text
            lines.append(f"- {path['id']} — {text}")
        else:
            lines.append(f"- {path['id']} — {' → '.join(map(name, path['states']))}. Highest forward span — incomplete.")
    for row in table['effective']:
        lines.append(f"- {row['name']} — Boltzmann effective barrier {fmt(row['delta_g'])} kcal/mol "
                     f"({', '.join(map(name, row['ts_used']))} over {', '.join(map(name, row['reactants_used']))}).")
    lines += ['', '## Conventions', '', f"Temperature {conventions['temperature_k']} K and gas pressure "
              f"{conventions['pressure_atm']} atm. Reference zero {name(zero)}.",
              'Absolute energies are in hartree. Differences and barriers are in kcal/mol.',
              ('Each molecule uses the corrections of its own frequency job. Single atoms use ideal-gas translational corrections.'
               if atoms else
               'Each large-basis single point uses the enthalpy and Gibbs corrections of its own frequency job.'),
              'Harmonic free energies are accompanied by the real-mode quasi-harmonic entropy interpolation at the stated reference frequency.',
              f"Reference frequency {conventions['reference_frequency_cm1']} cm⁻¹. "
              f"Average rotor inertia {conventions['average_moment_kg_m2']:g} kg m².",
              f"Conformer treatment — {conventions['conformer']}. " + ('Molecules use the printed symmetry number. Single atoms use 1.'
              if atoms else 'Symmetry numbers are used as printed.'), '']
    lines.extend(f"- {s['name']}: {s['symmetry_number']:g}" for s in table['states'] if s.get('symmetry_number'))
    lines.append('')
    c = conventions['concentration_mol_l']
    lines.append(conventions.get('standard_state') or (f'Concentration standard state {c} mol/L. Each separated species contributes RT ln(C°RT/p°).'
                 if c is not None else 'Gas-phase pressure standard state.'))
    if any('|' in expr for expr in states) or any('|' in d[k] for d in table['differences'] for k in ('from', 'to')):
        lines.append('A state written “lowest of N” is the alternative with the lowest harmonic free energy among N qualified alternatives, and it stays unresolved until all N are qualified.')
    lines += ['', f"Core-hours used {budget['spent']/3600:.3f} of {budget['cap']/3600:g}.", '', *history]
    for d in decisions:
        if d['id'] not in displayed and 'events' not in d:
            lines.extend(['', f"- {d['question']} — {d['scope']}", *decision_block(d)])
    lines.extend(reviewer_checkpoints(db))
    lines.extend(['', '## Lead decision history', ''])
    for d in decisions:
        when = d['recorded_at'] + ' UTC' if d['recorded_at'] else 'time unrecorded'
        if 'events' in d:
            events = ', '.join(map(str, sorted(d['events'])))
            lines.extend([f"- {when} — {d['actor']}, {d['question']} (events {events}).", *decision_block(d)])
            continue
        if d['question'] == CHECKPOINT_CLOSE:
            lines.append(f"- {when} — {d['checkpoint_note']} [Lead’s reason](#decision-{d['id']})")
            continue
        first = re.split(r'(?<=[.!?])\s+|\n\s*\n', d['reason'], maxsplit=1)[0]
        lines.append(f"- {when} — {d['actor']}, {d['decision']} ({d['scope']}). "
                     f"{' '.join(first.split())} [Full reason](#decision-{d['id']})")
    from .extras import build, publish_extras
    extras = build(ctrl,db,table,flags,entries)
    publish_table(ctrl, db, table)
    dest = ctrl.root/'results/report.md'
    question_section(lines,asked)
    publish(dest, ('\n'.join(lines)+'\n').encode())
    ctrl.ledger.artifact(db, dest, 'publication', archive=True)
    bind_report(ctrl,table)
    return {'report':'results/report.md', 'table':'results/energy-table.json', **publish_extras(ctrl,db,extras)}
