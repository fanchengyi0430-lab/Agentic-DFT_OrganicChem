"""Build requested publications from the same locked table and its fingerprinted evidence."""
import json
import re
from pathlib import PureWindowsPath
from ..codes.gaussian16.inputs import final_input_geometry
from ..codes.gaussian16.parser import parse
from ..energy.pathway import FIELDS, atom_corrections, atom_energy, expression_name, state_energy, terms
from ..graph import GATES
from ..io import DATA, digest, publish
from .decisions import plain_decisions, review_answers, wording
from .si import supporting_information
from .structures import drawing


def requested(ctrl, flags=()):
    return set(flags) | {k for k in ('si','structure_images','plain_decisions') if ctrl.plan.get('outputs',{}).get(k)}


def _wording(ctrl, db, name):
    path = ctrl.root/'plan'/name
    if not db.execute('SELECT 1 FROM artifacts WHERE path=?',('plan/'+name,)).fetchone():
        # Projects created before these wording files existed pin them on first use.
        publish(path,(DATA/'references'/name).read_bytes())
        ctrl.ledger.artifact(db,path,'publication-wording',archive=True)
    return json.loads(ctrl.ledger.verified(db,path))


def not_reported(table, entries, plain):
    states = {s['id']:s for s in table['states']}
    checks = {e['job']:e for e in entries if e['verdict']!='comparison'}
    lines = []
    for s in states.values():
        if s['status']!='verified':
            reason = 'no qualified energy yet.' + (' '+s['fill_from'] if s.get('fill_from') else '')
            for job in (s.get('small_job'),s.get('sp_job')):
                check = checks.get(job)
                if check and check['disposition']!='PASS':
                    reason += ' '+' '.join(wording(plain,'reasons',code) for code in check['reasons'])
            lines.append(f"{expression_name(states,s['id'])} — {reason}")
    steps = []
    for s in table['steps']:
        if s['status']!='verified':
            from .pathway import unresolved_reason
            steps.append(s['id']+' — '+unresolved_reason(s,states))
    lines.extend(steps)
    return (['## Not reported','',*['- '+s for s in lines],''] if lines else []),steps


