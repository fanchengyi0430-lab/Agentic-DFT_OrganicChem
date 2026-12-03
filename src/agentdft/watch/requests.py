"""Dispatch ledger requests as the signed-in user and fence reviewer results by lease."""
import json
import os
import subprocess
import sys
from uuid import uuid4

from ..controller.questions import WAIT_SETTLEMENT
from ..io import DATA
from ..ledger import Ledger
from ..review import verify

REVIEW_TIMEOUT = 1800


def submissions(ctrl, max_running, advanced, observations):
    # The tick lock serializes dispatch. The intent and its request link commit together.
    with ctrl.ledger.transaction() as db:
        rows = db.execute("SELECT * FROM requests WHERE kind='submit' AND state='pending' ORDER BY id").fetchall()
    for row in rows:
        if row['result']:
            result = json.loads(row['result'])
            with ctrl.ledger.transaction() as db:
                state = db.execute('SELECT state FROM attempts WHERE id=?', (result['attempt'],)).fetchone()[0]
                if state not in ('INTENT','UNCERTAIN'):
                    ctrl.ledger.finish_request(db, row['id'], 'done', dict(result, state=state))
            continue
        try:
            result = ctrl.submit(row['target'], request=row, max_running=max_running)
        except (ValueError, KeyError, OSError) as exc:
            with ctrl.ledger.transaction() as db:
                ctrl.ledger.finish_request(db, row['id'], 'refused', dict(reason=str(exc)))
            continue
        if result.get('deferred') in (WAIT_SETTLEMENT, 'request already settled'):
            continue
        if 'deferred' in result:
            break
        if 'escalation' in result:
            observations.append(result)
            break
        with ctrl.ledger.transaction() as db:
            ctrl.ledger.finish_request(db, row['id'], 'done', result)
        advanced.append(result)


def launch_reviews(ctrl, launched):
    from ..agent import detached
    from ..agent.config import ReviewerUnavailable, watcher_reviewer
    with ctrl.ledger.transaction() as db:
        for row in db.execute("SELECT id FROM requests WHERE state='launched' AND expires<=?", (ctrl.transport.now,)).fetchall():
            ctrl.ledger.finish_request(db, row['id'], 'failed', dict(reason='reviewer did not finish before its lease expired'))
        pending = db.execute("SELECT * FROM requests WHERE kind='review' AND state='pending' ORDER BY id").fetchall()
    for row in pending:
        token = uuid4().hex
        try:
            with ctrl.ledger.transaction() as db:
                if not db.execute("SELECT 1 FROM requests WHERE id=? AND state='pending'", (row['id'],)).fetchone():
                    continue
                _, _, evidence = verify(ctrl, db, ctrl.root/row['target'])
                if evidence[-1] != row['fingerprint']:
                    raise ValueError('review packet differs from requested fingerprint')
                watcher_reviewer()
                db.execute("UPDATE requests SET state='launched',token=?,expires=?,updated=CURRENT_TIMESTAMP WHERE id=?",
                           (token, ctrl.transport.now + REVIEW_TIMEOUT + 300, row['id']))
            env = dict(os.environ, AGENTDFT_REVIEW_CLAIM=token)
            env.pop('AGENTDFT_UNATTENDED', None)
            argv = [sys.executable, '-B', str(DATA/'dft'), 'review', 'run', '--project', str(ctrl.root), '--request', str(row['id'])]
            detached(argv, ctrl.root, subprocess.DEVNULL, env)
            launched.append(row['id'])
        except (OSError, ValueError, KeyError) as exc:
            with ctrl.ledger.transaction() as db:
                if db.execute("SELECT 1 FROM requests WHERE id=? AND state IN ('pending','launched')", (row['id'],)).fetchone():
                    state = 'refused' if isinstance(exc, ReviewerUnavailable) else 'failed'
                    ctrl.ledger.finish_request(db, row['id'], state, dict(reason=str(exc)))


def run_review(project, key):
    from ..agent import invoke_reviewer
    from ..agent.config import ReviewerUnavailable
    from ..controller import Controller
    # Consume the launcher's one-use token before starting the configured program.
    ledger = Ledger(project)
    token = uuid4().hex
    with ledger.transaction() as db:
        changed = db.execute("UPDATE requests SET token=?,updated=CURRENT_TIMESTAMP WHERE id=? AND kind='review' AND state='launched' AND token=?",
                             (token, key, os.environ.pop('AGENTDFT_REVIEW_CLAIM', None)))
        if not changed.rowcount:
            raise ValueError('review request has no current launch claim')
        row = db.execute('SELECT * FROM requests WHERE id=?', (key,)).fetchone()
    try:
        ctrl = Controller(project)
        if row['expires'] <= ctrl.transport.now:
            raise ValueError('reviewer did not finish before its lease expired')
        return invoke_reviewer(ctrl, ctrl.root/row['target'], timeout=REVIEW_TIMEOUT, request=row)
    except Exception as exc:
        with ledger.transaction() as db:
            if db.execute("SELECT 1 FROM requests WHERE id=? AND state='launched' AND token=?", (key,token)).fetchone():
                state = 'refused' if isinstance(exc, ReviewerUnavailable) else 'failed'
                ledger.finish_request(db, key, state, dict(reason=str(exc)))
        raise
