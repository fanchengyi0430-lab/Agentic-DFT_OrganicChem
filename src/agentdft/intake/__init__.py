"""Read user-specified molecular graphs and check the declared mapping."""
from copy import deepcopy
from pathlib import Path
import xml.etree.ElementTree as ET

from ..io import digest


def _root(raw):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as error:
        raise ValueError('Invalid CDXML: ' + str(error)) from error
    if root.tag != 'CDXML':
        raise ValueError('Expected a CDXML document')
    return root


def _isolated(root, fragment, remove_hs):
    from rdkit import Chem
    doc = ET.Element("CDXML", root.attrib)
    ET.SubElement(doc, "page").append(deepcopy(fragment))
    return Chem.MolsFromCDXML(ET.tostring(doc, encoding="unicode"), sanitize=True, removeHs=remove_hs)


def _drawing_flags(fragment):
    flags = []
    if any(n.get('NodeType') in ('Nickname','GenericNickname','Fragment','ExternalConnectionPoint','Unspecified')
           or n.get('Element') == '0' for n in fragment.findall('n')):
        flags.append('Dummy or nickname atom requires review')
    if any(b.get('Display') == 'Dash' or b.get('Display2') == 'Dash' or
           b.get('Order') not in (None,'1','2','3','1.5') for b in fragment.findall('b')):
        flags.append('Partial or dashed bond: guidance sketch')
    if any(n.get('Radical') not in (None,'None','0') for n in fragment.findall('n')):
        flags.append('Radical electrons require review')
    return flags


def _doublet(mol, fragment):
    from rdkit import Chem
    radicals = [a for a in mol.GetAtoms() if a.GetNumRadicalElectrons()]
    if Chem.GetFormalCharge(mol) or len(radicals)!=1 or radicals[0].GetNumRadicalElectrons()!=1:
        return None
    atom = radicals[0]
    if fragment is not None:
        marked = [(i,n.get('Radical')) for i,n in enumerate(fragment.findall('n')) if n.get('Radical') not in (None,'None','0')]
        if marked and marked not in ([(atom.GetIdx(),'Doublet')],[(atom.GetIdx(),'2')]):
            return None
    return atom


def _radical_flag(atom, label):
    return f'One unpaired electron on {atom.GetSymbol()}{label}: multiplicity 2. Confirm the radical centre.'


def _features(mol):
    from rdkit import Chem
    has_metal = any(a.GetAtomicNum() in (3,4,11,12,13,19,20,31,37,38,49,50,55,56,81,82,83,87,88)
                    or 21 <= a.GetAtomicNum() <= 30 or 39 <= a.GetAtomicNum() <= 48
                    or 57 <= a.GetAtomicNum() <= 80 or 89 <= a.GetAtomicNum() <= 116 for a in mol.GetAtoms())
    flags = []
    if has_metal:
        flags.append('Metal atoms are unsupported')
    if any(not a.GetAtomicNum() for a in mol.GetAtoms()):
        flags.append('Dummy or nickname atom requires review')
    if any(a.GetNumRadicalElectrons() for a in mol.GetAtoms()):
        flags.append('Radical electrons require review')
    centres = [dict(atom_index=i, element=mol.GetAtomWithIdx(i).GetSymbol(), assignment=v)
               for i,v in Chem.FindMolChiralCenters(mol, includeUnassigned=True)]
    if any(c['assignment']=='?' for c in centres):
        flags.append('Unspecified stereocentre')
    if any(str(s.type) == 'Bond_Double' and str(s.specified) != 'Specified' for s in Chem.FindPotentialStereo(mol)):
        flags.append('Unresolved double-bond stereochemistry')
    return flags, centres


