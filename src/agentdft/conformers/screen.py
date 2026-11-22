"""Read and compare a collected geometry to an explicit-hydrogen seed."""
import math
import re
from pathlib import Path

from ..io import digest
from . import settings


def fchk_array(text, title):
    lines = text.splitlines()
    for i,line in enumerate(lines):
        if line.startswith(title) and re.search(r'\bN=\s*\d+',line):
            n = int(re.search(r'\bN=\s*(\d+)',line).group(1))
            values = []
            for following in lines[i+1:]:
                if len(values) >= n:
                    break
                values.extend(float(x.replace('D','E')) for x in following.split())
            if len(values) != n:
                raise ValueError('Incomplete formatted-checkpoint array: '+title)
            return values
    raise ValueError('Missing formatted-checkpoint array: '+title)

def read_fchk(path):
    scale = settings()["bohr_angstrom"]
    data = Path(path).read_text(encoding='ascii')
    z = [int(x) for x in fchk_array(data,'Atomic numbers')]
    xyz = fchk_array(data,'Current cartesian coordinates')
    if len(xyz) != 3*len(z):
        raise ValueError('Coordinate length mismatch')
    return z, [[scale*x for x in xyz[i:i+3]] for i in range(0,len(xyz),3)]

def stereo_from_coordinates(mol):
    from rdkit import Chem
    from rdkit.Chem import rdCIPLabeler
    copy = Chem.Mol(mol)
    for atom in copy.GetAtoms():
        atom.SetAtomMapNum(0)
    Chem.RemoveStereochemistry(copy)
    Chem.AssignStereochemistryFrom3D(copy,confId=0,replaceExistingTags=True)
    Chem.AssignStereochemistry(copy,cleanIt=True,force=True)
    rdCIPLabeler.AssignCIPLabels(copy)
    return {str(a.GetIdx()+1):a.GetProp('_CIPCode') for a in copy.GetAtoms() if a.HasProp('_CIPCode')}

def screen(seed_sdf, z, xyz, element_pairs=()):
    from rdkit import Chem, rdBase
    rules = settings()
    if len(z) != len(xyz) or any(len(point) != 3 for point in xyz):
        raise ValueError("Coordinate length mismatch")
    supplier = Chem.SDMolSupplier(str(seed_sdf),removeHs=False)
    molecules = list(supplier)
    if len(molecules) != 1 or molecules[0] is None:
        raise ValueError('Expected one source-bound explicit-H SDF molecule')
    seed = molecules[0]
    if [a.GetAtomicNum() for a in seed.GetAtoms()] != z:
        raise ValueError('Atomic-number ordering does not match the seed')
    if any(not math.isfinite(v) for point in xyz for v in point):
        raise ValueError('Nonfinite geometry')
    final = Chem.Mol(seed)
    conf = Chem.Conformer(len(z));conf.Set3D(True)
    for i,point in enumerate(xyz):
        conf.SetAtomPosition(i,point)
    final.RemoveAllConformers();final.AddConformer(conf,assignId=True)
    ptable = Chem.GetPeriodicTable()
    distances = {}
    for i in range(len(z)):
        for j in range(i+1,len(z)):
            distances[(i,j)] = math.dist(xyz[i],xyz[j])
    expected_bonds = {tuple(sorted((b.GetBeginAtomIdx(),b.GetEndAtomIdx()))) for b in seed.GetBonds()}
    broken_or_compressed,unexpected_contacts,h_parent_changes = [],[],[]
    for pair,d in distances.items():
        i,j=pair;sum_r=ptable.GetRcovalent(z[i])+ptable.GetRcovalent(z[j])
        item={'atoms_1based':[i+1,j+1],'elements':[ptable.GetElementSymbol(z[i]),ptable.GetElementSymbol(z[j])],'distance_A':d}
        if pair in expected_bonds:
            if not rules["screen_bond_min"]*sum_r < d < rules["screen_bond_max"]*sum_r:
                broken_or_compressed.append(item)
        elif d < rules["screen_contact_factor"]*sum_r:
            unexpected_contacts.append(item)
    for atom in seed.GetAtoms():
        if atom.GetAtomicNum()!=1:
            continue
        i=atom.GetIdx();parents=[n.GetIdx() for n in atom.GetNeighbors() if n.GetAtomicNum()!=1]
        if len(parents)!=1:
            raise ValueError('Expected one heavy-atom parent per explicit hydrogen')
        parent=parents[0];parent_d=math.dist(xyz[i],xyz[parent])
        candidates=[(math.dist(xyz[i],xyz[j]),j) for j,n in enumerate(z) if n!=1 and j!=parent]
        if candidates:
            distance,other=min(candidates)
            if distance < parent_d and distance < rules["screen_hydrogen_angstrom"]:
                h_parent_changes.append({'H_1based':i+1,'source_parent_1based':parent+1,'other_1based':other+1,'source_distance_A':parent_d,'other_distance_A':distance})
    source_stereo=stereo_from_coordinates(seed);final_stereo=stereo_from_coordinates(final)
    carbon_stereo={k:v for k,v in source_stereo.items() if z[int(k)-1]==6}
    stereo_changes={k:{'source':v,'final':final_stereo.get(k)} for k,v in carbon_stereo.items() if final_stereo.get(k)!=v}
    reported = {}
    for first, second in element_pairs:
        rows = []
        for (i,j),distance in distances.items():
            if (i,j) not in expected_bonds:
                continue
            symbols = [seed.GetAtomWithIdx(k).GetSymbol() for k in (i,j)]
            if sorted(symbols) == sorted((first,second)):
                indices = [i+1,j+1] if symbols[0] == first else [j+1,i+1]
                item = dict(distance_A=distance)
                if first == second:
                    item['atoms_1based'] = indices
                else:
                    item.update({first+'_1based':indices[0], second+'_1based':indices[1]})
                rows.append(item)
        reported[first+second+'_bond_lengths'] = rows
    return {'schema_version':1,'rdkit_version':rdBase.rdkitVersion,'seed_sdf_sha256':digest(Path(seed_sdf).read_bytes()),
            'atoms':len(z),'atomic_order_matches':True,'expected_bonds_distance_flags':broken_or_compressed,
            'unexpected_short_nonbonded_contacts':unexpected_contacts,'hydrogen_parent_change_flags':h_parent_changes,
            'source_carbon_stereo_from_3d':carbon_stereo,'final_stereo_from_3d':final_stereo,'carbon_stereo_changes':stereo_changes,
            **reported,'geometry_screen_pass':not (broken_or_compressed or unexpected_contacts or h_parent_changes or stereo_changes),
            'scientific_acceptance':"requires the lead's review with the output and the atom map",
            'limitations':['Distance screens are not a bond-order or electronic-structure determination.','Stereo comparison uses seed 3D geometry; the seed must separately match the authoritative source.','This does not prove a stationary point or reaction path.']}

def read_log(path):
    from rdkit import Chem
    from ..codes.gaussian16.parser import extract
    rows = extract(Path(path).read_bytes())
    return ([Chem.GetPeriodicTable().GetAtomicNumber(row[0]) for row in rows],
            [[float(v) for v in row[1:]] for row in rows])
