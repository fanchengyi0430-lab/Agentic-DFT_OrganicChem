"""Replay frozen structure records, with chemistry and rounding checked separately."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from agentdft.io import digest,read_json
from agentdft.intake import survey
from agentdft.intake.commands import structure_set
from tests import ROOT

FIXTURE = ROOT/'private-fixtures/structures'


def subrecord(record, keys):
    for key in keys:
        record = record[key]
    return record


def serial(record):
    return json.loads(json.dumps(record))


def compare(test, actual, expected):
    if isinstance(expected,dict):
        test.assertEqual(set(actual),set(expected))
        for key,v in expected.items():
            with test.subTest(field=key):
                compare(test,actual[key],v)
    elif isinstance(expected,list):
        test.assertEqual(len(actual),len(expected))
        for a,b in zip(actual,expected):
            compare(test,a,b)
    elif isinstance(expected,float):
        test.assertAlmostEqual(actual,expected,delta=1e-6)
    else:
        test.assertEqual(actual,expected)


def preparation(root, spec, entry, models, records, job):
    from agentdft.conformers import prepare_3d
    folder = root/entry['species']
    folder.mkdir()
    prepare_3d(job,models,records,folder)
    new = read_json(folder/'preparation.json')
    old = subrecord(read_json(FIXTURE/entry['review']),entry['keys'])
    check = unittest.TestCase()
    stats = dict(coordinates=[],energies=[])
    if 'embedding' in old:
        check.assertEqual(new['embedding'],old['embedding'])
        candidates = old[entry['candidate_key']]
        compare(check,new['candidates'],candidates)
        check.assertEqual((folder/'organic-candidates.sdf').read_bytes().count(b'$$$$'),new['embedding']['embedded'])
        if 'candidate_count' in old:
            check.assertEqual(len(new['candidates']),old['candidate_count'])
        compare(check,new['organic_selection'],old.get('selected',candidates[0]))
        stats['energies'] = [a['MMFF94_energy_kcal_mol']==b['MMFF94_energy_kcal_mol'] for a,b in zip(new['candidates'],candidates)]
    for key in ('atom_count','atoms','formula','charge','multiplicity','electron_count'):
        if key in old:
            check.assertEqual(new[key],old[key])
    if 'geometry' in old:
        compare(check,new['geometry'],old['geometry'])
    if 'double_bond_stereo_3D' in old:
        check.assertEqual(new['double_bond_stereo_3D'],old['double_bond_stereo_3D'])
    if 'placements' in entry:
        source = subrecord(old,entry['placements']['keys'])
        check.assertEqual(new['valid_placements'],source[entry['placements']['count']])
        check.assertEqual((folder/'placement-candidates.sdf').read_bytes().count(b'$$$$'),
                          new['valid_placements']+new['rejected_placements'])
        translated = {spec['placement_names'].get(k,k):v for k,v in new['selection'].items()}
        compare(check,translated,source['selection'])
        compare(check,new['geometry'],source['geometry'])
        compare(check,new['selected']['sdf_coordinate_rounding_max_A'],source['files']['sdf_coordinate_rounding_max_A'])
    for stem, ref in entry['seeds'].items():
        a,b = [(p.read_text().splitlines()[2:]) for p in [folder/(stem+'.xyz'),FIXTURE/ref]]
        check.assertEqual(len(a),len(b))
        stats['coordinates'].append(a==b)
        for left,right in zip(a,b):
            x,y = left.split(), right.split()
            check.assertEqual(x[0],y[0])
            compare(check,list(map(float,x[1:])),list(map(float,y[1:])))
    return stats


def load_tests(loader, tests, pattern):
    if not FIXTURE.is_dir() or importlib.util.find_spec('rdkit') is None:
        def unavailable():
            raise unittest.SkipTest('Private structure fixtures and the RDKit structures extra are required')
        return unittest.TestSuite([unittest.FunctionTestCase(unavailable)])
    index = read_json(FIXTURE/'regression.json')
    requests = read_json(FIXTURE/'requests.json')
    models,records,steps = structure_set(requests,FIXTURE)
    mapped = read_json(FIXTURE/index['intake'])
    test = unittest.TestCase()
    suite = unittest.TestSuite()
    def add(name,fn):
        suite.addTest(unittest.FunctionTestCase(fn,description=name))
    for n,(k,want) in enumerate(mapped['species'].items(),1):
        def atoms(key=k,expected=want):
            actual = serial(records[key])
            test.assertEqual({k:actual[k] for k in expected},expected)
        add(f'Mapped species {n}',atoms)
    for i,expected in enumerate(mapped['reaction_changes']):
        add(f'Mapped step {i+1}',lambda i=i,e=expected:test.assertEqual(steps[i],e))
    for doc in read_json(FIXTURE/index['survey'])['source_records']:
        actual = survey(FIXTURE/'drawings'/doc['file'])
        parsed = {int(row['fragment_id']):row for row in actual['fragments']}
        for expected in doc['molecules']:
            def check_fragment(a=parsed[expected['fragment_id']],e=expected):
                for key in ('formula','charge','isomeric_smiles','properties','stereocentres'):
                    test.assertEqual(a[key],e[key],key)
            add('Surveyed fragment '+str(expected['fragment_id']),check_fragment)
    for n,(entry,job) in enumerate(zip(index['prep'],requests['preparation'],strict=True),1):
        def replay(e=entry,j=job):
            scratch = ROOT/'.test-tmp'
            scratch.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=scratch) as tmp:
                preparation(Path(tmp),index,e,models,records,j)
        add('Prepared structure '+str(n),replay)
    for n,case in enumerate(index['screens'],1):
        def check_screen(c=case):
            from agentdft.conformers.screen import screen,read_fchk
            folder = FIXTURE/'screens'/c['case']
            seed, checkpoint = folder/'seed.sdf',folder/'job.fchk'
            for path,key in [(seed,'seed_sdf_sha256'),(checkpoint,'fchk_sha256')]:
                test.assertEqual(digest(path.read_bytes()),c[key])
            got = screen(seed,*read_fchk(checkpoint),requests['report_pairs'])
            source = folder/'recorded-screen.json'
            test.assertEqual(digest(source.read_bytes()),c['recorded_sha256'])
            want = read_json(source)
            want = {k:v for k,v in want.items() if not k.endswith('sha256')}
            got.pop('seed_sdf_sha256')
            test.assertEqual(set(want)-set(got),set(c.get('outside_screen',{})))
            expected = {k:v for k,v in want.items() if k not in c.get('outside_screen',{})}
            test.assertEqual(got.keys(),expected.keys())
            differences = {k:(value,got[k]) for k,value in expected.items() if value != got[k]}
            wording = index['screen_wording_difference']
            test.assertEqual(wording['field'],'scientific_acceptance')
            test.assertTrue(wording['cause'].strip())
            test.assertEqual(differences,{wording['field']:(wording['recorded'],wording['current'])})
        add('Recorded geometry screen '+str(n),check_screen)
    return suite
