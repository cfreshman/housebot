"""Native mask geometry in exact integer image_region crops, no models or storage.

Coordinates use parent-image edge units. Pixel (i,j) occupies [i,i+1) x [j,j+1).
"""
from base64 import b64encode, b64decode
import hashlib
import math
from pathlib import Path
import zlib

import numpy as np

CODEC = 'row-major-packbits-big-zlib-v1'
FRAME = 'parent-image-pixels'


def _binary(mask):
    a = np.asarray(mask)
    if (a.ndim != 2 or min(a.shape) < 1 or a.dtype.kind not in 'biuf'
            or (a.dtype.kind != 'b' and not np.all((a==0)|(a==1)))):
        raise ValueError('native two-dimensional binary mask required')
    return a.astype(bool,copy=False)


def _dims(parent_size,crop_bounds):
    # Use image_region's effective integer edges. Do not re-round a request.
    size = [*parent_size,*crop_bounds]
    if not all(isinstance(x,(int,np.integer)) and not isinstance(x,bool) for x in size):
        raise ValueError('integer parent size and crop edges required')
    w,h,l,t,r,b = map(int,size)
    if not (0<=l<r<=w and 0<=t<b<=h):
        raise ValueError('crop outside parent')
    return w,h,l,t,r,b


def _geometry(mask,parent_size,crop_bounds):
    a = _binary(mask)
    w,h,l,t,r,b = _dims(parent_size,crop_bounds)
    if a.shape != (b-t,r-l):
        raise ValueError('mask must use the native crop raster')
    return a,w,h,l,t,r,b


def _bitmap_hash(w,h,bits):
    return hashlib.sha256(('mask-v1 %d %d\n'%(w,h)).encode('ascii')+bits).hexdigest()


def encode_mask(mask):
    a = _binary(mask)
    h,w = a.shape
    bits = np.packbits(a,axis=None,bitorder='big').tobytes()
    return dict(encoding=CODEC,width=w,height=h,sha256=_bitmap_hash(w,h,bits),
                data=b64encode(zlib.compress(bits)).decode('ascii'))


def decode_mask(encoded):
    w,h = encoded['width'],encoded['height']
    if type(w) is not int or type(h) is not int or w<=0 or h<=0:
        raise ValueError('invalid raster dimensions')
    if encoded['encoding']=='row-major one-runs start,length':
        a = np.zeros(w*h,dtype=bool)
        end = 0
        for start,n in encoded['runs']:
            if type(start) is not int or type(n) is not int or start<end or n<=0 or start+n>w*h:
                raise ValueError('invalid or overlapping one-runs')
            end = start+n
            a[start:end] = True
        return a.reshape(h,w)
    if encoded['encoding']!=CODEC:
        raise ValueError('unsupported mask encoding')
    n = (w*h+7)//8
    unpacker = zlib.decompressobj()
    bits = unpacker.decompress(b64decode(encoded['data'],validate=True),n+1)
    if (len(bits)!=n or not unpacker.eof or unpacker.unused_data or unpacker.unconsumed_tail
            or _bitmap_hash(w,h,bits)!=encoded['sha256']
            or (bits[-1] & ((1<<((-w*h)%8))-1))):
        raise ValueError('invalid mask content or digest')
    return np.unpackbits(np.frombuffer(bits,np.uint8),count=w*h,bitorder='big').reshape(h,w).astype(bool)


def _edges(a):
    # Coalesce contiguous edges of each orientation without simplifying holes.
    for flat in (True,False):
        arr = a if flat else a.T
        sides = np.diff(arr.astype(np.int8),axis=0,prepend=np.int8(0),append=np.int8(0))
        for sign in (1,-1):
            match = sides==sign
            starts = np.nonzero(match & ~np.pad(match[:,:-1],((0,0),(1,0))))
            ends = np.nonzero(match & ~np.pad(match[:,1:],((0,0),(0,1))))
            yield flat,sign,starts[0],starts[1],ends[1]+1


