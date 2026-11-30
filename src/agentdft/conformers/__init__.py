"""Prepare and export mapped local starting structures."""
import json
import math
from pathlib import Path

from ..intake import map_bonds
from ..io import DATA, digest, read_json


def settings():
    return read_json(DATA / 'references/geometry-preparation.json')


def independent_stereo(mol, cid):
    from rdkit import Chem
    clone = Chem.Mol(mol)
    for a in clone.GetAtoms():
        a.SetAtomMapNum(0)
    Chem.RemoveStereochemistry(clone)
    Chem.AssignStereochemistryFrom3D(clone, confId=cid, replaceExistingTags=True)
    Chem.AssignStereochemistry(clone, cleanIt=True, force=True)
    return clone


def double_bonds_3d(mol, clone):
    rows = []
    for b in mol.GetBonds():
        label = str(b.GetStereo())
        if label in ('STEREOE','STEREOZ'):
            q = clone.GetBondBetweenAtoms(b.GetBeginAtomIdx(),b.GetEndAtomIdx())
            value = str(q.GetStereo())
            rows.append({'maps':[b.GetBeginAtom().GetAtomMapNum(),b.GetEndAtom().GetAtomMapNum()],
                         'source_parsed':label,'3D':value,'pass':label==value})
    return rows


def geometry_checks(mol, expected_cip, conf_id=-1, rules=None):
    import numpy as np
    from rdkit import Chem
    rules = rules or settings()
    xyz = np.asarray(mol.GetConformer(conf_id).GetPositions(), dtype=float)
    if not np.isfinite(xyz).all():
        raise ValueError('Nonfinite coordinates')
    clone = independent_stereo(mol,conf_id)
    actual = {mol.GetAtomWithIdx(a.GetIdx()).GetAtomMapNum():a.GetProp('_CIPCode')
              for a in clone.GetAtoms() if a.HasProp('_CIPCode')}
    for label, required in expected_cip.items():
        if actual.get(int(label)) != required:
            raise ValueError(f'3D stereo mismatch at map {label}: expected {required}, observed {actual.get(int(label))}')
    if any(not row['pass'] for row in double_bonds_3d(mol,clone)):
        raise ValueError('3D double-bond stereochemistry disagrees with the parsed graph')
    bonded = {tuple(sorted((b.GetBeginAtomIdx(),b.GetEndAtomIdx()))) for b in mol.GetBonds()}
    lengths = []
    for i,j in bonded:
        d = float(np.linalg.norm(xyz[i]-xyz[j]))
        key = 'hydrogen_bond_window' if any(mol.GetAtomWithIdx(k).GetAtomicNum()==1 for k in (i,j)) else 'heavy_bond_window'
        low, high = rules[key]
        if not low <= d <= high:
            raise ValueError(f'Implausible bond length {i+1}/{j+1}: {d}')
        lengths.append(d)
    shortest, pair = None, None
    for i in range(len(xyz)):
        for j in range(i):
            if (j,i) in bonded:
                continue
            d = float(np.linalg.norm(xyz[i]-xyz[j]))
            if shortest is None or d < shortest:
                shortest, pair = d,[j+1,i+1]
            if d < rules['clash_floor_angstrom']:
                raise ValueError('Severe intramolecular nonbonded clash')
    if Chem.DetectChemistryProblems(mol):
        raise ValueError('Valence check failed')
    return dict(independently_assigned_3D_CIP_by_map=actual,required_carbon_CIP_pass=True,
                bond_length_range_A=[min(lengths),max(lengths)] if lengths else [],
                shortest_nonbonded_distance_A=shortest,shortest_nonbonded_xyz_indices=pair,valence_pass=True)


def organic_conformers(mol, metadata, count=None, rules=None):
    from rdkit import Chem
    from rdkit.Chem import AllChem
    rules = rules or settings()
    count = rules['max_conformers'] if count is None else count
    if type(count)!=int or not 1 <= count <= rules['max_conformers']:
        raise ValueError('Conformer count exceeds the allowed range')
    m = Chem.Mol(mol)
    m.RemoveAllConformers()
    params = AllChem.ETKDGv3()
    params.randomSeed = rules['seed']
    params.numThreads = rules['threads']
    params.enforceChirality = True
    params.pruneRmsThresh = rules['prune_rms_angstrom']
    params.trackFailures = True
    ids = list(AllChem.EmbedMultipleConfs(m,numConfs=count,params=params))
    if not ids:
        raise ValueError('Embedding produced no conformers')
    if not AllChem.MMFFHasAllMoleculeParams(m):
        raise ValueError('Missing organic MMFF parameters')
    results = AllChem.MMFFOptimizeMoleculeConfs(m,numThreads=rules['threads'],maxIters=rules['max_iterations'],
                                                mmffVariant=rules['force_field'])
    candidates, rejected = [], []
    for cid,(status,energy) in zip(ids,results,strict=True):
        try:
            qa = geometry_checks(m,metadata['expected_CIP'],cid,rules)
            if status!=0:
                raise ValueError(f'MMFF nonconvergence status{status}')
            candidates.append(dict(conf_id=cid,MMFF94_energy_kcal_mol=energy,MMFF_status=status,geometry=qa))
        except ValueError as error:
            rejected.append(dict(conf_id=cid,reason=str(error)))
    candidates.sort(key=lambda c:c['MMFF94_energy_kcal_mol'])
    return m,candidates,dict(requested=count,embedded=len(ids),failures=list(params.GetFailureCounts()),rejected=rejected,
                             purpose='Organic starting-geometry screening only, not DFT or ion-pair energy ranking.')


