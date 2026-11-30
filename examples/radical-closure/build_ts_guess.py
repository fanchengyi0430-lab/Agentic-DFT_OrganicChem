"""Build a chair-like starting geometry from the drawn product ring with C1-C5 held at 2.25 angstrom."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolTransforms
from rdkit.Chem.rdForceFieldHelpers import MMFFGetMoleculeForceField, MMFFGetMoleculeProperties

HERE = Path(__file__).resolve().parent
SETTINGS = json.loads((HERE.parents[1] / 'references' / 'geometry-preparation.json').read_text(encoding='utf-8'))
FORMING = (1, 5, 2.25)
RING = [1, 2, 3, 4, 5, 6]
FORCE_CONSTANT = 5000.0
MIN_CHAIR_TORSION = 25.0


def ring_torsions(conf):
    return [rdMolTransforms.GetDihedralDeg(conf, *[RING[(k + n) % 6] - 1 for n in range(4)]) for k in range(6)]


def is_chair(torsions):
    signs = [t > 0 for t in torsions]
    return all(signs[k] != signs[(k + 1) % 6] for k in range(6)) and min(abs(t) for t in torsions) > MIN_CHAIR_TORSION


def main(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError('the output folder must be new or empty')
    a, b, target = FORMING
    candidates = Chem.SDMolSupplier(str(HERE / 'prepared/cpm/organic-candidates.sdf'), removeHs=False)
    chairs = []
    for model in candidates:
        review = json.loads(model.GetProp('CONFORMER_REVIEW'))
        if 'reason' in review:
            continue
        for sign in (1, -1):
            mol = Chem.Mol(model)
            props = MMFFGetMoleculeProperties(mol, mmffVariant=SETTINGS['force_field'])
            # Fold the chain in both chair senses, then release every torsion.
            for guide in (True, False):
                field = MMFFGetMoleculeForceField(mol, props)
                field.MMFFAddDistanceConstraint(a-1, b-1, False, target, target, FORCE_CONSTANT)
                if guide:
                    for k in range(6):
                        sense = sign * (-1)**k
                        low, high = sorted((sense*30, sense*150))
                        field.MMFFAddTorsionConstraint(*[(k+i)%6 for i in range(4)], False, low, high, 0.05)
                status = field.Minimize(maxIts=5000)
            if status==0 and is_chair(ring_torsions(mol.GetConformer())):
                chairs.append((field.CalcEnergy(), review['conf_id'], sign, mol))
    if not chairs:
        raise ValueError('no chair-shaped structure found')
    energy, cid, sense, mol = min(chairs, key=lambda row:row[:3])
    xyz = mol.GetConformer().GetPositions()
    axis = xyz[a-1] - xyz[b-1]
    length = np.linalg.norm(axis)
    shift = 0.5 * (target-length) * axis / length
    xyz[a-1] += shift
    xyz[b-1] -= shift
    xyz -= xyz.mean(axis=0)
    comment = ('Chair-shaped starting structure, C1-C5 2.25 angstrom; '
               'force-field geometry, not a computed transition state')
    lines = [str(mol.GetNumAtoms()), comment]
    lines += ['%-2s %16.10f %16.10f %16.10f' % (atom.GetSymbol(), *point) for atom, point in zip(mol.GetAtoms(), xyz)]
    text = '\n'.join(lines) + '\n'
    with open(folder / 'ts_guess.xyz', 'x', encoding='ascii', newline='\n') as stream:
        stream.write(text)
    # Measure the written numbers, not the numbers in memory.
    written = np.array([[float(v) for v in line.split()[1:]] for line in text.splitlines()[2:]])
    check = Chem.Mol(mol)
    check.RemoveAllConformers()
    conf = Chem.Conformer(mol.GetNumAtoms())
    for index, point in enumerate(written):
        conf.SetAtomPosition(index, point.tolist())
    check.AddConformer(conf)
    torsions = ring_torsions(check.GetConformer())
    distance = lambda i, j: float(np.linalg.norm(written[i - 1] - written[j - 1]))
    bonded = {tuple(sorted((x.GetBeginAtomIdx() + 1, x.GetEndAtomIdx() + 1))) for x in mol.GetBonds()}
    contact = min((distance(i, j), [i, j]) for i in range(1, mol.GetNumAtoms()+1) for j in range(i + 1, mol.GetNumAtoms()+1)
                  if (i, j) not in bonded and (i, j) != FORMING[:2])
    record = dict(
        file='ts_guess.xyz', sha256=hashlib.sha256(text.encode('ascii')).hexdigest(),
        made_by='examples/radical-closure/build_ts_guess.py', rdkit=rdBase.rdkitVersion,
        seed=SETTINGS['seed'], force_field=SETTINGS['force_field'], product_candidates=len(candidates),
        chair_shapes=len(chairs), initial_chair_sense=sense, selected_conformer=cid, selected_energy_kcal_mol=energy,
        forming_pair=dict(atoms=list(FORMING[:2]), distance_angstrom=distance(*FORMING[:2])),
        ring_atoms=RING, ring_torsions_degrees=torsions, shape='chair' if is_chair(torsions) else 'not a chair',
        shortest_other_nonbonded=dict(atoms=contact[1], distance_angstrom=contact[0]),
        meaning='Force-field starting geometry. Not a computed transition state.')
    if record['shape'] != 'chair':
        raise ValueError('the written structure is not a chair')
    with open(folder / 'ts_guess.json', 'x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main(sys.argv[1])
