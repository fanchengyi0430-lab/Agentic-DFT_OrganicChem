"""Rehearse a connected bridging path and a chloride-end search that loses its placement once the held guess is released."""
import json
import os
import sys
from math import dist
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from agentdft.agent import invoke_reviewer
from agentdft.agent.config import configure
from agentdft.codes.gaussian16.inputs import route_for, xyz_rows
from agentdft.codes.gaussian16.parser import Z_BY_SYMBOL
from agentdft.controller import Controller
from agentdft.controller.questions import show
from agentdft.energy.pathway import csv_rows
from agentdft.io import DATA, read_json
from agentdft.project import initialize
from agentdft.watch import tick
from agentdft.watch.requests import run_review
from tests.support import ProjectCase
from tests.unit.test_general_gates import NORMAL, TABLE, archive


EXAMPLE = DATA/'examples/ion-pair'
# E, H and harmonic G in hartree from the first run and the reactant-end pilot.
# Each synthetic frequency job repeats one real frequency (cm⁻¹) chosen to
# reproduce the recorded quasi-harmonic correction. These are not spectra.
MOLECULES = {
    'nme4': (-214.105122351, -213.931402351, -213.965158351, 194.0754558),
    'mebr': (-2614.065896270, -2614.023951270, -2614.051806270, 192.5738808),
    'mecl': (-500.091645487, -500.049164487, -500.075720487, 192.4866578),
    'nme4cl': (-674.526084970, -674.350153970, -674.390259970, 188.5019760),
    'nme4br': (-2788.506672210, -2788.330629210, -2788.371617210, 188.3043579),
    'ts_bridge': (-3288.569145630, -3288.349126630, -3288.401375630, 146.3135101),
    'cplx_r_bridge': (-3288.606103460, -3288.385800460, -3288.440471460, 140.1236121),
    'cplx_p_bridge': (-3288.612403590, -3288.391466590, -3288.446971590, 133.4901260),
}
ATOMS = {'cl': -460.268136129, 'br': -2574.256383260}


def orientation(rows):
    lines = ['Input orientation:', '-----', 'Center Atomic Atomic Coordinates', 'Number Number Type X Y Z', '-----']
    for i, (atom, x, y, z) in enumerate(rows, 1):
        lines.append(f'{i} {Z_BY_SYMBOL[atom]} 0 {x} {y} {z}')
    return '\n'.join([*lines, '-----', ''])


def spectrum(rows, frequency, saddle):
    lines = ['Harmonic frequencies (cm**-1)']
    for group in range(len(rows)-2):
        first = -459.8 if saddle and group == 0 else frequency
        lines.extend([f' Frequencies -- {first} {frequency} {frequency}', ' Atom AN X Y Z X Y Z X Y Z'])
        for i, row in enumerate(rows, 1):
            # Move the central carbon towards one halide and away from the other.
            displacement = int(i == 1)
            lines.append(f'{i} {Z_BY_SYMBOL[row[0]]} 0 0 {displacement} 0 1 0 1 0 0')
    return '\n'.join(lines)+'\n'


def at_distance(rows, index, target):
    origin = list(map(float, rows[0][1:]))
    atom = list(map(float, rows[index][1:]))
    scale = target / dist(origin, atom)
    rows[index] = [rows[index][0], *(f'{a + scale*(b-a):.10f}' for a,b in zip(origin,atom))]