def survey(path):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    path = Path(path)
    raw = path.read_bytes()
    root = _root(raw)
    full = {str(m.GetIntProp('CDX_FRAG_ID')):m for m in Chem.MolsFromCDXML(ET.tostring(root,encoding='unicode'))
            if m.HasProp('CDX_FRAG_ID')}
    parents = {child:node for node in root.iter() for child in node}
    steps = [(scheme,step) for scheme in root.iter('scheme') for step in scheme.iter('step')]
    rows = []
    for f in root.iter('fragment'):
        fid = f.get('id')
        m = full.get(fid)
        if m is None:
            isolated = _isolated(root, f, True)
            m = isolated[0] if len(isolated)==1 else None
        flags = _drawing_flags(f)
        row = dict(fragment_id=fid, flags=flags, formula=None, charge=None, isomeric_smiles=None, properties={}, stereocentres=[])
        if m is None:
            flags.append('Fragment failed parsing or sanitisation; retained as drawing guidance')
        else:
            features, centres = _features(m)
            flags.extend(x for x in features if x not in flags)
            if 'Radical electrons require review' in flags:
                isolated = _isolated(root,f,False)
                atom = _doublet(isolated[0],f) if len(isolated)==1 else None
                if atom is not None:
                    label = sum(a.GetAtomicNum()!=1 or a.GetNumRadicalElectrons()>0 for a in list(isolated[0].GetAtoms())[:atom.GetIdx()+1])
                    flags[flags.index('Radical electrons require review')] = _radical_flag(atom,label)
            # Whole-document properties retain the drawing's scheme and step membership.
            row.update(formula=rdMolDescriptors.CalcMolFormula(m), charge=Chem.GetFormalCharge(m),
                       isomeric_smiles=Chem.MolToSmiles(m), stereocentres=centres, properties=m.GetPropsAsDict())
            if any(b.GetBondTypeAsDouble()==1.5 and not b.IsInRing() for b in m.GetBonds()):
                flags.append('Fractional bond outside an aromatic ring: guidance sketch')
            _check_double_labels(root, f, flags)
        ancestor = f
        ancestors = []
        while ancestor is not None:
            ancestors.append(ancestor)
            ancestor = parents.get(ancestor)
        lineage = {n.get('id') for n in ancestors}
        row['page_id'] = next((n.get('id') for n in ancestors if n.tag=='page'),None)
        row['membership'] = [dict(scheme=scheme.get('id'),step=step.get('id'),role=role)
                             for scheme,step in steps for role,ids in step.attrib.items()
                             if role.startswith('ReactionStep') and lineage.intersection(ids.split())]
        row['guidance_only'] = m is None or any(
            flag.startswith(('Dummy','Metal','Radical','Fractional','Partial')) for flag in flags)
        rows.append(row)
    objects = [dict(kind=n.tag, attributes=dict(n.attrib), text=''.join(n.itertext()).strip())
               for page in root.iter('page') for n in page.iter() if n.tag not in
               ('page','fragment','n','b','s','group') and (n.get('id') or n.tag in ('t','scheme','step'))]
    return dict(file=path.name, sha256=digest(raw), fragments=rows, objects=objects)


def _check_double_labels(root, fragment, flags):
    if not any(b.get('BS') in ('E','Z') for b in fragment.findall('b')):
        return
    # Fragment parsing with explicit hydrogens preserves the XML node order.
    candidates = _isolated(root,fragment,False)
    if len(candidates)!=1 or candidates[0].GetNumAtoms()!=len(fragment.findall('n')):
        flags.append('Drawn double-bond label could not be checked against its source nodes')
        return
    mol = candidates[0]
    by_node = {n.get('id'):i for i,n in enumerate(fragment.findall('n'))}
    for b in fragment.findall('b'):
        if b.get('BS') in ('E','Z') and b.get('B') in by_node and b.get('E') in by_node:
            bond = mol.GetBondBetweenAtoms(by_node[b.get('B')], by_node[b.get('E')])
            if bond is None or str(bond.GetStereo()) != 'STEREO'+b.get('BS'):
                flags.append('Unresolved drawn double-bond label on bond '+b.get('id'))


def canonical(mol):
    from rdkit import Chem
    plain = Chem.Mol(mol)
    for a in plain.GetAtoms():
        a.SetAtomMapNum(0)
    return Chem.MolToSmiles(Chem.RemoveHs(plain), isomericSmiles=True)


