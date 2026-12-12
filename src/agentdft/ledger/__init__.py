"""Transactional project ledger. Costs use integer allocated core-seconds."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import tempfile
import sqlite3
from ..transport.helper import file_hash
import time
from uuid import uuid4

from ..io import digest, publish
from .locking import writer

LEAD_ANSWER = 'answer supplied by the lead'
REVIEW_PROGRAM = 'reviewer program started by dft review run'


def unattended():
    return bool(os.environ.get('AGENTDFT_UNATTENDED'))


def require_attended_review():
    if unattended():
        raise ValueError("an unattended lead cannot record a reviewer's answer; use dft review run with a configured reviewer or open a question with dft escalation open")


ATTEMPTS = """CREATE TABLE attempts(
 id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks, identity TEXT NOT NULL,
 scheduler_id TEXT, state TEXT NOT NULL, reserved INTEGER NOT NULL, spent INTEGER,
 collected INTEGER NOT NULL DEFAULT 0, claim TEXT, expires REAL, parent TEXT REFERENCES attempts,
 plan_hash TEXT NOT NULL, package_hash TEXT NOT NULL, parent_hash TEXT,
 CHECK(reserved>=0 AND (spent IS NULL OR spent>=0)))"""

COMPARISONS = """CREATE TABLE comparison_refs(attempt TEXT PRIMARY KEY REFERENCES attempts,
 disposition TEXT NOT NULL, artifact INTEGER NOT NULL REFERENCES artifacts)"""

REQUESTS = """CREATE TABLE requests(id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('submit','review')),
 target TEXT NOT NULL, fingerprint TEXT, expected_attempt TEXT, requested TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','launched','done','refused','failed')),
 token TEXT, expires REAL, result TEXT, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"""
ACTIVE = "CREATE UNIQUE INDEX active_request ON requests(kind,target) WHERE state IN ('pending','launched')"
EVENT_REQUEST = 'CREATE UNIQUE INDEX request_event ON events(request)'
EVENT_QUESTION = 'CREATE UNIQUE INDEX question_event ON events(question)'
WATCH_STOP = """CREATE TABLE watch_stop(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 ticks INTEGER NOT NULL, progress TEXT NOT NULL, idle_event INTEGER REFERENCES events)"""
STATUS_ERRORS = """CREATE TABLE status_errors(attempt TEXT PRIMARY KEY REFERENCES attempts,
 error TEXT NOT NULL, ticks INTEGER NOT NULL)"""

DDL = f"""
CREATE TABLE project(id TEXT PRIMARY KEY, cap INTEGER NOT NULL CHECK(cap >= 0));
CREATE TABLE tasks(id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT REFERENCES tasks);
{ATTEMPTS};
CREATE TABLE artifacts(id INTEGER PRIMARY KEY, attempt TEXT REFERENCES attempts,
 role TEXT NOT NULL, path TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
 retention TEXT NOT NULL, location TEXT NOT NULL, UNIQUE(path,sha256));
CREATE TABLE verdict_refs(attempt TEXT PRIMARY KEY REFERENCES attempts, disposition TEXT NOT NULL,
 artifact INTEGER NOT NULL REFERENCES artifacts);
