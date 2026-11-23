"""Run a configured reviewer or start a lead for a current event claim."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from ..io import DATA, encoded, publish, read_json
from ..watch import validate_wake


def agent_command(config, template, values):
    argv = read_json(config)
    validate_wake(argv, '{prompt}')
    if Path(argv[0]).suffix.lower() in ('.cmd', '.bat'):
        raise ValueError('agent requires a directly executable program')
    source = (DATA/'agents'/template).read_text(encoding='utf-8')
    def replace(match):
        name = match[1]
        if name not in values:
            raise ValueError('unknown prompt placeholder: ' + name)
        return str(values[name])
    prompt = re.sub(r'\{([^{}]*)\}', replace, source)
    return [prompt if arg == '{prompt}' else arg for arg in argv]


def invoke_reviewer(ctrl, packet, config, timeout=1800):
    from ..review import answer_text, record, verify
    if timeout <= 0:
        raise ValueError('review timeout must be positive')
    with ctrl.ledger.transaction() as db:
        folder, _, evidence = verify(ctrl, db, packet)
    argv = agent_command(config, 'review-prompt.md', dict(packet=folder))
    log = ctrl.root/'reviews'/(folder.name+'.stderr.log')
    with log.open('ab') as err:
        try:
            result = subprocess.run(argv, shell=False, cwd=folder, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=err, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ValueError(f'reviewer timeout after {timeout} seconds') from None
    if result.returncode:
        raise ValueError(f'reviewer exited with non-zero status {result.returncode}. See {log}')
    return record(ctrl, folder, answer_text(result.stdout), expected_packet=evidence[-1], reviewer_program=argv[0])


def wake(ctrl, packet, config):
    packet = Path(packet).resolve()
    if packet.parent != ctrl.root/'reviews' or not re.fullmatch(r'events-[0-9a-f]{32}\.json', packet.name):
        raise ValueError('expected an event packet of this project')
    with ctrl.ledger.transaction() as db:
        data = json.loads(ctrl.ledger.verified(db, packet))
        token = data['claim_token']
        ids = [row[0] for row in db.execute('SELECT id FROM events WHERE token=? AND acknowledged=0 AND expires>? ORDER BY id',
                                            (token, ctrl.transport.now))]
        if (not ids or ids != data['event_ids'] or data['project_id'] != ctrl.project or packet.stem != 'events-'+token):
            raise ValueError('event packet has no current claim')
        receipt = packet.with_suffix('.launch.json')
        if receipt.exists():
            raise ValueError('lead already launched for this claim')
        command = [sys.executable, str(DATA/'dft')]
        values = dict(project=ctrl.root, repository=DATA, packet=packet, events=' '.join(map(str, ids)), token=token,
                      dft=subprocess.list2cmdline(command) if os.name == 'nt' else shlex.join(command))
        argv = agent_command(config, 'wake-prompt.md', values)
        flags = dict(start_new_session=True)
        if os.name == 'nt':
            flags = dict(creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
        log = packet.with_name('wake-'+token+'.log')
        with log.open('ab') as stream:
            child = subprocess.Popen(argv, cwd=ctrl.root, shell=False, stdin=subprocess.DEVNULL,
                                     stdout=stream, stderr=stream, env=dict(os.environ, AGENTDFT_UNATTENDED='1'), **flags)
        launch = dict(time=datetime.now(timezone.utc).isoformat(), pid=child.pid,
                      log=log.relative_to(ctrl.root).as_posix(), program=argv[0])
        publish(receipt, encoded(launch))
    return launch
