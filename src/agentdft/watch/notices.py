"""Show desktop notices for open questions while the watcher owns the tick lock."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import sys
import time
from xml.parsers.expat import ExpatError

from ..io import encoded, publish, read_json

TITLE = 'Agentic DFT: a question is waiting'
TIMEOUT = 15
POWERSHELL = r"""$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime]
$xml = [Windows.Data.Xml.Dom.XmlDocument]::new()
$xml.LoadXml('<toast><visual><binding template=''ToastGeneric''><text/><text/></binding></visual></toast>')
$nodes = $xml.GetElementsByTagName('text')
[void]$nodes.Item(0).AppendChild($xml.CreateTextNode($env:AGENTDFT_NOTICE_TITLE))
[void]$nodes.Item(1).AppendChild($xml.CreateTextNode($env:AGENTDFT_NOTICE_BODY))
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($toast)"""
APPLESCRIPT = """on run argv
    display notification (item 2 of argv) with title (item 1 of argv)
end run"""


def notice_command(platform, title, body):
    if platform == 'win32':
        exe = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        return ([str(exe), '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', POWERSHELL],
                dict(os.environ, AGENTDFT_NOTICE_TITLE=title, AGENTDFT_NOTICE_BODY=body))
    return ['/usr/bin/osascript', '-e', APPLESCRIPT, title, body], None


def enabled(platform, no_notice=False):
    return (platform in ('win32', 'darwin') and not no_notice
            and os.environ.get('AGENTDFT_NOTICE', '').lower() != 'off')


def _show(platform, folder, question, deadline):
    from .registration import command_line
    command = 'Run: dft status --project ' + command_line([folder], platform)
    body = f"{folder}\n{question['kind']}: {question['title'][:120]}\n{command}"
    try:
        argv, env = notice_command(platform, TITLE, body)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return dict(state='failed', reason='timed out')
        subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=remaining, check=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return dict(state='shown')
    except subprocess.TimeoutExpired:
        reason = 'timed out'
    except subprocess.CalledProcessError as exc:
        reason = f'exit status {exc.returncode}'
    except (FileNotFoundError, KeyError):
        reason = 'notifier unavailable'
    except Exception as exc:
        # Even an unusable launcher or argument must leave collection and wake delivery intact.
        reason = type(exc).__name__
    return dict(state='failed', reason=reason)


def _records(root):
    try:
        return read_json(root/'watch/notices.json')
    except FileNotFoundError:
        return {}


def question_notices(ctrl, no_notice):
    # The opening decision supplies its own title. Findings can contain paths and energies.
    try:
        with ctrl.ledger.reading() as db:
            opened = db.execute("""SELECT e.id,e.state AS kind,d.question AS title
                FROM events e JOIN decisions d ON d.id=e.question WHERE NOT EXISTS
                (SELECT 1 FROM decisions a WHERE a.supersedes=d.id AND a.question!='Update cap question')
                ORDER BY e.id""").fetchall()
    except sqlite3.Error:
        return [dict(state='failed', reason='open questions unavailable')]
    if not opened:
        return []
    try:
        records = _records(ctrl.root)
        due = []
        for q in opened:
            prior = records.get(str(q['id']), {})
            # The tick lock is held, so a record still marked sending was left by a tick that ended
            # before it could confirm. A second notice costs the user nothing and a lost one costs
            # the run its wait, so that delivery is tried again within the same three attempts.
            if prior.get('state') != 'shown' and prior.get('attempts', 0) < 3:
                due.append(q)
        if not due or not enabled(sys.platform, no_notice):
            return [dict(question=q['id'], state='off') for q in due]

        path = ctrl.root/'watch/notices.json'
        stamp = datetime.now(timezone.utc).isoformat()
        for q in due:
            key = str(q['id'])
            records[key] = dict(state='sending', attempts=records.get(key, {}).get('attempts', 0)+1, time=stamp)
        # Counted before delivery, so that an interrupted tick cannot repeat a notice without limit.
        publish(path, encoded(records))
        deadline = time.monotonic() + TIMEOUT
        with ThreadPoolExecutor() as pool:
            deliveries = [pool.submit(_show, sys.platform, ctrl.root.name, q, deadline) for q in due]
            results = []
            for q, delivery in zip(due, deliveries):
                outcome = delivery.result()
                records[str(q['id'])].update(outcome)
                results.append(dict(question=q['id'], **outcome))
        publish(path, encoded(records))
        return results
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        return [dict(question=q['id'], state='failed', reason='notice record unavailable') for q in opened]


def notice_status(root, platform):
    # Both scheduler definitions contain the same tick arguments, including in older projects.
    definition = root/'watch/watch-agent.plist'
    setting = 'off'
    if enabled(platform):
        try:
            args = plistlib.loads(definition.read_bytes())['ProgramArguments']
            setting = 'off' if '--no-notice' in args else 'on'
        except FileNotFoundError:
            setting = 'on'
        except (OSError, ValueError, KeyError, TypeError, ExpatError, plistlib.InvalidFileException):
            setting = 'unknown'
    result = dict(desktop_notices=setting, failed_notices=[])
    try:
        for key, record in _records(root).items():
            if record['state'] in ('failed', 'sending'):
                result['failed_notices'].append(dict(question=int(key), attempts=record['attempts'],
                                                    reason=record.get('reason', 'delivery not confirmed')))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        result['notice_error'] = 'notice record unavailable'
    return result
