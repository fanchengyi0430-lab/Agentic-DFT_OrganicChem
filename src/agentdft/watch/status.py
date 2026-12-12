"""Read tick history and publish reviewed results during an idle lead lease."""
from datetime import datetime, timedelta, timezone
import json
import sys

from ..energy.diagram import review_digest
from ..energy.pathway import project_table, review_line
from ..io import digest, encoded, publish, read_json
from .notices import notice_status
from .registration import command_line
from .stopped import stop_progress


def removal(ctrl, platform=None):
    path = command_line([str(ctrl.root)],platform or sys.platform)
    return 'This project is finished. Remove the watcher with: dft watch uninstall --project '+path


def _published(ctrl, db, table):
    report = ctrl.root/'results/report.md'
    if not report.is_file():
        return False
    fingerprint = review_digest(table)
    data = report.read_bytes()
    report_hash = digest(data)
    artifact = db.execute("SELECT id FROM artifacts WHERE path='results/report.md' AND role='publication' AND sha256=?",
                          (report_hash,)).fetchone()
    if not artifact:
        return False
    receipt = ctrl.root/'watch/report.json'
    try:
        if receipt.is_file():
            return read_json(receipt)==dict(table=fingerprint,review=table['review'],report=report_hash)
        # Older reports lack a receipt. Recover their archived table from the publication sequence.
        row = db.execute("SELECT location FROM artifacts WHERE path='results/energy-table.json' AND id<? ORDER BY id DESC LIMIT 1",
                         (artifact[0],)).fetchone()
        if not row or review_line(table).encode() not in data:
            return False
        archived = read_json(ctrl.root/row[0])
        if ctrl.plan.get('pilot')=='ethylene' and 'mode' in archived:
            evidence = archived['states'][0]['evidence']
            current = table['states'][0]['evidence']
            return all(current.get(k,{}).get('verdict_sha256')==evidence[v]['verdict_sha256']
                       for k,v in [('frequency','minimum'),('single_point','single_point')])
        return review_digest(archived)==fingerprint
    except (OSError,ValueError,KeyError,IndexError):
        return False


def _settled(ctrl,db):
    if db.execute('SELECT 1 FROM attempts WHERE spent IS NULL OR collected=0').fetchone():
        return False
    from ..controller.questions import questions
    from ..graph import REPLACED, dependents, readiness
    from ..search import allowances, closures
    records = ctrl._records(db)
    ladders = allowances(ctrl,db)
    closed, _ = closures(ctrl, db, ladders, questions(ctrl, db))
    settled = set(closed)
    for key,job in ctrl.jobs.items():
        state = readiness(ctrl.jobs,key,records,set(),0,0)
        if state in ('passed', REPLACED):
            settled.add(key)
        elif state in ('closed','skipped') or ('rung' in job and ladders[job['step']][job['rung']-1]['state'] in ('left','not needed')):
            settled.update(dependents(ctrl.jobs,[key]))
    return settled==ctrl.jobs.keys()


def publication(ctrl, db, tick_result=None):
    if 'energy' not in ctrl.plan and ctrl.plan.get('pilot')!='ethylene':
        return False
    reviewed = db.execute("SELECT 1 FROM decisions WHERE actor='reviewer' AND question='Energy table' LIMIT 1").fetchone()
    if not reviewed and not (ctrl.root/'results/report.md').is_file():
        return False
    table = project_table(ctrl,db)
    current = _published(ctrl,db,table)
    if tick_result is not None and not current and table['review'].startswith('energy table reviewed by a fresh reviewer:'):
        active = db.execute('SELECT 1 FROM events WHERE launched=1 AND acknowledged=0 AND expires>?',(ctrl.transport.now,)).fetchone()
        if not active:
            from ..report import write, project_diagram
            project_diagram(ctrl,None,db=db,table=table)
            write(ctrl,db=db)
            tick_result['published'] = dict(table_sha256=review_digest(table),review=table['review'])
            current = True
    return current and _settled(ctrl,db)


def _finished_snapshot(ctrl,db):
    counts = {t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('attempts','decisions','requests','events')}
    report = ctrl.root/'results/report.md'
    return dict(counts,report_sha256=digest(report.read_bytes()) if report.is_file() else None)


