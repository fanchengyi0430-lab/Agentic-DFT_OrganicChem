"""Project-relative artifacts and UTF-8 publication."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sysconfig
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
