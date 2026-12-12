"""Job dependencies and readiness, evaluated from the approved plan and ledger evidence."""
from contextlib import contextmanager
import re
from pathlib import Path

GATES = {'min': 'minimum', 'sp': 'single_point', 'constrained': 'constrained',
         'constrained_freq': 'constrained', 'ts': 'transition_state', 'irc': 'irc', 'scan': 'scan', 'stability': 'stability'}
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*')


def pilot_jobs(plan):
    return {'minimum': dict(kind='min', species=plan['species'][0]['id'], parent=None,
                            input=dict(type='file', file=plan['geometry']), on_pass=['single_point']),
            'single_point': dict(kind='sp', species=plan['species'][0]['id'], parent='minimum',
                                 input=dict(type='parent'), on_pass=[], watch_submit=False)}


def _check_competitions(plan, steps, reject):
    from ..energy.pathway import inventory
    species = {s['id']:s for s in plan['species']}
    states = {}
    for state in plan['states']:
        atoms, charge = [], 0
        for term in [*state['terms'], *state.get('spectators', [])]:
            s = species.get(term['species_id'])
            if s is None:
                reject(state['id'],'unknown species in ' + state['id'])
                continue
            atoms.extend(s['atoms'] * term['coefficient'])
            charge += s['charge'] * term['coefficient']
        states[state['id']] = dict(atoms=atoms, charge=charge)
    for i,competition in enumerate(plan['energy']['competitions']):
        place = '/energy/competitions/'+str(i)
        reference, branches = competition['reference'], competition['branches']
        common = inventory(states, reference)
        if common is None:
            reject(place, 'unknown competition reference: ' + reference)
        if len(branches) < 2 or any(len({b[k] for b in branches}) != len(branches) for k in ('label','ts','step')):
            reject(place, 'a competition needs at least two distinct labelled branches')
        kind = competition.get('kind','products')
        if kind not in ('products','placement'):
            reject(place,'unknown competition kind')
        if kind=='placement':
            products = [sorted((t['species_id'],t['coefficient']) for t in steps[b['step']]['products'])
                        for b in branches if b['step'] in steps]
            if products and any(p!=products[0] for p in products):
                reject(place,'counterion placements must lead to the same products')
        for b in branches:
            step = steps.get(b['step'])
            if not step or step.get('reactant') != reference or step.get('ts') != b['ts']:
                reject(place, 'competition branch disagrees with its step: ' + b['label'])
            if inventory(states, b['ts']) != common:
                reject(place, 'unknown or unbalanced competition transition state: ' + b['ts'])


