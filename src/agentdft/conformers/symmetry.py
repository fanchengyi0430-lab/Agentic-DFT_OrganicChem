"""Point operations on Cartesian row vectors about the nuclear-charge centroid."""
from dataclasses import dataclass

import numpy as np

from ..codes.gaussian16.parser import Z_BY_SYMBOL


@dataclass
class Operation:
    kind: str
    matrix: np.ndarray
    permutation: np.ndarray
    sign: int


@dataclass
class Analysis:
    centre: np.ndarray
    operations: list
    residual: float
    linear_axis: np.ndarray | None

    @property
    def kinds(self):
        return sorted({op.kind for op in self.operations if op.kind!='E'})


def needs_symmetrization(found):
    """Select noisy geometries with a proper rotation beyond the leading identity."""
    return found.residual>1e-8 and any(op.sign==1 for op in found.operations[1:])


def rotational_number(rows, tolerance=0.005):
    """Count distinct same-element permutations realised by proper rotations."""
    if len(rows) > 100:
        raise ValueError('geometry exceeds the 100-atom symmetry analysis limit')
    elements = np.array([r[0] for r in rows])
    x = np.array([r[1:] for r in rows], dtype=float)
    if not len(x) or not np.isfinite(x).all():
        raise ValueError('final coordinates unavailable')
    if len(x) == 1:
        return 1
    x -= np.average(x, axis=0, weights=[Z_BY_SYMBOL[e] for e in elements])
    line = np.linalg.eigh(x.T @ x)[1][:,-1]
    different = elements[:,None] != elements
    def match(image, limit):
        distances = np.sum((image[:,None] - x)**2, axis=2)
        distances[different] = np.inf
        return _match(distances, limit**2)
    if _largest(x - (x @ line)[:,None]*line) <= tolerance/2:
        axial = (x @ line)[:,None]*line
        return 2 if match(-axial, tolerance) is not None else 1
    # Two non-collinear images determine a proper rotation, including orders
    # beyond the named operations sampled for symmetrization.
    radii = np.linalg.norm(x, axis=1)
    a = radii.argmax()
    b = np.linalg.norm(np.cross(x, x[a]), axis=1).argmax()
    frame = _frames(x[a], x[b])
    def images(i):
        return x[(elements == elements[i]) & (abs(radii-radii[i]) <= 2*tolerance)]
    permutations = {tuple(range(len(x)))}
    separation = np.linalg.norm(x[a]-x[b])
    for u in images(a):
        for v in images(b):
            if abs(np.linalg.norm(u-v)-separation) > 2*tolerance or np.linalg.norm(np.cross(u,v)) < 1e-12:
                continue
            p = match(x @ frame.T @ _frames(u,v), 3*tolerance)
            if p is not None and tuple(p) not in permutations:
                rotation, = _fit(x, p[None,:], np.ones(1))
                if _largest(x @ rotation - x[p]) <= tolerance:
                    permutations.add(tuple(p))
    return len(permutations)


def _rotations(axes,angle):
    # Rodrigues' formula for a batch of unit axes.
    x,y,z = axes.T
    zero = np.zeros(len(axes))
    skew = np.stack((zero,-z,y,z,zero,-x,-y,x,zero),axis=1).reshape(-1,3,3)
    c = np.cos(angle)
    return c*np.eye(3)+(1-c)*axes[:,:,None]*axes[:,None,:]+np.sin(angle)*skew


def _frames(first,second):
    u = first/np.linalg.norm(first,axis=-1,keepdims=True)
    w = np.cross(u,second)
    w /= np.linalg.norm(w,axis=-1,keepdims=True)
    return np.stack((u,np.cross(w,u),w),axis=-2)


