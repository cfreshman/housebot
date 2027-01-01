"""Bounded current-only, exact observed stereo person hulls. No raw image or mask history."""
import argparse,base64,collections,datetime as dt,json,pathlib,sqlite3,time,sys,os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('OMP_NUM_THREADS','1')
import numpy as np
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'perception'))
from visual_hull import build_hull,project
from person_mask import decode_mask
SOURCES=('living','kitchen')
NAMES={'head':0,'left_0':11,'left_1':13,'left_2':15,'right_0':12,'right_1':14,'right_2':16,'left_leg_0':23,'left_leg_1':25,'left_leg_2':27,'left_leg_3':31,'right_leg_0':24,'right_leg_1':26,'right_leg_2':28,'right_leg_3':32}
def read(path):
 try:return json.loads(pathlib.Path(path).read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return None
_FILES={}
def cached_read(path):
 path=pathlib.Path(path)
 try:
  st=path.stat();sig=(st.st_mtime_ns,st.st_size)
 except OSError:return None,None
 prev=_FILES.get(path)
 if prev and prev[0]==sig:return prev[1],sig
 value=read(path)
 if value is not None:_FILES[path]=(sig,value)
 return value,sig
_MASKS={}
def stamp(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (ValueError,AttributeError,TypeError):return -1e12
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
def write(path,value):
 tmp=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
 try:
  tmp.write_text(json.dumps(value,separators=(',',':')),encoding='utf8')
  for _ in range(5):
   try:os.replace(tmp,path);return True
   except PermissionError:time.sleep(.012)
  return False
 except OSError:return False
 finally:
  try:tmp.unlink(missing_ok=True)
  except OSError:pass
def guard(root,now):
 g=cached_read(root/'camera-registration-validity.json')[0] or {};return g.get('sources',{}) if -.5<=now-stamp(g.get('updatedAt'))<=2 else {}
def current_mask(root,src,db,now,g):
 d,ds=cached_read(root/'person-masks'/f'{src}.json');c,cs=cached_read(root/'calibration'/f'{src}-registration.json');v=g.get(src,{})
 if not d or not c or not v.get('validForWorldGeometry') or v.get('registrationGeneration')!=c.get('registeredAt'):return None
 try:
  if not -.5<=now-stamp(d['observedAt'])<=1 or not d['validRegistration'] or d['registrationGeneration']!=c.get('registeredAt'):return None
  key=(ds,cs,v.get('registrationGeneration'),d['observationId'])
  hit=_MASKS.get(src)
  if hit and hit[0]==key:return hit[1]
  row=db.execute("select observed_at,payload from observations where id=? and source=? and kind='pose'",(d['observationId'],src)).fetchone()
  if not row or row[0]!=d['observedAt']:return None
  p=json.loads(row[1]);rows=[]
  for m in d['masks']:
   i=m['personIndex'];q=m['quality'];ids=p['pose_track_ids']
   if i>=len(ids) or i>=len(p['poses']) or ids[i]!=m['trackId'] or q['visibleLandmarks']<6 or q['landmarkSupport']<.75:continue
   mask=decode_mask(m['mask'])
   if mask.any():rows.append({'mask':m['mask'],'quality':q,'pose':p['poses'][i],'sensorTrackId':ids[i]})
  result={'id':d['observationId'],'stamp':stamp(d['observedAt']),'observedAt':d['observedAt'],'camera':c,'generation':d['registrationGeneration'],'rows':rows};_MASKS[src]=(key,result);return result
 except (KeyError,ValueError,TypeError,sqlite3.Error,IndexError):return None
def match_mask(j,frame,B):
 if not frame['rows']:return None
 scores=[]
 for row in frame['rows']:
  P=[];uv=[]
  for name,i in NAMES.items():
   if name not in j or i>=len(row['pose']):continue
   q=row['pose'][i]
   if min(q.get('visibility') or 0,q.get('presence') or 0)<.5:continue
   P.append(j[name]);uv.append([q['x'],q['y']])
  if len(P)<4:continue
  pr,valid=project(np.asarray(P),frame['camera'],B)
  if valid.sum()<4:continue
  score=float(np.median(np.linalg.norm((pr[valid]-np.array(uv)[valid])*[1920,1080],axis=1)))
  scores.append((score,row))
 scores.sort(key=lambda x:x[0])
 if not scores or scores[0][0]>40 or len(scores)>1 and scores[1][0]-scores[0][0]<12:return None
 return scores[0][1]
def pack(h):
 v=np.asarray(h['vertices'],np.float32);f=np.asarray(h['faces'],np.uint32).reshape(-1)
 if len(v)>65535 or len(v)<30 or len(f)>360000 or not np.isfinite(v).all() or f.max()>=len(v):return None
 lo=v.min(0);step=.002;delta=np.rint((v-lo)/step)
 if delta.max()>32767:return None
 return {'encoding':'i16-u16-le','origin':lo.tolist(),'step':step,'vertexCount':len(v),'indexCount':len(f),'vertices':base64.b64encode(delta.astype('<i2').tobytes()).decode(),'indices':base64.b64encode(f.astype('<u2').tobytes()).decode()}
def main():
 p=argparse.ArgumentParser();p.add_argument('--state',required=True,type=pathlib.Path);p.add_argument('--output',required=True,type=pathlib.Path);p.add_argument('--seconds',type=float,default=0);p.add_argument('--max-hz',type=float,default=4);p.add_argument('--proof',action='store_true');a=p.parse_args();root=a.state;B=np.array(read(root/'calibration/reference-display-transform.json')['basis']);db=sqlite3.connect((root/'observations.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.3)
 rings={s:collections.deque(maxlen=12) for s in SOURCES};cache={};published=None;start=time.monotonic();next_build=0;counts=collections.Counter();proof=False
 print('person hull current-only ready',flush=True)
 try:
  while not a.seconds or time.monotonic()-start<a.seconds:
   now=time.time();g=guard(root,now)
   for src,r in rings.items():
    v=current_mask(root,src,db,now,g)
    if v and not any(q['id']==v['id'] for q in r):r.append(v)
    while r and now-r[0]['stamp']>1:r.popleft()
   room=cached_read(root/'station-room.json')[0] or {};out=[];did_work=False
   health=cached_read(root/'perception-health.json')[0] or {};available=(health.get('ram') or {}).get('availableMiB')
   for t in (room.get('trackedPositions') or [])[:4]:
    rig=t.get('rigPose') or {};ids=rig.get('sourceObservationIds') or [];gens=rig.get('registrationGenerations') or [];at=rig.get('observedAt');tid=str(t.get('trackId') or '')
    if not tid or not t.get('confirmed') or t.get('observationState')!='observed' or rig.get('space')!='room-absolute, two-view triangulated' or not -.5<=now-stamp(at)<=.75 or len(ids)!=2 or len(gens)!=2:continue
    if any(not g.get(s,{}).get('validForWorldGeometry') or g[s].get('registrationGeneration')!=gen for s,gen in zip(SOURCES,gens)):continue
    frames=[next((f for f in rings[s] if f['id']==id and f['generation']==gen),None) for s,id,gen in zip(SOURCES,ids,gens)]
    key=(tid,tuple(ids),tuple(gens))
    J=dict(rig.get('filteredJoints') if rig.get('filteredAt')==at and rig.get('filteredJoints') else rig.get('joints',{}))
    if rig.get('filteredAt')==at:
     for k,v in (rig.get('displayJoints') or {}).items():
      if rig.get('jointStates',{}).get(k)=='derived-observed':J[k]=v
    if 'pelvis' not in J:continue
    def compatible(rec):
     lag=stamp(at)-stamp(rec['observedAt']);age=now-stamp(rec['observedAt']);anchor=np.asarray(rec['poseAnchor']);p=np.asarray(J['pelvis'])
     if not -.02<=lag<=.20 or not -.5<=age<=.35 or np.linalg.norm(anchor-p)>.30:return False
     if rec.get('poseHead') is not None and 'head' in J:
      if np.linalg.norm((np.asarray(rec['poseHead'])-anchor)-(np.asarray(J['head'])-p))>.42:return False
     return True
    if key in cache:out.append(cache[key]);continue
    recent=[rec for k,rec in cache.items() if k[0]==tid and k[2]==tuple(gens) and compatible(rec)]
    previous=max(recent,key=lambda r:stamp(r['observedAt'])) if recent else None
    if not all(frames) or abs(frames[0]['stamp']-frames[1]['stamp'])>.18 or time.monotonic()<next_build or (available is not None and available<512):
     if previous:out.append(previous)
     continue
    matched=[match_mask(J,f,B) for f in frames]
    if not all(matched):
     counts['mask_ambiguous']+=1
     if previous:out.append(previous)
     continue
    begin=time.perf_counter();h=build_hull(J,[x['mask'] for x in matched],[f['camera'] for f in frames],B,quality_check=False)
    if not h:
     counts['empty']+=1
     if previous:out.append(previous)
     continue
    mesh=pack(h)
    if not mesh:continue
    elapsed=round((time.perf_counter()-begin)*1000,1);next_build=time.monotonic()+1/max(1,a.max_hz);did_work=True
    rec={'trackId':tid,'observedAt':at,'sourceObservationIds':ids,'registrationGenerations':gens,'poseAnchor':J['pelvis'],'poseHead':J.get('head'),'method':'joint-guided calibrated two-view current person-mask intersection','runtimeMs':elapsed,'mesh':mesh}
    cache[key]=rec;out.append(rec);counts['hulls']+=1
    if a.proof:
     print(json.dumps({'actualTrackMatched':True,'observedAt':at,'sourceObservationIds':ids,'vertexCount':mesh['vertexCount'],'indexCount':mesh['indexCount'],'runtimeMs':elapsed,'skewMs':round(abs(frames[0]['stamp']-frames[1]['stamp'])*1000,1)}),flush=True);proof=True
   cache={k:v for k,v in cache.items() if now-stamp(v['observedAt'])<=.75}
   key=tuple((x['trackId'],tuple(x['sourceObservationIds'])) for x in out)
   if key!=published:
    if write(a.output,{'schema':1,'at':iso(now),'bodies':out,'counts':dict(counts)}):published=key
   if a.proof and proof:break
   time.sleep(.04)
 finally:db.close()
 print(json.dumps({'counts':dict(counts),'matchedProof':proof}),flush=True)
if __name__=='__main__':main()



