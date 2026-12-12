"""Read-only evidence packets for independent checkpoint reviews."""
import json
import os
from pathlib import Path
import re
import shutil
import time
import unicodedata

from ..energy.pathway import project_table, publish_table, record_table, review_digest, stability_result
from ..controller import displacement
from ..io import DATA, digest, encoded, project_stage, publish
from ..report.pathway import competition_lines, pairing_lines, imaginary_notes, report_steps, step_line
from ..transport.helper import file_hash


def answer_text(raw):
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('unreadable reviewer answer: expected UTF-8') from None


def first_line(text):
    line = next((s for s in text.splitlines() if s.strip()), '')
    return re.sub(r'^[\s*_#>]+|[\s*_#>]+$', '', line)


def answer_word(text):
    line = first_line(text)
    match = re.match(r'(CANNOT TELL|DISAGREE|AGREE)(.*)$', line)
    if match:
        tail = match[2].lstrip('*_').lstrip()
        if not tail or unicodedata.category(tail[0]).startswith('P'):
            return match[1].lower().replace(' ', '-')
    raise ValueError('unreadable reviewer answer: first line must begin with AGREE, DISAGREE or CANNOT TELL')


def _inside(path, root):
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError('packet evidence must stay inside the project')
    return path


def _irc_partner(jobs, key):
    irc = jobs[key]
    return irc.get('partner') or next(k for k,j in jobs.items() if j['kind'] == 'irc' and
        j['parent'] == irc['parent'] and j['input']['direction'] != irc['input']['direction'])


def _ancestors(ctrl, db, jobs):
    ctrl.require_open_checkpoints(db, jobs)
    sources = set()
    for job in jobs:
        definition = ctrl.jobs.get(job, {})
        if not definition.get('reviewer_checkpoint'):
            raise ValueError('expected a planned reviewer checkpoint: ' + job)
        parent = definition.get('parent')
        selected = displacement.for_end(db, ctrl.jobs, job)
        ctrl._qualified_parent(db, selected['ts_job'] if selected else parent)
        while parent and parent not in sources:
            sources.add(parent)
            ancestor = ctrl.jobs[parent]
            if ancestor['kind'] == 'irc':
                sources.add(_irc_partner(ctrl.jobs, parent))
            parent = ancestor.get('parent')
    return [key for key in ctrl.jobs if key in sources]


def _checkpoint_lines(jobs):
    groups = {}
    for key, job in jobs.items():
        if job.get('reviewer_checkpoint'):
            parent = job.get('parent')
            parents = (parent,) if parent else ()
            if parent and jobs[parent]['kind'] == 'irc':
                pair = (parent, _irc_partner(jobs, parent))
                parents = tuple(k for k in jobs if k in pair)
            groups.setdefault(parents, []).append(key)
    lines = []
    for parents, children in groups.items():
        verb = ' waits' if len(children) == 1 else ' wait'
        review = 'the review of ' + ', '.join(parents) if parents else 'a reviewer'
        lines.append('- ' + ', '.join(children) + verb + ' for ' + review)
    return lines or ['No job in this plan waits for a reviewer.']


def _spin_line(ctrl,db,key,row,raw,checked,species):
    from ..codes.gaussian16.parser import parse
    from ..gates.planned import density_rows
    job = ctrl.jobs[key]
    try:
        links = parse(raw)
    except (ValueError,ArithmeticError):
        links = []
    observed = [link.get('spin_before') or link.get('spin_expectation') for link in links]
    values = ', '.join(f"{v['value']:.3f}" if v else 'unreported' for v in observed)
    densities = sorted(density_rows(links[-1],species),key=lambda r:-r['density'])[:3] if links else []
    centres = ', '.join(f"{r['element']}{r.get('map',r['atom'])} {r['density']:.3f}" for r in densities)
    if job['kind']=='stability':
        status = checked['disposition']
    else:
        parent,attempt = (key,row['id']) if job['kind'] in ('min','ts') else (job.get('parent'),row['parent'])
        status = stability_result(ctrl,db,parent,attempt)['status']
    return f"- {key} ({row['id']}) — S² {values or 'unreported'}; largest spin densities: {centres or 'unreported'}; stability: {status}."