def tetrahedral(mol, template, center, toward, rotation, rules=None):
    from rdkit import Chem
    import numpy as np
    rules = rules or settings()
    labels = [template['center'],*template['ligands']]
    by_map = {a.GetAtomMapNum():a.GetIdx() for a in mol.GetAtoms()}
    length = template['bond_length']
    if len(labels)!=5 or len(set(labels))!=5 or set(by_map)!=set(labels) or not math.isfinite(length) or length<=0:
        raise ValueError('A tetrahedral template requires a centre, four ligands and a positive bond length')
    if set(map_bonds(mol)) != {tuple(sorted((labels[0],k))) for k in labels[1:]}:
        raise ValueError('Template graph differs from its four declared bonds')
    u = np.array(toward,dtype=float)
    u /= np.linalg.norm(u)
    seed = np.array([1.,0.,0.]) if abs(u[0])<rules['axis_switch'] else np.array([0.,1.,0.])
    v = np.cross(u,seed)
    v /= np.linalg.norm(v)
    w = np.cross(u,v)
    directions = [u]+[-u/3+math.sqrt(8/9)*(math.cos(rotation+2*k*math.pi/3)*v+math.sin(rotation+2*k*math.pi/3)*w)
                      for k in range(3)]
    out = Chem.Mol(mol)
    out.RemoveAllConformers()
    conf = Chem.Conformer(len(labels))
    conf.Set3D(True)
    conf.SetAtomPosition(by_map[labels[0]],np.asarray(center,dtype=float))
    for label, direction in zip(labels[1:],directions):
        conf.SetAtomPosition(by_map[label],np.asarray(center)+length*direction)
    out.AddConformer(conf)
    return out


def pair_candidates(organic, candidates, partner, template, donor_hydrogen, rules=None, search=None):
    from rdkit import Chem
    import numpy as np
    rules = rules or settings()
    by_map = {a.GetAtomMapNum():a.GetIdx() for a in organic.GetAtoms()}
    if set(by_map).intersection(a.GetAtomMapNum() for a in partner.GetAtoms()):
        raise ValueError('Organic and partner maps overlap')
    h = organic.GetAtomWithIdx(by_map[donor_hydrogen])
    if h.GetAtomicNum()!=1 or h.GetDegree()!=1:
        raise ValueError('Donor map must identify a bonded hydrogen')
    parent, = h.GetNeighbors()
    search = {} if search is None else search
    if set(search) - {'contacts','rotations'}:
        raise ValueError('Unknown placement search parameter')
    contacts = search.get('contacts',rules['contact_distances_angstrom'])
    grid = list(range(rules['rotation_count']))
    rotations = search.get('rotations',grid)
    if (not contacts or not rotations or len(set(contacts))!=len(contacts) or len(set(rotations))!=len(rotations)
            or any(v not in rules['contact_distances_angstrom'] for v in contacts)
            or any(type(i)!=int or i not in grid for i in rotations)):
        raise ValueError('Placement search lists must select points on the configured grid')
    valid, rejected = [], []
    for candidate in candidates[:rules['placement_conformers']]:
        cid = candidate['conf_id']
        pos = np.array(organic.GetConformer(cid).GetPositions())
        vector = pos[h.GetIdx()]-pos[parent.GetIdx()]
        vector /= np.linalg.norm(vector)
        single = Chem.Mol(organic)
        single.RemoveAllConformers()
        single.AddConformer(Chem.Conformer(organic.GetConformer(cid)),assignId=True)
        for contact in contacts:
            for k in rotations:
                rotation = k*math.pi/(180/rules['rotation_degrees'])
                center = pos[h.GetIdx()]+(contact+template['bond_length'])*vector
                ion = tetrahedral(partner,template,center,-vector,rotation,rules)
                ap = ion.GetConformer().GetPositions()
                dist = np.linalg.norm(pos[:,None,:]-ap[None,:,:],axis=2)
                ok = True
                for i,a in enumerate(organic.GetAtoms()):
                    for j,b in enumerate(partner.GetAtoms()):
                        key = ('placement_hydrogen_min' if a.GetAtomicNum()==1 else 'placement_center_min'
                               if b.GetAtomMapNum()==template['center'] else 'placement_ligand_min')
                        if dist[i,j]<rules[key]:
                            ok = False
                pair = Chem.CombineMols(single,ion)
                if pair.GetNumAtoms()!=len(pos)+len(ap) or Chem.GetFormalCharge(pair)!=Chem.GetFormalCharge(organic)+Chem.GetFormalCharge(ion):
                    raise ValueError('Pair inventory failure')
                if not np.allclose(pair.GetConformer().GetPositions(),np.vstack((pos,ap)),rtol=0,atol=rules['combined_coordinate_tolerance']):
                    raise ValueError('Combined coordinates differ from the screened placement')
                review = dict(organic_conf_id=cid, organic_MMFF94_energy_kcal_mol=candidate['MMFF94_energy_kcal_mol'],
                              donor_maps=[parent.GetAtomMapNum(),donor_hydrogen],contact_distance_A=contact,
                              donor_contact_angle_degrees=180.,template_bond_length_A=template['bond_length'],
                              rotation_radians=rotation,minimum_interfragment_distance_A=float(dist.min()),
                              interfragment_clash_screen_pass=ok,
                              selection='Geometry screen and organic-only MMFF ranking; no interfragment MM energy or DFT evaluated.')
                score = (abs(contact-rules['contact_distances_angstrom'][0]),candidate['MMFF94_energy_kcal_mol'],-float(dist.min()),rotation)
                (valid if ok else rejected).append((score,pair,review))
    valid.sort(key=lambda entry:entry[0])
    return valid,rejected


