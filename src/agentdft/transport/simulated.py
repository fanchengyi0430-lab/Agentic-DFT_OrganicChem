"""Folder-backed replay service. It never executes submitted scripts."""
import re
from uuid import uuid4

from ..io import EXAMPLE, digest, encoded, publish, read_json

FAULTS = {'job_fails', 'lost_reply', 'missing_accounting', 'partial_transfer'}
DURATION = 18


def clock(remote):
    path = remote / 'clock'
    return int(path.read_bytes()) if path.exists() else 0


def checkpoint_bytes(attempt):
    return encoded({'simulated_attempt': attempt})


class SimulatedTransport:
    def __init__(self, remote, project_id, site):
        self.remote = remote
        self.project_id = project_id
        self.site = site

    @property
    def now(self):
        return clock(self.remote)

    def advance(self, seconds):
        if type(seconds) is not int or seconds < 0:
            raise ValueError('simulation clock advances by nonnegative seconds')
        now = self.now + seconds
        publish(self.remote / 'clock', str(now).encode())
        return now

    def preflight(self):
        return {'mode': 'simulated', 'site': self.site['id'], 'bounded_charges': self.site['bounded_charges']}

    def _folder(self, identity):
        attempt = identity['attempt']
        if (not re.fullmatch('[0-9a-f]{32}', attempt) or identity['project'] != self.project_id
                or identity['site'] != self.site['id'] or identity['owner'] != self.site['user']
                or identity['account'] != self.site['account'] or identity['workdir'] != f'jobs/{attempt}'):
            raise ValueError('foreign attempt identity')
        return self.remote / 'jobs' / attempt

    def checkpoint_hash(self, attempt):
        if not re.fullmatch('[0-9a-f]{32}', attempt):
            raise ValueError('invalid parent attempt')
        folder = self.remote / 'jobs' / attempt
        job = read_json(folder / 'job.json')
        ident = job['identity']
        if self._folder(ident) != folder:
            raise ValueError('foreign checkpoint')
        fingerprint = digest((folder / 'output.chk').read_bytes())
        if fingerprint != job['checkpoint_sha256']:
            raise ValueError('simulated parent checkpoint changed')
        return fingerprint

    def _record(self, identity):
        job = read_json(self._folder(identity) / 'job.json')
        if job['identity'] != identity:
            raise ValueError('remote intent or package mismatch')
        return job

    def submit(self, identity, package, *, faults=(), replay=None):
        if set(faults) - FAULTS:
            raise ValueError('unknown scripted fault')
        folder = self._folder(identity)
        if set(package) != {'input.gjf', 'job.slurm'} or {k: digest(v) for k, v in package.items()} != identity['files']:
            raise ValueError('submission inventory mismatch')
        folder.parent.mkdir(exist_ok=True)
        folder.mkdir(exist_ok=False)
        for name, data in package.items():
            publish(folder / name, data)
        fixture = 'single_point.fixture' if identity['task'] == 'single_point' else 'minimum.fixture'
        data = (EXAMPLE / fixture).read_bytes() if replay is None else replay
        if 'parent_attempt' in identity:
            stamp = self.checkpoint_hash(identity['parent_attempt'])
            if stamp != identity['parent_checkpoint_sha256']:
                raise ValueError('simulated parent checkpoint changed')
            publish(folder / 'parent.chk', (folder.parent / identity['parent_attempt'] / 'output.chk').read_bytes())
        checkpoint_data = checkpoint_bytes(identity['attempt'])
        publish(folder / 'output.chk', checkpoint_data)
        if 'job_fails' in faults and replay is None:
            data = b' Error termination of simulated Gaussian job.\n'
        publish(folder / 'output.log', data)
        job = dict(identity=identity, scheduler_id='sim-' + uuid4().hex, start=self.now,
                   duration=min(DURATION, identity['seconds']), faults=list(faults), sha256=digest(data),
                   checkpoint_sha256=digest(checkpoint_data))
        publish(folder / 'job.json', encoded(job))
        if 'lost_reply' in faults:
            raise TimeoutError('scripted loss after accepting the existing intent')
        return self.status(identity)

    def status(self, identity):
        folder = self._folder(identity)
        if not (folder / 'job.json').is_file():
            return {'state': 'UNCERTAIN', 'scheduler_id': None, 'accounting': None}
        job = self._record(identity)
        elapsed = min(self.now - job['start'], job['duration'])
        if (folder / 'cancel.json').exists():
            state = 'CANCELLED'
            elapsed = read_json(folder / 'cancel.json')['elapsed']
        elif elapsed < job['duration']:
            state = 'RUNNING'
        else:
            state = 'FAILED' if 'job_fails' in job['faults'] else 'COMPLETED'
        accounting = None
        if state != 'RUNNING' and ('missing_accounting' not in job['faults'] or (folder / 'accounting.ready').exists()):
            accounting = {'cores': identity['cores'], 'elapsed': elapsed}
        return dict(state=state, scheduler_id=job['scheduler_id'], accounting=accounting)

    def collect(self, identity, destination=None, archive=True, before_transfer=None, renew=None):
        job = self._record(identity)
        if self.status(identity)['state'] not in ('COMPLETED', 'FAILED', 'CANCELLED'):
            raise ValueError('collection requires a terminal job')
        folder = self._folder(identity)
        size = (folder / 'output.log').stat().st_size
        inventory = {'output.log': dict(size=size, sha256=job['sha256'])}
        if before_transfer:
            before_transfer(inventory)
        data = (folder / 'output.log').read_bytes()
        if 'partial_transfer' in job['faults'] and not (folder / 'interrupted').exists():
            (folder / 'interrupted').touch()
            data = data[:len(data) // 2]
        if digest(data) != job['sha256']:
            raise IOError('incomplete transfer or changed remote inventory')
        if destination is None:
            return data
        publish(destination / 'output.log', data)
        return inventory

    def cancel(self, identity, scheduler_id, reason):
        job = self._record(identity)
        if not reason.strip() or job['scheduler_id'] != scheduler_id or self.status(identity)['state'] != 'RUNNING':
            raise ValueError('cancel requires a matching active scheduler identity and reason')
        publish(self._folder(identity) / 'cancel.json', encoded(dict(reason=reason, elapsed=self.now - job['start'])))
        return self.status(identity)
