"""Private lead and reviewer programs for this computer."""
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import signal
import subprocess
from tempfile import gettempdir, TemporaryDirectory, TemporaryFile
import time

from ..io import DATA, encoded, publish, read_json
from ..ledger import unattended
from ..ledger.locking import writer
from ..site.onboarding import private_dir, settings
from ..watch import validate_wake

CHECK_PROMPT = ('This is a configuration check of the dft tool. Do not read or change any file. '
                'Reply with the single word READY and nothing else.')
MISSING_PROGRAM = 'No {role} program is configured on this computer; the user sets one up with dft agent configure --role {role}.'


class ReviewerUnavailable(ValueError):
    pass


def validated(argv):
    validate_wake(argv, '{prompt}')
    exe = Path(argv[0])
    name = exe.name.casefold().removesuffix('.exe')
    if exe.suffix.lower() in ('.cmd', '.bat') or name in ('cmd','powershell','pwsh','bash','sh','wsl','wscript','cscript'):
        raise ValueError('agent requires a directly executable program, not a shell or script host')
    if any(re.search(r'\{[^{}]*\}', arg) for arg in argv if arg != '{prompt}'):
        raise ValueError('the only agent placeholder is one whole {prompt} argument')
    return argv


def load():
    path = settings()/'agents.json'
    try:
        data = read_json(path)
    except FileNotFoundError:
        return {'schema': 1}
    if not isinstance(data, dict) or data.get('schema') != 1:
        raise ValueError(f'Unknown agent settings format in {path}')
    return data


def configured(role, *, required=True):
    entry = load().get(role)
    if entry is None:
        if required:
            raise ValueError(MISSING_PROGRAM.format(role=role))
        return None
    if not isinstance(entry, dict) or 'argv' not in entry:
        raise ValueError(f'Invalid {role} entry in {settings()/"agents.json"}')
    return validated(entry['argv'])


def configure(role, path):
    if unattended():
        raise ValueError('an unattended lead cannot configure agent programs')
    argv = validated(read_json(path))
    folder = settings()
    private_dir(folder)
    with writer(folder, wait=True, filename='.agents.lock'):
        data = load()
        data[role] = dict(argv=argv, configured=datetime.now(timezone.utc).isoformat())
        dest = folder/'agents.json'
        publish(dest, encoded(data))
        if os.name != 'nt':
            dest.chmod(0o600)
    return dict(path=str(dest), role=role, **data[role])


def show():
    data = load()
    return dict(path=str(settings()/'agents.json'), lead=data.get('lead','not configured'),
                reviewer=data.get('reviewer','not configured'))


def executable(role):
    argv = configured(role)
    if not Path(argv[0]).is_file() or not os.access(argv[0], os.X_OK):
        raise ValueError(f'The configured {role} program cannot be executed: {argv[0]}')
    return argv


def watcher_reviewer(*, required=True):
    try:
        return executable('reviewer')
    except (OSError, ValueError):
        if required:
            raise ReviewerUnavailable(MISSING_PROGRAM.format(role='reviewer')) from None
        return None


def check(role, trial, timeout):
    from ..review import answer_text, first_line
    argv = executable(role)
    if timeout <= 0:
        raise ValueError('the timeout must be positive')
    result = dict(role=role, program=argv[0])
    if not trial:
        return result
    scratch = Path(gettempdir()).resolve()
    if scratch.is_relative_to(DATA) or any((p/'ledger.sqlite').exists() for p in (scratch, *scratch.parents)):
        raise ValueError('Choose a system temporary folder outside the checkout and calculation projects.')
    command = [CHECK_PROMPT if v == '{prompt}' else v for v in argv]
    with TemporaryDirectory(dir=scratch, prefix='dft-agent-') as folder, TemporaryFile(dir=scratch) as output:
        start = time.monotonic()
        with subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                              shell=False, start_new_session=os.name != 'nt') as child:
            try:
                code = child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Agent launchers (including Windows venv executables) can start a child process.
                if os.name == 'nt':
                    subprocess.run([Path(os.environ['SystemRoot'])/'System32/taskkill.exe','/PID',str(child.pid),'/T','/F'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    child.kill()
                else:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                code = None
        result.update(exit_code=code, seconds=round(time.monotonic()-start,3))
        output.seek(0)
        try:
            reply = answer_text(output.read())
        except ValueError as exc:
            reply = ''
            result['error'] = str(exc)
        result['first_line'] = next(iter(reply.splitlines()), '')
        if code != 0 or first_line(reply) != 'READY':
            result.setdefault('error', 'Agent check timed out.' if code is None else 'Agent check requires exit code zero and READY.')
    return result
