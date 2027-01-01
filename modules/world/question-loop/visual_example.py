"""Local photo search constrained to the original retained pixels. Never infer object identity."""
import time,json,hashlib
from pathlib import Path
from collections import Counter
import numpy as np
from patch_search import Features,propose,cv2
from mask_geometry import decode_mask
import sensory_workspace as sw
import history_sensor as hist
VERSION='measured-photo-matches-1'
NOTE='Matching visual details may belong to a stationary background, an intervening surface, a repeated pattern or a different object. A proposed image region is a place to inspect. It does not establish identity, permanence, depth or absence.'
def ordinary(x):
    v=x['payload'].get('view')or{}
    return bool(x['kind'] in ('box','image','mask','appearance-region') and v.get('source')==x['source'] and
        not v.get('annotated') and not v.get('legacyProjection') and not x['payload'].get('legacyProjection') and
        (v.get('derivation')or{}).get('format')not in ('map','overlay','graph')and v.get('observedAt')==x['observedAt'])
def unpack(state,item,allowed):
    sw._scope(item['sources'],allowed)
    if not ordinary(item):raise ValueError('selected original image or measured region required')
    with sw.connection(state)as c:
        v,b=sw._load(c,item,allowed,state=state)
    if sw.digest(b)!=v['sha256']:raise ValueError('original pixels unavailable')
    im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR)
    geom=sw.sensor_view(v)
    l,t,r,d=geom['bounds']
    if im is None or im.shape[:2]!=(d-t,r-l):raise ValueError('original image mismatch')
    return im,geom
def example(state,identity,allowed,known):
    x=sw.read_item(state,identity,allowed_sources=allowed,known_at=known)
    im,geom=unpack(state,x,allowed)
    l,t,r,b=geom['bounds'];L,T,R,B=x['bounds']
    if not (l<=L<R<=r and t<=T<B<=b and geom['parentSize']==x['parentSize']):raise ValueError('original region mismatch')
    if x['kind']=='mask':
        m=decode_mask(x['payload']['mask'])
        if m.shape!=im.shape[:2]:raise ValueError('source mask mismatch')
    else:
        m=np.zeros(im.shape[:2],bool);m[T-t:B-t,L-l:R-l]=True
    y,u=np.nonzero(m)
    if not len(u):raise ValueError('empty search area')
    v0=np.array([u.mean()+.5,y.mean()+.5])
    nearest=np.argmin(np.square(u+.5-v0[0])+np.square(y+.5-v0[1]))
    center=np.array([u[nearest]+.5,y[nearest]+.5])
    query=Features(im)
    return x,geom,query,query.select(m),center
def paired(x,y,view,geom,query,features,center,dest):
    choices=propose(query,features,center,dest)
    if not choices:return None
    method='interior' if 'interior'in choices else 'mask'
    z=choices[method];xy=np.array(z['mapped'])
    if not (0<=xy[0]<dest.width and 0<=xy[1]<dest.height):return None
    orig=np.array(view['bounds'][:2]);to=np.array(geom['bounds'][:2])
    tr=np.array(z['matrix'])
    L,T,R,B=x['bounds'];corners=np.array([[L,T],[R,T],[R,B],[L,B]])-orig
    quad=corners@tr[:,:2].T+tr[:,2]+to
    ends=geom['bounds']
    left=np.maximum(np.floor(quad.min(0)),ends[:2]);right=np.minimum(np.ceil(quad.max(0)),ends[2:])
    if not np.all(right>left):return None
    points=np.asarray(z['dest'])+to
    baseline=choices.get('mask');d=None
    if baseline and method=='interior':d=round(float(np.linalg.norm(xy-baseline['mapped'])),3)
    support=dict(originalCenter=(center+orig).tolist(),proposedCenter=np.round(xy+to,3).tolist(),
        bounds=np.r_[left,right].astype(int).tolist(),parentSize=geom['parentSize'],inliers=z['inliers'],
        marginSupported=z['strictlyInside'],landmarksInside=z['features'],
        pointHullContainsCenter=z['centerSupportSignedPx']>=0,
        centerToSupportPx=round(max(0,-z['centerSupportSignedPx']),2),
        hullAreaFraction=round(z['supportFootprint']/max(1,(B-T)*(R-L)),5),
        medianErrorPx=round(z['medianResidualPx'],3),centerShiftWithoutMarginPx=d,
        requiresBoundaryFeatures=method!='interior',cutByImage=bool(np.any(quad.min(0)<ends[:2]) or np.any(quad.max(0)>ends[2:])))
    profile=dict(algorithm=VERSION,mode=method,cameraFrom=x['source'],cameraTo=y['source'],
                fromImage=x['artifactId'],toImage=y['artifactId'],observationFrom=x['observedAt'],observationTo=y['observedAt'],
                targetPoints=np.round(points,3).tolist(),parentQuadrilateral=np.round(quad,3).tolist(),
                localSimilarity=tr.tolist(),originalView=view,secondView=geom)
    return support,profile
def signature(item):
    v=item['payload']['view']
    return (v['source'],v.get('parentSha256')or v['sha256'])
def score(a):
    return (not a['requiresBoundaryFeatures'],a['pointHullContainsCenter'],a['inliers'],a['hullAreaFraction'],-a['medianErrorPx'])