def _brief(ctrl, checkpoint, jobs, role, files, table=None, spin_lines=(), cross_check=None, displaced_jobs=(), displacement_available=False):
    checkpoints = {'plan': ('the plan before approval', 'The plan,'),
                   'table': ('the final energy table', 'The final energy table.')}
    sections = [checkpoints[checkpoint]] if checkpoint in checkpoints else []
    for key in jobs:
        job = ctrl.jobs[key]
        parent = ctrl.jobs[job['parent']]
        step = parent.get('step') or job.get('step')
        if key in displaced_jobs and parent['kind'] == 'irc':
            sections.append(('the displaced starts before the end minima', 'An optimised end of the path'))
        elif parent['kind'] == 'ts':
            title = 'the transition state' + (f' of step {step}' if step else '') + ' before its IRC'
            sections.append((title, 'The first transition state'))
        elif parent['kind'] == 'irc':
            sections.append(('the IRC before the end minima', 'The first IRC.'))
        elif parent['kind'] == 'min' and parent.get('input', {}).get('type') == 'irc_end':
            sections.append(('the optimised end of the path before its single point', 'An optimised end of the path'))
        else:
            sections.append(('job checkpoint', None))
    lines = ['# Independent review', '', ctrl.plan['question'], '']
    for title, marker in dict.fromkeys(sections):
        prefix = '- **' + marker if marker else 'A packet:'
        paragraph = next(s for s in role.splitlines() if s.startswith(prefix))
        if displaced_jobs and marker == 'An optimised end of the path':
            guidance = next(s.strip() for s in role.splitlines() if s.startswith("  Where the check's"))
            if title == 'the displaced starts before the end minima':
                paragraph = ('Review the stopped paths and proposed starting geometries now. The checks on the '
                             'optimised minima require their finished outputs. ' + guidance)
            else:
                paragraph += ' ' + guidance
        if checkpoint == 'table' and table and any(s.get('path_evidence') == 'displacement' for s in table['steps']):
            paragraph += ' ' + next(s.strip() for s in role.splitlines() if s.startswith('  Where a step is marked'))
        lines.extend(['## ' + title, '', '> ' + paragraph.removeprefix('- '), ''])
    if checkpoint == 'plan':
        plan = ctrl.plan
        reason = "The lead's reason: " + plan['protocol_reason'] if 'protocol_reason' in plan else 'The plan gives no reason for this choice.'
        lines.extend(['## Protocol', '', f"`{plan['protocol_id']}`, revision {plan['protocol_revision']}. {reason}", '',
                      "The routes of the protocol entry are templates. A job whose input is `checkpoint` reads its parent's checkpoint, "
                      'which the generated input names in `%oldchk`. For a single point the tool also adds `Geom=AllCheck Guess=Read` to the route, '
                      "so its geometry and its starting wavefunction are the parent's. `dft job show` prints the exact input of a job.", '',
                      '## Reviewer checkpoints in this plan', '',
                      'A job can start when its `parent` has passed and every job that lists it under `on_pass` has passed. '
                      'A job with the input `irc_end` starts from the last point of the reaction path on the side it names. '
                      'It can start only when both directions of the IRC pair have passed, and the tool tells the two sides apart by how the forming and '
                      'breaking distances changed from the transition state to each end, not by the name of the direction. '
                      "A job marked `reviewer_checkpoint` does not start, even then, until a reviewer's agreement has been recorded for it.", '',
                      *_checkpoint_lines(plan.get('jobs', ctrl.jobs)), '',
                      'The final energy table has its own review, and the report shows its status.', ''])
        if displacement_available and any(j['input']['type'] == 'irc_end' for j in ctrl.jobs.values()):
            lines.extend(['After an IRC direction exhausts its short-step retry, a lead decision can instead '
                          'release both end minima from the displaced transition state. Their planned reviewer '
                          'checkpoints still apply.', ''])
        for s in plan['species']:
            if len(s['atoms'])==1:
                lines.extend([f"{s['name']}: one atom. Single point only; its thermal terms are computed by the tool (ideal-gas translation).",''])
        if any(f['path'].startswith('plan/sources/') for f in files):
            lines.extend(['## What the user supplied', '',
                          "The files under `plan/sources/` are what the user supplied and the tool's records of reading and preparing the structures. "
                          "Compare the plan's species with them.", ''])
    if jobs:
        lines.extend(['Agreement releases ' + ', '.join(jobs) + '.', ''])
    if table:
        from ..energy.pathway import UNRESOLVED_DIFFERENCES
        if any(row['status'] == 'unresolved' for row in table['differences']):
            lines.extend([UNRESOLVED_DIFFERENCES,''])
        states = {s['id']:s for s in table['states']}
        step_notes, other_notes = imaginary_notes(table['steps'], states)
        if table['steps'] or other_notes:
            lines.extend(['## Step energy references', ''])
            for step in table['steps']:
                lines.extend([step_line(step, states), *step_notes[step['id']]])
            lines.extend([*other_notes, *competition_lines(table,states), ''])
            if table['conventions'].get('standard_state'):
                lines.extend([table['conventions']['standard_state'], ''])
        if table.get('ion_pairing'):
            lines.extend([*pairing_lines(table,states),'',
                          'Is every barrier measured from the associated ion pair or from a complex that contains it, and is every number that starts from separated ions presented as an ion-pairing energy and not as a barrier?', ''])
    if spin_lines:
        lines.extend(['## Open-shell evidence','',*spin_lines,''])
    if cross_check:
        lines.extend(["`results/cross-check.json` compares this table with independent readings of the Gaussian "
                      f"output by cclib and GoodVibes. Overall {cross_check['result']}. For each DIFFERENT row, "
                      "inspect that state's output and describe the difference in your answer.", ''])
    lines.extend(['## Answer', '', 'Write AGREE, DISAGREE or CANNOT TELL on the first line. Follow reviewer.md.', '',
                  '## Files (SHA-256)', '', *[f"- {f['path']}  {f['sha256']}" for f in files],
                  '', 'The manifest also fingerprints REVIEW.md.', ''])
    return '\n'.join(lines).encode('utf-8')


