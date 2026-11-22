"""Offline ssh executable. Dispatch the exact bootstrap and substitute the site's processes."""
import getpass
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FAKES = ('sbatch', 'squeue', 'sacct', 'scancel')


def scheduler(argv):
    root = Path(os.environ['DFT_FAKE_ROOT'])
    mode = argv[0]
    cwd = Path.cwd()
    if mode == 'bash':
        script = argv[2]
        if (argv[1] != '-lc' or not all(s in script for s in ('module load', 'export g16root=',
                'source ', '[[ -x', '[[ -d')) or 'input.gjf' in script):
            return 1
        return 0
    if mode == 'sbatch':
        if argv[1] != '--parsable' or argv[-1] != 'job.slurm':
            return 1
        identity = json.loads((cwd / 'intent.json').read_bytes())['identity']
        number = str(65000 + len(list(root.glob('jobs/*/intent.json'))))
        record = dict(job=number, owner=identity['owner'], account=identity['account'], partition='demo-cpu', name=argv[2].split('=')[1],
                      path=root.as_posix().removeprefix(root.drive) + '/' + identity['workdir'], state='RUNNING')
        (cwd / 'fake.json').write_text(json.dumps(record), encoding='utf-8')
        with (root / 'submissions').open('a') as f:
            f.write(number + '\n')
        fixture = (ROOT / 'tests/fixtures/ethylene-full.fixture' if identity['task'] == 'minimum'
                   else ROOT / 'examples/ethylene/single_point.fixture')
        (cwd / 'output.log').write_bytes(fixture.read_bytes())
        (cwd / 'output.chk').write_bytes(bytes(range(256))*3100)
        (cwd / 'completion.exit').write_bytes(b'0\n')
        print(number + ';demo')
        return 0
    if '--partition' in argv and mode == 'squeue':
        if argv[argv.index('--partition')+1] != 'demo-cpu':
            return 1
        print('demo-cpu')
        return 0
    if '--user' in argv and mode == 'sacct':
        return 0
    for path in root.glob('jobs/*/fake.json'):
        row = json.loads(path.read_bytes())
        if row['job'] not in argv and row['name'] not in argv:
            continue
        if (root / 'finished').exists() and row['state'] != 'CANCELLED':
            row['state'] = 'FAILED' if (path.parent/'completion.exit').read_bytes().strip() != b'0' else 'COMPLETED'
        if mode == 'scancel':
            row['state'] = 'CANCELLED'
            path.write_text(json.dumps(row), encoding='utf-8')
        else:
            account = row['account'] or ('(null)' if mode == 'squeue' else '')
            fields = [row['job'], row['owner'], account, row['partition'], row['name'], row['path'], row['state']]
            if mode == 'sacct':
                fields.extend(['3' if row['state'] == 'CANCELLED' else '4', '' if (root/'missing').exists() else '18', '0:0'])
                print('|'.join(fields))
                print('|'.join([fields[0]+'.batch'] + fields[1:]))
            elif row['state'] == 'RUNNING':
                print('|'.join(fields))
    return 0


def ssh(argv):
    root = Path(os.environ['DFT_FAKE_ROOT'])
    options = [argv[i+1] for i, v in enumerate(argv) if v == '-o']
    required = {'StrictHostKeyChecking=yes', 'GlobalKnownHostsFile=none', 'ForwardAgent=no', 'UpdateHostKeys=no'}
    if not required.issubset(options) or argv[-2] != 'offline.invalid':
        return 2
    with (root / 'ssh-calls').open('a') as stream:
        stream.write(next(s for s in options if s.startswith('BatchMode=')) + '\n')
    args = shlex.split(argv[-1])
    if args[:-1] != ['python3', '-I', '-B', '-c']:
        return 2
    real_run, real_which = subprocess.run, shutil.which

    def local_run(command, **kw):
        if command[0] not in (*FAKES, 'bash'):
            raise ValueError('unexpected remote command')
        return real_run([sys.executable, '-B', __file__, 'scheduler', *command], **kw)

    subprocess.run = local_run
    shutil.which = lambda cmd: cmd if cmd in FAKES else real_which(cmd)
    if os.name == 'nt':
        getpass.getuser = lambda: 'demo-user'
    else:
        import pwd
        from types import SimpleNamespace
        pwd.getpwuid = lambda uid: SimpleNamespace(pw_name='demo-user')
    # Observe framed chunk requests at the SSH boundary. Disconnect on the second
    # checkpoint request to test recovery across independent broker processes.
    class Input:
        def read(self, size):
            data = original.read(size)
            if data.startswith(b'{') and len(data) > 4:
                obj = json.loads(data)
                if obj.get('op') == 'collect' and obj.get('name') == 'output.chk':
                    with (root/'offsets').open('a') as trace:
                        trace.write(str(obj['offset'])+'\n')
                    interrupt = root/'interrupt-transfer'
                    if obj['offset'] > 0 and interrupt.exists():
                        interrupt.unlink()
                        os._exit(21)
            return data
    from types import SimpleNamespace
    original = sys.stdin.buffer
    sys.stdin = SimpleNamespace(buffer=Input())
    exec(args[-1], {})
    return 0


if __name__ == '__main__':
    sys.exit(scheduler(sys.argv[2:]) if sys.argv[1] == 'scheduler' else ssh(sys.argv[1:]))