def read_xyz(raw):
    lines = raw.decode('utf8').splitlines()
    if len(lines)<3 or len(lines)!=int(lines[0])+2:
        raise ValueError('invalid XYZ atom count')
    rows = [line.split() for line in lines[2:]]
    if any(len(row)!=4 for row in rows):
        raise ValueError('expected an element and three XYZ coordinates')
    return lines[1],[r[0] for r in rows],[[float(v) for v in r[1:]] for r in rows]


def write_xyz(path,comment,elements,pos):
    with path.open('x',encoding='utf8',newline='\n') as stream:
        stream.write(f'{len(elements)}\n{comment}\n')
        for el,p in zip(elements,pos,strict=True):
            stream.write(f'{el:2s} {p[0]: .10f} {p[1]: .10f} {p[2]: .10f}\n')


def sdf_xyz(mol,directory,stem,comment,conf_id=-1,rules=None,*,review=None):
    from rdkit import Chem
    import numpy as np
    from .symmetry import analyse,make_exact,needs_symmetrization
    rules = rules or settings()
    sdf,xyz = (Path(directory)/(stem+ext) for ext in ('.sdf','.xyz'))
    if sdf.exists() or xyz.exists():
        raise FileExistsError(stem)
    m = Chem.Mol(mol)
    m.SetProp('_Name',stem)
    m.SetProp('PROVENANCE',comment)
    with sdf.open('x',encoding='utf8',newline='\n') as stream, Chem.SDWriter(stream) as writer:
        writer.write(m,confId=conf_id)
    pos = mol.GetConformer(conf_id).GetPositions()
    elements = [a.GetSymbol() for a in mol.GetAtoms()]
    xyz_pos = pos
    # Guess builders read the original four-decimal force-field SDF. Only the XYZ is projected.
    if review is not None:
        found = analyse(elements,pos)
        if needs_symmetrization(found):
            exact,record = make_exact(elements,pos,analysis=found)
            if exact is not None:
                xyz_pos = exact
                review['symmetry'] = record
    write_xyz(xyz,comment,elements,xyz_pos)
    check = Chem.SDMolSupplier(str(sdf),removeHs=False,sanitize=True)[0]
    if check is None or check.GetNumAtoms()!=mol.GetNumAtoms() or map_bonds(check)!=map_bonds(mol):
        raise ValueError('SDF readback graph mismatch')
    if [(a.GetAtomMapNum(),a.GetAtomicNum(),a.GetFormalCharge()) for a in check.GetAtoms()] != [
            (a.GetAtomMapNum(),a.GetAtomicNum(),a.GetFormalCharge()) for a in mol.GetAtoms()]:
        raise ValueError('SDF readback atom mapping mismatch')
    error = float(np.max(np.abs(check.GetConformer().GetPositions()-pos)))
    if error>rules['sdf_rounding_angstrom']:
        raise ValueError('SDF readback coordinate mismatch')
    return dict(sdf=sdf.name,sdf_sha256=digest(sdf.read_bytes()),xyz=xyz.name,xyz_sha256=digest(xyz.read_bytes()),
                sdf_coordinate_rounding_max_A=error)