def tick_completion(ctrl,result):
    path = ctrl.root/'watch/finished.json'
    with ctrl.ledger.transaction() as db:
        finished = db.execute("SELECT 1 FROM events WHERE state='finished'").fetchone()
        if finished:
            try:
                if read_json(path)==_finished_snapshot(ctrl,db):
                    return True
            except (FileNotFoundError,ValueError):
                pass
        if publication(ctrl,db,result):
            if not finished:
                result['notice'] = removal(ctrl)
                db.execute("INSERT INTO events(state) VALUES('finished')")
            publish(path,encoded(_finished_snapshot(ctrl,db)))
            return True
        return False


def stopped_notice(ctrl, db, asked=None, *, finished=None):
    # Read-only status can precede the first migrating tick.
    if db.execute('PRAGMA user_version').fetchone()[0] < 7:
        return {}
    if asked is None:
        from ..controller.questions import questions
        asked = questions(ctrl,db)
    for q in asked:
        if q['kind']=='lead' and q['state']=='open':
            return {'stopped_notice': f"Question {q['id']} (lead). {q['found']}"}
    if finished:
        return {}
    row = db.execute('SELECT * FROM watch_stop').fetchone()
    if not row:
        return {}
    if finished is None and (ctrl.root/'results/report.md').is_file() and publication(ctrl,db):
        return {}
    if any(q['kind']=='stopped' and q['state']=='open' for q in asked):
        return {'stopped_notice': 'The run has stopped and is waiting for the user to answer the open question.'}
    if (row['ticks'] or row['idle_event']) and row['progress'] == stop_progress(db):
        return {'stopped_notice': 'The run has stopped and is waiting for the lead.'}
    return {}


def history(root):
    last = observed = None
    path = root/'watch/tick.log'
    if path.is_file():
        with path.open(encoding='utf8') as stream:
            for line in stream:
                if not line.endswith('\n'):
                    continue
                last = json.loads(line)
                if last.get('last_observation') is not None:
                    observed = last['last_observation']
                elif 'last_observation' not in last and last.get('observations') and not last.get('error'):
                    observed = dict(time=last['time'],result={'observations':last['observations']})
    return last,observed


def start_history(root):
    path = root/'watch/tick-starts.log'
    if not path.is_file():
        return {}
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=1)
    starts = []
    held = 0
    with path.open(encoding='utf8') as stream:
        for line in stream:
            if line.endswith('\n'):
                try:
                    record = json.loads(line)
                    stamp, event = datetime.fromisoformat(record['time']), record['event']
                except (ValueError, KeyError, TypeError):
                    continue  # A damaged line must not take the status command down.
                if since <= stamp <= now:
                    if event == 'started':
                        starts.append(stamp)
                    elif event == 'lock held':
                        held += 1
    starts.sort()
    longest = max(((b-a).total_seconds() for a,b in zip(starts, starts[1:])), default=None)
    return dict(longest_start_interval_seconds_24h=longest, starts_lock_held_24h=held)


def status(ctrl, registration, *, platform=None):
    last, observed = history(ctrl.root)
    with ctrl.ledger.reading() as db:
        running = db.execute("SELECT count(*) FROM attempts WHERE state NOT IN ('COMPLETED','FAILED','CANCELLED')").fetchone()[0]
        waiting = db.execute("SELECT count(*) FROM requests WHERE state IN ('pending','launched')").fetchone()[0]
        finished = publication(ctrl,db)
        stopped = stopped_notice(ctrl,db,finished=finished)
    advice = None
    if registration['registered'] is True:
        if finished:
            advice = removal(ctrl,platform)
        elif last and (datetime.now(timezone.utc)-datetime.fromisoformat(last['time'])).total_seconds()>180:
            advice = f"The watcher is registered but has not run since {last['time']}. The computer may have been asleep or the user signed out."
    elif registration['registered'] is False and not finished:
        advice = 'The watcher is not registered; nothing will be collected or submitted until it is, or until an attended session runs dft resume.'
    return dict(**registration,last_tick=last,**start_history(ctrl.root),last_successful_observation=observed,jobs_running=running,
                requests_waiting=waiting,finished=finished,advice=advice,**stopped,
                **notice_status(ctrl.root, platform or sys.platform))
