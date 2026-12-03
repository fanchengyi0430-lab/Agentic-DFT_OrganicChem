import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from agentdft.energy.diagram import checked_paths, render, review_digest
from agentdft.io import read_json
from tests import ROOT


def check_label_extents(test, fig, renderer):
    from matplotlib.text import Annotation
    for ax in fig.axes:
        for label in ax.texts:
            if isinstance(label, Annotation):
                extent = label.get_window_extent(renderer)
                test.assertGreater(extent.y0, ax.bbox.y0 + 1, label.get_text())
                test.assertLess(extent.y1, ax.bbox.y1 - 1, label.get_text())


class DiagramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = ROOT / '.test-tmp'
        scratch.mkdir(exist_ok=True)
        cache = tempfile.TemporaryDirectory(prefix='fonts-', dir=scratch)
        cls.addClassCleanup(cache.cleanup)
        cls.enterClassContext(patch.dict(os.environ, MPLCONFIGDIR=cache.name))

    def setUp(self):
        self.table = read_json(ROOT / 'tests/fixtures/three-state-table.json')
        scratch = ROOT / '.test-tmp'
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / 'diagram.svg'

    def svg(self):
        if importlib.util.find_spec('matplotlib') is None:
            self.skipTest('Matplotlib is unavailable for SVG export')
        render(self.table, self.output)
        return ET.parse(self.output)

    def test_three_states_and_gap(self):
        tree = self.svg()
        text = ' '.join(tree.getroot().itertext())
        for term in ('Product', '(agent-proposed)', 'barrier unresolved', 'ΔG‡ Reactant → Saddle = 9.5',
                     'ΔG Reactant → Product = −2.0', 'Highest forward span Reactant → Saddle = 9.5',
                     'ΔG (kcal/mol)', '298 K', '1 atm', '−2.0 [−2.1]'):
            self.assertIn(term, text)
        ids = [n.get('id', '') for n in tree.iter()]
        self.assertEqual(sum(i.startswith('connection-Verified') for i in ids), 2)
        self.assertFalse(any(i.startswith('connection-Alternate') for i in ids))
        self.assertEqual(text.count('Highest forward span'), 1)
        labels = [node.text for node in tree.iter('{http://www.w3.org/2000/svg}text')]
        self.assertIn('s1   ΔG Reactant → Product = −2.0', labels)
        self.assertIn('s1   ΔG‡ Reactant → Saddle = 9.5', labels)

    def test_missing_irc_energy_in_one_panel_or_the_only_path(self):
        t = self.table
        chosen = dict(id='a', name='Reactant')
        ref = dict(chosen=chosen, expression='a + partner', irc_end=None, gap_kcal=None)
        known = dict(ref, irc_end=dict(id='complex'), gap_kcal=-2.43)
        # With only one qualified end the assembled table can carry its gap at the zero.
        t['zero_reference'] = known
        for step, side in zip(t['steps'], (known,ref)):
            step['energy_reference'] = dict(reactant=side)
        tree = self.svg()
        labels = lambda group: list(group.itertext())
        self.assertIn('Zero is Reactant.', labels(tree.getroot()))
        self.assertIn('The IRC end lies 2.43 kcal/mol below it.', labels(tree.find(".//*[@id='axes_1']")))
        self.assertIn('The IRC end has no qualified energy.', labels(tree.find(".//*[@id='axes_2']")))
        t['zero_reference'] = ref
        t['paths'] = t['paths'][:1]
        t['steps'] = t['steps'][:1]
        t['steps'][0]['energy_reference']['reactant'] = ref
        t['review']['table_sha256'] = review_digest(t)
        self.assertIn('Zero is Reactant. The IRC end has no qualified energy.', labels(self.svg().getroot()))

    def test_all_unresolved_has_no_numeric_axis(self):
        t = self.table
        t['states'] = [dict(s, status='unresolved', delta_g=None) for s in t['states'] if s['id'] != 'ts']
        t['paths'] = t['paths'][1:]
        t['steps'] = [dict(t['steps'][1], delta_g=None)]
        t['review']['table_sha256'] = review_digest(t)
        tree = self.svg()
        text = ' '.join(tree.getroot().itertext())
        self.assertIn('barrier unresolved', text)
        self.assertNotIn('ΔG (kcal/mol)', text)
        self.assertNotIn('Highest forward span', text)

    def test_inconsistent_review_and_barrier(self):
        self.table['steps'][0]['barrier'] = 8
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            render(self.table, self.output)
        self.table['review']['table_sha256'] = review_digest(self.table)
        with self.assertRaisesRegex(ValueError, 'barrier disagrees'):
            checked_paths(self.table)
        self.assertFalse(self.output.exists())

    def test_standalone_review_binds_all_table_fields(self):
        self.table['budget'] = {'spent': 2}
        self.table['review']['table_sha256'] = review_digest(self.table)
        checked_paths(self.table)
        self.table['budget']['spent'] = 3
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            checked_paths(self.table)

    def test_profile_uses_reference_name_and_falls_back_to_id(self):
        self.table['states'][0]['name'] = 'Named reference'
        self.table['review']['table_sha256'] = review_digest(self.table)
        self.assertIn('Free-energy profile relative to Named reference', ' '.join(self.svg().getroot().itertext()))
        del self.table['states'][0]['name']
        self.table['review']['table_sha256'] = review_digest(self.table)
        text = ' '.join(self.svg().getroot().itertext())
        for term in ('Free-energy profile relative to a', 'ΔG a → Product', 'ΔG‡ a → Saddle',
                     'Highest forward span a → Saddle'):
            self.assertIn(term, text)

    @unittest.skipUnless(importlib.util.find_spec('matplotlib'), 'Matplotlib diagram extra is unavailable')
    def test_all_text_fits_svg_and_png_at_minimum_and_larger_widths(self):
        from matplotlib.figure import Figure
        from matplotlib.text import Text

        draw = Figure.draw
        seen = set()
        start = 'Separated starting materials in their lowest verified conformations'
        saddle = 'Transition structure for the first intramolecular rearrangement'
        end = 'Product conformer selected for the subsequent elementary step'
        for state, name in zip(self.table['states'], (start, saddle, end)):
            state['name'] = name
        def measure(fig, renderer):
            draw(fig, renderer)
            check_label_extents(self,fig,renderer)
            bounds = fig.bbox
            notes = fig.axes[0].get_xlabel()
            joined = ' '.join(notes.split())
            self.assertIn(f'ΔG {start} → {end} = −2.0', joined)
            self.assertIn(f'ΔG‡ {start} → {saddle} = 9.5', joined)
            if len(self.table['paths'][0]['steps']) == 1:
                self.assertIn(f'Highest forward span {start} → {saddle} = 9.5', joined)
                for label in ('ΔG', 'ΔG‡', 'Highest forward span'):
                    self.assertTrue(any(label + ' Separated' in line for line in notes.splitlines()))
                self.assertGreater(len(notes.splitlines()), 4)
            for text in fig.findobj(Text):
                if text.get_visible() and text.get_text():
                    box = text.get_window_extent(renderer)
                    self.assertGreaterEqual(min(box.x0-bounds.x0,box.y0-bounds.y0),-.01,text.get_text())
                    self.assertLessEqual(max(box.x1-bounds.x1,box.y1-bounds.y1),.01,text.get_text())
            seen.add((round(fig.get_figwidth(),1),type(renderer).__name__))

        with patch.object(Figure,'draw',measure):
            render(self.table,self.output.with_suffix(''),from_project=True)
            path = self.table['paths'][0]
            path['states'] += ['a','b']
            path['steps'] += ['back','s1']
            self.table['steps'].append(dict(id='back',reactant='b',product='a',status='unresolved',delta_g=2))
            render(self.table,self.output.with_suffix(''),from_project=True)
        self.assertEqual(len(seen),4)

    @unittest.skipUnless(importlib.util.find_spec('matplotlib'), 'Matplotlib diagram extra is unavailable')
    def test_long_unspaced_state_name_fits_with_its_label(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from agentdft.energy.diagram import _path
        self.table['states'][0]['name'] = 'Reactant' * 40
        states, values, steps, paths = checked_paths(self.table, from_project=True)
        fig = Figure(figsize=(7, 4))
        renderer = FigureCanvasAgg(fig).get_renderer()
        ax = fig.subplots()
        _path(ax, paths[0], states, values, steps, renderer)
        label = ax.xaxis.label
        self.assertLessEqual(label.get_window_extent(renderer).width, ax.get_window_extent(renderer).width)
        for prefix in ('ΔG', 'ΔG‡', 'Highest forward span'):
            self.assertTrue(any(prefix + ' Reactant' in line for line in label.get_text().splitlines()))

    def test_import_is_lazy(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([sys.executable, '-B', '-c',
                        "import sys,agentdft.cli,agentdft.energy.diagram; assert 'matplotlib' not in sys.modules"],
                       env=env, check=True)
