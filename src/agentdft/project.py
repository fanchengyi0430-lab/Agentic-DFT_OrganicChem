"""Initialize an immutable plan, protocol, input sources and ledger in a fresh directory."""
import datetime
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .io import DATA, EXAMPLE, SIM_SITE, digest, encoded, publish
from .graph import GATES
from .plan_check import inspect_plan, select_protocol
from .ledger import Ledger
from .site import load
from .site.onboarding import binding, cache_policy, named, private_dir, settings
from .notices import ARCHIVE_OFF


def check_plan(source, selected_site=None):
    site = name = None
    try:
        if selected_site:
            if Path(selected_site).is_file():
                site = load(selected_site)
            else:
                name = selected_site
                site = named(name)
    except (OSError,KeyError,ValueError) as exc:
        return inspect_plan(source,site_error=str(exc))[0]
    return inspect_plan(source,site,name,reference_root=DATA,default_pilot=Path(source).resolve()==EXAMPLE/'plan.json')[0]


def initialize(root, site_path=SIM_SITE, cap=None, *, site_name=None, large_file_bytes=None, archive_raw=True, plan_path=None, replay_dir=None):
    root = Path(root).resolve()
    if root.exists():
        raise ValueError('project destination must be new')
    live = site_name is not None
    site = named(site_name) if live else load(site_path)
    if live:
        if root.is_relative_to(settings()) or settings().is_relative_to(root):
            raise ValueError('settings and project must be separate')
        if root.is_relative_to(DATA) and not root.is_relative_to(DATA / '.test-tmp'):
            raise ValueError('live project must be outside the checkout')
        if cap is not None:
            raise ValueError('live pilot cap requires plan approval')
    source = Path(plan_path).resolve() if plan_path else EXAMPLE / 'plan.json'
    checked, plan, jobs, inputs = inspect_plan(source,site,site_name,reference_root=DATA,default_pilot=source==EXAMPLE/'plan.json')
    if checked['errors']:
        raise ValueError('\n'.join(e['place'] + ': ' + e['message'] for e in checked['errors']))
    if live and replay_dir:
        raise ValueError('replay logs require simulated transport')
    if live:
        plan['estimated_core_hours'] = checked['estimate_core_hours']
        if source==EXAMPLE/'plan.json':
            plan['question'] = 'Does ethylene qualify as a minimum on the approved site?'
        plan['site'] = dict(id=site_name, policy_sha256=binding(site))
    if live or large_file_bytes is not None or not archive_raw:
        plan['outputs']['archive_raw'] = archive_raw
        threshold = site.get('large_file_bytes', 2000000000) if large_file_bytes is None else large_file_bytes
        if type(threshold) != int or threshold < 1:
            raise ValueError('large-file threshold must be positive')
        plan['outputs']['large_file_bytes'] = threshold
    seconds = plan['cap_core_hours'] * 3600 if cap is None else cap
    if int(seconds) != seconds or not 0 <= seconds <= plan['cap_core_hours'] * 3600:
        raise ValueError('simulation cap must be within the pilot envelope')
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp) / 'project'
        if os.name == 'nt':
            private_dir(stage, system_admins=True)
        for folder in ('inputs', 'plan', 'runs', 'gates', 'reviews', 'results', 'archive'):
            (stage / folder).mkdir(parents=True)
        files = dict(inputs)
        files['plan/recovery.json'] = DATA/'references/recovery.json'
        for name in ('energy.json','si.json','plain-language.json'):
            files['plan/'+name] = DATA/'references'/name
        if any(j['kind'].startswith('constrained') for j in jobs.values()):
            files['plan/geometry-preparation.json'] = DATA / 'references/geometry-preparation.json'
        if plan.get('pilot') == 'ethylene':
            files.update({'plan/pilot.json': DATA / 'references/pilots/ethylene.json',
                          'plan/expected.json': EXAMPLE / 'expected.json'})
        for rule in (*set(GATES.values()), 'covalent_radii', 'bonded_radii', 'stereo', 'log_consistency', 'same_minimum', 'spin'):
            files[f'plan/rules/{rule}.json'] = DATA / 'references/gates' / (rule + '.json')
        # Preserve the gate and verdict fingerprints of plans using the original molecular checks:
        # closed-shell plans without a one-atom species or a counterion-placement competition.
        if not any(len(s['atoms'])==1 or s.get('multiplicity',1)>1 for s in plan['species']) and not any(
                c.get('kind')=='placement' for c in plan.get('energy',{}).get('competitions',[])):
            files['plan/rules/single_point.json'] = DATA/'references/gates/revisions/single_point-1.json'
        if not live:
            files['.sim/site.toml'] = Path(site_path)
            if replay_dir:
                for log in Path(replay_dir).glob('*.log'):
                    stem = re.sub(r'\.[1-9][0-9]*$', '', log.stem)
                    if stem in jobs:
                        files['.sim/replay/' + log.name] = log
        ledger = Ledger(stage)
        ledger.initialize(int(seconds), [(key, GATES[j["kind"]], j.get("parent")) for key, j in jobs.items()])
        with ledger.transaction() as db:
            for name, source in files.items():
                if (live or large_file_bytes is not None or not archive_raw) and name == 'plan/plan.json':
                    publish(stage / name, encoded(plan))
                    ledger.artifact(db, stage / name, 'pilot-plan', archive=True)
                    continue
                publish(stage / name, source if isinstance(source,bytes) else source.read_bytes())
                ledger.artifact(db, stage / name, 'pilot-input' if live else 'simulation-input', archive=True)
            if not live:
                cache_policy(ledger, db, site, digest((stage/'.sim/site.toml').read_bytes()))
                ledger.decision(db, 'simulator', 'Pilot authority', list(files), 'offline replay',
                                'Predefined repository example', 'simulated jobs only', 'full reservation fits')
        stage.rename(root)
    result = dict(project_id=project_id(root), cap_core_seconds=seconds, mode=site['login_mode'])
    if checked['warnings']:
        result['warnings'] = checked['warnings']
    if not archive_raw:
        result['archive_notice'] = ARCHIVE_OFF
    if live:
        result['required_confirmation'] = confirmation(result['project_id'], (root / 'plan/plan.json').read_bytes())
    return result


