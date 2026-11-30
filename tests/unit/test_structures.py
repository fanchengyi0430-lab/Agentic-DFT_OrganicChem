import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

from agentdft.cli import main
from agentdft.conformers import organic_conformers,pair_candidates
from agentdft.conformers.screen import screen
from agentdft.depict import read_back,round_trip
from agentdft.intake import endpoint,survey,validate_reaction_mapping
from agentdft.io import digest,read_json
from tests import ROOT


def smiles(key, text, **extra):
    return dict(id=key,name=key,origin='user-described',source=dict(smiles=text),**extra)


def drawing(nodes,bonds):
    atoms = ''.join(f'<n id="{i}" Element="{z}" p="{x} {y}" {attrs}/>' for i,z,x,y,attrs in nodes)
    edges = ''.join(f'<b id="{k+20}" B="{a}" E="{b}" {attrs}/>' for k,(a,b,attrs) in enumerate(bonds))
    return f'<CDXML BondLength="20"><page><fragment id="10">{atoms}{edges}</fragment><t id="88"><s>model</s></t></page></CDXML>'


@unittest.skipUnless(importlib.util.find_spec('rdkit'),'RDKit structures extra is unavailable')
class StructureTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT/'.test-tmp'
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.file = self.dir/'drawing.cdxml'
        self.request = dict(id='test',name='model',origin='user-drawn',source=dict(cdxml=self.file.name,fragment=10))

    def command(self,*args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = main(['structures',*map(str,args)])
        self.assertEqual(status,0,out.getvalue())
        return json.loads(out.getvalue())['result']

    def test_ethylene_pilot_drawing_matches_the_coordinates_species(self):
        import runpy
        folder = ROOT/'examples/ethylene'
        runpy.run_path(str(folder/'make_drawing.py'))['main'](self.dir)
        self.assertEqual((self.dir/'ethylene.cdxml').read_bytes(),(folder/'ethylene.cdxml').read_bytes())
        shutil.copyfile(folder/'structures.json',self.dir/'structures.json')
        self.command('read','--request',self.dir/'structures.json','--output',self.dir/'readback')
        facts = read_json(self.dir/'readback/s1/facts.json')
        self.assertEqual((facts['formula'],facts['charge'],facts['multiplicity'],facts['isomeric_smiles']),('C2H4',0,1,'C=C'))
        expected, = read_json(folder/'plan.json')['species']
        model = facts['species']
        for k in ('id','atoms','charge','multiplicity'):
            self.assertEqual(model[k],expected[k])
        self.assertEqual(sorted(sorted(pair) for pair in model['bonds']),expected['bonds'])
        self.assertEqual([a['parent_map'] for a in facts['atoms'][2:]],[1,1,2,2])

    def test_preparation_projects_only_qualifying_xyz_and_records_exports(self):
        from agentdft.conformers import read_xyz
        from agentdft.conformers.symmetry import analyse
        ex = ROOT/'examples/diels-alder'
        out = self.dir/'prepared'
        self.command('prepare','--request',ex/'structures.json','--output',out)
        for path in (ex/'prepared').rglob('*'):
            if path.suffix in ('.sdf','.xyz'):
                self.assertEqual(path.read_bytes(),(out/path.relative_to(ex/'prepared')).read_bytes(),path.name)
        for key,order,kinds in [('eth',8,['C2','i','sigma']),('but',4,['C2','i','sigma']),('chx',2,['C2'])]:
            folder = out/key
            record = read_json(folder/'preparation.json')['symmetry']
            _,elements,xyz = read_xyz((folder/'seed.xyz').read_bytes())
            found = analyse(elements,xyz,1e-8)
            self.assertEqual(len(found.operations),order)
            self.assertLess(found.residual,1e-9)
            self.assertEqual(found.kinds,kinds)
            self.assertEqual((record['operations'],record['kinds']),(order,kinds))
            self.assertGreater(record['residual_before_angstrom'],1e-8)
            self.assertLess(record['residual_after_angstrom'],1e-9)
        request = read_json(ex/'structures.json')
        request['preparation'] = [dict(species='eth',export=[0])]
        shutil.copyfile(ex/'diels-alder.cdxml',self.dir/'diels-alder.cdxml')
        req = self.dir/'structures.json'
        req.write_text(json.dumps(request),encoding='utf8')
        self.command('prepare','--request',req,'--output',self.dir/'export')
        folder = self.dir/'export/eth'
        review = read_json(folder/'preparation.json')
        entry, = review['exports']
        self.assertEqual(entry['symmetry'],review['symmetry'])
        self.assertEqual((folder/entry['files']['xyz']).read_bytes(),(out/'eth/seed.xyz').read_bytes())

    def test_mirror_only_seed_preserves_force_field_xyz(self):
        from agentdft.conformers import read_xyz
        from agentdft.conformers.symmetry import analyse
        ex = ROOT/'examples/endo-exo'
        out = self.dir/'prepared'
        self.command('prepare','--request',ex/'structures.json','--output',out)
        raw = (out/'endo/seed.xyz').read_bytes()
        _,elements,xyz = read_xyz(raw)
        found = analyse(elements,xyz)
        self.assertEqual(found.kinds,['sigma'])
        self.assertGreater(found.residual,1e-8)
        self.assertEqual(raw,(ex/'prepared/endo/seed.xyz').read_bytes())
        self.assertNotIn('symmetry',read_json(out/'endo/preparation.json'))

    def test_wedge_cip_inventory_and_provenance(self):
        nodes = [(1,6,0,0,'AS="R"'),(2,9,20,0,''),(3,17,0,20,''),(4,35,-20,0,''),(5,53,0,-20,'')]
        data = drawing(nodes,[(1,2,'Display="WedgeBegin"'),(1,3,''),(1,4,''),(1,5,'')])
        self.file.write_text(data)
        _,facts = endpoint(self.request,self.dir)
        self.assertEqual(facts['expected_CIP'],{1:'R'})
        self.assertEqual(facts['atoms'][0]['source_node_id'],'1')
        self.assertEqual(facts['numbering'],'tool source order')
        self.assertIn('source_sha256',facts)
        self.file.write_text(data.replace('AS="R"','AS="S"'))
        with self.assertRaisesRegex(ValueError,'Drawn CIP'):
            endpoint(self.request,self.dir)
        self.file.write_text(data.replace('Display="WedgeBegin"','').replace('AS="R"',''))
        self.assertIn('Unspecified stereocentre',survey(self.file)['fragments'][0]['flags'])
        with self.assertRaisesRegex(ValueError,'inventory'):
            endpoint(smiles('bad','C',hydrogen_labels={'1':[2]}))
        with self.assertRaisesRegex(ValueError,'nonunique'):
            endpoint(smiles('bad','CO',atom_map={'1':1,'2':1}))

    def test_cdxml_double_bond_labels_and_guard(self):
        for label, y in [('E',-20),('Z',20)]:
            nodes = [(1,9,0,20,''),(2,6,20,0,''),(3,6,40,0,''),(4,9,60,y,'')]
            text = drawing(nodes,[(1,2,''),(2,3,f'Order="2" BS="{label}"'),(3,4,'')])
            self.file.write_text(text)
            m,facts = endpoint(self.request,self.dir)
            self.assertEqual(facts['double_bonds'][0]['label'],label)
            read_back(m,facts,self.dir,[])
            self.assertIn(label,(self.dir/'readback.svg').read_text())
            wrong = text.replace(f'BS="{label}"','BS="'+('Z' if label=='E' else 'E')+'"')
            self.file.write_text(wrong)
            with self.assertRaisesRegex(ValueError,'double-bond label disagrees'):
                endpoint(self.request,self.dir)
            self.assertTrue(any('double-bond label' in f for f in survey(self.file)['fragments'][0]['flags']))
        _, opposite = endpoint(smiles('opposite','F/C=C/F'))
        with self.assertRaisesRegex(ValueError,'round-trip'):
            read_back(m,opposite,self.dir,[])
        self.file.write_text(drawing([(1,6,0,0,''),(2,6,20,0,'')],[(1,2,'Order="2" BS="E"')]))
        self.assertTrue(endpoint(self.request,self.dir)[1]['warnings'])

    def test_survey_flags_objects_and_ion(self):
        for attrs,z,other,feature in [('',6,'Display="Dash"','guidance'),('NodeType="Nickname"',6,'','nickname'),
                                       ('',26,'','Metal')]:
            self.file.write_text(drawing([(1,z,0,0,attrs),(2,6,20,0,'')],[(1,2,other)]))
            result = self.command('survey','--cdxml',self.file)
            self.assertTrue(any(feature in f for f in result['fragments'][0]['flags']))
            self.assertTrue(any(o['text']=='model' for o in result['objects']))
            with self.assertRaises(ValueError):
                endpoint(self.request,self.dir)
        self.file.write_text(drawing([(1,17,0,0,'Charge="-1"')],[]))
        _,facts = endpoint(self.request,self.dir)
        self.assertEqual((facts['formula'],facts['charge'],facts['multiplicity']),('Cl-',-1,1))
        with self.assertRaisesRegex(ValueError,'Expected formula'):
            endpoint(dict(self.request,charge=0),self.dir)
        with self.assertRaisesRegex(ValueError,'Radical'):
            endpoint(smiles('radical','[CH3]'))

    def test_mapped_rearrangement_and_readback_command(self):
        react = smiles('ether','C=COCC=C',atom_map={str(i):i for i in range(1,7)})
        prod = smiles('aldehyde','O=CCCC=C',atom_map=dict(zip('123456',[3,2,1,6,5,4])))
        changes = [(3,4,1,0),(1,6,0,1),(1,2,2,1),(2,3,1,2),(4,5,1,2),(5,6,2,1)]
        step = dict(id='shift',reactants=['ether'],products=['aldehyde'],
                    changes=[dict(maps=[a,b],from_order=x,to_order=y) for a,b,x,y in changes])
        models = {r['id']:endpoint(r)[0] for r in [react,prod]}
        self.assertEqual(len(validate_reaction_mapping(models,step)['bond_changes']),6)
        with self.assertRaisesRegex(ValueError,'observed.*declared'):
            validate_reaction_mapping(models,dict(step,changes=step['changes'][:-1]))
        req = self.dir/'request.json'
        req.write_text(json.dumps(dict(species=[react,prod],steps=[step])))
        out = self.dir/'read'
        self.command('read','--request',req,'--output',out)
        readme = (out/'readback.md').read_text(encoding='utf8')
        self.assertLess(readme.index('## ether'),readme.index('## aldehyde'))
        order_changes = ['shift: 1–2: double to single', 'shift: 2–3: single to double',
                         'shift: 4–5: single to double', 'shift: 5–6: double to single']
        for r in (react,prod):
            folder = out/r['id']
            f = read_json(folder/'facts.json')
            self.assertEqual((f['formula'],f['round_trip_smiles'],f['origin']),('C5H8O',f['isomeric_smiles'],'user-described'))
            svg = (folder/'readback.svg').read_text(encoding='utf8')
            self.assertIn('<svg',svg)
            self.assertTrue(any('breaking' in p for p in f['changed_pairs']))
            self.assertTrue(any('forming' in p for p in f['changed_pairs']))
            self.assertEqual(f['bond_order_changes'], order_changes)
            section = readme.split('## '+r['id']+'\n')[1].split('## ')[0]
            expected = f['changed_pairs'] + order_changes
            self.assertEqual([s for s in section.splitlines() if s.startswith('- ')][:len(expected)],
                             ['- '+change for change in expected])
            tree = ET.fromstring(svg)
            self.assertTrue(tree.findall('.//{*}ellipse'))
            notes = ''.join(n.text or '' for n in tree.findall('.//{*}text[@class="note"]'))
            self.assertIn('breaking 3-4', notes)
            self.assertIn('forming 1-6', notes)
        with self.assertRaisesRegex(ValueError,'round-trip'):
            round_trip((out/'ether/readback.mol').read_text(),read_json(out/'aldehyde/facts.json')['isomeric_smiles'])

    def test_skeletal_readback_draws_hydrogens_charge_and_separate_map_annotations(self):
        species = smiles('model','C[C@H](O)[NH3+]',atom_map=dict(zip('1234',[11,17,23,29])))
        m,facts = endpoint(species)
        read_back(m,facts,self.dir,[])
        tree = ET.parse(self.dir/'readback.svg')
        labels = {}
        for node in tree.findall('.//{*}text'):
            key = node.get('class')
            labels[key] = labels.get(key, '') + (node.text or '')
        self.assertEqual({k:v for k,v in labels.items() if k.startswith('atom-')},
                         {'atom-2':'OH', 'atom-3':'NH3+'})
        for annotation in ('11', '17, '+facts['stereocentres'][0]['assignment'], '23', '29'):
            self.assertIn(annotation, labels['note'])
        round_trip((self.dir/'readback.mol').read_text(), facts['isomeric_smiles'])

    def test_reacting_hydrogen_is_present_in_redrawn_graph(self):
        m,facts = endpoint(smiles('water','O'))
        read_back(m,facts,self.dir,[('transfer',dict(maps=[1,2],from_order=1,to_order=0))])
        block = (self.dir/'readback.mol').read_text()
        self.assertEqual(int(block.splitlines()[3][:3]),2)
        self.assertIn(' H ',block)
        self.assertTrue(read_json(self.dir/'facts.json')['changed_pairs'])

    def test_chiral_preparation_export_and_screen(self):
        req = self.dir/'request.json'
        species = smiles('chiral','C[C@H](O)F')
        req.write_text(json.dumps(dict(species=[species],preparation=[dict(species='chiral',count=4)])))
        out = self.dir/'seeds'
        self.command('prepare','--request',req,'--output',out)
        folder = out/'chiral'
        review = read_json(folder/'preparation.json')
        self.assertEqual(review['organic_selection']['geometry']['independently_assigned_3D_CIP_by_map'],
                         {str(k):v for k,v in endpoint(species)[1]['expected_CIP'].items()})
        rows = [line.split() for line in (folder/'seed.xyz').read_text().splitlines()[2:]]
        for row in rows:
            for coord in row[1:]:
                self.assertRegex(coord,r'^-?\d+\.\d{10}$')
        xyz = [list(map(float,r[1:])) for r in rows]
        m,_ = endpoint(species)
        z = [a.GetAtomicNum() for a in m.GetAtoms()]
        seed = folder/'seed.sdf'
        inv = screen(seed,z,[[-x,y,z_] for x,y,z_ in xyz])
        self.assertEqual(inv['scientific_acceptance'], "requires the lead's review with the output and the atom map")
        self.assertTrue(inv['carbon_stereo_changes'])
        h = next(a for a in m.GetAtoms() if a.GetAtomicNum()==1 and a.GetNeighbors()[0].GetSymbol()=='O')
        xyz[h.GetIdx()] = [x+.02 for x in xyz[0]]
        bad = screen(seed,z,xyz)
        for key in ('expected_bonds_distance_flags','unexpected_short_nonbonded_contacts','hydrogen_parent_change_flags'):
            self.assertTrue(bad[key],key)
        self.assertFalse(bad['geometry_screen_pass'])
        scale = .529177210903
        fchk = self.dir/'sample.fchk'
        fchk.write_text(f'Atomic numbers I N= {len(z)}\n'+' '.join(map(str,z))+
                        f'\nCurrent cartesian coordinates R N= {3*len(z)}\n'+' '.join(str(v/scale) for point in xyz for v in point))
        self.assertFalse(self.command('screen','--seed',seed,'--fchk',fchk)['geometry_screen_pass'])
        log = self.dir/'sample.log'
        header = 'Standard orientation:\n-----\nCenter Atomic Atomic Coordinates\nNumber Number Type X Y Z\n-----\n'
        log.write_text(header+''.join(f'{i} {n} 0 {x} {y} {v}\n' for i,(n,(x,y,v)) in enumerate(zip(z,xyz),1))+'-----\n')
        self.assertFalse(self.command('screen','--seed',seed,'--log',log)['geometry_screen_pass'])

    def test_export_conformers_by_id_and_refuse_an_invalid_request(self):
        species = smiles('chain','CCCCC')
        job = dict(species='chain',count=12)
        req = self.dir/'request.json'
        req.write_text(json.dumps(dict(species=[species],preparation=[job])))
        original = self.dir/'original'
        self.command('prepare','--request',req,'--output',original)
        ranked = read_json(original/'chain/preparation.json')['candidates']
        self.assertGreaterEqual(len(ranked), 3)
        requested = [ranked[2]['conf_id'], ranked[0]['conf_id']]
        job['export'] = requested
        req.write_text(json.dumps(dict(species=[species],preparation=[job])))
        out = self.dir/'exported'
        self.command('prepare','--request',req,'--output',out)
        folder = out/'chain'
        review = read_json(folder/'preparation.json')
        self.assertEqual([row['conf_id'] for row in review['exports']],requested)
        for record, candidate in zip(review['exports'], [ranked[2],ranked[0]]):
            self.assertEqual({k:record[k] for k in candidate},candidate)
            for ext in ('xyz','sdf'):
                filename = f'candidate-{candidate["conf_id"]}.{ext}'
                self.assertEqual(record['files'][ext],filename)
                self.assertEqual(record['files'][ext+'_sha256'],digest((folder/filename).read_bytes()))
            self.assertLessEqual(record['files']['sdf_coordinate_rounding_max_A'],
                                 review['settings']['sdf_rounding_angstrom'])
        seed = (folder/'seed.xyz').read_bytes()
        self.assertEqual(seed,(original/'chain/seed.xyz').read_bytes())
        self.assertEqual(seed,(folder/f'candidate-{requested[1]}.xyz').read_bytes())
        self.assertNotEqual(seed,(folder/f'candidate-{requested[0]}.xyz').read_bytes())
        invalid = max(c['conf_id'] for c in ranked) + 10
        job['export'] = [requested[0],invalid]
        other = smiles('first','CC')
        req.write_text(json.dumps(dict(species=[other,species],preparation=[dict(species='first'),job])))
        refused = self.dir/'refused'
        error = io.StringIO()
        with contextlib.redirect_stdout(error):
            status = main(['structures','prepare','--request',str(req),'--output',str(refused)])
        self.assertEqual(status,1)
        self.assertIn(f'Cannot export conformer {invalid}',json.loads(error.getvalue())['error'])
        self.assertFalse(refused.exists())
        self.assertEqual(set(self.dir.iterdir()), {req,original,out})

    def test_tetrahedral_placement_retains_candidates(self):
        from agentdft.conformers import settings
        m,f = endpoint(smiles('donor','[NH4+]'))
        partner,_ = endpoint(smiles('anion','F[B-](Cl)(F)Cl',atom_map=dict(zip('12345',[11,10,12,13,14]))))
        organic,good,_ = organic_conformers(m,f,count=1)
        template = dict(center=10,ligands=[11,12,13,14],bond_length=1.6)
        valid,rejected = pair_candidates(organic,good,partner,template,2)
        rules = settings()
        self.assertEqual(len(valid)+len(rejected),len(rules['contact_distances_angstrom'])*rules['rotation_count'])
        self.assertTrue(valid)
        self.assertTrue(valid[0][2]['interfragment_clash_screen_pass'])
        self.assertEqual(valid[0][2]['donor_maps'],[1,2])


    def test_outputs_use_unix_line_endings_on_every_platform(self):
        req = self.dir/'request.json'
        req.write_text(json.dumps(dict(species=[smiles('ethanol','CCO')],
                                       preparation=[dict(species='ethanol',count=2)])))
        self.command('read','--request',req,'--output',self.dir/'read')
        self.command('prepare','--request',req,'--output',self.dir/'prepared')
        written = [p for folder in ('read','prepared') for p in (self.dir/folder).rglob('*') if p.is_file()]
        self.assertGreaterEqual(len(written),8)
        for path in written:
            self.assertNotIn(b'\r',path.read_bytes(),path.name)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows directory access lists')
    def test_structure_outputs_inherit_the_parent_acl(self):
        parent = self.dir.with_name(self.dir.name+'-outputs')
        parent.mkdir()
        self.addCleanup(shutil.rmtree,parent)
        req = self.dir/'request.json'
        req.write_text(json.dumps(dict(species=[smiles('ethanol','CCO')],preparation=[dict(species='ethanol',count=1)])))
        (parent/'control').mkdir()
        for action in ('read','prepare'):
            with self.subTest(action=action):
                self.command(action,'--request',req,'--output',parent/action)
                script = (f"$acl = Get-Acl -LiteralPath '{action}'; "
                          "$control = Get-Acl -LiteralPath control; "
                          "$acl.AreAccessRulesProtected; "
                          "$acl.GetSecurityDescriptorSddlForm('Access') -eq $control.GetSecurityDescriptorSddlForm('Access')")
                flags = subprocess.check_output(['powershell','-NoProfile','-NonInteractive','-Command',script],
                                                cwd=parent,text=True).splitlines()
                self.assertEqual(flags,['False','True'])


class OptionalImports(unittest.TestCase):
    def test_old_pinned_distance_settings(self):
        from agentdft.codes.gaussian16.distances import preparation_limits,set_distances
        legacy = dict(revision=0,target_tolerance_angstrom=1e-6,min_translated_contact_angstrom=1.2,
                      min_relaxed_contact_angstrom=1.4,max_relaxed_bond_change_angstrom=.05)
        current = preparation_limits()
        self.assertEqual({k:v for k,v in legacy.items() if k!='revision'},
                         {k:current[k] for k in legacy if k!='revision'})
        coords = set_distances([[0,0,0],[1,0,0]], [dict(pair=[1,2],target=.8)], dict(atoms=[2]), [], legacy)
        self.assertAlmostEqual(coords[1][0],.8)

    def test_cli_imports_without_chemistry_packages(self):
        script = ("import sys;sys.path.insert(0,'src');import agentdft.cli as cli;"
                  "import agentdft.conformers,agentdft.depict,agentdft.intake;cli.parser();"
                  "assert not {'rdkit','numpy','matplotlib'}.intersection(sys.modules)")
        subprocess.run([sys.executable,'-B','-c',script],cwd=ROOT,check=True)
