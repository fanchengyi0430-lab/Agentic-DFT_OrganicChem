"""A deterministic observation tick with claimed, at-least-once local delivery."""
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from ..controller import TERMINAL
from ..io import DATA, encoded, publish

LEASE_SECONDS = 120


def validate_wake(argv, placeholder='{packet}'):
    if not isinstance(argv, list) or not argv or not all(isinstance(v, str) and '\0' not in v for v in argv):
        raise ValueError('wake command must be a nonempty argument array')
    if not Path(argv[0]).is_absolute() or argv.count(placeholder) != 1 or any(placeholder in v and v != placeholder for v in argv):
        raise ValueError('command needs an absolute executable and one whole ' + placeholder + ' argument')
    if os.name == 'nt' and Path(argv[0]).suffix.lower() in ('.bat', '.cmd'):
        raise ValueError('wake requires a directly executable program')


def queued(ctrl):
    with ctrl.ledger.transaction() as db:
        return [dict(row) for row in db.execute("""SELECT e.id AS event_id,e.attempt,a.state,a.collected,v.disposition,c.disposition AS comparison
                FROM events e JOIN attempts a ON a.id=e.attempt LEFT JOIN verdict_refs v ON v.attempt=a.id
                LEFT JOIN comparison_refs c ON c.attempt=a.id
                WHERE e.acknowledged=0 ORDER BY e.id""")]


def _backoff(deliveries):
    return min(60, 2 ** min(deliveries, 6))


def _packet(ctrl, launching):
    now = ctrl.transport.now
    with ctrl.ledger.transaction(wait=False) as db:
        if db is None:
            return None
        expired = db.execute('SELECT id,expires,deliveries FROM events WHERE launched=1 AND acknowledged=0 AND expires<=?', (now,))
        for row in expired.fetchall():
            db.execute('UPDATE events SET launched=0,token=NULL,expires=? WHERE id=?',
                       (row['expires'] + _backoff(row['deliveries']), row['id']))
        if launching and db.execute('SELECT 1 FROM events WHERE launched=1 AND acknowledged=0 AND expires>?', (now,)).fetchone():
            return None
        rows = db.execute("""SELECT e.id,a.id AS attempt,a.state,a.collected,v.disposition,f.path,
                          c.disposition AS comparison,cf.path AS comparison_path,d.decision
                          FROM events e JOIN attempts a ON a.id=e.attempt
                          LEFT JOIN verdict_refs v ON v.attempt=a.id LEFT JOIN artifacts f ON f.id=v.artifact
                          LEFT JOIN comparison_refs c ON c.attempt=a.id LEFT JOIN artifacts cf ON cf.id=c.artifact
                          LEFT JOIN decisions d ON d.scope=a.id AND d.actor='lead' AND d.question='Review comparison'
                          WHERE e.acknowledged=0 AND coalesce(e.expires,0)<=? ORDER BY e.id""", (now,)).fetchall()
        if not rows:
            return None
        token = uuid4().hex
        ids = [r['id'] for r in rows]
        packet = dict(schema=1, project_id=ctrl.project, event_ids=ids, sequence=max(ids),
                      attempt_ids=[r['attempt'] for r in rows], scheduler_states=[r['state'] for r in rows],
                      collection_state=['collected' if r['collected'] else 'pending' for r in rows],
                      verdict_refs=[r['path'] or '' for r in rows],
                      comparison_refs=[r['comparison_path'] for r in rows],
                      checkpoint_due=[r['attempt'] for r in rows if r['disposition'] != 'PASS' or
                                      (r['comparison'] == 'HOLD' and not r['decision'])],
                      budget_remaining=ctrl.ledger.budget(db)['remaining'], resume_command=['dft', 'resume', '--project', '.'],
                      claim_token=token)
        path = ctrl.root / 'reviews' / ('events-' + token + '.json')
        publish(path, encoded(packet))
        path.chmod(0o444)
        ctrl.ledger.artifact(db, path, 'wake-packet')
        db.executemany('UPDATE events SET token=?,expires=?,launched=?,updated=0,deliveries=deliveries+1 WHERE id=?',
                       [(token, now + LEASE_SECONDS, launching, i) for i in ids])
    return path, token


