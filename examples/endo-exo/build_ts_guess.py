"""Build the synchronous frozen-distance starting structure for each approach from the prepared reactants.

Run with a new or empty output folder. The MMFF94 search includes interactions between
the fragments. Neither its energies nor its shape checks are Gaussian results.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, rdMolTransforms

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/'src'))
from agentdft.gates.geometry import stereo_value
SETTINGS = json.loads((HERE.parents[1]/'references/geometry-preparation.json').read_text(encoding='utf8'))
PAIRS = [(1, 6), (4, 7)]
TARGET = 2.20
PLACEMENTS = 200
STEREO = json.loads((HERE.parents[1]/'references/gates/stereo.json').read_text(encoding='utf8'))
DESC = dict(kind='ring_relation', ring=[1,4,6,7], a=[5], b=[8,10])
BRANCH = {'opposite_sides':'endo', 'same_side':'exo'}


def seed(key):
    return Chem.SDMolSupplier(str(HERE/'prepared'/key/'seed.sdf'), removeHs=False)[0]


def aligned(points, left, right, third):
    """Put the named pair on x, its midpoint at the origin and the third atom in xy."""
    x = points[right] - points[left]
    x /= np.linalg.norm(x)
    z = np.cross(x, points[third]-points[left])
    z /= np.linalg.norm(z)
    return (points-(points[left]+points[right])/2) @ np.stack([x, np.cross(z,x), z]).T


def arrangement(xyz):
    diene = xyz[:4] - xyz[:4].mean(axis=0)
    normal = np.linalg.svd(diene)[2][-1]
    heights = (xyz[5:7]-xyz[:4].mean(axis=0)) @ normal
    # Reflect through the bisector of C1 and C4, including atoms lying in the mirror plane.
    axis = xyz[3]-xyz[0]
    axis /= np.linalg.norm(axis)
    centered = xyz - (xyz[3]+xyz[0])/2
    reflected = centered - 2*(centered @ axis)[:,None]*axis
    mirror = [4,3,2,1,5,7,6,10,11,8,9,12,16,15,14,13,17,18,20,19]
    deviation = max(np.linalg.norm(reflected[i]-centered[j-1]) for i,j in enumerate(mirror))
    offsets, relation = stereo_value(xyz.tolist(), DESC, STEREO)
    return dict(alkene_heights_angstrom=heights.tolist(), mirror_max_deviation_angstrom=float(deviation),
                ring_relation=relation, offsets_angstrom=offsets)


def main(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError('the output folder must be new or empty')
    cpd, ma = seed('cpd'), seed('ma')
    diene = aligned(cpd.GetConformer().GetPositions(), 0,3,1)
    alkene = aligned(ma.GetConformer().GetPositions(), 0,1,2)
    mol = Chem.CombineMols(cpd, ma)
    order = sorted(range(mol.GetNumAtoms()), key=lambda i: mol.GetAtomWithIdx(i).GetAtomMapNum())
    mol = Chem.RenumberAtoms(mol, order)
    Chem.SanitizeMol(mol)
    props = AllChem.MMFFGetMoleculeProperties(mol, mmffVariant=SETTINGS['force_field'])
    conf = mol.GetConformer()
    rng = np.random.default_rng(SETTINGS['seed'])
    kept = {name:[] for name in BRANCH.values()}
    converged = 0
    for cid in range(PLACEMENTS):
        # Vary the anhydride plane and its approach angle above the s-cis diene.
        roll = rng.uniform(-np.pi, np.pi)
        tilt = rng.uniform(-np.pi/3, np.pi/3)
        placed = alkene.copy()
        placed[:,1:] = alkene[:,1:] @ [[np.cos(roll),np.sin(roll)],[-np.sin(roll),np.cos(roll)]]
        placed[:,1:] += TARGET*np.array([np.sin(tilt),np.cos(tilt)])
        for i,point in enumerate(np.vstack([diene,placed])[order]):
            conf.SetAtomPosition(i, point)
        field = AllChem.MMFFGetMoleculeForceField(mol, props, ignoreInterfragInteractions=False)
        for a,b in PAIRS:
            field.MMFFAddDistanceConstraint(a-1,b-1,False,TARGET,TARGET,5000.0)
        if field.Minimize(maxIts=5000):
            continue
        converged += 1
        xyz = conf.GetPositions()
        shape = arrangement(xyz)
        h1,h2 = shape['alkene_heights_angstrom']
        torsion = rdMolTransforms.GetDihedralDeg(conf,0,1,2,3)
        name = BRANCH.get(shape['ring_relation'])
        if (name and abs(torsion) < 30 and h1*h2 > 0 and min(abs(h1),abs(h2)) > TARGET/2
                and shape['mirror_max_deviation_angstrom'] < .12
                and min(map(abs,shape['offsets_angstrom'].values())) >= 2*STEREO['min_ring_offset_angstrom']):
            kept[name].append((field.CalcEnergy(), cid, xyz))
    if not all(kept.values()):
        raise ValueError('both mirror-symmetric approaches above the diene are required')
    for name, candidates in kept.items():
        save_guess(folder, name, mol, converged, candidates)


def save_guess(folder, name, mol, converged, candidates):
    conf = mol.GetConformer()
    energy, cid, xyz = min(candidates, key=lambda item: item[:2])
    for a,b in PAIRS:
        vector = xyz[a-1]-xyz[b-1]
        shift = .5*(TARGET/np.linalg.norm(vector)-1)*vector
        xyz[a-1] += shift
        xyz[b-1] -= shift
    xyz -= xyz.mean(axis=0)
    lines = [str(len(xyz)), f'{name} starting structure, C1-C6 and C4-C7 2.20 angstrom; MMFF94 geometry']
    lines += ['%-2s %16.10f %16.10f %16.10f' % (a.GetSymbol(), *p) for a,p in zip(mol.GetAtoms(),xyz)]
    raw = ('\n'.join(lines)+'\n').encode('ascii')
    (folder/f'ts_guess_{name}.xyz').write_bytes(raw)
    written = np.array([[float(v) for v in line.split()[1:]] for line in lines[2:]])
    for i,point in enumerate(written):
        conf.SetAtomPosition(i, point)
    def distance(a,b):
        return float(np.linalg.norm(written[a-1]-written[b-1]))
    excluded = set(PAIRS) | {tuple(sorted((b.GetBeginAtomIdx()+1,b.GetEndAtomIdx()+1))) for b in mol.GetBonds()}
    contact, pair = min((distance(i,j),[i,j]) for i in range(1,len(xyz)+1) for j in range(i+1,len(xyz)+1)
                        if (i,j) not in excluded)
    record = dict(file=f'ts_guess_{name}.xyz', sha256=hashlib.sha256(raw).hexdigest(),
                  made_by='examples/endo-exo/build_ts_guess.py', rdkit=rdBase.rdkitVersion,
                  seed=SETTINGS['seed'], force_field=SETTINGS['force_field'], placements=PLACEMENTS,
                  converged=converged, matching_shapes=len(candidates), selected_placement=cid,
                  selected_energy_kcal_mol=energy, forming_pairs=[dict(atoms=p,distance_angstrom=distance(*p)) for p in PAIRS],
                  diene_torsion_degrees=rdMolTransforms.GetDihedralDeg(conf,0,1,2,3), **arrangement(written),
                  shortest_other_nonbonded=dict(atoms=pair,distance_angstrom=contact),
                  meaning='Force-field starting geometry. Not a computed transition state.')
    (folder/f'ts_guess_{name}.json').write_text(json.dumps(record,indent=2)+'\n', encoding='utf8', newline='\n')
    print(json.dumps(record,indent=2))


if __name__ == '__main__':
    main(sys.argv[1])