def compile_graph(plan, error=None):
    def reject(place, message):
        if error is None:
            raise ValueError(message)
        error(place,message)

    @contextmanager
    def at(place):
        try:
            yield
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            if error is None:
                raise
            error(place, str(exc))

    jobs = plan.get('jobs')
    if jobs is None and plan.get('pilot') == 'ethylene':
        jobs = pilot_jobs(plan)
    if not isinstance(jobs, dict) or not jobs:
        raise ValueError('a plan needs named jobs')
    species = {s['id']:s for s in plan['species']}
    atoms = {key for key,s in species.items() if len(s['atoms'])==1}
    steps = {s['id']: s for s in plan.get('steps', [])}
    tracked = {job.get('step') for job in jobs.values() if 'rung' in job}
    competitions = plan.get('energy', {}).get('competitions')
    if (tracked or competitions) and len(steps) != len(plan.get('steps', [])):
        reject('/steps','duplicate elementary step')
    if competitions:
        with at('/energy/competitions'):
            _check_competitions(plan, steps, reject)
    for sid in atoms:
        if sum(j.get('species')==sid for j in jobs.values())!=1:
            reject(sid,sid+': a species of one atom takes a single point only')
    deps = {key:set() for key in jobs}
    for key, job in jobs.items():
        with at(key):
            if not ID.fullmatch(key) or job['kind'] not in GATES or job['species'] not in species:
                reject(key, 'invalid job id, kind or species')
            for flag in ('watch_submit', 'reviewer_checkpoint', 'preauthorized_endpoint'):
                if flag in job and type(job[flag]) != bool:
                    reject(key, 'job permission flags must be booleans')
            successors = job.get('on_pass', [])
            if not isinstance(successors, list) or any(not isinstance(k, str) for k in successors):
                reject(key, 'successors must be a list of job IDs')
            if 'force_constants' in job['input'] and type(job['input']['force_constants']) != bool:
                reject(key, 'checkpoint force_constants must be a boolean')
            if 'step' in job and job['step'] not in steps:
                reject(key, 'unknown elementary step')
            if 'rung' in job or (job.get('step') in tracked and job['kind'] in ('constrained','constrained_freq','scan','ts')):
                rungs = steps.get(job.get('step'), {}).get('rungs', [])
                number = job.get('rung')
                if type(number) != int or not 1 <= number <= len(rungs):
                    reject(key, 'each search job of a tracked step needs a rung in its planned range')
                if any(type(r.get(k)) != int or r[k] < 1 for r in rungs for k in ('attempt_limit','core_seconds')):
                    reject(key, 'each search rung needs positive integer attempt and core-second allowances')
            parent = job.get('parent')
            source = job['input']['type']
            if source not in ('file', 'parent', 'checkpoint', 'irc_end', 'scan_point'):
                reject(key, 'unknown geometry source')
            if source == 'file':
                filename = job['input']['file']
                if not ID.fullmatch(Path(filename).stem) or not re.fullmatch(r'[\w.-]+\.xyz', filename, re.ASCII):
                    reject(key, 'expected a local XYZ filename')
            elif parent not in jobs:
                reject(key, 'input requires a parent job')
            if job['species'] in atoms:
                if job['kind'] != 'sp':
                    reject(key,job['species']+': a species of one atom takes a single point only')
                elif 'parent' not in job or parent is not None or source != 'file':
                    reject(key,job['species']+': a one-atom single point needs a null parent and an XYZ file')
            elif job['kind'] == 'sp' and not parent:
                reject(key, 'single point needs its reference geometry parent')
            if source == 'checkpoint' and job['kind'] not in ('irc','sp','stability'):
                reject(key, 'checkpoint source requires IRC, stability or single point')
            if job['kind'] == 'stability' and (source != 'checkpoint' or jobs.get(parent,{}).get('kind') not in ('min','ts')):
                reject(key, 'stability requires a minimum or TS checkpoint')
            if job['kind'] == 'irc' and (source != 'checkpoint' or jobs.get(parent,{}).get('kind') != 'ts'
                                         or job['input'].get('direction') not in ('Forward','Reverse')):
                reject(key, 'IRC needs a TS checkpoint and a direction')
            if job['kind'] == 'ts' and jobs.get(parent, {}).get('kind') == 'scan' and source != 'scan_point':
                reject(key, 'a scan successor requires a lead-selected point')
            if source == 'scan_point' and (job['kind'] != 'ts' or jobs.get(parent,{}).get('kind') != 'scan'):
                reject(key, 'a selected scan point supplies a transition-state search')
            if job['kind'] == 'scan' and job['species'] in species:
                from ..codes.gaussian16.scan import scan_line
                scan_line(job['scan'], len(next(s['atoms'] for s in plan['species'] if s['id'] == job['species'])))
            if source == 'irc_end' and (jobs.get(parent,{}).get('kind') != 'irc' or job['input'].get('side') not in ('reactant','product')):
                reject(key, 'endpoint needs a qualified IRC side')
            if job.get('preauthorized_endpoint') and (source != 'irc_end' or job['kind'] != 'min'):
                reject(key, 'endpoint authorization applies to an endpoint minimum')
            limit = job.get('max_attempts', 3)
            if type(limit) != int or limit < 1:
                reject(key, 'invalid attempt limit')
            deps[key] = set([parent] if parent else [])
            if 'same_as' in job:
                reference = job['same_as']
                if job['kind'] != 'min' or jobs.get(reference, {}).get('kind') != 'min':
                    reject(key, 'endpoint identity requires two minimum jobs')
                deps[key].add(reference)
            condition = job.get('run_if')
            if condition:
                if set(condition) != {'job','key','equals'}:
                    reject(key, 'invalid run-if condition')
                elif condition['job'] not in jobs:
                    reject(key, 'unknown run-if job')
                else:
                    deps[key].add(condition['job'])
    for key, job in jobs.items():
        with at(key):
            if job['kind'] == 'irc':
                partners = [k for k,j in jobs.items() if j['kind'] == 'irc' and j['parent'] == job['parent']
                            and j['input']['direction'] != job['input']['direction']]
                if 'partner' in job:
                    if job['partner'] not in partners or jobs[job['partner']].get('partner',key) != key:
                        reject(key, 'invalid IRC partner')
                elif len(partners) != 1 or jobs[partners[0]].get('partner', key) != key:
                    reject(key, 'specify a matching opposite IRC job')
    for key, job in jobs.items():
        with at(key):
            for child in job.get('on_pass', []):
                if child not in jobs:
                    reject(key, 'unknown successor')
                else:
                    deps[child].add(key)
    pending = set(jobs)
    ordered = {}
    while pending:
        ready = [key for key in jobs if key in pending and deps[key] <= ordered.keys()]
        if not ready:
            raise ValueError('unknown or cyclic job dependency')
        for key in ready:
            ordered[key] = jobs[key]
            pending.remove(key)
    return ordered


