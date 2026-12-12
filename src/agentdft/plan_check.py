"""Read the proposed plan and its local inputs before making a project."""
import csv
import json
import math
import re
from pathlib import Path

from .graph import ID, compile_graph, readiness
from .io import DATA, EXAMPLE, digest
from .schema import issues
from .site import allocation
from .site.onboarding import binding


def select_protocol(entry, *, repository_pilot):
    if entry['status'] == 'vetted' or (entry['status'] == 'pilot' and repository_pilot):
        return entry
    raise ValueError('protocol is ineligible for this project')


def _symmetry_warning(job,name,raw):
    try:
        from .conformers.symmetry import analyse,needs_symmetrization
    except ModuleNotFoundError as exc:
        if exc.name=='numpy':
            return
        raise
    from .conformers import read_xyz
    try:
        _,elements,xyz = read_xyz(raw)
        found = analyse(elements,xyz)
    except ValueError:
        return  # No symmetry diagnostic is possible for malformed coordinates.
    if needs_symmetrization(found):
        n = len(found.operations)
        return (f'{job}: the starting geometry {name} has {n} symmetry operations to within {found.residual:.0e} Å '
                "but is not exactly symmetric. Gaussian's symmetry step can fail on such a structure. "
                'Make it exact with dft structures symmetrize.')


def _sources(plan, add, error):
    names = plan.get('structure_sources', [])
    if not isinstance(names,list) or len(names) > 64:
        error('/structure_sources','structure_sources must be a list of at most 64 paths')
        return
    seen = set()
    for i,name in enumerate(names):
        place = '/structure_sources/'+str(i)
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+){0,2}\.(cdxml|gjf|json|log|md|mol|svg|xyz|xyz\.json)',name):
            error(place,'invalid structure source path')
        elif Path(name) in seen:
            error(place,'repeated structure source: '+name)
        else:
            seen.add(Path(name))
            add(place,'plan/sources/'+name,name,structure_source=True)


def _energy(config, files, jobs, species, steps, protocol, error):
    from .energy.pathway import csv_rows, inventory, opposite_ions, terms
    states = {}
    diffs = []
    for field, required in [('states_file',{'state'}),('differences_file',{'name','from','to'})]:
        name = config.get(field)
        if not isinstance(name,str) or 'plan/'+name not in files:
            continue
        raw = files['plan/'+name]
        rows = csv_rows(raw)
        header = next(csv.reader(raw.decode('utf-8-sig').splitlines()), [])
        if not required.issubset(header):
            error('/energy/'+field,'missing required CSV columns in '+name)
            continue
        if field == 'differences_file':
            diffs = rows
            continue
        if not rows:
            error('/energy/states_file','empty states file')
        for row in rows:
            key = row['state']
            if not key or key in states:
                error('/energy/states_file','missing or duplicate energy state')
            sid = row.get('species')
            if sid and sid not in species:
                error(key,'unknown energy species: '+sid)
            for col,kinds in [('small_job',('min','ts')),('sp_job',('sp',))]:
                job = row.get(col)
                if job:
                    spec = jobs.get(job,{})
                    if spec.get('kind') not in kinds:
                        error(key,'unknown or incompatible energy job: '+job)
                    elif sid and spec['species'] != sid:
                        error(key,'state jobs refer to different species')
                    else:
                        sid = spec['species']
            states[key] = species.get(sid,{})
            small, sp = row.get('small_job'), row.get('sp_job')
            if len(states[key].get('atoms',[]))==1 and (small or not sp):
                error(key,'a one-atom energy state needs an empty small_job and its single point')
            if protocol and 'stability' in protocol and not any(j.get('kind')=='stability' and j.get('parent')==small and j.get('species')==sid for j in jobs.values()):
                error(key,'energy state requires a stability job on its optimisation')
            if small in jobs and sp in jobs and jobs[sp].get('parent')!=small:
                error(key,'single point belongs to a different geometry job')
    if not states:
        return
    def expression(place, value):
        if not isinstance(value,str) or any(k not in states for group in terms(value) for k in group):
            error(place,'unknown energy state in '+str(value))
            return
        try:
            return inventory(states,value)
        except ValueError as exc:
            error(place,str(exc))
    def balanced(place,values):
        known = [formula for value in values if (formula:=expression(place,value)) is not None]
        if known and any(formula!=known[0] for formula in known):
            error(place,'unbalanced atoms or charge in '+', '.join(values))
    gas = protocol and protocol['solvent']['phase']=='gas'
    pairings = config.get('ion_pairing',[])
    for pairing in pairings:
        place = 'ion pairing '+pairing['name']
        left,right = pairing['separated'],pairing['associated']
        balanced(place,[left,right])
        if not opposite_ions(states,left) or len(terms(right))>=len(terms(left)):
            error('/energy/ion_pairing',place+': the separated side needs a cation and an anion as separate species, and the associated side must combine them')
    zero = config.get('reference_zero')
    expression('/energy/reference_zero',zero)
    if gas:
        zeros = [('energy.reference_zero',zero)]
        zeros.extend(('path '+p['id'],p['states'][0]) for p in config.get('paths',[]) if p['states'])
        if not config.get('paths'):
            first = {}
            for step in steps.values():
                for path in step.get('paths') or [step['id']]:
                    first.setdefault(path,step.get('reactant'))
            zeros.extend(('path '+p,v) for p,v in first.items())
        zeros.extend(('competition '+c['name'],c['reference']) for c in config.get('competitions',[]))
        for place,value in zeros:
            if value and opposite_ions(states,value):
                error(place,place+': separated ions of opposite charge cannot be the zero of a gas-phase profile. Use the associated ion pair, and declare the separated ions under energy.ion_pairing.')
    for row in diffs:
        balanced('/energy/differences_file',[row['from'],row['to']])
        if gas and not pairings and any(opposite_ions(states,row[k]) for k in ('from','to')):
            error('/energy/differences_file','changes row '+row['name']+': it starts from or ends at separated ions of opposite charge; declare the ion pairing under energy.ion_pairing')
    for key,step in steps.items():
        if not step.get('reactant') or not step.get('product'):
            error(key,'an energy step needs a reactant and product')
        balanced(key,[step[f] for f in ('reactant','product','ts') if step.get(f)])
    for path in config.get('paths',[]):
        for value in path['states']:
            expression('/energy/paths',value)
        for step in path['steps']:
            if step not in steps:
                error('/energy/paths','unknown step '+step)
    for group in config.get('effective_barriers',[]):
        balanced('/energy/effective_barriers',group['ts_set']+group['reactant_set'])
        for pair in group.get('mirror_pairs', []):
            if (len(pair) != 2 or pair[0] == pair[1] or any(k not in states for k in pair)
                    or not any(all(k in group[side] for k in pair) for side in ('ts_set', 'reactant_set'))):
                error('/energy/effective_barriers/mirror_pairs',
                      'a mirror pair needs two different state IDs in the same candidate set')


