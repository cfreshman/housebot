"""Selected-source optical sync lens lease, called only by the existing exclusive controller.
No camera capture, credentials or new actuator. Durable metadata records exact prior requested mode;
readiness is proved by actual settled Linear optical receipt and current decoder/packet clock.
"""
import datetime as dt,json,math,os,time
from pathlib import Path
SOURCES=('kitchen','living');MODES=('3','0','4','2');TARGET='4'
def read(p):
 try:return json.loads(Path(p).read_text(encoding='utf-8-sig'))
 except (OSError,ValueError,TypeError):return {}
def stamp(v):
 try:return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
 except (ValueError,TypeError,AttributeError):return None
def fresh_stamp(v,now,ttl=2.5):
 t=stamp(v);return t is not None and -.25<=now-t<=ttl
def req_active(d,now=None):
 now=time.time() if now is None else now
 ts=d.get('updatedAt') if isinstance(d,dict) else None
 return isinstance(ts,(int,float)) and not isinstance(ts,bool) and math.isfinite(ts) and -.5<=now-ts/1000<=5 and d.get('schema')==1 and d.get('active') is True and d.get('lensRequest') is True and d.get('selectedCamera') in SOURCES and isinstance(d.get('session'),str) and 1<=len(d['session'])<=128
def actual_mode(ctx):
 e=(ctx or {}).get('epoch') or {};m=str(e.get('requestedMode'))
 return m if e.get('phase')=='settled' and m in MODES and isinstance(e.get('epoch'),str) else None
def mode_receipt(state,src,ctx,mode,now=None):
 now=time.time() if now is None else now
 e=ctx.get('epoch') or {};cache=ctx.get('cache') or {};entry=cache.get('entries',{}).get(str(mode),{});reported=entry.get('reportedMode',3 if str(mode)=='3' else None)
 if actual_mode(ctx)!=str(mode) or reported is None or e.get('readbackMode')!=reported:return None
 first=stamp(e.get('firstFreshFrameAt'));sha=e.get('firstFreshFrameSha')
 if first is None or not isinstance(sha,str) or len(sha)!=64:return None
 packet=read(state/('camera-clock-'+src+'.json'));rawpts={p.get('pts90k') for p in packet.get('videoPTS',[]) if isinstance(p,dict)}
 for folder in ('segmentation-input','feeds'):
  f=read(state/folder/(src+'.json'));c=f.get('captureClock') or {};at=stamp(f.get('observedAt'));pts=c.get('sourcePts')
  if f.get('source')!=src or not fresh_stamp(f.get('observedAt'),now) or at<first or c.get('decodedArrivalAt')!=f.get('observedAt') or c.get('sourceTimebaseNumerator')!=1 or c.get('sourceTimebaseDenominator')!=90000:continue
  if not isinstance(pts,int) or isinstance(pts,bool) or pts not in rawpts or not isinstance(c.get('transportEpoch'),str) or c['transportEpoch']!=packet.get('sourceEpoch') or not isinstance(c.get('decoderEpoch'),str):continue
  return {'lensEpoch':e['epoch'],'firstFreshFrameAt':e['firstFreshFrameAt'],'firstFreshFrameSha':sha,'reportedMode':reported,'transportEpoch':c['transportEpoch'],'decoderEpoch':c['decoderEpoch'],'sourcePts':pts,'observedAt':f['observedAt'],'readyAt':now*1000}
 return None
def mode_available(ctx,mode):
 x=(ctx or {}).get('modes',{}).get(str(mode));return bool(ctx and ctx.get('cacheUsable') and x and getattr(x,'calibrated',False)) or str(mode)=='3'
def atomic_status(path,doc):
 path.parent.mkdir(exist_ok=True);tmp=path.with_name('lens-status.'+str(os.getpid())+'.tmp')
 try:
  tmp.write_text(json.dumps(doc,separators=(',',':'),allow_nan=False),encoding='utf8');os.replace(tmp,path)
 finally:tmp.unlink(missing_ok=True)
