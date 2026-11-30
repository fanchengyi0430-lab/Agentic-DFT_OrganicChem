"""Fresh two-dimensional drawing and independent mol-block stereo read-back."""
import json

from ..intake import canonical


def _bond_order_name(order):
    names = {1: 'single', 1.5: 'aromatic', 2: 'double', 3: 'triple', 4: 'quadruple'}
    return names.get(order, f'order {order:g}')


def round_trip(block, expected_smiles):
    from rdkit import Chem
    parsed = Chem.MolFromMolBlock(block, sanitize=True, removeHs=False)
    if parsed is None or canonical(parsed) != expected_smiles:
        raise ValueError('Depiction round-trip disagrees with the source isomeric SMILES')


def read_back(mol, facts, folder, changes):
    from rdkit import Chem
    from rdkit.Chem import rdDepictor
    from rdkit.Chem.Draw import rdMolDraw2D

    picture = Chem.Mol(mol)
    picture.RemoveAllConformers()
    participating = {k for _,change in changes if 0 in (change['from_order'],change['to_order']) for k in change['maps']}
    for atom in picture.GetAtoms():
        if atom.GetAtomicNum()==1 and not atom.GetNumRadicalElectrons() and atom.GetAtomMapNum() not in participating:
            atom.SetAtomMapNum(0)
    removal = Chem.RemoveHsParameters()
    removal.removeMapped = False
    picture = Chem.RemoveHs(picture,removal)
    rdDepictor.Compute2DCoords(picture, clearConfs=True)
    Chem.WedgeMolBonds(picture,picture.GetConformer())
    block = Chem.MolToMolBlock(picture,includeStereo=True)
    round_trip(block,facts['isomeric_smiles'])
    by_map = {a.GetAtomMapNum():a for a in picture.GetAtoms()}
    notes = {label:[str(label)] if label else [] for label in by_map}
    for c in facts['stereocentres']:
        notes[c['map']].append(c['assignment'])
    for row in facts['double_bonds']:
        a,b = [by_map[k].GetIdx() for k in row['maps']]
        picture.GetBondBetweenAtoms(a,b).SetProp('bondNote',row['label'])
    highlight = set()
    pairs = []
    order_changes = []
    for step_id,change in changes:
        a,b = change['maps']
        kind = 'forming' if change['from_order']==0 else 'breaking' if change['to_order']==0 else None
        if a not in by_map and b not in by_map:
            continue
        if not kind:
            before = _bond_order_name(change['from_order'])
            after = _bond_order_name(change['to_order'])
            order_changes.append(f'{step_id}: {a}–{b}: {before} to {after}')
            continue
        pairs.append(f'{step_id}: {kind} {a}–{b}')
        for label in (a,b):
            if label in by_map:
                highlight.add(by_map[label].GetIdx())
                note = f'{kind} {a}-{b}'
                if note not in notes[label]:
                    notes[label].append(note)
    for label,values in notes.items():
        by_map[label].SetAtomMapNum(0)
        if values:
            by_map[label].SetProp('atomNote',', '.join(values))
    drawer = rdMolDraw2D.MolDraw2DSVG(-1,-1,noFreetype=True)
    drawer.drawOptions().scalingFactor = 44
    drawer.drawOptions().annotationFontScale = .65
    drawer.drawOptions().prepareMolsBeforeDrawing = False
    drawer.drawOptions().padding = 0.15
    drawer.DrawMolecule(picture,highlightAtoms=sorted(highlight))
    drawer.FinishDrawing()
    (folder/'readback.svg').write_text(drawer.GetDrawingText(),encoding='utf8',newline='\n')
    (folder/'readback.mol').write_text(block,encoding='utf8',newline='\n')
    record = dict(facts, changed_pairs=pairs, bond_order_changes=order_changes, round_trip_smiles=facts['isomeric_smiles'])
    (folder/'facts.json').write_text(json.dumps(record,indent=2,ensure_ascii=False)+'\n',encoding='utf8',newline='\n')
    return record


def markdown(records):
    lines = ['# Structure read-back','']
    for f in records:
        key = f['species']['id']
        lines += ['## '+f['name'],'',f'![Redrawn molecular graph]({key}/readback.svg)','',
                  f"{f['formula']} · charge {f['charge']} · multiplicity {f['multiplicity']} · {f['origin']}",
                  '',f"Isomeric SMILES `{f['isomeric_smiles']}`",'',
                  'Stereocentres: '+(', '.join(f"{c['map']} {c['assignment']}" for c in f['stereocentres']) or 'none'),
                  'Double-bond labels: '+(', '.join(f"{b['maps']} {b['label']}" for b in f['double_bonds']) or 'none'),
                  'Atom numbering: '+f['numbering']+'. Hydrogen numbering: '+f['hydrogen_numbering']+'.','']
        for a in f['atoms']:
            if a['map'] in f.get('radical_centres',[]):
                lines.extend([f"Unpaired electron on {a['element']}{a['map']} (doublet).",''])
        lines += [f'- {item}' for item in f['changed_pairs']+f['bond_order_changes']+f['uncertainties']]
        lines += ['',f'[Atom records and source fingerprint]({key}/facts.json)','']
    return '\n'.join(lines)