def replay_logs(plan, protocol, folder, product_stops=0, *, both_placements=False):
    def geometry(name):
        return xyz_rows((EXAMPLE/(name+'.xyz')).read_bytes())
    geometries = {k:geometry(k) for k in [*ATOMS, 'nme4', 'mebr', 'mecl', 'nme4cl', 'nme4br']}
    for placement in ('bridge', 'cl_end'):
        saddle = geometries['ts_'+placement] = geometry('ts_guess_'+placement)
        for side, chloride, bromide in [('r', 3.49, 1.96), ('p', 1.78, 3.50)]:
            rows = geometries[f'cplx_{side}_{placement}'] = saddle.copy()
            at_distance(rows, 1, chloride)
            at_distance(rows, 2, bromide)
    # The guess holds the cation. In the released search it leaves its placement:
    # translate it there, preserving both reacting bonds.
    misplaced = geometry('ts_guess_cl_end')
    for row in misplaced[6:]:
        row[3] = f'{float(row[3])+3:.10f}'
    species = {s['id']:s for s in plan['species']}
    for key, job in plan['jobs'].items():
        sid = job['species']
        if not both_placements and 'cl_end' in key and key not in ('guess_cl_end', 'ts_cl_end'):
            continue
        kind = job['kind']
        rows = misplaced if key == 'ts_cl_end' and not both_placements else geometries[sid]
        charge = species[sid]['charge']
        header = route_for(job,protocol,plan)+'\n-----\n'+f'Charge = {charge} Multiplicity = 1\n'
        if sid in ATOMS:
            energy = ATOMS[sid]
        else:
            energy, h, g, frequency = MOLECULES[sid.replace('cl_end', 'bridge')]
        frame = orientation(rows)
        calc = frame + f'SCF Done: E(RM062X) = {energy} A.U.\n'
        record = archive(rows, energy).replace('0,1\\', f'{charge},1\\')
        if kind == 'sp':
            log = header + calc + record + NORMAL
        elif kind == 'irc':
            side = 'r' if job['input']['direction']=='Forward' else 'p'
            log = (header + calc + orientation(geometries['cplx_'+side+'_'+sid.removeprefix('ts_')])
                   + f'SCF Done: E(RM062X) = {energy-.01} A.U.\nThis type of calculation cannot be archived.\n' + NORMAL)
        else:
            frozen = ''
            if kind == 'constrained_freq':
                pairs = ''.join('B %d %d F\n' % tuple(f['pair']) for f in job['roles']['frozen_pairs'])
                frozen = 'The following ModRedundant input section has been read:\n' + pairs
            thermal = (f'- Thermochemistry -\nTemperature 298.15 Kelvin. Pressure 1 Atm.\n'
                       f"Rotational symmetry number {species[sid]['expected_symmetry_number']}.\n"
                       f'Thermal correction to Enthalpy= {h-energy:.9f}\nThermal correction to Gibbs Free Energy= {g-energy:.9f}\n'
                       f'Sum of electronic and thermal Free Energies= {g}\n')
            end = TABLE + 'Stationary point found.\n' + record + NORMAL
            log = (header + frozen + calc + end + ' (Enter engine/l1.exe)\n Link1:  Proceeding to internal job step number 2.\n'
                   + '-----\n#N M062X/6-31G(d) Freq\n-----\n' + f'Charge = {charge} Multiplicity = 1\n'
                   + calc + spectrum(rows,frequency,kind != 'min') + thermal + end)
        (folder/(key+'.log')).write_bytes(log.encode('ascii'))
        if key == 'cplx_p_bridge_irc_min':
            for attempt in range(1, product_stops+1):
                stopped = header if attempt < 3 else header.replace('CalcFC', 'RecalcFC=20')
                stopped += 'Number of steps in this run= 138 maximum allowed number of steps= 138.\n'
                # Synthetic low point followed by a bounce. The product keeps its C-Cl bond.
                for offset in [0, *([1, 2] * 15)]:
                    point = rows.copy()
                    at_distance(point, 2, 3.50 + 0.01*attempt + 0.03*offset)
                    stopped += orientation(point) + f'SCF Done: E(RM062X) = {energy + .001*offset} A.U.\n'
                    stopped += TABLE.replace('0.0 0.000015 YES', '0.004 0.000015 NO')
                stopped += 'Number of steps exceeded\nError termination\n'
                (folder/f'{key}.{attempt}.log').write_bytes(stopped.encode('ascii'))


