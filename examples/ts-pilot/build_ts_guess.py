"""Build the chair-shaped starting structure for the frozen-distance guess of this example.

Run from the repository root with the structures extra installed:

    python examples/ts-pilot/build_ts_guess.py OUTPUT_FOLDER

It writes `ts_guess.xyz` and `ts_guess.json` into a new or empty OUTPUT_FOLDER.

What it does, in order:
1. Takes allyl vinyl ether with the atom order of `structures.json`
   (C1 C2 O3 C4 C5 C6, then the hydrogens by parent).
2. Embeds 200 three-dimensional shapes in which C1 and C6 are 2.25 to 2.35 angstrom apart.
3. Relaxes each with the MMFF94 force field while holding C1-C6 near 2.30 and O3-C4 near 1.90 angstrom.
4. Keeps the chair shapes: the six ring torsions alternate in sign and none is flatter than 25 degrees.
5. Takes the lowest-energy chair, sets the two distances exactly, and writes ten-decimal coordinates.

The result is a force-field geometry for starting a calculation. It is not a computed transition state.
The two distances and the chair shape are the lead agent's choices from the literature cited in the README.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from rdkit import Chem, DistanceGeometry, rdBase
from rdkit.Chem import rdDistGeom, rdMolTransforms
from rdkit.Chem.rdForceFieldHelpers import MMFFGetMoleculeForceField, MMFFGetMoleculeProperties

HERE = Path(__file__).resolve().parent
SETTINGS = json.loads((HERE.parents[1] / 'references' / 'geometry-preparation.json').read_text(encoding='utf-8'))
FORMING = (1, 6, 2.30)
BREAKING = (3, 4, 1.90)
RING = [1, 2, 3, 4, 5, 6]
EMBEDDINGS = 200
WINDOW = 0.05
FORCE_CONSTANT = 5000.0
MIN_CHAIR_TORSION = 25.0


def molecule():
    request = json.loads((HERE / 'structures.json').read_text(encoding='utf-8'))
    species, = [s for s in request['species'] if s['id'] == 'ave']
    mol = Chem.MolFromSmiles(species['source']['smiles'])
    labels = {int(k): v for k, v in species['atom_map'].items()}
    order = sorted(range(mol.GetNumAtoms()), key=lambda i: labels[i + 1])
    return Chem.AddHs(Chem.RenumberAtoms(mol, order))


def ring_torsions(conf):
    return [rdMolTransforms.GetDihedralDeg(conf, *[RING[(k + n) % 6] - 1 for n in range(4)]) for k in range(6)]


def is_chair(torsions):
    signs = [t > 0 for t in torsions]
    return all(signs[k] != signs[(k + 1) % 6] for k in range(6)) and min(abs(t) for t in torsions) > MIN_CHAIR_TORSION


def exact(xyz, pairs):
    xyz = np.array(xyz, dtype=float)
    for _ in range(1000):
        worst = 0.0
        for a, b, target in pairs:
            r = xyz[a - 1] - xyz[b - 1]
            length = np.linalg.norm(r)
            worst = max(worst, abs(length - target))
            xyz[a - 1] += 0.5 * (target - length) * r / length
            xyz[b - 1] -= 0.5 * (target - length) * r / length
        if worst < 1e-12:
            return xyz
    raise ValueError('could not set the two distances exactly')


def main(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError('the output folder must be new or empty')
    mol = molecule()
    bounds = rdDistGeom.GetMoleculeBoundsMatrix(mol)
    a, b, target = FORMING
    bounds[a - 1][b - 1] = target + WINDOW
    bounds[b - 1][a - 1] = target - WINDOW
    DistanceGeometry.DoTriangleSmoothing(bounds)
    params = rdDistGeom.EmbedParameters()
    params.randomSeed = SETTINGS['seed']
    params.numThreads = 1
    params.useRandomCoords = True
    params.SetBoundsMat(bounds)
    ids = list(rdDistGeom.EmbedMultipleConfs(mol, EMBEDDINGS, params))
    props = MMFFGetMoleculeProperties(mol, mmffVariant=SETTINGS['force_field'])
    chairs, others = [], 0
    for cid in ids:
        field = MMFFGetMoleculeForceField(mol, props, confId=cid)
        for i, j, value in (FORMING, BREAKING):
            field.MMFFAddDistanceConstraint(i - 1, j - 1, False, value, value, FORCE_CONSTANT)
        status = field.Minimize(maxIts=5000)
        if status == 0 and is_chair(ring_torsions(mol.GetConformer(cid))):
            chairs.append((field.CalcEnergy(), cid))
        else:
            others += 1
    if not chairs:
        raise ValueError('no chair-shaped structure found')
    energy, cid = min(chairs)
    xyz = exact(mol.GetConformer(cid).GetPositions(), (FORMING, BREAKING))
    xyz -= xyz.mean(axis=0)
    comment = ('Chair-shaped starting structure, C1-C6 2.30 and O3-C4 1.90 angstrom; '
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
    contact = min((distance(i, j), [i, j]) for i in range(1, 15) for j in range(i + 1, 15)
                  if (i, j) not in bonded and (i, j) != FORMING[:2])
    record = dict(
        file='ts_guess.xyz', sha256=hashlib.sha256(text.encode('ascii')).hexdigest(),
        made_by='examples/ts-pilot/build_ts_guess.py', rdkit=rdBase.rdkitVersion,
        seed=SETTINGS['seed'], force_field=SETTINGS['force_field'], embeddings=len(ids),
        chair_shapes=len(chairs), other_shapes=others, selected_conformer=cid, selected_energy_kcal_mol=energy,
        forming_pair=dict(atoms=list(FORMING[:2]), distance_angstrom=distance(*FORMING[:2])),
        breaking_pair=dict(atoms=list(BREAKING[:2]), distance_angstrom=distance(*BREAKING[:2])),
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