def build_packet(ctrl, checkpoint, jobs=()):
    jobs = list(dict.fromkeys(jobs))
    packets = _inside(ctrl.root/'reviews/packets', ctrl.root)
    packets.mkdir(exist_ok=True)
    with ctrl.ledger.transaction() as db, project_stage(packets) as tmp:
        stage = tmp/'packet'
        stage.mkdir()
        files = []
        def add(name, data):
            dest = stage/name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            files.append(dict(path=name, size=len(data), sha256=digest(data)))
        def copy(source, name, artifact=None):
            src = _inside(ctrl.root/source, ctrl.root)
            pin = db.execute('SELECT size,sha256 FROM artifacts WHERE path=? AND id=coalesce(?,id) ORDER BY id DESC LIMIT 1',
                             (source, artifact)).fetchone()
            if not pin:
                raise ValueError('missing pinned packet evidence: ' + source)
            dest = stage/name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            if dest.stat().st_size != pin['size'] or file_hash(dest) != pin['sha256']:
                raise ValueError('artifact fingerprint mismatch: ' + source)
            files.append(dict(path=name, size=pin['size'], sha256=pin['sha256']))
        names = ['plan.json', 'protocol.json', 'recovery.json', 'energy.json']
        if 'energy' in ctrl.plan:
            names.extend(ctrl.plan['energy'][k] for k in ('states_file', 'differences_file'))
        for name in names:
            copy('plan/'+name, 'plan/'+name)
        if checkpoint == 'plan':
            source_paths = {'plan/sources/'+name for name in ctrl.plan.get('structure_sources', [])}
            source_paths.update(path for path, in db.execute("SELECT DISTINCT path FROM artifacts WHERE path GLOB 'plan/sources/*'"))
            for path in sorted(source_paths):
                copy(path, path)
        for row in db.execute("""SELECT DISTINCT path FROM artifacts WHERE role IN ('simulation-input','pilot-input')
                                 AND path GLOB 'plan/rules/*.json' ORDER BY path"""):
            copy(row[0], row[0])
        for name in sorted({j['input']['file'] for j in ctrl.jobs.values() if j['input']['type'] == 'file'}):
            copy('inputs/'+name, 'plan/inputs/'+name)
        role = (DATA/'agents/reviewer.md').read_bytes()
        displacement_available = json.loads((stage/'plan/recovery.json').read_bytes())['revision'] >= 9
        if not displacement_available:
            role = re.sub(rb'\r?\n\r?\n  Where (?:the check\'s `geometry_source`|a step is marked)[^\r\n]*', b'', role)
        add('reviewer.md', role)
        manifest = dict(checkpoint=checkpoint, jobs=jobs, files=files)
        sources = []
        table = cross_check = None
        if checkpoint == 'table':
            from ..verify.publication import FILE, read_check
            table = project_table(ctrl, db)
            publications = publish_table(ctrl, db, table)
            manifest['review_digest'] = review_digest(table)
            for name, artifact in publications.items():
                copy(name, name, artifact)
            raw_check = read_check(ctrl, db)
            if raw_check is not None:
                check = json.loads(raw_check)
                if check['table_sha256'] == manifest['review_digest']:
                    add(FILE, raw_check)
                    cross_check = check
            sources = ctrl.jobs
        elif checkpoint == 'job':
            sources = _ancestors(ctrl, db, jobs)
        radicals = {s['id']:s for s in ctrl.plan['species'] if s['multiplicity']>1}
        if checkpoint=='job':
            sources += [k for k,j in ctrl.jobs.items() if j['kind']=='stability' and j['species'] in radicals
                        and j['parent'] in sources and k not in sources]
        spin_lines = []
        for key in sources:
            (stage/'jobs'/key).mkdir(parents=True)
            for ordinal, row in enumerate(ctrl._attempts(db, key), 1):
                attempt = row['id']
                radical = ctrl.jobs[key]['species'] in radicals
                if radical and not db.execute('SELECT 1 FROM verdict_refs WHERE attempt=?',(attempt,)).fetchone():
                    spin_lines.append(f'- {key} ({attempt}) — awaiting checked output.')
                    continue
                folder = f'jobs/{key}/{ordinal}/'
                for name in ('input.gjf','output.log'):
                    copy(f'runs/{attempt}/{name}', folder+name)
                copy(f'gates/{attempt}.json', folder+'check.json')
                if radical:
                    checked = json.loads((stage/folder/'check.json').read_bytes())
                    raw = (stage/folder/'output.log').read_bytes()
                    spin_lines.append(_spin_line(ctrl,db,key,row,raw,checked,radicals[ctrl.jobs[key]['species']]))
        displaced_jobs = []
        for key in jobs:
            job = ctrl.jobs[key]
            end = key if job['input']['type'] == 'irc_end' else job.get('parent')
            if end and (selection := displacement.for_end(db, ctrl.jobs, end)):
                displaced_jobs.append(key)
                path = 'displacement/' + selection['ts_attempt'] + '.json'
                if not (stage/path).exists():
                    add(path, encoded(selection))
        if table:
            table = dict(table, steps=report_steps(ctrl, db, table))
        add('REVIEW.md', _brief(ctrl, checkpoint, jobs, role.decode('utf-8'), files, table, spin_lines, cross_check, displaced_jobs, displacement_available))
        raw = encoded(manifest)
        (stage/'manifest.json').write_bytes(raw)
        for path in stage.rglob('*'):
            if path.is_file():
                path.chmod(0o444)
        occupied = {p.name for p in packets.iterdir()}
        occupied.update(Path(row[0]).parent.name for row in db.execute("SELECT path FROM artifacts WHERE role='review-packet'"))
        n = 1 + max((int(name.split('-')[1]) for name in occupied if re.fullmatch(checkpoint+r'-[0-9]+', name)), default=0)
        packet = packets/f'{checkpoint}-{n}'
        deadline = time.monotonic() + 2
        for delay in (0.1, 0.2, 0.4, 0.8, None):
            try:
                stage.rename(packet)
                break
            except PermissionError:
                if delay is None or time.monotonic() + delay > deadline:
                    raise
                time.sleep(delay)
                if time.monotonic() >= deadline:
                    raise
        ctrl.ledger.artifact(db, packet/'manifest.json', 'review-packet')
    return dict(packet=str(packet), sha256=digest(raw))