def contour_segments(mask,*,parent_size,crop_bounds):
    """Exact lattice segments, oriented clockwise around foreground cells."""
    a,_,_,l,t,_,_ = _geometry(mask,parent_size,crop_bounds)
    pieces = []
    for flat,sign,k,x,y in _edges(a):
        if (sign<0)==flat:
            x,y = y,x
        edges = np.column_stack((x,k,y,k) if flat else (k,x,k,y))
        pieces.append(edges+[l,t,l,t])
    return np.vstack(pieces).astype(int).tolist()


def _primitive(x,d):
    # Exact integral of hypot(x,d) on a straight boundary, including d=0.
    out = x*np.hypot(x,d)
    valid = d!=0
    out[valid] += (d[valid]**2)*np.arcsinh(x[valid]/d[valid])
    return .5*out

def measure_mask(mask,*,parent_size,crop_bounds):
    a,w,h,l,t,r,b = _geometry(mask,parent_size,crop_bounds)
    ys,xs = np.nonzero(a)
    area = len(xs)
    if not area:
        raise ValueError('empty mask has no center')
    cx = (int(xs.sum())+area/2)/area
    cy = (int(ys.sum())+area/2)/area
    # Raster-order tie break for the nearest occupied pixel center, always
    # inside a foreground pixel even with disjoint components or holes.
    dx = xs.astype(float)*area - int(xs.sum())
    dy = ys.astype(float)*area - int(ys.sum())
    idx = int(np.argmin(dx*dx+dy*dy))
    center = [int(xs[idx])+l+.5,int(ys[idx])+t+.5]
    xmin,xmax,ymin,ymax = map(int,(xs.min(),xs.max(),ys[0],ys[-1]))
    limits = [l+xmin,t+ymin,l+xmax+1,t+ymax+1]
    centroid = [l+cx,t+cy]
    perimeter = segments = 0
    radial = maximum = 0.
    for flat,_,fixed,start,stop in _edges(a[ymin:ymax+1,xmin:xmax+1]):
        if not len(start):
            continue
        ax,ay = (cx-xmin,cy-ymin) if flat else (cy-ymin,cx-xmin)
        q = np.abs(fixed-ay)
        segments += len(start)
        perimeter += int((stop-start).sum())
        radial += float(np.sum(_primitive(stop-ax,q)-_primitive(start-ax,q)))
        maximum = max(maximum,float(np.hypot(np.maximum(abs(start-ax),abs(stop-ax)),q).max()))
    bottom = xs[ys==ymax]
    foot = int(bottom[np.argmin(abs(bottom+.5-cx))])
    touched = [key for key,v in zip(('left','top','right','bottom'),
                                   (xmin==0,ymin==0,xmax+1==r-l,ymax+1==b-t)) if v]
    xf,yf = xs+.5-cx,ys+.5-cy
    xx,yy,xy = float(np.mean(xf*xf)),float(np.mean(yf*yf)),float(np.mean(xf*yf))
    shape = dict(perimeterPx=perimeter,contourSegments=segments,
                 contourFormat='exact lattice edges including holes via contour_segments and encoded mask',
                 radiusBasis='mean distance to area centroid integrated over exposed pixel edges',
                 maxRadiusPx=maximum,areaEquivalentRadiusPx=math.sqrt(area/math.pi),
                 fillFraction=area/((xmax+1-xmin)*(ymax+1-ymin)),
                 centralMomentsPx2=[xx+1/12,xy,yy+1/12],
                 centroidInMask=bool(a[math.floor(cy),math.floor(cx)]),
                 centerShiftPx=math.dist(center,centroid),
                 touchesCrop=touched,bottomOccupiedPixels=len(bottom),
                 bottomInteriorPoint=[l+foot+.5,t+ymax+.5])
    digest = _bitmap_hash(r-l,b-t,np.packbits(a,axis=None,bitorder='big').tobytes())
    return dict(center=center,centroid=centroid,interiorPoint=center.copy(),area=area,
                radius=radial/perimeter,bounds=limits,coordinateFrame=FRAME,
                maskSha256=digest,parentSize=[w,h],cropBounds=[l,t,r,b],shape=shape)