class IonPairReport(ProjectCase):
    def test_rung_preview_fits_a_cell(self):
        from agentdft.report.pathway import _preview
        self.assertEqual(_preview('The lead wrote “stop.” More detail follows.'), 'The lead wrote “stop.”')
        self.assertEqual(_preview('A'*160+' and more.\n\nNext paragraph.'), 'A'*159+'…')
        self.assertEqual(_preview('The search\nstopped. More detail follows.'), 'The search stopped.')

    def test_one_closing_reason_for_the_job_both_rungs_and_assessment(self):
        plan = read_json(EXAMPLE/'plan.json')
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        replay_logs(plan, protocol, self.root.parent)
        initialize(self.root, EXAMPLE/'rehearsal-site.toml', plan_path=EXAMPLE/'plan.json', replay_dir=self.root.parent)
        self.ctrl = Controller(self.root)
        failed = self.finish('guess_cl_end', ['job_fails'])
        body = 'The held guess stopped. Neither rung offers a further search. Close this placement.'
        raw = 'LEAN: STOP\n' + body
        reason = self.root.parent/'reason.txt'
        reason.write_text(raw)
        self.command('decide','--attempt',failed['attempt'],'--verdict','constrained',
                     '--kind','close','--reason-file',reason)
        for number in (1, 2):
            self.command('search','advance','--step','substitution_cl_end','--rung',number,
                         '--because','no-reason-to-continue','--reason-file',reason)
        self.command('job','assess','--step','substitution_cl_end','--reason-file',reason)
        self.command('report','--plain-decisions')
        results = self.root/'results'
        report = (results/'report.md').read_text(encoding='utf8')
        self.assertNotIn('LEAN: STOP', report)
        self.assertEqual(report.count("The lead agent's assessment: further search does not look worthwhile."), 1)
        self.assertEqual(report.count(body), 1)
        history = report.split('## Lead decision history')[1]
        for item in ('guess_cl_end', 'substitution_cl_end, rung 1', 'substitution_cl_end, rung 2', body):
            self.assertIn(item, history)
        cells = [line.split(' | ')[-1] for line in report.splitlines() if ' | left | ' in line]
        self.assertEqual(cells, ['The held guess stopped. (full reason under Lead decision history) |']*2)
        self.assertEqual([d['reason'] for d in read_json(results/'energy-table.json')['lead_decisions']], [raw]*4)
        self.assertIn('> LEAN: STOP\n> '+body, (results/'decisions.md').read_text(encoding='utf8'))

    def test_bridge_connects_and_chloride_end_closes(self):
        self.rehearse(product_stops=0)

    def test_lowest_step_connects_the_product_end(self):
        self.rehearse(product_stops=1)

    def test_lead_closes_product_end_after_both_restarts(self):
        self.rehearse(product_stops=3)

    def watcher_review(self, packet):
        request = self.lead('review','run','--packet',packet)['request']
        # Run the claimed worker synchronously so the test needs no polling.
        with patch('agentdft.agent.detached') as launch:
            cycle = tick(self.ctrl)
        self.assertEqual(cycle['review_launches'], [request])
        if cycle['advanced']:
            self.ctrl.transport.advance(18)
            for job in cycle['advanced']:
                self.assertEqual(self.ctrl.poll(job['attempt'])['verdict'], 'PASS')
        token = launch.call_args.args[-1]['AGENTDFT_REVIEW_CLAIM']
        with patch.dict(os.environ, AGENTDFT_REVIEW_CLAIM=token):
            return run_review(self.root, request)

    def test_watcher_finishes_after_lead_closes_an_end_checkpoint(self):
        plan = read_json(EXAMPLE/'plan.json')
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        replay_logs(plan, protocol, self.root.parent, both_placements=True)
        initialize(self.root, EXAMPLE/'rehearsal-site.toml', plan_path=EXAMPLE/'plan.json', replay_dir=self.root.parent)
        self.ctrl = Controller(self.root)
        blocked = 'cplx_r_cl_end_irc_sp'
        objection = "DISAGREE. The lowest vibration is comparable to the residual."
        reviewer = self.root.parent/'reviewer.json'
        script = (f"from pathlib import Path; print({objection!r} if Path.cwd().name.startswith('job-') "
                  "else 'AGREE. The bridging barrier uses the verified states.')")
        reviewer.write_text(json.dumps([sys.executable, '-B', '-c', script, '{prompt}']))
        configure('reviewer', reviewer)
        reason = self.root.parent/'reason.txt'
        # Keep both placements in this simulation. Numbers on the chloride-end
        # path reuse the bridging energies solely to exercise the table.
        while True:
            jobs = self.ctrl.job_status()['jobs']
            due = [k for k,state in jobs.items() if state == 'waiting for reviewer checkpoint']
            ready = [k for k,state in jobs.items() if state == 'ready']
            if not due and not ready:
                break
            for key in due:
                if key == blocked:
                    packet = Path(self.command('review','packet','--job',key)['packet'])
                    answer_file = Path(self.watcher_review(packet)['answer_file'])
                    reason.write_text('No permitted retry applies to the passed minimum.')
                    self.lead('review','close','--job',key,'--reason-file',reason)
                    status = self.command('status')
                    self.assertIn('step substitution_cl_end is unresolved: record an assessment with dft job assess',
                                  status['unresolved'])
                    reason.write_text('LEAN: CONTINUE\nCheck the entropy of the soft mode in an attended session.')
                    self.lead('job','assess','--step','substitution_cl_end','--reason-file',reason)
                else:
                    self.ctrl.review_checkpoint(key, 'AGREE. The parent qualifies.')
            for key in ready:
                self.finish(key)
        status = self.ctrl.job_status()
        self.assertEqual(status['jobs'].pop(blocked), 'closed')
        self.assertEqual(set(status['jobs'].values()), {'passed'})
        self.assertNotIn('questions', status)
        self.assertNotIn(blocked, status['attempts'])
        self.assertEqual(self.command('next')['ready'], [])
        self.assertFalse([r for r in status['requests'] if r['state'] in ('pending','launched')])
        effect = f"closed by the lead after the reviewer's DISAGREE at the checkpoint of {blocked}"
        self.assertEqual(status['closed'][blocked], effect)
        packet = Path(self.command('review','packet','--table')['packet'])
        self.assertEqual(self.watcher_review(packet)['answer'], 'AGREE')
        result = tick(self.ctrl)
        self.assertIn('finished', result['notice'])
        self.assertEqual(result['advanced'], [])
        self.assertEqual(result['review_launches'], [])
        self.assertNotIn('questions', self.ctrl.job_status())
        table = read_json(self.root/'results/energy-table.json')
        steps = {s['id']:s for s in table['steps']}
        self.assertAlmostEqual(steps['substitution_bridge']['barrier'], 25.53, places=2)
        self.assertTrue(steps['substitution_cl_end']['path_connected'])
        self.assertIsNone(steps['substitution_cl_end']['barrier'])
        comparison, = table['competitions']
        self.assertEqual(comparison['status'], 'unresolved')
        self.assertTrue(all(b['difference'] is None for b in comparison['branches']))
        rows = {r['name']:r for r in csv_rows((self.root/'results/differences.csv').read_bytes())}
        for name in ('chloride_end_minus_bridging_barrier', 'chloride_end_barrier_from_ion_pair'):
            self.assertEqual(rows[name]['status'], 'unresolved')
            self.assertNotEqual(rows[name]['delta_g'], '')
        self.assertEqual(rows['chloride_end_reactant_complex_vs_ion_pair']['status'], 'unresolved')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        for document in (report, (packet/'REVIEW.md').read_text(encoding='utf8')):
            self.assertIn('The transition state, both directions of its reaction path and both end minima passed their checks.', document)
            self.assertIn('reactant complex of the chloride-end path, IRC end lacks a qualified energy', document)
            self.assertIn(effect, document)
            self.assertNotIn('not connected', document)
        step_section = report.split('- substitution_cl_end (',1)[1].split('## Ordered paths')[0]
        self.assertIn('Check the entropy of the soft mode', step_section)
        self.assertIn('> ' + objection, step_section)
        self.assertEqual(report.count(objection), 1)
        for section in (step_section, report.split('## Lead decision history')[1]):
            self.assertIn(effect, section)
            self.assertIn(answer_file.relative_to(self.root).as_posix(), section)
        self.command('report','--plain-decisions')
        plain = (self.root/'results/decisions.md').read_text(encoding='utf8')
        self.assertIn(effect, plain)
        self.assertIn(objection, plain)
        self.assertIn(answer_file.relative_to(self.root).as_posix(), plain)

    def test_connected_path_with_missing_reference_energy(self):
        plan = read_json(EXAMPLE/'plan.json')
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        replay_logs(plan, protocol, self.root.parent)
        initialize(self.root, EXAMPLE/'rehearsal-site.toml', plan_path=EXAMPLE/'plan.json', replay_dir=self.root.parent)
        self.ctrl = Controller(self.root)
        # Leave one reference single point outstanding. Use the connected bridge
        # and the unstarted chloride-end path to check mixed competition wording.
        reference = 'nme4cl_sp'
        while True:
            jobs = self.ctrl.job_status()['jobs']
            available = [k for k,v in jobs.items() if 'cl_end' not in k and k != reference
                         and v in ('ready', 'waiting for reviewer checkpoint')]
            if not available:
                break
            for job in available:
                if jobs[job] == 'waiting for reviewer checkpoint':
                    self.ctrl.review_checkpoint(job, 'AGREE')
                self.finish(job)
        def brief():
            packet = Path(self.command('review','packet','--table')['packet'])
            return (packet/'REVIEW.md').read_text(encoding='utf8')
        name = 'tetramethylammonium chloride lacks a qualified energy'
        self.assertIn(name + ' (reference state without a qualified energy)', brief())
        reason, choice = self.root.parent/'reason.txt', self.root.parent/'choice.txt'
        reason.write_text('LEAN: STOP\nOne reference single point remains.')
        choice.write_text('Compute the reference\n1 core-hour')
        number = self.command('escalation','open','--kind','chemistry','--job',reference,
                              '--found-file',reason,'--choice-file',choice)['question']
        reason.write_text(show(self.ctrl, number).splitlines()[-1])
        self.command('escalation','answer','--id',number,'--user-confirmation-file',reason)
        self.command('report')
        report = (self.root/'results/report.md').read_text(encoding='utf8')
        self.assertEqual(report.count('One reference single point remains.'), 1)
        self.assertNotIn('LEAN: STOP', report)
        for document in (brief(), report):
            self.assertIn(f"{name} (closed by the user's answer to question {number})", document)
            self.assertIn('The transition state, both directions of its reaction path and both end minima passed their checks.', document)
            self.assertIn('chloride-end is not connected.', document)
            self.assertNotIn('bridging is not connected', document)
            self.assertNotIn('the step is not connected', document)

    def rehearse(self, product_stops):
        plan = read_json(EXAMPLE/'plan.json')
        protocol = read_json(DATA/'references/protocols'/(plan['protocol_id']+'.json'))
        replay_logs(plan, protocol, self.root.parent, product_stops)
        initialize(self.root, EXAMPLE/'rehearsal-site.toml', plan_path=EXAMPLE/'plan.json', replay_dir=self.root.parent)
        self.ctrl = Controller(self.root)
        # The guess holds the cation by a third frozen distance and passes. The released search loses the placement.
        self.assertEqual(self.finish('guess_cl_end')['verdict'], 'PASS')
        failed = self.finish('ts_cl_end')
        check = read_json(self.root/'gates'/(failed['attempt']+'.json'))
        self.assertEqual((failed['verdict'], check['reasons']), ('HOLD', ['geometry_window']))
        reason = self.root.parent/'reason.txt'
        reason.write_text('The cation left the chloride-end window.', encoding='utf8')
        self.command('search','advance','--step','substitution_cl_end','--rung',2,
                     '--because','no-reason-to-continue','--reason-file',reason)
        reason.write_text('LEAN: STOP\nThe released search lost the chloride-end placement. Close this search.', encoding='utf8')
        self.command('job','assess','--step','substitution_cl_end','--reason-file',reason)
        # Both directions must finish before either end minimum can start.
        jobs = [k for k in plan['jobs'] if 'cl_end' not in k and not k.startswith('cplx_')]
        for side in ('p','r'):
            jobs.extend((f'cplx_{side}_bridge_irc_min', f'cplx_{side}_bridge_irc_sp'))
        for key in jobs:
            if key == 'cplx_r_bridge_irc_min':
                self.command('energies')
                pending = read_json(self.root/'results/energy-table.json')
                reaction = next(r for r in pending['differences'] if r['name']=='reaction_from_ion_pairs')
                self.assertEqual(reaction['status'], 'unresolved')
                self.assertEqual(reaction['unresolved_steps'], ['substitution_bridge','substitution_cl_end'])
            if key == 'cplx_p_bridge_irc_sp' and product_stops == 3:
                continue
            if key == 'cplx_r_bridge_irc_sp':
                # The brief of an end-minimum checkpoint says what it releases and where the start geometry came from.
                packet = Path(self.command('review','packet','--job',key)['packet'])
                brief = (packet/'REVIEW.md').read_text(encoding='utf8')
                self.assertIn('## the optimised end of the path before its single point', brief.splitlines())
                self.assertIn('> **An optimised end of the path, before its single point.** Is it a minimum on the side', brief)
                self.assertIn('at the log line `frame_line`', brief)
                self.assertNotIn('## job checkpoint', brief)
            if plan['jobs'][key].get('reviewer_checkpoint'):
                self.ctrl.review_checkpoint(key, 'AGREE. The simulated parent evidence qualifies.')
            if key == 'cplx_p_bridge_irc_min' and product_stops:
                for index in range(product_stops):
                    stopped = self.finish(key)
                    self.assertEqual(stopped['verdict'], 'RETRY')
                    reason.write_text('The last 30 energies span 0.63 kcal/mol and reach 1.26 above the low. '
                                      'Maximum force is 0.004 au. C-Cl is 1.78 angstrom at the low point. '
                                      f'C to Br is {3.51 + .01*index:.2f} angstrom there.', encoding='utf8')
                    args = ('decide','--attempt',stopped['attempt'],'--verdict','minimum','--reason-file',reason)
                    if index == 2:
                        self.command(*args,'--kind','close')
                        break
                    recipe = ('lowest_step', 'oscillating')[index]
                    choice = self.root.parent/'recipe.json'
                    choice.write_text(json.dumps(dict(recipe=recipe)))
                    decision = self.command(*args,'--kind','retry','--recovery-file',choice)
                    deck = self.command('job','show','--job',key)
                    self.assertEqual(deck['retry_preview'], decision['retry_preview'])
                    self.assertIn('RecalcFC=20' if index else 'CalcFC', deck['input.gjf'])
                    # Read C and Br from the rendered deck. The final bounce is 0.06 angstrom farther out.
                    rows = deck['input.gjf'].split('\n\n')[2].splitlines()[1:]
                    carbon, bromine = (list(map(float, rows[i].split()[1:])) for i in (0, 2))
                    self.assertAlmostEqual(dist(carbon, bromine), 3.51 + .01*index)
                if product_stops == 3:
                    continue
            result = self.finish(key)
            if key == 'irc_bridge_f':
                self.assertIn('qualification', result)
            else:
                self.assertEqual(result.get('verdict'), 'PASS', key)
        # Exercise the reviewed publication with a stand-in for the table reviewer.
        packet = Path(self.command('review','packet','--table')['packet'])
        reviewer = self.root.parent/'reviewer.json'
        reviewer.write_text(json.dumps([sys.executable, '-B', '-c', "print('AGREE. Simulated table review.')", '{prompt}']))
        invoke_reviewer(self.ctrl, packet, reviewer)
        self.command('report')
        self.command('diagram')
        results = self.root/'results'
        report = (results/'report.md').read_text(encoding='utf8')
        self.assertNotIn('## Questions that stopped part of the work', report)
        table = read_json(results/'energy-table.json')
        end = [entry for entry in table['verdict_history'] if entry['job'] == 'cplx_p_bridge_irc_min']
        self.assertEqual([e['disposition'] for e in end],
                         ['RETRY']*product_stops + ([] if product_stops == 3 else ['PASS']))
        if product_stops:
            self.assertIn("Stopped at Gaussian's limit of 138 steps (the route asked for 200).", report)
        if product_stops == 3:
            bridge = next(s for s in table['steps'] if s['id'] == 'substitution_bridge')
            self.assertEqual((bridge['status'], bridge['barrier']), ('unresolved', None))
            for document in (report, (packet/'REVIEW.md').read_text(encoding='utf8')):
                self.assertIn('No qualified energy for: product complex of the bridging path, IRC end.', document)
            self.assertEqual(end[-1]['lead_decision']['decision'], 'close')
            # The lead closed the product end directly. Its row is unresolved and stays blank.
            rows = {r['name']:r for r in table['differences']}
            product = rows['bridging_product_complex_vs_products']
            self.assertEqual((product['status'], product['delta_g']), ('unresolved', None))
            self.assertEqual(rows['bridging_reactant_complex_vs_ion_pair']['status'], 'verified')
            return
        self.assertIn('The calculations verified 12 of 15 states. Step substitution_bridge is resolved. '
                      'Step substitution_cl_end is unresolved. No barrier is given for an unresolved step.', report.splitlines())
        bridge = report.split('- substitution_bridge — ',1)[1].split('- substitution_cl_end',1)[0]
        self.assertIn('ΔG‡ 25.53 kcal/mol from tetramethylammonium chloride + bromomethane to bridging TS.', bridge)
        self.assertIn('1.00 kcal/mol above the chosen reactant, ΔG‡ is 24.53 kcal/mol.', bridge)
        self.assertIn('ΔG −3.31 kcal/mol from tetramethylammonium chloride + bromomethane to '
                      'tetramethylammonium bromide + chloromethane', bridge)
        self.assertIn('Between the IRC ends, ΔG −4.08 kcal/mol.', bridge)
        chloride = report.split('- substitution_cl_end (',1)[1].split('## Ordered paths',1)[0]
        self.assertIn('barrier unresolved.', chloride)
        self.assertNotIn('ΔG‡', chloride)
        self.assertIn('No transition state was established for this step, so no barrier is reported.', chloride.splitlines())
        self.assertIn('The released search lost the chloride-end placement. Close this search.', chloride)
        self.assertIn('Counterion placement cation_position: no difference is given, because chloride-end is not connected. '
                      "The lead's note under that step says how its search ended.", chloride.splitlines())

        csv = {r['name']:r for r in csv_rows((results/'differences.csv').read_bytes())}
        self.assertEqual(csv['reaction_from_ion_pairs']['status'], 'verified')
        self.assertEqual(csv['chloride_end_barrier_from_ion_pair']['status'], 'unresolved')
        self.assertEqual(csv['chloride_end_minus_bridging_barrier']['status'], 'unresolved')
        # The chloride-end search is closed, so its complexes are not awaited.
        for name in ('chloride_end_reactant_complex_vs_ion_pair', 'chloride_end_product_complex_vs_products'):
            self.assertEqual((csv[name]['status'], csv[name]['delta_g']), ('unresolved', ''))
        self.assertIn('| reaction_from_ion_pairs | tetramethylammonium chloride + bromomethane | '
                      'tetramethylammonium bromide + chloromethane | -3.98 | -3.57 | -3.31 | -3.31 | verified |', report.splitlines())
        svg = ElementTree.parse(results/'energy-diagram.svg')
        edges = [el.get('id') for el in svg.iter() if el.get('id','').startswith('connection-')]
        self.assertEqual(edges, ['connection-bridge-0-nme4cl + mebr-ts_bridge', 'connection-bridge-0-ts_bridge-nme4br + mecl'])
        self.assertIn('barrier unresolved', list(svg.getroot().itertext()))
