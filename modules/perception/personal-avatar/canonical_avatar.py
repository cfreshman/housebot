"""Canonical bone-local personalized shape and observed color evidence, no face recognition.
Explicit local session only; exact hull/pose match and exact native-frame/mask SHA for color.
No model or display overwrite. Unknown bins remain unknown and clothing appearance is epoch-specific.
"""
import os
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[k]='1'
import numpy as np,cv2,sys,json,pathlib,time,datetime as dt,hashlib,base64,collections,argparse,sqlite3,math
ROOT=pathlib.Path(__file__).resolve().parent
STATE=ROOT.parent.parent/'state'
sys.path.insert(0,str(ROOT.parent.parent/'src/housebot/world'));sys.path.insert(0,str(ROOT.parent.parent/'src/housebot/perception'))
from visual_hull import project
from person_hull_runtime import current_mask,match_mask,stamp
from person_mask import decode_mask
cv2.setNumThreads(1)
LINKS=[('torso','pelvis','neck'),('head','neck','head'),('left_upper_arm','left_0','left_1'),('left_forearm','left_1','left_2'),('right_upper_arm','right_0','right_1'),('right_forearm','right_1','right_2'),('left_thigh','left_leg_0','left_leg_1'),('left_shin','left_leg_1','left_leg_2'),('left_foot','left_leg_2','left_leg_3'),('right_thigh','right_leg_0','right_leg_1'),('right_shin','right_leg_1','right_leg_2'),('right_foot','right_leg_2','right_leg_3')]
NB=6;NA=12
def read(p):
    try:return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return None
def atomic(p,v):
    q=p.with_suffix('.tmp');q.write_text(json.dumps(v,separators=(',',':'),allow_nan=False));os.replace(q,p)
def unit(v):
    n=np.linalg.norm(v);return v/n if n>1e-7 else None
def body_basis(J):
    x=unit(J['left_0']-J['right_0']);y=unit(J['neck']-J['pelvis'])
    if x is None or y is None:return None
    z=unit(np.cross(x,y))
    if z is None:return None
    x=unit(np.cross(y,z));return x,y,z
def bone_frames(J):
    basis=body_basis(J)
    if basis is None:return []
    bx,by,bz=basis;out=[]
    for name,a,b in LINKS:
        if a not in J or b not in J:continue
        O=J[a];d=J[b]-O;L=np.linalg.norm(d)
        if L<.035:continue
        axis=d/L
        # Fixed body-forward tangent where possible; fallback body lateral when parallel.
        u=unit(bz-axis*np.dot(bz,axis))
        if u is None or abs(np.dot(axis,bz))>.93:u=unit(bx-axis*np.dot(bx,axis))
        if u is None:continue
        v=unit(np.cross(axis,u));out.append((name,O,axis,L,u,v))
    return out
def canonical(P,J):
    frames=bone_frames(J)
    if not frames:return None
    vals=[];distance=[]
    for name,O,a,L,u,v in frames:
        delta=P-O;t=(delta@a)/L;du=delta@u;dv=delta@v;r=np.hypot(du,dv)
        d=np.hypot(r,np.maximum(np.maximum(-t,t-1),0)*L)
        # Normalization prevents large torso stealing smaller-limb surface points.
        prior=.29 if name=='torso' else .18 if name=='head' else .11
        distance.append(d/prior);vals.append((t,du,dv,r))
    ids=np.argmin(np.stack(distance,axis=1),axis=1)
    result={}
    for i,(name,O,a,L,u,v) in enumerate(frames):
        t,du,dv,r=vals[i];sel=np.where((ids==i)&(t>=.08)&(t<=.92)&(r>.015)&(r<(.75 if name=='torso' else .35)))[0]
        if len(sel)<10:continue
        theta=np.mod(np.arctan2(dv[sel],du[sel]),2*np.pi)
        bi=np.clip((t[sel]*NB).astype(int),0,NB-1);ai=np.clip((theta/(2*np.pi)*NA).astype(int),0,NA-1)
        cells={}
        for b,an in set(zip(bi.tolist(),ai.tolist())):
            ix=sel[(bi==b)&(ai==an)]
            if len(ix)>=2:cells[f'{b}:{an}']={'r':float(np.median(r[ix])),'n':len(ix),'indices':ix}
        result[name]={'length':float(L),'cells':cells}
    return result
