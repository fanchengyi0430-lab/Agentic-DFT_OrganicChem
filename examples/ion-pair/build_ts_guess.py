"""Set the two reacting distances in the lead's workstation coordinates.

The chloride-end guess also holds the cation: the cation is moved as a rigid body along
Br3 to N7 until that distance is the target the guess freezes."""
import hashlib
import json
from itertools import combinations
from math import acos, degrees, dist
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def main(folder):
    folder = Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    for path,targets,held in [('bridge',[2.31,2.48],None),('cl_end',[2.19,2.60],6.51)]:
        source = HERE/f'lead_search_{path}.xyz'
        rows = [r.split() for r in source.read_text().splitlines()[2:]]
        xyz = [list(map(float,r[1:])) for r in rows]
        before = [dist(xyz[0],p) for p in xyz[1:3]]
        for i,target in enumerate(targets,1):
            xyz[i] = [c+(x-c)*target/before[i-1] for x,c in zip(xyz[i],xyz[0])]
        if held:
            held_before = dist(xyz[6],xyz[2])
            shift = [(n-b)*(held/held_before-1) for n,b in zip(xyz[6],xyz[2])]
            xyz[6:] = [[c+d for c,d in zip(p,shift)] for p in xyz[6:]]
        lines = ['23',f'{path}, frozen-distance starting structure from {source.name}']
        lines.extend('%-2s %14.8f %14.8f %14.8f' % (r[0],*p) for r,p in zip(rows,xyz))
        file = folder/f'ts_guess_{path}.xyz'
        raw = ('\n'.join(lines)+'\n').encode('ascii')
        file.write_bytes(raw)
        xyz = [list(map(float,r.split()[1:])) for r in lines[2:]]
        def d(i,j):
            return dist(xyz[i-1],xyz[j-1])
        a,b = d(1,2),d(1,3)
        bonds = {(1,i) for i in range(2,7)} | {(7,i) for i in range(8,12)}
        bonds.update((8+(i-12)//3,i) for i in range(12,24))
        length,pair = min((d(i,j),[i,j]) for i,j in combinations(range(1,24),2) if (i,j) not in bonds)
        record = dict(file=file.name,sha256=hashlib.sha256(raw).hexdigest(),source=source.name,
                      source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                      pairs=[[1,2],[1,3]],targets_angstrom=targets,before_angstrom=before,after_angstrom=[a,b],
                      n_cl_angstrom=d(7,2),n_br_angstrom=d(7,3),
                      cl_c_br_degrees=degrees(acos((a*a+b*b-d(2,3)**2)/(2*a*b))),
                      shortest_other_nonbonded=dict(atoms=pair,distance_angstrom=length))
        if held:
            record.update(held_pair=[7,3],held_target_angstrom=held,held_before_angstrom=held_before,
                          cation_shift_angstrom=dist(shift,[0,0,0]))
        file.with_suffix('.xyz.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())


if __name__=='__main__':
    main(sys.argv[1])
