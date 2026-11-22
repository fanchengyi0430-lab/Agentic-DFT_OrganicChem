"""Read and validate a private Slurm profile or the supplied rehearsal profile."""
from pathlib import Path
import tomllib

from ..transport.helper import allocation, identifier, positive, validate_policy


def load(path):
    with Path(path).open('rb') as stream:
        site = tomllib.load(stream)
    if site.get('login_mode') == 'simulated':
        site.setdefault('scratch_policy', 'fixed')
        site.setdefault('round_seconds', 1)
        site.setdefault('overtime_seconds', 0)
    elif site.get('login_mode') not in ('direct', 'session'):
        raise ValueError('invalid login mode')
    validate_policy(site)
    identifier(site.get('host'), 'host')
    if positive(site.get('port'), 'port') > 65535:
        raise ValueError('invalid port')
    if any(not isinstance(site.get(k), str) or not site[k].strip() for k in ('fingerprint', 'pilot_status')):
        raise ValueError('incomplete site identity')
    return site
