"""User questions and their answers, recorded as decisions beside the original approval."""
import json
import re

from ..graph import GATES, dependents
from ..io import digest
from ..ledger import unattended

CLOSE = 'close this branch; the steps that depend on it are reported as unresolved'
RESTORE = 'restore cluster access'
WAIT_SETTLEMENT = 'waiting for running calculations to settle'
CHOICE_GUIDANCE = 'Each choice must be something the lead can carry out after the answer.'


def hours(seconds):
    return f'{seconds/3600:.6f}'.rstrip('0').rstrip('.')


def when(stamp):
    return stamp+' UTC' if stamp else 'time unrecorded'


def branch(ctrl, db, roots):
    jobs = dependents(ctrl.jobs, roots)
    steps = {j['step'] for k,j in ctrl.jobs.items() if k in jobs and 'step' in j}
    for key in jobs:
        job = ctrl.jobs[key]
        geometry = ctrl.jobs[job['parent']] if job['kind']=='sp' and job.get('parent') else job
        if geometry['input']['type']=='irc_end':
            irc = ctrl.jobs[geometry['parent']]
            step = irc.get('step') or ctrl.jobs[irc['parent']].get('step')
            if step:
                steps.add(step)
    if 'energy' in ctrl.plan:
        from ..energy.pathway import csv_rows, terms
        path = ctrl.root/'plan'/ctrl.plan['energy']['states_file']
        states = {r['state'] for r in csv_rows(ctrl.ledger.verified(db,path))
                  if jobs.intersection((r.get('small_job'),r.get('sp_job')))}
        steps.update(s['id'] for s in ctrl.plan['steps'] if any(k in states for side in ('reactant','product','ts')
                     if s.get(side) for group in terms(s[side]) for k in group))
    order = ctrl.plan.get('jobs', ctrl.jobs)
    return dict(roots=[k for k in order if k in roots], jobs=[k for k in order if k in jobs],
                steps=[s['id'] for s in ctrl.plan['steps'] if s['id'] in steps])


def questions(ctrl, db):
    result = []
    for row in db.execute("""SELECT e.id,e.state AS kind,e.question AS opening,d.recorded_at,d.evidence,d.reason
                             FROM events e JOIN decisions d ON d.id=e.question ORDER BY e.id"""):
        q = dict(id=row['id'], opening=row['opening'], kind=row['kind'], asked=row['recorded_at'],
                 state='open', found=row['reason'])
        evidence = json.loads(row['evidence'])
        if evidence and isinstance(evidence[0],dict):
            q.update(evidence[0])
        else:  # Access decisions from ledgers predating numbered questions.
            q.update(branch(ctrl,db,list(ctrl.jobs)), choices=[[RESTORE,'0 additional core-hours'],
                                                               [CLOSE,'0 additional core-hours']])
        for d in db.execute('SELECT * FROM decisions WHERE supersedes=? ORDER BY rowid', (q['opening'],)):
            if d['question'] == 'Update cap question':
                q.update(json.loads(d['evidence'])[0], found=d['reason'])
            else:
                q.update(state='answered', answer=d['reason'], actor=d['actor'], answered=d['recorded_at'],
                         closed=d['decision']=='close')
        result.append(q)
    return result


def record(ctrl, db, kind, found, detail, previous=None):
    if previous:
        ctrl.ledger.decision(db,'controller','Update cap question',[detail],'escalate',found,
                             ctrl.project,'wait for the user',supersedes=previous['opening'])
        return previous['id']
    actor = 'lead' if kind == 'chemistry' else 'controller'
    title = 'Restore cluster access' if kind == 'access' else 'Question for the user'
    key = ctrl.ledger.decision(db,actor,title,[detail],'escalate',found,ctrl.project,'wait for the user')
    return db.execute('INSERT INTO events(state,question) VALUES(?,?)',(kind,key)).lastrowid


