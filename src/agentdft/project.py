"""Initialize an immutable plan, protocol, input sources and ledger in a fresh directory."""
import datetime
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .io import DATA, EXAMPLE, SIM_SITE, digest, encoded, publish, read_json
from .graph import GATES, ID, compile_graph
from .ledger import Ledger
from .site import allocation, load
from .site.onboarding import binding, cache_policy, named, private_dir, settings
from .notices import ARCHIVE_OFF


def select_protocol(entry, *, repository_pilot):
    if entry['status'] == 'vetted' or (entry['status'] == 'pilot' and repository_pilot):
        return entry
    raise ValueError('protocol is ineligible for this project')


def _structure_sources(plan, folder):
    names = plan.get('structure_sources', [])
    if not isinstance(names, list) or len(names) > 64:
        raise ValueError('structure_sources must be a list of at most 64 paths')
    files = {}
    seen = set()
    for name in names:
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+){0,2}\.(cdxml|json|md|mol|svg|xyz)', name):
            raise ValueError(f'invalid structure source path: {name!r}')
        path = folder/name
        if path in seen:
            raise ValueError('repeated structure source: ' + name)
        seen.add(path)
        try:
            source = path.resolve(strict=True)
        except (OSError, RuntimeError):
            raise ValueError('missing or unreadable structure source: ' + name) from None
        if not source.is_relative_to(folder) or not source.is_file():
            raise ValueError('structure source must be a regular file inside the plan folder: ' + name)
        files['plan/sources/' + name] = source
    return files


def initialize(root, site_path=SIM_SITE, cap=None, *, site_name=None, large_file_bytes=None, archive_raw=True, plan_path=None, replay_dir=None):
    root = Path(root).resolve()
    if root.exists():
        raise ValueError('project destination must be new')
    live = site_name is not None
    site = named(site_name) if live else load(site_path)
    if not live and site['login_mode'] != 'simulated':
        raise ValueError('onboard the live site first and select its alias')
    if live:
        if root.is_relative_to(settings()) or settings().is_relative_to(root):
            raise ValueError('settings and project must be separate')
        if root.is_relative_to(DATA) and not root.is_relative_to(DATA / '.test-tmp'):
            raise ValueError('live project must be outside the checkout')
        if cap is not None:
            raise ValueError('live pilot cap requires plan approval')
    source = Path(plan_path).resolve() if plan_path else EXAMPLE / 'plan.json'
    plan = read_json(source)
    jobs = compile_graph(plan)
    if 'site' in plan and (not live or plan['site'] != dict(id=site_name, policy_sha256=binding(site))):
        raise ValueError('site selection differs from the supplied plan')
    if not ID.fullmatch(plan['protocol_id']):
        raise ValueError('invalid protocol identifier')
    if plan_path and plan.get('pilot') == 'ethylene':
        raise ValueError('the site comparison uses the repository ethylene plan')
    if live and replay_dir:
        raise ValueError('replay logs require simulated transport')
    for job in jobs.values():
        resources = job.get('resources', plan['resources'])
        ceiling = job.get('resource_ceiling', resources)
        allocation(site, resources)
        if set(ceiling) != set(resources) or any(type(ceiling[k]) != int or ceiling[k] < v for k,v in resources.items()):
            raise ValueError('a resource ceiling must cover the planned request')
    if live:
        first_pass = sum(c*s for c,s in (allocation(site,j.get('resources',plan['resources'])) for j in jobs.values()))
        plan['estimated_core_hours'] = first_pass / 3600
        if not plan_path:
            plan['question'] = 'Does ethylene qualify as a minimum on the approved site?'
        plan['site'] = dict(id=site_name, policy_sha256=binding(site))
    if live or large_file_bytes is not None or not archive_raw:
        plan['outputs']['archive_raw'] = archive_raw
        threshold = site.get('large_file_bytes', 2000000000) if large_file_bytes is None else large_file_bytes
        if type(threshold) != int or threshold < 1:
            raise ValueError('large-file threshold must be positive')
        plan['outputs']['large_file_bytes'] = threshold
        if live and not plan_path and first_pass > plan['cap_core_hours'] * 3600:
            raise ValueError('projected pilot reservations exceed 4 core-hours')
    proto_file = DATA / 'references/protocols' / (plan['protocol_id'] + '.json')
    protocol = select_protocol(read_json(proto_file), repository_pilot=bool(plan.get('pilot')))
    if plan['protocol_revision'] != protocol['revision']:
        raise ValueError('protocol revision mismatch')
    if any(s['multiplicity'] > 1 for s in plan['species']) and protocol['valid_classes'] == ['closed-shell main-group']:
        raise ValueError('protocol only admits closed-shell species')
    if any(j['kind'] == 'stability' for j in jobs.values()) and not protocol.get('routes', {}).get('stability'):
        raise ValueError('protocol has no stability route')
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
        files = {'plan/plan.json': source, 'plan/protocol.json': proto_file, 'plan/recovery.json': DATA / 'references/recovery.json'}
        files.update(_structure_sources(plan, source.parent))
        files['plan/energy.json'] = DATA / 'references/energy.json'
        for name in ('si.json','plain-language.json'):
            files['plan/'+name] = DATA/'references'/name
        if 'energy' in plan:
            for field in ('states_file', 'differences_file'):
                name = plan['energy'][field]
                if not re.fullmatch(r'[A-Za-z0-9_-]+\.csv', name) or 'plan/' + name in files:
                    raise ValueError('energy files require distinct local CSV names')
                files['plan/' + name] = source.parent / name
        if any(j['kind'].startswith('constrained') for j in jobs.values()):
            files['plan/geometry-preparation.json'] = DATA / 'references/geometry-preparation.json'
        for job in jobs.values():
            if job['input']['type'] == 'file':
                name = job['input']['file']
                files['inputs/' + name] = source.parent / name
        if plan.get('pilot') == 'ethylene':
            files.update({'plan/pilot.json': DATA / 'references/pilots/ethylene.json',
                          'plan/expected.json': EXAMPLE / 'expected.json'})
        for rule in (*set(GATES.values()), 'covalent_radii', 'stereo', 'log_consistency', 'same_minimum', 'spin'):
            files[f'plan/rules/{rule}.json'] = DATA / 'references/gates' / (rule + '.json')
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
                publish(stage / name, source.read_bytes())
                ledger.artifact(db, stage / name, 'pilot-input' if live else 'simulation-input', archive=True)
            if not live:
                cache_policy(ledger, db, site, digest((stage/'.sim/site.toml').read_bytes()))
                ledger.decision(db, 'simulator', 'Pilot authority', list(files), 'offline replay',
                                'Predefined repository example', 'simulated jobs only', 'full reservation fits')
        stage.rename(root)
    result = dict(project_id=project_id(root), cap_core_seconds=seconds, mode=site['login_mode'])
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
