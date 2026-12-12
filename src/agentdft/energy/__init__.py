"""Assemble the pilot state from its own qualified minimum and single point."""
import json

from ..io import digest
from .pathway import project_table


def assemble(controller, db, current=None):
    ledger = controller.ledger
    rows = db.execute("""SELECT a.*,v.disposition,f.path FROM attempts a JOIN verdict_refs v ON a.id=v.attempt
                      JOIN artifacts f ON f.id=v.artifact WHERE v.disposition='PASS' ORDER BY a.rowid""").fetchall()
    by_task = {r['task']: r for r in rows}
    if set(by_task) != {'minimum', 'single_point'}:
        raise ValueError('two qualified attempts required for the single-state report')
    minimum, sp = by_task['minimum'], by_task['single_point']
    samples, evidence = {}, {}
    for r in rows:
        raw = ledger.verified(db, controller.root / r['path'])
        log = 'runs/' + r['id'] + '/output.log'
        output = ledger.verified(db, controller.root / log)
        samples[r['task']] = json.loads(raw)['measurements']
        decision = db.execute("SELECT id FROM decisions WHERE scope=? AND actor='gate'", (r['id'],)).fetchone()[0]
        evidence[r['task']] = dict(attempt=r['id'], output=log, output_sha256=digest(output), gate=r['path'],
                                   verdict_sha256=digest(raw), decision=decision)
    if sp['parent'] != minimum['id'] or sp['parent_hash'] != evidence['minimum']['verdict_sha256']:
        raise ValueError('single point has different parent evidence')
    plan = controller.plan
    state = plan['states'][0]
    thermal = samples['minimum']['thermochemistry']
    if current is None:
        current = project_table(controller, db)
    composite, = current['states']
    hc, gc = thermal['enthalpy_correction'], thermal['gibbs_correction']
    conventions = dict(controller.protocol['thermochemistry'], temperature_k=plan['temperature_k'],
                       low_frequency='harmonic with a separate quasi-harmonic sensitivity', standard_state='ideal gas, 1 atm', pressure_atm=plan['pressure_atm'], symmetry_number=thermal['symmetry_number'],
                       concentration_correction='none', electronic_state='neutral closed-shell singlet',
                       reference_zero=state['id'], ensemble='single conformer, weight 1', units='hartree')
    row = dict(id=state['id'], name=plan['species'][0]['name'], origin=plan['species'][0]['origin'],
               status='verified', terms=state['terms'], conformer=state['conformer_id'],
               **{k:composite[k] for k in ('e','h','g','gq','delta_gq','qshift','warnings')},
               h_correction=hc, g_correction=gc, delta_e=0.0, delta_h=0.0, delta_g=0.0, evidence=evidence)
    for key in ('followed_imaginary_cm1', 'recovery_grid', 'notes', 'geometry_symmetry_number'):
        if key in composite:
            row[key] = composite[key]
    return dict(schema=1, review=current['review'], reviewed_at=current.get('reviewed_at'),
                mode=controller.site['login_mode'], question=plan['question'],
                protocol=controller.protocol, conventions=conventions, states=[row], paths=[], steps=[],
                budget=ledger.budget(db), **{k:current[k] for k in ('level', 'duplicates') if k in current})
