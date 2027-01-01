"""Evidence of local appearance changes on revisits. No model or capture.

Only exact registered same-source exposures are compared. Never infer presence,
identity, movement of an object, or a path between the sampled instants.
"""
from pathlib import Path
import time,sqlite3,math
import numpy as np
import cv2
import sensory_workspace as sw

NOTE='Appearance in shared image coordinates only. Lighting, camera drift, occlusion or a passing subject can change pixels. Gaps are unknown. No object, identity or cause established.'
def registered(item):
    v=item['payload']['view'];lens=v.get('lensContext')or{}
    if item['kind']!='image' or v.get('annotated') or v.get('derived') or v.get('derivation') or v.get('referenceBinding'):return None
    if v['source']!=item['source'] or v['observedAt']!=item['observedAt'] or v['sha256']!=item.get('sampleSha256'):return None
    if lens.get('cameraGeometryValid') is False:return None
    wit=v.get('decisionRayWitness')or{};alignment=wit.get('alignment')or{}
    gens=set(x for x in (v.get('registrationGeneration'),lens.get('cameraRegistrationGeneration'),alignment.get('registrationGeneration')) if x)
    epochs=set(x for x in (v.get('lensEpoch'),lens.get('epoch'),alignment.get('lensEpoch'))if x)
    if len(gens)!=1 or len(epochs)!=1:return None
    size=tuple(item['parentSize']);rect=tuple(item['bounds'])
    if list(size)!=sw.sensor_view(v)['parentSize'] or list(rect)!=sw.sensor_view(v)['bounds']:return None
    x,y,r,b=rect
    if not(0<=x<r<=size[0] and 0<=y<b<=size[1]and (r-x,b-y)==(v['width'],v['height'])):return None
    if v.get('region')and not v.get('parentSha256'):return None
    return item['source'],next(iter(gens)),next(iter(epochs)),size

def common(items):
    areas=np.asarray([s['bounds']for s in items],int)
    return tuple(map(int,np.r_[areas[:,:2].max(0),areas[:,2:].min(0)]))
def area(bb):
    x,y,r,b=bb
    return max(0,r-x)*max(0,b-y)
def compatible(items):
    info=[registered(a)for a in items]
    if not info or info[0]is None or len(set(info))!=1:return False
    if len({a['parentSha256']for a in items})!=len(items):return False
    if any(sw.stamp(a['observedAt'])>=sw.stamp(b['observedAt'])for a,b in zip(items,items[1:])):return False
    for key in ('registrationSha256','mapTransformSha256'):
        values=[]
        for a in items:
            v=a['payload']['view'];wit=v.get('decisionRayWitness')or{}
            values.extend(x for x in [wit.get(key),(wit.get('alignment')or{}).get(key),(v.get('lensContext')or{}).get(key)] if x)
        if len(set(values))>1:return False
    return area(common(items))>0

def choose(c,current,allowed,*,prior=None,state=None):
    """Prefer the largest common observed area, then the two latest revisits."""
    reg=registered(current)
    if reg is None:raise ValueError('original registered image required')
    if prior is not None:
        items=[*prior,current]
        if len(items)!=3 or not compatible(items):raise ValueError('no common registered image region')
        return items
    group=[];seen=set()
    from sensor_archive import retention
    age=retention(state,3600) if state is not None else 3600
    earliest=time.time()-age
    paths=c.execute("""select id from artifacts where json_extract(doc,'$.kind')='image'
                     and json_extract(doc,'$.source')=? order by rowid desc""",(current['source'],))
    usable={}
    def available(v):
        code=v['artifactId']
        if code not in usable:
            try:usable[code]=bool(sw._load(c,v,allowed,state=state)[1])
            except (OSError,ValueError,TypeError,KeyError):usable[code]=False
        return usable[code]
    for row in paths:
        item=sw._artifact(c,row[0],allowed)
        ad=(item['parentSha256'],tuple(item['bounds']))
        if sw.stamp(item['observedAt'])<earliest or ad in seen or registered(item)!=reg or not compatible([item,current]):continue
        seen.add(ad)
        group.append(item)
    group.sort(key=lambda i:sw.stamp(i['observedAt']),reverse=True)
    max_area=area(current['bounds']);best=None;largest=0
    for j,second in enumerate(group):
        partial=common([second,current])
        if area(partial)<=largest:continue
        for first in group[j+1:]:
            items=[first,second,current]
            size=area(common(items))
            if size<=largest or not compatible(items):continue
            if not available(second):break
            if not available(first):continue
            best=items;largest=size
            if size==max_area:return best
            if size==area(partial):break
    if not best:raise ValueError('two earlier comparable images unavailable')
    return best

