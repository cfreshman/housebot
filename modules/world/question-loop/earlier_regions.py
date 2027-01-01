"""Compare segmentation regions in two recorded views of the same camera.

This intentionally reports geometry only. No identity assignment, tracking,
confidence gain or assumption that anything persisted between exposures.
"""
from pathlib import Path
import sqlite3
from collections import defaultdict
from region_agreement import footprint,compare
from recorded_bearing import describe
from question_evidence import stamp
import sensory_workspace as ws

_ERRORS=(sqlite3.Error,KeyError,ValueError,TypeError,IndexError,ImportError,ArithmeticError,OSError,AttributeError)

def index(state,request,items,allowed):
    image=next((i for i in items if i.get('artifactId')==request.get('imageArtifactId') and i.get('kind')=='image'),None)
    if not image:return
    view=image['payload']['view']
    if not (request['imageSha256']==view['sha256'] and request['observedAt']==view['observedAt'] and
            request['parentSha256']==(view.get('parentSha256') or view['sha256']) and
            request.get('model',{}).get('model') and request['sources']==[image['source']]):return
    witness=describe(state,view,set(allowed))
    if not witness:return
    registration=tuple(witness[k]for k in ('source','registrationSha256','generation','lensEpoch','mapTransformSha256'))
    layout=(registration,tuple(request['parentSize']),tuple(request['cropBounds']))
    values=[]
    for row in items:
        if row['kind']!='mask':continue
        if (row['senseRequestId']!=request['senseRequestId'] or row['derivedFrom']!=[image['artifactId']] or
            row['source']!=image['source'] or row['observedAt']!=image['observedAt'] or
            row['parentSize']!=request['parentSize'] or row['payload']['measurement']['cropBounds']!=request['cropBounds'] or
            row['payload']['view']['sha256']!=request['imageSha256']):return
        _,rectangle,raster,count=footprint(row)
        # Both witnesses and the identical parent coordinate system are
        # required before permitting cross-time pixel comparison.
        values.append((row,(layout,rectangle,raster,count)))
    return layout,values

def comparisons(current,earlier,selected=None):
    if not current or not earlier or current[0]!=earlier[0]:return
    matches=defaultdict(list);reverse=defaultdict(list)
    for a,x in current[1]:
        for b,y in earlier[1]:
            numbers=compare(x,y)
            if not numbers:continue
            score=numbers['intersectionOverUnion']
            matches[a['slot']].append((score,b,numbers))
            reverse[b['slot']].append((score,a['slot']))
    pairs=[]
    for a,_ in current[1]:
        if selected is not None and a['artifactId']not in selected:continue
        ranked=matches.get(a['slot'])
        if not ranked:continue
        best=max(s for s,_,_ in ranked)
        top=[v for v in ranked if v[0]==best]
        for score,b,numbers in top:
            peers=reverse[b['slot']]
            mutual=len(top)==1 and all(v<score for v,slot in peers if slot!=a['slot'])
            pairs.append(dict(slot=a['slot'],earlierSlot=b['slot'],earlierGeometryId=b['geometryId'],
              labels=[a['label'],b['label']],overlappingEarlierMasks=len(ranked),
              uniqueBestInBothDirections=mutual,**numbers))
    return pairs

def add(state,request,items,allowed,at=None,known=None,selected=None):
    try:
        initial=index(state,request,items,allowed)
        if not initial or not initial[1]:return request
        source=request['sources'][0]
        with ws.connection(Path(state)) as c:
            c.execute('begin')
            # Recheck authorization and the original observed/recorded times
            # before choosing the predecessor. Do not count the same picture
            # twice just because another task retained it again.
            def instant(value):
                try:return stamp(value)
                except (ValueError,TypeError,AttributeError,OverflowError):return None
            c.create_function('observation_instant',1,instant,deterministic=True)
            rows=c.execute("""SELECT id FROM requests WHERE json_extract(doc,'$.kind')='sense_segment'
              AND json_extract(doc,'$.sources[0]')=? AND id<>?
              ORDER BY observation_instant(json_extract(doc,'$.observedAt')) DESC,id""",(source,request['senseRequestId']))
            for row in rows:
                try:
                    past=ws._request(c,row[0],allowed,at,known)
                    if (past['model']!=request['model'] or past['parentSha256']==request['parentSha256'] or
                        stamp(past['observedAt'])>=stamp(request['observedAt'])):continue
                    old=[ws._artifact(c,k,allowed,at,known)for k in past['artifactIds']]
                    pairs=comparisons(initial,index(state,past,old,allowed),selected)
                    if pairs is None:continue
                    return {**request,'previousRegions':dict(source=source,observedAt=past['observedAt'],
                       separationSeconds=round(stamp(request['observedAt'])-stamp(past['observedAt']),6),
                       read=dict(tool='sense_reference',args=dict(senseRequestId=past['senseRequestId'],
                         **({'asof':at}if at else {}),**({'knownAt':known}if known else {}))),
                       matches=pairs,
                       meaning='Strongest nonzero mask overlaps with the preceding comparable image under the same recorded calibration. Labels did not determine the matches. Camera jitter, occlusion and repeated detection errors remain possible. Overlap does not verify identity, continuous presence or motion.')}
                except _ERRORS:continue
    except _ERRORS:pass
    return request
