"""Check an unacknowledged launch against the local process named in its receipt."""
from datetime import datetime, timedelta, timezone
import os

from ..controller import questions
from ..io import read_json

# The receipt is written after the lead has started. A process created later than this
# after the receipt cannot be that lead: its process ID has been given to something else.
REUSE_MARGIN = timedelta(seconds=10)


def _windows_created(pid):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER for a PID that no longer exists
            raise ProcessLookupError(pid)
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        if code.value != 259:  # STILL_ACTIVE
            raise ProcessLookupError(pid)
        created, exited, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                      ctypes.byref(kernel_time), ctypes.byref(user_time)):
            raise ctypes.WinError(ctypes.get_last_error())
        ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime  # 100 ns since 1601-01-01 UTC
        return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=ticks // 10)
    finally:
        kernel.CloseHandle(handle)


def process_state(pid, launched):
    """Say whether the process that had this ID when the receipt was written at `launched` still runs.

    The program's path is not compared: a script interpreter, a launcher stub or an
    application alias would differ from the configured path while the lead is alive.
    """
    try:
        if os.name == 'nt':
            created = _windows_created(pid)
        else:
            os.kill(pid, 0)
            # A reused ID cannot be told apart here. The ordinary lease covers that case.
            return 'alive'
    except ProcessLookupError:
        return 'ended'
    except OSError:
        return 'unknown'
    return 'another process' if created > launched + REUSE_MARGIN else 'alive'


def check_lead(ctrl, db, result, probe):
    now = ctrl.transport.now
    claims = db.execute("""SELECT token,max(deliveries) AS deliveries FROM events
                           WHERE launched=1 AND acknowledged=0 AND expires>? GROUP BY token""", (now,)).fetchall()
    for token, deliveries in claims:
        try:
            receipt = read_json(ctrl.root/'reviews'/f'events-{token}.launch.json')
            launched = datetime.fromisoformat(receipt['time'])
            age = datetime.now(timezone.utc) - launched
            pid = receipt['pid']
            if age.total_seconds() < 60 or type(pid) != int or not 0 < pid <= 0xffffffff:
                continue
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            continue
        try:
            state = probe(pid, launched)
        except Exception:
            # An unavailable local process query must leave the ordinary lease intact.
            continue
        if state not in ('ended', 'another process'):
            continue
        result['lead_ended'] = dict(token=token, pid=pid)
        if deliveries < 3:
            db.execute("""UPDATE events SET launched=0,token=NULL,expires=?+60*(1 << (deliveries-1))
                          WHERE token=? AND launched=1 AND acknowledged=0 AND expires>?""", (now, token, now))
        elif db.execute("""SELECT 1 FROM events a JOIN events q ON q.id=json_extract(a.detail,'$.question')
                           WHERE a.state='answer' AND a.deliveries=0 AND a.acknowledged=0 AND q.state='lead'""").fetchone():
            # The original lease expired before the user answered, and its successor also ended.
            db.execute('UPDATE events SET launched=0,token=NULL,expires=NULL WHERE token=? AND acknowledged=0', (token,))
        elif not any(q['kind']=='lead' and q['state']=='open' for q in questions.questions(ctrl, db)):
            found = ('The lead program ended three times without acknowledging its events. '
                     'Check that it can start, is signed in and is within its usage limit, then answer to try again.')
            detail = dict(token=token, roots=[], jobs=[], steps=[],
                          choices=[['try the lead again', '0 additional core-hours']])
            number = questions.record(ctrl, db, 'lead', found, detail)
            db.execute('UPDATE events SET acknowledged=1 WHERE id=?', (number,))
            result['lead_question'] = number
