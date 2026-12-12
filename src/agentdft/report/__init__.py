"""Publish the qualified ethylene state with its evidence and cost."""
from contextlib import nullcontext
from ..energy import assemble
from ..energy.diagram import review_digest
from ..energy.pathway import project_table, review_line
from ..gates import gaussian_diagnostics
from ..io import digest, encoded, publish
from ..controller.questions import questions, when


def question_section(lines, asked, lead=None):
    if not asked:
        return
    start = next((i for i,line in enumerate(lines) if line.startswith('## ')),len(lines))
    section = ['## Questions that stopped part of the work', '']
    for q in asked:
        finding = (lead.block(dict(id=q['opening'], reason=q['found'])) if lead and q['kind']=='chemistry'
                   else [q['found']])
        section.extend([f"Question {q['id']} ({q['kind']}) — asked {when(q['asked'])}", '', *finding, ''])
        section.extend(f'- {name} — {cost}' for name,cost in q['choices'])
        section.extend(['',f"Answered by {q['actor']} on {when(q['answered'])}: {q['answer']}" if q['state']=='answered'
                        else 'not answered yet','Affected jobs: ' + ', '.join(q['jobs'])])
        if q['steps']:
            section.append('Affected steps: ' + ', '.join(q['steps']))
        section.append('')
    lines[start:start] = section
    if any(q['state']=='open' for q in asked):
        lines[2:2] = ['Part of this work is waiting for your answer: see "Questions that stopped part of the work".','']


def decision_block(decision):
    return [f'  <a id="decision-{decision["id"]}"></a>', '',
            *['  > ' + line if line else '  >' for line in decision['reason'].splitlines()], '']


def _reading_error(checked):
    checks = checked.get('checks', [])
    if not any(c['check'] == 'completed steps' and c['ok'] for c in checks):
        return False
    # A measured disagreement also returns inconsistent_log. Only a missing value
    # establishes a reading error without needing the lead's diagnosis in the reason.
    for c in checks:
        if not c['ok'] and (c['value'] is None or isinstance(c['value'], dict) and
                            'difference' in c['value'] and c['value']['difference'] is None):
            return True
    return any(not c['ok'] and c['check'] in ('complete geometry records', 'optimization table recorded')
               for c in checks)


def verdict_history(controller, db, lead_history=None):
    lines = ['## Verdicts and lead decisions', '']
    from ..controller.displacement import selections
    replaced = {a[-1]['attempt'] for s in selections(db) for a in s['directions'].values()}
    entries = []
    for attempt in db.execute("""SELECT a.id,a.task,a.state,t.kind,f.path FROM attempts a JOIN tasks t ON t.id=a.task
                                 JOIN verdict_refs v ON a.id=v.attempt JOIN artifacts f ON v.artifact=f.id
                                 ORDER BY a.rowid"""):
        ident = attempt['id']
        pilot = controller.pilot_result(db, ident)
        gates = [attempt['kind']]
        if pilot:
            gates.append('comparison')
        for gate in gates:
            checked, fingerprint = controller._verdict(db, ident, gate)
            path = (f'gates/{ident}-comparison.json' if gate == 'comparison' else attempt['path'])
            status = pilot['comparison_status'] if gate == 'comparison' else checked['disposition']
            entry = dict(attempt=ident, job=attempt['task'], verdict=gate, disposition=checked['disposition'], status=status,
                         path=path, sha256=fingerprint, reasons=checked['reasons'])
            lines.append(f"- [{attempt['task']}, {gate.replace('_', ' ')}](../{path}): **{status}** — `{ident}`")
            if ident in replaced:
                entry['settlement'] = 'replaced by displacement'
                lines.append('  Reaction path calculation replaced by displacement.')
            lead = controller._lead(db, ident, gate)
            if checked['reasons']:
                reasons = ', '.join(checked['reasons'])
                summary = f'ended normally; its check could not read the output ({reasons}); closed by the lead'
                if (lead and lead['decision'] == 'close' and status == 'ERROR' and attempt['state'] == 'COMPLETED'
                        and set(checked['reasons']) <= {'inconsistent_log', 'invalid_evidence',
                                                        'incomplete_optimization_table', 'stability_not_reported'}
                        and summary not in lead['reason'] and _reading_error(checked)):
                    lines.append(f'  The job {summary}.')
                else:
                    lines.append('  ' + reasons)
            for error in gaussian_diagnostics(checked):
                lines.append('  ' + error['text'].strip())
                if limit := error.get('step_limit'):
                    requested = f" (the route asked for {limit['requested']})" if 'requested' in limit else ''
                    lines.append(f"  Stopped at Gaussian's limit of {limit['applied']} steps{requested}.")
            if lead:
                entry['lead_decision'] = dict(lead)
                block = lead_history.block(lead) if lead_history else decision_block(lead)
                lines.extend(['', f"  Lead decision `{lead['decision']}`", *block])
            entries.append(entry)
        if pilot:
            lines.append('  Site pilot acceptance — ' + ('accepted' if pilot['pilot_accepted'] else 'withheld'))
    return lines, entries


