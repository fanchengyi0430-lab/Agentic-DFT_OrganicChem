"""Retell recorded checks, decisions and review requests in ledger order."""
from collections import Counter, defaultdict
import json
import re
from pathlib import PurePosixPath
from ..energy.diagram import review_digest
from ..search import CHECKPOINT_CLOSE


def wording(ref, group, code):
    return ref[group].get(code, f'(no plain wording on file for {code})')


def checkpoint_note(db, decision):
    detail, = json.loads(decision['evidence'])
    return (f"The job was {decision['successor_condition']}. "
            f"The reviewer's answer is in `{detail['answer_file']}`.")


def checkpoint_answer(db, decision):
    """The reviewer's whole answer as a block quote: it can hold several paragraphs, a list or a code block."""
    detail, = json.loads(decision['evidence'])
    answer = db.execute('SELECT reason FROM decisions WHERE id=?', (detail['review'],)).fetchone()[0]
    return ['> ' + line if line.strip() else '>' for line in answer.strip().splitlines()]


def checkpoint(ctrl, d):
    if d['question'] != 'Job checkpoint':
        return {'Plan':'plan','Energy table':'table'}.get(d['question'],'job')
    parent = ctrl.jobs.get(d['scope'],{}).get('parent')
    kind = ctrl.jobs.get(parent,{}).get('kind')
    return kind if kind in ('ts','irc') else 'job'


def review_groups(ctrl, decisions):
    groups = []
    for d in decisions:
        if d['actor'] != 'reviewer':
            continue
        ck = checkpoint(ctrl,d)
        job = ctrl.jobs.get(d['scope'],{})
        parent = ctrl.jobs.get(job.get('parent'),{})
        sources = frozenset((job.get('parent'),parent.get('partner'))) if ck=='irc' else job.get('parent')
        key = (ck, sources, d['reason'], d['decision'], d['evidence'])
        if ck in ('ts','irc') and groups and groups[-1][0]==key and d['scope'] not in [r['scope'] for r in groups[-1][1]]:
            groups[-1][1].append(d)
        else:
            groups.append((key,[d]))
    return groups


def _review_jobs(ctrl, d, table):
    ck = checkpoint(ctrl,d)
    if ck=='table' and json.loads(d['evidence'])[0]==review_digest(table):
        return set(ctrl.jobs)
    covered = set()
    if d['question']=='Job checkpoint':
        job = ctrl.jobs[d['scope']].get('parent')
        while job:
            covered.add(job)
            spec = ctrl.jobs[job]
            if spec.get('partner'):
                covered.add(spec['partner'])
            job = spec.get('parent')
    return covered


def review_answers(ctrl, db, table):
    answers = defaultdict(list)
    for d in db.execute("SELECT * FROM decisions WHERE actor='reviewer' ORDER BY rowid"):
        for job in _review_jobs(ctrl,d,table):
            answers[job].append(f"{checkpoint(ctrl,d)}: {d['decision'].upper().replace('-', ' ')} (ledger.sqlite, {d['id']})")
    return answers