def chemistry(ctrl, jobs, found, files):
    if not jobs or any(k not in ctrl.jobs for k in jobs):
        raise ValueError('name at least one job in the plan')
    if not found.strip() or not files:
        raise ValueError('supply findings and at least one choice with its cost in core-hours. ' + CHOICE_GUIDANCE)
    choices = []
    for contents in files:
        lines = contents.strip().splitlines()
        if len(lines) < 2 or not (cost := '\n'.join(lines[1:]).strip()):
            raise ValueError('each choice needs a name and a cost in core-hours on the following lines')
        name = lines[0].strip()
        if name == CLOSE or any(c[0] == name for c in choices):
            raise ValueError('choice names must be distinct')
        if re.search(r'\b(waive|override|bypass|skip|ignore|overrule)\b.*\b(gate|check|verdict)s?\b|'
                     r'\b(pass|accept)\b.*\bfailed (scientific )?(gate|check)s?\b',name,re.I):
            raise ValueError('a failed scientific gate cannot be waived')
        choices.append([name,cost])
    with ctrl.ledger.transaction() as db:
        detail = branch(ctrl,db,jobs)
        detail['choices'] = choices + [[CLOSE,'0 additional core-hours']]
        number = record(ctrl,db,'chemistry',found.strip(),detail)
        for job in detail['roots']:
            attempts = ctrl._attempts(db,job)
            if not attempts:
                continue
            attempt = attempts[-1]['id']
            gate = GATES[ctrl.jobs[job]['kind']]
            prior = ctrl._lead(db,attempt,gate)
            if prior and prior['decision'] == 'retry':
                ctrl.ledger.decision(db,'lead','Review '+gate,[dict(question=number)],'withdraw',found.strip(),
                                     attempt,'wait for the user',supersedes=prior['id'])
                ctrl._cancel_retry_request(db, job)
        return dict(question=number)


def projected_stops(ctrl, planned, costs, available, roots):
    stopped, extra, last = dependents(ctrl.jobs,roots), set(), 'no calculation'
    prefix = True
    for k in planned:
        if k in stopped:
            prefix = False
        elif costs[k] > available:
            prefix = False
            extra.add(k)
            stopped.update(dependents(ctrl.jobs,[k]))
        else:
            available -= costs[k]
            if prefix:
                last = k
    return extra, last


def cap(ctrl, db, states, costs, records, budget, existing, project_remaining):
    remaining = budget['remaining']
    after_release = budget['cap'] - budget['spent']
    for k, state in states.items():
        if state == 'full reservation exceeds cap' and costs[k] <= after_release:
            states[k] = WAIT_SETTLEMENT
    direct = [k for k,v in states.items() if v == 'full reservation exceeds cap']
    order = ctrl.plan.get('jobs', ctrl.jobs)
    planned = [k for k in order if states[k] not in ('closed','skipped','passed') and
               (k not in records or k in direct or (existing and k in existing['roots'] and records[k].get('retry')))]
    need = sum(costs[k] for k in planned)
    projected = project_remaining and need > after_release
    roots = set(direct)
    if existing:
        roots.update(existing['roots'])
    total_cap = hours(budget['cap'])
    if projected:
        extra, last = projected_stops(ctrl,planned,costs,after_release,roots)
        roots.update(extra)
    if budget['reserved'] and need > remaining and (project_remaining or
            db.execute('SELECT 1 FROM attempts WHERE spent IS NOT NULL LIMIT 1').fetchone()):
        # Recompute temporary waits on each admission, so releasing a reservation needs no answer.
        temporary, last = projected_stops(ctrl,planned,costs,remaining,roots)
        for k in temporary:
            if states[k] == 'ready':
                states[k] = WAIT_SETTLEMENT
    if not roots:
        return
    if projected:
        found = (f'At full reservations the remaining calculations need {hours(need)} core-hours and '
                 f'{hours(remaining)} of the approved {total_cap} remain. The calculations up to {last} still fit.')
    elif direct:
        k = next(k for k in order if k in direct)
        found = (f'The next calculation ({k}) needs up to {hours(costs[k])} core-hours and '
                 f'{hours(remaining)} of the approved {total_cap} remain.')
    elif existing:
        found = existing['found']
    detail = branch(ctrl,db,roots)
    branch_cost = sum(costs[k] for k in detail['jobs'] if k in planned)
    work = need if projected else branch_cost
    if budget['reserved'] and work <= after_release:
        return
    required = budget['spent'] + budget['reserved'] + work
    minimum = (required + 3599)//3600
    if existing:
        if roots == set(existing['roots']) and required <= existing['required']:
            return
        if not projected and not direct:
            first = detail['roots'][0]
            found = (f'The next calculation ({first}) needs up to {hours(costs[first])} core-hours and '
                     f'{hours(remaining)} of the approved {total_cap} remain.')
        minimum = max(minimum, existing['minimum'])
    detail.update(required=required, minimum=minimum, choices=[[f'raise the cap to at least {minimum} core-hours',
                  f'{hours(branch_cost)} core-hours for the stopped branch at full reservations'],
                  [CLOSE,'0 additional core-hours']])
    record(ctrl, db, 'cap', found, detail, existing)