def endpoint(request, directory=Path('.')):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    source = request['source']
    name = request.get('name') or request['id']
    origin = request['origin']
    if origin not in ('user-drawn','user-described','literature','agent-proposed'):
        raise ValueError('Unknown species origin')
    if 'smiles' in source and origin=='user-drawn':
        raise ValueError('A user-drawn species requires its source drawing')
    if ('cdxml' in source) == ('smiles' in source):
        raise ValueError('Specify exactly one CDXML fragment or SMILES source')
    fragment = None
    fid = None
    warnings = []
    if 'cdxml' in source:
        path = Path(directory)/source['cdxml']
        file = path.name
        raw = path.read_bytes()
        root = _root(raw)
        if ('fragment' in source)==('fragments' in source):
            raise ValueError('Specify a fragment or a list of fragments')
        selected = source.get('fragments',[source.get('fragment')])
        if not isinstance(selected,list) or not selected or len(set(map(str,selected)))!=len(selected):
            raise ValueError('Expected distinct source fragments')
        parts, node_fragments = [], {}
        for label in map(str,selected):
            matches = [f for f in root.iter('fragment') if f.get('id')==label]
            if len(matches)!=1:
                raise ValueError('Expected one fragment with id '+label)
            parts.extend(matches)
            node_fragments.update((n.get('id'),label) for n in matches[0].findall('n'))
        fid = '+'.join(map(str,selected))
        fragment = parts[0]
        if len(parts)>1:
            # One disconnected graph, preserving the original nodes, bonds and charges.
            fragment = ET.Element('fragment',parts[0].attrib)
            for part in parts:
                fragment.extend(part)
        flags = _drawing_flags(fragment)
        if flags and flags != ['Radical electrons require review']:
            raise ValueError('; '.join(flags))
        mols = _isolated(root, fragment, False)
        if len(mols) != 1:
            raise ValueError(flags[0] if flags else 'Fragment failed parsing or sanitisation: '+fid)
        mol = mols[0]
        nodes = fragment.findall('n')
        if len(nodes) != mol.GetNumAtoms():
            raise ValueError('Parser/source atom-count mismatch')
        ids = [n.get('id') for n in nodes]
    else:
        file = None
        raw = source['smiles'].encode()
        params = Chem.SmilesParserParams()
        params.removeHs = False
        mol = Chem.MolFromSmiles(source['smiles'],params)
        if mol is None:
            raise ValueError('SMILES failed sanitisation')
        ids = [str(i+1) for i in range(mol.GetNumAtoms())]
        for a in mol.GetAtoms():
            a.SetAtomMapNum(0)
        Chem.AssignStereochemistry(mol, cleanIt=True, force=True)
    fingerprint = digest(raw)
    if source.get('sha256',fingerprint)!=fingerprint:
        raise ValueError('Source fingerprint differs from the species request')
    if not ids:
        raise ValueError('Empty molecular graph')
    if len(ids) != len(set(ids)) or None in ids:
        raise ValueError('Missing or duplicate source node')
    features, centres = _features(mol)
    radical = _doublet(mol,fragment) if fragment is not None else None
    if radical is None and fragment is not None and 'Radical electrons require review' in flags:
        raise ValueError('Radical electrons require review')
    if radical is not None:
        features.remove('Radical electrons require review')
    for flag in features:
        if flag.startswith(('Metal','Dummy','Radical')):
            raise ValueError(flag)
    smiles = canonical(mol)
    heavy = [ids[a.GetIdx()] for a in mol.GetAtoms() if a.GetAtomicNum()!=1 or a.GetNumRadicalElectrons()]
    labels = request.get('atom_map', {v:i for i,v in enumerate(heavy,1)})
    labels = {str(k):v for k,v in labels.items()}
    if set(labels) != set(heavy) or any(type(v)!=int or v<1 for v in labels.values()):
        raise ValueError('Heavy atom map must cover exactly the source heavy atoms')
    index = {v:i for i,v in enumerate(ids)}
    cip = {}
    for i,a in enumerate(mol.GetAtoms()):
        node_id = ids[i]
        a.SetProp('source_id',node_id)
        if fragment is not None:
            n = nodes[i]
            if (a.GetAtomicNum(),a.GetFormalCharge()) != (int(n.get('Element',6)),int(n.get('Charge',0))):
                raise ValueError('Parser/source atom mismatch: '+node_id)
            if n.get('AS') in ('R','S','r','s') and (not a.HasProp('_CIPCode') or a.GetProp('_CIPCode')!=n.get('AS')):
                raise ValueError('Drawn CIP label disagrees with parsed stereochemistry: '+node_id)
        if node_id in labels:
            a.SetAtomMapNum(labels[node_id])
            if a.HasProp('_CIPCode'):
                cip[a.GetAtomMapNum()] = a.GetProp('_CIPCode')
    if fragment is not None:
        if len(fragment.findall('b')) != mol.GetNumBonds():
            raise ValueError('Parser/source bond-count mismatch')
        for b in fragment.findall('b'):
            rb = mol.GetBondBetweenAtoms(index[b.get('B')],index[b.get('E')])
            if rb is None or rb.GetBondTypeAsDouble()!=float(b.get('Order','1')):
                raise ValueError('Parser/source bond mismatch')
            label = b.get('BS')
            if rb.GetBondTypeAsDouble()==1.5 and not rb.IsInRing():
                raise ValueError('Fractional bond outside an aromatic ring: guidance sketch')
            parsed = str(rb.GetStereo())
            if label in ('E','Z') and parsed in ('STEREOE','STEREOZ') and parsed != 'STEREO'+label:
                raise ValueError('Drawn double-bond label disagrees with the parsed bond: '+b.get('id'))
            if label in ('E','Z') and parsed not in ('STEREOE','STEREOZ'):
                warnings.append(dict(source_bond_id=b.get('id'),source_BS=label,rdkit_stereo=str(rb.GetStereo()),
                                     meaning='Drawn double-bond label requires independent review.'))
    mol = Chem.AddHs(mol)
    hydrogen_labels = request.get('hydrogen_labels')
    hydrogen_labels = {str(k):v for k,v in (hydrogen_labels or {}).items()}
    if set(hydrogen_labels)-{str(v) for v in labels.values()}:
        raise ValueError('Unknown heavy parent in hydrogen labels')
    reserved = {v for numbers in hydrogen_labels.values() for v in numbers}
    next_label = max(labels.values(),default=0)+1
    automatic_h = False
    for a in sorted((a for a in mol.GetAtoms() if a.GetAtomicNum()!=1), key=lambda a:a.GetAtomMapNum()):
        hs = sorted((n for n in a.GetNeighbors() if n.GetAtomicNum()==1),key=lambda h:h.GetIdx())
        parent = a.GetAtomMapNum()
        numbers = hydrogen_labels.get(str(parent))
        if numbers is None:
            automatic_h |= bool(hs)
            numbers = []
            for _ in hs:
                while next_label in reserved:
                    next_label += 1
                numbers.append(next_label)
                next_label += 1
        if len(numbers)!=len(hs):
            raise ValueError('Hydrogen inventory mismatch at map '+str(parent))
        for h,number in zip(hs,numbers):
            if type(number)!=int or number<1:
                raise ValueError('Invalid hydrogen label')
            h.SetAtomMapNum(number)
    maps = [a.GetAtomMapNum() for a in mol.GetAtoms()]
    if 0 in maps or len(set(maps))!=len(maps):
        raise ValueError('Missing or nonunique atom labels')
    mol = Chem.RenumberAtoms(mol, sorted(range(len(maps)),key=maps.__getitem__))
    formula = rdMolDescriptors.CalcMolFormula(mol)
    charge = Chem.GetFormalCharge(mol)
    radical_centres = [a.GetAtomMapNum() for a in mol.GetAtoms() if a.GetNumRadicalElectrons()]
    multiplicity = 1 + len(radical_centres)
    if request.get('radical_centres',radical_centres)!=radical_centres:
        raise ValueError('Expected radical centre differs from the parsed species')
    if radical_centres:
        features.append(_radical_flag(radical,radical_centres[0]))
    if any(request.get(k,v)!=v for k,v in [('formula',formula),('charge',charge),('multiplicity',multiplicity)]):
        raise ValueError('Expected formula, charge or multiplicity differs from the parsed species')
    if Chem.DetectChemistryProblems(mol):
        raise ValueError('Valence problem in '+name)
    records = []
    for a in mol.GetAtoms():
        node = a.GetProp('source_id') if a.HasProp('source_id') else None
        row = dict(xyz_index_1based=a.GetIdx()+1,map=a.GetAtomMapNum(),element=a.GetSymbol(),formal_charge=a.GetFormalCharge(),
                   source_file=file,source_fragment_id=fid,source_node_id=node)
        if a.GetAtomicNum()==1 and a.GetDegree():
            parent, = a.GetNeighbors()
            row.update(parent_map=parent.GetAtomMapNum(),parent_cdxml_id=parent.GetProp('source_id') if file else None,
                       hydrogen_origin='explicit source hydrogen node' if node else 'expanded source implicit/label hydrogen')
        if file and len(parts)>1:
            row['source_fragment_id'] = node_fragments[node or row['parent_cdxml_id']]
        records.append(row)
    stereo = [dict(map=labels[ids[c['atom_index']]],assignment=c['assignment'],element=c['element']) for c in centres]
    doubles = [dict(maps=[b.GetBeginAtom().GetAtomMapNum(),b.GetEndAtom().GetAtomMapNum()],label=str(b.GetStereo())[-1])
               for b in mol.GetBonds() if str(b.GetStereo()) in ('STEREOE','STEREOZ')]
    facts = dict(name=name,formula=formula,charge=charge,multiplicity=multiplicity,origin=origin,source_file=file,source_fragment_id=fid,
                 source_sha256=fingerprint,numbering='supplied' if 'atom_map' in request else 'tool source order',
                 hydrogen_numbering=('supplied and tool by parent' if automatic_h and hydrogen_labels else
                                     'supplied' if hydrogen_labels else 'tool by parent'),
                 atoms=records,expected_CIP=cip,expected_carbon_CIP={r['map']:cip[r['map']] for r in records if
                 r['element']=='C' and r['map'] in cip},warnings=warnings,uncertainties=features+[w['meaning'] for w in warnings],
                 isomeric_smiles=smiles,stereocentres=stereo,double_bonds=doubles)
    facts['species'] = dict(id=request['id'],name=name,role=request.get('role','endpoint'),origin=origin,
        contributor=request.get('contributor',origin),source=(source['cdxml']+'#'+fid if file else source['smiles']),
        atoms=[r['element'] for r in records],bonds=[[b.GetBeginAtomIdx()+1,b.GetEndAtomIdx()+1] for b in mol.GetBonds()],
        atom_ids=[str(n['map']) for n in records],charge=charge,multiplicity=multiplicity,stereo=[str(k)+v for k,v in cip.items()]
        +['-'.join(map(str,b['maps']))+b['label'] for b in doubles],linear=request.get('linear',mol.GetNumAtoms()>1 and len(Chem.GetMolFrags(mol))==1 and all(
            a.GetDegree()<=1 or (a.GetDegree()==2 and str(a.GetHybridization())=='SP') for a in mol.GetAtoms())))
    if radical_centres:
        facts['radical_centres'] = facts['species']['radical_centres'] = radical_centres
    return mol,facts


