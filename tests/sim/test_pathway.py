import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import time
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft import cli
from agentdft.agent import agent_command, invoke_reviewer
from agentdft.codes.gaussian16.inputs import route_for
from agentdft.energy.diagram import review_digest
from agentdft.energy.pathway import difference, effective_barrier, pathways, state_energy
from agentdft.io import DATA, EXAMPLE, digest, read_json
from agentdft.review import answer_word, build_packet, record
from tests.support import ProjectCase, wait_for_workers
from tests.sim import test_plan_execution as replay
from tests.unit import test_general_gates as f


class PathwayCase(ProjectCase):
    def pathway_inputs(self, zero='a', checkpoints=(), *, summed=False):
        plan = read_json(EXAMPLE / 'plan.json')
        plan.update(pilot='offline', cap_core_hours=8, protocol_id='m062x-631gd-6311pgdp-gas-tight', temperature_k=300)
        bonds = [[1,2], [2,3], [1,3]]
        plan['species'][0].update(atoms=['C']*3, bonds=bonds, expected_symmetry_number=2)
        plan['jobs'] = {}
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        plan['protocol_revision'] = protocol['revision']
        logs = {}
        folder = self.root.parent
        state_rows = ['state,small_job,sp_job,species,origin,name']
        names = dict(a='Reactant chair', s='Chair saddle', b='Product minimum')
        for name, kind, energy in [('a','min',-20.1), ('s','ts',-20.08), ('b','min',-20.12)]:
            job = dict(kind=kind, species='s1', input=dict(type='file', file='ethylene.xyz'))
            if kind == 'ts':
                job['roles'] = dict(reacting_pairs=[dict(pair=[1,2],sense='forming')])
            sp = dict(kind='sp', species='s1', parent=name, input=dict(type='parent'))
            plan['jobs'].update({name:job, name+'sp':sp})
            logs[name] = f.GeneralGates().optimization(route=route_for(job,protocol,plan),
                                                       value=-120 if kind=='ts' else 120,last_x=1.0)
            coords = [['C',0,0,0],['C',1,0,0],['C',0,1,0]]
            logs[name+'sp'] = (route_for(sp,protocol,plan)+'\n-----\n'+f.STATE+f.frame()
                                +f'SCF Done: E(RM062X) = {energy} A.U.\n'+f.archive(coords,energy)+f.NORMAL).encode()
            origin = 'agent-proposed' if name=='b' else 'user-described'
            state_rows.append(f'{name},{name},{name}sp,s1,{origin},{names[name]}')
        paths = []
        steps = []
        for key, details in [('primary',dict(ts='s')), ('alternate',{}), ('association',dict(ts_sought=False))]:
            steps.append(dict(id=key, reactant='a', product='b', reactants=plan['states'][0]['terms'],
                              products=plan['states'][0]['terms'], paths=[key], forming=[], breaking=[],
                              guides=[], rungs=[], **details))
            paths.append(dict(id=key, states=['a','b'], steps=[key]))
        plan['steps'] = steps
        for job in checkpoints:
            plan['jobs'][job]['reviewer_checkpoint'] = True
        plan['energy'] = dict(states_file='states.csv', differences_file='changes.csv', reference_zero=zero, paths=paths)
        if summed:
            state_rows.append('c,b,bsp,s1,literature,Other chair')
            reactant, product, ts = zero, 'c|b + a', 's + a'
            steps[0].update(reactant=reactant, product=product, ts=ts)
            plan['steps'] = steps[:1]
            plan['energy'].update(paths=[dict(paths[0], states=[reactant, product])],
                                  effective_barriers=[dict(name='ensemble', ts_set=[ts], reactant_set=[reactant])])
        if zero == 'missing':
            state_rows.append('missing,,,s1,user-described,Reference conformer')
            plan['jobs']['search'] = dict(plan['jobs']['s'])
            logs['search'] = b'Wrong number of Negative eigenvalues: Desired= 1 Actual= 2\nError termination\n'
        (folder/'states.csv').write_text('\n'.join(state_rows)+'\n')
        (folder/'changes.csv').write_text('name,from,to\nreaction,a,b\npair,a|b + s,b + s\n')
        return plan, logs

    def open_pathway(self, zero='a', checkpoints=(), *, summed=False):
        plan, logs = self.pathway_inputs(zero, checkpoints, summed=summed)
        self.ctrl = replay.PlanExecutionTests.open_project(self, plan, logs, b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        return plan


class CheckpointClosureTests(PathwayCase):
    def test_latest_answer_controls_atomic_unattended_close(self):
        self.open_pathway(checkpoints=('s','asp'))
        self.finish('a')
        reason = self.root.parent/'reason.txt'
        args = ('review','close','--job','s','--job','asp','--reason-file',reason)
        reason.write_text('No permitted repair addresses the objection.')
        with self.assertRaisesRegex(ValueError, 's: no recorded'):
            self.lead(*args)
        with self.assertRaisesRegex(ValueError, 'not a planned reviewer checkpoint'):
            self.ctrl.close_checkpoint(['a'], 'Stop here.')
        self.ctrl.review_checkpoint('s', 'CANNOT TELL. The supplied evidence is insufficient.')
        self.ctrl.review_checkpoint('asp', 'DISAGREE. Check the soft mode.')
        self.ctrl.review_checkpoint('asp', 'AGREE. Updated evidence qualifies.')
        with self.assertRaisesRegex(ValueError, 'asp: latest job checkpoint answer is AGREE'):
            self.lead(*args)
        self.assertNotIn('closed', self.ctrl.job_status())
        packet = build_packet(self.ctrl, 'job', ['asp'])['packet']
        # These requests were queued before the lead acted.
        self.lead('cluster','submit','--job','asp')
        self.lead('review','run','--packet',packet)
        review = self.ctrl.review_checkpoint('asp', 'DISAGREE. The objection stands.')
        with self.assertRaisesRegex(ValueError, '--reason-file'):
            self.lead('review','close','--job','asp')
        reason.write_text('  ')
        with self.assertRaisesRegex(ValueError, 'written reason'):
            self.lead(*args)
        reason.write_text('No permitted repair addresses the objection.')
        decisions = self.lead(*args)['decisions']
        self.assertEqual(len(decisions), 2)
        with self.ctrl.ledger.reading() as db:
            row = db.execute('SELECT * FROM decisions WHERE id=?', (decisions[1],)).fetchone()
        detail, = json.loads(row['evidence'])
        self.assertEqual((row['actor'],row['decision'],row['scope']), ('lead','close','asp'))
        self.assertEqual(detail['review'], review['decision'])
        self.assertEqual(detail['plan_sha256'], digest((self.root/'plan/plan.json').read_bytes()))
        status = self.ctrl.job_status()
        self.assertEqual(status['closed']['s'], "closed by the lead after the reviewer's CANNOT TELL at the checkpoint of s")
        self.assertEqual(status['closed']['s'], status['closed']['ssp'])
        self.assertTrue(all(status['jobs'][k] == 'closed' for k in ('s','ssp','asp')))
        self.assertTrue(all(r['state'] == 'refused' for r in status['requests']))
        self.assertIn('step primary is unresolved: record an assessment with dft job assess', status['unresolved'])
        with self.assertRaisesRegex(ValueError, 'already closed'):
            self.lead(*args)
        with self.assertRaisesRegex(ValueError, 'checkpoint is closed'):
            self.lead('review','run','--packet',packet)
        with self.assertRaisesRegex(ValueError, 'checkpoint is closed'):
            build_packet(self.ctrl, 'job', ['asp'])
        with self.assertRaisesRegex(ValueError, 'checkpoint is closed'):
            record(self.ctrl, packet, 'AGREE')
        with self.assertRaisesRegex(ValueError, 'checkpoint is closed'):
            self.ctrl.review_checkpoint('asp','AGREE')

    def test_open_question_and_existing_attempt_refuse_closure(self):
        self.open_pathway(checkpoints=('asp','ssp'))
        self.finish('a')
        self.finish('s')
        self.ctrl.review_checkpoint('ssp', 'AGREE')
        self.finish('ssp')
        self.ctrl.review_checkpoint('ssp', 'CANNOT TELL')
        with self.assertRaisesRegex(ValueError, 'already has an attempt'):
            self.ctrl.close_checkpoint(['ssp'], 'Stop here.')
        self.ctrl.review_checkpoint('asp', 'DISAGREE')
        reason, choice = self.root.parent/'reason.txt', self.root.parent/'choice.txt'
        reason.write_text('The user has a choice.')
        choice.write_text('Use the other branch\n0 additional core-hours')
        self.lead('escalation','open','--kind','chemistry','--job','asp','--found-file',reason,'--choice-file',choice)
        with self.assertRaisesRegex(ValueError, 'named in open question'):
            self.lead('review','close','--job','asp','--reason-file',reason)


class PathwayTests(PathwayCase):
    def test_lead_closes_unreadable_reference_and_finishes(self):
        from agentdft.agent.config import configure
        from agentdft.watch import tick
        from agentdft.watch.status import status

        plan, logs = self.pathway_inputs()
        # Remove only the last archive end mark before replay. Both Gaussian steps still end normally.
        before, mark, tail = logs['a'].rpartition(b'\\@')
        self.assertTrue(mark)
        logs['a'] = before + tail
        line = len(before.splitlines())
        (self.root.parent/'changes.csv').write_text('name,from,to\nreaction,a,b\nproduct from saddle,s,b\n')
        self.ctrl = replay.PlanExecutionTests.open_project(self, plan, logs, b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        result = self.finish('a')
        attempt = result['attempt']
        self.assertEqual((result['state'], result['verdict']), ('COMPLETED', 'ERROR'))
        gate = read_json(self.root/'gates'/(attempt+'.json'))
        self.assertEqual(gate['reasons'], ['inconsistent_log'])
        self.assertEqual(len([link['normal'] for link in gate['locations']['links']]), 2)
        reason = self.root.parent/'reason.txt'
        reason.write_text(f'Both steps ended normally. The check returned inconsistent_log at output.log line {line}. '
                          'The reactant chair and the reaction difference depend on this record. '
                          'Repair the reader and recheck the kept output in an attended session.')
        args = ('--attempt', attempt, '--verdict', 'minimum', '--reason-file', reason)
        with self.assertRaisesRegex(ValueError, 'retry requires a RETRY verdict'):
            self.lead('decide', '--kind', 'retry', *args)
        self.lead('decide', '--kind', 'close', *args)
        for step in plan['steps']:
            reason.write_text(f"The {step['id']} step needs an attended recheck of its reference energy.")
            self.lead('job', 'assess', '--step', step['id'], '--reason-file', reason)
        for job in ('s', 'b'):
            self.lead('cluster', 'submit', '--job', job)
        self.assertEqual(len(tick(self.ctrl)['advanced']), 2)
        self.ctrl.transport.advance(20)
        self.assertEqual(len(tick(self.ctrl)['advanced']), 1)
        self.lead('cluster', 'submit', '--job', 'ssp')
        self.assertEqual(len(tick(self.ctrl)['advanced']), 1)
        self.ctrl.transport.advance(20)
        tick(self.ctrl)
        self.lead('energies')
        table = read_json(self.root/'results/energy-table.json')
        self.assertTrue(all(s['status']=='unresolved' and s['barrier'] is None for s in table['steps']))
        missing, independent = table['differences']
        self.assertIsNone(missing['delta_g'])
        self.assertIsNotNone(independent['delta_g'])
        argv = self.root.parent/'reviewer.json'
        argv.write_text(json.dumps([sys.executable, '-B', '-c', "print('AGREE')", '{prompt}']))
        configure('reviewer', argv)
        packet = self.lead('review', 'packet', '--table')['packet']
        request = self.lead('review', 'run', '--packet', packet)['request']
        with wait_for_workers():
            self.assertEqual(tick(self.ctrl)['review_launches'], [request])
        tick(self.ctrl)
        self.assertTrue(status(self.ctrl, dict(registered=False))['finished'])
        self.assertNotIn('questions', self.lead('status'))
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        self.assertIn('ended normally; its check could not read the output (inconsistent_log); closed by the lead', report)
        self.assertIn(f'output.log line {line}', report)
        for step in plan['steps']:
            self.assertIn(f"The {step['id']} step needs an attended recheck", report)
        self.assertIn('AGREE', report)
        self.assertIn(f"{independent['delta_g']:.2f}", report)

    def cycling_minimum(self, *, cycle_again=False):
        plan, logs = self.pathway_inputs()
        route = logs['a'].decode().splitlines()[0]
        changed = route.replace('CalcFC', 'RecalcFC=20')
        def cycle(route, x):
            pair = (f.frame(x) + f.ENERGY + f.frame(x + 0.001)
                    + 'SCF Done: E(RHF) = -19.99975 A.U.\n')
            return (route + '\n-----\n' + f.STATE + pair * 15 + 'Number of steps exceeded\n').encode()
        logs['a.1'] = cycle(route, 1.01)
        logs['a.2'] = cycle(changed, 1.02) if cycle_again else logs['a'].replace(route.encode(), changed.encode())
        self.ctrl = replay.PlanExecutionTests.open_project(self, plan, logs, b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        # Reopen the case with the recovery rules it used before the two-restart ladder.
        pin = self.root/'plan/recovery.json'
        table = read_json(pin)
        table['revision'] = 7
        del table['recipes']['lowest_step']
        with self.ctrl.ledger.transaction() as db:
            pin.write_text(json.dumps(table), encoding='utf8')
            self.ctrl.ledger.artifact(db, pin, 'recovery-rules', archive=True)
        first = self.finish('a')
        self.assertEqual(first['verdict'], 'RETRY')
        self.assertEqual(read_json(self.root/'gates'/(first['attempt']+'.json'))['retry_code'], 'max_steps')
        reason, recipe = (self.root.parent/name for name in ('reason.txt', 'recovery.json'))
        reason.write_text('Thirty steps alternate within 0.16 kcal/mol of the low point. '
                          'The intended bonds remain and their distances span at most 0.001 angstrom.')
        recipe.write_text('{"recipe":"oscillating"}')
        decision = self.command('decide','--kind','retry','--verdict','minimum','--attempt',first['attempt'],
                                '--reason-file',reason,'--recovery-file',recipe)
        shown = self.command('job','show','--job','a')
        self.assertEqual(decision['retry_preview'], shown['retry_preview'])
        for phrase in ('lowest-energy', 'RecalcFC=20'):
            self.assertIn(phrase, shown['retry_preview']['description'])
        self.assertIn(changed, shown['input.gjf'])
        self.assertIn('C 1.01 0.0 0.0', shown['input.gjf'])
        from agentdft.transport.helper import validate_input
        needs_checkpoint = validate_input(shown['input.gjf'].encode(), 'minimum', plan['resources'])
        self.assertFalse(needs_checkpoint)
        return self.finish('a')

    def test_cycling_minimum_passes_after_one_retry(self):
        self.assertEqual(self.cycling_minimum()['verdict'], 'PASS')

    def test_cycling_minimum_refuses_a_second_use_at_a_different_geometry(self):
        second = self.cycling_minimum(cycle_again=True)
        self.assertEqual(second['verdict'], 'RETRY')
        with self.assertRaisesRegex(ValueError, 'oscillating has already been used'):
            self.ctrl.decide(second['attempt'], 'minimum', 'retry', 'The cycle persists.', dict(recipe='oscillating'))
        with self.ctrl.ledger.reading() as db:
            self.assertIsNone(self.ctrl._lead(db, second['attempt'], 'minimum'))

    def test_planned_extras_with_no_qualified_structure(self):
        plan,logs = self.pathway_inputs()
        plan['outputs'].update(si=True,structure_images=True,plain_decisions=True)
        self.ctrl = replay.PlanExecutionTests.open_project(self,plan,logs,b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        with patch.object(self.ctrl.transport,'submit',return_value=dict(state='PENDING',scheduler_id='pending-example')):
            self.ctrl.submit('a')
        self.command('report')
        results = self.root/'results'
        self.assertIn('0 planned calculations ran',(results/'decisions.md').read_text(encoding='utf8'))
        for name in ('si/supporting-information.md','structures/index.md','decisions.md'):
            text = (results/name).read_text(encoding='utf8')
            self.assertIn('No structures qualified.',text)
            self.assertIn('## Not reported',text)
            self.assertIn('Reactant chair — no qualified energy yet.',text)
            self.assertIn('primary — barrier unresolved. No qualified energy yet for:',text)
        self.assertEqual((results/'si/coordinates.xyz').read_bytes(),b'')
        self.assertEqual(len((results/'si/energies.csv').read_text().splitlines()),1)
        self.assertFalse(list((results/'structures').glob('*.svg')))
        if importlib.util.find_spec('matplotlib'):
            (results/'si/supporting-information.md').unlink()
            self.command('diagram')
            self.assertTrue((results/'si/supporting-information.md').is_file())

    def test_si_refuses_a_changed_value_before_publication(self):
        self.open_pathway()
        for job in ('a','asp'):
            self.assertEqual(self.finish(job)['verdict'],'PASS')
        self.command('report','--si')
        results = self.root/'results'
        original = {p:p.read_bytes() for p in results.rglob('*') if p.is_file()}
        table = read_json(results/'energy-table.json')
        table['states'][0]['h'] += .001
        with patch('agentdft.report.pathway.project_table',return_value=table):
            with self.assertRaisesRegex(ValueError,'disagree'):
                cli.dispatch(cli.parser().parse_args(['report','--si','--project',str(self.root)]))
        self.assertEqual(original,{p:p.read_bytes() for p in original})

    def test_verbatim_reason_with_site_information_stops_publication(self):
        self.open_pathway()
        note = self.root.parent/'assessment.txt'
        note.write_text('Restore access on '+self.ctrl.site['host']+'.',encoding='utf8')
        self.command('job','assess','--step','primary','--reason-file',note)
        for mode in ('','1'):
            with patch.dict(os.environ,AGENTDFT_UNATTENDED=mode), self.assertRaisesRegex(ValueError,'site information'):
                cli.dispatch(cli.parser().parse_args(['report','--plain-decisions','--project',str(self.root)]))
            self.assertFalse((self.root/'results/decisions.md').exists())

    def test_made_up_imaginary_retries_and_irc_end_provenance(self):
        plan, logs = self.pathway_inputs()
        jobs = plan['jobs']
        for key,direction,x in [('left','Forward',1.4),('right','Reverse',0.6)]:
            jobs[key] = dict(kind='irc', species='s1', parent='s', step='primary', roles=jobs['s']['roles'],
                             input=dict(type='checkpoint', direction=direction))
            logs[key] = (f.frame() + f.ENERGY + f.frame(x) + 'SCF Done: E(RHF) = -20.01 A.U.\n'
                         + 'This type of calculation cannot be archived.\n' + f.NORMAL).encode()
        jobs['b'].update(parent='left', input=dict(type='irc_end',side='product'))
        for job,attempt,values in [('a',1,b'-80 -20 30'),('a',2,b'-50 20 30'),('b',1,b'-120 20 30')]:
            logs[f'{job}.{attempt}'] = logs[job].replace(b'Frequencies -- 120 20 30', b'Frequencies -- '+values)
        route = logs['a'].splitlines()[0]
        logs['a.3'] = logs['a'].replace(route, route+b' CPHF(Grid=UltraFine)', 1)
        opt, freq = logs['b.1'].split(f.NORMAL.encode(), 1)  # the saddle point at the path's end also misses the recheck
        logs['b.1'] = opt + f.NORMAL.encode() + freq.replace(b'0.000060 YES', b'0.000060 NO')
        self.ctrl = replay.PlanExecutionTests.open_project(self, plan, logs, b'3\nmade-up\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        reason, recipe = (self.root.parent/name for name in ('reason.txt','recovery.json'))
        recipe.write_text('{"recipe": "follow_imaginary"}')
        def decide(command, attempt, note):
            reason.write_text(note)
            return command('decide','--attempt',attempt,'--verdict','minimum','--kind','retry',
                           '--reason-file',reason,'--recovery-file',recipe)
        for note in ('Follow 80i and 20i in the independent reactant.', 'Follow 50i in the independent reactant.'):
            held = self.finish('a')
            self.assertEqual(held['verdict'], 'HOLD')
            decision = decide(self.command, held['attempt'], note)
            self.assertEqual(decision['retry_preview'],self.ctrl.show_job('a')['retry_preview'])
        for job in ('a','asp','s','ssp'):
            self.assertEqual(self.finish(job)['verdict'], 'PASS')
        self.assertIn('qualification', self.finish('left'))
        right = self.finish('right')
        self.assertEqual(right['verdict'], 'PASS')
        held = self.finish('b')['attempt']
        def check(attempt):
            return read_json(self.root/'gates'/(attempt+'.json'))
        first = check(held)
        self.assertEqual((first['disposition'],sorted(first['reasons'])), ('HOLD',['freq_recheck','imaginary_frequency']))
        self.assertEqual(first['measurements']['geometry_source']['attempt'], right['attempt'])
        decide(self.lead, held, 'Follow 120i at the product end of the reaction path.')
        self.assertTrue(self.lead('cluster','submit','--job','b')['request'])
        self.assertEqual(self.lead('status')['attempts']['b']['count'], 1)
        advanced = self.command('watch','tick')['advanced']
        retry, = [r['attempt'] for r in advanced]
        run = self.root/'runs'
        original = (run/held/'input.gjf').read_bytes()
        deck = (run/retry/'input.gjf').read_bytes()
        self.assertIn(b'C 0.6 0.0 0.0', original)
        self.assertEqual(deck.split(b'\n0 1\n')[0], original.split(b'\n0 1\n')[0])
        self.assertTrue(deck.endswith(b'\n0 1\nC 0.0000000000 0.0000000000 0.0000000000\n'
                                      b'C 1.2500000000 0.0000000000 0.0000000000\n'
                                      b'C 0.0000000000 0.7500000000 0.0000000000\n\n'))
        self.assertNotIn(b'%oldchk', deck.lower())
        self.ctrl.transport.advance(18)
        self.assertEqual(self.ctrl.poll(retry)['verdict'], 'PASS')
        m = check(retry)['measurements']
        self.assertEqual(m['geometry_source'], dict(attempt=held,job='b',recipe='follow_imaginary'))
        self.assertEqual(m['parent_attempt'], right['attempt'])
        self.assertEqual(self.finish('bsp')['verdict'], 'PASS')
        self.command('energies')
        table = read_json(self.root/'results/energy-table.json')
        self.assertEqual({s['id']:s['followed_imaginary_cm1'] for s in table['states'] if 'followed_imaginary_cm1' in s},
                         dict(a=[[-80,-20]],b=[[-120]]))
        label = 'frequencies computed with the second-derivative grid raised to UltraFine'
        self.assertEqual(table['states'][0]['recovery_grid'],label)
        self.assertEqual(check(table['states'][0]['evidence']['frequency']['attempt'])['measurements']['recovery_grid'],label)
        self.assertIn(label,(self.root/'results/state-energies.csv').read_text())
        self.assertEqual(table['steps'][0]['status'], 'verified')
        self.command('report','--si')
        si = (self.root/'results/si/supporting-information.md').read_text(encoding='utf8')
        self.assertIn('For Product minimum, the optimization from the end of the reaction path first converged to a saddle point for another motion;',si)
        self.assertIn(label,si)
        packet = Path(self.command('review','packet','--table')['packet'])
        standalone = f'Reactant chair — {label} after the soft imaginary mode survived a displacement.'
        endpoint = ('The product end of the reaction path first optimised to a saddle point for another motion (120.0i cm⁻¹). '
                    'The minimum reported as Product minimum was reached by moving the atoms along that mode and optimising again.')
        for file in (self.root/'results/report.md', packet/'REVIEW.md'):
            lines = file.read_text(encoding='utf8').splitlines()
            self.assertEqual(lines.count(endpoint), 1)
            self.assertEqual(lines.count(standalone), 1)
            self.assertTrue(lines[lines.index(endpoint)-1].startswith('- primary '))
            if file.name == 'REVIEW.md':
                self.assertLess(lines.index('## Step energy references'), lines.index(endpoint))
                self.assertLess(lines.index('## Step energy references'), lines.index(standalone))

    def test_crossing_the_gate_boundary_keeps_the_grid_ladder_and_attempt_limit(self):
        plan, logs = self.pathway_inputs()
        plan['jobs']['a']['resource_ceiling'] = dict(plan['resources'],limit_minutes=15)
        logs['a.1'] = logs['a'].replace(b'Frequencies -- 120',b'Frequencies -- -50.7')
        logs['a.2'] = logs['a'].replace(b'Frequencies -- 120',b'Frequencies -- -49.9')
        route = logs['a'].splitlines()[0]
        logs['a.3'] = logs['a.2'].replace(route,route+b' CPHF(Grid=UltraFine)',1)
        self.ctrl = replay.PlanExecutionTests.open_project(self,plan,logs,b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        first = self.finish('a')
        self.assertEqual(first['verdict'],'HOLD')
        self.ctrl.decide(first['attempt'],'minimum','retry','Displace the atoms.',dict(recipe='follow_imaginary'))
        second = self.finish('a')
        self.assertEqual(second['verdict'],'RETRY')
        note = self.ctrl.decide(second['attempt'],'minimum','retry','The displacement returned to the minimum.',
                                dict(resources=dict(limit_minutes=15)))
        self.assertEqual(note['retry_preview']['kind'],'frequency_grid')
        third = self.finish('a')
        self.assertEqual(third['verdict'],'RETRY')
        with self.assertRaisesRegex(ValueError,'attempt limit'):
            self.ctrl.decide(third['attempt'],'minimum','retry','Try a finer integration grid.')
        with self.ctrl.ledger.reading() as db:
            self.assertIsNone(self.ctrl._lead(db,third['attempt'],'minimum'))

    def test_old_table_repeat_refused_before_recording(self):
        plan, logs = self.pathway_inputs()
        logs['a'] = logs['a'].replace(b'Frequencies -- 120',b'Frequencies -- -50.7')
        self.ctrl = replay.PlanExecutionTests.open_project(self,plan,logs,b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        pin = self.root/'plan/recovery.json'
        table = read_json(pin)
        table.update(revision=5)
        table.pop('imaginary_ladder')
        table['recipes']['follow_imaginary']['max_uses'] = 2
        with self.ctrl.ledger.transaction() as db:
            pin.write_text(json.dumps(table),encoding='utf8')
            self.ctrl.ledger.artifact(db,pin,'recovery-rules',archive=True)
        first = self.finish('a')['attempt']
        self.ctrl.decide(first,'minimum','retry','Follow the mode.',dict(recipe='follow_imaginary'))
        second = self.finish('a')['attempt']
        with self.assertRaisesRegex(ValueError,'repeats attempt 2 .*would fail the same way'):
            self.ctrl.decide(second,'minimum','retry','Follow the mode again.',dict(recipe='follow_imaginary'))
        with self.ctrl.ledger.reading() as db:
            self.assertIsNone(self.ctrl._lead(db,second,'minimum'))
        self.ctrl.decide(second,'minimum','close','Both displacements give the same input.')

    def test_unresolved_step_difference_status_in_csv_report_and_review(self):
        import csv
        from agentdft.energy.pathway import UNRESOLVED_DIFFERENCES
        plan, logs = self.pathway_inputs()
        # The CSV has no step column. Associate the rows by their energy states.
        (self.root.parent/'changes.csv').write_text('name,from,to\nbarrier_guess,a,s\nreaction_change,a,b\n')
        self.ctrl = replay.PlanExecutionTests.open_project(self,plan,logs,b'3\nmodel\nC 0 0 0\nC 1 0 0\nC 0 1 0\n')
        for key in ('a','asp','b','bsp'):
            self.assertEqual(self.finish(key)['verdict'],'PASS')
        self.command('report')
        packet = Path(self.command('review','packet','--table')['packet'])
        file = self.root/'results/differences.csv'
        self.assertEqual(file.read_bytes(),(packet/'results/differences.csv').read_bytes())
        with file.open(newline='',encoding='utf8') as stream:
            barrier,reaction = list(csv.DictReader(stream))
        self.assertEqual((barrier['status'],barrier['delta_g']),('unresolved',''))
        self.assertEqual((reaction['status'],reaction['delta_g']),('unresolved','-12.55'))
        for path in (self.root/'results/report.md',packet/'REVIEW.md'):
            self.assertIn(UNRESOLVED_DIFFERENCES,path.read_text(encoding='utf8'))

    def test_connected_reference_variants_match_both_sides_of_one_step(self):
        from agentdft.energy.pathway import _difference_status
        def step(key, reactant, product, ts, status):
            return dict(id=key, reactant=reactant, product=product, planned_ts=ts, status=status,
                        energy_reference={side:{'irc_end':None} for side in ('reactant','product')})
        steps = [step('first','a|b + c','p','s','verified'),
                 step('closed','a + c','p','t','unresolved'),
                 step('other','x','q','u','verified'),
                 step('partial','a + c','q','v','unresolved')]
        def status(left, right):
            row = {'from':left, 'to':right, 'states_used':[[left],[right]]}
            _difference_status([row], steps, {}, {})
            return row['status'], row.get('unresolved_steps', [])
        self.assertEqual(status('p','c + a'), ('verified', []))
        self.assertEqual(status('c + a','q'), ('unresolved', ['partial']))
        self.assertEqual(status('t','p'), ('unresolved', ['closed']))
        # Even a verified connection cannot clear an unresolved saddle reference.
        steps.append(step('another','t','p','w','verified'))
        self.assertEqual(status('t','p'), ('unresolved', ['closed']))

    def test_symmetry_fallback_identifies_its_source(self):
        from agentdft.codes.gaussian16.parser import parse
        frame = parse(f.GeneralGates().optimization())[-1]
        def compute():
            return state_energy(frame,frame,300,1,read_json(DATA/'references/energy.json'),expected_symmetry=2)
        with patch.dict(sys.modules,{'agentdft.conformers.symmetry':None}):
            absent = compute()
        frame['geometry'] = [['H',0,0,0]] * 101
        large = compute()
        for result in (absent,large):
            self.assertIn('plan',result['notes'][0])
            self.assertEqual(result['warnings'][0]['expected'],2)

    def test_alternative_names_origins_and_missing_members(self):
        zero = 'a|c + c'
        self.open_pathway(zero, summed=True)
        def report():
            self.command('report')
            table = read_json(self.root/'results/energy-table.json')
            return ({s['id']:s for s in table['states']}, table['steps'][0],
                    (self.root/'results/report.md').read_text(encoding='utf8'))
        for job in ('a', 'asp', 's', 'ssp'):
            self.assertEqual(self.finish(job)['verdict'], 'PASS')
        states, step, text = report()
        pending = 'lowest of Reactant chair / Other chair + Other chair'
        self.assertEqual((states[zero]['name'], states[zero]['origin']), (pending, 'plan'))
        self.assertEqual(step['missing_states'], ['c', 'b'])
        self.assertIn('barrier unresolved. No qualified energy yet for: Other chair, Product minimum.', text)
        self.assertIn('Reference zero ' + pending + '.', text)
        self.assertIn('lowest harmonic free energy among N qualified alternatives', text)
        self.assertIn('until all N are qualified', text)
        for job in ('b', 'bsp'):
            self.assertEqual(self.finish(job)['verdict'], 'PASS')
        states, step, text = report()
        chosen = 'Other chair (lowest of 2) + Other chair'
        product = 'Other chair (lowest of 2) + Reactant chair'
        saddle = 'Chair saddle + Reactant chair'
        self.assertEqual(step['missing_states'], [])
        self.assertEqual((states[zero]['name'], states[zero]['origin']), (chosen, 'literature'))
        self.assertEqual((states[step['product']]['name'], states[step['product']]['origin']), (product, 'agent-proposed'))
        self.assertEqual(states[step['ts']]['origin'], 'user-described')
        for label in (f'| {chosen} | literature | verified |', f'primary ({chosen} → {product})',
                      f'Highest forward span — {chosen} → {saddle}', f'({saddle} over {chosen})',
                      f'Reference zero {chosen}.', '| pair | Product minimum (lowest of 2) + Chair saddle |'):
            self.assertIn(label, text)
        if importlib.util.find_spec('matplotlib') is not None:
            with patch.dict(os.environ, MPLCONFIGDIR=str(self.root.parent/'fonts')):
                self.command('diagram')
            labels = [n.text for n in ElementTree.parse(self.root/'results/energy-diagram.svg').iter('{http://www.w3.org/2000/svg}text')]
            self.assertNotIn('|', ' '.join(labels))
            self.assertIn('Free-energy profile relative to ' + chosen, ' '.join(labels))

    def test_qualified_three_state_pathway_and_unresolved_branch(self):
        plan = self.open_pathway()
        folder = self.root.parent
        self.command('energies')
        pending = read_json(self.root/'results/energy-table.json')
        self.assertTrue(all(s['status'] == 'unresolved' and s['g'] is None for s in pending['states']))
        self.assertIsNone(pending['differences'][0]['delta_g'])
        for key in plan['jobs']:
            verdict = self.finish(key)
            self.assertEqual(verdict.get('verdict'), 'PASS', verdict)
        self.command('energies')
        table = read_json(self.root/'results/energy-table.json')
        self.assertEqual([s['status'] for s in table['states']], ['verified']*3)
        self.assertEqual(table['states'][1]['warnings'][0]['code'], 'symmetry_number_differs')
        self.assertAlmostEqual(table['steps'][0]['barrier'], 0.02*627.509474, places=5)
        self.assertEqual(table['paths'][0]['highest_span']['minimum'], 'a')
        self.assertIsNone(table['paths'][1]['highest_span'])
        self.assertAlmostEqual(table['differences'][0]['delta_g'], -0.02*627.509474, places=5)
        reason = folder/'reason.txt'
        reason.write_text('The alternate saddle remains under review.')
        self.command('job','assess','--step','alternate','--reason-file',str(reason))
        self.command('review-table', '--answer', 'agree', '--reason-file', str(reason))
        notes = ['Use the lower reactant as the reference.', 'Both references appear in the table.']
        for note in notes:
            reason.write_text(note)
            self.command('job','assess','--step','primary','--reason-file',str(reason))
        for step, content in [('unknown', 'A note'), ('primary', '  ')]:
            reason.write_text(content)
            with self.assertRaisesRegex(ValueError, 'planned step and written assessment'):
                cli.dispatch(cli.parser().parse_args(['job','assess','--project',str(self.root),'--step',step,
                                                      '--reason-file',str(reason)]))
        self.command('report')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        for word in ('agent-proposed','Lead assessment','Core-hours','symmetry_number_differs',
                     'energy table reviewed by a fresh reviewer: AGREE'):
            self.assertIn(word,report)
        primary = report.split('- primary (', 1)[1].split('- alternate (', 1)[0]
        self.assertEqual(primary.count('  Lead note\n'), 2)
        self.assertLess(primary.index('  > ' + notes[0]), primary.index('  > ' + notes[1]))
        with patch.dict(os.environ, MPLCONFIGDIR=str(folder/'fonts')):
            self.command('diagram')
        svg = ' '.join(ElementTree.parse(self.root/'results/energy-diagram.svg').getroot().itertext())
        for label in ('agent-proposed','barrier unresolved','no transition state sought','300 K','1 atm','[0.0]',
                      'Energy table reviewed by a fresh reviewer: AGREE'):
            self.assertIn(label, svg)
        self.assertTrue((self.root/'results/energy-diagram.png').read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))

    def test_reviews_follow_energy_evidence_and_preserve_checkpoint_text(self):
        self.open_pathway(checkpoints=('asp','ssp'))
        reason = self.root.parent/'review.txt'
        def report():
            self.command('report')
            return (self.root/'results/report.md').read_text(encoding='utf8')
        def review(answer):
            return self.command('review-table','--answer',answer,'--reason-file',str(reason))
        def diagram_text():
            output = self.root/'results/energy-diagram.svg'
            with patch.dict(os.environ, MPLCONFIGDIR=str(self.root.parent/'fonts')):
                self.command('diagram','--output',str(output))
            return ' '.join(ElementTree.parse(output).getroot().itertext())
        self.assertIn('Review status — awaiting independent review.', report())
        reason.write_text('\n  ')
        with self.assertRaisesRegex(ValueError, 'written reason'):
            cli.dispatch(cli.parser().parse_args(['review-table','--project',str(self.root),'--answer','agree',
                                                  '--reason-file',str(reason)]))
        reason.write_text('The pending rows are blank.\n\nTheir reference is explicit.')
        first = review('agree')
        checkpoint = 'AGREE\nThe frequencies were checked.\n\nBoth structures qualify.'
        for job in ('a','s'):
            self.assertEqual(self.finish(job)['verdict'], 'PASS')
            self.ctrl.review_checkpoint(job+'sp', checkpoint)
        text = report()
        self.assertEqual(review_digest(read_json(self.root/'results/energy-table.json')), first['table_sha256'])
        with self.ctrl.ledger.transaction() as db:
            decision = db.execute('SELECT * FROM decisions WHERE id=?', (first['decision'],)).fetchone()
            self.assertEqual(json.loads(decision['evidence']), [first['table_sha256'], 'answer supplied by the lead'])
            self.assertIn('AGREE, answer supplied by the lead (' + decision['recorded_at'] + ' UTC)', text)
        entries = text.split('## Reviewer checkpoints')[1].split('## Lead decision history')[0]
        self.assertIn('energy table — AGREE', entries)
        self.assertLess(entries.index('energy table'), entries.index('asp'))
        self.assertLess(entries.index('ssp'), entries.index('  > The frequencies'))
        self.assertEqual(entries.count('  > Both structures qualify.'), 1)
        self.assertIn('  > The pending rows are blank.\n  >\n  > Their reference is explicit.', entries)
        self.assertEqual(self.finish('asp')['verdict'], 'PASS')
        self.assertIn('the energy table changed after its review', report())
        self.assertIn('The energy table changed after its review', diagram_text())
        previous = None
        for answer in ('disagree','cannot-tell'):
            record = review(answer)
            self.assertNotEqual(record['table_sha256'], first['table_sha256'])
            with self.ctrl.ledger.transaction() as db:
                row = db.execute('SELECT supersedes FROM decisions WHERE id=?', (record['decision'],)).fetchone()
                self.assertEqual(row[0], previous)
            previous = record['decision']
            expected = 'energy table reviewed by a fresh reviewer: ' + answer.upper().replace('-', ' ')
            self.assertIn(expected, report().split('## States')[0])
            self.assertIn('Energy table reviewed by a fresh reviewer: ' + answer.upper().replace('-', ' '), diagram_text())

    def test_partial_report_preserves_energies_evidence_and_lead_paragraphs(self):
        plan = self.open_pathway('missing')
        for job in plan['jobs']:
            if job != 'search':
                self.assertEqual(self.finish(job)['verdict'], 'PASS')
        held = self.finish('search', ['job_fails'])
        self.assertEqual(held['verdict'], 'HOLD')
        reason = 'The search stopped early. The last Hessian had two negative modes.\n\nThe geometry drifted.\n\nClose this attempt.'
        assessment = 'The alternate path remains unresolved.\n\nOnly one geometry was tried.\n\nA new conformer may help.'
        self.ctrl.decide(held['attempt'], 'transition_state', 'close', reason)
        note = self.root.parent/'assessment.txt'
        note.write_text(assessment)
        self.command('job','assess','--step','alternate','--reason-file',str(note))
        self.command('report')
        table = read_json(self.root/'results/energy-table.json')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        opening, rest = report.split('## States')
        self.assertIn(plan['question']+'\n\nThe calculations verified 3 of 4 states.', opening)
        self.assertIn('Step primary is resolved. Steps alternate and association are unresolved. '
                      'No barrier is given for an unresolved step.\n\nReview status — '+table['review'], opening)
        for state in table['states'][:3]:
            absolute = ' | '.join(f'{state[k]:.9f}' for k in ('e','h','g','gq'))
            self.assertIn(f"| {state['name']} | {state['origin']} | verified | {absolute} |  |  |  |  |", rest)
            self.assertIn(f"\n- {state['name']}: 1\n", rest)
        self.assertIn('relative columns are blank because the reference zero (Reference conformer) is unresolved.', rest)
        self.assertIn('| reaction | Reactant chair | Product minimum |', rest)
        self.assertIn('| pair | Product minimum (lowest of 2) + Chair saddle | Product minimum + Chair saddle |', rest)
        self.assertIn('[search, transition state]', rest)
        self.assertIn(f"**HOLD** — `{held['attempt']}`", rest)
        self.assertIn('Wrong number of Negative eigenvalues: Desired= 1 Actual= 2', rest)
        body, history = rest.split('## Lead decision history')
        for decision, full in zip(table['lead_decisions'], [reason, assessment], strict=True):
            self.assertIn('  > ' + full.replace('\n\n', '\n  >\n  > '), body)
            self.assertEqual(report.count(full.split('\n\n')[-1]), 1)
            anchor = 'decision-' + decision['id']
            self.assertIn(f'id="{anchor}"', body)
            self.assertIn(f"{decision['recorded_at']} UTC — lead, {decision['decision']}", history)
            self.assertIn(full.split('.')[0]+f'. [Full reason](#{anchor})', history)

    def test_balance_and_missing_states(self):
        states = {'a':dict(charge=0,atoms=['H'],g=None), 'b':dict(charge=1,atoms=['H'],g=None)}
        with self.assertRaisesRegex(ValueError,'unbalanced'):
            difference(states,dict(name='charge',**{'from':'a','to':'b'}))
        with self.assertRaisesRegex(ValueError,'unbalanced'):
            effective_barrier(states,dict(name='ensemble',ts_set=['a'],reactant_set=['b']),300)
        states['b'].update(charge=0,atoms=['C'])
        with self.assertRaisesRegex(ValueError,'unbalanced'):
            difference(states,dict(name='atoms',**{'from':'a','to':'b'}))
        self.assertIsNone(difference(states,{'name':'missing','from':'a','to':'c'})['delta_g'])

    def test_irc_references_follow_the_span_and_qualify_independently(self):
        from agentdft.codes.gaussian16.parser import H2K
        def level(k, g):
            return dict(name=k, small_job=k, atoms=['H'], charge=0, e=g,h=g,g=g,gq=g)
        states = {k:level(k,g) for k,g in [('a',0.01),('low',0),('b',0.02),('c',0.03),('t',0.04),('u',0.06)]}
        states['a|low'] = level('lowest',0)
        steps = [dict(id='one',reactant='a|low',product='b',ts='t',paths=['route']),
                 dict(id='two',reactant='b',product='c',ts='u',paths=['route'])]
        ends = {'a':('t','one','reactant'),'b':('t','one','product'),'c':('u','two','product')}
        rows, paths = pathways(states,steps,[],ends)
        first = rows[0]['energy_reference']
        self.assertEqual(first['product']['irc_end'],first['product']['chosen'])
        self.assertEqual(first['product']['gap_kcal'],0.0)
        self.assertIsNone(rows[1]['energy_reference']['reactant']['irc_end'])
        span = paths[0]['highest_span']
        self.assertEqual((span['minimum'],span['ts']),('a|low','u'))
        ref = span['energy_reference']
        self.assertEqual((ref['reactant'],ref['product']), (first['reactant'],rows[1]['energy_reference']['product']))
        self.assertAlmostEqual(ref['irc_barrier_kcal'],0.05*H2K)
        self.assertAlmostEqual(ref['irc_reaction_kcal'],0.02*H2K)
        states['low']['g'] = states['a|low']['g'] = None
        rows, paths = pathways(states,steps,[],ends)
        first = rows[0]['energy_reference']
        self.assertIsNone(paths[0]['highest_span'])
        self.assertIsNone(first['reactant']['chosen'])
        self.assertIsNone(first['reactant']['gap_kcal'])
        self.assertIsNone(first['reaction_kcal'])
        self.assertAlmostEqual(first['irc_barrier_kcal'],0.03*H2K)
        self.assertAlmostEqual(first['irc_reaction_kcal'],0.01*H2K)
        states['a']['g'] = None
        rows, _ = pathways(states,steps,[],ends)
        first = rows[0]['energy_reference']
        self.assertIsNone(first['reactant']['irc_end'])
        self.assertIsNone(first['irc_barrier_kcal'])
        self.assertIsNone(first['irc_reaction_kcal'])

    def test_report_groups_handoffs_without_changing_the_decisions(self):
        self.open_pathway()
        with self.ctrl.ledger.transaction() as db:
            # A single delivery can be acknowledged across a one-second timestamp boundary.
            db.executemany("INSERT INTO events(id,state,acknowledged,token) VALUES(?,'done',1,'batch')",
                           [(i,) for i in (5, 8, 9, 10)])
            for event, second, text, job in [(5,'00.100','Checked the jobs.','a'), (7,'00.200','Separate note.','s'),
                                             (8,'00.300','Checked the jobs.','asp'), (9,'00.400','Checked the jobs.','b'),
                                             (10,'01.000','Checked the jobs.','bsp'), (12,'01.000','Checked the jobs.','s')]:
                key = self.ctrl.ledger.decision(db,'lead','Accept event handoff',[event,job],'acknowledge',
                                                text,job,'resume from this handoff')
                db.execute('UPDATE decisions SET recorded_at=? WHERE id=?',('2026-01-01 00:00:'+second,key))
        self.command('report')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        self.assertEqual(report.count('Accept event handoff'),3)
        self.assertEqual(report.count('Checked the jobs.'),2)
        self.assertEqual(report.count('Separate note.'),1)
        self.assertIn('(events 5, 8, 9, 10) — a, asp, b, bsp.',report)
        for events in ('7','12'):
            self.assertIn(f'events {events}',report)
        decisions = read_json(self.root/'results/energy-table.json')['lead_decisions']
        self.assertEqual([json.loads(d['evidence'])[0] for d in decisions],[5,7,8,9,10,12])
        with self.ctrl.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE question='Accept event handoff'").fetchone()[0],6)

    def test_sums_alternatives_and_largest_preceding_rise(self):
        from agentdft.codes.gaussian16.parser import H2K
        def level(g, atoms):
            return dict(e=g,h=g,g=g,gq=g,atoms=atoms,charge=0)
        states = {k:level(g,['H','H']) for k,g in [('a',0),('b',0.02),('c',-0.01),('t',0.03),('u',0.04)]}
        states.update(x=level(-0.6,['H']), y=level(0.5,['H']))
        row = difference(states, {'name':'sum','from':'x + y','to':'a|b'})
        self.assertEqual(row['states_used'], [['x','y'],['a']])
        self.assertAlmostEqual(row['delta_g'],0.1*H2K)
        states['b']['g'] = None
        self.assertIsNone(difference(states, {'name':'pending','from':'x + y','to':'a|b'})['delta_g'])
        states['b']['g'] = 0.02
        steps = [dict(id='one',reactant='a',product='b',ts='t',paths=['route']),
                 dict(id='two',reactant='b',product='c',ts='u',paths=['route'])]
        _, ordered = pathways(states,steps,[])
        span = ordered[0]['highest_span']
        self.assertEqual((span['minimum'],span['ts']),('a','u'))
        self.assertAlmostEqual(span['kcal'],0.04*H2K)

    def test_standard_state_and_printed_symmetry(self):
        from agentdft.codes.gaussian16.parser import H2K, parse
        from agentdft.energy.pathway import R_KCAL, R_L_ATM
        import math
        frame = parse(f.GeneralGates().optimization(last_x=1.0))[-1]
        def energy(**args):
            return state_energy(frame,frame,300,1,read_json(DATA/'references/energy.json'),**args)
        base = energy()
        alternative = energy(concentration=1,expected_symmetry=2)
        warn, = alternative['warnings']
        self.assertEqual((warn['printed'],warn['expected']), (1,2))
        self.assertAlmostEqual(warn['rt_log_ratio_kcal'],R_KCAL*300*math.log(2))
        self.assertAlmostEqual((alternative['g']-base['g'])*H2K,R_KCAL*300*math.log(R_L_ATM*300))
        self.assertEqual(energy(expected_symmetry=2)['g'],base['g'])


class PacketReviews(PathwayCase):
    def setUp(self):
        super().setUp()
        self.open_pathway(checkpoints=['asp', 'ssp'])

    def packet(self, *args):
        result = self.command('review', 'packet', *args)
        folder = Path(result['packet'])
        self.assertEqual(digest((folder/'manifest.json').read_bytes()), result['sha256'])
        manifest = read_json(folder/'manifest.json')
        files = {p.relative_to(folder).as_posix():p for p in folder.rglob('*') if p.is_file()}
        self.assertEqual(set(files), {r['path'] for r in manifest['files']} | {'manifest.json'})
        self.assertFalse(any(p.stat().st_mode & stat.S_IWRITE for p in files.values()))
        for entry in manifest['files']:
            data = files[entry['path']].read_bytes()
            self.assertEqual((len(data), digest(data)), (entry['size'], entry['sha256']))
        self.assertEqual((folder/'reviewer.md').read_bytes(), (DATA/'agents/reviewer.md').read_bytes())
        return folder

    def test_plan_run_record_and_tampering(self):
        plan = self.packet('--plan')
        self.assertEqual(plan.name, 'plan-1')
        self.assertTrue((plan/'plan/inputs/ethylene.xyz').is_file())
        self.assertEqual({p.name for p in plan.iterdir()}, {'plan','REVIEW.md','reviewer.md','manifest.json'})
        self.assertIn('the plan before approval', (plan/'REVIEW.md').read_text(encoding='utf-8'))
        script = self.root.parent/'reviewer.py'
        script.write_text("import pathlib,sys\np=pathlib.Path.cwd()\n"
                          "assert str(p) in sys.argv[1] and (p/'manifest.json').exists() and not sys.stdin.read()\n"
                          "print('stderr evidence', file=sys.stderr)\nprint('**AGREE**.\\nFull finding.')\n")
        config = self.root.parent/'argv.json'
        config.write_text(json.dumps([sys._base_executable, '-B', str(script), '{prompt}']))
        result = self.command('review','run','--packet',plan,'--agent-argv',config)
        answer = Path(result['answer_file']).read_bytes().decode('utf-8')
        self.assertEqual(answer.splitlines(), ['**AGREE**.', 'Full finding.'])
        self.assertIn('stderr evidence', (self.root/'reviews/plan-1.stderr.log').read_text())
        source = f'reviewer program started by dft review run ({Path(sys._base_executable).name})'
        self.assertIn('plan — AGREE, ' + source, (self.root/self.command('report')['report']).read_text(encoding='utf-8'))
        with self.ctrl.ledger.transaction() as db:
            row = db.execute("SELECT * FROM decisions WHERE question='Plan'").fetchone()
            self.assertEqual((row['reason'], row['decision']), (answer, 'agree'))
            self.assertEqual(json.loads(row['evidence']), [digest((plan/'plan/plan.json').read_bytes()),
                             'reviews/packets/plan-1/manifest.json', digest((plan/'manifest.json').read_bytes()),
                             source + f', reviewer given on the command line (argv SHA-256 {digest(config.read_bytes())})'])
        for code, message in [('raise SystemExit(4)', 'non-zero'), ("print('maybe')", 'unreadable'),
                              ('import time; time.sleep(10)', 'timeout')]:
            script.write_text(code)
            with self.assertRaisesRegex(ValueError, message):
                invoke_reviewer(self.ctrl, plan, config, 1)
        other = self.packet('--plan')
        self.assertEqual(other.name, 'plan-2')
        (other/'extra').touch()
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            record(self.ctrl, other, 'AGREE')
        (other/'extra').unlink()
        copied = other/'plan/plan.json'
        copied.chmod(0o600)
        copied.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            record(self.ctrl, other, 'AGREE')
        copied.unlink()
        with self.assertRaisesRegex(ValueError, 'missing'):
            record(self.ctrl, other, 'AGREE')
        with self.ctrl.ledger.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE actor='reviewer'").fetchone()[0], 1)

    def test_job_reviews_latest_and_legacy(self):
        with self.assertRaisesRegex(ValueError, 'qualified parent'):
            build_packet(self.ctrl, 'job', ['asp'])
        with self.assertRaisesRegex(ValueError, 'planned reviewer'):
            build_packet(self.ctrl, 'job', ['a'])
        for job in ('a','s'):
            self.finish(job)
        folder = self.packet('--job','asp','--job','ssp')
        self.assertEqual(sorted(p.name for p in (folder/'jobs').iterdir()), ['a','s'])
        answer = self.root.parent/'external.md'
        answer.write_text('\n> **CANNOT TELL**: evidence needed.\n')
        self.command('review','record','--packet',folder,'--answer-file',answer)
        for word in ('proceed','disagree','agree','cannot-tell'):
            if word == 'proceed':
                with self.ctrl.ledger.transaction() as db:
                    legacy = self.ctrl.ledger.decision(db, 'reviewer', 'Job checkpoint', [], word, 'Legacy review', 'asp', 'qualified')
                    db.execute("UPDATE decisions SET evidence='[]' WHERE id=?", (legacy,))
            else:
                self.ctrl.review_checkpoint('asp', word.upper().replace('-', ' '))
            ready = self.command('next')['ready']
            self.assertEqual('asp' in ready, word in ('proceed','agree'))
            self.assertNotIn('ssp', ready)
        with self.assertRaisesRegex(ValueError, 'unreadable'):
            self.ctrl.review_checkpoint('ssp', 'The parent passed')
        report = (self.root/self.command('report')['report']).read_text(encoding='utf-8')
        self.assertIn('asp — PROCEED (', report)
        self.assertIn('ssp — CANNOT TELL, answer supplied by the lead', report)
        with self.ctrl.ledger.transaction() as db:
            rows = db.execute("SELECT scope,evidence,reason FROM decisions WHERE decision='cannot-tell' ORDER BY rowid LIMIT 2").fetchall()
            self.assertEqual([r['scope'] for r in rows], ['asp','ssp'])
            self.assertTrue(all(r['reason'] == answer.read_bytes().decode() and digest((folder/'manifest.json').read_bytes())
                                in json.loads(r['evidence']) for r in rows))

    def test_unattended_review_requires_program_output(self):
        self.finish('a')
        answer = self.root.parent/'answer.md'
        answer.write_text('AGREE')
        config = self.root.parent/'reviewer.json'
        config.write_text(json.dumps([sys.executable, '-B', '-c', "print('AGREE')", '{prompt}']))
        source = f'reviewer program started by dft review run ({Path(sys.executable).name})'
        from agentdft.agent.config import configure
        from agentdft.io import encoded
        configure('reviewer', config)
        source += f', configured reviewer (argv SHA-256 {digest(encoded(read_json(config)))})'
        def complete(request):
            self.assertIn(request,self.command('watch','tick')['review_launches'])
            deadline = time.monotonic()+15
            while time.monotonic() < deadline:
                row = next(r for r in self.command('status')['requests'] if r['id']==request)
                if row['state'] != 'launched':
                    self.assertEqual(row['state'],'done',row)
                    return row['result']
                time.sleep(0.05)
            self.fail('review worker did not finish')

        with patch.dict(os.environ, AGENTDFT_UNATTENDED='0'):
            job = self.packet('--job','asp')
            for args in (['review','record','--packet',str(job),'--answer-file',str(answer)],
                         ['job','review','--job','asp','--reason-file',str(answer)],
                         ['review-table','--answer','agree','--reason-file',str(answer)]):
                with self.subTest(command=args[:2]), self.assertRaises(ValueError) as refused:
                    cli.dispatch(cli.parser().parse_args([*args,'--project',str(self.root)]))
                self.assertEqual(str(refused.exception), "an unattended lead cannot record a reviewer's answer; use dft review run with a configured reviewer or open a question with dft escalation open")
            with self.ctrl.ledger.transaction() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM decisions WHERE actor='reviewer'").fetchone()[0], 0)
            self.assertNotIn('asp', self.command('next')['ready'])
            with self.assertRaisesRegex(ValueError, 'only the configured reviewer'):
                invoke_reviewer(self.ctrl, job, config)
            request = self.command('review','run','--packet',job)['request']
            self.assertNotIn('asp', self.command('next')['ready'])
        complete(request)
        self.assertIn('asp', self.command('next')['ready'])
        with patch.dict(os.environ, AGENTDFT_UNATTENDED='1'):
            table = self.packet('--table')
            request = self.command('review','run','--packet',table)['request']
        result = complete(request)
        with self.ctrl.ledger.transaction() as db:
            evidence = json.loads(db.execute('SELECT evidence FROM decisions WHERE id=?', (result['decision'],)).fetchone()[0])
            self.assertEqual((evidence[0], evidence[-1]), (read_json(table/'manifest.json')['review_digest'], source))
        report = (self.root/self.command('report')['report']).read_text(encoding='utf-8')
        self.assertIn('asp — AGREE, ' + source, report)
        self.assertIn('energy table — AGREE, ' + source, report)

    def test_table_review_tracks_fingerprint(self):
        old = self.packet('--table')
        self.finish('a')
        self.ctrl.review_checkpoint('asp', 'AGREE')
        self.finish('asp')
        with self.assertRaisesRegex(ValueError, 'the energy table changed after the packet was built'):
            record(self.ctrl, old, 'AGREE')
        new = self.packet('--table')
        self.assertEqual({p.name for p in (new/'results').iterdir()}, {'differences.csv','state-energies.csv','energy-table.json'})
        result = record(self.ctrl, new, 'DISAGREE\nReview the reference.')
        self.assertEqual(result['table_sha256'], read_json(new/'manifest.json')['review_digest'])
        self.command('report')
        reviewed = read_json(self.root/'results/energy-table.json')
        self.assertIn('DISAGREE', reviewed['review'])
        self.assertIn('reviewed_at', reviewed)

    def test_answer_grammar_and_literal_prompt(self):
        for line in ('### AGREE', '**AGREE**.', '_AGREE_', '> AGREE: evidence', '\n  AGREE  '):
            self.assertEqual(answer_word(line), 'agree')
        for line in ('AGREEMENT', 'AGREE with this', 'probably\nAGREE', 'disagree', ''):
            with self.assertRaises(ValueError):
                answer_word(line)
        config = self.root.parent/'argv.json'
        for argv in (['relative','{prompt}'], [sys.executable,'x{prompt}'], [sys.executable,'{prompt}','{prompt}'],
                     [str(self.root/'launcher.cmd'),'{prompt}']):
            config.write_text(json.dumps(argv))
            with self.assertRaises(ValueError):
                agent_command(config,'review-prompt.md',dict(packet='x'))
        config.write_text(json.dumps([sys.executable,'{prompt}']))
        agents = self.root.parent/'agents'
        agents.mkdir()
        template = agents/'prompt.md'
        with patch('agentdft.agent.DATA', self.root.parent):
            template.write_text('{project} {packet}')
            self.assertEqual(agent_command(config, 'prompt.md', dict(project='{packet}',packet='path'))[-1], '{packet} path')
            template.write_text('{unknown}')
            with self.assertRaisesRegex(ValueError, 'unknown prompt placeholder'):
                agent_command(config, 'prompt.md', {})
