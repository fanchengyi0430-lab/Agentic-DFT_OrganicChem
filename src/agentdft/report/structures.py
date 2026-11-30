"""Orthographic molecular drawings from numbered atoms and planned bonds."""
from itertools import combinations
from math import cos, dist, hypot, radians, sin
from xml.sax.saxutils import escape
from ..gates.geometry import cross, dot, principal_frame, unit

COLORS = {'C':'#b0b3b5', 'H':'white', 'O':'#ef7772', 'N':'#85a8ef', 'F':'#9ad798',
          'Cl':'#96cf85', 'S':'#efcc60', 'P':'#efad69', 'Br':'#d79880', 'I':'#bd9ed2'}


def principal_axes(points):
    _,vectors,_ = principal_frame(points)
    axes = [list(v) for v in vectors]
    for a in axes:
        if next(x for x in a if abs(x)>1e-9) < 0:
            a[:] = [-v for v in a]
    def extent(axis):
        v = [dot(axis,p) for p in points]
        return round(max(v)-min(v),9)
    return sorted(axes,key=extent)


def view(symbols, xyz):
    heavy = [i for i,s in enumerate(symbols) if s != 'H'] or list(range(len(xyz)))
    center = [sum(xyz[i][k] for i in heavy)/len(heavy) for k in range(3)]
    points = [tuple(x-c for x,c in zip(p,center)) for p in xyz]
    # Resolve signs and degenerate principal axes in an atom-numbered molecular frame.
    ordered = [points[i] for i in heavy] + points
    x = unit(next((p for p in ordered if hypot(*p)>1e-9),(1,0,0)))
    z = next((cross(x,p) for p in ordered if hypot(*cross(x,p))>1e-9),None)
    z = unit(z or cross(x,min(((1,0,0),(0,1,0),(0,0,1)),key=lambda a:abs(dot(a,x)))))
    points = [tuple(round(dot(p,a),11) for a in (x,cross(z,x),z)) for p in points]
    axes = principal_axes([points[i] for i in heavy])
    candidates = [(a,axes[(i+1)%3]) for i,a in enumerate(axes)]
    for angle in (25,50):
        for axis in axes[1:]:
            for sign in (1,-1):
                c,s = cos(radians(angle)), sign*sin(radians(angle))
                candidates.append(([c*x+s*y for x,y in zip(axes[0],cross(axis,axes[0]))],axis))
    best, choice = -1,None
    for i,(normal,horizontal) in enumerate(candidates):
        vertical = cross(normal,horizontal)
        projected = [(dot(p,horizontal),dot(p,vertical),dot(p,normal)) for p in points]
        score = min((dist(projected[a][:2],projected[b][:2]) for a,b in combinations(heavy,2)),default=0)
        if score > best+1e-9:
            best, choice = score,(i+1,projected)
    return choice


def drawing(record, level):
    state, species = record['state'], record['species']
    symbols = species['atoms']
    xyz = [tuple(map(float,r[1:])) for r in record['geometry']]
    candidate, points = view(symbols,xyz)
    xs,ys,zs = zip(*points)
    scale = min(70,390/max(max(xs)-min(xs),.01))
    centers = [(240+(x-(min(xs)+max(xs))/2)*scale,40+(max(ys)-y)*scale) for x,y,z in points]
    radii = [(8 if s=='H' else 15)*(1+.16*((z-min(zs))/max(max(zs)-min(zs),.01)-.5)) for s,z in zip(symbols,zs)]
    changing = {tuple(sorted(pair)):word for word in ('forming','breaking') for pair in (record.get('step') or {}).get(word,[])}
    bonds = sorted(set(tuple(sorted(pair[:2])) for pair in species['bonds']) | changing.keys())
    caption = state['name']+' — '+record['kind']+' (verified'+(', agent-proposed' if state['origin']=='agent-proposed' else '')+')'
    details = level
    if record['kind']=='transition state':
        details += f" · imaginary frequency {abs(record['imaginary'][0]):.1f}i cm⁻¹"
    pair_names, distances = [], []
    for (a,b),word in changing.items():
        d = f'{dist(xyz[a-1],xyz[b-1]):.2f} Å'
        pair_names.append(f'{word} {symbols[a-1]}{a}–{symbols[b-1]}{b}, {d}')
        distances.append((a,b,d))
    base = max(y for x,y in centers)+47
    width = max(480, max(len(caption)*9,len(details)*8)+32)
    left = (480-width)/2
    description = caption+'. '+details+'.'+(' Dashed pairs: '+'; '.join(pair_names)+'.' if pair_names else '')
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="480" viewBox="{left:g} 0 {width} {base+40:.2f}" data-view-candidate="{candidate}">',
           '<title>'+escape(description)+'</title>', '<desc>'+escape(description)+'</desc>',
           f'<rect x="{left:g}" width="100%" height="100%" fill="white"/>',
           '<g font-family="sans-serif" text-anchor="middle" fill="black">']
    order = sorted(range(len(points)),key=lambda i:(round(zs[i],9),i))
    labels = []
    for k,i in enumerate(order):
        x,y = centers[i]
        for a,b in bonds:
            if i+1 not in (a,b):
                continue
            j = (b if i+1==a else a)-1
            u,v = centers[j]
            dash = ' stroke-dasharray="5 4"' if (a,b) in changing else ''
            weight = 2.8 if zs[i]>zs[j] else 1.8
            svg.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{(x+u)/2:.2f}" y2="{(y+v)/2:.2f}" stroke="#444" stroke-width="{weight}"{dash}/>')
        svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radii[i]:.2f}" fill="{COLORS.get(symbols[i],"#d0c9ba")}" stroke="#222"/>')
        if symbols[i]!='H' or any(i+1 in pair for pair in changing):
            label = symbols[i]+str(i+1)
            def clear(pos):
                return all(dist(pos,centers[j])>radii[j]+len(label)*3 for j in order[k+1:])
            offsets = [(0,0),*((22*cos(radians(t)),22*sin(radians(t))) for t in range(0,360,45))]
            u,v = next(((x+dx,y+dy) for dx,dy in offsets if clear((x+dx,y+dy))),(x,y))
            labels.append(f'<text x="{u:.2f}" y="{v+4:.2f}" font-size="12">{label}</text>')
    svg.extend(labels)
    for a,b,d in distances:
        x,y = centers[a-1]
        u,v = centers[b-1]
        mx,my = (x+u)/2,(y+v)/2
        length = hypot(x-u,y-v) or 1
        nx,ny = (v-y)/length,(x-u)/length
        positions = [(mx+t*nx,my+t*ny) for t in (8,-8,16,-16,24,-24)]
        def clearance(pos):
            return min(hypot(max(abs(px-pos[0])-18,0),max(abs(py-pos[1])-6,0))-r
                       for (px,py),r in zip(centers,radii))
        lx,ly = next((p for p in positions if clearance(p)>1),max(positions,key=clearance))
        svg.append(f'<text x="{lx:.2f}" y="{ly+4:.2f}" font-size="12" stroke="white" stroke-width="3" paint-order="stroke">{d}</text>')
    for offset,size,line in ((0,16,caption),(22,14,details)):
        svg.append(f'<text x="240" y="{base+offset:.2f}" font-size="{size}">{escape(line)}</text>')
    return '\n'.join([*svg,'</g></svg>','']), caption, details, candidate
