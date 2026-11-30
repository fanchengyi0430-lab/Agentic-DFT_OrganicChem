"""Write the ion-pair substitution drawing, retaining both charged fragments on each side."""
from pathlib import Path
import sys
from xml.etree import ElementTree as ET


def main(folder):
    doc = ET.Element('CDXML',BondLength='14.4')
    page = ET.SubElement(doc,'page',id='1',BoundingBox='0 0 360 120')
    def fragment(fid,nodes,edges):
        frag = ET.SubElement(page,'fragment',id=str(fid))
        for i,(z,charge,x,y) in enumerate(nodes,1):
            n = ET.SubElement(frag,'n',id=str(fid+i),p=f'{x} {y}')
            if z!=6:
                n.set('Element',str(z))
            if charge:
                n.set('Charge',str(charge))
        for i,(a,b) in enumerate(edges,1):
            ET.SubElement(frag,'b',id=str(fid+len(nodes)+i),B=str(fid+a),E=str(fid+b))
    for offset,start,incoming,bound in [(0,10,17,35),(185,60,35,17)]:
        x = offset+25
        fragment(start,[(7,1,x,50),*((6,0,x+dx,50+dy) for dx,dy in
                       [(12,10),(12,-10),(-12,10),(-12,-10)])],[(1,i) for i in range(2,6)])
        fragment(start+10,[(incoming,-1,x+36,50)],[])
        plus = ET.SubElement(page,'t',id=str(start+15),p=f'{x+56} 53')
        ET.SubElement(plus,'s',size='12').text = '+'
        fragment(start+20,[(6,0,x+77,50),(bound,0,x+92,50)],[(1,2)])
    ET.SubElement(page,'arrow',id='100',BoundingBox='135 50 174 50',Tail3D='135 50 0',
                  Head3D='174 50 0',ArrowheadHead='Full',ArrowheadType='Solid',HeadSize='1000',ArrowheadWidth='250')
    ET.indent(doc)
    (Path(folder)/'ion-pair.cdxml').write_bytes(ET.tostring(doc,encoding='utf-8',xml_declaration=True)+b'\n')


if __name__=='__main__':
    main(sys.argv[1] if len(sys.argv)>1 else Path(__file__).resolve().parent)
