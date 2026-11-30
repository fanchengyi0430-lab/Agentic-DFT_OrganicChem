import json
from pathlib import Path
import re
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]


class StructureTests(unittest.TestCase):
    def test_spec(self):
        spec = (ROOT / 'docs/SPEC.md').read_text(encoding='utf-8')
        self.assertEqual(list(range(1, 21)), [int(x) for x in re.findall(r'^## (\d+)\.', spec, re.M)])
        self.assertEqual(list(range(1, 35)), [int(x) for x in re.findall(r'^\| R-(\d+) \|', spec, re.M)])
        self.assertNotIn('../../', spec)

    def test_references_and_schemas(self):
        revisions = {'gates/minimum.json': 2, 'gates/constrained.json': 3, 'pilots/ethylene.json': 1, 'gates/spin.json': 2, 'gates/single_point.json': 2}
        for example in ('ethylene', 'ts-pilot', 'radical-closure'):
            plan = json.loads((ROOT/'examples'/example/'plan.json').read_bytes())
            revisions['protocols/' + plan['protocol_id'] + '.json'] = plan['protocol_revision']
        for name in ('transition_state', 'stereo', 'irc', 'same_minimum', 'stability'):
            revisions[f'gates/{name}.json'] = 1
        for path in (ROOT / 'references').glob('*/*.json'):
            data = json.loads(path.read_bytes())
            self.assertEqual((data['authored_by'], data['revision'], data['review_status']),
                             ('Claude', revisions.get(path.relative_to(ROOT/'references').as_posix(), 0),
                              'awaiting computational-chemist review'))
        schemas = list((ROOT / 'schemas').glob('*.json'))
        self.assertEqual(len(schemas), 10)
        for path in schemas:
            schema = json.loads(path.read_bytes())
            self.assertTrue(set(schema['required']) <= schema['properties'].keys())

    def test_site_template(self):
        profile = tomllib.loads((ROOT / 'profiles/site.template.toml').read_text(encoding='utf-8'))
        self.assertTrue(all(v == f'<{k}>' for k, v in profile.items()))
