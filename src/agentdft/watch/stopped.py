"""Detect a lack of autonomous work across watcher ticks and project restarts."""
import json

from ..controller import TERMINAL, questions
from ..graph import REPLACED


def stop_progress(db):
    # A handoff or assessment alone cannot release work.
    row = db.execute("""SELECT (SELECT count(*) FROM attempts), (SELECT count(*) FROM requests),
        (SELECT count(*) FROM decisions WHERE decision IN ('close','explained-difference','displaced_ends')),
        (SELECT count(*) FROM events WHERE question IS NOT NULL OR state='answer')""").fetchone()
    return json.dumps(list(row))


def _is_stopped(ctrl, db, observations):
    if db.execute("SELECT 1 FROM requests WHERE state IN ('pending','launched') LIMIT 1").fetchone():
        return False
    if db.execute('SELECT 1 FROM events WHERE acknowledged=0 LIMIT 1').fetchone():
        return False
    if any(q['state']=='open' for q in questions.questions(ctrl,db)):
        return False
    # A collected direction waiting only for its mate cannot produce its own verdict.
    awaiting_pair = {o['attempt'] for o in observations if o.get('qualification')=='waiting for the other IRC direction'}
    attempts = db.execute("""SELECT a.id,a.spent,a.collected,a.state,v.disposition FROM attempts a
                             LEFT JOIN verdict_refs v ON v.attempt=a.id""").fetchall()
    return bool(attempts) and all(a['spent'] is not None and a['collected'] and
        a['state'] in TERMINAL and (a['disposition'] or a['id'] in awaiting_pair) for a in attempts)


def tick_stopped(ctrl, result, finished):
    # With nothing left to poll, a lost sign-in has not necessarily raised an
    # access question yet. Use the usual controller check outside the ledger lock.
    observations = result['observations']
    if not finished and not observations and not result['advanced']:
        with ctrl.ledger.reading() as db:
            check_access = _is_stopped(ctrl, db, observations)
        if check_access:
            try:
                access = ctrl.preflight(once=True)
            except ValueError as exc:
                # The helper replied, but its site check failed. Surface that
                # evidence without preventing delivery of the idle event.
                result['error'] = f'Cluster preflight failed: {exc}'
            else:
                if access.get('state') == 'ACCESS_REQUIRED':
                    observations.append(access)
    with ctrl.ledger.transaction() as db:
        row = db.execute('SELECT * FROM watch_stop').fetchone()
        if finished:
            if row:
                db.execute('DELETE FROM watch_stop')
            return
        if not _is_stopped(ctrl, db, observations):
            if row and row['ticks']:
                db.execute('UPDATE watch_stop SET ticks=0')
            return
        progress = stop_progress(db)
        same = row and row['progress']==progress
        ticks = row['ticks'] + 1 if same else 1
        idle = row['idle_event'] if same else None
        result['stopped'] = ticks
        if ticks == 3:
            states = ctrl._job_states(db)
            if any(q['state']=='open' for q in questions.questions(ctrl,db)):
                db.execute('DELETE FROM watch_stop')
                del result['stopped']
                return
            ready = [k for k,state in states.items() if state=='ready']
            waiting = {k:state for k,state in states.items() if state not in ('passed','closed','skipped','ready',REPLACED)}
            roots = [*ready, *waiting]
            if idle is None:
                detail = dict(ready=ready, waiting=waiting, message='Nothing is running and nothing is requested. '
                              'Request the next calculation, close the step, or ask the user.')
                if not roots:
                    detail['message'] += ' All jobs are settled. Check the table review and publish the report.'
                if result.get('error'):
                    detail['message'] += ' ' + result['error']
                idle = db.execute("INSERT INTO events(state,detail) VALUES('idle',?)",(json.dumps(detail),)).lastrowid
                result['idle_event'] = idle
            else:
                handoff = db.execute("""SELECT reason FROM decisions WHERE question='Accept event handoff'
                                        ORDER BY rowid DESC LIMIT 1""").fetchone()[0]
                found = ('The run has stopped. Ready jobs: ' + (', '.join(ready) or 'none') +
                         '. Waiting jobs: ' + (', '.join(f'{k} ({v})' for k,v in waiting.items()) or 'none') +
                         ('. The report is pending for ' + ', '.join(states) if not roots else '') +
                         '. The lead\'s last handoff was:\n' + handoff)
                detail = questions.branch(ctrl,db,roots)
                detail['choices'] = [['resume the work with the lead', '0 additional core-hours for this choice; '
                                      'calculations still require a reservation under the approved cap'],
                                     [questions.CLOSE,'0 additional core-hours']]
                number = questions.record(ctrl,db,'stopped',found,detail)
                # The lead has already been notified. This question waits for the human.
                db.execute('UPDATE events SET acknowledged=1 WHERE id=?',(number,))
                result['stopped_question'] = number
            ticks = 0
        db.execute('INSERT OR REPLACE INTO watch_stop VALUES(1,?,?,?)',(ticks,progress,idle))


def status_errors(ctrl, errors):
    """A different error, a successful observation or an access interruption breaks a streak."""
    with ctrl.ledger.transaction() as db:
        prior = {r['attempt']:r for r in db.execute('SELECT * FROM status_errors')}
        db.executemany('DELETE FROM status_errors WHERE attempt=?', [(a,) for a in prior.keys()-errors.keys()])
        for attempt, observation in errors.items():
            message = observation['error']
            last = prior.get(attempt)
            ticks = last['ticks']+1 if last and last['error']==message else 1
            db.execute('INSERT OR REPLACE INTO status_errors VALUES(?,?,?)',(attempt,message,ticks))
            observation['consecutive'] = ticks
            if ticks == 5 and not any(q['state']=='open' and q.get('attempt')==attempt and q['kind']=='scheduler'
                                      for q in questions.questions(ctrl,db)):
                job = db.execute('SELECT task FROM attempts WHERE id=?',(attempt,)).fetchone()[0]
                detail = questions.branch(ctrl,db,[job])
                detail.update(attempt=attempt, choices=[['investigate the scheduler status and continue',
                              '0 additional core-hours for checking the existing attempt'],
                              [questions.CLOSE,'0 additional core-hours']])
                found = f'The scheduler status for {job} could not be verified on five consecutive ticks: {message}'
                observation['question'] = questions.record(ctrl,db,'scheduler',found,detail)
