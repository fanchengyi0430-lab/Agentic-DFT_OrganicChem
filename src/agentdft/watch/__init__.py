"""A deterministic observation tick with claimed, at-least-once local delivery."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

from ..controller import Controller, SchedulerStatusError, TERMINAL, WATCHER_ONLY
from ..io import DATA, encoded, publish
from ..ledger.locking import writer
from .lead import check_lead, process_state
from .notices import question_notices
from .requests import launch_reviews, submissions
from .status import history, removal, tick_completion
from .stopped import status_errors, tick_stopped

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
        rows = db.execute("""SELECT e.id AS event_id,e.attempt,a.state,a.collected,v.disposition,c.disposition AS comparison,
                e.question,e.state AS event_kind,e.detail,e.request,r.kind,r.target,r.state AS outcome,r.result FROM events e LEFT JOIN attempts a ON a.id=e.attempt
                LEFT JOIN verdict_refs v ON v.attempt=a.id LEFT JOIN comparison_refs c ON c.attempt=a.id
                LEFT JOIN requests r ON r.id=e.request WHERE e.acknowledged=0 ORDER BY e.id""")
        return [dict(event_id=r['event_id'],notice=removal(ctrl)) if r['event_kind']=='finished' else
                _detail_event(r) if r['detail'] else
                _question_event(r) if r['question'] else _request_event(r) if r['request'] else
                {k:r[k] for k in ('event_id','attempt','state','collected','disposition','comparison')}
                for r in rows]


def _question_event(row):
    return dict(event_id=row['event_id'], question=row['event_id'], kind=row['event_kind'])


def _detail_event(row):
    return dict(event_id=row['event_id'], kind=row['event_kind'], **json.loads(row['detail']))


def _request_event(row):
    return dict(event_id=row['event_id'], request=row['request'], kind=row['kind'], target=row['target'],
                outcome=row['outcome'], detail=json.loads(row['result']))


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
        rows = db.execute("""SELECT e.id AS event_id,e.question,e.state AS event_kind,e.detail,e.request,r.kind,r.target,r.state AS outcome,r.result,
                          a.id AS attempt,a.state,a.collected,v.disposition,f.path,
                          c.disposition AS comparison,cf.path AS comparison_path,d.decision
                          FROM events e LEFT JOIN attempts a ON a.id=e.attempt LEFT JOIN requests r ON r.id=e.request
                          LEFT JOIN verdict_refs v ON v.attempt=a.id LEFT JOIN artifacts f ON f.id=v.artifact
                          LEFT JOIN comparison_refs c ON c.attempt=a.id LEFT JOIN artifacts cf ON cf.id=c.artifact
                          LEFT JOIN decisions d ON d.scope=a.id AND d.actor='lead' AND d.question='Review comparison'
                          WHERE e.acknowledged=0 AND coalesce(e.expires,0)<=? ORDER BY e.id""", (now,)).fetchall()
        if not rows:
            return None
        token = uuid4().hex
        ids = [r['event_id'] for r in rows]
        requests = [_request_event(r) for r in rows if r['request']]
        questions = [_question_event(r) for r in rows if r['question']]
        idle = [_detail_event(r) for r in rows if r['event_kind']=='idle']
        answers = [_detail_event(r) for r in rows if r['event_kind']=='answer']
        notices = [dict(event_id=r['event_id'],message=removal(ctrl)) for r in rows if r['event_kind']=='finished']
        rows = [r for r in rows if r['attempt']]
        packet = dict(schema=1, project_id=ctrl.project, event_ids=ids, sequence=max(ids),
                      attempt_ids=[r['attempt'] for r in rows], scheduler_states=[r['state'] for r in rows],
                      collection_state=['collected' if r['collected'] else 'pending' for r in rows],
                      verdict_refs=[r['path'] or '' for r in rows],
                      comparison_refs=[r['comparison_path'] for r in rows],
                      checkpoint_due=[r['attempt'] for r in rows if r['disposition'] != 'PASS' or
                                      (r['comparison'] == 'HOLD' and not r['decision'])],
                      budget_remaining=ctrl.ledger.budget(db)['remaining'], resume_command=['dft', 'resume', '--project', '.'],
                      claim_token=token)
        if notices:
            packet['notices'] = notices
        if requests or questions or notices or idle or answers:
            packet['job_event_ids'] = [r['event_id'] for r in rows]
        if requests:
            packet['request_events'] = requests
        if questions:
            packet['question_events'] = questions
        if answers:
            packet['answer_events'] = answers
        if idle:
            packet['idle_events'] = idle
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
            scope = f"question-{i}" if row['question'] else row['attempt'] or (f"request-{row['request']}" if row['request'] else ctrl.project)
            ctrl.ledger.decision(db, 'lead', 'Accept event handoff', [i, scope], 'acknowledge',
                                 handoff, scope, 'resume from this handoff')
            if row['updated']:
                db.execute('UPDATE events SET launched=0,updated=0,token=NULL,expires=NULL WHERE id=?', (i,))
            else:
                db.execute('UPDATE events SET acknowledged=1 WHERE id=?', (i,))
    return {'acknowledged': ids}


def _log_start(root, started, event):
    folder = root/'watch'
    try:
        if not folder.is_dir() and (root/'ledger.sqlite').is_file():
            folder.mkdir(exist_ok=True)
        with writer(folder, wait=True, filename='.starts.lock'):
            with (folder/'tick-starts.log').open('ab') as stream:
                stream.write((json.dumps(dict(time=started, pid=os.getpid(), event=event))+'\n').encode())
    except OSError:
        pass  # A missing start record must not prevent collection or submission.


def _log(root, result, started, seconds):
    folder = root/'watch'
    folder.mkdir(exist_ok=True)
    line = dict(time=datetime.now(timezone.utc).isoformat(), started=started, seconds=round(seconds, 2),
                busy=result['busy'], observations=len(result['observations']),
                submissions=len(result['advanced']), review_launches=len(result['review_launches']), wake=result.get('wake', 'none'))
    error = result.get('error') or next((o['escalation'] for o in result['observations'] if 'escalation' in o), None)
    observed = next((o for o in reversed(result['observations']) if 'error' not in o and not o.get('escalation') and
                     o.get('state')!='ACCESS_REQUIRED' and 'deferred' not in o),None)
    if result['observations']:
        line['last_observation'] = dict(time=line['time'],result=observed) if observed else None
    line.update({k:result[k] for k in ('notice','question_notices','published','stopped','idle_event','stopped_question',
                                       'lead_ended','lead_question') if k in result})
    failures = [o for o in result['observations'] if 'error' in o]
    if failures:
        line['status_errors'] = failures
    if error:
        line['error'] = str(error)[:4000]
    data = (json.dumps(line)+'\n').encode()
    path = folder/'tick.log'
    with writer(folder, wait=True, filename='.log.lock'):
        if path.exists() and path.stat().st_size + len(data) >= 1_000_000:
            if not observed and (prior := history(root)[1]):
                line['last_observation'] = prior
                data = (json.dumps(line)+'\n').encode()
            with path.open('rb') as stream:
                stream.seek(-500_000, 2)
                stream.readline()
                tail = stream.read()
            publish(path, tail + data)
        else:
            with path.open('ab') as stream:
                stream.write(data)


def local_resume(ctrl):
    path = ctrl.root/'watch/tick.log'
    last = None
    if path.exists():
        with writer(path.parent, wait=True, filename='.log.lock'):
            lines = path.read_bytes().splitlines()
            if lines:
                last = json.loads(lines[-1])['time']
    result = dict(events=queued(ctrl), budget=ctrl.budget(), last_watcher_tick=last,
                  message='The watcher reconciles with the cluster. Last watcher tick: ' + (last or 'none recorded'))
    with ctrl.ledger.transaction() as db:
        result.update(ctrl.access_notice(db))
    claim = _packet(ctrl, False)
    if claim:
        result['packet'] = claim[0].relative_to(ctrl.root).as_posix()
    return result


def tick(ctrl, wake=None, *, configured_lead=False, inbox=False, lease_seconds=3600, max_running=None, wake_file=None,
         lead_probe=process_state, no_notice=False):
    root = ctrl.root if isinstance(ctrl, Controller) else Path(ctrl).resolve()
    start_clock = time.monotonic()
    started = datetime.now(timezone.utc).isoformat()
    if not inbox:
        _log_start(root, started, 'started')
    result = dict(busy=False, observations=[], events=[], advanced=[], review_launches=[])
    lock_held = False
    try:
        if not isinstance(ctrl, Controller):
            ctrl = Controller(root)
        if ctrl.unattended:
            if inbox:
                return local_resume(ctrl)
            raise ValueError(WATCHER_ONLY)
        with writer(root/'watch', filename='.tick.lock') as acquired:
            if not acquired:
                lock_held = True
                if not inbox:
                    _log_start(root, started, 'lock held')
                result['busy'] = True
                return result
            if wake_file:
                wake = json.loads(wake_file.read_bytes())
            _tick(ctrl, result, wake, configured_lead, inbox, lease_seconds, max_running, lead_probe, no_notice)
        return result
    except Exception as exc:
        result['error'] = str(exc)
        raise
    finally:
        if not inbox and not lock_held and (root/'ledger.sqlite').is_file():
            _log(root, result, started, time.monotonic() - start_clock)


def _tick(ctrl, result, wake, configured_lead, inbox, lease_seconds, max_running, lead_probe, no_notice):
    if max_running is not None and (type(max_running) != int or max_running < 0):
        raise ValueError('max-running must be a nonnegative integer')
    if type(lease_seconds) != int or lease_seconds <= 0:
        raise ValueError('launch lease must be a positive number of seconds')
    if wake is not None:
        validate_wake(wake)
    with ctrl.ledger.transaction(wait=False) as db:
        if db is None:
            result['busy'] = True
            return
        ids = [r[0] for r in db.execute("""SELECT a.id FROM attempts a LEFT JOIN events e ON a.id=e.attempt
                  LEFT JOIN verdict_refs v ON v.attempt=a.id
                  WHERE a.spent IS NULL OR v.attempt IS NULL OR e.attempt IS NULL ORDER BY a.rowid""")]
    ctrl.sync_site_status()
    observations = result['observations']
    probe = ctrl.root/'watch/last-access-probe.json'
    if not ids:
        with ctrl.ledger.transaction() as db:
            needs_access = ctrl.access_notice(db)
        if needs_access:
            now = ctrl.transport.now
            if not probe.exists() or now - json.loads(probe.read_bytes()) >= 300:
                publish(probe, encoded(now))
                observations.append(ctrl.preflight(once=True))
            else:
                observations.append(dict(state='ACCESS_REQUIRED', deferred='waiting for the next access probe'))
    failures = {}
    # A paired IRC can record its mate's verdict. Wait until that mate's due
    # status check has succeeded, even when its log was collected on an earlier tick.
    unverified = set(ids)
    for attempt in ids:
        try:
            observation = ctrl.poll(attempt, tick=True, unverified_peers=unverified)
        except SchedulerStatusError as exc:
            failures[attempt] = dict(attempt=attempt,error=str(exc))
            observations.append(failures[attempt])
            continue
        observations.append(observation)
        if observation['state'] == 'ACCESS_REQUIRED':
            break
        if observation['state'] != 'BUSY':
            unverified.remove(attempt)
        if observation['state'] in TERMINAL:
            with ctrl.ledger.transaction() as db:
                db.execute('INSERT OR IGNORE INTO events(attempt,state) VALUES(?,?)', (attempt, observation['state']))
    if not inbox:
        status_errors(ctrl, failures)
    advanced = result['advanced']
    def access_failed():
        return observations and observations[-1].get('state') == 'ACCESS_REQUIRED'

    if not inbox and not access_failed():
        submissions(ctrl, max_running, advanced, observations)
        if not access_failed():
            launch_reviews(ctrl, result['review_launches'])
    ready = [] if access_failed() else ctrl.job_status(ready_only=True)['ready']
    for key in ready:
        job = ctrl.jobs[key]
        parent = ctrl.jobs.get(job.get('parent'), {})
        permitted = ((job['kind'] == 'sp' and parent.get('kind') == 'min' and job['input']['type'] in ('parent', 'checkpoint')) or
                     (job['kind'] == 'min' and job.get('preauthorized_endpoint') and job['input']['type'] == 'irc_end'))
        if permitted and job.get('watch_submit', True):
            with ctrl.ledger.transaction() as db:
                started = db.execute('SELECT 1 FROM attempts WHERE task=?', (key,)).fetchone()
            if not started:
                submission = ctrl.submit(key, initial_only=True, max_running=max_running)
                if 'escalation' in submission:
                    observations.append(submission)
                    break
                if not submission.get('reused') and 'deferred' not in submission:
                    advanced.append(submission)
    if not inbox:
        # Polling can update a claimed event with late evidence. Set its redelivery time afterwards.
        with ctrl.ledger.transaction() as db:
            check_lead(ctrl, db, result, lead_probe)
        finished = tick_completion(ctrl,result)
        tick_stopped(ctrl,result,finished)
        notices = question_notices(ctrl, no_notice)
        if notices:
            result['question_notices'] = notices
    if access_failed() and not ids and not needs_access:
        publish(probe, encoded(ctrl.transport.now))
    result.update(events=queued(ctrl), budget=ctrl.budget())
    with ctrl.ledger.transaction() as db:
        result.update(ctrl.access_notice(db))
    if configured_lead:
        from ..agent.config import configured
        configured('lead')
        wake = [sys.executable, '-B', str(DATA/'dft'), 'agent', 'wake', '--project', str(ctrl.root), '--packet', '{packet}']
    if not inbox and wake is None:
        return
    claimed = _packet(ctrl, wake is not None)
    if claimed is None:
        return
    path, token = claimed
    result['packet'] = path.relative_to(ctrl.root).as_posix()
    if wake is None:
        return
    argv = [str(path) if arg == '{packet}' else arg for arg in wake]
    try:
        completed = subprocess.run(argv, shell=False, cwd=ctrl.root, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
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