def _structure(ctrl, db, table, s, species, records):
    logs, checks = [], []
    for role,job in [('frequency',s['small_job']),('single_point',s['sp_job'])]:
        if role=='frequency' and s['frequency_kind']=='atom':
            continue
        ref = s['evidence'][role]
        raw = ctrl.ledger.verified(db,ctrl.root/'runs'/ref['attempt']/'output.log')
        gate,h = ctrl._verdict(db,ref['attempt'],GATES[ctrl.jobs[job]['kind']])
        if gate['disposition']!='PASS' or h!=ref['verdict_sha256'] or digest(raw)!=ref['log_sha256']:
            raise ValueError('SI evidence disagrees with reviewed table: '+job)
        logs.append(parse(raw))
        checks.append(gate['measurements'])
    if s['frequency_kind']=='atom':
        sp = logs[0][-1]
        c = table['conventions']
        rules = json.loads(ctrl.ledger.verified(db,ctrl.root/'plan/energy.json'))
        element, = species['atoms']
        computed = atom_energy(element,sp['energy'],c['temperature_k'],c['pressure_atm'],rules,c['concentration_mol_l'])
        geometry = checks[0]['final_geometry']
        if (any(s[k]!=computed[k] for k in computed) or [r[0] for r in geometry]!=[element]
                or checks[0]['energy_hartree']!=sp['energy']):
            raise ValueError('SI measurements disagree with reviewed table: '+s['id'])
        return dict(state=s,species=species,kind='atom',geometry=geometry,imaginary=[],frequencies=[],
                    group='atom',symmetry=1,step=None,jobs={s['sp_job']},revisions=[sp.get('revision','unrecorded')],
                    citation=sp.get('citation'),e_printed=sp['printed_energy'],tight=False,connected=False,
                    corrections=[0.,*atom_corrections(element,c['temperature_k'],c['pressure_atm'],rules)])
    geometry = final_input_geometry(logs[0])
    opt,sp = logs[0][-1],logs[1][-1]
    c = table['conventions']
    computed = state_energy(opt,sp,c['temperature_k'],c['pressure_atm'],c,c['concentration_mol_l'],species.get('expected_symmetry_number'))
    imaginary = [v for v in opt['frequencies'] if v<0]
    ts = s['frequency_kind']=='ts'
    if (any(s[k]!=computed[k] for k in (*FIELDS,'symmetry_number','qshift','standard_shift_kcal'))
            or len(imaginary)!=int(ts) or [r[0] for r in geometry]!=s['atoms'] or species['atoms']!=s['atoms']
            or s['charge']!=species['charge'] or checks[0]['thermochemistry']!=opt['thermal']
            or checks[0]['frequencies_cm1']!=opt['frequencies'] or checks[0]['final_geometry']!=opt['geometry']
            or checks[1]['energy_hartree']!=sp['energy']):
        raise ValueError('SI measurements disagree with reviewed table: '+s['id'])
    links = [link for log in logs for link in log]
    kind = 'transition state' if ts else 'minimum'
    job = ctrl.jobs[s['small_job']]
    step = next((step for step in table['steps'] if step['id']==job.get('step')),None) if ts else None
    if ts and not step:
        step = next((item for item in table['steps'] if any(s['id'] in group for group in terms(item.get('planned_ts') or ''))),None)
    jobs = {s['small_job'],s['sp_job']}
    connected = False
    if ts:
        directions = {k for k,j in ctrl.jobs.items() if j.get('parent')==s['small_job'] and j['kind']=='irc' and records.get(k,{}).get('passed')}
        ends = {k for k,j in ctrl.jobs.items() if j.get('parent') in directions and j['input']['type']=='irc_end' and records.get(k,{}).get('passed')}
        # A passed end minimum counts; one that a declared comparison found different from its reference does not.
        checked_sides = {ctrl.jobs[k]['input']['side'] for k in ends if records[k]['measurements'].get('same_as_reference') is not False}
        connected = ({ctrl.jobs[k]['input']['direction'].lower() for k in directions}=={'forward','reverse'} and checked_sides=={'reactant','product'})
        if step and step.get('path_evidence') == 'displacement':
            connected = False
            selected = next(r['displacement'] for r in records.values() if
                            r.get('displacement', {}).get('step') == step['id'])
            jobs.update(selected['directions'])
            jobs.update(selected['ends'])
        jobs.update(directions|ends)
        parent = job.get('parent')
        while parent:
            jobs.add(parent)
            parent = ctrl.jobs[parent].get('parent')
    return dict(state=s,species=species,kind=kind,geometry=geometry,imaginary=imaginary,frequencies=opt['frequencies'],
                group=opt.get('printed_point_group','unrecorded'),symmetry=opt['printed_symmetry'],step=step,jobs=jobs,
                revisions=list(dict.fromkeys(link['revision'] for link in links if 'revision' in link)) or ['unrecorded'],
                citation=next((l['citation'] for l in links if l.get('citation')),None),e_printed=sp['printed_energy'],
                corrections=[opt['printed_corrections'].get(k) for k in ('zero_point','enthalpy_correction','gibbs_correction')],
                tight=any(re.search(r'\bopt=(?:tight\b|\([^)]*\btight\b)',l.get('route',''),re.I) for l in logs[0]),connected=connected)


def structure_images(table, records, omitted):
    images = {}
    lines = ['# Structures','']
    if not records:
        lines.extend(['No structures qualified.',''])
    level = '{functional}/{basis}'.format(**table['protocol']['opt_freq'])
    for r in records:
        key = r['state']['id']
        if not re.fullmatch(r'[A-Za-z0-9_-]+',key) or PureWindowsPath(key).is_reserved():
            # Energy CSV identifiers can be free text. Use a stable safe filename.
            key = 'structure-'+digest(key.encode())[:16]
        name = key+'.svg'
        if any(p.casefold()=='structures/'+name.casefold() for p in images):
            name = key+'-'+digest(key.encode())[:16]+'.svg'
        method = '{functional}/{basis}'.format(**table['protocol']['single_point']) if r['kind']=='atom' else level
        svg,caption,detail,_ = drawing(r,method)
        images['structures/'+name] = svg
        lines.extend(['!['+r['state']['name']+']('+name+')','',caption+'  ',detail,''])
    images['structures/index.md'] = '\n'.join([*lines,*omitted]).rstrip()+'\n'
    return images


