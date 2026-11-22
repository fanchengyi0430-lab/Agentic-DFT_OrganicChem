import unittest
from agentdft.graph import compile_graph, readiness
from agentdft.io import EXAMPLE, read_json


class JobGraphTests(unittest.TestCase):
    def test_readiness(self):
        plan = read_json(EXAMPLE / 'plan.json')
        job = plan['jobs']['single_point']
        job.update(reviewer_checkpoint=True, run_if=dict(job='minimum', key='selected', equals=True))
        jobs = compile_graph(plan)
        records, reviewed = {}, set()
        check = lambda left: readiness(jobs, 'single_point', records, reviewed, left, 10)
        self.assertEqual(check(10), 'parent not qualified')
        records['minimum'] = dict(passed=True)
        self.assertEqual(check(10), 'waiting for run-if evidence')
        records['minimum']['measurements'] = dict(selected=False)
        self.assertEqual(check(10), 'skipped')
        records['minimum']['measurements']['selected'] = True
        self.assertEqual(check(10), 'waiting for reviewer checkpoint')
        reviewed.add('single_point')
        self.assertEqual(check(9), 'full reservation exceeds cap')
        self.assertEqual(check(10), 'ready')
        records['single_point'] = dict(count=3, retry=True)
        self.assertEqual(check(10), 'attempt limit reached')
        job['watch_submit'] = 'false'
        with self.assertRaisesRegex(ValueError, 'booleans'):
            compile_graph(plan)
        job['watch_submit'] = False
        job['on_pass'] = ['minimum']
        with self.assertRaises(ValueError):
            compile_graph(plan)