def confirmation(project, plan_bytes):
    plan = json.loads(plan_bytes)
    return 'I approve {} core-hours for {} project {} plan {}'.format(plan['cap_core_hours'],plan.get('pilot',plan['id']),project,digest(plan_bytes))


def approve(controller, path, cap):
    if not controller.live or cap != controller.plan['cap_core_hours']:
        raise ValueError('approval requires the exact live plan cap')
    with controller.ledger.transaction() as db:
        plan = controller.ledger.verified(db, controller.root / 'plan/plan.json')
        consent = path.read_bytes()
        if consent.decode('utf-8-sig').strip() != confirmation(controller.project, plan):
            raise ValueError('confirmation must match project, cap and reviewed plan digest')
        output = controller.root / 'plan/approval.txt'
        publish(output, consent)
        controller.ledger.artifact(db, output, 'user-confirmation', archive=True)
        if not controller.plan['outputs']['archive_raw']:
            controller.ledger.decision(db, 'user', 'Raw archive', [digest(plan), digest(consent)],
                                       'archive off', ARCHIVE_OFF, controller.project, 'retain working evidence')
        controller.ledger.decision(db, 'user', 'Approve pilot', [digest(plan), digest(consent),
                                   datetime.datetime.now(datetime.timezone.utc).isoformat()], 'approve',
                                   str(cap) + ' core-hours', controller.project, 'unchanged approved plan')
        controller._job_states(db)
    return dict(approved=True, cap_core_hours=cap)


def project_id(root):
    with Ledger(root).transaction() as db:
        return db.execute('SELECT id FROM project').fetchone()[0]