def _export_candidates(requested, candidates, mol, folder, purpose, rules):
    from rdkit import Chem

    if not isinstance(requested, list):
        raise ValueError('export must be a list of valid conformer IDs')
    by_id = {row['conf_id']: row for row in candidates}
    for cid in requested:
        if type(cid) is not int or cid not in by_id:
            raise ValueError(f'Cannot export conformer {cid!r}. Valid candidate IDs are {sorted(by_id)}')

    exported = []
    model = Chem.Mol(mol)
    for cid in dict.fromkeys(requested):
        candidate = by_id[cid]
        model.SetProp('CONFORMER_REVIEW', json.dumps(candidate))
        entry = dict(candidate)
        entry['files'] = sdf_xyz(model, folder, f'candidate-{cid}', purpose, cid, rules, review=entry)
        exported.append(entry)
    return exported


def prepare_3d(job,molecules,records,folder):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    rules = settings()
    key = job['species']
    mol, facts = molecules[key], records[key]
    template = job.get('template')
    purpose = 'Local starting geometry from the recorded structure request.'
    review = dict(species=key,source_sha256=facts['source_sha256'],settings=rules)
    seed = None
    atom_records = facts['atoms']
    if template and template['species']==key:
        if 'export' in job:
            review['exports'] = _export_candidates(job['export'], [], mol, folder, purpose, rules)
        seed = tetrahedral(mol,template,[0,0,0],[1,0,0],0,rules)
        review.update(geometry=geometry_checks(seed,facts['expected_CIP'],rules=rules),
                      selected=sdf_xyz(seed,folder,'seed',purpose,rules=rules,review=review))
    else:
        organic, candidates, embedding = organic_conformers(mol,facts,job.get('count'),rules)
        review.update(embedding=embedding,candidates=candidates,selected=None)
        if 'export' in job:
            review['exports'] = _export_candidates(job['export'], candidates, organic, folder, purpose, rules)
        with (folder/'organic-candidates.sdf').open('x',encoding='utf8',newline='\n') as stream, Chem.SDWriter(stream) as writer:
            for row in candidates+embedding['rejected']:
                organic.SetProp('CONFORMER_REVIEW',json.dumps(row))
                writer.write(organic,confId=row['conf_id'])
        if candidates:
            best = candidates[0]
            idx = best['conf_id']
            seed = organic
            files = sdf_xyz(organic,folder,'seed',purpose,idx,rules,review=None if template else review)
            review.update(organic_seed=files,selected=files,organic_selection=best,
                          double_bond_stereo_3D=double_bonds_3d(organic,independent_stereo(organic,idx)))
            if template:
                valid,rejected = pair_candidates(organic,candidates,molecules[template['species']],template,
                                                  job['donor_hydrogen'],rules,job.get('search'))
                seed = None
                review.update(valid_placements=len(valid),rejected_placements=len(rejected),selected=None)
                with (folder/'placement-candidates.sdf').open('x',encoding='utf8',newline='\n') as stream, Chem.SDWriter(stream) as writer:
                    for _,pair,record in valid+rejected:
                        pair.SetProp('PLACEMENT_REVIEW',json.dumps(record))
                        writer.write(pair)
                if valid:
                    _,pair,record = valid[0]
                    seed = pair
                    atom_records = atom_records + records[template['species']]['atoms']
                    center_cip = dict(records[template['species']]['expected_CIP'])
                    center_cip.update(facts['expected_CIP'])
                    review.update(selection=record,geometry=geometry_checks(pair,center_cip,rules=rules),
                                  selected=sdf_xyz(pair,folder,'pair',record['selection'],rules=rules,review=review))
    if seed is not None:
        charge = Chem.GetFormalCharge(seed)
        review.update(formula=rdMolDescriptors.CalcMolFormula(seed),atom_count=seed.GetNumAtoms(),charge=charge,
                      multiplicity=facts['multiplicity'],electron_count=sum(a.GetAtomicNum() for a in seed.GetAtoms())-charge,
                      atoms=[dict(row,xyz_index_1based=i) for i,row in enumerate(atom_records,1)])
    (folder/'preparation.json').write_text(json.dumps(review,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
    return dict(selected=review['selected'],review=str(Path(key)/'preparation.json'))
