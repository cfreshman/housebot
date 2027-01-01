"""Outer angular bounds when the image spans both sides of a horizontal turn.

All statements refer to the stored optical model. No new calibration, depth,
identity, unique inverse or visibility. A shared direction can have two pixels.
"""
from fractions import Fraction as Q
from math import isqrt
import numpy as np


def _root_up(squared):
    """One-sided rational bound for a nonnegative root, exact at zero."""
    scale=1<<48
    n=isqrt((squared.numerator*scale*scale)//squared.denominator)
    return Q(n+(n*n*squared.denominator<squared.numerator*scale*scale),scale)


def horizontal_interval(left,right,stretch):
    """Range of x-s*x^3 over [-1,1] subinterval, endpoints and both stationary values."""
    a,b,s=map(Q,(left,right,stretch))
    if not (-1<=a<=b<=1 and 0<=s<1):
        raise ValueError("outside normalized horizontal lens domain")
    values=[v-s*v**3 for v in (a,b)]
    if 3*s>=1:
        turn2=1/(3*s)
        peak=Q(2,3)*_root_up(turn2)
        if b>=0 and max(a,0)**2<=turn2<=b*b:
            values.append(peak)
        if a<=0 and min(b,0)**2<=turn2<=a*a:
            values.append(-peak)
    return min(values),max(values)


def possible(q,reg,region,margin,dim):
    """Which finite map samples could project to *any* pixel in a rectangle?

    This checks the entire horizontal range of the forward pixel map. This
    membership check is continuous in angle even if projecting to a single
    pixel would force an arbitrary choice of inverse branch.
    """
    lo,hi=np.asarray(region,float).reshape(2,2)
    l,t=np.maximum(lo-np.asarray(margin),0.)
    r,b=np.minimum(hi+np.asarray(margin),1.)
    w,h=dim
    xx=horizontal_interval(2*l-1,2*r-1,reg['stretch'])
    # The camera's direction is mapped to the horizontally deformed sensor.
    z=q[:,2]
    front=z>.06
    scale=np.hypot(q[:,0],q[:,1])
    angle=np.arctan2(scale,z)
    radius=angle*(1+reg['k']*angle**2)*reg['f']
    f=np.divide(radius,scale,out=np.zeros_like(radius),where=scale>0)
    x=q[:,0]*f/(w/2)
    y=(q[:,1]*f+reg['cy'])/h
    return (front & (angle<1.52) & (x>=float(xx[0])) & (x<=float(xx[1]))
            & (y>=t)&(y<=b))
