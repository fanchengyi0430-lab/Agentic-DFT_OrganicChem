"""Admit, reconcile and account for approved plan jobs."""
import json
import sys
from uuid import UUID, uuid4, uuid5

from ..codes.gaussian16.parser import parse
from ..codes.gaussian16.inputs import endpoint_frame, final_input_rows, job_roles, make_input, route_for, xyz_rows
from ..gates import compare, evaluate, gaussian_diagnostics, verdict
from ..graph import compile_graph, readiness, GATES
from ..io import DATA, digest, encoded, publish
from .recovery import GRID_LABELS, IMAGINARY, grid_setting, recover, same_input
from . import displacement, questions
from ..search import CHECKPOINT_CLOSE, allowances, closures, constraint
from ..ledger import Ledger, unattended
from ..notices import large_files
from ..schedulers.slurm import render as slurm
from ..site import allocation, load
from ..site.onboarding import cache_policy, mark_passed, matches_binding, named
from ..transport.ssh import AccessError, SshTransport
from ..transport.helper import bill_seconds, file_hash
from ..ledger.locking import writer
import time
from ..transport.simulated import FAULTS, SimulatedTransport, checkpoint_bytes, clock

TERMINAL = ('COMPLETED', 'FAILED', 'CANCELLED')
WATCHER_ONLY = 'The watcher does this; read dft status.'


class SchedulerStatusError(ValueError):
    """This attempt's scheduler status could not be verified."""


def _recovery_choice(evidence):
    return next((item['recovery'] for item in evidence if isinstance(item, dict) and 'recovery' in item), {})


def _retry_preview(evidence):
    return next((item['retry_preview'] for item in evidence if isinstance(item, dict) and 'retry_preview' in item), {})


class LocalTransport:
    def __init__(self, sim_root):
        self.sim_root = sim_root

    @property
    def now(self):
        return time.time() if self.sim_root is None else clock(self.sim_root)

    def __getattr__(self, name):
        raise ValueError(WATCHER_ONLY)


