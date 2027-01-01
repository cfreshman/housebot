"""Outer bounds on the position of one common point in two image regions.

Each optical model supplies a conservative box of forward directions BEFORE
rotation. The half-space construction and all decisions use rational arithmetic
on the stored values. This is neither a 3D object box nor an identity test.
"""
from fractions import Fraction as F
from itertools import combinations
from math import floor, ceil


def _dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def _cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _sides(origin, rotation, basis, box):
    # For a row bearing q in camera coordinates, the displayed ray is
    # C + t*q*R*B. Transform planes by the actual inverse, avoiding the
    # assumption that stored finite-precision rotations are exactly orthogonal.
    o = tuple(map(F,origin))
    M = [tuple(_dot(tuple(map(F,r)),col) for col in zip(*basis)) for r in rotation]
    x,y,z = (_cross(M[i],M[(i+1)%3]) for i in (1,2,0))
    sign = _dot(M[0],x)
    if not sign or box[2][0]<=0:
        raise ValueError("non-forward or singular projection")
    orient = 1 if sign>0 else -1
    for axis,limits in zip((x,y),box[:2]):
        slopes = [u/v for u in limits for v in box[2]]
        low,high = min(slopes),max(slopes)
        if low>=high:
            raise ValueError("insufficient angular extent")
        for slope,d in ((low,orient),(high,-orient)):
            n = tuple(d*(a-slope*b) for a,b in zip(axis,z))
            yield n,_dot(n,o)


def _inside(planes,point,scale):
    return all(_dot(n,point)>=k*scale for n,k in planes)


def _solve(planes):
    # Each frustum is pointed. Every nonempty intersection therefore has
    # a vertex. A nontrivial recession cone has an extreme ray incident to
    # at least two independent active planes. Plane offsets vanish for rays.
    pairs = {}
    unbounded = False
    for i,j in combinations(range(len(planes)),2):
        e = _cross(planes[i][0],planes[j][0])
        pairs[i,j] = e
        if not any(e):
            continue
        if _inside(planes,e,0) or _inside(planes,tuple(-x for x in e),0):
            unbounded=True
    vertices=set()
    for i,j,k in combinations(range(len(planes)),3):
        det = _dot(planes[i][0],pairs[j,k])
        if not det:
            continue
        # Homogeneous Cramer's rule. Test directly before dividing.
        u,v,w = planes[i][1],planes[j][1],planes[k][1]
        scale = 1 if det>0 else -1
        p=tuple(scale*(u*a-v*b+w*c) for a,b,c in zip(pairs[j,k],pairs[i,k],pairs[i,j]))
        if _inside(planes,p,abs(det)):
            vertices.add(tuple(x/abs(det) for x in p))
    if not vertices:
        return dict(status='disjoint-under-model')
    if unbounded:
        return dict(status='no-finite-outer-bound')
    # Outward decimal rounding for reports. No decision uses rounded values.
    low = [floor(min(a)*1000000)/1000000 for a in zip(*vertices)]
    high = [ceil(max(a)*1000000)/1000000 for a in zip(*vertices)]
    return dict(status='conditional-outer-bound',lowerXYZ=low,upperXYZ=high)


def enclose(rays, regs, basis, boxes):
    """Necessary constraints on a shared point. No camera lookup or acquisition."""
    if len(rays)!=len(regs) or len(rays)!=len(boxes) or len(rays)<2:
        raise ValueError("unpaired viewing regions")
    B=[tuple(map(F,row)) for row in basis]
    planes=[p for ray,reg,box in zip(rays,regs,boxes)
            for p in _sides(ray['originXYZ'],reg['R_world_to_camera'],B,box)]
    return _solve(planes)