def verify(ctrl, db, folder):
    folder = Path(folder)
    if not folder.is_absolute() and not folder.exists():
        folder = ctrl.root/folder
    folder = _inside(Path(os.path.abspath(folder)), ctrl.root)
    if folder.parent != ctrl.root/'reviews/packets' or not re.fullmatch(r'(plan|table|job)-[1-9][0-9]*', folder.name):
        raise ValueError('expected a review packet of this project')
    path = _inside(folder/'manifest.json', ctrl.root)
    raw = ctrl.ledger.verified(db, path)
    manifest = json.loads(raw)
    if manifest['checkpoint'] == 'job':
        ctrl.require_open_checkpoints(db, manifest['jobs'])
    listed = {f['path']:f for f in manifest['files']}
    found = set()
    for item in folder.rglob('*'):
        _inside(item, folder)
        if item.is_dir() or item == path:
            continue
        name = item.relative_to(folder).as_posix()
        f = listed.get(name)
        if not f or not item.is_file() or item.stat().st_size != f['size'] or file_hash(item) != f['sha256']:
            raise ValueError('packet file mismatch: ' + name)
        found.add(name)
    if found != listed.keys():
        raise ValueError('packet files missing')
    return folder, manifest, [path.relative_to(ctrl.root).as_posix(), digest(raw)]