def same_request(req,lease):return req.get('session')==lease.get('session') and req.get('selectedCamera')==lease.get('selectedCamera')
class OpticalLinearLease:
 def __init__(self,state,change,logger=None,clock=time.time):
  self.state=Path(state);self.path=self.state/'optical-sync'/'lens-status.json';self.request_path=self.state/'optical-sync'/'active.json';self.change=change;self.log=logger or (lambda *a,**k:None);self.clock=clock
 def status(self,d,phase,reason,**extra):
  d=dict(d,phase=phase,reason=reason,updatedAt=self.clock()*1000,**extra);atomic_status(self.path,d);return d
 def command(self,d,source,mode,phase,reason):
  # Persist the restore obligation before the existing synchronous camera command.
  d=self.status(d,phase,reason,lastCommandAt=self.clock()*1000,lastCommandMode=str(mode))
  self.log('optical-linear-lease-command',source=source,mode=int(mode),phase=phase)
  self.change(source,str(mode));return True,True
 def tick(self,ctx,runtime_ready=True):
  """(pause ordinary adaptive actuation, camera command attempted).
  If restore is blocked by actual source health/calibration, retain durable obligation
  but allow normal recovery/recalibration; no indefinite global optical pause.
  """
  now=self.clock();req=read(self.request_path);active=req_active(req,now);d=read(self.path)
  leased=d.get('schema')==1 and d.get('phase') not in (None,'closed') and d.get('selectedCamera') in SOURCES
  if leased and (not active or not same_request(req,d)):
   src=d['selectedCamera'];c=ctx.get(src,{})
   prev=d.get('previousMode')
   if prev is None:self.status(d,'closed','No camera lens changed');return active,False
   if actual_mode(c)==prev:
    proof=mode_receipt(self.state,src,c,prev,now)
    if proof:self.status(d,'closed','Previous requested lens restored',**proof);return active,False
    self.status(d,'restoring','Awaiting fresh previous-lens frame');return active,False
   if not runtime_ready or not c.get('healthy') or not mode_available(c,prev) or actual_mode(c) is None or prev!='3' and not all(ctx.get(s,{}).get('healthy') for s in SOURCES):
    self.status(d,'restoring','Previous lens restore deferred until real source/cache recovery');return active,False
   if now-(d.get('lastCommandAt') or 0)/1000<1.5:
    self.status(d,'restoring','Awaiting current switch recovery');return True,False
   return self.command(d,src,prev,'restoring','Restoring exact previous requested lens')
  if not active:return False,False
  src=req['selectedCamera'];c=ctx.get(src,{})
  if not leased:
   d={'schema':1,'session':req['session'],'selectedCamera':src,'targetMode':4,'previousMode':None,'previousEpoch':None}
  if d.get('previousMode') is None:
   m=actual_mode(c)
   if m is None:self.status(d,'preparing','Waiting for previous lens to settle');return True,False
   d=self.status(dict(d,previousMode=m,previousEpoch=c['epoch']['epoch']),'preparing','Previous requested lens recorded')
  if actual_mode(c)==TARGET:
   proof=mode_receipt(self.state,src,c,TARGET,now)
   if proof:self.status(d,'ready','Actual Linear lens and native source PTS verified',**proof)
   else:self.status(d,'preparing','Waiting for fresh actual Linear and native PTS frame')
   return True,False
  if not runtime_ready or not c.get('healthy') or not all(ctx.get(s,{}).get('healthy') for s in SOURCES) or not mode_available(c,TARGET) or actual_mode(c) is None:
   self.status(d,'preparing','Waiting for actual source and calibrated Linear profile');return True,False
  if now-(d.get('lastCommandAt') or 0)/1000<2:
   self.status(d,'preparing','Awaiting actual Linear transition');return True,False
  return self.command(d,src,TARGET,'preparing','Requesting selected camera Linear')
