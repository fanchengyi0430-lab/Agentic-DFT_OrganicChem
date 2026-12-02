"""Rehearse a connected bridging path and a chloride-end search that loses its placement once the held guess is released."""
import json
import sys
from math import dist
from pathlib import Path
from xml.etree import ElementTree

from agentdft.agent import invoke_reviewer
from agentdft.codes.gaussian16.inputs import route_for, xyz_rows
from agentdft.codes.gaussian16.parser import Z_BY_SYMBOL
from agentdft.controller import Controller
from agentdft.energy.pathway import csv_rows
from agentdft.io import DATA, read_json
from agentdft.project import initialize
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


def replay_logs(plan, protocol, folder, product_stops=0):
    def geometry(name):
        return xyz_rows((EXAMPLE/(name+'.xyz')).read_bytes())
    geometries = {k:geometry(k) for k in [*ATOMS, 'nme4', 'mebr', 'mecl', 'nme4cl', 'nme4br']}
    bridge = geometries['ts_bridge'] = geometry('ts_guess_bridge')
    for side, chloride, bromide in [('r', 3.49, 1.96), ('p', 1.78, 3.50)]:
        rows = geometries['cplx_'+side+'_bridge'] = bridge.copy()
        at_distance(rows, 1, chloride)
        at_distance(rows, 2, bromide)
    geometries['ts_cl_end'] = geometry('ts_guess_cl_end')
    # The guess holds the cation. In the released search it leaves its placement:
    # translate it there, preserving both reacting bonds.
    misplaced = geometry('ts_guess_cl_end')
    for row in misplaced[6:]:
        row[3] = f'{float(row[3])+3:.10f}'
    species = {s['id']:s for s in plan['species']}
    for key, job in plan['jobs'].items():
        sid = job['species']
        if 'cl_end' in key and key not in ('guess_cl_end', 'ts_cl_end'):
            continue
        kind = job['kind']
        rows = misplaced if key == 'ts_cl_end' else geometries[sid]
        charge = species[sid]['charge']
        header = route_for(job,protocol,plan)+'\n-----\n'+f'Charge = {charge} Multiplicity = 1\n'
        if sid in ATOMS:
            energy = ATOMS[sid]
        else:
            energy, h, g, frequency = MOLECULES['ts_bridge' if sid == 'ts_cl_end' else sid]
        frame = orientation(rows)
        calc = frame + f'SCF Done: E(RM062X) = {energy} A.U.\n'
        record = archive(rows, energy).replace('0,1\\', f'{charge},1\\')
        if kind == 'sp':
            log = header + calc + record + NORMAL
        elif kind == 'irc':
            side = 'r' if job['input']['direction']=='Forward' else 'p'
            log = (header + calc + orientation(geometries['cplx_'+side+'_bridge'])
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
    def test_bridge_connects_and_chloride_end_closes(self):
        self.rehearse(product_stops=0)

    def test_lowest_step_connects_the_product_end(self):
        self.rehearse(product_stops=1)

    def test_lead_closes_product_end_after_both_restarts(self):
        self.rehearse(product_stops=3)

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
        self.assertIn('The released search lost the chloride-end placement. Close this search.', chloride.splitlines())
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
