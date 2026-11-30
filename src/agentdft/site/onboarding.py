"""Private, per-user connection settings. Only explicitly supplied site values are accepted."""
import base64
import csv
import ctypes
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from ..io import DATA, digest, encoded, publish
from ..ledger.locking import writer
from ..transport.helper import identifier, positive
from . import load

POLICY = ('id', 'user', 'partition', 'account', 'constraint', 'nodes', 'module', 'profile', 'executable',
          'remote_root', 'root_variable', 'root_value', 'scratch', 'scratch_policy', 'scheduler', 'cores_max',
          'memory_gb_max', 'minutes_max', 'cores_per_unit', 'overtime_seconds', 'round_seconds',
          'bounded_charges', 'revision', 'login_mode')
CONNECTION = ('host', 'port', 'host_key', 'fingerprint', 'ssh_argv', 'pilot_status', 'large_file_bytes')


def settings():
    if 'DFT_SETTINGS_DIR' in os.environ:
        root = Path(os.environ['DFT_SETTINGS_DIR'])
    elif sys.platform == 'win32':
        root = Path(os.environ['USERPROFILE']) / '.agentdft'
    else:
        root = Path.home() / 'Library/Application Support/agentdft'
    root = root.resolve()
    if root.is_relative_to(DATA) and not root.is_relative_to(DATA / '.test-tmp'):
        raise ValueError('private settings must be outside the checkout')
    if any((ancestor / 'ledger.sqlite').is_file() for ancestor in (root, *root.parents)):
        raise ValueError('private settings must be outside calculation projects')
    return root


@lru_cache(maxsize=1)
def sid():
    tool = Path(os.environ['SystemRoot']) / 'System32/whoami.exe'
    value = subprocess.check_output([tool, '/user', '/fo', 'csv', '/nh']).decode('oem')
    return next(csv.reader([value.strip()]))[-1]


def private_dir(path, *, system_admins=False):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != 'nt':
        if path.stat().st_uid != os.getuid():
            raise ValueError('private settings owner mismatch')
        path.chmod(0o700)
        return
    # Name the user explicitly so files owned by a sandbox account remain accessible.
    adv = ctypes.windll.advapi32
    sd = ctypes.c_void_p()
    sddl = 'D:P(A;OICI;FA;;;' + sid() + ')'
    if system_admins:
        sddl += '(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)'
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), None):
        raise ctypes.WinError()
    try:
        if not adv.SetFileSecurityW(str(path), 0x80000004, sd):
            raise ctypes.WinError()
    finally:
        ctypes.windll.kernel32.LocalFree(sd)


def folder(name):
    return settings() / identifier(name, 'site alias')


def policy(site):
    return {key: site[key] for key in POLICY if key in site}


def cache_policy(ledger, db, site, fingerprint):
    path = ledger.root/'watch/site-policy.json'
    # The unattended publisher can recognize a host in quoted prose without its connection settings.
    data = encoded(dict(policy(site), policy_sha256=fingerprint, host_sha256=digest(site['host'].lower().encode())))
    if not path.exists() or path.read_bytes() != data:
        if path.exists():
            path.chmod(0o600)
        publish(path, data)
    path.chmod(0o444)
    ledger.artifact(db, path, 'site-policy')


def binding(site):
    # Acceptance is a result. Publishing it must preserve the approved policy and session.
    return digest(encoded({k: v for k, v in site.items() if k != 'pilot_status'}))


def matches_binding(site, fingerprint):
    if fingerprint in (binding(site), digest(encoded(site))):
        return True
    # Older approvals included the pending result in the policy hash. A successful
    # pilot can publish its result while that project's single point is outstanding.
    return site['pilot_status'] == 'passed' and fingerprint == digest(encoded(dict(site, pilot_status='pending')))


def checked(path):
    site = load(path)
    if site['login_mode'] not in ('direct', 'session') or set(site) - set(POLICY + CONNECTION):
        raise ValueError('unknown live profile fields or login mode')
    key = site['host_key'].split()
    if len(key) != 2 or key[0] not in ('ssh-ed25519', 'ecdsa-sha2-nistp256', 'ssh-rsa'):
        raise ValueError('expected one host public key, type and base64 only')
    blob = base64.b64decode(key[1], validate=True)
    if blob[:4+len(key[0])] != len(key[0]).to_bytes(4, 'big') + key[0].encode():
        raise ValueError('invalid host public key type')
    fingerprint = 'SHA256:' + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip('=')
    if fingerprint != site['fingerprint']:
        raise ValueError('trusted fingerprint and supplied host public key differ')
    argv = site.setdefault('ssh_argv', ['ssh'])
    if not isinstance(argv, list) or not argv or not all(isinstance(v, str) and v and '\0' not in v for v in argv):
        raise ValueError('invalid SSH argument vector')
    # No user-supplied ssh switches can override host checking or enable proxy commands.
    if len(argv) != 1 or Path(argv[0]).name.lower() not in ('ssh', 'ssh.exe'):
        if not (len(argv) == 3 and Path(argv[0]).resolve() == Path(sys.executable).resolve()
                and argv[1] == '-B' and Path(argv[2]).resolve() == DATA / 'tests/live/standin.py'
                and settings().is_relative_to(DATA / '.test-tmp')):
            raise ValueError('expected OS ssh executable or offline test stand-in')
    positive(site.setdefault('large_file_bytes', 2000000000), 'large file threshold')
    return site


def onboard(name, path):
    site = checked(path)
    if site['id'] != name:
        raise ValueError('site alias mismatch')
    dest = folder(name)
    private_dir(settings())
    private_dir(dest)
    with writer(dest, wait=True, filename='.profile.lock'):
        prior = dest / 'site.toml'
        site['pilot_status'] = 'pending'
        try:
            previous = checked(prior)
        except (FileNotFoundError, ValueError, KeyError):
            previous = None
        if previous and binding(previous) == binding(site):
            site['pilot_status'] = previous['pilot_status']
        _write_site(dest, site)
    return dict(site=name, login=site['login_mode'], policy_sha256=binding(site), pilot_cap_core_hours=4)


def _write_site(dest, site):
    data = ''.join(k + ' = ' + json.dumps(v, ensure_ascii=False) + '\n' for k, v in site.items()).encode()
    publish(dest / 'site.toml', data)


def mark_passed(site):
    dest = folder(site['id'])
    with writer(dest, wait=True, filename='.profile.lock'):
        current = named(site['id'])
        if binding(current) != binding(site):
            raise ValueError('site policy changed before pilot acceptance')
        if current['pilot_status'] != 'passed':
            _write_site(dest, dict(current, pilot_status='passed'))


def named(name):
    path = folder(name) / 'site.toml'
    if (not path.exists() and sys.platform == 'win32' and 'DFT_SETTINGS_DIR' not in os.environ
            and os.environ.get('LOCALAPPDATA')):
        old = Path(os.environ['LOCALAPPDATA']) / 'agentdft' / name / 'site.toml'
        if old.is_file():
            raise ValueError(f'Found the old profile at {old}. Run dft site onboard --site {name} --file "{old}".')
    site = checked(path)
    if site['id'] != name:
        raise ValueError('private site binding mismatch')
    return site
