"""Write the ethylene pilot's ChemDraw starting structure."""
from pathlib import Path
import sys
from xml.etree import ElementTree as ET


def main(folder):
    doc = ET.Element('CDXML', BondLength='14.4')
    page = ET.SubElement(doc, 'page', id='1', BoundingBox='0 0 100 80')
    fragment = ET.SubElement(page, 'fragment', id='10')
    ET.SubElement(fragment, 'n', id='11', p='42.8 40')
    ET.SubElement(fragment, 'n', id='12', p='57.2 40')
    ET.SubElement(fragment, 'b', id='13', B='11', E='12', Order='2')
    ET.indent(doc)
    (Path(folder)/'ethylene.cdxml').write_bytes(ET.tostring(doc, encoding='utf-8', xml_declaration=True) + b'\n')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent)
