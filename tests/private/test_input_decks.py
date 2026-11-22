"""Compare submitted inputs literally and under the recorded equivalence rules."""
import hashlib
import json
import re
from decimal import Decimal
import unittest
from pathlib import Path
from agentdft.codes.gaussian16.inputs import final_input_rows, make_input, route_for, xyz_rows
from agentdft.codes.gaussian16.parser import extract
from agentdft.controller.recovery import modify_route
from agentdft.io import DATA, read_json
from tests.private.test_regression import FIXTURES

INDEX = FIXTURES / 'input-decks.json'


def checked(source):
    raw = Path(source['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != source['sha256']:
        raise ValueError('private input evidence changed')
    return raw


def sections(raw):
    # Git and Gaussian packages can carry different newline conventions.
    blocks = raw.decode('ascii').replace('\r\n','\n').rstrip('\n').split('\n\n')
    header = blocks[0].split('\n')
    route_start = next(i for i, line in enumerate(header) if line.startswith('#'))
    route = '\n'.join(header[route_start:])
    return dict(route=route, molecule=blocks[2] if len(blocks)>2 else '', frozen=blocks[3:])


def rendered_sections(case):
    job, plan = case['job'], case['plan']
    protocol = read_json(DATA / 'references/protocols' / (plan['protocol_id']+'.json'))
    route = route_for(job,protocol,plan)
    if case.get('route_change'):
        table = read_json(DATA/'references/recovery.json')['routes']
        route = modify_route(route,case['route_change'],table,job['input'].get('direction'))
    rows = None
    src = case.get('coordinates')
    if src:
        raw = checked(src)
        if src['format'] == 'xyz':
            rows = xyz_rows(raw)
        elif src['frame'] == 'last':
            rows = final_input_rows(raw)
        else:
            rows = extract(raw, src['frame'])
    raw = make_input(job,plan,protocol,roles=job.get('roles',{}),rows=rows,
                     route=route,from_file=job['input']['type']=='file')
    return sections(raw)


def differences(case):
    want, made = sections(checked(case['deck'])), rendered_sections(case)
    return [k for k in want if want[k] != made[k]]


def normalized_route(route):
    route = re.sub(r'\([^()]*\)', lambda group: ''.join(group[0].split()), route.lower())
    words = re.sub(r'(?<!\S)#p\b', '#', route).split()
    normalized = []
    for word in words:
        if word == 'sp':
            continue
        word = re.sub(r'\b(maxcycles?)=\d+\b', r'\1=*', word)
        key, group, options = word.partition('=(')
        if group and options.endswith(')'):
            word = key + group + ','.join(sorted(options[:-1].split(','))) + ')'
        normalized.append(word)
    return normalized


def equivalence(want, made):
    delta = {}
    left, right = normalized_route(want['route']), normalized_route(made['route'])
    if left != right:
        delta['route'] = [left, right]
    a, b = (s['molecule'].splitlines() for s in (want, made))
    coordinates = []
    if len(a) != len(b) or [s.split() for s in a[:1]] != [s.split() for s in b[:1]]:
        delta['state_or_atom_count'] = True
    for i, (x, y) in enumerate(zip(a[1:], b[1:]), 1):
        x, y = x.split(), y.split()
        if x[0] != y[0] or len(x) != 4 or len(y) != 4:
            delta['atom_order_or_columns'] = True
            continue
        for axis in range(1, 4):
            if abs(Decimal(x[axis]) - Decimal(y[axis])) > Decimal('5e-7'):
                coordinates.append([i, axis, str(Decimal(x[axis]).normalize()), str(Decimal(y[axis]).normalize())])
    if coordinates:
        delta['coordinates'] = hashlib.sha256(json.dumps(coordinates).encode()).hexdigest()
    def records(section):
        return sorted({' '.join(row.split()) for block in section for row in block.splitlines()})
    left, right = records(want['frozen']), records(made['frozen'])
    if left != right:
        delta['modredundant'] = [left, right]
    return delta


def load_tests(loader, tests, pattern):
    def check(case):
        def run():
            if 'not_run' in case:
                raise unittest.SkipTest(case['not_run'])
            actual = equivalence(sections(checked(case['deck'])), rendered_sections(case))
            recorded = case.get('expected_difference', {})
            if recorded:
                fields = {'historical_irc_options': {'route'}, 'historical_irc_extremum': {'coordinates'},
                          'historical_target_freeze': {'coordinates','modredundant'}}
                unittest.TestCase().assertTrue(recorded['cause'])
                unittest.TestCase().assertEqual(set(actual), fields[recorded['class']])
            unittest.TestCase().assertEqual(actual, recorded.get('delta', {}))
        return unittest.FunctionTestCase(run,description='Submitted deck ' + str(case['case']))
    if not INDEX.is_file():
        return unittest.TestSuite([check(dict(case=0,not_run='Private input-decks.json is unavailable.'))])
    return unittest.TestSuite(check(case) for case in read_json(INDEX))
