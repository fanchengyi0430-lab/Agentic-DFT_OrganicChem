"""Project-relative artifacts and UTF-8 publication."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sysconfig
from tempfile import TemporaryDirectory
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[2]
DATA = SOURCE if (SOURCE / 'references/pilots/ethylene.json').is_file() else Path(sysconfig.get_path('data')) / 'share/agentdft'
EXAMPLE = DATA / 'examples/ethylene'
SIM_SITE = DATA / 'tests/fixtures/simulator.toml'


def read_json(path):
    return json.loads(path.read_bytes())


def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')


def digest(data):
    return sha256(data).hexdigest()


def _unlink_readonly(func, path, error):
    if func != os.unlink or not isinstance(error[1], PermissionError) or os.path.islink(path):
        raise error[1]
    os.chmod(path, 0o600)
    func(path)


@contextmanager
def project_stage(parent):
    if os.name != 'nt' or parent is None:
        with TemporaryDirectory(dir=parent) as tmp:
            yield Path(tmp)
        return
    # On Windows mkdtemp installs its own protected DACL. Ordinary mkdir inherits.
    stage = Path(parent)/('.stage-'+uuid4().hex)
    stage.mkdir()
    try:
        yield stage
    finally:
        shutil.rmtree(stage, onerror=_unlink_readonly)


def publish(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + uuid4().hex + '.partial')
    try:
        with tmp.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
