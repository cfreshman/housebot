"""Viewpoint-independent qualitative relations over measured map and named pin hypotheses.
Research-stage read-only helper. No camera, inference, network, or KB writes.
"""
import argparse,json,math,sys
from pathlib import Path
import numpy as np
from spatial_query import map_data,vec,inside_polygon,object_hypotheses,camera_anchor,map_transform
PIN_DIR=Path(__file__).resolve().parent.parent/'knowledge-ledger-stage'
sys.path.insert(0,str(PIN_DIR))
import spatial_pin as pins

def point(v):
    return vec(v,3)
def number(v):
    x=float(v)
    if not math.isfinite(x) or x<0:raise ValueError('finite nonnegative value required')
    return x
def sphere(p,r):
    return {'point':np.asarray(p,float).tolist(),'radius':max(float(r),.001),'coordinateFrame':'station-display','interpretation':'proposed region for ask_decision worldRegion; not an object localization'}
def closest_segment(p,a,b):
    d=b-a;den=float(d@d);t=0 if den<=1e-12 else float(np.clip((p-a)@d/den,0,1))
    return a+t*d,t
def surface_point(p,wall):
    # Closest point to observed finite vertical parallelogram. The base has a slight
    # measured vertical slope, and the upper extent is given by the observed height.
    a=point(wall['a']);b=point(wall['b']);v=b-a;h=number(wall['height']);up=np.array([0.,h,0.])
    M=np.column_stack((v,up));u=np.linalg.lstsq(M,p-a,rcond=None)[0]
    choices=[]
    if np.all((u>=0)&(u<=1)):choices.append(a+M@u)
    for x,y in ((a,b),(a+up,b+up),(a,a+up),(b,b+up)):
        c,_=closest_segment(p,x,y);choices.append(c)
    return min(choices,key=lambda q:np.linalg.norm(p-q))
def floor_points(room):
    arr=[np.asarray(p,float) for p in room['room'].get('floor',{}).get('outlines',[]) if len(p)>=3]
    return arr,np.concatenate(arr) if arr else np.empty((0,3))
def floor_contains(p,polys):
    return any(inside_polygon(float(p[0]),float(p[2]),q) for q in polys)
def radius_known(a):
    return a['radius'] is not None
def spatial_pin_value(c,state,name,allowed):
    if c is None:return {'name':name,'status':'unavailable'}
    result=pins.resolve(c,state,name)
    if result['status']!='resolved':
        return {'name':name,'status':result['status'],'candidateRevisions':[r['id'] for r in result.get('active',[])]}
    rev=result['active'][0];v=rev['value'];g=v['geometry']
    if not rev.get('mapCompatible'):return {'name':name,'status':'map-incompatible','revisionId':rev['id']}
    if any(x.get('source') not in allowed for x in g.get('views',[]) if x.get('source')):return {'name':name,'status':'unavailable'}
    return {'name':result['name'],'id':result['pinId'],'status':'candidate','revisionId':rev['id'],'centerXYZ':g['centerXYZ'],'radius':g.get('radius'),'geometryType':g['type'],'placementSupport':rev.get('placementSupport'),'uncertainty':g.get('uncertainty'),'lastRegionObservedAt':v.get('lastRegionObservedAt'),'currentPresence':'unknown'}
def resolve(state,c,room,args,allowed,map_hash=None):
    if isinstance(args,str):
        if args.startswith('vertical-surface-'):
            i=int(args.rsplit('-',1)[1]); walls=room['room'].get('walls',[])
            if not 0<=i<len(walls):return {'name':args,'status':'unresolved'}
            w=walls[i];p=(point(w['a'])+point(w['b']))/2+np.array([0,w['height']/2,0])
            return {'name':args,'id':args,'status':'candidate','centerXYZ':p.tolist(),'radius':None,'geometryType':'provisional-vertical-surface','surface':w,'uncertainty':'historical measured finite surface; not verified wall or current object'}
        if args.startswith('camera:'):
            source=args.split(':',1)[1]
            if source not in allowed:return {'name':args,'status':'unavailable'}
            anchor=camera_anchor(state,source,map_hash or map_transform(state)[-1])
            if not anchor:return {'name':args,'id':args,'status':'unlocated','geometryType':'camera'}
            return dict(name=args,id=args,status='candidate',centerXYZ=anchor['xyz'],radius=None,
                geometryType='last-known-registered-camera',registrationGeneration=anchor['registrationGeneration'],
                registrationSha256=anchor['registrationSha256'],currentAuthority=anchor['currentAuthority'],
                uncertainty='Historical registration in this map. No current object assertion.')
        return spatial_pin_value(c,state,args,allowed)
    if isinstance(args,dict) and set(args)<= {'point','radius'} and 'point' in args:
        return {'name':'supplied region' if 'radius' in args else 'supplied point','status':'candidate','centerXYZ':point(args['point']).tolist(),'radius':number(args.get('radius',0)),'geometryType':'caller-proposed-region' if 'radius' in args else 'caller-proposed-point','uncertainty':'provided geometry only, not a verified object observation'}
    raise ValueError('use pin name/ID, measured surface/camera ID, or explicit point/radius')