def plain_decisions(ctrl, db, table, entries, ref, title, date, omitted, missing_steps):
    decisions = list(db.execute('SELECT * FROM decisions ORDER BY rowid'))
    attempts = defaultdict(list)
    for a in db.execute("""SELECT id,task FROM attempts WHERE state IN ('RUNNING','COMPLETED','FAILED')
                           OR spent>0 OR EXISTS(SELECT 1 FROM artifacts WHERE attempt=attempts.id
                           AND path='runs/' || attempts.id || '/output.log') ORDER BY rowid"""):
        attempts[a['task']].append(a['id'])
    checked = defaultdict(list)
    for entry in entries:
        checked[entry['attempt']].append(entry)
    def passed(a):
        return bool(checked[a]) and all(e['disposition']=='PASS' for e in checked[a])
    first = [j for j,ids in attempts.items() if passed(ids[0])]
    authorized = {d['scope'] for d in decisions if d['decision']=='retry'}
    repeated = [j for j,ids in attempts.items() if len(ids)>1 or ids[-1] in authorized or
                any(e['disposition']=='RETRY' for e in checked[ids[-1]])]
    held = [j for j,ids in attempts.items() if any(e['disposition']!='PASS' for a in ids for e in checked[a])]
    groups = review_groups(ctrl,decisions)
    requests = list(db.execute("SELECT * FROM requests WHERE kind='review' ORDER BY id"))
    requested = set()
    for r in requests:
        result = json.loads(r['result'] or '{}')
        requested.update(result.get('decisions',[]))
        if result.get('decision'):
            requested.add(result['decision'])
    answers = Counter(key[3] for key,rows in groups)
    count = len(requests)+sum(rows[0]['id'] not in requested for _,rows in groups)
    def join(items):
        return ', '.join(items[:-1])+' and '+items[-1] if len(items)>1 else items[0]
    review_text = join([f"{n} {answer.upper().replace('-', ' ')}" for answer,n in answers.items()]) if answers else 'no answers recorded'
    budget = table['budget']
    later = sum(len(attempts[j])>1 and passed(attempts[j][-1]) for j in repeated)
    repeats = (f"Of the {len(repeated)} calculations that needed a repeat, {later} subsequently passed." if repeated else
               'No calculations needed a repeat.')
    if len(repeated)==1:
        repeats = 'One calculation needed a repeat' + (', which passed.' if later else ' and had yet to pass.')
    summary = [f"{len(attempts)} planned calculations ran and {len(first)} passed on the first attempt.",repeats]
    def subject(job):
        spec = ctrl.jobs.get(job,{})
        kind = {'ts':'transition-state search','sp':'single-point energy','irc':'reaction-path calculation',
                'min':'geometry optimization and frequency calculation'}.get(spec.get('kind'), 'calculation')
        state = next((s['name'] for s in table['states'] if job in (s.get('small_job'),s.get('sp_job'))),None)
        return kind + (' for '+state if state else ' ('+job+')')
    summary.append('The '+join([subject(j) for j in held])+' required a decision.' if held else 'No calculations were held for a decision.')
    review_summary = f"The review record contained {count} requests with {review_text}."
    if count and answers=={'agree':count}:
        review_summary = f"The reviewer agreed at all {count} checkpoints." if count>1 else 'The reviewer agreed at the one checkpoint.'
    elif not count:
        review_summary = 'No reviews were recorded.'
    summary.extend([review_summary,
                    f"The calculations used {budget['spent']/3600:.3f} core-hours out of the approved {budget['cap']/3600:g}."])
    if any(s.get('frequency_kind')=='atom' for s in table['states']):
        summary.append(ref['one_atom'])
    seen = set()
    def explain(line, separate=False):
        notes = []
        for term,meaning in ref['terms'].items():
            if term in seen:
                continue
            pattern = r'\b'+term.replace(' ','[- ]')+r'\b'
            if term=='reaction-path calculation':
                pattern += r'|\bIRC\b'
            elif term=='transition state':
                pattern += r'|\bTS\b'
            elif term=='core-hours':
                pattern += r'|\bcore-hour\b'
            m = re.search(pattern,line,re.I)
            if m:
                seen.add(term)
                if separate:
                    notes.append(term.capitalize()+' — '+meaning+'.')
                    continue
                end = m.end()
                if line[m.start():end].lower()=='transition-state' and line[end:].startswith(' search'):
                    end += len(' search')
                line = line[:end]+' ('+meaning+')'+line[end:]
        return ' '.join(notes) if separate else line
    title_note = explain(title,separate=True)
    lines = ['# What was decided, and why','',title,'',date,'',*([title_note,''] if title_note else []),'## In short','',
             ' '.join(explain(s) for s in summary),*['\n'+s for s in missing_steps],'','## Step by step','']
    if not any(s['status']=='verified' for s in table['states']):
        lines.extend(['No structures qualified.',''])
    events = []
    def add(when,actor,sentences,evidence,quote=None,meaning=None):
        events.append((when or '',actor,sentences,evidence,quote,meaning))
    for r in requests:
        manifest = r['target']+'/manifest.json'
        info = json.loads(ctrl.ledger.verified(db,ctrl.root/manifest))
        ck = info['checkpoint']
        if ck=='job' and info['jobs']:
            ck = checkpoint(ctrl,dict(question='Job checkpoint',scope=info['jobs'][0]))
        add(r['requested'],'the lead agent',[wording(ref,'checkpoints',ck)],manifest)
        event = db.execute('SELECT state FROM events WHERE request=?',(r['id'],)).fetchone()
        if event and event['state'] in ('failed','refused'):
            add(r['updated'],'the tool',['The review request ended without an answer.'],manifest)
    for r in db.execute("""SELECT r.*,e.id AS event_id FROM events e JOIN requests r ON r.id=e.request
                            WHERE r.kind='submit' AND e.state IN ('refused','failed') ORDER BY e.id"""):
        add(r['updated'],'the tool',['The requested calculation could not be started.'],
            f"ledger.sqlite (event {r['event_id']})")
    reviews = {rows[0]['id']:rows for _,rows in groups}
    job_by_attempt = {a:j for j,ids in attempts.items() for a in ids}
    for d in decisions:
        kind,actor,scope = d['decision'],d['actor'],d['scope']
        record = 'ledger.sqlite (decision '+d['id']+')'
        when = d['recorded_at']
        evidence = json.loads(d['evidence'])
        if actor=='gate':
            job = job_by_attempt.get(scope)
            for e in checked[scope]:
                if e['disposition']=='PASS' and (not job or attempts[job][0]==scope or e['verdict']=='comparison'):
                    continue
                words = [wording(ref,'reasons',c) for c in e['reasons']]
                meaning = None
                if job and attempts[job][0]!=scope and e['verdict']!='comparison':
                    words.insert(0,'The repeated calculation finished.')
                    if passed(scope):
                        meaning = 'The report could use the passing attempt in place of the earlier one.'
                words.append(wording(ref,'decisions',e['disposition']))
                label = subject(job) if job else e['job']
                add(when,'the tool',[label[0].upper()+label[1:]+'.',*words],e['path'],meaning=meaning)
        elif actor=='reviewer':
            if d['id'] not in reviews:
                continue
            rows = reviews[d['id']]
            path = next((x for x in evidence if isinstance(x,str) and x.startswith('reviews/packets/')),None)
            ck = checkpoint(ctrl,d)
            record = 'ledger.sqlite (decisions '+', '.join(row['id'] for row in rows)+')' if len(rows)>1 else record
            if path:
                packet = PurePosixPath(path).parent.name
                candidates = [packet]+[f"{packet}-request-{r['id']}" for r in requests if r['target']+'/manifest.json'==path]
                for candidate in candidates:
                    answer = 'reviews/answers/'+candidate+'.md'
                    if (ctrl.root/answer).is_file() and (ctrl.root/answer).read_text(encoding='utf8').splitlines()==d['reason'].splitlines():
                        record += ', '+answer
            # A hand-recorded answer dates the review, not a separate request.
            words = [] if d['id'] in requested else [wording(ref,'checkpoints',ck)]
            add(when,'the reviewer agent',[*words,wording(ref,'decisions',kind)],record,d['reason'])
        elif kind == 'displaced_ends':
            add(when, 'the lead agent', [wording(ref, 'decisions', kind), wording(ref, 'recipes', kind)],
                record, d['reason'])
        elif d['question'] == CHECKPOINT_CLOSE:
            add(when, 'the lead agent', [checkpoint_note(db, d)], record, d['reason'])
        elif d['question']=='Leave search rung':
            add(when,'the lead agent',[f"The lead agent left rung {evidence[0]} of step {scope}."],record,d['reason'])
        elif d['question'] in ('Question for the user','Update cap question','Answer question'):
            if d['question']=='Answer question':
                add(when,'you',[f'You answered question {evidence[0]}.'],record,d['reason'])
            else:
                add(when,'the lead agent' if actor=='lead' else 'the tool',
                    ['The following calculations needed your decision: '+', '.join(evidence[0]['jobs'])+'.'],record,d['reason'])
        else:
            words = [wording(ref,'decisions',kind)]
            meaning = None
            if kind=='retry':
                recipe = next((v['recovery'].get('recipe') for v in evidence if isinstance(v,dict) and 'recovery' in v),None)
                entry = next((e for e in checked[scope] if e['verdict']==d['question'].removeprefix('Review ')),None)
                if entry:
                    gate = json.loads(ctrl.ledger.verified(db,ctrl.root/entry['path']))
                    recipe = recipe or gate.get('retry_code') or ('resubmit' if all(c.startswith('scheduler_') for c in entry['reasons']) else None)
                preview = next((v['retry_preview'] for v in evidence if isinstance(v,dict) and 'retry_preview' in v),None)
                if preview and preview['kind'] != 'displace':
                    words.append(preview['description'])
                elif recipe:
                    words.append(wording(ref,'recipes',recipe))
            if kind=='close':
                meaning = 'This branch could supply no further result.'
            if d['question'] in ('Assess unresolved step','Assess closed step') and any(
                    s['id']==scope and s['status']=='unresolved' for s in table['steps']):
                meaning = 'The report left the barrier for this step unresolved.'
            if kind=='approve':
                record += ', plan/approval.txt'
            if kind=='retry' or kind=='close':
                if scope in job_by_attempt:
                    label = subject(job_by_attempt[scope])
                    words.insert(0,label[0].upper()+label[1:]+'.')
                record += ''.join(', '+e['path'] for e in checked[scope])
            who = {'user':'you','operator':'you','lead':'the lead agent'}.get(actor,'the tool')
            add(when,who,words,record,d['reason'] if actor=='lead' else None,meaning)
    for event in db.execute("SELECT * FROM events WHERE attempt IS NOT NULL AND state IN ('FAILED','CANCELLED') ORDER BY id"):
        if not checked[event['attempt']]:
            # Older events have no timestamp column. Preserve the gap in the chronology.
            add(None,'the tool',[wording(ref,'reasons','scheduler_'+event['state'].lower())],
                f"ledger.sqlite (event {event['id']})")
    merged = []
    for e in sorted(events,key=lambda e:e[0]):
        # A lead woken for several updates records one note for each; show the note once with all its records.
        if merged and merged[-1][1:3]==e[1:3] and merged[-1][4:]==e[4:]:
            merged[-1] = (*merged[-1][:3],merged[-1][3]+'; '+e[3],*e[4:])
        else:
            merged.append(e)
    for when,actor,words,evidence,quote,meaning in merged:
        lines.extend([f"### {when[:16]+' UTC' if when else 'Time unrecorded'} — {actor}",'',' '.join(explain(w) for w in words),''])
        if quote:
            lines.extend(["In the agent's words:",'',*['> '+line if line else '>' for line in quote.splitlines()],''])
            note = explain(quote,separate=True)
            if note:
                lines.extend([note,''])
        if meaning:
            lines.extend(['What it means for the result: '+meaning,''])
        lines.extend(['Evidence: '+evidence,''])
    lines.extend(['Passed at the first attempt: '+(', '.join(first) or 'none')+'.','',*omitted])
    return '\n'.join(lines).rstrip()+'\n'