def checkpoint_answer_file(ctrl, db, review):
    raw = review['reason'].encode('utf-8')
    manifest = next((p for p in json.loads(review['evidence'])
                     if isinstance(p, str) and p.startswith('reviews/packets/')), None)
    if manifest:
        packet = Path(manifest).parent
        name = packet.name
        for row in db.execute("SELECT id,result FROM requests WHERE kind='review' AND state='done' AND target=?",
                              (packet.as_posix(),)):
            if review['id'] in json.loads(row['result']).get('decisions', []):
                name += f"-request-{row['id']}"
                break
        path = _inside(ctrl.root/'reviews/answers'/(name+'.md'), ctrl.root)
        if path.is_file() and path.read_bytes() == raw:
            return path.relative_to(ctrl.root).as_posix()
    # Hand-recorded and older answers need a project-local copy of the ledger text.
    path = _inside(ctrl.root/'reviews/answers'/f'checkpoint-{digest(raw)}.md', ctrl.root)
    publish(path, raw)
    return path.relative_to(ctrl.root).as_posix()


def record(ctrl, folder, text, *, expected_packet=None, reviewer_program=None, request=None):
    with ctrl.ledger.transaction() as db:
        folder, manifest, evidence = verify(ctrl, db, folder)
        if expected_packet is not None and evidence[-1] != expected_packet:
            raise ValueError('review packet changed during the run')
        answer = answer_word(text)
        if request and not db.execute("SELECT 1 FROM requests WHERE id=? AND state='launched' AND token=? AND expires>?",
                                      (request['id'], request['token'], ctrl.transport.now)).fetchone():
            raise ValueError('expired review request claim')
        if manifest['checkpoint'] == 'table':
            result = record_table(ctrl, db, answer, text, evidence, manifest['review_digest'], reviewer_program=reviewer_program)
        else:
            evidence.insert(0, digest(ctrl.ledger.verified(db, ctrl.root/'plan/plan.json')))
            if manifest['checkpoint'] == 'plan':
                decisions = [ctrl.ledger.decision(db, 'reviewer', 'Plan', evidence, answer, text,
                             ctrl.project, 'plan before approval', reviewer_program=reviewer_program)]
            else:
                decisions = [ctrl.ledger.decision(db, 'reviewer', 'Job checkpoint', evidence, answer, text,
                             key, 'parent qualified', reviewer_program=reviewer_program) for key in manifest['jobs']]
            result = dict(decisions=decisions)
        if expected_packet is not None:
            name = folder.name + (f"-request-{request['id']}" if request else '')
            path = _inside(ctrl.root/'reviews/answers'/(name+'.md'), ctrl.root)
            publish(path, text.encode('utf-8'))
            result['answer_file'] = str(path)
        if request:
            result['answer'] = answer.upper().replace('-', ' ')
            ctrl.ledger.finish_request(db, request['id'], 'done', result)
    return result