def store_result(state,store,db,source,y,evidence,allowed):
    src=list(dict.fromkeys([source['source'],y['source']]))
    sw._scope(src,allowed)
    outlook,profile=evidence
    reqid=sw._sha([VERSION,source['artifactId'],y['artifactId'],profile,outlook])
    t=sorted([source['observedAt'],y['observedAt']],key=hist.seconds)
    interval=dict(startAt=t[0],endAt=t[1])
    req=sw.envelope('appearance-match',reqid,src,t[1],interval=interval)
    with sw.connection(store,True)as c:
        page=sw.add(c,req,'appearance-match','match',dict(profile=profile),parents=[source['artifactId'],y['artifactId']],
             sources=src,interval=interval,basis=NOTE,visualMatch=outlook)
        candidate=sw.add(c,req,'appearance-region','alternative',dict(view=y['payload']['view']),sources=src,
             parents=[page['artifactId'],y['artifactId']],observed_at=y['observedAt'],bounds=outlook['bounds'],
             coordinateFrame='parent pixels XYXY, exclusive bottom and right',parentSize=outlook['parentSize'],
             basis='Inferred inspection area. Original target pixels are unchanged.')
        req['evidenceIds']=[*page['evidenceIds'],*candidate['evidenceIds']]
        req['observations']=[sw.compact(page),sw.compact(candidate)]
        sw.finish(c,req,NOTE)
    if db:sw._new_evidence(db,store,[page,candidate],allowed)
    return dict(source=y['source'],observedAt=y['observedAt'],senseRequestId=reqid,artifactId=page['artifactId'],evidenceIds=page['evidenceIds'],
             matchedImageId=y['artifactId'],region=outlook,original=dict(artifactId=y['artifactId'],format='original'),
             compare=[dict(artifactId=source['artifactId'],format='crop'),dict(artifactId=candidate['artifactId'],format='crop')])
def search(state,db,store,allowed,cams,start,end,known,args,base,offset,limit):
    t0=time.monotonic()
    import local_clip_broker as ring
    from sensor_archive import retention
    initial=start;oldest=max(start,known-retention(state,3600.))
    # Sequence paging keeps long archive searches bounded. Each exposure is
    # assigned to a single half-open time range. No neighboring frame is substituted.
    if end-oldest>3600:
        start=end-3600
        base['earlierWindow']=dict(kind='looks-like',timeRange=dict(startAt=hist.when(initial),endAt=hist.when(start)),
              exampleArtifactId=args['exampleArtifactId'],sources=cams,limit=limit,knownAt=hist.when(known))
        base['requestedWindow']=dict(startAt=hist.when(initial),endAt=hist.when(end))
    x,frame,query,features,center=example(state,args['exampleArtifactId'],allowed,known)
    base.update(meaning=NOTE,sources=sorted(set(base['sources']+[x['source']])),query=x['artifactId'],basis='Retained original still-image selections only. Source frames and duplicate exposures excluded.')
    if int(features[0].sum())<3:return dict(base,status='unavailable',reason='Not enough distinctive points in the selected area to estimate a transform.',result=[])
    frames={};hits={};counts=Counter()
    with sw.connection(state)as c:
        rows=c.execute("""select id from artifacts where json_extract(doc,'$.kind')='image'
                           order by rowid""")
        for row in rows:
            try:r=sw._artifact(c,row[0],allowed,known_at=known)
            except ValueError:continue
            if not ordinary(r)or r['source']not in cams or not start<=hist.seconds(r['observedAt'])<end:continue
            if (signature(r)==signature(x) or r['sampleSha256']==x['payload']['view']['sha256'] or
                (r['source']==x['source'] and hist.seconds(r['observedAt'])==hist.seconds(x['observedAt']))):continue
            frames.setdefault((r['source'],r['sampleSha256']),r)
    for y in frames.values():
        try:im,area=unpack(state,y,allowed)
        except ValueError:continue
        dest=Features(im)
        data=paired(x,y,frame,area,query,features,center,dest)
        counts[y['source']]+=1
        if data is None:continue
        sig=signature(y)
        if sig not in hits or score(data[0])>score(hits[sig][1][0]):hits[sig]=(y,data)
    ranked=sorted(hits.values(),key=lambda pair:score(pair[1][0]),reverse=True)
    base.update(comparedViews=dict(counts),examinedSeconds=round(time.monotonic()-t0,3),
                interiorLeads=sum(not z[1][0]['requiresBoundaryFeatures']for z in ranked))
    current=sw._sha([x['artifactId'],[v[0]['artifactId']for v in ranked]])
    if args.get('sequenceSha256')and args['sequenceSha256']!=current:
        return dict(base,status='unavailable',reason='The available photographs changed. Start a new selection.')
    page=hist.page(ranked,base,'looks-like',start,end,known,offset,limit,args)
    if 'nextPage'in page:page['nextPage']['sequenceSha256']=current
    page['result']=[store_result(state,store,db,x,y,data,allowed)for y,data in ranked[offset:offset+limit]]
    if not ranked:page['reason']='No supported correspondence found in comparable stored photographs. Absence is unknown.'
    return page
