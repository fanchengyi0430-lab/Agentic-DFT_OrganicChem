"""Build symmetry-adapted starting geometries and check all operations on the written XYZ."""
import hashlib
import json
from itertools import permutations, product
from math import cos, dist, hypot, pi, radians, sin, sqrt
from pathlib import Path
import sys


def tetrahedron():
    axes = [tuple(v/sqrt(3) for v in t) for t in
            ((1,1,1),(1,-1,-1),(-1,1,-1),(-1,-1,1))]
    carbons = [tuple(1.50*v for v in t) for t in axes]
    rows = [('N',(0,0,0)),*(('C',p) for p in carbons)]
    for i,t in enumerate(axes):
        for j,u in enumerate(axes):
            if i==j:
                continue
            dot = sum(a*b for a,b in zip(t,u))
            w = [a-dot*b for a,b in zip(u,t)]
            rows.append(('H',tuple(c+1.09*(b/3-2*sqrt(2)*a/(3*hypot(*w)))
                                   for c,b,a in zip(carbons[i],t,w))))
    return rows,axes[-1]


def methyl(halide,length):
    angle = radians(108.5)
    rows = [('C',(0,0,0)),(halide,(0,0,length))]
    for k in range(3):
        a = k*2*pi/3
        rows.append(('H',(1.09*sin(angle)*cos(a),1.09*sin(angle)*sin(a),1.09*cos(angle))))
    return rows


def images(key,point):
    if key in ('cl','br'):
        yield point                 # Every operation fixes the origin.
    elif key.startswith('me'):
        x,y,z = point
        for k,reflection in product(range(3),(1,-1)):
            c,s = cos(k*2*pi/3),sin(k*2*pi/3)
            yield (x*c-y*s*reflection,x*s+y*c*reflection,z)
    else:
        axis = (-1,-1,1)
        for perm in permutations(range(3)):
            for signs in product((1,-1),repeat=3):
                if signs[0]*signs[1]*signs[2]!=1:
                    continue
                if key!='nme4' and tuple(axis[i]*s for i,s in zip(perm,signs))!=axis:
                    continue
                yield tuple(point[i]*s for i,s in zip(perm,signs))


def mapped_sdf(key, written):
    """Keep charges, atom maps and the eight-decimal coordinates in the exchange copy."""
    facts = json.loads((Path(__file__).resolve().parent/'readback'/key/'facts.json').read_bytes())
    bonds = facts['species']['bonds']
    lines = [key,'  agentdft          3D','Analytic symmetry-built starting geometry',
             '  0  0  0     0  0            999 V3000','M  V30 BEGIN CTAB',
             f'M  V30 COUNTS {len(written)} {len(bonds)} 0 0 0','M  V30 BEGIN ATOM']
    for i,(atom,(el,p)) in enumerate(zip(facts['atoms'],written,strict=True),1):
        if atom['element']!=el:
            raise ValueError(f'{key}: read-back atom order differs from the seed')
        charge = f" CHG={atom['formal_charge']}" if atom['formal_charge'] else ''
        xyz = ' '.join(f'{x:.8f}' for x in p)
        lines.append(f"M  V30 {i} {el} {xyz} {atom['map']}{charge}")
    lines.append('M  V30 END ATOM')
    if bonds:
        lines.append('M  V30 BEGIN BOND')
        lines.extend(f'M  V30 {i} 1 {a} {b}' for i,(a,b) in enumerate(bonds,1))
        lines.append('M  V30 END BOND')
    return ('\n'.join([*lines,'M  V30 END CTAB','M  END','$$$$',''])).encode('ascii')


def main(folder):
    folder = Path(folder)
    cation,axis = tetrahedron()
    for key in ('cl','br','nme4','mebr','mecl','nme4cl','nme4br'):
        params = {}
        if key in ('cl','br'):
            rows,group = [(key.title(),(0,0,0))],'Kh'
        elif key.startswith('me'):
            element = key[2:].title()
            length = 1.95 if element=='Br' else 1.79
            rows,group = methyl(element,length),'C3v'
            params.update(c_halogen_angstrom=length,c_h_angstrom=1.09,halogen_c_h_degrees=108.5,
                          azimuth_degrees=[0,120,240])
        else:
            rows,group = cation,'Td'
            params.update(n_c_angstrom=1.50,c_h_angstrom=1.09,hydrogens='anti to the other N-C bonds')
            if key!='nme4':
                element = key[4:].title()
                length = 3.50 if element=='Cl' else 3.70
                rows,group = [(element,tuple(-length*v for v in axis)),*cation],'C3v'
                params.update(n_halogen_angstrom=length,axis='opposite C4')
        dest = folder/'prepared'/key
        dest.mkdir(parents=True,exist_ok=True)
        lines = [str(len(rows)),f'{key}, {group} starting geometry built by build_structures.py']
        lines.extend('%-2s %14.8f %14.8f %14.8f' % (symbol,*p) for symbol,p in rows)
        raw = ('\n'.join(lines)+'\n').encode('ascii')
        (dest/'seed.xyz').write_bytes(raw)
        (folder/(key+'.xyz')).write_bytes(raw)
        written = [(r.split()[0],list(map(float,r.split()[1:]))) for r in raw.decode().splitlines()[2:]]
        sdf = mapped_sdf(key,written)
        (dest/'seed.sdf').write_bytes(sdf)
        (dest/'organic-candidates.sdf').write_bytes(sdf)
        deviation = max(min(dist(image,q) for el,q in written if el==symbol)
                        for symbol,p in written for image in images(key,p))
        if deviation>=1e-6:
            raise ValueError(f'{key}: symmetry lost in written coordinates')
        record = dict(file='seed.xyz',sha256=hashlib.sha256(raw).hexdigest(),point_group=group,
                      parameters=params,max_deviation_angstrom=deviation)
        (dest/'preparation.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())


if __name__=='__main__':
    main(sys.argv[1])