def overlay_mask(image,mask,*,parent_size,crop_bounds):
    """Tint only the selected pixels on an RGB copy. No resampling or file writes."""
    from PIL import Image
    a,w,h,l,t,r,b = _geometry(mask,parent_size,crop_bounds)
    if image.size not in ((w,h),(r-l,b-t)):
        raise ValueError('image must be the exact parent or crop raster')
    x,y = (l,t) if image.size==(w,h) else (0,0)
    out = image.convert('RGB')
    plane = Image.fromarray(a.astype(np.uint8)*108)
    out.paste((0,220,246),(x,y,x+r-l,y+b-t),plane)
    return out

def _calibrated(state,ray):
    from spatial_query import map_transform
    from rectangle_bounds import _profile
    from floor_contact import _source
    tr,B,th = map_transform(Path(state))
    reg = _profile(Path(state),ray,th,B)
    return tr,B,th,reg,_source(ray)


def _direction(B,reg,uv):
    from spatial_query import rays
    from camera_lens import camera_points_to_uv
    from world_region import broad_outer
    d,ok = rays([uv],reg,B)
    if not ok[0]:
        raise ValueError('pixel outside calibrated lens support')
    q = d @ B.T @ np.asarray(reg['R_world_to_camera']).T
    primary,valid = camera_points_to_uv(q,reg)
    inverse = np.vstack((primary[valid],broad_outer(q,reg)))
    if not len(inverse) or float(np.linalg.norm(inverse-uv,axis=1).min())>1e-6:
        raise ValueError('pixel does not round-trip under the retained lens')
    return d[0],inverse


def project_pixel(state,ray,point):
    """Read-only ray through a measured parent coordinate using original optics."""
    tr,B,th,reg,source = _calibrated(state,ray)
    xy = np.asarray(point,float)
    if xy.shape!=(2,) or not np.isfinite(xy).all():
        raise ValueError('finite parent point required')
    uv = xy / [source['width'],source['height']]
    if np.any(uv<0) or np.any(uv>1):
        raise ValueError('outside parent')
    d,inverse = _direction(B,reg,uv)
    return dict(source=source,coordinateFrame='station-display',mapTransformSha256=th,
                units=tr['units'],originXYZ=list(ray['originXYZ']),centerDirectionXYZ=d.tolist(),
                parentPoint=xy.tolist(),parentUV=uv.tolist(),inverseParentUV=inverse.tolist(),
                geometryOnly=True)


def _bound(measurement,ray,mask,binding):
    w,h,l,t,r,b = _dims(measurement['parentSize'],measurement['cropBounds'])
    cam = ray['camera']
    x,y = measurement['interiorPoint']
    if ((w,h)!=(cam['width'],cam['height']) or measurement['coordinateFrame']!=FRAME
            or not (l<=x<r and t<=y<b) or x%1!=.5 or y%1!=.5):
        raise ValueError('inconsistent parent raster or interior point')
    if mask is not None:
        reproduced = measure_mask(mask,parent_size=(w,h),crop_bounds=(l,t,r,b))
        if any(measurement.get(k)!=v for k,v in reproduced.items()):
            raise ValueError('mask measurements disagree with the bitmap')
    if binding is None:
        return None
    # A trusted action bridge must load and verify the immutable artifact
    # before calling. No arbitrary labels or assertions are carried forward.
    expected = dict(parentSha256=cam['frameSha256'],source=cam['source'],
                    observedAt=cam['observedAt'],cropBounds=[l,t,r,b],
                    parentSize=[w,h],maskSha256=measurement['maskSha256'])
    if any(binding.get(k)!=v for k,v in expected.items()):
        raise ValueError('mask receipt does not match the selected exposure')
    if cam.get('decisionImageSha256') and binding.get('imageSha256')!=cam['decisionImageSha256']:
        raise ValueError('selected input digest mismatch')
    if 'decisionImageIndex' in cam and binding.get('imageIndex')!=cam['decisionImageIndex']:
        raise ValueError('selected input index mismatch')
    return expected