def color_vertex_samples(P,frames,B):
    """Only verified actual exact-frame person-mask projected foreground, near-depth z-buffer."""
    colors=[[] for _ in range(len(P))]
    for im,mask,cam in frames:
        uv,valid=project(P,cam,B);R=np.array(cam['R_world_to_camera']);C=np.array(cam['position_display']);z=((P-C)@B.T@R.T)[:,2]
        H,W=im.shape[:2];x=np.clip((uv[:,0]*W).astype(int),0,W-1);y=np.clip((uv[:,1]*H).astype(int),0,H-1)
        er=cv2.erode(cv2.resize(mask,(W,H),interpolation=cv2.INTER_NEAREST),np.ones((5,5),np.uint8))
        good=valid&(er[y,x]>0)&np.isfinite(z);indices=np.where(good)[0]
        if not len(indices):continue
        # Quantized pixel-cell nearest surface (use 4 px cell to avoid sparse triangulation leaks).
        key=(y[indices]//4)*(W//4+1)+x[indices]//4;order=np.argsort(z[indices]);seen=set()
        for k in order:
            idx=indices[k];bucket=int(key[k])
            if bucket in seen:continue
            seen.add(bucket);colors[idx].append(im[y[idx],x[idx],::-1].tolist())
    return colors
def compress(sample,colors=None):
    result={}
    for bone,rec in sample.items():
        out={'length':rec['length'],'cells':{}}
        for key,v in rec['cells'].items():
            item={'radius':round(v['r'],5),'surfaceSamples':int(v['n'])}
            if colors is not None:
                c=[rgb for i in v['indices'] for rgb in colors[i]]
                if len(c)>=3:item['rgb']=np.rint(np.median(c,axis=0)).astype(int).tolist();item['colorSamples']=len(c)
            out['cells'][key]=item
        result[bone]=out
    return result
def canonical_joints(J):
    basis=body_basis(J)
    if basis is None:return {}
    B=np.stack(basis,axis=1);O=J['pelvis']
    return {k:((v-O)@B).round(6).tolist() for k,v in J.items()}
def rest_score(J):
    # Select a real observed near-straight posture, never invent a rest pose.
    score=0.
    for a,b,c in [('left_leg_0','left_leg_1','left_leg_2'),('right_leg_0','right_leg_1','right_leg_2'),('left_0','left_1','left_2'),('right_0','right_1','right_2')]:
        if all(k in J for k in (a,b,c)):
            x=unit(J[b]-J[a]);y=unit(J[c]-J[b])
            if x is not None and y is not None:score+=float(np.dot(x,y))
    return score+.03*len(J)
def make_evidenced_mesh(modeldoc,ref,epoch=None):
    J={k:np.array(v,float) for k,v in ref.items()};frames=bone_frames(J);P=[];C=[];faces=[]
    for bone,O,a,L,u,v in frames:
        rec=modeldoc['bones'].get(bone)
        if not rec:continue
        idx={}
        for key,q in rec['cells'].items():
            if q['state']!='measured-repeat':continue
            b,an=map(int,key.split(':'));angle=(an+.5)*2*np.pi/NA;t=(b+.5)/NB;r=q['medianRadius']
            point=O+t*L*a+r*(math.cos(angle)*u+math.sin(angle)*v)
            color=q.get('appearanceByEpoch',{}).get(epoch,{}).get('rgb',[145,145,145])
            idx[b,an]=len(P);P.append(point.tolist());C.append(color)
        for b in range(NB-1):
            for an in range(NA):
                k=[(b,an),(b,(an+1)%NA),(b+1,an),(b+1,(an+1)%NA)]
                # Faces only where all four adjacent surface cells repeatedly observed.
                if all(x in idx for x in k):faces.extend([[idx[k[0]],idx[k[1]],idx[k[2]]],[idx[k[1]],idx[k[3]],idx[k[2]]]])
    return P,C,faces
def write_mesh(path,P,C,faces):
    if not P or not faces:return False
    lines=['ply','format ascii 1.0',f'element vertex {len(P)}','property float x','property float y','property float z','property uchar red','property uchar green','property uchar blue',f'element face {len(faces)}','property list uchar int vertex_indices','end_header']
    lines += [' '.join([*(f'{x:.6f}' for x in p),*(str(int(x)) for x in c)]) for p,c in zip(P,C)]
    lines += ['3 '+' '.join(map(str,f)) for f in faces]
    q=path.with_suffix('.tmp');q.write_text('\n'.join(lines)+'\n');os.replace(q,path);return True
def model(samples):
    bones={}
    for name,_,_ in LINKS:
        obs=[s['bones'][name] for s in samples if name in s['bones']]
        if not obs:continue
        lens=np.array([q['length'] for q in obs]);cells={}
        keys=set(k for q in obs for k in q['cells'])
        for k in sorted(keys):
            pool=[q['cells'][k] for q in obs if k in q['cells']]
            radii=np.array([q['radius'] for q in pool]);entry={'observations':len(pool),'medianRadius':round(float(np.median(radii)),5),'madRadius':round(float(np.median(np.abs(radii-np.median(radii)))),5),'state':'measured-repeat' if len(pool)>=3 else 'provisional'}
            by_epoch={}
            for sample in samples:
                item=sample.get('bones',{}).get(name,{}).get('cells',{}).get(k,{})
                if 'rgb' in item:by_epoch.setdefault(sample.get('appearanceEpoch','synthetic'),[]).append(item['rgb'])
            if by_epoch:entry['appearanceByEpoch']={ep:{'rgb':np.rint(np.median(rgb,axis=0)).astype(int).tolist(),'observations':len(rgb)} for ep,rgb in by_epoch.items()}
            cells[k]=entry
        bones[name]={'lengthMedian':round(float(np.median(lens)),5),'lengthMad':round(float(np.median(np.abs(lens-np.median(lens)))),5),'lengthObservations':len(lens),'cells':cells,'unknownCellCount':NB*NA-len(cells)}
    return {'method':'observed stereo-hull canonical bone-local robust radii/color; not SMPL or neural avatar','sampleCount':len(samples),'bones':bones,'displayPromotion':False}
def exact_image(state,src,observed_at):
    """Snapshot producer uses same pose stamp for same native frame. Exact equality only; no approximate timestamp."""
    p=state/'segmentation-input'/f'{src}.json';a=read(p)
    if not a or a.get('source')!=src or a.get('observedAt')!=observed_at:return None
    try:b=(state/'segmentation-input'/f'{src}.jpg').read_bytes()
    except OSError:return None
    if hashlib.sha256(b).hexdigest()!=a.get('sha256') or read(p)!=a:return None
    im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR)
    if im is None or im.shape[:2]!=(a.get('height'),a.get('width')):return None
    return im,a['sha256']