def P(a):return point(a['centerXYZ'])
def r(a):return a['radius'] or 0.
def target_distance(a,b):
    p=P(a);q=surface_point(p,b['surface']) if 'surface' in b else P(b);d=float(np.linalg.norm(p-q))
    # Radii are region extents, not statistical uncertainty. Unknown extent is kept unknown.
    range_=[max(0,d-r(a)-r(b)),d+r(a)+r(b)] if radius_known(a) and radius_known(b) else None
    # Finite surface distance at recorded geometry has a bounded source-region range,
    # but unavailable actual surface measurement error remains explicit.
    if 'surface' in b and radius_known(a):range_=[max(0,d-r(a)),d+r(a)]
    return {'centerOrSurfaceDistance':d,'distanceRangeConditionalOnRecordedGeometry':range_,'closestReferenceXYZ':q.tolist()}
def status_from_range(interval,threshold,direction):
    if interval is None:return 'unknown'
    if direction=='under':
        return 'supported' if interval[1]<=threshold else 'contradicted' if interval[0]>threshold else 'uncertain'
    return 'supported' if interval[0]>=threshold else 'contradicted' if interval[1]<threshold else 'uncertain'
def layout(state,c,room,tr,th,allowed,limit=20):
    floor=room['room'].get('floor',{}); polys,pts=floor_points(room)
    named=[]
    if c is not None:
        rows=pins.pin_names(c,limit=limit)['pins']
        named=[spatial_pin_value(c,state,row['id'],allowed) for row in rows]
    surfaces=[{'id':f'vertical-surface-{i}','a':w['a'],'b':w['b'],'height':w['height'],'observations':w.get('observations'),'status':'provisional vertical surface; may be furniture or wall'} for i,w in enumerate(room['room'].get('walls',[]))]
    cams=[]
    for x in room['cameras']:
        s=x['id']
        if s not in allowed:continue
        cams.append(resolve(state,c,room,'camera:'+s,allowed,th))
    hypotheses=object_hypotheses(state)
    return {'schema':1,'operation':'room_layout','coordinateFrame':'station-display','units':tr['units'],'mapTransformSha256':th,'mapReference':tr.get('reference'),'floor':{'contoursXYZ':[x.tolist() for x in polys],'plane':floor.get('plane'),'observedPoints':floor.get('observedPoints'),'observedXZBounds':[pts[:,[0,2]].min(0).tolist(),pts[:,[0,2]].max(0).tolist()] if len(pts) else None,'status':'historical observed contour; not a complete surveyed room boundary'},'verticalSurfaces':surfaces,'cameras':cams,'namedPins':named,'provisionalObjectHypotheses':[{'label':h.get('label'),'source':h.get('source'),'centerXYZ':h.get('anchor'),'spread':h.get('spread'),'status':'historical model-grounded candidate; label review did not verify 3D location'} for h in hypotheses if h.get('source') in allowed and h.get('anchor')],'orientation':{'basis':'map XYZ; +Y approximate up; measured floor plane provides exact normal','compass':'unknown','relativeDirection':'Use explicitly named viewpoint and facing target only when left/right requested; otherwise use geometric relations.'},'note':'Counter/sink or other fixture identity is not assumed. Named pins and provisional semantic hypotheses remain distinct. This provides map shape, surface extents and candidate landmarks without a raw point cloud.'}