def get_pixels(c,items,*,state=None,allowed=()):
    x,y,r,b=common(items)
    images=[]
    for obj in items:
        v=obj['payload']['view']
        if state is not None:v,raw=sw._load(c,obj,allowed,state=state)
        else:raw=sw.raw_asset(c,v)
        if raw is None:raise ValueError('exact image unavailable or expired')
        frame=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if frame is None or frame.shape!=(v['height'],v['width'],3):raise ValueError('retained dimensions mismatch')
        l,t=obj['bounds'][:2]
        images.append(frame[y-t:b-t,x-l:r-l])
    return images

def compare(items,images,*,support=None):
    """Quantify three common looks, correcting robust global color offset.

    Full region validity is preserved. A scalar threshold selects candidate
    regions, but the full common crop and global differences remain available.
    """
    x,y,r,b=common(items);w,h=r-x,b-y
    step=max(1,round(items[-1]['parentSize'][0]/80))
    nx=max(1,math.ceil(w/step));ny=max(1,math.ceil(h/step))
    # Explicit integer cell edges. Use all pixels, including boundary remainders.
    xs=np.arange(nx+1)*w//nx;ys=np.arange(ny+1)*h//ny
    den=np.diff(ys)[:,None]*np.diff(xs)[None,:]
    def means(image):
        assert image.shape==(h,w,3)
        a=np.add.reduceat(image,ys[:-1],axis=0,dtype=np.float64)
        return (np.add.reduceat(a,xs[:-1],axis=1)/den[:,:,None])[:,:,::-1]
    old,prior,now=map(means,images)
    def residual(ref,sample):
        d=sample-ref;shift=np.median(d,axis=(0,1))
        raw=np.mean(np.abs(d),axis=-1)
        return np.mean(np.abs(d-shift),axis=-1),dict(meanAbsRGB=round(float(np.average(raw,weights=den)),3),medianRGBShift=np.round(shift,3).tolist())
    before,s1=residual(old,prior);latest,s2=residual(prior,now);span,s3=residual(old,now)
    def level(d):
        middle=np.median(d)
        return float(max(12.,middle+3*1.4826*np.median(np.abs(d-middle))))
    cut=[level(d)for d in (before,latest,span)]
    departed=before>=cut[0]
    changed=latest>=cut[1]
    different=span>=cut[2]
    flags={'repeated':departed&different&~changed,'returned':departed&changed&~different,
           'new':~departed&different&changed,'variable':departed&different&changed}
    candidates=[]
    for status,binary in flags.items():
        n,lab,stats,_=cv2.connectedComponentsWithStats(binary.astype('uint8'),connectivity=8)
        if n<=1:continue
        mass=np.bincount(lab.ravel(),weights=den.ravel(),minlength=n)
        scores=[np.bincount(lab.ravel(),weights=(den*z).ravel(),minlength=n)for z in (before,latest,span)]
        for j in range(1,n):
            u,v,dx,dy,count=map(int,stats[j])
            box=[x+int(xs[u]),y+int(ys[v]),x+int(xs[u+dx]),y+int(ys[v+dy])]
            delta=[round(t[j]/mass[j],3)for t in scores]
            strength=sorted(delta)[1]
            candidates.append(dict(status=status,bounds=box,area=int(mass[j]),cells=count,
                                  residualRGB=delta,integratedChange=round(strength*mass[j],2)))
            if support is not None:
                support[id(candidates[-1])]=(lab,j,xs+x,ys+y)
    candidates.sort(key=lambda v:-v['integratedChange'])
    return dict(overlap=[x,y,r,b],observedAt=[v['observedAt']for v in items],source=items[-1]['source'],
                parentSize=items[-1]['parentSize'],registrationGeneration=registered(items[-1])[1],
                lensEpoch=registered(items[-1])[2],parentSha256=[x['parentSha256']for x in items],
                mapTransformSha256=list(dict.fromkeys(v for obj in items if (v:=(obj['payload']['view'].get('decisionRayWitness')or{}).get('mapTransformSha256')))),
                measurementOrder=['earlier to middle','middle to latest','earlier to latest'],
                color=[s1,s2,s3],cut=np.round(cut,3).tolist(),grid=[nx,ny],
                counts={k:sum(x['status']==k for x in candidates) for k in flags},regions=candidates)

