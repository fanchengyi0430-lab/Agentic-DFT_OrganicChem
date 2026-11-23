"""Framed requests over the OS SSH client. The only remote command is a fixed bootstrap."""
import base64
from contextlib import contextmanager, nullcontext
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time

from ..io import digest, encoded, publish
from ..site.onboarding import binding, folder, policy
from . import helper

SOURCE = Path(helper.__file__).read_bytes()
HASH = digest(SOURCE)
# All program text and its hash are shipped by the controller. Nothing from a
# profile or operation is interpolated into the SSH server's shell command.
BOOT = """import hashlib,sys
s=sys.stdin.buffer
b=s.read(%d)
if hashlib.sha256(b).hexdigest()!=%r: raise ValueError('helper fingerprint mismatch')
ns={}
exec(compile(b,'remote-helper','exec'),ns)
ns['bootstrap'](b,s,sys.stdout.buffer)
""" % (len(SOURCE), HASH)
COMMAND = shlex.join(['python3', '-I', '-B', '-c', BOOT])


class AccessError(OSError):
    pass


def ssh_args(site, interactive):
    dest = folder(site['id'])
    known = dest / ('known-hosts-' + binding(site))
    alias = site['host'] if site['port'] == 22 else '[%s]:%s' % (site['host'], site['port'])
    publish(known, (alias + ' ' + site['host_key'] + '\n').encode())
    # ssh_config option values are parsed even when passed as separate argv entries.
    path = known.as_posix()
    if any(c in path for c in '"%\r\n$'):
        raise ValueError('unsupported character in known-hosts path')
    return [*site['ssh_argv'], '-F', 'none', '-T', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'UserKnownHostsFile="' + path + '"', '-o', 'GlobalKnownHostsFile=none',
            '-o', 'VerifyHostKeyDNS=no', '-o', 'UpdateHostKeys=no', '-o', 'ForwardAgent=no',
            '-o', 'ClearAllForwardings=yes', '-o', 'ControlMaster=no', '-o', 'ConnectTimeout=20',
            '-o', 'ServerAliveInterval=30', '-o', 'ServerAliveCountMax=3',
            '-o', 'BatchMode=' + ('no' if interactive else 'yes'), '-p', str(site['port']),
            '-l', site['user'], '--', site['host'], COMMAND]


def hello(site, serve):
    return SOURCE + helper.frame(encoded(dict(site=policy(site), serve=serve)))


def unpack(reply):
    if not reply['ok']:
        raise ValueError(reply['error'])
    return reply['result']


def verified_ready(stream):
    if json.loads(helper.read_frame(stream)) != {'ready': HASH}:
        raise ValueError('installed helper did not confirm its hash')


def batch_flags():
    return subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' and Path(sys.executable).name.lower() == 'pythonw.exe' else 0


def direct(site, req):
    argv = ssh_args(site, False)
    try:
        proc = subprocess.run(argv, input=hello(site, False) + helper.frame(encoded(req)),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180, creationflags=batch_flags())
        if proc.returncode:
            raise AccessError('SSH or helper startup failed. Check trusted host key, login, Python and private remote root.')
        stream = io.BytesIO(proc.stdout)
        verified_ready(stream)
        return unpack(json.loads(helper.read_frame(stream)))
    except (EOFError, subprocess.TimeoutExpired) as exc:
        raise AccessError('SSH connection interrupted. Restore cluster access and reconcile the existing intent.') from exc


@contextmanager
def direct_collection(site):
    # One batch-mode SSH process for inventory, negotiated offsets and all chunks.
    proc = subprocess.Popen(ssh_args(site, False), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=batch_flags())
    try:
        proc.stdin.write(hello(site, True))
        proc.stdin.flush()
        verified_ready(proc.stdout)
        def exchange(op, **values):
            if op != 'collect':
                raise ValueError('collection channel accepts only collect')
            helper.send(proc.stdin, dict(op=op, **values))
            return unpack(json.loads(helper.read_frame(proc.stdout)))
        yield exchange
    except (EOFError, BrokenPipeError, ConnectionError) as exc:
        raise AccessError('SSH collection interrupted. Restore access and resume.') from exc
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()


class SshTransport:
    def __init__(self, site, project=None):
        self.site = site
        self.project = project

    @property
    def now(self):
        return int(time.time())

    def request(self, op, **values):
        req = dict(op=op, **values)
        if self.site['login_mode'] == 'direct':
            return direct(self.site, req)
        from ..session import request
        return request(self.site, req, self.project)

    def preflight(self):
        record = folder(self.site['id']) / 'preflight.json'
        evidence = dict(policy_sha256=binding(self.site), checked_at=self.now)
        try:
            result = self.request('preflight')
            if result['sha256'] != HASH:
                raise ValueError('remote helper hash mismatch; reopen the session after a software update')
        except (OSError, ValueError) as exc:
            publish(record, encoded(dict(evidence, ok=False, error=str(exc))))
            raise
        result.update(evidence, ok=True)
        publish(record, encoded(result))
        return result

    def submit(self, identity, package, *, faults=()):
        if faults:
            raise ValueError('fault injection requires simulated transport')
        return self.request('submit', identity=identity,
                            package={k: base64.b64encode(v).decode() for k, v in package.items()})

    def status(self, identity):
        return self.request('status', identity=identity)

    def cancel(self, identity, scheduler_id, reason):
        return self.request('cancel', identity=identity, scheduler_id=scheduler_id, reason=reason)

    def collect(self, identity, destination=None, archive=True, before_transfer=None, renew=None):
        if destination is None:
            with tempfile.TemporaryDirectory(dir=self.project) as stage:
                self.collect(identity, Path(stage), False)
                return (Path(stage) / 'output.log').read_bytes()

        channel = direct_collection(self.site) if self.site['login_mode'] == 'direct' else nullcontext(self.request)
        with channel as exchange:
            return self._receive(exchange, identity, destination, archive, before_transfer, renew)

    def _receive(self, exchange, identity, destination, archive, before_transfer, renew):
        items = exchange('collect', identity=identity)
        if not isinstance(items, dict) or set(items) - set(helper.OUTPUTS):
            raise ValueError('invalid remote inventory')
        for item in items.values():
            helper.check_keys(item, 'size sha256')
            helper.token(item['sha256'], '[0-9a-f]{64}', 'digest')
            if type(item['size']) != int or item['size'] < 0:
                raise ValueError('invalid file size')
        selected = {k: v for k, v in items.items() if archive or k != 'output.chk'}
        if before_transfer:
            before_transfer(selected)
        for name, item in selected.items():
            path = destination / name
            if path.is_file() and helper.file_hash(path) == item['sha256']:
                continue
            partial = destination / (name + '.' + item['sha256'] + '.partial')
            with partial.open('ab') as out:
                if out.tell() > item['size']:
                    out.truncate(0)
                while out.tell() < item['size']:
                    if renew:
                        renew()
                    chunk = exchange('collect', identity=identity, name=name, offset=out.tell())
                    data = base64.b64decode(chunk['data'], validate=True)
                    if len(data) != min(helper.CHUNK, item['size'] - out.tell()):
                        raise IOError('incomplete chunk')
                    out.write(data)
            if helper.file_hash(partial) != item['sha256']:
                partial.unlink()
                raise IOError('collection digest mismatch')
            if renew:
                renew()
            partial.replace(path)
        return items