CREATE TABLE decisions(id TEXT PRIMARY KEY, actor TEXT NOT NULL, question TEXT NOT NULL,
 evidence TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL, scope TEXT NOT NULL,
 successor_condition TEXT NOT NULL, supersedes TEXT REFERENCES decisions, recorded_at TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY, attempt TEXT UNIQUE REFERENCES attempts,
 state TEXT NOT NULL, token TEXT, expires REAL, deliveries INTEGER NOT NULL DEFAULT 0,
 acknowledged INTEGER NOT NULL DEFAULT 0, launched INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL DEFAULT 0,
 request INTEGER REFERENCES requests, question TEXT REFERENCES decisions, detail TEXT);
{REQUESTS};
{ACTIVE};
{EVENT_REQUEST};
{EVENT_QUESTION};
{COMPARISONS};
{WATCH_STOP};
{STATUS_ERRORS};
CREATE INDEX attempts_by_task ON attempts(task);
PRAGMA user_version=7;
"""


class Ledger:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / 'ledger.sqlite'

    @contextmanager
    def reading(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute('BEGIN')
            yield db
        finally:
            db.close()

    @contextmanager
    def transaction(self, *, wait=True):
        if not self.path.is_file():
            raise FileNotFoundError('project ledger not found')
        with writer(self.root, wait=wait) as acquired:
            if not acquired:
                yield None
                return
            with self._connection() as db:
                yield db

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == 1:
                # Rebuild only the table with the old UNIQUE(task) constraint. Preserve all
                # attempt IDs, row order, evidence links, approvals and outstanding reservations.
                db.execute('BEGIN IMMEDIATE')
                db.execute(ATTEMPTS.replace('CREATE TABLE attempts(', 'CREATE TABLE attempts_new('))
                db.execute('INSERT INTO attempts_new SELECT * FROM attempts ORDER BY rowid')
                db.execute('DROP TABLE attempts')
                db.execute('ALTER TABLE attempts_new RENAME TO attempts')
                db.execute('CREATE INDEX attempts_by_task ON attempts(task)')
                db.execute(COMPARISONS)
                if db.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('ledger migration found broken evidence links')
                db.execute('PRAGMA user_version=2')
                db.commit()
                version = 2
            if version == 2:
                db.execute('BEGIN IMMEDIATE')
                db.execute('ALTER TABLE decisions ADD COLUMN recorded_at TEXT')
                db.execute('PRAGMA user_version=3')
                db.commit()
                version = 3
            if version == 3:
                db.execute('BEGIN IMMEDIATE')
                db.execute('ALTER TABLE events ADD COLUMN launched INTEGER NOT NULL DEFAULT 0')
                db.execute('ALTER TABLE events ADD COLUMN updated INTEGER NOT NULL DEFAULT 0')
                db.execute('PRAGMA user_version=4')
                db.commit()
                version = 4
            if version == 4:
                db.execute('BEGIN IMMEDIATE')
                db.execute(REQUESTS)
                db.execute(ACTIVE)
                db.execute('ALTER TABLE events ADD COLUMN request INTEGER REFERENCES requests')
                db.execute(EVENT_REQUEST)
                db.execute('PRAGMA user_version=5')
                db.commit()
                version = 5
            if version == 5:
                db.execute('BEGIN IMMEDIATE')
                db.execute('ALTER TABLE events ADD COLUMN question TEXT REFERENCES decisions')
                db.execute(EVENT_QUESTION)
                opening = None
                for row in db.execute("""SELECT id,question FROM decisions WHERE actor='controller' AND
                        question IN ('Restore cluster access','Cluster access restored') ORDER BY rowid""").fetchall():
                    if row['question'] == 'Restore cluster access' and opening is None:
                        opening = row['id']
                        db.execute("INSERT INTO events(state,question) VALUES('access',?)", (opening,))
                    elif row['question'] == 'Cluster access restored' and opening:
                        db.execute('UPDATE decisions SET supersedes=? WHERE id=?', (opening,row['id']))
                        db.execute('UPDATE events SET acknowledged=1 WHERE question=?', (opening,))
                        opening = None
                db.execute('PRAGMA user_version=6')
                db.commit()
                version = 6
            if version == 6:
                db.execute('BEGIN IMMEDIATE')
                db.execute('ALTER TABLE events ADD COLUMN detail TEXT')
                db.execute(WATCH_STOP)
                db.execute(STATUS_ERRORS)
                db.execute('PRAGMA user_version=7')
                db.commit()
            elif version != 7:
                raise ValueError('unknown project ledger version')
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self, cap, tasks=None):
        self.path.touch(exist_ok=False)
        db = sqlite3.connect(self.path)
        try:
            db.executescript(DDL)
            db.execute('INSERT INTO project VALUES(?,?)', (uuid4().hex, cap))
            db.executemany('INSERT INTO tasks VALUES(?,?,?)', tasks if tasks is not None else [('minimum', 'minimum', None),
                                                               ('single_point', 'single_point', 'minimum')])
            db.commit()
        finally:
            db.close()

    @staticmethod
    def track_publications(db):
        """Remember which historical bytes are current when a result is republished."""
        db.execute('''CREATE TABLE IF NOT EXISTS publication_refs(
                      path TEXT PRIMARY KEY, artifact INTEGER NOT NULL REFERENCES artifacts(id))''')

    @staticmethod
    def _tracks_publications(db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publication_refs'").fetchone()

    def artifact(self, db, path, role, attempt=None, archive=False):
        path = Path(path)
        name = path.relative_to(self.root).as_posix()
        size = path.stat().st_size
        h = file_hash(path)
        location = 'archive/' + h if archive else name
        if archive:
            dest = self.root / location
            if not dest.exists() or file_hash(dest) != h:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
                    tmp = Path(stream.name)
                try:
                    shutil.copyfile(path, tmp)
                    if file_hash(tmp) != h:
                        raise ValueError('artifact changed during archive')
                    tmp.replace(dest)
                finally:
                    tmp.unlink(missing_ok=True)
        db.execute('INSERT OR IGNORE INTO artifacts(attempt,role,path,size,sha256,retention,location) VALUES(?,?,?,?,?,?,?)',
                   (attempt, role, name, size, h, 'archived' if archive else 'working', location))
        artifact = db.execute('SELECT id FROM artifacts WHERE path=? AND sha256=?', (name, h)).fetchone()[0]
        if role == 'publication' and self._tracks_publications(db):
            db.execute('INSERT OR REPLACE INTO publication_refs VALUES(?,?)', (name, artifact))
        return artifact

    def verified(self, db, path):
        name = path.relative_to(self.root).as_posix()
        row = db.execute('SELECT sha256,role FROM artifacts WHERE path=? ORDER BY id DESC LIMIT 1', (name,)).fetchone()
        if row and row[1] == 'publication' and self._tracks_publications(db):
            pin = db.execute('''SELECT a.sha256 FROM publication_refs r JOIN artifacts a ON a.id=r.artifact
                                WHERE r.path=? AND a.path=r.path''', (name,)).fetchone()
            if pin:
                row = pin
        data = path.read_bytes()
        if not row or digest(data) != row[0]:
            raise ValueError('artifact fingerprint mismatch: ' + name)
        return data

    def decision(self, db, actor, question, evidence, answer, reason, scope, successor, supersedes=None, *, reviewer_program=None):
        if actor == 'reviewer':
            if reviewer_program is None:
                require_attended_review()
                source = LEAD_ANSWER
            else:
                program, selection, fingerprint = reviewer_program
                source = f'{REVIEW_PROGRAM} ({Path(program).name}), {selection} (argv SHA-256 {fingerprint})'
            evidence = [*evidence, source]
        key = uuid4().hex
        db.execute('INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)',
                   (key, actor, question, json.dumps(evidence), answer, reason, scope, successor, supersedes))
        return key

    def claim(self, attempt, seconds=120):
        token = uuid4().hex
        now = time.time()
        with self.transaction() as db:
            changed = db.execute('UPDATE attempts SET claim=?,expires=? WHERE id=? AND (claim IS NULL OR expires<=?)',
                                 (token, now + seconds, attempt, now)).rowcount
        return token if changed else None

    @staticmethod
    def require_claim(db, attempt, token):
        row = db.execute('SELECT * FROM attempts WHERE id=? AND claim=? AND expires>?', (attempt, token, time.time())).fetchone()
        if not row:
            raise ValueError('stale observation claim')
        return row

    @staticmethod
    def request(db, kind, target, *, fingerprint=None, expected_attempt=None):
        if db.execute("SELECT 1 FROM requests WHERE kind=? AND target=? AND state IN ('pending','launched')",
                      (kind, target)).fetchone():
            raise ValueError(f'{kind} request already pending or launched for {target}')
        return db.execute('INSERT INTO requests(kind,target,fingerprint,expected_attempt) VALUES(?,?,?,?)',
                          (kind, target, fingerprint, expected_attempt)).lastrowid

    @staticmethod
    def finish_request(db, request, state, result):
        db.execute('UPDATE requests SET state=?,result=?,token=NULL,expires=NULL,updated=CURRENT_TIMESTAMP WHERE id=?',
                   (state, json.dumps(result), request))
        if state != 'done' or 'answer' in result:
            db.execute('INSERT INTO events(request,state) VALUES(?,?)', (request, state))

    @staticmethod
    def budget(db):
        cap = db.execute('SELECT cap FROM project').fetchone()[0]
        spent, reserved = db.execute('SELECT coalesce(sum(spent),0),coalesce(sum(reserved),0) FROM attempts').fetchone()
        return dict(cap=cap, spent=spent, reserved=reserved, remaining=cap-spent-reserved, units='core-seconds')