def bind_report(controller, table):
    path = controller.root/'results/report.md'
    receipt = dict(table=review_digest(table),review=table['review'],report=digest(path.read_bytes()))
    publish(controller.root/'watch/report.json',encoded(receipt))


def write(controller, flags=(), *, db=None):
    from .extras import build, publish_extras, requested
    flags = requested(controller,flags)
    with (controller.ledger.transaction() if db is None else nullcontext(db)) as db:
        from .pathway import LeadHistory, imaginary_note, level_lines, reviewer_checkpoints
        lead = LeadHistory(db) if 'energy' in controller.plan or (controller.plan['steps'] and not flags) else None
        history, entries = verdict_history(controller, db, lead)
        if 'energy' in controller.plan:
            from .pathway import write_pathway
            return write_pathway(controller, db, history, entries, lead, flags)
        asked = questions(controller,db)
        if controller.plan['steps'] and not flags:
            from .pathway import step_history
            from ..search import allowances, closures
            ladders = allowances(controller,db)
            _, unresolved = closures(controller, db, ladders, asked)
            lines = ['# Pathway report','',controller.plan['question'],'','This plan supplies no energy table.','']
            for step in controller.plan['steps']:
                key = step['id']
                lines.append('## Step ' + key)
                step_history(lines,dict(step,status='unresolved'),ladders.get(key,[]),key in unresolved,lead)
                lines.append('')
            lines.extend(history)
            question_section(lines, asked, lead)
            lines.extend([*reviewer_checkpoints(db, lead.objections), *lead.history(entries), ''])
            path = controller.root/'results/report.md'
            publish(path,'\n'.join(lines).encode())
            controller.ledger.artifact(db,path,'publication',archive=True)
            return {'report':'results/report.md'}
        pilot = controller.plan.get('pilot')=='ethylene'
        current = project_table(controller,db) if flags or pilot else None
        from ..verify.publication import report_sections
        check_warnings, check_lines = report_sections(controller, db, current) if current else ([], [])
        if not entries and not flags and not asked and not check_lines and not (current and current['review'].startswith('energy table reviewed')):
            raise ValueError('no recorded verdicts to report')
        extras = build(controller,db,current,flags,entries) if flags else {}
        qualified = {e['verdict'] for e in entries if e['disposition'] == 'PASS'}
        if not {'minimum', 'single_point'} <= qualified:
            path = controller.root / 'results/report.md'
            lines = ['# Ethylene pilot report', '', 'Energy assembly awaits both qualified tasks.', '']
            if pilot:
                lines.extend(['**Review status** — ' + review_line(current) + '.', ''])
            lines.extend([*check_warnings, *check_lines, *history, *reviewer_checkpoints(db), ''])
            question_section(lines,asked)
            publish(path, '\n'.join(lines).encode())
            controller.ledger.artifact(db, path, 'publication', archive=True)
            if current:
                bind_report(controller,current)
            return {'report': 'results/report.md', **publish_extras(controller,db,extras)}
        if current and current.get('level', {}).get('result') == 'DIFFERENT':
            from .pathway import write_pathway
            return write_pathway(controller, db, history, entries, LeadHistory(db), flags)
        table = assemble(controller, db, current)
        table['verdict_history'] = entries
        row = table['states'][0]
        c, b, p = table['conventions'], table['budget'], table['protocol']
        report = [
            '# Ethylene simulation report', '', table['question'], '',
            'The ethylene minimum passed the scientific gate. The single-point energy is synthetic. '
            'These results demonstrate the workflow and have no predictive interpretation.', '',
            '**Review status** — ' + review_line(table) + '.', '',
            '## Qualified state', '',
            '| State | Origin | Status | E (Eh) | H (Eh) | G (Eh) | ΔG (Eh) |',
            '|---|---|---|---:|---:|---:|---:|',
            f"| {row['name']} | {row['origin']} | {row['status']} | {row['e']:.9f} | {row['h']:.9f} "
            f"| {row['g']:.9f} | {row['delta_g']:.9f} |", '',
            *([imaginary_note(row), ''] if row.get('followed_imaginary_cm1') or row.get('recovery_grid') else []),
            *row.get('notes', []),
            *(f"{w['code']}. Printed {w['printed']}, expected {w['expected']}, "
              f"RT ln(expected/printed) {w['rt_log_ratio_kcal']:.2f} kcal/mol." for w in row['warnings']),
            *check_warnings,
            f"The reference is {row['id']}, one ethylene molecule in conformer {row['conformer']}. "
            'The plan contains no reaction step or barrier.', '',
            f"M06-2X/{p['single_point']['basis']} single point on the M06-2X/{p['opt_freq']['basis']} minimum. "
            f"Gas phase, {p['grid']} grid, {p['dispersion']}.", '',
            f"Own-state thermal corrections in hartree are {row['h_correction']} for H and {row['g_correction']} for G.", '',
            f"Harmonic G {row['g']:.9f} Eh and quasi-harmonic G {row['gq']:.9f} Eh.", '',
            *check_lines, '## Conventions', '', *[f"- {line}" for line in level_lines(table)],
            *[f"- {k.replace('_', ' ')} — {v}" for k, v in c.items()], '',
            '## Evidence and cost', '',
            *[f"- {kind.replace('_', ' ')} — [Gaussian evidence](../{ref['output']}) and [gate](../{ref['gate']})."
              for kind, ref in row['evidence'].items()], '',
            f"Allocated core-seconds used {b['spent']}, reserved {b['reserved']}, cap {b['cap']}.",
            'Archived raw bytes are in ../archive/ by SHA-256. The ledger maps each file to its digest.', '',
            'Protocol limitations include ' + ', '.join(p['limitations']) + '.', '',
            '[Energy table and decision references](energy-table.json)', '',
        ]
        if controller.live:
            report[0] = '# Ethylene live pilot report'
            report[4] = ('The minimum passed the scientific gate. The single-point electronic energy, '
                         f"{row['e']:.9f} Eh, is a first observation without a reference comparison.")
        if not controller.plan['outputs']['archive_raw']:
            report[report.index('Archived raw bytes are in ../archive/ by SHA-256. The ledger maps each file to its digest.')] = (
                'Working logs and remote inventory fingerprints are in the attempt folders. Raw archiving was off.')
        report.extend([*history, *reviewer_checkpoints(db), ''])
        question_section(report,asked)
        for name, data in [('energy-table.json', encoded(table)), ('report.md', '\n'.join(report).encode())]:
            path = controller.root / 'results' / name
            publish(path, data)
            controller.ledger.artifact(db, path, 'publication', archive=True)
        if current:
            bind_report(controller,current)
        return {'report': 'results/report.md', 'table': 'results/energy-table.json', **publish_extras(controller,db,extras)}


def project_diagram(controller, output, *, db=None, table=None):
    from ..energy.diagram import render
    from .extras import build, publish_extras, requested
    with (controller.ledger.transaction() if db is None else nullcontext(db)) as db:
        table = table or project_table(controller,db)
        flags = requested(controller)
        entries = verdict_history(controller,db)[1] if flags else []
        extras = build(controller,db,table,flags,entries)
        output = output or controller.root/'results/energy-diagram'
        result = render(table,output,from_project=True)
        for kind in ('svg','png'):
            if kind in result:
                path = output.with_suffix('.'+kind).resolve()
                if path.is_relative_to(controller.root):
                    controller.ledger.artifact(db,path,'publication',archive=True)
        result.update(publish_extras(controller,db,extras))
        return result