def by_id(ctrl, db, number):
    for q in questions(ctrl,db):
        if q['id'] == number:
            return q
    raise ValueError('unknown question')


def confirmation(ctrl, db, q, choice):
    if q['kind'] == 'cap' and choice != CLOSE:
        fingerprint = digest(ctrl.ledger.verified(db, ctrl.root/'plan/plan.json'))
        return f"I raise the cap to {q['minimum']} core-hours for project {ctrl.project} plan {fingerprint}"
    return f'I choose "{choice}" for question {q["id"]} of project {ctrl.project}'


def show(ctrl, number):
    with ctrl.ledger.transaction() as db:
        q = by_id(ctrl,db,number)
        if q['kind']=='cap' and q['state']=='open':
            ctrl._job_states(db)
            q = by_id(ctrl,db,number)
        lines = [f"Question {number} ({q['kind']}, {q['state']})", q['found'],
                 'Affected jobs: ' + ', '.join(q['jobs'])]
        for name, cost in q['choices']:
            lines += ['',name,cost,confirmation(ctrl,db,q,name)]
        if q['state'] == 'answered':
            lines += ['',f"Answered by {q['actor']} on {when(q['answered'])}: {q['answer']}"]
        return '\n'.join(lines)


def answer(ctrl, number, path):
    if unattended():
        raise ValueError("an unattended lead cannot record the user's answer")
    raw = path.read_bytes()
    lines = raw.decode('utf-8-sig').splitlines()
    if len(lines) != 1:
        raise ValueError('supply exactly one of the confirmation lines for this question')
    line = lines[0]
    with ctrl.ledger.transaction() as db:
        q = by_id(ctrl,db,number)
        if q['state'] != 'open':
            raise ValueError('question already answered')
        if q['kind']=='cap':
            ctrl._job_states(db)
            q = by_id(ctrl,db,number)
        for name, _ in q['choices']:
            expected = confirmation(ctrl,db,q,name)
            if q['kind'] == 'cap' and name != CLOSE:
                match = re.fullmatch(r'I raise the cap to ([1-9][0-9]*) core-hours for project \S+ plan \S+',line)
                if not match or line != expected.replace(f"to {q['minimum']} ",f"to {match[1]} ",1):
                    continue
                amount = int(match[1])
                if not q['minimum'] <= amount <= (2**63-1)//3600:
                    raise ValueError('cap must be a whole number of core-hours at least as large as the stated minimum and within the ledger range')
                db.execute('UPDATE project SET cap=?',(amount*3600,))
                action = 'raise cap'
            elif line != expected:
                continue
            elif name == RESTORE and q['kind'] == 'access':
                ctrl.transport.preflight()
                action = 'observed'
            else:
                action = 'close' if name == CLOSE else 'choose'
            ctrl.ledger.decision(db,'user','Answer question',[number,digest(raw)],action,line,ctrl.project,
                                 f"closed by the user's answer to question {number}" if action=='close' else
                                 'apply the chosen option',supersedes=q['opening'])
            message = 'Apply the chosen option.'
            if action == 'raise cap':
                message += ' Request again what was refused under the previous cap.'
            elif action == 'close':
                message += ' The branch is closed. Assess the affected step and continue to the report.'
            detail = dict(question=number, answer=line, message=message)
            db.execute("INSERT INTO events(state,detail) VALUES('answer',?)", (json.dumps(detail),))
            if q['kind']=='scheduler' and action!='close':
                db.execute('DELETE FROM status_errors WHERE attempt=?',(q['attempt'],))
            if q['kind']=='lead':
                db.execute('UPDATE events SET launched=0,token=NULL,expires=NULL WHERE token=? AND acknowledged=0',
                           (q['token'],))
            return dict(question=number, state='answered', answer=line)
        raise ValueError('confirmation must match a choice, question and project exactly')
