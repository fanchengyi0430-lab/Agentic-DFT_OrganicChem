"""A user-launched broker. SSH owns the console prompt; IPC carries only typed JSON."""
import base64
import ctypes
import json
from hashlib import sha256
from multiprocessing import AuthenticationError, connection
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import subprocess
import tempfile
import threading
from uuid import uuid4

from ..io import encoded, publish
from ..ledger.locking import writer
from ..site.onboarding import binding, folder, matches_binding, sid
from ..transport import helper
from ..transport.ssh import AccessError, hello, ssh_args, unpack, verified_ready

SIGN_IN = 'Session unavailable. Sign in again with dft session open in your own terminal.'


def endpoint(site):
    return folder(site['id']) / 'session.json'


def local_call(site, message):
    try:
        info = json.loads(endpoint(site).read_bytes())
        if info['policy'] != binding(site):
            raise AccessError(SIGN_IN)
        key = base64.b64decode(info['key'], validate=True)
        with connection.Client(info['address'], authkey=key) as client:
            client.send_bytes(encoded(message))
            if not client.poll(180):
                raise AccessError(SIGN_IN)
            reply = json.loads(client.recv_bytes(helper.FRAME_LIMIT))
    except (OSError, EOFError, AuthenticationError) as exc:
        raise AccessError(SIGN_IN) from exc
    if reply.get('access'):
        raise AccessError(SIGN_IN)
    return unpack(reply)


def request(site, req, project=None):
    return local_call(site, dict(control='request', request=req, project=str(project) if project else None))


def manage(site, action):
    try:
        return local_call(site, dict(control=action))
    except AccessError:
        return dict(connected=False, message=SIGN_IN)


def check_project(site, req, project):
    if req.get('op') == 'preflight':
        helper.check_keys(req, 'op')
        return
    if req.get('op') not in ('submit', 'status', 'collect', 'cancel'):
        raise ValueError('unsupported remote operation')
    ident = req['identity']
    location = Path(project).resolve() / 'ledger.sqlite'
    db = sqlite3.connect(location.as_uri() + '?mode=ro', uri=True)
    try:
        row = db.execute('SELECT a.identity,p.id,a.reserved FROM attempts a, project p WHERE a.id=?',
                         (ident['attempt'],)).fetchone()
        if not row or json.loads(row[0]) != ident or row[1] != ident['project']:
            raise ValueError('operation does not match an admitted attempt')
        plan = (location.parent / 'plan/plan.json').read_bytes()
        ref = json.loads(plan)['site']
        if (ref['id'] != site['id'] or not matches_binding(site, ref['policy_sha256'])
                or not db.execute('SELECT 1 FROM attempts WHERE id=? AND plan_hash=?',
                                  (ident['attempt'], sha256(plan).hexdigest())).fetchone()):
            raise ValueError('project belongs to a different site or plan')
        if req['op'] == 'submit' and (row[2] <= 0 or not db.execute(
                "SELECT 1 FROM decisions WHERE actor='user' AND decision='approve' AND scope=?", (row[1],)).fetchone()):
            raise ValueError('missing approved reservation')
    finally:
        db.close()


if os.name == 'nt':
    import _winapi
    from ctypes import wintypes

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('descriptor', ctypes.c_void_p), ('inherit', wintypes.BOOL)]

    class PrivatePipe(connection.PipeListener):
        """Use the multiprocessing message transport with an explicit user DACL."""
        def _new_handle(self, first=False):
            descriptor = ctypes.c_void_p()
            sddl = 'D:P(A;;GA;;;' + sid() + ')'
            if not ctypes.windll.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                    sddl, 1, ctypes.byref(descriptor), None):
                raise ctypes.WinError()
            try:
                attr = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
                flags = _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED
                if first:
                    flags |= _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE
                reject_remote_clients = 0x8
                mode = _winapi.PIPE_TYPE_MESSAGE | _winapi.PIPE_READMODE_MESSAGE | reject_remote_clients
                return _winapi.CreateNamedPipe(self._address, flags, mode, _winapi.PIPE_UNLIMITED_INSTANCES,
                                               connection.BUFSIZE, connection.BUFSIZE, 0, ctypes.addressof(attr))
            finally:
                ctypes.windll.kernel32.LocalFree(descriptor)


def handle_clients(listener, proc, key, site):
    while True:
        try:
            with listener.accept() as client:
                connection.deliver_challenge(client, key)
                connection.answer_challenge(client, key)
                msg = json.loads(client.recv_bytes(helper.FRAME_LIMIT))
                action = msg['control']
                try:
                    if action == 'request':
                        helper.check_keys(msg, 'control project request')
                        check_project(site, msg['request'], msg['project'])
                        try:
                            helper.send(proc.stdin, msg['request'])
                            reply = json.loads(helper.read_frame(proc.stdout))
                        except (EOFError, OSError):
                            client.send_bytes(encoded(dict(access=True)))
                            return
                    elif action in ('status', 'close'):
                        helper.check_keys(msg, 'control')
                        reply = dict(ok=True, result=dict(connected=action == 'status' and proc.poll() is None))
                    else:
                        raise ValueError('unknown broker control')
                except (KeyError, ValueError, TypeError, OSError, sqlite3.Error) as exc:
                    reply = dict(ok=False, error=str(exc))
                client.send_bytes(encoded(reply))
                if action == 'close' and reply['ok']:
                    return
        except (AuthenticationError, EOFError, OSError, ValueError, TypeError, KeyError):
            continue


def open_broker(site):
    if site['login_mode'] != 'session':
        raise ValueError('site must use session mode')
    private = folder(site['id'])
    with writer(private) as acquired:
        if not acquired:
            raise ValueError('a session is already opening or serving this site')
        # A stale descriptor can only be removed by the new holder of the site lock.
        path = endpoint(site)
        path.unlink(missing_ok=True)
        proc = subprocess.Popen(ssh_args(site, True), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                env=dict(os.environ, SSH_ASKPASS_REQUIRE='never'))
        sock_dir = listener = None
        try:
            proc.stdin.write(hello(site, True))
            proc.stdin.flush()
            verified_ready(proc.stdout)
            key = secrets.token_bytes(32)
            if os.name == 'nt':
                address = r'\\.\pipe\dft-' + uuid4().hex
                listener = PrivatePipe(address)
            else:
                # sockaddr_un has a small platform-dependent byte limit.
                sock_dir = tempfile.TemporaryDirectory(prefix='dft-', dir='/tmp')
                address = str(Path(sock_dir.name) / 's')
                listener = connection.Listener(address, family='AF_UNIX')
                os.chmod(address, 0o600)
            publish(path, encoded(dict(address=address, key=base64.b64encode(key).decode(), policy=binding(site))))
            if os.name != 'nt':
                path.chmod(0o600)
            print('Session ready. Leave this terminal open.', file=sys.stderr, flush=True)
            service = threading.Thread(target=handle_clients, args=(listener, proc, key, site), daemon=True)
            service.start()
            while service.is_alive() and proc.poll() is None:
                service.join(0.25)
            return dict(connected=False)
        except (EOFError, BrokenPipeError, ConnectionError) as exc:
            raise AccessError(SIGN_IN + ' Check the trusted host key, Python and remote root.') from exc
        finally:
            path.unlink(missing_ok=True)
            if listener:
                listener.close()
            if sock_dir:
                sock_dir.cleanup()
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()


def enable_login_method(site, method):
    """Opt-in login methods. Planned interface under specification §11."""
    raise NotImplementedError('Opt-in login methods not implemented (spec §11)')
