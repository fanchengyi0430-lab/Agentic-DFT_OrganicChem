"""Repeat the comparison on the finished examples without opening a controller."""
from pathlib import Path
import unittest

from agentdft.io import DATA, read_json
from agentdft.verify import compare, load_packages
from tests import ROOT

MANIFEST = ROOT/'private-fixtures/verify-projects.json'


def listing(root):
    files = {}
    for path in root.rglob('*'):
        if path.is_file():
            stat = path.stat()
            files[path.relative_to(root)] = (stat.st_size, stat.st_mtime_ns)
    return files


def finished_project(root, packages):
    before = listing(root)
    try:
        table = read_json(root/'results/energy-table.json')
        return table, compare(table, root, read_json(DATA/'references/verify.json'),
                              read_json(DATA/'references/energy.json'), packages=packages)
    finally:
        if listing(root) != before:
            raise AssertionError('the finished project file listing changed')


@unittest.skipUnless(MANIFEST.is_file(), 'private finished-project manifest is unavailable')
class FinishedExamples(unittest.TestCase):
    def test_finished_examples_agree(self):
        try:
            packages = load_packages()
        except ValueError as exc:
            self.skipTest(str(exc))
        projects = read_json(MANIFEST)['projects']
        self.assertEqual(len(projects), 5)
        for name, root in projects.items():
            with self.subTest(project=name):
                table, result = finished_project(Path(root), packages)
                expected = {s['id'] for s in table['states'] if s['status'] == 'verified'
                            and '|' not in s['id'] and ' + ' not in s['id']}
                self.assertEqual({r['id'] for r in result['states'] if r['result'] == 'AGREE'}, expected)
                self.assertEqual(result['result'], 'AGREE')