def dependents(jobs, roots):
    successors = {k:set(j.get('on_pass', [])) for k,j in jobs.items()}
    for key, job in jobs.items():
        parents = {job.get('parent'), job.get('same_as'), job.get('run_if', {}).get('job')}
        if job['input']['type'] == 'irc_end':
            irc = jobs[job['parent']]
            parents.update(k for k,j in jobs.items() if j['kind'] == 'irc' and j['parent'] == irc['parent']
                           and (k == irc.get('partner') or ('partner' not in irc and
                                j['input']['direction'] != irc['input']['direction'])))
        for parent in parents - {None}:
            successors[parent].add(key)
    affected = set(roots)
    pending = list(affected)
    while pending:
        children = successors[pending.pop()] - affected
        affected.update(children)
        pending.extend(children)
    return affected


REPLACED = 'replaced by displacement'


def readiness(jobs, job_id, records, reviewed, remaining, cost):
    job = jobs[job_id]
    own = records.get(job_id, {})
    if own.get('displacement'):
        return REPLACED
    if own.get('passed'):
        return 'passed'
    if own.get('closed'):
        return 'closed'
    if own.get('count', 0) >= job.get('max_attempts', 3) and (own.get('retry') or own.get('disposition') == 'RETRY'):
        return 'attempt limit reached'
    if own.get('count') and not own.get('retry'):
        return own.get('disposition') or 'already started'
    parents = [key for key, p in jobs.items() if job_id in p.get('on_pass', [])]
    if job.get('parent'):
        parents.append(job['parent'])
    if job.get('same_as'):
        parents.append(job['same_as'])
    selected = records.get(job.get('parent'), {}).get('displacement', {})
    displaced_end = job_id in selected.get('ends', {})
    if any(not records.get(parent, {}).get('passed')
           and not (displaced_end and parent in selected['directions']) for parent in parents):
        return 'parent not qualified'
    if job['input']['type'] == 'irc_end' and not displaced_end:
        sides = records[job['parent']]['measurements']['sides']
        qualified = {r['attempt'] for r in records.values() if r.get('passed')}
        if job['input']['side'] not in {s['side'] for s in sides} or any(s['attempt'] not in qualified for s in sides):
            return 'parent not qualified'
    cond = job.get('run_if')
    if cond:
        record = records.get(cond['job'], {})
        values = record.get('measurements', {})
        if not record.get('passed') or cond['key'] not in values:
            return 'waiting for run-if evidence'
        if values[cond['key']] != cond['equals']:
            return 'skipped'
    if job.get('reviewer_checkpoint') and job_id not in reviewed:
        return 'waiting for reviewer checkpoint'
    return 'ready' if cost <= remaining else 'full reservation exceeds cap'
