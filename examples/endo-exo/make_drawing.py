"""Write the mapped reactants and wedge-labelled adducts of the competing-pathways example."""
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

from rdkit import Chem
from rdkit.Chem import rdDepictor


def fragment(page, fid, smiles, left):
    mol = Chem.MolFromSmiles(smiles)
    rdDepictor.Compute2DCoords(mol, bondLength=14.4, forceRDKit=True)
    Chem.WedgeMolBonds(mol, mol.GetConformer())
    points = mol.GetConformer().GetPositions()
    xmin = min(x for x, y, z in points)
    item = ET.SubElement(page, 'fragment', id=str(fid))
    for atom, (x, y, z) in zip(mol.GetAtoms(), points):
        node = ET.SubElement(item, 'n', id=str(fid + 1 + atom.GetIdx()), p=f'{left+x-xmin:.3f} {80-y:.3f}')
        if atom.GetAtomicNum() != 6:
            node.set('Element', str(atom.GetAtomicNum()))
    for bond in mol.GetBonds():
        node = ET.SubElement(item, 'b', id=str(fid + 1 + mol.GetNumAtoms() + bond.GetIdx()),
                             B=str(fid + 1 + bond.GetBeginAtomIdx()), E=str(fid + 1 + bond.GetEndAtomIdx()))
        direction = bond.GetBondDir()
        if direction in (Chem.BondDir.BEGINWEDGE, Chem.BondDir.BEGINDASH):
            node.set('Display', 'WedgeBegin' if direction == Chem.BondDir.BEGINWEDGE else 'WedgedHashBegin')
        if bond.GetBondTypeAsDouble() == 2:
            node.set('Order', '2')


def main(folder):
    doc = ET.Element('CDXML', BondLength='14.4')
    page = ET.SubElement(doc, 'page', id='1', BoundingBox='0 0 402 160')
    fragment(page, 10, 'C1=CC=CC1', 12)
    plus = ET.SubElement(page, 't', id='25', p='48 83', Justification='Center')
    ET.SubElement(plus, 's', size='12').text = '+'
    fragment(page, 40, 'C1=CC(=O)OC1=O', 62)
    ET.SubElement(page, 'arrow', id='30', BoundingBox='129 80 166 80', Tail3D='129 80 0', Head3D='166 80 0',
                  ArrowheadHead='Full', ArrowheadType='Solid', HeadSize='1000', ArrowheadWidth='250')
    fragment(page, 70, '[C@H]12C=C[C@H](C1)[C@@H]1[C@H]2C(OC1=O)=O', 181)
    fragment(page, 110, '[C@H]12C=C[C@H](C1)[C@H]1[C@@H]2C(OC1=O)=O', 290)
    for tid, x, y, label in [(150,214,120,'endo'), (151,323,120,'exo'), (152,193,145,'Competing Diels–Alder additions')]:
        caption = ET.SubElement(page, 't', id=str(tid), p=f'{x} {y}', Justification='Center')
        ET.SubElement(caption, 's', size='10').text = label
    ET.indent(doc)
    (Path(folder)/'endo-exo.cdxml').write_bytes(ET.tostring(doc, encoding='utf-8', xml_declaration=True) + b'\n')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent)