def _axes(x,principal,elements,anchors,tolerance):
    i,j = np.triu_indices(len(x),1)
    same = elements[i]==elements[j]
    axes = np.vstack((principal,x,x[i[same]]+x[j[same]],x[i[same]]-x[j[same]],np.cross(x[i],x[j])))
    # A face axis (e.g. C5 in C60) need not pass through an atom or pair
    # midpoint. Two non-collinear atom images fix a frame up to reflection.
    (a,images_a),(b,images_b) = anchors
    rows,cols = np.where(abs(np.linalg.norm(images_a[:,None]-images_b,axis=2)-np.linalg.norm(a-b))<=2*tolerance)
    u,v = images_a[rows],images_b[cols]
    keep = np.linalg.norm(np.cross(u,v),axis=1)>1e-12
    if keep.any():
        frame = _frames(a,b)
        targets = _frames(u[keep],v[keep])
        for sign in (1,-1):
            rotations = (frame.T*[sign,sign,1]) @ targets
            axes = np.vstack((axes,np.linalg.svd(rotations-np.eye(3))[2][:,-1]))
    lengths = np.linalg.norm(axes,axis=1)
    axes = axes[lengths>1e-12]/lengths[lengths>1e-12,None]
    axes *= np.sign(axes[np.arange(len(axes)),np.abs(axes).argmax(axis=1)])[:,None]
    _,indices = np.unique(axes.round(12),axis=0,return_index=True)
    return axes[np.sort(indices)]


def _candidates(axes,linear_axis):
    eye = np.eye(3)[None,:,:]
    yield 'i',-1,-eye,0
    # Negating a proper rotation includes its inversion product (e.g. -C3 is S6).
    orders = [(2,1,'sigma'),(3,1,'S6'),(4,1,'S4'),(5,1,'S10'),(5,2,'S10'),(6,1,'S3')]
    for n,k,improper in orders:
        directions = axes
        if linear_axis is not None and n!=2:
            if n not in (3,6):
                continue
            directions = linear_axis[None,:]
        for sense in ((1,) if n==2 else (1,-1)):
            angle = sense*k*2*np.pi/n
            matrices = _rotations(directions,angle)
            yield f'C{n}',1,matrices,angle
            yield improper,-1,-matrices,angle


def _match(distances,limit):
    p = distances.argmin(axis=1)
    if np.any(distances[np.arange(len(p)),p]>limit):
        return None
    if len(np.unique(p))==len(p):
        return p
    # A nearest-neighbour tie need not preclude a one-to-one assignment.
    owners = {}
    def assign(i,seen):
        for j in np.flatnonzero(distances[i]<=limit):
            if j not in seen:
                seen.add(j)
                if j not in owners or assign(owners[j],seen):
                    owners[j] = i
                    return True
        return False
    if all(assign(i,set()) for i in range(len(p))):
        for j,i in owners.items():
            p[i] = j
        return p
    return None


def _fit(x,perms,signs):
    """Least-squares orthogonal maps with the specified determinants."""
    u,_,v = np.linalg.svd(x.T @ x[perms])
    u[:,:,-1] *= (signs*np.linalg.slogdet(u @ v)[0])[:,None]
    return u @ v


def _largest(delta):
    return float(np.sqrt(np.max(np.sum(delta*delta,axis=-1))))


def analyse(elements,coordinates,tolerance=0.005):
    x = np.asarray(coordinates,dtype=float)
    elements = np.asarray(elements)
    if not np.isfinite(tolerance) or tolerance<=0:
        raise ValueError('symmetry tolerance must be finite and positive')
    if not len(elements) or x.shape!=(len(elements),3) or not np.isfinite(x).all():
        raise ValueError('expected finite XYZ coordinates for each atom')
    weights = [Z_BY_SYMBOL.get(el,0) for el in elements]
    if not all(weights):
        raise ValueError('unknown element for symmetry analysis')
    centre = np.average(x,axis=0,weights=weights)
    x = x-centre
    identity = Operation('E',np.eye(3),np.arange(len(x)),1)
    result = Analysis(centre,[identity],0.,None)
    if len(x)==1:
        return result
    principal = np.linalg.eigh(x.T @ x)[1].T
    line = principal[-1]
    radii = np.linalg.norm(x,axis=1)
    a = radii.argmax()
    b = np.linalg.norm(np.cross(x,x[a]),axis=1).argmax()
    anchors = [(x[i],x[(elements==elements[i]) & (abs(radii-radii[i])<=3*tolerance)]) for i in (a,b)]
    if _largest(x-(x @ line)[:,None]*line)<=tolerance/2:
        # The continuous linear group has no finite order. Sample D6h (or its
        # end-preserving subgroup) in a frame about the best-fit molecular line.
        result.linear_axis = line
        angles = np.arange(6)[:,None]*np.pi/6
        axes = np.vstack((line,np.cos(angles)*principal[0]+np.sin(angles)*principal[1]))
    else:
        axes = _axes(x,principal,elements,anchors,tolerance)

    # Discard axes in batches using two well-separated atoms before doing full
    # same-element matching. A loose initial screen permits refining a noisy axis.
    different = elements[:,None]!=elements
    known = {(1,tuple(identity.permutation))}
    for kind,sign,matrices,angle in _candidates(axes,result.linear_axis):
        for atom,targets in anchors:
            images = atom @ matrices
            keep = np.zeros(len(images),dtype=bool)
            for target in targets:
                keep |= np.sum((images-target)**2,axis=1)<=(3*tolerance)**2
            matrices = matrices[keep]
            if not len(matrices):
                break
        for m in matrices:
            delta = (x @ m)[:,None,:]-x
            d = np.sum(delta*delta,axis=2)
            d[different] = np.inf
            p = _match(d,(3*tolerance)**2)
            if p is None:
                continue
            key = sign,tuple(p)
            if result.linear_axis is None:
                if key in known:
                    continue
                if angle:
                    fitted, = _fit(x,p[None,:],np.array([sign]))
                    axis = np.linalg.svd(sign*fitted-np.eye(3))[2][-1]
                    # Refine the axis while preserving the candidate's exact rotation angle.
                    candidates = sign*_rotations(np.array([axis,-axis]),angle)
                    m = min((m,*candidates),key=lambda r:_largest(x @ r-x[p]))
            residual = _largest(x @ m-x[p])
            if residual<=tolerance:
                result.operations.append(Operation(kind,m,p,sign))
                result.residual = max(result.residual,residual)
                known.add(key)
    return result


