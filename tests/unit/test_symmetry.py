import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from agentdft.conformers import read_xyz,write_xyz
from agentdft.io import DATA,digest,read_json
from agentdft.project import check_plan,initialize
from agentdft import cli


@unittest.skipUnless(importlib.util.find_spec('numpy'),'requires NumPy')
class Symmetry(unittest.TestCase):
    def test_conformer_specific_symmetry_and_printed_free_energy(self):
        import math
        import numpy as np
        from agentdft.codes.gaussian16.inputs import xyz_rows
        from agentdft.conformers.symmetry import analyse,rotational_number
        from agentdft.energy.pathway import R_KCAL,state_energy
        rows = xyz_rows((DATA/'examples/diels-alder/chx_c1.xyz').read_bytes())
        elements = [r[0] for r in rows]
        x = np.array([r[1:] for r in rows],dtype=float)
        # Keep one half of the ring. Reflect it through the bisector of the
        # double bond to build a mirror-symmetric boat-like comparison geometry.
        twofold, = [op for op in analyse(elements,x).operations if op.kind=='C2']
        origin = (x[1]+x[2])/2
        normal = (x[1]-x[2])/np.linalg.norm(x[1]-x[2])
        boat = x.copy()
        for i,j in enumerate(twofold.permutation):
            if (x[i]-origin) @ normal > 0:
                boat[j] = x[i]-2*((x[i]-origin) @ normal)*normal
        def energy(coords, printed):
            thermal = dict(symmetry_number=printed,enthalpy_correction=.1,gibbs_correction=.01,
                           temperature_k=300,pressure_atm=1)
            small = dict(geometry=[[e,*r] for e,r in zip(elements,coords)],energy=-20,thermal=thermal,frequencies=[100])
            return state_energy(small,small,300,1,read_json(DATA/'references/energy.json'),expected_symmetry=2)
        chair = energy(x,2)
        self.assertEqual(chair['geometry_symmetry_number'],2)
        self.assertFalse(chair['warnings'] or chair.get('notes'))
        end = energy(boat,1)
        self.assertEqual(end['geometry_symmetry_number'],1)
        self.assertFalse(end['warnings'])
        self.assertIn('lower rotational symmetry',end['notes'][0])
        missed = energy(x,1)
        warning, = missed['warnings']
        self.assertEqual(warning['code'],'symmetry_number_differs')
        self.assertAlmostEqual(warning['rt_log_ratio_kcal'],R_KCAL*300*math.log(2))
        self.assertEqual(missed['g'],chair['g'])
        for element,expected in [('Cl',2),('F',1)]:
            self.assertEqual(rotational_number([['Cl',0,0,0],[element,1,0,0]]),expected)

    def test_rotated_noisy_molecules_and_products_on_written_numbers(self):
        import numpy as np
        from agentdft.conformers.symmetry import analyse,make_exact
        structures = []
        for path,order in [('ethylene/ethylene',8),('ion-pair/nme4',24),('ion-pair/mebr',6),('ion-pair/nme4cl',6)]:
            _,elements,x = read_xyz((DATA/'examples'/(path+'.xyz')).read_bytes())
            structures.append((path,elements,np.array(x),order))
        theta = np.arange(6)*np.pi/3
        ring = np.column_stack((np.cos(theta),np.sin(theta),np.zeros(6)))
        structures.append(('benzene',['C']*6+['H']*6,np.vstack((1.40*ring,2.48*ring)),24))
        for name,elements,axis in [('CO2',['O','C','O'],[-1.16,0,1.16]),('acetylene',['H','C','C','H'],[-1.66,-.6,.6,1.66])]:
            structures.append((name,elements,np.outer(axis,[1.,0.,0.]),24))
        rng = np.random.default_rng(317)
        rotation,_ = np.linalg.qr(rng.normal(size=(3,3)))
        for name,elements,x,order in structures:
            with self.subTest(name=name):
                noisy = x @ rotation+[3,-4,2]+rng.uniform(-5e-6,5e-6,x.shape)
                original = analyse(elements,noisy)
                self.assertEqual(len(analyse(elements,x).operations),order)
                self.assertEqual(len(original.operations),order)
                exact,record = make_exact(elements,noisy)
                self.assertIsNotNone(exact,record)
                self.assertEqual(record['operations'],order)
                self.assertEqual(record['kinds'],original.kinds)
                self.assertLess(record['residual_after_angstrom'],1e-9)
                self.assertLess(record['largest_shift_angstrom'],2e-5)
                self.assertLess(np.linalg.norm(noisy-exact,axis=1).max(),2e-5)
                self.assertTrue(np.array_equal(exact,np.round(exact,10)))
                fresh = analyse(elements,exact,1e-8)
                self.assertLess(np.linalg.norm(original.centre-fresh.centre),1e-10)
                self.assertEqual(len(fresh.operations),order)
                self.assertEqual(fresh.kinds,original.kinds)
                self.assertEqual({(op.sign,tuple(op.permutation)) for op in fresh.operations},
                                 {(op.sign,tuple(op.permutation)) for op in original.operations})
                written = exact-fresh.centre
                if name in ('CO2','acetylene'):
                    self.assertLess(np.linalg.svd(written,compute_uv=False)[1],1e-9)
                for op in fresh.operations:
                    p = op.permutation
                    self.assertEqual(sorted(p),list(range(len(x))))
                    self.assertEqual(list(np.array(elements)[p]),elements)
                    self.assertLess(np.max(abs(op.matrix.T @ op.matrix-np.eye(3))),1e-12)
                    for other in fresh.operations:
                        delta = written @ op.matrix @ other.matrix-written[other.permutation[p]]
                        self.assertLess(np.linalg.norm(delta,axis=1).max(),1e-9)

    def test_fivefold_face_axes_of_c60(self):
        import numpy as np
        from agentdft.conformers.symmetry import analyse
        phi = (1+np.sqrt(5))/2
        vertices = np.array([np.roll([0,a,b*phi],k) for a in (1,-1) for b in (1,-1) for k in range(3)])
        i,j = np.where(np.isclose(np.linalg.norm(vertices[:,None]-vertices,axis=2),2))
        x = (2*vertices[i]+vertices[j])/3+np.random.default_rng(317).uniform(-5e-6,5e-6,(60,3))
        found = analyse(['C']*60,x)
        self.assertEqual(len(found.operations),120)
        self.assertIn('C5',found.kinds)

    def test_identity_displacement_and_projection_limits(self):
        import numpy as np
        from agentdft.conformers.symmetry import analyse,make_exact
        self.assertEqual(len(analyse(['Cl'],[[2,3,4]]).operations),1)
        _,elements,x = read_xyz((DATA/'examples/ts-pilot/ave_c1.xyz').read_bytes())
        self.assertIsNone(make_exact(elements,x)[0])
        _,elements,x = read_xyz((DATA/'examples/ethylene/ethylene.xyz').read_bytes())
        noise = np.random.default_rng(57).uniform(-1,1,(6,3))
        self.assertIsNone(make_exact(elements,x+noise*.02)[0])
        y,reason = make_exact(elements,x+noise*5e-6,max_shift=1e-8)
        self.assertIsNone(y)
        self.assertIn('move an atom',reason)
        theta = 2*np.pi*np.arange(31)/31
        ring = np.column_stack((np.cos(theta),np.sin(theta),np.zeros(31)))
        y,reason = make_exact(['C']*31,ring)
        self.assertIsNone(y)
        self.assertIn('120',reason)

    def test_command_and_plan_warning(self):
        import numpy as np
        from agentdft.conformers.symmetry import analyse
        scratch = DATA/'.test-tmp'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            folder = Path(tmp)/'example'
            shutil.copytree(DATA/'examples/diels-alder',folder)
            source = folder/'eth.xyz'
            _,elements,x = read_xyz(source.read_bytes())
            source.unlink()
            write_xyz(source,'ethylene at 298 K — Å',elements,x+np.random.default_rng(31).uniform(-3e-6,3e-6,(6,3)))
            _,_,xyz = read_xyz(source.read_bytes())
            residual = analyse(elements,xyz).residual
            warning = (f'eth: the starting geometry eth.xyz has 8 symmetry operations to within {residual:.0e} Å '
                       "but is not exactly symmetric. Gaussian's symmetry step can fail on such a structure. "
                       'Make it exact with dft structures symmetrize.')
            checked = check_plan(folder/'plan.json',folder/'rehearsal-site.toml')
            self.assertTrue(checked['ok'])
            self.assertEqual(checked['warnings'],[warning])
            initialized = initialize(Path(tmp)/'project',folder/'rehearsal-site.toml',plan_path=folder/'plan.json')
            self.assertEqual(initialized['warnings'],[warning])
            # An installation without the structures extra still checks the plan.
            result = subprocess.run([sys.executable,'-S','-B',str(DATA/'dft'),'plan','check','--file',str(folder/'plan.json')],
                                    capture_output=True,check=True)
            self.assertNotIn(b'symmetry operations',result.stdout)
            out = folder/'exact.xyz'
            def command(path,tol):
                return cli.dispatch(cli.parser().parse_args(['structures','symmetrize','--xyz',str(path),'--output',str(out),
                                                             '--tolerance',str(tol)]))
            record = command(source,.005)
            comment,els,pos = read_xyz(out.read_bytes())
            self.assertEqual(comment,'ethylene at 298 K — Å')
            self.assertEqual(record['input_sha256'],digest(source.read_bytes()))
            self.assertEqual(record['output_sha256'],digest(out.read_bytes()))
            self.assertEqual(record['operations'],8)
            self.assertLess(analyse(els,pos,1e-8).residual,1e-9)
            with self.assertRaisesRegex(FileExistsError, r'^exact\.xyz already exists\. The output file is never overwritten\.$'):
                command(source,.005)
            self.assertEqual(record['output_sha256'],digest(out.read_bytes()))
            out.unlink()
            with self.assertRaisesRegex(ValueError,'no symmetry within 1e-08 Å; the file was not changed'):
                command(DATA/'examples/ts-pilot/ave_c1.xyz',1e-8)
            self.assertFalse(out.exists())
            self.assertEqual(command(folder/'chx_c1.xyz',.005)['operations'],2)
            out.unlink()
            distorted = folder/'displaced.xyz'
            write_xyz(distorted,'displaced ethylene',elements,x+np.random.default_rng(57).uniform(-.02,.02,(6,3)))
            with self.assertRaisesRegex(ValueError,'move an atom'):
                command(distorted,.06)
            self.assertFalse(out.exists())

    def test_example_plan_warnings(self):
        ceiling = ': no resource ceiling above the planned request, so this job cannot be repeated with more time or memory.'
        for name in ('diels-alder','endo-exo','ts-pilot','radical-closure','ion-pair'):
            with self.subTest(name=name):
                folder = DATA/'examples'/name
                checked = check_plan(folder/'plan.json')
                jobs = ('guess','ts','irc_f','irc_r','ave_irc_min','pent_irc_min') if name=='ts-pilot' else ()
                self.assertTrue(checked['ok'])
                self.assertEqual(checked['warnings'],[j+ceiling for j in jobs])

    def test_plan_warns_for_twofold_axis_and_accepts_mirror_plane(self):
        import numpy as np
        from agentdft.conformers.symmetry import analyse
        scratch = DATA/'.test-tmp'
        scratch.mkdir(exist_ok=True)
        rng = np.random.default_rng(317)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            folder = Path(tmp)/'example'
            shutil.copytree(DATA/'examples/diels-alder',folder)
            for name,kinds in [('ts_guess',['sigma']),('chx_c1',['C2'])]:
                path = folder/(name+'.xyz')
                comment,elements,xyz = read_xyz(path.read_bytes())
                path.unlink()
                write_xyz(path,comment,elements,xyz+rng.uniform(-3e-6,3e-6,(len(xyz),3)))
                _,_,written = read_xyz(path.read_bytes())
                found = analyse(elements,written)
                self.assertEqual(found.kinds,kinds)
                self.assertGreater(found.residual,1e-8)
                checked = check_plan(folder/'plan.json')
                self.assertTrue(checked['ok'])
                expected = ([] if name=='ts_guess' else
                            [f'chx_c1: the starting geometry chx_c1.xyz has 2 symmetry operations to within {found.residual:.0e} Å '
                             "but is not exactly symmetric. Gaussian's symmetry step can fail on such a structure. "
                             'Make it exact with dft structures symmetrize.'])
                self.assertEqual(checked['warnings'],expected)

    def test_inversion_alone_does_not_trigger_preparation(self):
        import numpy as np
        from agentdft.conformers.symmetry import analyse,needs_symmetrization
        positions = np.array([[1.,0,0],[.6,1.2,0],[.3,-.7,1.6]])
        xyz = np.vstack((positions,-positions))+np.random.default_rng(31).uniform(-3e-6,3e-6,(6,3))
        found = analyse(['C','N','O']*2,xyz)
        self.assertEqual(found.kinds,['i'])
        self.assertGreater(found.residual,1e-8)
        self.assertFalse(needs_symmetrization(found))
