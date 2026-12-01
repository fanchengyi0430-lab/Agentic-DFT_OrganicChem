"""Shared batch renderer and site policy, also used by the standalone login-node helper.

Keep this file standalone and compatible with Python 3.6.
"""
import base64
import getpass
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import re
from shlex import quote


def token(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value, re.ASCII):
        raise ValueError('invalid ' + label)
    return value


def identifier(value, label):
    return token(value, r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', label)


def absolute(value, label):
    token(value, r'/[A-Za-z0-9_./+ -]+', label)
    if (value.startswith('//') or str(PurePosixPath(value)) != value
            or '..' in PurePosixPath(value).parts or value == '/'):
        raise ValueError('invalid ' + label)
    return value


def positive(value, label):
    if type(value) != int or value < 1:
        raise ValueError('invalid ' + label)
    return value


def validate_policy(site):
    for key in ('id', 'partition', 'user', 'revision'):
        identifier(site.get(key), key)
    if site.get('account') is not None:
        identifier(site['account'], 'account')
    token(site.get('module'), r'[A-Za-z0-9][A-Za-z0-9./+_-]*', 'module')
    for key in ('profile', 'executable', 'remote_root'):
        absolute(site.get(key), key)
    for key in ('cores_max', 'memory_gb_max', 'minutes_max', 'cores_per_unit'):
        positive(site.get(key), key)
    for key in ('round_seconds', 'overtime_seconds'):
        if type(site.get(key)) != int or site[key] < (1 if key == 'round_seconds' else 0):
            raise ValueError('invalid ' + key)
    if site.get('scheduler') != 'slurm' or site.get('bounded_charges') is not True:
        raise ValueError('site cannot bound Slurm charges')
    if site.get('constraint') is not None:
        token(site['constraint'], r'[a-zA-Z0-9_.-]+(?:[&|][a-zA-Z0-9_.-]+)*', 'constraint')
    nodes = site.get('nodes', [])
    if not isinstance(nodes, list):
        raise ValueError('invalid nodes')
    for node in nodes:
        identifier(node, 'node')
    if site.get('scratch_policy') not in ('fixed', 'node_temp'):
        raise ValueError('invalid scratch_policy')
    absolute(site.get('scratch'), 'scratch base or fallback')
    if site.get('login_mode') not in ('simulated', 'direct', 'session'):
        raise ValueError('invalid login mode')
    if site['login_mode'] != 'simulated' or 'root_variable' in site or 'root_value' in site:
        token(site.get('root_variable'), '[A-Za-z_][A-Za-z0-9_]*', 'Gaussian root variable')
        absolute(site.get('root_value'), 'Gaussian root')


def bill_seconds(site, seconds):
    unit = site['round_seconds']
    return ((seconds + unit - 1) // unit) * unit


def allocation(site, resources):
    for value in resources.values():
        positive(value, 'resource')
    unit = site['cores_per_unit']
    cores = ((resources['cores'] + unit - 1) // unit) * unit
    if (resources['nodes'] != 1 or resources['tasks'] != 1 or cores > site['cores_max']
            or resources['slurm_gb'] > site['memory_gb_max'] or resources['gaussian_gb'] > resources['slurm_gb']
            or resources['limit_minutes'] > site['minutes_max']):
        raise ValueError('request exceeds the single-node site envelope')
    return cores, bill_seconds(site, resources['limit_minutes'] * 60 + site['overtime_seconds'])


def startup(site):
    commands = ['module load ' + quote(site['module'])]
    if 'root_variable' in site:
        commands.append('[[ -d ' + quote(site['root_value']) + ' ]]')
        commands.append('export ' + site['root_variable'] + '=' + quote(site['root_value']))
    # Vendor startup scripts may inspect unset variables or probe optional utilities.
    commands.extend(['set +e', 'source ' + quote(site['profile']), 'profile_rc=$?', 'set -e',
                     '[[ $profile_rc == 0 ]]', '[[ -n ${GAUSS_EXEDIR:-} ]]',
                     '[[ -x ' + quote(site['executable']) + ' ]]'])
    return commands


def render_batch(site, resources, attempt=None):
    validate_policy(site)
    cores, _ = allocation(site, resources)
    shell = '#!/bin/bash' if site['login_mode'] == 'simulated' else '#!/bin/bash -l'
    lines = [shell, '#SBATCH --partition=' + site['partition']]
    for field, option in [('account', 'account'), ('constraint', 'constraint')]:
        if site.get(field):
            lines.append('#SBATCH --' + option + '=' + site[field])
    if site.get('nodes'):
        lines.append('#SBATCH --nodelist=' + site['nodes'][0])
    lines.extend(['#SBATCH --nodes=1', '#SBATCH --ntasks=1', '#SBATCH --cpus-per-task=%d' % cores,
                  '#SBATCH --mem=%dG' % resources['slurm_gb'], '#SBATCH --time=%d' % resources['limit_minutes'],
                  '#SBATCH --no-requeue', '#SBATCH --output=slurm.out', '#SBATCH --error=slurm.err',
                  'set -eo pipefail', 'umask 077',
                  '[[ ${SLURM_JOB_ID:-} =~ ^[0-9]+$ ]]', 'cd -- "${SLURM_SUBMIT_DIR:?}"'])
    if attempt is not None:
        token(attempt, '[a-f0-9]{32}', 'attempt')
        lines.append('[[ $(pwd -P) == ' + quote(site['remote_root'] + '/jobs/' + attempt) + ' ]]')
    lines += [
        'set -o noclobber', 'job_scratch=',
        'finish() {', '  rc=$?', '  trap - EXIT',
        '  printf "%s\\n" "$rc" > completion.exit',
        '  if [[ -n $job_scratch ]]; then rm -rf -- "$job_scratch"; fi', '  exit "$rc"', '}',
        'trap finish EXIT', '[[ $(id -un) == ' + quote(site['user']) + ' ]]',
        '[[ ${SLURM_JOB_PARTITION:-} == ' + quote(site['partition']) + ' ]]',
        '[[ ${SLURM_CPUS_PER_TASK:-} == %d ]]' % cores,
        '[[ ${SLURM_MEM_PER_NODE:-} == %d ]]' % (resources['slurm_gb'] * 1024),
        '[[ ${SLURM_NTASKS:-} == 1 && ${SLURM_JOB_NUM_NODES:-} == 1 ]]',
    ]
    if site.get('nodes'):
        lines.append('[[ ${SLURMD_NODENAME:-} == ' + quote(site['nodes'][0]) + ' ]]')
    lines += ['sha256sum --check --strict package.sha256',
              '[[ ! -e output.log && ! -L output.log && ! -e output.chk && ! -L output.chk ]]']
    lines += startup(site)
    lines.append('base=' + quote(site['scratch']))
    if site['scratch_policy'] == 'node_temp':
        lines.append('base=${SLURM_TMPDIR:-${TMPDIR:-$base}}')
    lines += ['[[ $base == /* && -d $base && -w $base ]]',
              'job_scratch=$(mktemp -d -- "$base/dft-${SLURM_JOB_ID}.XXXXXXXX")',
              'export GAUSS_SCRDIR="$job_scratch"', quote(site['executable']) + ' < input.gjf > output.log']
    return ('\n'.join(lines) + '\n').encode('utf-8')


FRAME_LIMIT = 2 * 1024 * 1024
CHUNK = 256 * 1024
OUTPUTS = ('output.log', 'output.chk', 'completion.exit', 'slurm.out', 'slurm.err', 'fort.7',
           'sbatch.stdout', 'sbatch.stderr', 'sbatch.exit')
TERMINAL = ('COMPLETED', 'CANCELLED', 'FAILED')


def exact(stream, size):
    parts = []
    while size:
        data = stream.read(size)
        if not data:
            raise EOFError('connection closed during frame')
        parts.append(data)
        size -= len(data)
    return b''.join(parts)


def frame(data):
    if len(data) > FRAME_LIMIT:
        raise ValueError('frame too large')
    return struct.pack('!I', len(data)) + data


def read_frame(stream):
    size, = struct.unpack('!I', exact(stream, 4))
    if size > FRAME_LIMIT:
        raise ValueError('frame too large')
    return exact(stream, size)


def send(stream, obj):
    stream.write(frame(json.dumps(obj, allow_nan=False).encode('utf-8')))
    stream.flush()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe(path):
    if path.is_symlink() or path.absolute() != path.resolve():
        raise ValueError('unexpected symbolic link')
    return path


def store_file(path, data):
    with safe(path).open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def run(argv, cwd):
    result = subprocess.run(argv, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=60)
    if result.returncode:
        raise ValueError('site command failed: ' + argv[0])
    return result.stdout.decode('utf-8').strip()


def owner():
    if os.name == 'posix':
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    return getpass.getuser()


ELEMENTS = set(("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se "
                "Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb "
                "Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm "
                "Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split())
KINDS = ('minimum', 'single_point', 'constrained', 'transition_state', 'irc', 'scan', 'stability')
OPTIONS = {
    'opt': set(('tight', 'calcfc', 'ts', 'modredundant', 'cartesian', 'noeigentest', 'recalcfc=20',
                'maxcycles=100', 'maxcycles=160', 'maxcycles=200', 'maxcycles=240', 'maxstep=10')),
    'irc': set(('rcfc', 'calcfc', 'forward', 'reverse', 'maxpoints=80', 'maxpoints=40', 'stepsize=10', 'stepsize=5')),
    'scf': set(('tight', 'xqc', 'maxcycle=256', 'maxcycle=512'))}


def validate_route(line, task, checkpoint):
    fields = line.lower().split()
    method = 'um062x' if len(fields)>1 and fields[1].startswith('um062x/') else 'm062x'
    if task == 'stability':
        base = '#p ' + method + '/6-31g(d) int=ultrafine {} stable geom=allcheck guess=read'
        if not checkpoint or not any(fields == base.format(scf).split() for scf in
                                     ('scf=(tight,maxcycle=256)', 'scf=(tight,xqc,maxcycle=512)')):
            raise ValueError('invalid checkpoint stability route')
        return
    level = method + ('/6-311+g(d,p)' if task == 'single_point' else '/6-31g(d)')
    if len(fields) < 3 or fields[:2] not in (['#', level], ['#p', level]):
        raise ValueError('invalid Gaussian route or level')
    seen = {}
    for field in fields[2:]:
        key, sep, value = field.partition('=')
        if key in seen:
            raise ValueError('duplicate route keyword')
        if key in OPTIONS and value.startswith('(') and value.endswith(')'):
            items = value[1:-1].split(',')
            if len(set(x.split('=')[0] for x in items)) != len(items) or not set(items) <= OPTIONS[key]:
                raise ValueError('invalid route options')
        elif key in ('pressure', 'temperature') and re.fullmatch(r'\d+(?:\.\d+)?', value) and 0 < float(value) < float('inf'):
            pass
        elif task == 'minimum' and field in ('cphf(grid=ultrafine)', 'int=superfine'):
            pass
        elif field not in ('opt', 'freq', 'freq=noraman', 'int=ultrafine', 'geom=allcheck',
                           'guess=read', 'sp', 'nosymm'):
            raise ValueError('unsupported Gaussian route keyword')
        seen[key] = value
    finer = task == 'minimum' and seen.get('int') == 'superfine' and 'cphf(grid=ultrafine)' in fields
    if task not in KINDS or (seen.get('int') != 'ultrafine' and not finer):
        raise ValueError('invalid task or grid')
    expected = {'minimum':'opt','transition_state':'opt','constrained':'opt','scan':'opt','irc':'irc','single_point':'sp'}[task]
    if set(seen).intersection(('opt','irc','sp')) != {expected}:
        raise ValueError('route does not match task')
    if ('geom' in seen) != checkpoint or ('guess' in seen) != checkpoint:
        raise ValueError('checkpoint and route disagree')
    if checkpoint and task not in ('irc','single_point') or task == 'irc' and not checkpoint:
        raise ValueError('invalid checkpoint job')
    opt = seen.get('opt', '').strip('()').split(',')
    if ('modredundant' in opt) != (task in ('constrained', 'scan')) or ('ts' in opt) != (task == 'transition_state'):
        raise ValueError('unexpected optimization options')
    if task in ('minimum','transition_state') and 'freq' not in seen:
        raise ValueError('missing frequency calculation')
    if task in ('single_point','irc') and 'freq' in seen:
        raise ValueError('unexpected frequency calculation')
    if task == 'irc' and len(set(seen['irc'].strip('()').split(',')).intersection(('forward','reverse'))) != 1:
        raise ValueError('IRC requires one direction')


def validate_input(data, task, resources):
    value = data.decode('ascii')
    if not value.endswith('\n\n') or re.search(r'[^\x20-\x7e\n]|@|--link1--', value, re.I):
        raise ValueError('unexpected Gaussian control records')
    parts = value[:-2].split('\n\n')
    controls = parts[0].split('\n')
    expected = {'%chk=output.chk', '%nprocshared={cores}'.format(**resources),
                '%mem={gaussian_gb}GB'.format(**resources)}
    checkpoint = '%oldchk=parent.chk' in controls
    if checkpoint:
        expected.add('%oldchk=parent.chk')
    if len(controls) != len(expected)+1 or set(controls[:-1]) != expected:
        raise ValueError('unexpected Link 0 records')
    validate_route(controls[-1], task, checkpoint)
    if checkpoint:
        if len(parts) != 1:
            raise ValueError('checkpoint job has extra records')
        return True
    if len(parts) != (4 if task in ('constrained', 'scan') else 3):
        raise ValueError('unexpected Gaussian input sections')
    token(parts[1], r'[A-Za-z0-9][A-Za-z0-9 _.-]*', 'title')
    rows = parts[2].split('\n')
    token(rows[0], r'-?[0-9]+ +[1-9][0-9]*', 'electronic state')
    if len(rows) < 2:
        raise ValueError('missing coordinates')
    for row in rows[1:]:
        fields = row.split()
        if len(fields) != 4 or fields[0] not in ELEMENTS:
            raise ValueError('invalid element or coordinates')
        for v in fields[1:]:
            token(v, r'[-+]?[0-9]+\.[0-9]+', 'coordinate')
            if not math.isfinite(float(v)):
                raise ValueError('nonfinite coordinate')
    if task == 'scan':
        record = parts[3]
        token(record, r'[BAD](?: +[1-9][0-9]*){2,4} +S +[1-9][0-9]* +[-+]?[0-9]+(?:\.[0-9]+)?', 'scan record')
        fields = record.split()
        atoms = [int(v) for v in fields[1:-3]]
        increment = float(fields[-1])
        if (len(atoms) != {'B':2,'A':3,'D':4}[fields[0]] or len(set(atoms)) != len(atoms)
                or max(atoms) >= len(rows) or not math.isfinite(increment) or increment == 0 or 'freq' in controls[-1].lower()):
            raise ValueError('invalid scan coordinate or increment')
    if task == 'constrained':
        for row in parts[3].split('\n'):
            token(row, r'B +[1-9][0-9]* +[1-9][0-9]* +F', 'frozen pair')
            i, j = map(int, row.split()[1:3])
            if i == j or max(i,j) >= len(rows):
                raise ValueError('invalid frozen pair')
    return False


def check_keys(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError('unexpected fields')


class Helper:
    def __init__(self, site):
        validate_policy(site)
        if site['login_mode'] == 'simulated':
            raise ValueError('remote helper requires a live profile')
        self.site = site
        self.root = safe(Path(site['remote_root']).absolute())
        self.root.mkdir(mode=0o700, exist_ok=True)
        if os.name == 'posix':
            stat = self.root.stat()
            if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
                raise ValueError('remote root must be private and owned by login user')
        if owner() != site['user']:
            raise ValueError('login owner mismatch')

    def preflight(self):
        for name in ('sbatch', 'squeue', 'sacct', 'scancel'):
            if not shutil.which(name):
                raise ValueError('missing scheduler command: ' + name)
        partitions = run(['squeue', '-h', '--partition', self.site['partition'], '-o', '%P'], self.root)
        visible = {p for line in partitions.splitlines() for p in line.split(',')}
        if visible and self.site['partition'] not in visible:
            raise ValueError('queue returned a different partition')
        run(['sacct', '-n', '-X', '--user', self.site['user'], '--format=JobIDRaw'], self.root)
        commands = ['set -e'] + startup(self.site)
        commands.append('[[ -d {0} && -w {0} ]]'.format(quote(self.site['scratch'])))
        run(['bash', '-lc', '\n'.join(commands)], self.root)
        with tempfile.TemporaryFile(dir=str(self.root)) as probe:
            probe.write(b'dft')
        return dict(site=self.site['id'], mode=self.site['login_mode'], python=sys.version.split()[0],
                    sha256=file_hash(self.installed), partition=self.site['partition'],
                    partition_observation='visible job' if visible else 'filter accepted; empty queue',
                    scheduler_visible=True, startup_checked=True, scratch_policy=self.site['scratch_policy'])

    def folder(self, ident):
        extra = ' parent_attempt parent_checkpoint_sha256' if 'parent_attempt' in ident else ''
        check_keys(ident, 'project attempt intent site account owner workdir task cores seconds files resources' + extra)
        if extra:
            token(ident['parent_attempt'], '[0-9a-f]{32}', 'parent attempt')
            token(ident['parent_checkpoint_sha256'], '[0-9a-f]{64}', 'parent checkpoint fingerprint')
        for key in ('project', 'attempt', 'intent'):
            token(ident[key], '[0-9a-f]{32}', key)
        if (ident['site'] != self.site['id'] or ident['owner'] != self.site['user']
                or ident['account'] != self.site.get('account') or ident['task'] not in KINDS
                or ident['workdir'] != 'jobs/' + ident['attempt']):
            raise ValueError('foreign identity')
        check_keys(ident['resources'], 'cores gaussian_gb slurm_gb limit_minutes nodes tasks')
        if (ident['cores'], ident['seconds']) != allocation(self.site, ident['resources']):
            raise ValueError('reservation mismatch')
        check_keys(ident['files'], 'input.gjf job.slurm')
        for h in ident['files'].values():
            token(h, '[0-9a-f]{64}', 'digest')
        return safe(safe(self.root / 'jobs') / ident['attempt'])

    def submit(self, ident, package):
        path = self.folder(ident)
        check_keys(package, 'input.gjf job.slurm')
        data = {k: base64.b64decode(v, validate=True) for k, v in package.items()}
        if {k: sha(v) for k, v in data.items()} != ident['files']:
            raise ValueError('package digest mismatch')
        batch = render_batch(self.site, ident['resources'], ident['attempt'])
        if data['job.slurm'] != batch:
            raise ValueError('unexpected batch script')
        checkpoint = validate_input(data['input.gjf'], ident['task'], ident['resources'])
        if checkpoint != ('parent_attempt' in ident):
            raise ValueError('parent identity required exactly for checkpoint jobs')
        if checkpoint:
            parent = safe(path.parent / ident['parent_attempt'])
            record = json.loads(safe(parent / 'intent.json').read_text('utf-8'))['identity']
            if self.folder(record) != parent or record['project'] != ident['project']:
                raise ValueError('foreign parent checkpoint')
            if ident['task'] == 'stability' and record['task'] not in ('minimum','transition_state'):
                raise ValueError('stability requires a minimum or transition-state checkpoint')
            inventory = json.loads(safe(parent / 'inventory.json').read_text('utf-8'))
            if inventory.get('output.chk', {}).get('sha256') != ident['parent_checkpoint_sha256']:
                raise ValueError('parent checkpoint fingerprint mismatch')
        path.parent.mkdir(mode=0o700, exist_ok=True)
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            return self.status(ident)
        intent = dict(identity=ident, since=time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time()-300)))
        store_file(path / 'intent.json', json.dumps(intent).encode())
        store_file(path / 'input.gjf', data['input.gjf'])
        store_file(path / 'job.slurm', batch)
        hashes = dict(ident['files'])
        if checkpoint:
            with safe(parent / 'output.chk').open('rb') as src, safe(path / 'parent.chk').open('xb') as dest:
                shutil.copyfileobj(src, dest)
            hashes['parent.chk'] = file_hash(path / 'parent.chk')
            if hashes['parent.chk'] != ident['parent_checkpoint_sha256']:
                raise ValueError('parent checkpoint changed during copy')
        store_file(path / 'package.sha256', ''.join('%s  %s\n' % (v, k) for k, v in hashes.items()).encode())
        argv = ['sbatch', '--parsable', '--job-name=' + self.marker(ident), 'job.slurm']
        # Any loss after this point leaves the exclusive directory in place.
        # SBATCH_* can override script directives (including time, partition and requeue).
        env = {k: v for k, v in os.environ.items() if not k.startswith('SBATCH_')
               and k not in ('SLURM_CLUSTERS', 'SLURM_HINT')}
        result = subprocess.run(argv, cwd=str(path), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=60)
        store_file(path / 'sbatch.stdout', result.stdout)
        store_file(path / 'sbatch.stderr', result.stderr)
        store_file(path / 'sbatch.exit', str(result.returncode).encode())
        job = self.receipt(path)
        return dict(state='SUBMITTED' if job else 'UNCERTAIN', scheduler_id=job)

    def marker(self, ident):
        return 'dft-' + sha(json.dumps(ident, sort_keys=True).encode())[:32]

    def receipt(self, path):
        rc = safe(path / 'sbatch.exit')
        if rc.is_file() and rc.read_bytes() == b'0':
            raw = safe(path / 'sbatch.stdout').read_bytes().strip()
            match = re.fullmatch(rb'([1-9][0-9]*)(?:;[A-Za-z0-9_.-]+)?', raw)
            if match:
                return match.group(1).decode()
        return None

    def status(self, ident):
        path = self.folder(ident)
        intent_file = safe(path / 'intent.json')
        missing = dict(state='UNCERTAIN', scheduler_id=None, accounting=None)
        if not intent_file.is_file():
            return missing
        intent = json.loads(intent_file.read_text('utf-8'))
        if intent['identity'] != ident:
            raise ValueError('stored submission identity mismatch')
        job = self.receipt(path)
        name = self.marker(ident)
        select = ['-j', job] if job else ['--name', name]
        # Some Slurm versions return an error for squeue -j after a job leaves
        # the queue. Filter by unique job name and cross-check the receipt below.
        live = run(['squeue', '-h', '--name', name, '-o', '%i|%u|%a|%P|%j|%Z|%T'], path)
        fields = 'JobIDRaw,User,Account,Partition,JobName,WorkDir,State,AllocCPUS,ElapsedRaw,ExitCode'
        history = run(['sacct', '-X', '-n', '-P', '--duplicates', '-S', intent['since']] + select
                      + ['--format=' + fields], path)
        missing['scheduler_id'] = job
        columns = ('job number', 'owner', 'account', 'partition', 'job name', 'working directory')
        expected = (job, ident['owner'], ident['account'], self.site['partition'], name,
                    self.site['remote_root'] + '/' + ident['workdir'])
        def matching(text, count):
            rows = []
            for line in text.splitlines():
                row = line.split('|')
                if '.' in row[0]:
                    continue
                if len(row) != count:
                    raise ValueError('unexpected scheduler column count')
                if not re.fullmatch('[1-9][0-9]*', row[0]):
                    raise ValueError('invalid scheduler job number')
                for label, value, actual in zip(columns, expected, row):
                    if value and value != actual:
                        raise ValueError('scheduler identity conflict: ' + label)
                rows.append(row)
            if len(rows) > 1:
                raise ValueError('ambiguous scheduler identity')
            return rows
        active = matching(live, 7)
        records = matching(history, 10)
        if active:
            # All other required fields already matched the submitted identity.
            if records and records[0][0] != active[0][0]:
                raise ValueError('queue and history disagree on job number')
            if active[0][6] not in TERMINAL:
                return dict(state=active[0][6], scheduler_id=active[0][0], accounting=None)
        if not records:
            return missing
        row = records[0]
        state = row[6].split()[0]
        if state in ('TIMEOUT', 'OUT_OF_MEMORY', 'NODE_FAIL', 'PREEMPTED', 'BOOT_FAIL', 'DEADLINE'):
            state = 'FAILED'
        accounting = None
        if state in TERMINAL and row[7].isdigit() and int(row[7]) and row[8].isdigit():
            accounting = dict(cores=int(row[7]), elapsed=int(row[8]))
        if state == 'COMPLETED':
            marker = safe(path / 'completion.exit')
            if not row[9] or not marker.is_file():
                state = 'UNCERTAIN'
            elif row[9] != '0:0' or marker.read_bytes().strip() != b'0':
                state = 'FAILED'
        return dict(state=state, scheduler_id=row[0], accounting=accounting)

    def collect(self, ident, request):
        folder = self.folder(ident)
        # Chunk reads are bound to an inventory created following terminal evidence.
        manifest = safe(folder / 'inventory.json')
        if not manifest.exists():
            state = self.status(ident)['state']
            if state not in TERMINAL:
                raise ValueError('collection requires terminal evidence')
            items = {}
            for name in OUTPUTS:
                path = safe(folder / name)
                if path.is_file():
                    items[name] = dict(size=path.stat().st_size, sha256=file_hash(path))
            if state == 'COMPLETED' and 'output.log' not in items:
                raise ValueError('Gaussian log unavailable')
            with tempfile.NamedTemporaryFile(dir=str(folder), delete=False) as temp:
                temp.write(json.dumps(items).encode())
            os.replace(temp.name, str(manifest))
        if json.loads(safe(folder / 'intent.json').read_text('utf-8'))['identity'] != ident:
            raise ValueError('stored identity mismatch')
        items = json.loads(manifest.read_text('utf-8'))
        if 'name' not in request:
            check_keys(request, 'op identity')
            return items
        check_keys(request, 'op identity name offset')
        name, offset = request['name'], request['offset']
        if name not in OUTPUTS or name not in items or type(offset) != int or not 0 <= offset < items[name]['size']:
            raise ValueError('invalid chunk')
        with safe(folder / name).open('rb') as stream:
            stream.seek(offset)
            data = stream.read(min(CHUNK, items[name]['size'] - offset))
        return dict(data=base64.b64encode(data).decode('ascii'))

    def dispatch(self, req):
        op = req['op']
        if op == 'preflight':
            check_keys(req, 'op')
            return self.preflight()
        ident = req['identity']
        if op == 'submit':
            check_keys(req, 'op identity package')
            return self.submit(ident, req['package'])
        if op == 'status':
            check_keys(req, 'op identity')
            return self.status(ident)
        if op == 'collect':
            return self.collect(ident, req)
        if op == 'cancel':
            check_keys(req, 'op identity scheduler_id reason')
            job = token(req['scheduler_id'], '[1-9][0-9]*', 'scheduler ID')
            if not isinstance(req['reason'], str) or not req['reason'].strip():
                raise ValueError('cancel requires a reason')
            status = self.status(ident)
            if status['scheduler_id'] != job or status['state'] not in ('PENDING', 'RUNNING', 'CONFIGURING'):
                raise ValueError('cancel requires matching active job')
            run(['scancel', '--user', ident['owner'], '--partition', self.site['partition'],
                 '--name', self.marker(ident), job], self.root)
            return dict(cancel_requested=True)
        raise ValueError('unsupported operation')


def install(source, config):
    check_keys(config, 'site serve')
    if type(config['serve']) != bool:
        raise ValueError('invalid invocation mode')
    helper = Helper(config['site'])
    path = safe(helper.root / ('helper-' + sha(source) + '.py'))
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=str(helper.root), delete=False) as temp:
            temp.write(source)
        os.replace(temp.name, str(path))
    return path


def bootstrap(source, stream, output):
    os.umask(0o077)
    if sys.version_info < (3, 6):
        raise ValueError('login node requires Python 3.6 or newer')
    config = json.loads(read_frame(stream).decode())
    path = install(source, config)
    if path.stat().st_size != len(source):
        raise ValueError('installed helper size mismatch')
    installed = path.read_bytes()
    if sha(installed) != sha(source):
        raise ValueError('installed helper fingerprint mismatch')
    namespace = {'__name__': 'installed_helper', '__file__': str(path)}
    exec(compile(installed, str(path), 'exec'), namespace)
    namespace['serve'](path, config, stream, output)


def serve(installed, config, stream, output):
    helper = Helper(config['site'])
    helper.installed = installed
    send(output, dict(ready=file_hash(installed)))
    while True:
        try:
            raw = read_frame(stream)
        except EOFError:
            break
        try:
            value = helper.dispatch(json.loads(raw.decode()))
            reply = dict(ok=True, result=value)
        except (KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError) as exc:
            reply = dict(ok=False, error=str(exc))
        send(output, reply)
        if not config['serve']:
            break


if __name__ == '__main__':
    if sys.argv[1:] not in (['once'], ['serve']):
        sys.exit('usage: helper.py once|serve')
    os.umask(0o077)
    stream = sys.stdin.buffer
    site = json.loads(read_frame(stream).decode())
    serve(Path(__file__).resolve(), dict(site=site, serve=sys.argv[1] == 'serve'), stream, sys.stdout.buffer)