def mask_ray(state,ray,measurement,*,mask=None,binding=None):
    """Geometry only. The supplied source ray is not edited or resealed.

    With no binding, returns a projection on the supplied raster and explicitly
    leaves the mask/exposure relationship unverified. A caller must never attach
    an unbound result to a frame. A bitmap allows independent numeric replay.
    """
    link = _bound(measurement,ray,mask,binding)
    out = project_pixel(state,ray,measurement['interiorPoint'])
    out.update(maskSha256=measurement['maskSha256'],sourceMatched=link is not None,
               bitmapRechecked=mask is not None,cropBounds=list(measurement['cropBounds']))
    return out

def mask_floor_contact(state,ray,measurement,*,mask,binding,full_mask,standing_on_floor,mesh=None):
    """Optional placement conditional on visible support and an upright thin object.

    The floor intersections are from the lower edges of the actual lowest cells.
    This avoids invented contacts between legs or disconnected foreground parts.
    Center is on the interior ray at the same forward horizontal range as one
    actual bottom pixel. Spread covers only the returned contact alternatives.
    """
    from floor_contact import _floor
    from spatial_query import rays,inside_polygon
    if full_mask is not True or standing_on_floor is not True:
        return dict(status='unavailable',reason='whole-standing-mask-assumptions-required')
    p = mask_ray(state,ray,measurement,mask=mask,binding=binding)
    if not p['sourceMatched'] or not p['bitmapRechecked']:
        return dict(status='unavailable',reason='matching-mask-and-exposure-required')
    if 'bottom' in measurement['shape']['touchesCrop']:
        return dict(status='unavailable',reason='lower-contact-may-be-truncated')
    tr,B,th,reg,source = _calibrated(state,ray)
    polygon,n,o,meta = _floor(Path(state),th,mesh)
    a,w,h,l,t,_,_ = _geometry(mask,measurement['parentSize'],measurement['cropBounds'])
    bottom = measurement['bounds'][3]
    xs = np.flatnonzero(a[bottom-1-t])+l+.5
    uv = np.column_stack((xs/w,np.full(len(xs),bottom/h)))
    F,ok = rays(uv,reg,B)
    C,D = np.asarray(p['originXYZ']),np.asarray(p['centerDirectionXYZ'])
    H = D-n*(D@n)
    if np.linalg.norm(H)<=1e-12 or C@n+o <=0:
        return dict(status='unavailable',reason='no-floor-bearing')
    H /= np.linalg.norm(H)
    ok &= (F@n<0)&(F@H>0)
    origins = np.flatnonzero(ok)
    contacts = C - (C@n+o)*F[ok]/(F[ok]@n)[:,None]
    centers = C+D*(((contacts-C)@H)/(D@H))[:,None]
    keep = np.asarray([inside_polygon(c[0],c[2],polygon) for c in contacts],bool)&(centers@n+o>0)
    if not keep.any():
        return dict(status='unavailable',reason='no-measured-floor-contact')
    origins = origins[keep]
    contacts,centers = contacts[keep],centers[keep]
    k = int(np.argmin(np.abs(xs[origins]-measurement['centroid'][0])))
    return dict(status='conditional',source=source,maskSha256=p['maskSha256'],
                coordinateFrame='station-display',units=tr['units'],plane=meta,
                contactXYZ=contacts[k].tolist(),centerXYZ=centers[k].tolist(),
                contactParentUV=uv[origins[k]].tolist(),interiorParentUV=p['parentUV'],
                assumption='Lowest visible pixel edges touch the measured floor. '
                           'Interior point lies on the same thin upright section.',
                uncertainty=dict(bottomOccupiedPixels=len(xs),supportedSamples=len(contacts),
                                 contactMinXYZ=contacts.min(0).tolist(),contactMaxXYZ=contacts.max(0).tolist(),
                                 centerMinXYZ=centers.min(0).tolist(),centerMaxXYZ=centers.max(0).tolist(),
                                 interpretation='Extrema over actual bottom samples only. '
                                                'No measured depth, shape thickness, or contact.'))


