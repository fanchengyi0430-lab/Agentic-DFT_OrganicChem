"""Write the mapped reactants and product of the Diels–Alder example."""
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

from rdkit import Chem
from rdkit.Chem import rdDepictor


def fragment(page, fid, smiles, left):
    mol = Chem.MolFromSmiles(smiles)
    rdDepictor.Compute2DCoords(mol, bondLength=14.4, forceRDKit=True)
    points = mol.GetConformer().GetPositions()
    xmin = min(x for x, y, z in points)
    item = ET.SubElement(page, 'fragment', id=str(fid))
    for atom, (x, y, z) in zip(mol.GetAtoms(), points):
        node = ET.SubElement(item, 'n', id=str(fid + 1 + atom.GetIdx()), p=f'{left+x-xmin:.3f} {80-y:.3f}')
        if atom.GetAtomicNum() != 6:
            node.set('Element', str(atom.GetAtomicNum()))
    for bond in mol.GetBonds():
        node = ET.SubElement(item, 'b', id=str(fid + 7 + bond.GetIdx()),
                             B=str(fid + 1 + bond.GetBeginAtomIdx()), E=str(fid + 1 + bond.GetEndAtomIdx()))
        if bond.GetBondTypeAsDouble() == 2:
            node.set('Order', '2')


def main(folder):
    doc = ET.Element('CDXML', BondLength='14.4')
    page = ET.SubElement(doc, 'page', id='1', BoundingBox='0 0 300 160')
    fragment(page, 10, 'C=CC=C', 22)
    plus = ET.SubElement(page, 't', id='25', p='83 83', Justification='Center')
    ET.SubElement(plus, 's', size='12').text = '+'
    fragment(page, 40, 'C=C', 99)
    ET.SubElement(page, 'arrow', id='30', BoundingBox='135 80 181 80', Tail3D='135 80 0', Head3D='181 80 0',
                  ArrowheadHead='Full', ArrowheadType='Solid', HeadSize='1000', ArrowheadWidth='250')
    fragment(page, 60, 'C1C=CCCC1', 206)
    caption = ET.SubElement(page, 't', id='80', p='138 117', Justification='Center')
    ET.SubElement(caption, 's', size='10').text = 'Diels–Alder reaction'
    ET.indent(doc)
    (Path(folder)/'diels-alder.cdxml').write_bytes(ET.tostring(doc, encoding='utf-8', xml_declaration=True) + b'\n')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent)
