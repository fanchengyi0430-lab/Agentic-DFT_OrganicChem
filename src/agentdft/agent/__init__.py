"""Run a configured reviewer or start a lead for a current event claim."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from ..io import DATA, digest, encoded, publish, read_json
from .config import configured, validated


def agent_command(config, template, values):
    argv = validated(config if isinstance(config, list) else read_json(config))
    source = (DATA/'agents'/template).read_text(encoding='utf-8')
    def replace(match):
        name = match[1]
        if name not in values:
            raise ValueError('unknown prompt placeholder: ' + name)
        return str(values[name])
    prompt = re.sub(r'\{([^{}]*)\}', replace, source)
    return [prompt if arg == '{prompt}' else arg for arg in argv]


def invoke_reviewer(ctrl, packet, config=None, timeout=1800):
    from ..review import answer_text, record, verify
    if timeout <= 0:
        raise ValueError('review timeout must be positive')
    if config is None:
        program = configured('reviewer')
        source, fingerprint = 'configured reviewer', digest(encoded(program))
    else:
        if os.environ.get('AGENTDFT_UNATTENDED'):
            raise ValueError('an unattended lead may start only the configured reviewer')
        raw = config.read_bytes()
        program = validated(json.loads(raw))
        source, fingerprint = 'reviewer given on the command line', digest(raw)
    with ctrl.ledger.transaction() as db:
        folder, _, evidence = verify(ctrl, db, packet)
    argv = agent_command(program, 'review-prompt.md', dict(packet=folder))
    log = ctrl.root/'reviews'/(folder.name+'.stderr.log')
    with log.open('ab') as err:
        try:
            result = subprocess.run(argv, shell=False, cwd=folder, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=err, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ValueError(f'reviewer timeout after {timeout} seconds') from None
    if result.returncode:
        raise ValueError(f'reviewer exited with non-zero status {result.returncode}. See {log}')
    return record(ctrl, folder, answer_text(result.stdout), expected_packet=evidence[-1],
                  reviewer_program=(program[0], source, fingerprint))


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
        if configured('reviewer', required=False):
            values['reviewer'] = (f'A reviewer program is configured on this computer. Start it with `{values["dft"]} '
                f'review run --project "{ctrl.root}" --packet PACKET_FOLDER`; the tool records the reviewer\'s answer itself. '
                'Only AGREE releases the jobs. After DISAGREE or CANNOT TELL, record what you found with `dft job assess` '
                'and do not start another reviewer for the same checkpoint.')
        else:
            values['reviewer'] = ('No reviewer program is configured on this computer: leave the checkpoint and say in the '
                                  'handoff that it waits for a reviewer.')
        argv = agent_command(config or configured('lead'), 'wake-prompt.md', values)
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
