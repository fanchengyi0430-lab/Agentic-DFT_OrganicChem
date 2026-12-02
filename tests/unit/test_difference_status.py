import unittest

from agentdft.energy.pathway import _difference_status


def case(closed=False, closed_states=()):
    step = dict(id='step', reactant='a', product='b', planned_ts='ts', status='unresolved', missing_states=['ts', 'end'],
                energy_reference=dict(reactant=dict(irc_end=None), product=dict(irc_end=None)))
    if closed:
        step['closed'] = True
    states = dict(a=dict(g=-1.0), b=dict(g=-2.0), ts=dict(g=None, small_job='ts'), end=dict(g=None, small_job='end_min'))
    row = {'name': 'end_vs_a', 'from': 'a', 'to': 'end', 'states_used': None}
    _difference_status([row], [step], states, {}, closed_states)
    return row


class DifferenceStatus(unittest.TestCase):
    def test_blank_row_is_awaited_while_the_branch_is_open(self):
        row = case()
        self.assertEqual(row['status'], 'awaiting states')
        self.assertNotIn('unresolved_steps', row)

    def test_blank_row_of_a_closed_step_is_unresolved(self):
        row = case(closed=True)
        self.assertEqual((row['status'], row['unresolved_steps']), ('unresolved', ['step']))

    def test_blank_row_behind_a_closed_job_is_unresolved(self):
        row = case(closed_states=['end'])
        self.assertEqual(row['status'], 'unresolved')
        self.assertNotIn('unresolved_steps', row)

    def test_closed_state_elsewhere_leaves_the_row_awaited(self):
        self.assertEqual(case(closed_states=['other'])['status'], 'awaiting states')


if __name__ == '__main__':
    unittest.main()