def inspect_plan(source, site=None, site_name=None, *, site_error=None, reference_root=DATA, default_pilot=False):
    source = Path(source).resolve()
    errors, warnings, files = [], [], {}
    result = dict(ok=False,errors=errors,warnings=warnings,estimate_core_hours=None,cap_core_hours=None,
                  ready_jobs=[], reviewer_checkpoints=[], plan_sha256=None,
                  estimate_basis='site-adjusted full reservations' if site is not None or site_error else 'planned limits alone')
    def error(place,message):
        issue = dict(place=place or '/', message=message.rstrip('.')+'.')
        if issue not in errors:
            errors.append(issue)
    if site_error:
        error('/site',site_error)
    try:
        raw = source.read_bytes()
        result['plan_sha256'] = digest(raw)
        plan = json.loads(raw)
    except (ValueError,OSError) as exc:
        error('/',str(exc))
        return result, {}, {}, files
    files['plan/plan.json'] = raw
    for place,message in issues(plan):
        error(place,message)
    if not isinstance(plan,dict):
        return result, {}, {}, files
    def add(place,target,name, *, structure_source=False):
        try:
            path = (source.parent/name).resolve(strict=True)
            if not path.is_relative_to(source.parent) or not path.is_file():
                error(place,'source must be a regular file inside the plan folder: '+name)
            elif structure_source:
                limit = 64 * 1024 * 1024
                with path.open('rb') as stream:
                    data = stream.read(limit + 1) if path.stat().st_size <= limit else None
                if data is None or len(data) > limit:
                    error(place,'structure source exceeds 64 MiB: '+name)
                else:
                    files[target] = data
            else:
                files[target] = path.read_bytes()
        except (OSError,RuntimeError):
            error(place,'missing or unreadable source: '+name)
    _sources(plan,add,error)
    if site and not site_name and site['login_mode'] != 'simulated':
        error('/site','onboard the live site first and select its alias')
    if site and 'site' in plan and (not site_name or plan['site'] != dict(id=site_name,policy_sha256=binding(site))):
        error('/site','site selection differs from the supplied plan')
    if plan.get('pilot') == 'ethylene' and source != EXAMPLE/'plan.json':
        error('/pilot','the site comparison uses the repository ethylene plan')
    species, steps = {}, {}
    for field, index in [('species',species),('steps',steps),('states',{})]:
        items = plan.get(field)
        if not isinstance(items,list):
            continue
        for i,item in enumerate(items):
            if not isinstance(item,dict) or not isinstance(item.get('id'),str):
                continue
            key = item['id']
            if key in index:
                error('/'+field+'/'+str(i),'duplicate '+field+' identifier '+key)
            index[key] = item
            if field == 'species':
                atoms = item.get('atoms')
                bonds = item.get('bonds')
                if isinstance(atoms,list) and isinstance(bonds,list):
                    centres = item.get('radical_centres')
                    if isinstance(centres,list):
                        labels = item.get('atom_ids',list(map(str,range(1,len(atoms)+1))))
                        if not isinstance(labels,list) or len(labels)!=len(atoms) or any(str(n) not in labels for n in centres):
                            error(key,'radical centre is outside the species atom map')
                    if any(type(n)==int and not 1<=n<=len(atoms) for bond in bonds if isinstance(bond,list) for n in bond):
                        error(key,'bond index is outside the species')
            else:
                for group in ('reactants','products','terms','spectators','comparison_terms'):
                    for term in item[group] if isinstance(item.get(group),list) else ():
                        if isinstance(term,dict) and isinstance(term.get('species_id'),str) and term['species_id'] not in species:
                            error(key,'unknown species '+term['species_id'])
    protocol = None
    pid = plan.get('protocol_id')
    if not isinstance(pid,str) or not ID.fullmatch(pid):
        error('/protocol_id','invalid protocol identifier')
    else:
        try:
            data = (reference_root/'references/protocols'/(pid+'.json')).read_bytes()
            files['plan/protocol.json'] = data
            protocol = json.loads(data)
            select_protocol(protocol,repository_pilot=bool(plan.get('pilot')))
        except (OSError,ValueError) as exc:
            error('/protocol_id','unknown protocol '+pid if isinstance(exc,OSError) else str(exc))
    if protocol:
        if plan.get('protocol_revision') != protocol['revision']:
            error('/protocol_revision','protocol revision mismatch')
        for key,s in species.items():
            if isinstance(s.get('atoms'),list) and len(s['atoms'])==1:
                el = s['atoms'][0]
                masses = json.loads((reference_root/'references/energy.json').read_bytes())['one_atom']['masses_amu']
                if s.get('multiplicity')!=1:
                    error(key,key+': a species of one atom must be closed-shell in this version')
                if type(plan.get('pressure_atm')) in (int,float) and plan['pressure_atm']<=0:
                    error('/pressure_atm','one-atom translational terms require positive pressure')
                if not isinstance(el,str) or el not in masses:
                    error(key,f'{key}: no mass is on file for element {el}; add it to references/energy.json before planning this atom')
                if s.get('bonds') or s.get('stereo') or s.get('linear') is not False:
                    error(key,'a species of one atom needs empty bonds and stereo and linear false')
            if protocol['valid_classes']==['open-shell main-group doublet'] and s.get('multiplicity')!=2:
                error(key,'protocol only admits doublets (multiplicity 2)')
            if type(s.get('multiplicity')) == int and s['multiplicity']>1 and protocol['valid_classes']==['closed-shell main-group']:
                error(key,'protocol only admits closed-shell species')
    try:
        jobs = compile_graph(plan,error)
    except (KeyError,ValueError,TypeError,AttributeError,IndexError) as exc:
        error('/jobs',str(exc))
        jobs = plan.get('jobs',{})
    if not isinstance(jobs,dict):
        jobs = {}
    costs, searches = {}, {}
    for key,job in jobs.items():
        if not isinstance(job,dict):
            continue
        kind = job.get('kind')
        if kind == 'stability' and protocol and not protocol.get('routes',{}).get('stability'):
            error(key,'protocol has no stability route')
        source_spec = job.get('input')
        source_spec = source_spec if isinstance(source_spec,dict) else {}
        name = source_spec.get('file')
        if source_spec.get('type')=='file' and isinstance(name,str) and re.fullmatch(r'[\w.-]+\.xyz',name,re.ASCII):
            add(key,'inputs/'+name,name)
            if 'inputs/'+name in files:
                warning = _symmetry_warning(key,name,files['inputs/'+name])
                if warning:
                    warnings.append(warning)
            elements = species.get(job.get('species'),{}).get('atoms',[])
            if isinstance(elements,list) and len(elements)==1 and 'inputs/'+name in files:
                from .codes.gaussian16.inputs import xyz_rows
                try:
                    row, = xyz_rows(files['inputs/'+name])
                    if row[:1]!=elements or list(map(float,row[1:]))!=[0.,0.,0.]:
                        raise ValueError('expected the planned atom at the origin')
                except (ValueError,IndexError) as exc:
                    error(key,str(exc))
        endpoint = kind=='min' and source_spec.get('type')=='irc_end'
        try:
            parent = jobs.get(job.get('parent'),{})
            step = job.get('step')
            if endpoint and not step:
                step = parent.get('step') or jobs.get(parent.get('parent'),{}).get('step')
            guide = steps.get(step,{})
            if step and kind in ('constrained','constrained_freq','scan','ts'):
                searches.setdefault(step,[]).append(job)
            n = job.get('max_attempts',3)
            if endpoint and n<5 and re.search('mirror|symmetr',' '.join(guide.get('guides',[])),re.I):
                warnings.append(f'{key}: an end minimum of a symmetric path may need the follow-the-mode repair twice; the plan allows {n} attempts.')
            resources = job.get('resources', plan.get('resources'))
            ceiling = job.get('resource_ceiling',resources)
            if set(ceiling)!=set(resources) or any(type(ceiling[k])!=int or ceiling[k]<v for k,v in resources.items()):
                error(key,'a resource ceiling must cover the planned request')
            if (endpoint or kind in ('ts','irc','constrained_freq')) and ceiling==resources:
                warnings.append(f'{key}: no resource ceiling above the planned request, so this job cannot be repeated with more time or memory.')
            if site:
                cores,seconds = allocation(site,resources)
            else:
                if any(type(v)!=int or v<=0 for v in resources.values()):
                    raise ValueError('resources must be positive integers')
                if resources['nodes']!=1 or resources['tasks']!=1 or resources['gaussian_gb']>resources['slurm_gb']:
                    raise ValueError('invalid single-node resource request')
                cores,seconds = resources['cores'],resources['limit_minutes']*60
            costs[key] = cores*seconds
            if site and 'rung' in job and guide['rungs'][job['rung']-1]['core_seconds']<costs[key]:
                warnings.append(f"{step}: rung {job['rung']} allows fewer core-seconds than one full reservation of {key}.")
        except (TypeError,ValueError,KeyError,AttributeError,IndexError) as exc:
            error(key,str(exc))
    for step, search in searches.items():
        if all('rung' not in j for j in search):
            warnings.append(f'{step}: the search jobs carry no rung.')
    cap = plan.get('cap_core_hours')
    valid_cap = type(cap) in (int,float) and 0<=cap*3600<2**63 and int(cap*3600)==cap*3600
    if type(cap) in (int,float) and (type(cap)==int or math.isfinite(cap)):
        result['cap_core_hours'] = cap
        if not valid_cap:
            error('/cap_core_hours','simulation cap must be within the pilot envelope')
    if len(costs)==len(jobs) and jobs and valid_cap and not site_error:
        estimate = sum(costs.values())/3600
        result['estimate_core_hours'] = estimate
        if cap>0 and estimate>0.8*cap:
            warnings.append(f'The estimate at full reservations is {estimate*100/cap:.0f} % of the cap; repeats may not fit.')
        if default_pilot and site_name and estimate>cap:
            error('/cap_core_hours','projected pilot reservations exceed 4 core-hours')
    config = plan.get('energy')
    if isinstance(config,dict):
        for field in ('states_file','differences_file'):
            name = config.get(field)
            if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]+\.csv',name) or 'plan/'+name in files:
                error('/energy/'+field,'energy files require distinct local CSV names')
            else:
                add('/energy/'+field,'plan/'+name,name)
        try:
            _energy(config,files,jobs,species,steps,protocol,error)
        except (KeyError,TypeError,ValueError,AttributeError,csv.Error) as exc:
            error('/energy',str(exc))
    if not errors:
        result['reviewer_checkpoints'] = [k for k,j in jobs.items() if j.get('reviewer_checkpoint')]
        for k,j in jobs.items():
            if readiness(jobs,k,{},set(),cap*3600,costs[k])=='ready':
                if 'rung' not in j or (j['rung']==1 and steps[j['step']]['rungs'][0]['core_seconds']>=costs[k]):
                    result['ready_jobs'].append(k)
    result['ok'] = not errors
    return result,plan,jobs,files