def map_bonds(mol):
    return {tuple(sorted((b.GetBeginAtom().GetAtomMapNum(),b.GetEndAtom().GetAtomMapNum()))):b.GetBondTypeAsDouble()
            for b in mol.GetBonds()}


def validate_reaction_mapping(molecules, step):
    sides = []
    identities = []
    for side in ('reactants','products'):
        bonds, atoms = {}, {}
        for key in step[side]:
            mol = molecules[key]
            for a in mol.GetAtoms():
                label = a.GetAtomMapNum()
                if label in atoms:
                    raise ValueError('Duplicate map on '+side)
                atoms[label] = (a.GetAtomicNum(),a.GetIsotope())
            bonds.update(map_bonds(mol))
        sides.append(bonds)
        identities.append(atoms)
    if identities[0]!=identities[1]:
        raise ValueError('Reactant and product map inventories differ')
    before,after = sides
    actual = {p:(before.get(p,0.),after.get(p,0.)) for p in before.keys()|after.keys() if before.get(p)!=after.get(p)}
    declared = {tuple(sorted(c['maps'])):(c['from_order'],c['to_order']) for c in step['changes']}
    if len(declared)!=len(step['changes']) or actual!=declared:
        raise ValueError(f"Bond changes disagree: observed {actual}, declared {declared}")
    return dict(step=step['id'],bond_changes=[dict(maps=list(p),from_order=a,to_order=b) for p,(a,b) in sorted(actual.items())])
