"""Build the checkout environment using the interpreter selected by the native launcher."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

IMPORTS = 'import rdkit, numpy, matplotlib'


def interpreter(folder):
    return folder / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def install(root, runtime, lock, wheels=None, dry_run=False, runner=subprocess.run):
    marker = dict(runtime_sha256=json.loads(runtime.read_bytes())['sha256'], lock_sha256=sha256(lock.read_bytes()).hexdigest())
    target = root/'.venv'
    # Keep ambient pip configuration, PYTHONPATH and user packages out of the installation and smoke check.
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(('PIP_', 'PYTHON'))}
    env.update(PIP_CONFIG_FILE=os.devnull, PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               PIP_DISABLE_PIP_VERSION_CHECK='1', PIP_NO_CACHE_DIR='1')

    def run(*args):
        command = list(map(str, args))
        print('Run ' + subprocess.list2cmdline(command), flush=True)
        if not dry_run:
            runner(command, cwd=root, env=env, check=True)

    if os.path.lexists(target):
        try:
            current = json.loads((target/'agentdft-env.json').read_bytes())
        except (OSError, ValueError):
            current = None
        if current != marker or not interpreter(target).is_file():
            raise ValueError(f'The environment at {target} is incomplete or belongs to another installation. Move or delete it before installing.')
        try:
            run(interpreter(target), '-c', IMPORTS)
        except (OSError, subprocess.CalledProcessError):
            raise ValueError(f'The environment at {target} failed its import check. Move or delete it before installing.') from None
        print(f'{"Would reuse" if dry_run else "Already installed in"} {target}.')
        return

    partial = root/('.venv-' + uuid4().hex + '.partial')
    python = interpreter(partial)
    options = ['--no-index', '--find-links', wheels] if wheels else []
    if not dry_run:
        partial.mkdir()
    try:
        run(sys.executable, '-m', 'venv', partial)
        run(python, '-m', 'pip', 'install', '--no-deps', '--only-binary', ':all:', '--require-hashes', '-r', lock, *options)
        run(python, '-c', IMPORTS)
        run(python, root/'dft', '--help')
        print(f'Write the installer marker in {partial} and rename the folder to {target}.')
        if not dry_run:
            (partial/'agentdft-env.json').write_text(json.dumps(marker)+'\n', encoding='utf-8')
            partial.rename(target)
    finally:
        if not dry_run and partial.exists():
            shutil.rmtree(partial)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--lock', type=Path, required=True)
    parser.add_argument('--from', dest='wheels', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        install(Path(__file__).resolve().parents[1], args.runtime.resolve(), args.lock.resolve(),
                args.wheels.resolve() if args.wheels else None, args.dry_run)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
