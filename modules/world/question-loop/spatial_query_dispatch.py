"""Trusted CLI seam for shared spatial query tools and numeric-only evidence receipts."""
import argparse,hashlib,json,os,re,uuid
from pathlib import Path
from spatial_query import query
from spatial_ray_search import search,digest,decision_ray

def receipt_root(state):return Path(state)/'spatial-receipts'
def load_receipt(state,id):
    if not isinstance(id,str) or not re.fullmatch(r'[a-f0-9]{64}',id):raise ValueError('invalid spatial receipt ID')
    p=receipt_root(state)/(id+'.json');x=json.loads(p.read_text(encoding='utf-8-sig'))
    if x.get('schema')!=1 or x.get('id')!=id or digest(x['result'])!=id:raise ValueError('spatial receipt integrity mismatch')
    return x['result']
def persist(state,result):
    id=digest(result);root=receipt_root(state);root.mkdir(parents=True,exist_ok=True)
    p=root/(id+'.json')
    if p.exists():load_receipt(state,id);return id
    tmp=root/(id+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf-8') as f:
            json.dump({'schema':1,'id':id,'result':result},f,sort_keys=True,separators=(',',':'),allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if tmp.exists():tmp.unlink()
    return id
def dispatch(state,args,allowed,decision_dbs=(),scan_mesh=None):
    state=Path(state);allowed=set(allowed)
    def check(source):
        if source not in allowed:raise ValueError('source not available to this tool scope')
    op=args['operation'];localization={}
    geometry=None
    if 'geometryId' in args:
        if op not in ('raycast_scan','ray_search') or any(k in args for k in ('decisionEvidenceId','region','rayReceiptId','uv')):
            raise ValueError('geometry supplies its own exact image primitive')
        from sensory_geometry import resolve_geometry
        geometry=resolve_geometry(state,args['geometryId'],allowed,decision_dbs,args.get('source'),localization=localization)
    if op=='compare_boxes':
        if set(args)!={'operation','decisionEvidenceIds'}:raise ValueError('two decision IDs required')
        from box_comparison import compare_boxes
        return compare_boxes(args['decisionEvidenceIds'],allowed,decision_dbs,state=state)
    if op=='raycast_scan':
        from scan_raycast import cast
        if set(args)-{'operation','source','region','uv','decisionEvidenceId','geometryId'}:raise ValueError('unsupported scan raycast field')
        if geometry is not None:
            from sensory_geometry import scan
            result=scan(state,geometry['ray'],allowed,scan_mesh,enrich=False)
        else:
            result=cast(state,args,allowed,decision_dbs,scan_mesh,localization=localization)
    elif op=='ray_search':
        a=dict(args)
        if set(a)-{'operation','source','region','rayReceiptId','decisionEvidenceId','geometryId','corroboratingRayReceiptId','depthInterval','count'}:raise ValueError('unsupported ray-search field')
        if geometry is not None:
            a.pop('geometryId');a.pop('source',None)
            a['rayEvidence']=geometry['ray']
        elif 'decisionEvidenceId' in a:
            if 'region' in a or 'rayReceiptId' in a:raise ValueError('decision receipt supplies its own exact crop')
            a['rayEvidence']=decision_ray(state,a.pop('decisionEvidenceId'),a.pop('source',None),allowed,decision_dbs,localization=localization)
        elif 'rayReceiptId' in a:
            if 'source' in a or 'region' in a:raise ValueError('select prior ray receipt or current source/region')
            prior=load_receipt(state,a.pop('rayReceiptId'))
            e=prior['rayEvidence'];check(e['source']);a['rayEvidence']=e
        else:check(a['source'])
        if 'corroboratingRayReceiptId' in a:
            peer=load_receipt(state,a.pop('corroboratingRayReceiptId'))
            e=peer['rayEvidence'];check(e['source']);a['corroboratingRayEvidence']=e
        result=search(state,a)
        for c in result['candidates']:
            for key in ('otherViewCrops','otherViewUnavailableOrOutside'):
                c[key]=[v for v in c[key] if v['source'] in allowed]
    else:
        if op=='resolve_crop':check(args['source'])
        if op=='match_points':
            for o in args['observations']:check(o['source'])
        if op=='relation':
            for k in ('from','to','viewpoint'):
                v=args.get(k)
                if isinstance(v,str) and v.startswith('camera:'):check(v.split(':',1)[1])
        paging=op=='anchors' and ('limit' in args or 'offset' in args)
        if paging:
            size=args.get('limit')
            start=args.get('offset',0)
            if (set(args)-{'operation','limit','offset'} or type(start)is not int or start<0
                    or ('limit' in args and (type(size)is not int or size<=0))):
                raise ValueError('invalid anchor page')
        result=query(state,{'operation':'anchors'} if paging else args)
        if op=='anchors':
            result['unlocatedCameras']=[s for s in result.get('unlocatedCameras',[]) if s in allowed]
            result['anchors']=[x for x in result['anchors'] if not x['id'].startswith('camera:') or x['id'].split(':',1)[1] in allowed]
            if paging:
                items=result['anchors']
                page=items[start:] if size is None else items[start:start+size]
                last=start+len(page)
                result.update(anchors=page,totalAnchors=len(items),offset=start,hasMore=last<len(items))
                if last<len(items):
                    result['nextPage']={'operation':'anchors','limit':size,'offset':last}
    if op in ('resolve_crop','ray_search','raycast_scan'):
        from image_geometry import describe_pixels
        result['imageGeometry']=describe_pixels(state,result)
    # Numeric comparison only. No capture, new projection authority or pin.
    if op in ('ray_search','raycast_scan') and scan_mesh and (result.get('rayEvidence') or {}).get('region'):
        from landmark_projection import compare_landmarks,compact_comparison
        inspected=[result['rayEvidence']]
        if result.get('corroboration'):
            inspected.append(result['corroboration']['evidence'])
        result['historicalLandmarks']=compact_comparison(compare_landmarks(state,scan_mesh,inspected,allowed))
    # Anchor/relation queries need not become pin receipts; geometry observations do.
    if op in ('ray_search','resolve_crop','match_points','raycast_scan'):
        result={**result,'receiptId':persist(state,result)}
    # Display context stays outside the content-addressed numerical ray and scan receipt.
    if localization:
        result['decisionBox']={**localization,'decisionEvidenceId':result['rayEvidence']['camera']['decisionEvidenceId'],
            'basis':'The fraction is relative to the submitted image or crop. The score is a model estimate of localization quality. Alignment and a ray crossing cannot validate the predicted rectangle.'}
    if op=='raycast_scan' and result['status']=='hit' and args.get('decisionEvidenceId'):
        result['pinAffordance']={'geometryReceiptId':result['receiptId'],'decisionEvidenceIds':[args['decisionEvidenceId']],'note':'If the surface supports the identification, pass these two fields to pin_spatial_thing with the existing entityId. Resolve the entity first. For a revision include the prior pin assertion ID in revises. This is an approximate historical surface point.'}
    if geometry is not None:
        result['geometryId']=args['geometryId']
        if op=='raycast_scan' and result['status']=='hit':
            result['pinAffordance']={'geometryReceiptId':result['receiptId'],'geometryId':args['geometryId'],
                'note':'The first historical surface is provisional. A separate pin assertion can reference the exact source geometry.'}
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--args',required=True);p.add_argument('--allowed-sources',required=True);p.add_argument('--decision-dbs',default='[]');p.add_argument('--scan-mesh',default='null');a=p.parse_args()
    allowed=json.loads(a.allowed_sources)
    if not isinstance(allowed,list) or not all(isinstance(x,str) for x in allowed):raise ValueError('trusted allowed source list required')
    dbs=json.loads(a.decision_dbs)
    if not isinstance(dbs,list) or not all(isinstance(x,str) for x in dbs):raise ValueError('trusted decision ledger list required')
    result=dispatch(a.state,json.loads(a.args),allowed,dbs,json.loads(a.scan_mesh))
    try:
        from sensory_spatial import spatial_receipt
        result['sensoryReceipt']=spatial_receipt(a.state,'spatial_query',result,allowed)
    except Exception as e:
        result['sensoryReceipt']={'status':'unavailable','code':type(e).__name__}
    print(json.dumps(result,separators=(',',':'),allow_nan=False))