def _private_text(ctrl, db):
    site = [ctrl.site.get(k) for k in ('host','user','partition','remote_root','scratch','id')]
    ids = [r[0] for r in db.execute('SELECT scheduler_id FROM attempts WHERE scheduler_id IS NOT NULL')]
    tokens = '|'.join(re.escape(s) for s in site+ids if s)
    paths = r'''/(?:home|tmp)/|(?:^|[\s=("`'])/(?=[\w.~-])|(?<!\w)[a-z]:[\\/]|\\\\[\w.-]+\\'''
    pattern = re.compile(r'(?<![\w-])(?:'+tokens+r')(?![\w-])|'+paths,re.I)
    host = ctrl.site.get('host_sha256')
    if not host and not ctrl.site.get('host'):
        raise ValueError('The cached site policy predates optional publications. Open the project with the updated watcher or in an attended session to refresh it.')
    def contains(text):
        if pattern.search(text):
            return True
        return host and any(digest(word.lower().encode())==host for word in re.findall(r'[\w-]+(?:\.[\w-]+)*',text))
    return contains


def build(ctrl, db, table, flags, entries):
    if not flags:
        return {}
    unsafe = _private_text(ctrl,db)
    title = ctrl.plan.get('title') or table['question']
    if unsafe(title):
        title = ctrl.plan['id']
    if ctrl.plan.get('pilot')=='ethylene' and not ctrl.live:
        title += ' The single-point energy in this simulation is synthetic.'
    date = (table.get('reviewed_at') or '')[:10] or 'Review date unavailable'
    plain = _wording(ctrl,db,'plain-language.json') if 'plain_decisions' in flags or any(s['status']!='verified' for s in table['states']) else {}
    from .pathway import report_steps
    omitted,missing_steps = not_reported(dict(table, steps=report_steps(ctrl, db, table)),entries,plain)
    files = {}
    if flags & {'si','structure_images'}:
        qualified = ctrl._records(db)
        species = {s['id']:s for s in ctrl.plan['species']}
        records = [_structure(ctrl,db,table,s,species[ctrl.jobs[s['small_job'] or s['sp_job']]['species']],qualified) for s in table['states']
                   if s['status']=='verified' and 'states_used' not in s['evidence']]
        if ctrl.plan.get('pilot')=='ethylene':
            for r in records:
                r['state'] = dict(r['state'],name=r['species']['name'])
        if 'si' in flags:
            answers = review_answers(ctrl,db,table)
            evidence = []
            for r in records:
                for entry in entries:
                    if entry['job'] not in r['jobs'] and entry['attempt']!=r['state']['evidence'].get('stability',{}).get('attempt'):
                        continue
                    a,j = entry['attempt'],entry['job']
                    path = ctrl.root/'runs'/a/'output.log'
                    sha = digest(ctrl.ledger.verified(db,path)) if path.is_file() else ''
                    evidence.append([r['state']['name'],j,a,sha,entry['disposition'],entry['path'],'; '.join(answers[j])])
            files.update(supporting_information(table,records,_wording(ctrl,db,'si.json'),title,date,omitted,evidence))
        if 'structure_images' in flags:
            files.update(structure_images(table,records,omitted))
    if 'plain_decisions' in flags:
        files['decisions.md'] = plain_decisions(ctrl,db,table,entries,plain,title,date,omitted,missing_steps)
    # Agent quotations must remain verbatim. Refuse a publication that would expose site information.
    if any(unsafe(data) for data in files.values()):
        raise ValueError('Optional publication contains site information; review the source wording.')
    return {name:data.encode('utf-8') for name,data in files.items()}


def publish_extras(ctrl, db, files):
    for name,data in files.items():
        path = ctrl.root/'results'/name
        publish(path,data)
        ctrl.ledger.artifact(db,path,'publication',archive=True)
    if 'structures/index.md' in files:
        old = db.execute("SELECT DISTINCT path FROM artifacts WHERE role='publication' AND path GLOB 'results/structures/*.svg'")
        for name, in old:
            if name.removeprefix('results/') not in files:
                (ctrl.root/name).unlink(missing_ok=True)
    return {'extras':['results/'+name for name in files]} if files else {}
