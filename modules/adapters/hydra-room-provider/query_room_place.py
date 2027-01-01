"""Read existing linked native Hydra candidate evidence. No authority writes or inferred identities.
Preserve uint64 native IDs as strings across the JavaScript tool boundary.
"""
from pathlib import Path
import argparse,json,hashlib,sys

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def display_frame(state,job,spec):
    # Same registered similarity composition used by the existing Station candidate
    # mapping path. Only expose it if the saved preview matrix matches its inputs.
    import numpy as np
    root=job.parents[1];a=root/spec['alignment'];ref=Path(state)/'calibration/reference-display-transform.json'
    if sha(a)!=spec['identity']['alignmentSha256']:return None
    alignment=read(a);reference=read(ref)
    R=np.asarray(alignment['rotation'],float);t=np.asarray(alignment['translation'],float);B=np.asarray(reference['basis'],float);center=np.asarray(reference['center'],float)
    M=np.eye(4);M[:3,:3]=B.T@(float(alignment['scale'])*R);M[:3,3]=B.T@(t-center)
    if not np.isfinite(M).all() or np.linalg.det(M[:3,:3])<=0:return None
    for p in (job/'joint-to-station-transform.json',root/'joint-to-station-transform.json'):
        if not p.is_file():continue
        raw=read(p)
        if raw.get('sourceAlignmentSha256',sha(a))!=sha(a) or raw.get('sourceReferenceDisplaySha256',sha(ref))!=sha(ref):continue
        exact=np.asarray(raw['matrix_column_vector'],float)
        if exact.shape==(4,4) and np.allclose(exact,M,rtol=0,atol=1e-9):
            return {'matrixColumnVector':exact.tolist(),'sourceSavedTransformSha256':sha(p),'sourceAlignmentSha256':sha(a),'sourceReferenceDisplaySha256':sha(ref),'referenceMapFrameSha256':spec['identity']['mapFrameSha256'],'metric':False,'stageOnly':True,'equation':'display = reference_to_station @ joint_to_reference @ native_point'}
    return None

def query_candidate(state,job,receipt,options):
    job=Path(job).resolve();receipt=Path(receipt).resolve();spec=read(job/'job.json');candidate=job.parents[1];expected=(candidate/'hydra-room-place-candidates').resolve()
    if not receipt.is_relative_to(expected):return {'status':'room-place-evidence-invalid'}
    r=read(receipt);identity=r['identity']
    if r['kind']!='candidate-native-hydra-room-place-geometry' or r['isAuthoritative'] is not False or r['mapModified'] is not False or r['metric'] is not False:return {'status':'room-place-evidence-invalid'}
    if identity['sourceJobSha256']!=sha(job/'job.json') or r['candidateFrameSha256']!=spec['identity']['candidateFrameSha256'] or r['captureSession']!=spec['identity']['captureSession']:return {'status':'room-place-evidence-invalid'}
    graph_path=receipt.parent/'native-dsg.json';a=next(x for x in r['artifacts'] if x['name']==graph_path.name)
    if sha(graph_path)!=a['sha256']:return {'status':'room-place-evidence-source-changed'}
    g=read(graph_path);nodes={str(n['id']):n for n in g['nodes']};layers={3:'place',4:'room'}
    if len(nodes)!=len(g['nodes']) or len(g['edges'])!=r['edges'] or sum(n['layer']==3 for n in nodes.values())!=r['places'] or sum(n['layer']==4 for n in nodes.values())!=r['rooms'] or any(str(e['source']) not in nodes or str(e['target']) not in nodes for e in g['edges']):return {'status':'room-place-evidence-invalid'}
    try:frame=display_frame(state,job,spec)
    except (OSError,KeyError,ValueError):frame=None
    layer=options.get('layer','rooms');target=options.get('nativeId');allowed={'rooms':{4},'places':{3},'all':{3,4}}[layer]
    full=[(k,n) for k,n in nodes.items() if n['layer'] in allowed and (target is None or target==k)]
    full.sort(key=lambda v:(v[1]['layer'],v[0]));offset=options.get('offset',0);limit=options.get('limit',12);picked=full[offset:offset+limit];selected={k for k,_ in picked}
    def node(k,n):
        at=n['attributes'];pos=at.get('position');result={'nativeId':k,'kind':layers[n['layer']],'position':pos,'clearanceMapUnits':at.get('distance') if n['layer']==3 else None,'nativeName':at.get('name') or None}
        if frame is not None and pos is not None:
            import numpy as np
            matrix=np.asarray(frame['matrixColumnVector']);result['previewDisplayPosition']=(matrix@np.asarray([*pos,1.0]))[:3].tolist()
        return result
    edges=[]
    for e in g['edges']:
        s,t=str(e['source']),str(e['target'])
        if s not in selected and t not in selected:continue
        sl,tl=nodes[s]['layer'],nodes[t]['layer'];edges.append({'sourceNativeId':s,'targetNativeId':t,'kind':'native-room-place-membership' if {sl,tl}=={3,4} else 'native-place-connectivity' if sl==tl==3 else 'native-room-connectivity','directed':g.get('directed'),'weight':e.get('info',{}).get('weight')})
    edge_offset=options.get('edgeOffset',0);edge_limit=options.get('edgeLimit',48);matching_edges=len(edges);edge_page=edges[edge_offset:edge_offset+edge_limit]
    return {'status':'ok','kind':'candidate-native-room-place-evidence','receiptSha256':sha(receipt),'nativeGraphSha256':a['sha256'],'candidateFrameSha256':r['candidateFrameSha256'],'captureSession':r['captureSession'],'processedAt':r['processedAt'],'metric':False,'units':r['units'],'captureTime':None,'isAuthoritative':False,'totalRooms':r['rooms'],'totalPlaces':r['places'],'nativeEdgeCount':r['edges'],'previewFrame':frame,'nodes':[node(k,n) for k,n in picked],'edges':edge_page,'matchingEdges':matching_edges,'nextEdgeOffset':edge_offset+len(edge_page) if edge_offset+len(edge_page)<matching_edges else None,'matchedNodes':len(full),'nextOffset':offset+len(picked) if offset+len(picked)<len(full) else None,'note':'Native candidate geometry topology from existing scan evidence. These are native room/place IDs, not canonical Trigraph entities or validated physical zones. No semantic room name, current presence or metric navigability is inferred. Preview display positions use the already verified saved Station candidate transform, not a metric location. Receipt hash is source-local provenance.'}

def lookup(state,options):
    root=Path(state).resolve()/'room-captures';linked=[]
    for status in root.glob('*/reconstruction/joint-*/native-dense-candidates/*/temporal-mapping-status.json'):
        try:
            row=read(status);name=(row.get('products') or {}).get('roomPlaces')
            if not name:continue
            job=status.parent;spec=read(job/'job.json');receipt=Path(name).resolve()
            if not receipt.is_relative_to(job.parents[1]/'hydra-room-place-candidates'):continue
            linked.append((spec['identity']['captureFinishedUnixMs'],job,receipt))
        except (OSError,ValueError,KeyError,TypeError):continue
    if not linked:return {'status':'room-place-evidence-unavailable','note':'No verified existing scan mapping product is linked. No inference or graph mutation.'}
    _,job,receipt=max(linked,key=lambda x:x[0]);return query_candidate(state,job,receipt,options)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);a=p.parse_args();print(json.dumps(lookup(a.state,json.load(sys.stdin)),separators=(',',':'),allow_nan=False))

