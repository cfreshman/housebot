"""Present the object bearing of the actual evidence, independently of live status."""
import sqlite3

def describe(state,view,permitted):
    source=view.get('source')
    if not source or source not in permitted or view.get('annotated'):return None
    if not (view.get('decisionRayWitness') or view.get('staticWorldProjection')):return None
    try:
        # Authoritative read-only retained optics path. Recheck the complete
        # frame binding, including the original lens and transform.
        from spatial_ray_search import retained_optics
        _,transform,_,camera=retained_optics(state,source,view)
        return dict(status='verified-retained-camera',source=source,observedAt=camera['observedAt'],
          frameSha256=camera['frameSha256'],registrationSha256=camera['registrationSha256'],
          generation=camera['registrationGeneration'],lensEpoch=camera['lensEpoch'],
          mapTransformSha256=transform,depthMeasured=False)
    except (ImportError,OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,ArithmeticError,sqlite3.Error):
        return None

def group(state,records,permitted):
    views=[];seen=set();found={}
    for row in records:
        if row.get('kind')not in ('box','image','mask'):continue
        raw=row['payload'].get('view')or{}
        if not raw.get('source') or raw['source'] not in permitted:continue
        marker=(row['senseRequestId'],raw.get('source'),raw.get('observedAt'),raw.get('sha256'))
        if marker not in seen:
            seen.add(marker)
            data=describe(state,raw,permitted)
            if data:found[marker]={**data,'imageSha256':raw['sha256'],'boxDecisionIds':[]}
        item=found.get(marker)
        if not item:continue
        if row['kind']=='box':
            # A separate slot may share a raster without carrying an optical
            # witness. Never grant it the first slot's verification.
            check=describe(state,raw,permitted)
            if not check or not all(item.get(k)==v for k,v in check.items()):continue
            native=row['payload'].get('decisionEvidenceId')
            if native:item['boxDecisionIds'].append(native)
        if row['kind']=='image':item['imageArtifactId']=row['artifactId']
    views=list(found.values())
    if not views:return None
    return dict(views=views,meaning='These exact recorded views passed the retained camera checks. An independent live status sample may refer to another frame. It cannot invalidate this result. A verified bearing still needs a depth assumption for a point. Use the listed boxDecisionIds with best_position_object for individual estimates.')