def qualitative(state,c,room,tr,th,allowed,args):
    kind=args['relationKind'];a=resolve(state,c,room,args['a'],allowed) if 'a' in args else None
    b=resolve(state,c,room,args['b'],allowed);ref=resolve(state,c,room,args['reference'],allowed) if 'reference' in args else None
    base={'schema':1,'operation':'qualitative_relation','relationKind':kind,'coordinateFrame':'station-display','units':tr['units'],'mapTransformSha256':th,'a':a,'b':b,'reference':ref,'currentObjectPresence':'unknown'}
    if any(x is not None and x.get('status')!='candidate' for x in (a,b,ref)):return {**base,'status':'unresolved','description':'One or more named regions are unknown, ambiguous, or map-incompatible.'}
    polys,pts=floor_points(room);q=P(b)
    if kind=='closer_to':
        if a is None or ref is None:raise ValueError('closer_to needs A, B and reference')
        da=target_distance(a,ref);db=target_distance(b,ref);ia=da['distanceRangeConditionalOnRecordedGeometry'];ib=db['distanceRangeConditionalOnRecordedGeometry']
        status='unknown' if ia is None or ib is None else 'supported' if ia[1]<ib[0] else 'contradicted' if ia[0]>ib[1] else 'uncertain'
        return {**base,'status':status,'aDistance':da,'bDistance':db,'description':'Compares candidate-to-reference distances under recorded geometry; unknown anchor extent/calibration and provisional surface identity prevent an unconditional claim.'}
    if kind=='between':
        if ref is None:raise ValueError('between needs B and reference')
        target=surface_point(q,ref['surface']) if 'surface' in ref else P(ref)
        v=target-q;length=float(np.linalg.norm(v));tol=number(args.get('distanceThreshold',r(b)+r(ref)))
        if length<=1e-9:return {**base,'status':'unresolved','description':'Reference and B overlap; direction between them is undefined.'}
        # Region encompassing intervening segment, including specified tolerance.
        if a is None:return {**base,'status':'proposed','segmentXYZ':[q.tolist(),target.tolist()],'candidateWorldRegion':sphere((q+target)/2,length/2+tol),'description':'Search region spanning B to the closest recorded point on the reference; refine or ask about a smaller subsection.'}
        p=P(a);t=float((p-q)@v/(v@v));closest,_=closest_segment(p,q,target);off=float(np.linalg.norm(p-closest));width=r(a)
        status='unknown' if not radius_known(a) or not radius_known(b) or (not radius_known(ref) and 'surface' not in ref) else 'supported' if t-width/length>=0 and t+width/length<=1 and off+width<=tol else 'contradicted' if t+width/length<0 or t-width/length>1 or off-width>tol else 'uncertain'
        return {**base,'status':status,'segmentXYZ':[q.tolist(),target.tolist()],'projectionFraction':t,'distanceToSegment':off,'corridorTolerance':tol,'candidateWorldRegion':sphere((q+target)/2,length/2+tol),'description':'Conditional segment/corridor test, not semantic proof. Reference surface is finite historical geometry; tolerance is explicit or based on known reference radii.'}
    if kind in ('nearby','across'):
        if len(pts)<3:return {**base,'status':'unresolved','description':'Observed floor extent unavailable.'}
        xz=pts[:,[0,2]];diameter=float(np.linalg.norm(xz.max(0)-xz.min(0)))
        threshold=number(args.get('distanceThreshold',.15*diameter))
        if a is None:
            if kind!='nearby':raise ValueError('across needs A and B')
            return {**base,'status':'proposed','candidateWorldRegion':sphere(q,threshold+r(b)),'distanceThreshold':threshold,'thresholdBasis':'caller supplied' if 'distanceThreshold' in args else '15% of observed floor XZ bounding diagonal (descriptive convention, not meters)','description':'Proposed search region around B, not object presence.'}
        p=P(a);dv=p[[0,2]]-q[[0,2]];d=float(np.linalg.norm(dv));dr=[max(0,d-r(a)-r(b)),d+r(a)+r(b)] if radius_known(a) and radius_known(b) else None
        axis=dv/d if d>1e-9 else np.array([1.,0.]);proj=xz@axis;span=float(proj.max()-proj.min());ratio=d/span if span>1e-9 else None
        in_floor=floor_contains(p,polys) and floor_contains(q,polys)
        f=number(args.get('spanFraction',.65))
        if f>1:raise ValueError('spanFraction must not exceed one')
        status=status_from_range(dr,threshold,'under') if kind=='nearby' else status_from_range(dr,span*f,'over') if in_floor and span>1e-9 else 'unknown'
        return {**base,'status':status,'horizontalCenterDistance':d,'horizontalRegionDistanceRange':dr,'observedFloorSpanAlongSeparation':span,'distanceAsFractionOfObservedSpan':ratio,'bothCentersInsideObservedFloor':in_floor,'threshold':threshold if kind=='nearby' else span*f,'thresholdBasis':'explicit caller threshold' if kind=='nearby' and 'distanceThreshold' in args else '15% of observed floor diagonal convention' if kind=='nearby' else f'{f:.3f} fraction of observed span convention','description':'Nearby/across is relative to historical observed floor extent, not a surveyed complete room or universal semantic rule. Radius unknown means geometry uncertainty remains.'}
    if kind=='above':
        if a is None:raise ValueError('above needs A and B')
        n=point(room['room']['floor']['plane']['normal']);n/=np.linalg.norm(n);delta=P(a)-q;h=float(delta@n);horizontal=float(np.linalg.norm(delta-h*n));bounds=[h-r(a)-r(b),h+r(a)+r(b)] if radius_known(a) and radius_known(b) else None
        return {**base,'status':'unknown' if bounds is None else 'supported' if bounds[0]>0 else 'contradicted' if bounds[1]<0 else 'uncertain','heightDifference':h,'heightDifferenceRange':bounds,'horizontalSeparation':horizontal,'upNormalXYZ':n.tolist(),'description':'Higher along measured floor normal; not proof of directly above, on top of, or contact.'}
    if kind=='inside':
        if a is None:raise ValueError('inside needs A and B')
        if b['geometryType'] not in ('caller-proposed-region',) or not radius_known(b):return {**base,'status':'unresolved','description':'Reference pin radius describes location hypothesis, not physical container extent. Supply an explicitly defined geometric search region.'}
        d=float(np.linalg.norm(P(a)-q));status='unknown' if not radius_known(a) else 'supported' if d+r(a)<=r(b) else 'contradicted' if d-r(a)>r(b) else 'uncertain'
        return {**base,'status':status,'distanceBetweenCenters':d,'candidateWorldRegion':sphere(q,r(b)),'description':'Inside explicitly supplied geometric sphere only; not semantic containment or inside a physical cabinet.'}
    raise ValueError('unknown qualitative relation')