class Controller:
    def __init__(self, root, *, readonly=False):
        self.ledger = Ledger(root)
        self.root = self.ledger.root
        with (self.ledger.reading() if readonly else self.ledger.transaction()) as db:
            self.project = db.execute('SELECT id FROM project').fetchone()[0]
            self.plan = json.loads(self.ledger.verified(db, self.root / 'plan/plan.json'))
            self.protocol = json.loads(self.ledger.verified(db, self.root / 'plan/protocol.json'))
            self.jobs = compile_graph(self.plan)
            self.live = 'site' in self.plan
            self.unattended = unattended()
            if readonly:
                return
            if self.unattended:
                self.site = json.loads(self.ledger.verified(db, self.root/'watch/site-policy.json'))
                ref = self.plan.get('site')
                fingerprint = ref['policy_sha256'] if ref else db.execute(
                    "SELECT sha256 FROM artifacts WHERE path='.sim/site.toml' ORDER BY id DESC LIMIT 1").fetchone()[0]
                if self.site.pop('policy_sha256') != fingerprint or (ref and self.site['id'] != ref['id']):
                    raise ValueError('cached site policy differs from project binding')
                self.transport = LocalTransport(None if self.live else self.root/'.sim')
            elif self.live:
                ref = self.plan['site']
                self.site = named(ref['id'])
                if not matches_binding(self.site, ref['policy_sha256']):
                    raise ValueError('site policy changed since project initialization')
                cache_policy(self.ledger, db, self.site, ref['policy_sha256'])
                self.transport = SshTransport(self.site, self.root)
            else:
                path = self.root / '.sim/site.toml'
                site_bytes = self.ledger.verified(db, path)
                self.site = load(path)
                cache_policy(self.ledger, db, self.site, digest(site_bytes))
                self.transport = SimulatedTransport(self.root / '.sim', self.project, self.site)

    def access_notice(self, db):
        q = next((q for q in questions.questions(self,db) if q['kind']=='access' and q['state']=='open'), None)
        return {'cluster_access': 'Cluster access needed since ' + (q['asked'] + ' UTC' if q['asked'] else 'an unrecorded time')} if q else {}

    def _restored(self, db, evidence):
        for q in questions.questions(self,db):
            if q['kind']=='access' and q['state']=='open':
                self.ledger.decision(db,'controller','Cluster access restored',evidence,'observed',
                    'Cluster observation succeeded.',self.project,'continue polling',supersedes=q['opening'])

    def escalate(self, exc, attempt=None, *, once=False):
        with self.ledger.transaction() as db:
            if not self.access_notice(db):
                records = self._records(db)
                roots = [k for k in self.jobs if not records.get(k,{}).get('passed')]
                detail = questions.branch(self,db,roots)
                detail.update(attempt=attempt, choices=[[questions.RESTORE,'0 additional core-hours to restore access'],
                                                        [questions.CLOSE,'0 additional core-hours']])
                questions.record(self,db,'access',str(exc),detail)
        return dict(state='ACCESS_REQUIRED', escalation=str(exc), attempt=attempt)

    def preflight(self, *, once=False):
        try:
            result = self.transport.preflight()
            with self.ledger.transaction() as db:
                self._restored(db,[])
            return result
        except AccessError as exc:
            return self.escalate(exc, once=once)

    def budget(self):
        with self.ledger.transaction() as db:
            return self.ledger.budget(db)

    def _records(self, db):
        records = {}
        for row in db.execute('SELECT * FROM attempts ORDER BY rowid'):
            record = records.setdefault(row['task'], {'count': 0})
            record['count'] += 1
            record.update(attempt=row['id'], state=row['state'], collected=bool(row['collected']),
                          passed=False, retry=False, settled=row['spent'] is not None,
                          resources=json.loads(row['identity']).get('resources', self.plan['resources']))
            ref = db.execute('SELECT disposition FROM verdict_refs WHERE attempt=?', (row['id'],)).fetchone()
            if ref:
                kind = GATES[self.jobs[row['task']]['kind']]
                gate, fingerprint = self._verdict(db, row['id'], kind)
                decision = self._lead(db, row['id'], kind)
                record.update(disposition=gate['disposition'], measurements=gate['measurements'],
                              closed=bool(decision and decision['decision'] == 'close'),
                              passed=gate['disposition'] == 'PASS' and bool(row['collected']),
                              retry=bool(decision and decision['decision'] == 'retry' and
                                         fingerprint in json.loads(decision['evidence']) and row['spent'] is not None))
                if record['retry']:
                    evidence = json.loads(decision['evidence'])
                    action = _recovery_choice(evidence)
                    record['resources'].update(action.get('resources', {}))
                    if action.get('recipe') == 'follow_imaginary' and _retry_preview(evidence).get('kind') != 'frequency_grid':
                        values, = [c['value'] for c in gate['checks'] if c['check'] == 'imaginary frequencies']
                        record.setdefault('followed_imaginary_cm1', []).append(values)
            else:
                record.pop('disposition', None)
                record.pop('measurements', None)
        for selected in displacement.selections(db):
            for key in selected['directions']:
                records[key]['displacement'] = selected
        return records

    def cost(self, key, records):
        resources = records.get(key, {}).get('resources', self.jobs[key].get('resources', self.plan['resources']))
        cores, seconds = allocation(self.site, resources)
        return cores * seconds

    def _job_states(self, db, records=None, *, project_remaining=False):
        if records is None:
            records = self._records(db)
        latest = dict(db.execute("SELECT scope,decision FROM decisions WHERE actor='reviewer' AND question='Job checkpoint' ORDER BY rowid"))
        reviews = {job for job, answer in latest.items() if answer in ('agree','proceed')}
        budget = self.ledger.budget(db)
        costs = {k:self.cost(k,records) for k in self.jobs}
        asked = questions.questions(self, db)
        ladders = allowances(self, db)
        closed, _ = closures(self, db, ladders, asked)
        states = {}
        for key, job in self.jobs.items():
            states[key] = readiness(self.jobs, key, records, reviews, budget['remaining'], costs[key])
            if states[key]=='already started' and job['kind']=='irc' and records[key]['collected']:
                states[key] = 'waiting for the other IRC direction'
            if key in closed:
                states[key] = 'closed'
            elif 'rung' in job and states[key] not in ('passed','closed','skipped','already started',displacement.REPLACED):
                states[key] = constraint(job,ladders,costs[key]) or states[key]
            if states[key] in ('ready','full reservation exceeds cap') and job['input']['type'] == 'scan_point':
                if not self._scan_choice(db, key, records[job['parent']]['attempt']):
                    states[key] = 'waiting for the lead to select a scan point'
        for q in asked:
            if q['state']=='open' and q['kind']!='cap':
                for key in q['jobs']:
                    if states[key] not in ('passed','closed','skipped',displacement.REPLACED):
                        states[key] = f"waiting for your answer to question {q['id']}"
        existing = next((q for q in asked if q['state']=='open' and q['kind']=='cap'),None)
        if not self.live or db.execute("SELECT 1 FROM decisions WHERE actor='user' AND decision='approve'").fetchone():
            questions.cap(self,db,states,costs,records,budget,existing,project_remaining)
        for q in questions.questions(self,db):
            if q['state']=='open' and q['kind']=='cap':
                for key in q['jobs']:
                    if states[key] not in ('passed','closed','skipped',displacement.REPLACED):
                        states[key] = f"waiting for your answer to question {q['id']}"
        return states

    def _scan_choice(self, db, job, parent):
        choices = db.execute("SELECT evidence FROM decisions WHERE actor='lead' AND scope=? "
                             "AND question='Select scan point' ORDER BY rowid DESC", (job,))
        for row in choices:
            attempt, digest, point = json.loads(row[0])
            if attempt == parent:
                _, fingerprint = self._verdict(db, parent, 'scan')
                if digest != fingerprint:
                    raise ValueError('scan point selection refers to different gate evidence')
                return point

    def select_scan_point(self, job, point, reason):
        definition = self.jobs[job]
        if definition['input']['type'] != 'scan_point' or not reason.strip():
            raise ValueError('a planned scan successor and written reason are required')
        with self.ledger.transaction() as db:
            parent = self._records(db).get(definition['parent'], {})
            if not parent.get('passed'):
                raise ValueError('scan must pass before selection')
            attempt = parent['attempt']
            gate, fingerprint = self._verdict(db, attempt, 'scan')
            if point not in [p['number'] for p in gate['measurements']['scan_points']]:
                raise ValueError('unknown scan point')
            previous = self._scan_choice(db, job, attempt)
            if previous and previous != point:
                raise ValueError('a scan point is already bound to this job')
            if not previous:
                self.ledger.decision(db, 'lead', 'Select scan point', [attempt, fingerprint, point],
                                     'select', reason, job, 'qualified scan geometry')
        return dict(job=job, point=point, attempt=attempt)

    def job_status(self, ready_only=False):
        with self.ledger.transaction() as db:
            records = self._records(db)
            states = self._job_states(db, records)
            if ready_only:
                waiting = {k:v for k,v in states.items() if v.startswith(('waiting for your answer','waiting for rung'))
                           or v in ('rung allowance used',questions.WAIT_SETTLEMENT)}
                return {'ready': [key for key, state in states.items() if state == 'ready'], **({'waiting':waiting} if waiting else {})}
            asked = questions.questions(self,db)
            ladders = allowances(self,db)
            closed, unresolved = closures(self, db, ladders, asked)
            assessed = {r[0] for r in db.execute("SELECT scope FROM decisions WHERE question='Assess closed step'")}
            requests = [dict(row) for row in db.execute('SELECT id,kind,target,state,result FROM requests ORDER BY id')]
            for row in requests:
                row['result'] = json.loads(row['result']) if row['result'] else None
            from ..watch.status import stopped_notice
            return {'jobs': states, 'budget': self.ledger.budget(db), **self.access_notice(db), 'requests': requests,
                    **stopped_notice(self,db,asked),
                    **({'questions':asked} if asked else {}), **({'rungs':ladders} if ladders else {}),
                    **({'closed':closed} if closed else {}),
                    **({'unresolved':[f'step {s} is unresolved: ' + ('assessment recorded' if s in assessed else
                                      'record an assessment with dft job assess') for s in sorted(unresolved)]} if unresolved else {}),
                    **({'mode':'unattended'} if self.unattended else {}),
                    'attempts': {key: {k: record[k] for k in ('count', 'attempt', 'state', 'disposition') if k in record}
                                 for key, record in records.items()}}

    def require_open_checkpoints(self, db, jobs):
        closed, _ = closures(self, db, allowances(self, db), questions.questions(self, db))
        for job in jobs:
            if job in closed:
                raise ValueError(f'{job}: checkpoint is closed')

    def close_checkpoint(self, jobs, reason):
        from ..review import checkpoint_answer_file
        if not jobs or not reason.strip():
            raise ValueError('one or more checkpoint jobs and a written reason are required')
        with self.ledger.transaction() as db:
            records = self._records(db)
            states = self._job_states(db, records)
            opened = {key:q['id'] for q in questions.questions(self, db) if q['state'] == 'open' for key in q['jobs']}
            reviews = {}
            for job in dict.fromkeys(jobs):
                if not self.jobs.get(job, {}).get('reviewer_checkpoint'):
                    raise ValueError(f'{job}: not a planned reviewer checkpoint')
                if job in records:
                    raise ValueError(f'{job}: already has an attempt')
                if states[job] in ('closed', 'skipped'):
                    raise ValueError(f'{job}: already {states[job]}')
                if job in opened:
                    raise ValueError(f'{job}: named in open question {opened[job]}')
                review = db.execute("""SELECT * FROM decisions WHERE actor='reviewer' AND question='Job checkpoint'
                                       AND scope=? ORDER BY rowid DESC LIMIT 1""", (job,)).fetchone()
                if not review:
                    raise ValueError(f'{job}: no recorded job checkpoint review')
                word = review['decision'].upper().replace('-', ' ')
                if word not in ('DISAGREE', 'CANNOT TELL'):
                    raise ValueError(f'{job}: latest job checkpoint answer is {word}')
                reviews[job] = (review, word)

            fingerprint = digest(self.ledger.verified(db, self.root/'plan/plan.json'))
            decisions, affected = [], set()
            for job, (review, word) in reviews.items():
                detail = questions.branch(self, db, [job])
                affected.update(detail['jobs'])
                detail.update(review=review['id'], plan_sha256=fingerprint,
                              answer_file=checkpoint_answer_file(self, db, review))
                effect = f"closed by the lead after the reviewer's {word} at the checkpoint of {job}"
                decisions.append(self.ledger.decision(db, 'lead', CHECKPOINT_CLOSE, [detail], 'close',
                                                      reason.strip(), job, effect))
            self._withdraw_closed_requests(db, affected)
            return dict(decisions=decisions)

    def _withdraw_closed_requests(self, db, affected):
        for row in db.execute("SELECT * FROM requests WHERE state IN ('pending','launched') AND result IS NULL").fetchall():
            targets = [row['target']]
            if row['kind'] == 'review':
                manifest = self.ledger.verified(db, self.root/row['target']/'manifest.json')
                targets = json.loads(manifest)['jobs']
            if stopped := affected.intersection(targets):
                self.ledger.finish_request(db, row['id'], 'refused', dict(reason='Checkpoint closed: ' + ', '.join(sorted(stopped))))

    def review_checkpoint(self, job, reason):
        from ..review import answer_word
        answer = answer_word(reason)
        if not self.jobs[job].get('reviewer_checkpoint'):
            raise ValueError('planned reviewer checkpoint and reason required')
        with self.ledger.transaction() as db:
            self.require_open_checkpoints(db, [job])
            prior = db.execute("SELECT 1 FROM decisions WHERE actor='reviewer' AND question='Job checkpoint' AND scope=?", (job,)).fetchone()
            if not prior and self._job_states(db)[job] != 'waiting for reviewer checkpoint':
                raise ValueError('checkpoint is not due')
            decision = self.ledger.decision(db, 'reviewer', 'Job checkpoint',
                [digest(self.ledger.verified(db, self.root / 'plan/plan.json'))], answer, reason, job, 'parent qualified')
        return {'decision': decision}

    @staticmethod
    def _attempts(db, task):
        return db.execute('SELECT * FROM attempts WHERE task=? ORDER BY rowid', (task,)).fetchall()

    @staticmethod
    def _qualified_parent(db, job):
        row = db.execute("""SELECT a.id FROM attempts a JOIN verdict_refs v ON v.attempt=a.id
                WHERE a.task=? AND v.disposition='PASS' AND a.collected=1 ORDER BY a.rowid DESC LIMIT 1""",
                (job,)).fetchone()
        if not row:
            raise ValueError('job requires a qualified parent')
        return row[0]

    def _irc_endpoint(self, db, gate, side):
        endpoint, = [s for s in gate['measurements']['sides'] if s['side'] == side]
        attempt = endpoint['attempt']
        job, = db.execute('SELECT task FROM attempts WHERE id=?', (attempt,)).fetchone()
        if self._qualified_parent(db, job) != attempt:
            raise ValueError('qualified parent changed; a new input is needed')
        raw = self.ledger.verified(db, self.root / 'runs' / attempt / 'output.log')
        frame = endpoint_frame(raw, endpoint)
        return dict(attempt=attempt, job=job, side=side, frame_line=frame['line']), frame['rows']

    def _settled_elapsed(self, db, row):
        if row['spent'] is None or row['reserved']:
            raise ValueError('retry requires a terminal, settled attempt')
        if self.live or db.execute("SELECT 1 FROM artifacts WHERE attempt=? AND role='scheduler-accounting'",
                                   (row['id'],)).fetchone():
            receipt = self.root/'runs'/row['id']/'accounting.json'
            return json.loads(self.ledger.verified(db, receipt))['elapsed_seconds']
        # Simulations settled before receipts were introduced retain the elapsed seconds in the scheduler.
        accounting = self.transport.status(json.loads(row['identity']))['accounting']
        return accounting['elapsed'] if accounting else None

    def prepare_wake(self, db):
        # Older simulators kept elapsed time only in the scheduler. Pin it before a local-only retry.
        if not self.live:
            rows = db.execute("""SELECT a.* FROM attempts a JOIN verdict_refs v ON v.attempt=a.id
                WHERE v.disposition='HOLD' AND a.spent IS NOT NULL AND NOT EXISTS
                (SELECT 1 FROM artifacts f WHERE f.attempt=a.id AND f.role='scheduler-accounting')""")
            for row in rows.fetchall():
                status = self.transport.status(json.loads(row['identity']))
                self._account(db, row, status, legacy=True)

    def _package(self, db, key, count, *, proposed=None):
        job = self.jobs[key]
        attempts = self._attempts(db, key)
        last = attempts[-1] if count and attempts else None
        lead = self._lead(db, last['id'], GATES[job['kind']]) if last else None
        retry = proposed is not None or (lead and lead['decision'] == 'retry')
        evidence = proposed if proposed is not None else (json.loads(lead['evidence']) if retry else [])
        preview = None
        action = _recovery_choice(evidence)
        resubmit = action.get('recipe') == 'resubmit'
        resources = job.get('resources', self.plan['resources'])
        parent = parent_hash = None
        parent_raw = b''
        parent_gate = {}
        selected = displacement.for_end(db, self.jobs, key)
        if job.get('parent'):
            parent_job = selected['ts_job'] if selected else job['parent']
            parent = self._qualified_parent(db, parent_job)
            if selected and parent != selected['ts_attempt']:
                raise ValueError('displaced transition-state attempt changed')
            parent_gate, parent_hash = self._verdict(db, parent, GATES[self.jobs[parent_job]['kind']])
            parent_raw = self.ledger.verified(db, self.root / 'runs' / parent / 'output.log')
        source = job['input']
        rows = None
        if selected:
            _, rows = displacement.endpoint(selected, parent_raw, source['side'])
        elif source['type'] == 'irc_end':
            origin, rows = self._irc_endpoint(db, parent_gate, source['side'])
            parent = origin['attempt']
            _, parent_hash = self._verdict(db, parent, 'irc')
        if resubmit and (parent, parent_hash) != (last['parent'], last['parent_hash']):
            raise ValueError('qualified parent changed; a new input is needed')
        checkpoint = None
        if source['type'] == 'checkpoint':
            if self.live:
                inventory = json.loads(self.ledger.verified(db, self.root/'runs'/parent/'inventory.json'))
                checkpoint = inventory['output.chk']['sha256']
            elif self.unattended:
                checkpoint = digest(checkpoint_bytes(parent))
            else:
                checkpoint = self.transport.checkpoint_hash(parent)
            if resubmit and checkpoint != json.loads(last['identity'])['parent_checkpoint_sha256']:
                raise ValueError('qualified parent changed; a new input is needed')
        if source['type'] == 'file' and not resubmit:
            rows = xyz_rows(self.ledger.verified(db, self.root / 'inputs' / source['file']))
        elif source['type'] == 'parent' and not resubmit:
            rows = final_input_rows(parent_raw)
        elif source['type'] == 'scan_point' and not resubmit:
            choice = self._scan_choice(db, key, parent)
            if not choice:
                raise ValueError('waiting for the lead to select a scan point')
            point, = [p for p in parent_gate['measurements']['scan_points'] if p['number'] == choice]
            from ..codes.gaussian16.parser import extract
            rows = extract(parent_raw, point['frame_line'])
        roles = job_roles(job, self.plan, key)
        attempt = uuid5(UUID(self.project), key + '/' + str(count + 1)).hex
        route = route_for(job, self.protocol, self.plan)
        title = 'Ethylene pilot ' + key if self.plan.get('pilot') == 'ethylene' else 'DFT ' + key
        from_file = source['type'] == 'file'
        data = None
        if retry:
            gate, fingerprint = self._verdict(db, last['id'], GATES[job['kind']])
            previous = self.root / 'runs' / last['id']
            prior = self.ledger.verified(db, previous / 'input.gjf')
            identity = json.loads(last['identity'])
            if gate['disposition'] == 'RETRY' or action:
                if not action or fingerprint not in evidence:
                    raise ValueError('retry has no bound recovery decision')
                history, raw, elapsed = [], b'', None
                if resubmit:
                    elapsed = self._settled_elapsed(db, last)
                else:
                    for row in attempts[:-1]:
                        decision = self._lead(db, row['id'], GATES[job['kind']])
                        prior_action = _recovery_choice(json.loads(decision['evidence'])) if decision else {}
                        history.append(prior_action.get('recipe'))
                    earlier = action.get('source_attempt', last['id'])
                    if earlier not in [a['id'] for a in attempts]:
                        raise ValueError('geometry source must be an attempt of this job')
                    raw = self.ledger.verified(db, self.root / 'runs' / earlier / 'output.log')
                    lines = prior.decode('ascii').splitlines(keepends=True)
                    route = next(line.rstrip('\r\n') for line in lines if line.startswith('#'))
                recovery = json.loads(self.ledger.verified(db, self.root / 'plan/recovery.json'))
                previous_energy = None
                if action['recipe'] in IMAGINARY and history and history[-1] in IMAGINARY:
                    prior_gate, _ = self._verdict(db, attempts[-2]['id'], GATES[job['kind']])
                    previous_energy = prior_gate['measurements'].get('energy_hartree')
                route, rows, resources, preview = recover(recovery, job, gate, action, history, raw, route, rows,
                    identity.get('resources', resources), job.get('resource_ceiling', resources),
                    elapsed=elapsed, previous_energy=previous_energy)
                if resubmit:
                    data = prior
                elif recovery['recipes'][action['recipe']]['source'] == 'plan':
                    # Resource-only decisions retain the geometry and route of the failed attempt.
                    for i, line in enumerate(lines):
                        if line.startswith('%nprocshared='):
                            lines[i] = '%%nprocshared=%d\n' % resources['cores']
                        if line.startswith('%mem='):
                            lines[i] = '%%mem=%dGB\n' % resources['gaussian_gb']
                    data = ''.join(lines).encode('ascii')
                else:
                    from_file = False
            else:
                # A scheduler-only ethylene repeat uses the submitted input and allocation.
                data = prior
                resources = identity.get('resources', resources)
        if data is None:
            limits = None
            if job['kind'].startswith('constrained'):
                limits = json.loads(self.ledger.verified(db, self.root / 'plan/geometry-preparation.json'))
            data = make_input(job, self.plan, self.protocol, roles=roles, rows=rows, resources=resources,
                              from_file=from_file, route=route, title=title, limits=limits)
        package = {'input.gjf': data, 'job.slurm': slurm(self.site, resources, attempt if self.live else None)}
        return attempt, parent, parent_hash, checkpoint, resources, package, preview

    def show_job(self, key):
        preview = None
        with self.ledger.transaction() as db:
            attempts = self._attempts(db, key)
            kind = GATES[self.jobs[key]['kind']]
            if attempts and not self._retry_allowed(db, attempts[-1], len(attempts), kind):
                attempt = attempts[-1]['id']
                folder = self.root / 'runs' / attempt
                package = {name: self.ledger.verified(db, folder / name) for name in ('input.gjf', 'job.slurm')}
            else:
                attempt, _, _, _, _, package, preview = self._package(db, key, len(attempts))
        return {'job': key, 'attempt': attempt, **({'retry_preview': preview} if preview else {}),
                **{name:data.decode('ascii') for name,data in package.items()}}

    @staticmethod
    def _at_running_limit(db, limit):
        # A submitted or uncertain identity may already occupy a scheduler slot.
        return limit is not None and db.execute(
            "SELECT count(*) FROM attempts WHERE state NOT IN ('COMPLETED','FAILED','CANCELLED')").fetchone()[0] >= limit

    def submit(self, task, faults=(), *, initial_only=False, request=None, max_running=None):
        if faults and self.unattended:
            raise ValueError('simulation faults require an attended submission')
        if set(faults) - FAULTS:
            raise ValueError('unsupported task or fault')
        if max_running is not None:
            with self.ledger.transaction() as db:
                if self._at_running_limit(db, max_running):
                    return dict(deferred='running limit')
        if self.live:
            if faults:
                raise ValueError('scripted faults are simulator only')
            with self.ledger.transaction() as db:
                from ..project import confirmation
                plan = self.ledger.verified(db, self.root / 'plan/plan.json')
                consent = self.ledger.verified(db, self.root / 'plan/approval.txt')
                if (consent.decode('utf-8-sig').strip() != confirmation(self.project, plan)
                        or not db.execute("SELECT 1 FROM decisions WHERE actor='user' AND decision='approve' AND scope=?",
                                          (self.project,)).fetchone()):
                    raise ValueError('pilot requires user approval')
        if not self.unattended:
            check = self.preflight(once=initial_only or request is not None)
            if 'escalation' in check:
                return check
        with self.ledger.transaction() as db:
            if self._at_running_limit(db, max_running):
                return dict(deferred='running limit')
            # A lead can withdraw a retry after the watcher reads its dispatch list.
            if request is not None and not db.execute(
                    "SELECT 1 FROM requests WHERE id=? AND state='pending' AND result IS NULL", (request['id'],)).fetchone():
                return dict(deferred='request already settled')
            if task not in self.jobs:
                raise ValueError('unknown plan job')
            job = self.jobs[task]
            kind = GATES[job['kind']]
            attempts = self._attempts(db, task)
            existing = attempts[-1] if attempts else None
            if existing and (initial_only or not self._retry_allowed(db, existing, len(attempts), kind)):
                if not self.unattended and request is None:
                    return dict(attempt=existing['id'], state=existing['state'], reused=True)
            state = self._job_states(db)[task]
            if state != 'ready':
                if initial_only or (request is not None and state == questions.WAIT_SETTLEMENT):
                    return dict(deferred=state)
                if state.startswith('waiting for your answer'):
                    db.commit()  # Keep the question and wake event even when this admission is refused.
                raise ValueError(state)
            attempt, parent, parent_hash, checkpoint, r, package, preview = self._package(db, task, len(attempts))
            if self.live and preview and preview['kind'] in GRID_LABELS:
                from ..transport.helper import validate_input
                try:
                    validate_input(package['input.gjf'], kind, r)
                except ValueError as exc:
                    raise ValueError(f'The cluster helper cannot admit this grid recovery: {exc}') from exc
            cores, seconds = allocation(self.site, r)
            reservation = cores * seconds
            if reservation > self.ledger.budget(db)['remaining']:
                raise ValueError('full reservation exceeds cap')
            files = {key: digest(value) for key, value in package.items()}
            identity = dict(project=self.project, attempt=attempt, intent=uuid4().hex, site=self.site['id'],
                            account=self.site.get('account'), owner=self.site['user'], workdir=f'jobs/{attempt}',
                            task=kind, cores=cores, seconds=seconds, files=files)
            if job['input']['type'] == 'checkpoint':
                identity['parent_attempt'] = parent
                identity['parent_checkpoint_sha256'] = checkpoint
            identity['resources'] = r
            replay = None
            if not self.live:
                base = self.root / '.sim/replay'
                for log in (base / (task + '.' + str(len(attempts)+1) + '.log'), base / (task+'.log')):
                    if log.is_file():
                        replay = self.ledger.verified(db, log)
                        break
                if replay is None and self.plan.get('pilot') != 'ethylene':
                    raise ValueError('simulated job requires a pinned replay log: ' + task)
            plan_hash = digest(self.ledger.verified(db, self.root / 'plan/plan.json'))
            if self.unattended:
                key = self.ledger.request(db, 'submit', task, expected_attempt=attempt)
                return dict(request=key, message=f'The watcher will submit job {task} at its next check, normally within a minute.')
            if request is not None:
                if request['expected_attempt'] != attempt:
                    raise ValueError('the requested attempt has already been admitted')
                db.execute('UPDATE requests SET result=?,updated=CURRENT_TIMESTAMP WHERE id=?',
                           (json.dumps(dict(attempt=attempt)), request['id']))
            db.execute("""INSERT INTO attempts(id,task,identity,state,reserved,parent,plan_hash,package_hash,parent_hash)
                       VALUES(?,?,?,'INTENT',?,?,?,?,?)""",
                       (attempt, task, json.dumps(identity), reservation, parent, plan_hash, digest(encoded(files)), parent_hash))
            folder = self.root / 'runs' / attempt
            for key, data in package.items():
                publish(folder / key, data)
                self.ledger.artifact(db, folder / key, 'rendered-input', attempt, archive=True)
            self._job_states(db)  # Other ready branches now see this attempt's full reservation.
        try:
            reply = self.transport.submit(identity, package, faults=faults, **({'replay': replay} if replay is not None else {}))
        except AccessError as exc:
            return self.escalate(exc, attempt, once=initial_only or request is not None)
        except (OSError, TimeoutError):
            reply = dict(state='UNCERTAIN', scheduler_id=None)
        with self.ledger.transaction() as db:
            db.execute("UPDATE attempts SET state=?,scheduler_id=? WHERE id=? AND state='INTENT'",
                       (reply['state'], reply['scheduler_id'], attempt))
        return dict(attempt=attempt, state=reply['state'], reused=False)

    def _pilot(self, db):
        return json.loads(self.ledger.verified(db, self.root / 'plan/pilot.json'))

    def _retry_allowed(self, db, row, count, kind):
        decision = self._lead(db, row['id'], kind)
        if not decision or decision['decision'] != 'retry':
            return False
        if row['state'] not in TERMINAL or row['spent'] is None or row['reserved']:
            raise ValueError('retry requires a terminal, settled attempt')
        if count >= self.jobs[row['task']].get('max_attempts', 3):
            raise ValueError('task attempt limit reached')
        gate, fingerprint = self._verdict(db, row['id'], kind)
        if gate['disposition'] == 'PASS' or fingerprint not in json.loads(decision['evidence']):
            raise ValueError('retry decision does not match the failed verdict')
        return True

    @staticmethod
    def _lead(db, attempt, gate):
        return db.execute("SELECT * FROM decisions WHERE actor='lead' AND scope=? AND question=? ORDER BY rowid DESC LIMIT 1",
                          (attempt, 'Review ' + gate)).fetchone()

    def _verdict(self, db, attempt, gate):
        table = 'comparison_refs' if gate == 'comparison' else 'verdict_refs'
        row = db.execute(f"""SELECT f.path,f.sha256,v.disposition FROM {table} v JOIN artifacts f ON f.id=v.artifact
                             WHERE v.attempt=?""", (attempt,)).fetchone()
        if not row:
            raise ValueError('no recorded verdict for that attempt')
        raw = self.ledger.verified(db, self.root / row['path'])
        checked = json.loads(raw)
        if (checked['gate'] != gate or checked['disposition'] != row['disposition']
                or digest(raw) != row['sha256']):
            raise ValueError('verdict does not match the requested gate or evidence')
        return checked, row['sha256']

    def decide(self, attempt, gate, kind, reason, recovery=None):
        reason = reason.strip()
        if not reason:
            raise ValueError('a written reason is required; name the cause of an explained difference')
        with self.ledger.transaction() as db:
            checked, fingerprint = self._verdict(db, attempt, gate)
            if gate == 'irc':
                task = db.execute('SELECT task FROM attempts WHERE id=?', (attempt,)).fetchone()[0]
                if kind == 'retry' and isinstance(recovery, dict) and recovery.get('recipe') == 'displaced_ends':
                    return displacement.select(self, db, attempt, task, recovery, reason)
                if any(task in s['directions'] for s in displacement.selections(db)):
                    raise ValueError('IRC direction has been replaced by displacement')
            allowed = {'close', 'explained-difference'} if gate == 'comparison' else {'close', 'retry'}
            if checked['disposition'] == 'PASS' or kind not in allowed:
                raise ValueError('decision kind does not apply to this verdict')
            if kind == 'explained-difference' and not any(
                    reason_code.startswith('pilot_difference_') for reason_code in checked['reasons']):
                raise ValueError('no measured difference outside tolerance to explain')
            evidence = [fingerprint]
            # Project initialization reserves the ethylene pilot ID for the bundled plan.
            scheduler_repeat = (self.plan.get('pilot') == 'ethylene' and checked['disposition'] == 'HOLD'
                                and recovery is None and checked['reasons']
                                and all(code.startswith('scheduler_') for code in checked['reasons']))
            if kind == 'retry' and not scheduler_repeat:
                if recovery is not None and not isinstance(recovery, dict):
                    raise ValueError('recovery selection must be a JSON object')
                choice = dict(recovery or {})
                if checked['disposition'] == 'RETRY':
                    choice.setdefault('recipe', checked['retry_code'])
                elif checked['disposition'] != 'HOLD' or not choice.get('recipe'):
                    raise ValueError('retry requires a RETRY verdict or an eligible recipe for a HOLD')
                if not isinstance(choice['recipe'], str) or set(choice) - {'recipe','step','source_attempt','resources'}:
                    raise ValueError('unsupported recovery selection')
                recipe_file = self.root / 'plan/recovery.json'
                if ('jobs' not in self.plan and self.plan.get('pilot') == 'ethylene'
                        and not db.execute('SELECT 1 FROM artifacts WHERE path=?', ('plan/recovery.json',)).fetchone()):
                    # Older ethylene projects predate the recovery table. Pin it at the first lead decision.
                    publish(recipe_file, (DATA / 'references/recovery.json').read_bytes())
                    self.ledger.artifact(db, recipe_file, 'recovery-rules', archive=True)
                evidence.extend([digest(self.ledger.verified(db, recipe_file)), {'recovery': choice}])
            for item in db.execute("""SELECT path FROM artifacts WHERE attempt=?
                      AND role IN ('raw-output','remote-inventory','scheduler-accounting','rendered-input')
                      AND path NOT LIKE '%.chk' ORDER BY id""", (attempt,)):
                evidence.append(digest(self.ledger.verified(db, self.root / item['path'])))
            if gate != 'comparison':
                evidence.append(digest(self.ledger.verified(db, self.root / 'plan/rules' / (gate + '.json'))))
            if gate == 'comparison':
                evidence.append(digest(self.ledger.verified(db, self.root / 'plan/pilot.json')))
                evidence.append(self._verdict(db, attempt, 'minimum')[1])
            previous = self._lead(db, attempt, gate)
            task = db.execute('SELECT task FROM attempts WHERE id=?', (attempt,)).fetchone()[0]
            attempts = self._attempts(db, task)
            pending_close = (previous and previous['decision'] == 'retry' and kind == 'close'
                             and attempts[-1]['id'] == attempt)
            preview = None
            if previous and previous['decision'] != 'withdraw' and not pending_close:
                prior = json.loads(previous['evidence'])
                preview = _retry_preview(prior)
                if preview:
                    evidence.append(dict(retry_preview=preview))
                if (previous['decision'], previous['reason'], prior) != (kind, reason, evidence):
                    raise ValueError('a lead decision is already recorded for this verdict')
                key = previous['id']
            else:
                successor = {'retry': 'settled predecessor, attempt limit and full reservation',
                             'close': 'branch closed', 'explained-difference': 'minimum must pass'}[kind]
                if kind == 'retry' and not scheduler_repeat:
                    if attempts[-1]['id'] != attempt:
                        raise ValueError('retry requires the latest attempt of the job')
                    # A bad step, missing source or impossible allocation rolls back the decision.
                    _, _, _, checkpoint, resources, package, preview = self._package(db, task, len(attempts), proposed=evidence)
                    allocation(self.site, resources)
                    if choice['recipe'] != 'resubmit':
                        self._check_repeat(db, attempts, checkpoint, resources, package['input.gjf'])
                    if preview:
                        evidence.append(dict(retry_preview=preview))
                key = self.ledger.decision(db, 'lead', 'Review ' + gate, evidence, kind, reason, attempt, successor,
                                           supersedes=previous['id'] if previous else None)
                if pending_close:
                    self._cancel_retry_request(db, task)
                if kind == 'retry' and not scheduler_repeat:
                    if checked['disposition'] == 'HOLD':
                        self._retry_allowed(db, attempts[-1], len(attempts), gate)
                    elif preview and len(attempts) >= self.jobs[task].get('max_attempts', 3):
                        raise ValueError('task attempt limit reached')
                    self._job_states(db)
        return dict(decision=key, attempt=attempt, verdict=gate, kind=kind,
                    **({'retry_preview': preview} if preview else {}), **self._acceptance(attempt))

    def _check_repeat(self, db, attempts, checkpoint, resources, deck):
        for ordinal, row in reversed(list(enumerate(attempts, 1))):
            identity = json.loads(row['identity'])
            if checkpoint != identity.get('parent_checkpoint_sha256'):
                continue
            if not db.execute("SELECT 1 FROM verdict_refs WHERE attempt=? AND disposition!='PASS'", (row['id'],)).fetchone():
                continue
            prior = self.ledger.verified(db, self.root/'runs'/row['id']/'input.gjf')
            if same_input(prior, deck):
                if ordinal == len(attempts) and resources != identity.get('resources', self.plan['resources']):
                    return  # Only the allocation changed.
                raise ValueError(f"The retry repeats attempt {ordinal} ({row['id']}) and would fail the same way.")

    def _cancel_retry_request(self, db, job):
        row = db.execute("SELECT id FROM requests WHERE kind='submit' AND target=? AND state='pending' AND result IS NULL",
                         (job,)).fetchone()
        if row:
            self.ledger.finish_request(db, row['id'], 'refused', dict(reason='The recorded retry was withdrawn.'))

    def pilot_result(self, db, attempt):
        row = db.execute('SELECT disposition FROM comparison_refs WHERE attempt=?', (attempt,)).fetchone()
        if not row:
            return {}
        comparison, fingerprint = self._verdict(db, attempt, 'comparison')
        minimum, _ = self._verdict(db, attempt, 'minimum')
        status = comparison['disposition']
        lead = self._lead(db, attempt, 'comparison')
        if (status == 'HOLD' and lead and lead['decision'] == 'explained-difference'
                and fingerprint in json.loads(lead['evidence'])):
            status = 'explained difference'
        return dict(comparison=comparison['disposition'], comparison_status=status,
                    pilot_accepted=minimum['disposition'] == 'PASS' and status in ('PASS', 'explained difference'))

    def sync_site_status(self):
        # Replay a committed verdict/decision if publication to the separate site folder was interrupted.
        if self.live and self.site['pilot_status'] != 'passed':
            with self.ledger.transaction() as db:
                row = db.execute("""SELECT a.id FROM attempts a JOIN verdict_refs v ON v.attempt=a.id
                                    JOIN comparison_refs c ON c.attempt=a.id
                                    WHERE a.task='minimum' AND v.disposition='PASS'""").fetchone()
            if row:
                self._acceptance(row[0])

    def _acceptance(self, attempt):
        with self.ledger.transaction() as db:
            result = self.pilot_result(db, attempt)
        if self.live and not self.unattended and result.get('pilot_accepted'):
            mark_passed(self.site)
        return result

    def _account(self, db, row, status, *, legacy=False):
        accounting = status['accounting']
        if accounting is None or (row['spent'] is not None and not legacy):
            return
        identity = json.loads(row['identity'])
        elapsed = bill_seconds(self.site, accounting['elapsed'])
        unit = self.site['cores_per_unit']
        billable_cores = ((accounting['cores'] + unit - 1) // unit) * unit
        if not 0 < billable_cores <= identity['cores'] or not 0 <= elapsed <= identity['seconds']:
            raise ValueError('accounting outside reserved envelope')
        actual = billable_cores * elapsed
        if legacy and actual != row['spent']:
            raise ValueError('simulator accounting differs from settled cost')
        path = self.root / 'runs' / row['id'] / 'accounting.json'
        publish(path, encoded(dict(scheduler_id=status['scheduler_id'], state=status['state'],
                                   allocated_cores=accounting['cores'], elapsed_seconds=accounting['elapsed'],
                                   billable_cores=billable_cores, rounded_seconds=elapsed, core_seconds=actual)))
        self.ledger.artifact(db, path, 'scheduler-accounting', row['id'], archive=True)
        db.execute('UPDATE attempts SET reserved=0,spent=? WHERE id=?', (actual, row['id']))
        if not legacy:
            self._job_states(db, project_remaining=True)

    def poll(self, attempt, *, tick=False, unverified_peers=()):
        token = self.ledger.claim(attempt)
        if not token:
            with self.ledger.transaction() as db:
                if not db.execute('SELECT 1 FROM attempts WHERE id=?', (attempt,)).fetchone():
                    raise ValueError('unknown attempt')
            return {'attempt': attempt, 'state': 'BUSY'}
        try:
            result = self._observe(attempt, token, unverified_peers)
            if 'verdict' in result:
                result.update(self._acceptance(attempt))
            return result
        except AccessError as exc:
            return self.escalate(exc, attempt, once=tick)
        finally:
            with self.ledger.transaction() as db:
                db.execute('UPDATE attempts SET claim=NULL,expires=NULL WHERE id=? AND claim=?', (attempt, token))

    def _observe(self, attempt, token, unverified_peers):
        with self.ledger.transaction() as db:
            row = self.ledger.require_claim(db, attempt, token)
        identity = json.loads(row['identity'])
        try:
            status = self.transport.status(identity)
        except ValueError as exc:
            raise SchedulerStatusError(str(exc)) from exc
        if row['scheduler_id'] and row['scheduler_id'] != status['scheduler_id']:
            raise SchedulerStatusError('scheduler identity conflict')
        state = status['state']
        result = dict(attempt=attempt, state=state)
        with self.ledger.transaction() as db:
            row = self.ledger.require_claim(db, attempt, token)
            self._restored(db,[attempt])
            db.execute('UPDATE attempts SET state=?,scheduler_id=? WHERE id=?', (state, status['scheduler_id'], attempt))
            done = db.execute('SELECT disposition FROM verdict_refs WHERE attempt=?', (attempt,)).fetchone()
            if done or state not in TERMINAL:
                self._account(db, row, status)
                return dict(result, verdict=done[0]) if done else result
        try:
            return self._collect_verdict(attempt, token, row, identity, status, unverified_peers)
        finally:
            # Collection can be interrupted or await a paired IRC. Settle available accounting even then.
            if status['accounting'] is not None and row['spent'] is None:
                with self.ledger.transaction() as db:
                    self._account(db, self.ledger.require_claim(db,attempt,token), status)

    def _collect_verdict(self, attempt, token, row, identity, status, unverified_peers):
        state = status['state']
        result = dict(attempt=attempt, state=state)
        output = self.root / 'runs' / attempt / 'output.log'
        if not row['collected']:
            try:
                def renew():
                    with self.ledger.transaction() as db:
                        self.ledger.require_claim(db, attempt, token)
                        db.execute('UPDATE attempts SET expires=? WHERE id=?', (time.time()+300, attempt))
                with writer(output.parent) as acquired:
                    if not acquired:
                        return dict(result, collection='pending')
                    renew()
                    inventory = self.transport.collect(identity, output.parent, self.plan['outputs']['archive_raw'],
                                                       lambda items: self.before_transfer(attempt, items), renew)
            except AccessError:
                raise
            except OSError:
                with self.ledger.transaction() as db:
                    self.ledger.require_claim(db, attempt, token)
                    db.execute('INSERT OR IGNORE INTO events(attempt,state) VALUES(?,?)', (attempt, state))
                return dict(result, collection='pending')
            with self.ledger.transaction() as db:
                self.ledger.require_claim(db, attempt, token)
                if self.live:
                    manifest = output.with_name('inventory.json')
                    publish(manifest, encoded(inventory))
                    self.ledger.artifact(db, manifest, 'remote-inventory', attempt)
                for name, item in inventory.items():
                    artifact = output.with_name(name)
                    if name == 'output.chk' and not self.plan['outputs']['archive_raw']:
                        continue
                    ref = self.ledger.artifact(db, artifact, 'raw-output', attempt,
                                               archive=self.plan['outputs']['archive_raw'])
                    stored = db.execute('SELECT sha256,size FROM artifacts WHERE id=?', (ref,)).fetchone()
                    if tuple(stored) != (item['sha256'], item['size']):
                        raise ValueError('collected file differs from manifest')
                db.execute('UPDATE attempts SET collected=1 WHERE id=?', (attempt,))
        with self.ledger.transaction() as db:
            row = self.ledger.require_claim(db, attempt, token)
            # The other direction may have qualified this attempt since collection.
            done = db.execute('SELECT disposition FROM verdict_refs WHERE attempt=?', (attempt,)).fetchone()
            if done:
                return dict(result, verdict=done[0])
            peers = []
            computed = self._evaluate_attempt(db,row,self.root/'plan/rules',peers,unverified_peers=unverified_peers)
            if computed is None:
                return dict(result, qualification='waiting for the other IRC direction')
            for peer, checked, path, raw in peers:
                self._record_verdict(db,peer,self._scheduler_verdict(peer,checked,path),path,raw)
            disposition = self._record_verdict(db,row,*computed)
            self._account(db, row, status)
        return dict(result, verdict=disposition)

    def _evaluate_attempt(self, db, row, rules, peers, directions=None, *, unverified_peers=(), displaced_side=False):
        attempt, state = row['id'], row['state']
        output = self.root/'runs'/attempt/'output.log'
        evidence_path = output if state == 'COMPLETED' or output.exists() else output.with_name('inventory.json')
        raw = self.ledger.verified(db, evidence_path)
        rendered = self.ledger.verified(db, output.with_name('input.gjf'))
        parent_raw = None
        job = self.jobs[row['task']]
        selected = displacement.for_end(db, self.jobs, row['task'])
        if row['parent']:
            parent_job = selected['ts_job'] if selected else job['parent']
            gate, parent_hash = self._verdict(db, row['parent'], GATES[self.jobs[parent_job]['kind']])
            if gate['disposition'] != 'PASS' or row['parent_hash'] != parent_hash:
                raise ValueError('qualified parent changed')
            parent_raw = self.ledger.verified(db, self.root / 'runs' / row['parent'] / 'output.log')
        kind = GATES[job['kind']]
        if state == 'COMPLETED' or (state == 'FAILED' and output.is_file()):
            dependencies = ('covalent_radii', 'stereo') if kind == 'minimum' else (('stereo',) if kind in ('transition_state','constrained') else ())
            pinned = rules == self.root/'plan/rules'
            if pinned and kind == 'stability':
                self.ledger.verified(db, self.root / 'plan/recovery.json')
            if kind == 'scan':
                dependencies = ('minimum', 'covalent_radii')
            if pinned and next(s['multiplicity'] for s in self.plan['species'] if s['id'] == job['species']) > 1:
                self.ledger.verified(db, rules / 'spin.json')
            for name in (kind, 'log_consistency', *dependencies):
                path = rules / (name + '.json')
                if pinned and (path.exists() or db.execute('SELECT 1 FROM artifacts WHERE path=?',('plan/rules/'+path.name,)).fetchone()):
                    raw_rule = self.ledger.verified(db, path)
                    if name == kind == 'minimum':
                        minimum = json.loads(raw_rule)
                        if minimum['revision'] >= 3 and 'bonded_definition' in minimum:
                            self.ledger.verified(db, rules / minimum['bonded_definition']['radii'])
            options = dict(input_bytes=rendered, parent_raw=parent_raw, parent_attempt=row['parent'],
                           roles=job_roles(job,self.plan,row['task']), gate_dir=rules)
            if kind == 'irc':
                checked = self._irc_verdict(db, row, raw, parent_raw, options, peers, directions, unverified_peers)
                if checked is None:
                    return None
            else:
                checked = evaluate(kind, raw, self.plan, self.protocol, **options)
            if checked['disposition'] == 'PASS' and job.get('same_as'):
                self._reference_identity(db, row['task'], raw, checked, rules)
        else:
            checked = dict(verdict(kind, 'HOLD', ['scheduler_' + state.lower()]),
                           checks=[dict(check='scheduler state', ok=False, value=state, limit='COMPLETED')])
        origin = None
        if selected:
            origin, _ = displacement.endpoint(selected, parent_raw, job['input']['side'])
        elif job['input']['type'] == 'irc_end':
            origin, _ = self._irc_endpoint(db, gate, job['input']['side'])
        if job['kind'] == 'min':
            prior_row = db.execute('SELECT id FROM attempts WHERE task=? AND rowid<(SELECT rowid FROM attempts WHERE id=?) '
                                   'ORDER BY rowid DESC LIMIT 1',(row['task'],attempt)).fetchone()
            if prior_row:
                previous = prior_row['id']
                lead = self._lead(db, previous, kind)
                evidence = json.loads(lead['evidence']) if lead else []
                action = _recovery_choice(evidence)
                rung = _retry_preview(evidence).get('kind')
                if action.get('recipe') == 'follow_imaginary' or rung:
                    origin = dict(attempt=previous, job=row['task'], recipe=action['recipe'])
                    if rung in GRID_LABELS:
                        origin['grid_rung'] = rung
                elif action.get('recipe') in ('resubmit','memory','disk'):
                    prior, _ = self._verdict(db, previous, kind)
                    source = prior['measurements'].get('geometry_source', {})
                    if source.get('recipe') in IMAGINARY:
                        origin = source
        if displaced_side and state == 'FAILED' and kind == 'irc' and displacement.completed_corrector_stop(checked):
            # The IRC gate accepts this precise l123 stop after sufficient completed points.
            # Keep its one-side HOLD and the scheduler outcome when the lead replaces the pair.
            checked['measurements']['displaced_side_corrector_stop'] = True
        else:
            checked = self._scheduler_verdict(row,checked,evidence_path)
        if (job['kind'] == 'min' and prior_row and checked['disposition'] == 'PASS'
                and db.execute("SELECT 1 FROM artifacts WHERE path='plan/recovery.json'").fetchone()):
            table = json.loads(self.ledger.verified(db, self.root/'plan/recovery.json'))
            route = next(line for line in rendered.decode('ascii').splitlines() if line.startswith('#'))
            grid = grid_setting(route, table['routes'])
            if grid:
                checked['measurements']['recovery_grid'] = GRID_LABELS[grid]
        if origin:
            checked['measurements'].update(parent_attempt=row['parent'], geometry_source=origin)
        return checked,evidence_path,raw

    @staticmethod
    def _scheduler_verdict(row, checked, evidence_path):
        attempt, state, kind = row['id'], row['state'], checked['gate']
        if (state == 'FAILED' and evidence_path.name == 'output.log' and checked['disposition'] != 'RETRY'
                and not (kind == 'irc' and checked['disposition'] == 'PASS')):
            reasons = ['scheduler_failed', *(e['code'] for e in gaussian_diagnostics(checked))]
            if kind == 'stability' or any(c['check'] in ('spin contamination','spin location') and not c['ok'] for c in checked['checks']):
                checked['reasons'] = list(dict.fromkeys(reasons + checked['reasons']))
                if checked['disposition'] == 'PASS':
                    checked['disposition'] = 'HOLD'
            else:
                checked = dict(verdict(kind, 'HOLD', list(dict.fromkeys(reasons)), revision=checked['revision']),
                               checks=checked['checks'])
        return checked

    def _record_verdict(self, db, row, checked, evidence_path, raw):
        attempt, state, kind = row['id'], row['state'], checked['gate']
        path = self.root / 'gates' / (attempt + '.json')
        publish(path, encoded(checked))
        ref = self.ledger.artifact(db, path, 'verdict', attempt)
        db.execute('INSERT INTO verdict_refs VALUES(?,?,?)', (attempt, checked['disposition'], ref))
        if row['task'] == 'minimum' and self.plan.get('pilot') == 'ethylene':
            pilot = self._pilot(db)
            legacy = (json.loads(self.ledger.verified(db, self.root / 'plan/expected.json'))
                      if pilot['revision'] == 0 else None)
            comparison = compare(checked, pilot, legacy)
            path = self.root / 'gates' / (attempt + '-comparison.json')
            publish(path, encoded(comparison))
            ref = self.ledger.artifact(db, path, 'comparison', attempt)
            db.execute('INSERT INTO comparison_refs VALUES(?,?,?)', (attempt, comparison['disposition'], ref))
        # New evidence reopens the same event if a terminal notice preceded collection.
        active = db.execute('UPDATE events SET updated=1 WHERE attempt=? AND launched=1 AND acknowledged=0 AND expires>?',
                            (attempt, self.transport.now)).rowcount
        if not active:
            db.execute("""INSERT INTO events(attempt,state) VALUES(?,?) ON CONFLICT(attempt)
                       DO UPDATE SET acknowledged=0,launched=0,token=NULL,expires=NULL""", (attempt, state))
        self.ledger.decision(db, 'gate', 'Qualify ' + kind, [evidence_path.relative_to(self.root).as_posix(), digest(raw)],
                             checked['disposition'], ', '.join(checked['reasons']) or 'All checks passed',
                             attempt, 'Qualified parents may advance on PASS')
        return checked['disposition']

    def _reference_identity(self, db, key, raw, checked, rules):
        reference = self.jobs[key]['same_as']
        record = self._records(db)[reference]
        if not record['passed']:
            raise ValueError('reference minimum requires qualifying evidence')
        attempt = record['attempt']
        roles = job_roles(self.jobs[key], self.plan, key)
        roles.pop('parent_attempt', None)
        ref_roles = job_roles(self.jobs[reference], self.plan, reference)
        ref_species, = [s for s in self.plan['species'] if s['id'] == ref_roles['species_id']]
        roles.update(parent_species_id=ref_species['id'],
                     parent_bonds=ref_roles.get('intended_bonds', ref_species['bonds']),
                     parent_stereo_descriptors=ref_roles.get('stereo_descriptors', []))
        if rules == self.root/'plan/rules':
            self.ledger.verified(db, rules / 'same_minimum.json')
        result = evaluate('same_minimum', raw, self.plan, self.protocol, roles=roles,
                          parent_raw=self.ledger.verified(db, self.root / 'runs'/attempt/'output.log'),
                          parent_attempt=attempt, gate_dir=rules)
        checked['measurements']['reference_comparison'] = result
        if 'outcome' in result['measurements']:
            checked['measurements']['same_as_reference'] = result['measurements']['outcome'] == 'SAME'

    def _irc_verdict(self, db, row, raw, parent_raw, options, peers, directions, unverified_peers):
        job = self.jobs[row['task']]
        def check(directions):
            return evaluate('irc', parent_raw, self.plan, self.protocol, directions=directions, **options)
        own = check({row['id']:raw})
        sides = own['measurements'].get('sides', [])
        if 'irc_incomplete' in own['reasons'] and set(own['reasons']) <= {'irc_direction','irc_incomplete'}:
            diagnostics = [error for link in parse(raw) for error in link['errors']]
            if diagnostics:
                code = diagnostics[0]['code']
                if code in ('memory', 'disk', 'scf_failure'):
                    own.update(disposition='RETRY', retry_code=code)
                    own['reasons'].insert(0, code)
                    own['checks'].append(dict(check='Gaussian diagnostic', ok=False, value=diagnostics, limit='absent'))
                return own
            own.update(disposition='RETRY', retry_code='irc_direction')
            return own
        if own['disposition'] != 'HOLD' or own['reasons'] != ['irc_direction'] or len(sides) != 1:
            return own
        if directions and len(directions)==1:
            return own
        peer = job.get('partner')
        for other in db.execute("SELECT * FROM attempts WHERE parent=? AND collected=1 ORDER BY rowid DESC", (row['parent'],)):
            if other['id'] in unverified_peers or (directions and other['id'] not in directions):
                continue
            candidate = self.jobs[other['task']]
            if candidate['kind'] != 'irc' or candidate['input']['direction'] == job['input']['direction']:
                continue
            if peer and other['task'] != peer:
                continue
            peer_path = self.root / 'runs'/other['id']/'output.log'
            if other['state'] not in ('COMPLETED', 'FAILED') or not peer_path.is_file():
                continue
            peer_raw = self.ledger.verified(db, peer_path)
            other_gate = check({other['id']:peer_raw})
            if len(other_gate['measurements'].get('sides', [])) == 1 and other_gate['reasons'] == ['irc_direction']:
                pair_logs = {row['id']:raw, other['id']:peer_raw}
                if directions:
                    pair_logs = {key:pair_logs[key] for key in directions}
                pair = check(pair_logs)
                if not db.execute('SELECT 1 FROM verdict_refs WHERE attempt=?', (other['id'],)).fetchone():
                    if other['parent_hash'] != row['parent_hash']:
                        raise ValueError('qualified parent changed')
                    peer_input = self.ledger.verified(db, peer_path.with_name('input.gjf'))
                    peer_roles = job_roles(candidate, self.plan, other['task'])
                    peer_check = pair
                    if peer_roles != options['roles']:
                        peer_check = evaluate('irc', parent_raw, self.plan, self.protocol, directions=pair_logs,
                                              **dict(options, roles=peer_roles, input_bytes=peer_input))
                    peers.append((other, peer_check, peer_path, peer_raw))
                return pair
        return None

    def check_gate(self, attempt, rules):
        with self.ledger.reading() as db:
            row = db.execute('SELECT * FROM attempts WHERE id=?',(attempt,)).fetchone()
            if not row or not row['collected']:
                raise ValueError('attempt is not collected')
            try:
                for artifact in db.execute('SELECT path,sha256 FROM artifacts WHERE attempt=?',(attempt,)):
                    if file_hash(self.root/artifact['path']) != artifact['sha256']:
                        raise ValueError('artifact fingerprint mismatch: '+artifact['path'])
                recorded = None
                if db.execute('SELECT 1 FROM verdict_refs WHERE attempt=?',(attempt,)).fetchone():
                    recorded, _ = self._verdict(db,attempt,GATES[self.jobs[row['task']]['kind']])
                folder = DATA/'references/gates' if rules=='current' else self.root/'plan/rules'
                directions = recorded['locations'].get('directions') if recorded else None
                computed = self._evaluate_attempt(db, row, folder, [], directions, displaced_side=bool(
                    recorded and recorded['measurements'].get('displaced_side_corrector_stop')))
            except (OSError,ValueError) as exc:
                if isinstance(exc,OSError) or 'fingerprint mismatch' in str(exc):
                    raise ValueError('the collected files changed since collection: '+str(exc)) from None
                raise
        if computed is None:
            checked = dict(disposition=None,reasons=['waiting for the other IRC direction'],checks=[])
        else:
            checked = computed[0]
        def checks(gate):
            indexed = {}
            counts = {}
            for c in gate['checks']:
                key = c['check']
                counts[key] = counts.get(key,0)+1
                indexed[key,counts[key]] = c
            return indexed
        before, after = checks(recorded or {'checks':[]}), checks(checked)
        differences = []
        for k in dict.fromkeys([*before,*after]):
            if k not in before or k not in after or before[k]['ok']!=after[k]['ok']:
                differences.append(dict(check=k[0],occurrence=k[1],recorded=before.get(k),computed=after.get(k)))
        flags_match = before.keys()==after.keys() and all(c['ok']==after[k]['ok'] for k,c in before.items())
        summary = {k:recorded[k] for k in ('disposition','reasons')} if recorded else None
        return dict(rules=rules,disposition=checked['disposition'],reasons=checked['reasons'],checks=checked['checks'],
                    recorded=summary,same=bool(recorded and flags_match and all(checked[k]==v for k,v in summary.items())),
                    differences=differences)

    def before_transfer(self, attempt, items):
        message = large_files(items, self.plan['outputs'], self.root / 'runs' / attempt)
        if not message:
            return
        evidence = [digest(encoded(items)), items, 'runs/' + attempt]
        with self.ledger.transaction() as db:
            if db.execute("SELECT 1 FROM decisions WHERE question='Large-file notice' AND scope=? AND evidence=?",
                          (attempt, json.dumps(evidence))).fetchone():
                return
            self.ledger.decision(db, 'controller', 'Large-file notice', evidence, 'notify', message, attempt,
                                 'continue collection')
        print(message, file=sys.stderr, flush=True)

    def cancel(self, attempt, reason):
        with self.ledger.transaction() as db:
            row = db.execute('SELECT * FROM attempts WHERE id=?', (attempt,)).fetchone()
            if not row or not row['scheduler_id']:
                raise ValueError('cancel requires own known scheduler identity')
        try:
            self.transport.cancel(json.loads(row['identity']), row['scheduler_id'], reason)
        except AccessError as exc:
            return self.escalate(exc, attempt)
        with self.ledger.transaction() as db:
            self.ledger.decision(db, 'operator', 'Cancel own job', [attempt], 'cancel', reason, attempt, 'settle cost')
        return self.poll(attempt)