def _group(found):
    # On a non-collinear molecule the atom permutation and determinant determine
    # an orthogonal map uniquely, including reflection through a molecular plane.
    # For a line, retain the actual elements of the sampled D6h representation.
    linear = found.linear_axis is not None
    generators = [(op.permutation,op.matrix if linear else op.sign) for op in found.operations]
    def key(p,m):
        return tuple(p),tuple(m.round(10).flat) if linear else m
    group = [generators[0]]
    seen = {key(*group[0])}
    for p,m in group:
        for q,n in generators:
            product = q[p],m @ n if linear else m*n
            identifier = key(*product)
            if identifier not in seen:
                if len(group)==120:
                    return None
                seen.add(identifier)
                group.append(product)
    perms,actions = zip(*group)
    return np.array(perms),np.array(actions)


def make_exact(elements,coordinates,tolerance=0.005,max_shift=0.005,*,analysis=None):
    """Return (rounded XYZ, record), or (None, reason) if projection is refused."""
    if not np.isfinite(max_shift) or max_shift<0:
        raise ValueError('maximum symmetry shift must be finite and nonnegative')
    found = analysis or analyse(elements,coordinates,tolerance)
    if len(found.operations)<2:
        return None,f'no symmetry within {tolerance} Å; the file was not changed'
    x = np.asarray(coordinates,dtype=float)-found.centre
    group = _group(found)
    if group is None:
        return None,'symmetry operations do not close within 120 elements'
    if found.linear_axis is not None:
        line = found.linear_axis
        perms,matrices = group
        axial = (x @ line)[:,None]*line
        exact = (axial[perms] @ matrices.transpose(0,2,1)).mean(axis=0)
    else:
        perms,signs = group
        exact = x
        for _ in range(32):
            matrices = _fit(exact,perms,signs)
            averaged = (exact[perms] @ matrices.transpose(0,2,1)).mean(axis=0)
            change = _largest(averaged-exact)
            exact = averaged
            if change<1e-13:
                break
    rounded = np.round(exact+found.centre,10)
    written = rounded-np.average(rounded,axis=0,weights=[Z_BY_SYMBOL[el] for el in elements])
    shift = _largest(written-x)
    if shift>max_shift:
        return None,f'symmetry projection would move an atom {shift:.6g} Å (limit {max_shift} Å)'
    if found.linear_axis is None:
        matrices = _fit(written,perms,signs)
    images = written @ matrices
    residual = _largest(images-written[perms])
    for image,p in zip(images,perms):
        residual = max(residual,_largest(image @ matrices-written[perms[:,p]]))
    if residual>=1e-9:
        return None,'symmetry operations or their products exceed the residual limit on rounded coordinates'
    return rounded,dict(tolerance_angstrom=tolerance,operations=len(found.operations),kinds=found.kinds,
                        largest_shift_angstrom=shift,residual_before_angstrom=found.residual,residual_after_angstrom=residual)
