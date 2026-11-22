"""Replay absolute and relative thermochemistry against private recorded tables."""
from functools import lru_cache
import csv
import hashlib
import math
import unittest
from pathlib import Path

from agentdft.codes.gaussian16.parser import H2K, parse
from agentdft.energy.pathway import difference, effective_barrier, resolve, state_energy
from agentdft.io import DATA, read_json
from tests.private.test_regression import FIXTURES

INDEX = FIXTURES / 'energies.json'


@lru_cache(maxsize=None)
def observation(path, expected_hash):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError('energy log differs from the indexed evidence')
    step = parse(raw)[-1]
    return {k:step[k] for k in ('energy','thermal','frequencies','geometry','state') if k in step}


def independent_composite(small, large, rules):
    """Recompute the oscillator/rotor entropy in SI per molecule and convert to hartree."""
    kb, h, c, hartree = 1.380649e-23, 6.62607015e-34, 2.99792458e10, 4.3597447222071e-18
    thermal = small['thermal']
    temperature = thermal['temperature_k']
    mean = rules['average_moment_kg_m2']
    entropy = []
    for frequency in small['frequencies']:
        if frequency <= 0:
            continue
        x = h*c*frequency/(kb*temperature)
        oscillator = kb*(x/math.expm1(x)-math.log1p(-math.exp(-x)))
        inertia = h/(8*math.pi**2*c*frequency)
        rotor = kb*(0.5+0.5*math.log(8*math.pi**3*(inertia*mean/(inertia+mean))*kb*temperature/h**2))
        weight = 1/(1+(rules['reference_frequency_cm1']/frequency)**4)
        entropy.append((1-weight)*(rotor-oscillator))
    g = large['energy'] + thermal['gibbs_correction']
    return dict(e=large['energy'], h=large['energy']+thermal['enthalpy_correction'],
                g=g, gq=g-temperature*math.fsum(entropy)/hartree)


def private_tables(group):
    for path, fingerprint in group['source_digests'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != fingerprint:
            raise ValueError('recorded energy table fingerprint differs')
    def records(field):
        with (FIXTURES / group[field]).open(encoding='utf8', newline='') as stream:
            return list(csv.DictReader(stream))
    state_rows = records('states_file')
    unittest.TestCase().assertCountEqual([r['state'] for r in state_rows], group['states'])
    for item in state_rows:
        binding = group['states'][item['state']]
        for field, column in [('small', 'small_job'), ('sp', 'sp_job')]:
            if item[column] != binding.get(field, {}).get('path', ''):
                raise ValueError('energy state source differs from its evidence')
    difference_rows = records('differences_file')
    unittest.TestCase().assertCountEqual([int(r['row']) for r in difference_rows],
        [i for i,r in enumerate(group['rows'], 1) if 'absolute' not in r and 'effective' not in r])
    for item in difference_rows:
        row = group['rows'][int(item['row'])-1]
        if item['name'] != row['name']:
            raise ValueError('energy difference name differs from the recorded row')
        row.update({k:item[k] for k in ('from', 'to')})
    return group


def assemble_case(group, historical=False):
    rules = read_json(DATA/'references/energy.json')
    states = {}
    for name, binding in group['states'].items():
        state = dict(g=None, atoms=binding['atoms'], charge=binding['charge'])
        if all(k in binding and (historical or binding[k]['qualification'] == 'PASS') for k in ('small','sp')):
            small, sp = [observation(binding[k]['path'],binding[k]['sha256']) for k in ('small','sp')]
            state.update(state_energy(small, sp, group['temperature'], group['pressure'], rules))
            for field,value in independent_composite(small, sp, rules).items():
                unittest.TestCase().assertLessEqual(abs(state[field]-value)*H2K, 0.01)
            state.update(e_small=small['energy'], hcorr=small['thermal']['enthalpy_correction'],
                         gcorr=small['thermal']['gibbs_correction'])
        states[name] = state
    return states


def measure(states, row, temperature):
    if 'effective' in row:
        return effective_barrier(states,row['effective'],temperature)
    if 'absolute' in row:
        return states[row['absolute']]
    result = difference(states, row)
    if row.get('small_reference'):
        a, b = resolve(states,row['from']), resolve(states,row['to'])
        result['small_delta_g'] = ((sum(states[k]['small_g'] for k in b)-sum(states[k]['small_g'] for k in a))*H2K
                                   if a and b else None)
    if 'delta_gcorr' in row['expected']:
        result['delta_gcorr'] = None if result['delta_e'] is None else result['delta_g'] - result['delta_e']
    return result


def mismatches(states, row, temperature):
    result = measure(states,row,temperature)
    bad = []
    for key,want in row['expected'].items():
        got = result.get(key)
        scale = H2K if 'absolute' in row else 1
        if (want is None) != (got is None) or (want is not None and abs(got-want)*scale > 0.01):
            bad.append((key,want,got))
    return bad


def load_tests(loader, tests, pattern):
    if not INDEX.exists():
        def unavailable():
            raise unittest.SkipTest('Private energy index is unavailable.')
        return unittest.TestSuite([unittest.FunctionTestCase(unavailable)])
    suite = unittest.TestSuite()
    for group in read_json(INDEX):
        private_tables(group)
        @lru_cache(maxsize=2)
        def snapshot(historical=False, g=group):
            return assemble_case(g, historical)
        for n,row in enumerate(group['rows'],1):
            def check(r=row, build=snapshot, t=group['temperature']):
                check = unittest.TestCase()
                known = r.get('qualification_difference')
                bad = mismatches(build(), r, t)
                if not known:
                    check.assertEqual(bad, [])
                    return
                check.assertCountEqual(bad, [(key, r['expected'][key], None) for key in known['blank_fields']])
                historic = dict(r)
                if known['class'] == 'unqualified_frequency':
                    check.assertIsNone(build()[known['state']]['g'])
                    check.assertIsNotNone(build(True)[known['state']]['g'])
                elif known['class'] == 'incomplete_alternatives':
                    absent = known['absent_candidate']
                    check.assertNotIn(absent, build())
                    historic['from'] = '|'.join(k for k in r['from'].split('|') if k != absent)
                else:
                    check.fail('unknown energy discrepancy class')
                check.assertEqual(mismatches(build(True), historic, t), [])
            suite.addTest(unittest.FunctionTestCase(check,description=f"Recorded energy group {group['id']} row {n}"))
    return suite