def relative_region(state,c,room,tr,th,allowed,args):
    a=resolve(state,c,room,args['anchor'],allowed);view=resolve(state,c,room,args['viewpoint'],allowed) if 'viewpoint' in args else None;facing=resolve(state,c,room,args['facing'],allowed) if 'facing' in args else None
    base={'schema':1,'operation':'relative_region','coordinateFrame':'station-display','units':tr['units'],'mapTransformSha256':th,'anchor':a,'viewpoint':view,'facing':facing}
    if any(x is not None and x.get('status')!='candidate' for x in (a,view,facing)):return {**base,'status':'unresolved','description':'Explicit named geometry unavailable/ambiguous.'}
    mode=args['direction'];offset=number(args['offset']);radius=number(args['radius']);p=P(a);up=point(room['room']['floor']['plane']['normal']);up/=np.linalg.norm(up)
    if mode in ('above','below'):d=up if mode=='above' else -up
    elif mode in ('toward','away'):
        if facing is None:raise ValueError('toward/away requires reference target')
        d=P(facing)-p
        if mode=='away':d=-d
    elif mode in ('left-when-facing','right-when-facing'):
        if view is None or facing is None:raise ValueError('explicit viewpoint and facing target required')
        f=P(facing)-P(view);f-=up*(f@up)
        if np.linalg.norm(f)<1e-8:return {**base,'status':'unresolved','description':'Horizontal facing direction undefined.'}
        f/=np.linalg.norm(f);d=np.cross(f,up)
        if mode=='left-when-facing':d=-d
    else:raise ValueError('unknown relative direction')
    if np.linalg.norm(d)<1e-8:return {**base,'status':'unresolved','description':'Relative direction undefined.'}
    d/=np.linalg.norm(d)
    return {**base,'status':'proposed','directionXYZ':d.tolist(),'candidateWorldRegion':sphere(p+d*offset,radius+r(a)),'description':'Explicit offset region for inspection, not an assertion that an object or surface is there. If anchor extent unknown, radius is only requested search extent; no confidence bound.'}
def dispatch(state,db,args,allowed):
    state=Path(state);room,tr,B,th=map_data(state);c=pins.k.ro(Path(db)) if db and Path(db).is_file() else None
    try:
        if c is not None:c.execute('BEGIN')
        if args['operation']=='room_layout':return layout(state,c,room,tr,th,set(allowed),min(50,max(1,int(args.get('limit',20)))))
        if args['operation']=='qualitative_relation':return qualitative(state,c,room,tr,th,set(allowed),args)
        if args['operation']=='relative_region':return relative_region(state,c,room,tr,th,set(allowed),args)
        raise ValueError('unsupported qualitative operation')
    finally:
        if c is not None:c.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--db',required=True);p.add_argument('--args',required=True);p.add_argument('--allowed-sources',required=True);a=p.parse_args()
    print(json.dumps(dispatch(a.state,a.db,json.loads(a.args),json.loads(a.allowed_sources)),allow_nan=False,separators=(',',':')))