LEGEND={'new':'Only the latest differs from the other two.',
        'repeated':'The two later looks resemble each other and both differ from the earliest.',
        'returned':'The outer two looks resemble each other and the middle look differs.',
        'variable':'All three looks differ.'}
def analyze(state,allowed,key,earlier=None):
    with sw.connection(state)as c:
        target=sw._artifact(c,sw._id(key),allowed)
        if target['kind']!='image':raise ValueError('original registered image required')
        prior=None
        if earlier is not None:
            if not isinstance(earlier,list) or len(earlier)!=2:raise ValueError('two earlier image IDs required')
            prior=[sw._artifact(c,sw._id(x),allowed)for x in earlier]
        items=choose(c,target,allowed,prior=prior,state=state)
        images=get_pixels(c,items,state=state,allowed=allowed)
    result=compare(items,images)
    result['imageArtifactIds']=[i['artifactId']for i in items]
    return items,result

def brief(result,index=0):
    pick=result['regions'][index]if result['regions']else None
    out={k:result[k] for k in ('source','observedAt','overlap','parentSize','counts','registrationGeneration','lensEpoch','mapTransformSha256')}
    out.update(regionCount=len(result['regions']),note=NOTE)
    if pick:out.update(selected=pick,interpretation=LEGEND[pick['status']],regionIndex=index)
    return out

def opportunities(state,receipt,allowed):
    """Suggestions are read-only. Bind exact earlier images so an intervening arrival cannot change the comparison."""
    hints=[]
    for row in receipt.get('observations',[]):
        if row.get('type')!='image':continue
        try:_,result=analyze(state,allowed,row['artifactId'])
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):continue
        if not result['regions']:continue
        ids=result['imageArtifactIds']
        hints.append(dict(**brief(result),tool='sense_change',
            arguments=dict(artifactId=ids[2],earlierImageIds=ids[:2],regionIndex=0)))
    return hints

def run(state,db,args,allowed):
    if set(args)-{'operation','artifactId','earlierImageIds','regionIndex'}:raise ValueError('unknown change arguments')
    try:
        items,result=analyze(state,allowed,args['artifactId'],args.get('earlierImageIds'))
    except ValueError as e:
        reasons={'two earlier comparable images unavailable','original registered image required','no common registered image region','exact image unavailable or expired'}
        if str(e)in reasons:return dict(status='unavailable',newObservation=False,reason=str(e),sources=[])
        raise
    index=args.get('regionIndex',0)
    if type(index)is not int or index<0 or index>=max(1,len(result['regions'])):raise ValueError('unknown change region')
    info=brief(result,index)
    bb=info['selected']['bounds'] if 'selected'in info else result['overlap']
    earlier,_,end=result['observedAt']
    rid=sw._sha(['registered-appearance-v1',result,index])
    interval=dict(startAt=earlier,endAt=end)
    src=result['source']
    request=sw.envelope('sense_change',rid,[src],end,interval=interval)
    request.update(appearance=info,legend=LEGEND)
    history=[]
    with sw.connection(state,True) as c:
        for i,item in enumerate(items):
            # Reference only. No new image or expiration, no new capture.
            roi=sw.add(c,request,'appearance-region',i,{'view':item['payload']['view']},
                parents=[item['artifactId']],source=src,observed_at=item['observedAt'],bounds=bb,
                parentSize=result['parentSize'],coordinateFrame='parent image pixels XYXY, exclusive right and bottom',
                basis='Same measured region in a specific retained observation. No entity asserted.')
            history.append(roi)
            request['observations'].append(sw.compact(roi))
        summary=sw.add(c,request,'appearance-change','comparison',dict(change=result),source=src,interval=interval,
            parents=[r['artifactId']for r in history],bounds=bb,parentSize=result['parentSize'],appearance=info,
            coordinateFrame='parent image pixels XYXY, exclusive right and bottom',basis=NOTE)
        history.append(summary)
        request['observations'].append(sw.compact(summary))
        request['comparisonArtifactId']=summary['artifactId']
        request['cropReference']=dict(senseRequestId=rid,format='crop')
        request['evidenceIds']=[v['evidenceIds'][0]for v in history]
        receipt=sw.finish(c,request,'Compare the same patch at three instants with cropReference. Page through all candidate regions with sense_reference on comparisonArtifactId. Select another region with the same input IDs and its zero-based regionIndex.')
    sw._new_evidence(db,state,history,allowed)
    return {**receipt,'newObservation':False,'originalImageIds':result['imageArtifactIds']}