def unpack(h):
    v=np.frombuffer(base64.b64decode(h['vertices'],validate=True),dtype='<i2').reshape(-1,3)
    if len(v)!=h['vertexCount'] or len(v)>65535:raise ValueError('bad mesh')
    return np.array(h['origin'])+v*h['step']
def frame_now(state,src,db,g,now):
    f=current_mask(state,src,db,now,g)
    if not f:return None
    img=exact_image(state,src,f['observedAt'])
    return f,img
def diverse(J,last):
    basis=body_basis(J)
    if basis is None:return None
    x,y,z=basis;desc=np.r_[z, J['pelvis']/2]
    if last is not None and np.linalg.norm(desc-last)<.12:return None
    return desc
def capture(args):
    ctl=read(args.control)
    if not ctl or ctl.get('enabled') is not True or not isinstance(ctl.get('trackId'),str) or not ctl.get('trackId'):raise ValueError('explicit session and selected live track required')
    sid=ctl.get('sessionId');epoch=ctl.get('appearanceEpoch')
    if not isinstance(sid,str) or not sid.isalnum() or not isinstance(epoch,str) or not epoch.isalnum():raise ValueError('invalid session or appearance epoch')
    if not 0<stamp(ctl.get('expiresAt'))-time.time()<=3600:raise ValueError('bounded active session required')
    dest=args.output/sid;dest.mkdir(parents=True,exist_ok=True)
    samplefile=dest/'selected-samples.json';samples=read(samplefile) or []
    if any(x.get('trackId')!=ctl['trackId'] for x in samples):raise ValueError('existing session belongs to a different explicit track; start a new session')
    if not 1<=args.max_samples<=120 or not 0<args.seconds<=3600:raise ValueError('capture bounds exceeded')
    B=np.array(read(args.state/'calibration/reference-display-transform.json')['basis'])
    db=sqlite3.connect((args.state/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.2)
    rings={s:collections.deque(maxlen=5) for s in ('living','kitchen')};last=None;seen={tuple(x['sourceObservationIds']) for x in samples};counts=collections.Counter();begin=time.monotonic()
    try:
        while time.monotonic()-begin<args.seconds and len(samples)<args.max_samples:
            now=time.time();latest=read(args.control)
            if latest!=ctl or now>stamp(ctl['expiresAt']):break
            health=read(args.state/'perception-health.json') or {}
            if (health.get('ram') or {}).get('availableMiB',0)<2200 or (health.get('cpu') or {}).get('utilizationPct',100)>80:time.sleep(.5);continue
            guard=read(args.state/'camera-registration-validity.json') or {};g=guard.get('sources',{}) if now-stamp(guard.get('updatedAt'))<2 else {}
            room=read(args.state/'station-room.json') or {};hull=read(args.state/'person-hulls.json') or {};tracks=[t for t in room.get('trackedPositions',[]) if t.get('confirmed') and t.get('observationState')=='observed']
            # No identity inference across different track IDs. Explicit selection expires on track disappearance.
            if len(tracks)!=1 or str(tracks[0].get('trackId'))!=ctl['trackId']:
                for ring in rings.values():ring.clear()
                counts['ambiguous-or-no-selected-track']+=1;time.sleep(.1);continue
            for src,ring in rings.items():
                f=frame_now(args.state,src,db,g,now)
                if f and not any(v[0]['id']==f[0]['id'] for v in ring):ring.append(f)
                while ring and now-ring[0][0]['stamp']>1:ring.popleft()
            t=tracks[0];rig=t.get('rigPose') or {};ids=rig.get('sourceObservationIds') or [];gens=rig.get('registrationGenerations') or []
            q=next((v for v in hull.get('bodies',[]) if str(v.get('trackId'))==ctl['trackId'] and v.get('sourceObservationIds')==ids and v.get('registrationGenerations')==gens and v.get('observedAt')==rig.get('observedAt')),None)
            if not q or len(ids)!=2 or len(gens)!=2 or tuple(ids) in seen or now-stamp(q['observedAt'])>.65 or rig.get('space')!='room-absolute, two-view triangulated':time.sleep(.1);continue
            if any(not g.get(src,{}).get('validForWorldGeometry') or g[src].get('registrationGeneration')!=gen for src,gen in zip(('living','kitchen'),gens)):continue
            J={k:np.asarray(v,float) for k,v in (rig.get('filteredJoints') if rig.get('filteredAt')==rig.get('observedAt') and rig.get('filteredJoints') else rig.get('joints',{})).items() if np.shape(v)==(3,) and np.isfinite(v).all()}
            if not all(k in J for k in ('pelvis','neck','left_0','right_0')):continue
            descriptor=diverse(J,last)
            if descriptor is None:counts['near-duplicate']+=1;time.sleep(.1);continue
            P=unpack(q['mesh']);b=canonical(P,J)
            if not b:continue
            views=[];hashes=[]
            for src,oid,gen in zip(('living','kitchen'),ids,gens):
                pair=next((f for f in rings[src] if f[0]['id']==oid and f[0]['generation']==gen),None)
                if not pair or pair[1] is None:continue
                f,(im,sha)=pair;m=match_mask(J,f,B)
                if not m:continue
                mask=decode_mask(m['mask']);views.append((im,mask,f['camera']));hashes.append({'source':src,'sourceObservationId':oid,'frameSha256':sha,'observedAt':f['observedAt'],'generation':gen})
            color=color_vertex_samples(P,views,B) if views else None
            item={'sourceObservationIds':ids,'registrationGenerations':gens,'observedAt':q['observedAt'],'trackId':ctl['trackId'],'appearanceEpoch':epoch,'method':q['method'],'colorFrameReceipts':hashes,'canonicalJoints':canonical_joints(J),'restReferenceScore':rest_score(J),'bones':compress(b,color)}
            samples.append(item);seen.add(tuple(ids));last=descriptor;counts['selected']+=1
            atomic(samplefile,samples);candidate=model(samples)
            references=[x for x in samples if x.get('canonicalJoints')]
            if references:
                ref=max(references,key=lambda x:x['restReferenceScore']);P0,C0,F0=make_evidenced_mesh(candidate,ref['canonicalJoints'],epoch)
                candidate['meshEvidence']={'referenceSourceObservationIds':ref['sourceObservationIds'],'vertexCount':len(P0),'faceCount':len(F0),'onlyRepeatedObservedCells':True,'unknownAreasLeftOpen':True,'appearanceEpoch':epoch}
                if write_mesh(dest/'canonical-observed-surface.ply',P0,C0,F0):candidate['meshEvidence']['file']='canonical-observed-surface.ply'
            atomic(dest/'canonical-shape-candidate.json',candidate)
            atomic(dest/'status.json',{'state':'collecting','counts':dict(counts),'selectedSamples':len(samples),'colorPairedSamples':sum(bool(x['colorFrameReceipts']) for x in samples),'canonicalDisplayChanged':False})
            time.sleep(.4)
    finally:
        db.close();rings.clear()
        atomic(dest/'status.json',{'state':'stopped','counts':dict(counts),'selectedSamples':len(samples),'colorPairedSamples':sum(bool(x['colorFrameReceipts']) for x in samples),'canonicalDisplayChanged':False})
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--control',required=True,type=pathlib.Path);p.add_argument('--state',type=pathlib.Path,default=STATE);p.add_argument('--output',required=True,type=pathlib.Path);p.add_argument('--seconds',type=float,default=300);p.add_argument('--max-samples',type=int,default=60);capture(p.parse_args())
