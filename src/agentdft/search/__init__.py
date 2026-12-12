"""Search allowances belong to the rungs of the immutable approved plan."""
import json

from ..graph import REPLACED, dependents


def allowances(ctrl, db):
    unfinished = {}
    for key, job in ctrl.jobs.items():
        if 'rung' in job:
            unfinished.setdefault((job['step'],job['rung']),set()).add(key)
    tracked = {step for step,n in unfinished}
    ladders = {s['id']: [dict(r, attempts=0, spent=0, reserved=0, state='open', reason='') for r in s['rungs']]
               for s in ctrl.plan['steps'] if s['id'] in tracked}
    if not ladders:
        return ladders
    for row in db.execute("SELECT scope,evidence,reason FROM decisions WHERE question='Leave search rung' ORDER BY rowid"):
        number, because = json.loads(row['evidence'])
        ladders[row['scope']][number-1].update(state='left', because=because, reason=row['reason'])
    for a in db.execute("""SELECT a.task,a.spent,a.reserved,v.disposition FROM attempts a
                           LEFT JOIN verdict_refs v ON v.attempt=a.id"""):
        job = ctrl.jobs[a['task']]
        if 'rung' in job:
            ladder, n = ladders[job['step']], job['rung']
            rung = ladder[n-1]
            rung['attempts'] += 1
            rung['spent'] += a['spent'] or 0
            rung['reserved'] += a['reserved']
            if a['disposition'] != 'PASS':
                continue
            unfinished[job['step'],n].discard(a['task'])
            if job['kind'] == 'ts':
                rung['state'] = 'succeeded'
                for later in ladder[n:]:
                    later['state'] = 'not needed'
    for (step,n), jobs in unfinished.items():
        rung = ladders[step][n-1]
        if rung['state'] == 'open' and not jobs:
            rung['state'] = 'completed'
    return ladders


def fits(rung, cost):
    return (rung['attempts'] < rung['attempt_limit'] and
            rung['spent'] + rung['reserved'] + cost <= rung['core_seconds'])


def constraint(job, ladders, cost):
    ladder, n = ladders[job['step']], job['rung']
    rung = ladder[n-1]
    if rung['state'] != 'open':
        return 'skipped' if rung['state'] == 'not needed' else 'closed'
    if n > 1 and ladder[n-2]['state'] == 'open':
        return f'waiting for rung {n-1}'
    if not fits(rung, cost):
        return 'rung allowance used'


CHECKPOINT_CLOSE = 'Close job checkpoint'


def closures(ctrl, db, ladders, questions, *, describe_rungs=False):
    closed, unresolved = {}, set()
    for q in questions:
        if q.get('closed'):
            closed.update(dict.fromkeys(q['jobs'], f"closed by the user's answer to question {q['id']}"))
            unresolved.update(q['steps'])
    for step, ladder in ladders.items():
        if ladder[-1]['state'] == 'left':
            roots = [k for k,j in ctrl.jobs.items() if j.get('step') == step and j['kind'] in ('ts','irc')]
            reason = (f'the lead left the last search rung of {step}' if describe_rungs else ladder[-1]['reason'])
            closed.update(dict.fromkeys(dependents(ctrl.jobs, roots), reason))
            unresolved.add(step)
    for row in db.execute("""SELECT evidence,successor_condition FROM decisions
                             WHERE actor='lead' AND question=? AND decision='close' ORDER BY rowid""", (CHECKPOINT_CLOSE,)):
        detail, = json.loads(row['evidence'])
        closed.update(dict.fromkeys(detail['jobs'], row['successor_condition']))
        unresolved.update(detail['steps'])
    return closed, unresolved


def advance(ctrl, step, number, because, reason):
    from ..controller.questions import questions
    if because not in ('exhausted','not-applicable','no-reason-to-continue') or not reason.strip():
        raise ValueError('a reason for leaving the search rung is required')
    with ctrl.ledger.transaction() as db:
        ladders = allowances(ctrl, db)
        ladder = ladders.get(step, [])
        if not 1 <= number <= len(ladder) or any(r['state'] not in ('left','completed') for r in ladder[:number-1]):
            raise ValueError('only the current planned rung can be left')
        rung = ladder[number-1]
        closed, unresolved = closures(ctrl, db, ladders, questions(ctrl, db))
        if rung['state'] != 'open' or step in unresolved:
            raise ValueError('this search rung is no longer open')
        records = ctrl._records(db)
        states = ctrl._job_states(db, records)
        for key, job in ctrl.jobs.items():
            if (job.get('step'),job.get('rung')) != (step,number):
                continue
            record = records.get(key,{})
            if states[key].startswith('waiting for your answer'):
                raise ValueError(states[key])
            if record.get('count') and ('disposition' not in record or not record.get('settled')):
                raise ValueError('wait for the running search attempt to settle and be checked')
            if (because == 'exhausted' and key not in closed and states[key] not in ('passed','closed','skipped',REPLACED)
                    and record.get('count',0) < job.get('max_attempts',3) and fits(rung, ctrl.cost(key,records))):
                raise ValueError('allowance remains for another attempt of ' + key)
        ctrl.ledger.decision(db, 'lead', 'Leave search rung', [number,because], 'close', reason.strip(), step,
                             'continue on the next planned rung or assess the unresolved step')
    return dict(step=step, rung=number, state='left', because=because, reason=reason.strip())