def acknowledge(ctrl, ids, token, handoff):
    if not ids or not token or not handoff.strip():
        raise ValueError('acknowledgement needs event IDs, claim token and durable handoff')
    with ctrl.ledger.transaction() as db:
        for i in ids:
            row = db.execute('SELECT * FROM events WHERE id=? AND token=?', (i, token)).fetchone()
            if not row:
                raise ValueError('invalid event claim')
            if row['acknowledged']:
                continue
            if row['expires'] <= ctrl.transport.now:
                raise ValueError('expired event claim')
            ctrl.ledger.decision(db, 'lead', 'Accept event handoff', [i, row['attempt']], 'acknowledge',
                                 handoff, row['attempt'], 'resume from this handoff')
            if row['updated']:
                db.execute('UPDATE events SET launched=0,updated=0,token=NULL,expires=NULL WHERE id=?', (i,))
            else:
                db.execute('UPDATE events SET acknowledged=1 WHERE id=?', (i,))
    return {'acknowledged': ids}


def tick(ctrl, wake=None, *, configured_lead=False, inbox=False, lease_seconds=3600):
    if type(lease_seconds) != int or lease_seconds <= 0:
        raise ValueError('launch lease must be a positive number of seconds')
    if configured_lead:
        from ..agent.config import configured
        configured('lead')
        wake = [sys.executable, '-B', str(DATA/'dft'), 'agent', 'wake', '--project', str(ctrl.root), '--packet', '{packet}']
    if wake is not None:
        validate_wake(wake)
    with ctrl.ledger.transaction(wait=False) as db:
        if db is None:
            return {'busy': True, 'observations': [], 'events': []}
        ids = [r[0] for r in db.execute("""SELECT a.id FROM attempts a LEFT JOIN events e ON a.id=e.attempt
                  LEFT JOIN verdict_refs v ON v.attempt=a.id
                  WHERE a.spent IS NULL OR v.attempt IS NULL OR e.attempt IS NULL ORDER BY a.rowid""")]
    ctrl.sync_site_status()
    observations = []
    for attempt in ids:
        result = ctrl.poll(attempt, tick=True)
        observations.append(result)
        if result['state'] == 'ACCESS_REQUIRED':
            break
        if result['state'] in TERMINAL:
            with ctrl.ledger.transaction() as db:
                db.execute('INSERT OR IGNORE INTO events(attempt,state) VALUES(?,?)', (attempt, result['state']))
    advanced = []
    ready = [] if observations and observations[-1]['state'] == 'ACCESS_REQUIRED' else ctrl.job_status(ready_only=True)['ready']
    for key in ready:
        job = ctrl.jobs[key]
        parent = ctrl.jobs.get(job.get('parent'), {})
        permitted = ((job['kind'] == 'sp' and parent.get('kind') == 'min' and job['input']['type'] in ('parent', 'checkpoint')) or
                     (job['kind'] == 'min' and job.get('preauthorized_endpoint') and job['input']['type'] == 'irc_end'))
        if permitted and job.get('watch_submit', True):
            with ctrl.ledger.transaction() as db:
                started = db.execute('SELECT 1 FROM attempts WHERE task=?', (key,)).fetchone()
            if not started:
                submission = ctrl.submit(key, initial_only=True)
                if 'escalation' in submission:
                    observations.append(submission)
                    break
                if not submission.get('reused') and 'deferred' not in submission:
                    advanced.append(submission)
    result = {'busy': False, 'observations': observations, 'events': queued(ctrl), 'advanced': advanced, 'budget': ctrl.budget()}
    with ctrl.ledger.transaction() as db:
        result.update(ctrl.access_notice(db))
    if wake is None and not inbox:
        return result
    claimed = _packet(ctrl, wake is not None)
    if claimed is None:
        return result
    path, token = claimed
    result['packet'] = path.relative_to(ctrl.root).as_posix()
    if wake is None:
        return result
    argv = [str(path) if arg == '{packet}' else arg for arg in wake]
    try:
        completed = subprocess.run(argv, shell=False, cwd=ctrl.root, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)
        if completed.returncode:
            raise ValueError(f'wake exited {completed.returncode}')
        with ctrl.ledger.transaction() as db:
            db.execute('UPDATE events SET expires=? WHERE token=? AND acknowledged=0', (ctrl.transport.now + lease_seconds, token))
        result['wake'] = 'launched'
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        result['wake'] = 'failed'
        result['error'] = str(exc)
        with ctrl.ledger.transaction() as db:
            for row in db.execute('SELECT id,deliveries FROM events WHERE token=? AND acknowledged=0', (token,)).fetchall():
                db.execute('UPDATE events SET launched=0,token=NULL,expires=? WHERE id=?',
                           (ctrl.transport.now + _backoff(row['deliveries']), row['id']))
    return result
