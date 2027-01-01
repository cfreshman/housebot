"""Local, replayable zone/portal evidence projection. No identity, raw frames, or inferred unseen location."""
from __future__ import annotations
import argparse, collections, copy, datetime as dt, hashlib, json, math, os, time, uuid
from pathlib import Path
try:from .object_registry import ObjectRegistry,verified_surface_anchor,public_track,stamp as registry_stamp
except ImportError:from object_registry import ObjectRegistry,verified_surface_anchor,public_track,stamp as registry_stamp

def utc(s=None):
    if isinstance(s,(int,float)):return float(s)
    try:return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError,AttributeError):return None
def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()
def valid3(p):return isinstance(p,(list,tuple)) and len(p)==3 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in p)
def xz(p):return (float(p[0]),float(p[2]))
def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def sub(a,b):return (a[0]-b[0],a[1]-b[1])
def distance(a,b):return math.hypot(a[0]-b[0],a[1]-b[1])
def inside(p,poly):
    # Include points on the measured polygon boundary.
    x,y=p;contained=False
    for a,b in zip(poly,poly[1:]+poly[:1]):
        dx,dy=sub(b,a);v=sub(p,a)
        if abs(cross((dx,dy),v))<1e-8 and min(a[0],b[0])-1e-8<=x<=max(a[0],b[0])+1e-8 and min(a[1],b[1])-1e-8<=y<=max(a[1],b[1])+1e-8:return True
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:contained=not contained
    return contained
from functools import lru_cache

@lru_cache(maxsize=1)
def _floor_cells(poly,origin,step,nx,nz):
    # A change in camera validity changes coverage but not the polygon. Cache
    # only immutable grid membership, never a camera, portal, zone or person.
    return tuple((i,j) for j in range(nz) for i in range(nx)
                 if inside((origin[0]+(i+.5)*step,origin[1]+(j+.5)*step),poly))

def intersect(a,b,c,d):
    v=sub(b,a);w=sub(d,c);den=cross(v,w)
    if abs(den)<1e-10:return None
    q=sub(c,a);t=cross(q,w)/den;u=cross(q,v)/den
    if 0<=t<=1 and 0<=u<=1:return t,u
    return None
def quaternion(q):
    if not isinstance(q,(list,tuple)) or len(q)!=4 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in q):return None
    n=math.sqrt(sum(x*x for x in q))
    if n<1e-6:return None
    x,y,z,w=[a/n for a in q]
    return ((1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)),(2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)),(2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)))
def load_json(p):
    try:return json.loads(Path(p).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError,TypeError):return None
def geometry_signature(geometry,cameras,intrinsics,plane):
    basis={'floorPolygon':geometry.get('floorPolygon'),'portals':geometry.get('portals',[]),'walls':[{k:w.get(k) for k in ('id','floorA','floorB','status')} for w in geometry.get('walls',[])],
           'cameras':[{k:c.get(k) for k in ('id','status','position','orientation','registeredPoints')}|{'generation':(c.get('motion') or {}).get('registrationGeneration'),'needsRelocalization':(c.get('motion') or {}).get('needsRelocalization')} for c in cameras],
           'intrinsics':intrinsics,'plane':plane}
    return hashlib.sha256(json.dumps(basis,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:16]

class CoverageGraph:
    """Geometrically connected possible-coverage zones; NOT semantic rooms or visibility guarantees."""
    def __init__(self,geometry,cameras,intrinsics,plane):
        points=[p for p in geometry.get('floorPolygon',[]) if valid3(p)]
        if len(points)<3:raise ValueError('no measured floor polygon')
        self.poly=[xz(p) for p in points]
        self.version=geometry_signature(geometry,cameras,intrinsics,plane)
        self.floor_version=hashlib.sha256(json.dumps(geometry.get('floorPolygon'),separators=(',',':')).encode()).hexdigest()[:16]
        self.geometry=geometry;self.plane=plane or {}
        self.ymean=sum(p[1] for p in points)/len(points)
        self.cameras=[]
        for cam in cameras:
            cid=cam.get('id');reg=intrinsics.get(cid) or {};motion=cam.get('motion') or {}
            mat=quaternion(cam.get('orientation'));pos=cam.get('position')
            if not cid or not valid3(pos) or mat is None or 're-localizing' in str(cam.get('status')) or cam.get('status')=='localizing' or motion.get('needsRelocalization') is True:continue
            if motion.get('registrationGeneration') and (utc(reg.get('registeredAt')) is None or utc(motion.get('registrationGeneration')) is None or abs(utc(reg.get('registeredAt'))-utc(motion.get('registrationGeneration')))>1e-5):continue
            # Refuse to join pose and intrinsic registration from different camera placement.
            if valid3(reg.get('position_display')) and math.dist(pos,reg['position_display'])>.01:continue
            try:
                f=float(reg['f']);cx=float(reg['cx']);cy=float(reg['cy']);k=float(reg.get('k',0));stretch=float(reg.get('stretch',0))
                if f<=0 or cx<=0 or cy<=0 or not all(map(math.isfinite,[f,cx,cy,k,stretch])):continue
            except (ValueError,TypeError,KeyError):continue
            self.cameras.append({'id':cid,'position':pos,'matrix':mat,'f':f,'cx':cx,'cy':cy,'k':k,'stretch':stretch,
               'registrationGeneration':reg.get('registeredAt'),'lensModel':reg.get('lensModel'),'opticalModel':reg.get('opticalModel'),'lensCalibration':reg.get('lensCalibration'),'registeredPoints':cam.get('registeredPoints'),'model':reg.get('model'),'medianReprojectionPx':reg.get('median_reprojection_px')})
        self.cameras.sort(key=lambda x:x['id'])
        lo=(min(p[0] for p in self.poly),min(p[1] for p in self.poly));hi=(max(p[0] for p in self.poly),max(p[1] for p in self.poly))
        span=max(hi[0]-lo[0],hi[1]-lo[1]);self.step=max(span/72,1e-5);self.origin=lo
        self.nx=max(1,math.ceil((hi[0]-lo[0])/self.step));self.nz=max(1,math.ceil((hi[1]-lo[1])/self.step))
        self.cells={}
        keys=_floor_cells(tuple(self.poly),self.origin,self.step,self.nx,self.nz)
        points=[self.center(*ij) for ij in keys]
        masks={}
        for c in self.cameras:
            if c.get('lensModel') is not None or c.get('opticalModel') is not None:
                import numpy as np
                try:from .camera_lens import camera_points_to_uv
                except ImportError:from camera_lens import camera_points_to_uv
                q=np.asarray([(p[0],self.ground(p),p[1]) for p in points]).reshape(-1,3)
                _,valid=camera_points_to_uv((q-np.asarray(c['position']))@np.asarray(c['matrix']),c)
                masks[c['id']]=valid
            else:masks[c['id']]=[self.in_frustum(c,p) for p in points]
        for j,key in enumerate(keys):self.cells[key]=tuple(c['id'] for c in self.cameras if masks[c['id']][j])
        self.zone_by_cell={};self.zones=[];self.adjacency=[]
        self.build_components()
        self.portals=[]
        for record in geometry.get('portals',[]):
            if isinstance(record,dict):self.add_portal(record)
    def center(self,i,j):return (self.origin[0]+(i+.5)*self.step,self.origin[1]+(j+.5)*self.step)
    def ground(self,p):
        n=self.plane.get('normal');d=self.plane.get('offset')
        if valid3(n) and isinstance(d,(int,float)) and abs(n[1])>.1:return (-d-n[0]*p[0]-n[2]*p[1])/n[1]
        return self.ymean
    def in_frustum(self,c,p):
        # Actual calibration approximates fisheye theta+k*theta^3 and horizontal side-warp.
        # Ground hypothesis ONLY; wall/furniture occlusion not established by this model.
        q=(p[0],self.ground(p),p[1]);v=[q[i]-c['position'][i] for i in range(3)]
        a,b,z=(sum(v[i]*c['matrix'][i][j] for i in range(3)) for j in range(3))
        if z<=0:return False
        if c.get('lensModel') is not None or c.get('opticalModel') is not None:
            try:from .camera_lens import pixel_one
            except ImportError:from camera_lens import pixel_one
            return pixel_one((a,b,z),c) is not None
        r=math.hypot(a,b);theta=math.atan2(r,z)
        if theta>=1.52:return False
        rad=theta+c['k']*theta**3;fx=rad*a/max(r,1e-9);fy=rad*b/max(r,1e-9)
        # The calibrated source dimensions are 1920x1080 centered on cx=960,cy=540.
        # Invert the horizontal warp by checking the maximum range, not assuming monotonicity.
        t=c['stretch'];maxu=max(0.,1-t)
        if t>1/3:
            u=math.sqrt(1/(3*t));maxu=max(maxu,u*(1-t*u*u))
        return abs(fx)<=maxu*c['cx']/c['f'] and abs(fy)<=c['cy']/c['f']
    def build_components(self):
        visited=set();counts=collections.Counter()
        for cell,coverage in sorted(self.cells.items(),key=lambda x:(x[0][1],x[0][0])):
            if cell in visited:continue
            stack=[cell];visited.add(cell);component=[]
            while stack:
                v=stack.pop();component.append(v)
                for k in ((v[0]+1,v[1]),(v[0]-1,v[1]),(v[0],v[1]+1),(v[0],v[1]-1)):
                    if k not in visited and self.cells.get(k)==coverage:visited.add(k);stack.append(k)
            key='+'.join(coverage) if coverage else 'no-ground-frustum'
            counts[key]+=1;zid=f'zone:{key}:{counts[key]}'
            rows=collections.defaultdict(list);cent=[0.,0.]
            for i,j in component:
                self.zone_by_cell[(i,j)]=zid;rows[j].append(i);p=self.center(i,j);cent[0]+=p[0];cent[1]+=p[1]
            runs=[]
            for j,items in sorted(rows.items()):
                items=sorted(items);start=prev=items[0]
                for i in items[1:]:
                    if i!=prev+1:runs.append([j,start,prev]);start=i
                    prev=i
                runs.append([j,start,prev])
            label=('Potential '+', '.join(coverage)+' ground coverage') if coverage else 'Outside current modeled ground frusta'
            self.zones.append({'id':zid,'label':label,'kind':'camera-coverage-region','cameraCandidates':list(coverage),
                 'coverageHypothesis':True,'cellCount':len(component),'areaReconstructionUnits2':round(len(component)*self.step**2,4),
                 'centroidXZ':[round(x/len(component),4) for x in cent],'cellRuns':runs})
        edges=collections.Counter()
        for (i,j),z in self.zone_by_cell.items():
            for k in ((i+1,j),(i,j+1)):
                other=self.zone_by_cell.get(k)
                if other and z!=other:edges[tuple(sorted((z,other)))]+=1
        self.adjacency=[{'from':a,'to':b,'kind':'coverage-boundary','sharedCellEdges':n,'physicalPortal':False,
                       'provenance':'adjacent cells within provisional measured floor envelope; not a physical doorway'} for (a,b),n in sorted(edges.items())]
    def cell_at(self,p):
        if not inside(p,self.poly):return None
        i=int((p[0]-self.origin[0])/self.step);j=int((p[1]-self.origin[1])/self.step)
        return (i,j) if (i,j) in self.cells else None
    def zone_at(self,p):
        if not inside(p,self.poly):return None
        i=int((p[0]-self.origin[0])/self.step);j=int((p[1]-self.origin[1])/self.step)
        z=self.zone_by_cell.get((i,j))
        if z:return z
        # Boundary cell missed by center: leave unspecified rather than invent zone.
        return None
    def add_portal(self,record):
        corners=[p for p in record.get('corners',[]) if valid3(p)]
        if len(corners)<4:return
        lowest=sorted(corners,key=lambda p:p[1])[:2];a,b=map(xz,lowest)
        if distance(a,b)<1e-4:return
        pid=str(record.get('id') or '')
        if not pid:return
        midpoint=((a[0]+b[0])/2,(a[1]+b[1])/2);v=sub(b,a);n=(-v[1]/distance(a,b),v[0]/distance(a,b));offset=self.step*1.5
        sides=[self.zone_at((midpoint[0]+sign*n[0]*offset,midpoint[1]+sign*n[1]*offset)) for sign in (-1,1)]
        status=str(record.get('status','provisional'));supported=status in ('supported','measured','verified','observed','verified-observed')
        self.portals.append({'id':pid,'label':record.get('label'),'kind':record.get('kind','opening'),'status':status,'confidence':record.get('confidence'),
          'evidence':record.get('evidence'),'wallId':record.get('wallId'),'corners':corners,'floorSegmentXZ':[list(a),list(b)],'zoneSides':sides,
          'crossingEligible':supported,'passageState':'unknown unless physically observed; geometry alone not proof door open','destinationLabels':record.get('connects') if isinstance(record.get('connects'),list) else None})
    def public(self,include_cells=True):
        zones=self.zones if include_cells else [{k:v for k,v in z.items() if k!='cellRuns'} for z in self.zones]
        return {'version':self.version,'coordinateFrame':self.geometry.get('coordinateFrame','unknown'),'units':self.geometry.get('units','unknown'),
           'geometryStatus':self.geometry.get('status'),'geometryMethod':self.geometry.get('method'),'geometryEvidence':self.geometry.get('source'),
           'partitionMethod':'connected floor-cell components by approximate calibrated ground frustum; not hardcoded room names or proven line-of-sight',
           'coverageLimit':'No furniture/structural occlusion guarantee, nor evidence a person is absent from a region. Geometry is provisional; unmodeled frusta may still be observed.',
           'floorPolygon':self.geometry.get('floorPolygon'),'grid':{'originXZ':list(self.origin),'stepReconstructionUnits':self.step,'width':self.nx,'depth':self.nz},
           'cameraEvidence':[{k:v for k,v in c.items() if k not in ('matrix','f','cx','cy','k','stretch')} for c in self.cameras],
           'zones':zones,'adjacency':self.adjacency,'portals':self.portals,
           'portalNote':'Crossings require supported geometry plus consecutive observed points on opposite sides. Unknown destinations remain unknown; coverage edges are not doorways.'}
class PersonTracker:
    def __init__(self):
        self.run_id=str(uuid.uuid4());self.people={};self.events=collections.deque(maxlen=128);self.epoch=0;self.last_counter=None;self.aliases={};self.heatmaps={};self.routes={}
    def emit(self,kind,s,at,**kw):
        self.events.append({'kind':kind,'trackerRunId':self.run_id,'trackId':s['id'],'observedAt':iso(at),**kw})
    def accumulate(self,graph,previous,current,dtobs,previous_zone,current_zone):
        if not 0<dtobs<=1.:return
        a,b=graph.cell_at(xz(previous)),graph.cell_at(xz(current))
        if a is None or b is None:return
        heat=self.heatmaps.setdefault(graph.floor_version,{'floorVersion':graph.floor_version,'originXZ':list(graph.origin),'stepReconstructionUnits':graph.step,'cells':{},'observedPersonSeconds':0.,'observedIntervals':0})
        # Credit only two actually observed endpoint cells; not a line through unseen intermediate cells.
        for cell,weight in ((a,.5),(b,.5)):
            key=f'{cell[0]},{cell[1]}';heat['cells'][key]=heat['cells'].get(key,0.)+dtobs*weight
        heat['observedPersonSeconds']+=dtobs;heat['observedIntervals']+=1
    def route(self,graph,kind,a,b,at,portal=None):
        if a==b and kind!='portal-crossed':return
        key=json.dumps([graph.version,kind,a,b,portal],separators=(',',':'))
        entry=self.routes.setdefault(key,{'graphVersion':graph.version,'kind':kind,'fromZoneId':a,'toZoneId':b,'portalId':portal,'observedCount':0,'lastObservedAt':None})
        entry['observedCount']+=1;entry['lastObservedAt']=iso(at)
    def public_heatmaps(self):
        out=[]
        for h in self.heatmaps.values():
            out.append({**{k:v for k,v in h.items() if k!='cells'},'observedPersonSeconds':round(h['observedPersonSeconds'],3),
                         'cells':[{'cell':[int(x) for x in key.split(',')],'observedPersonSeconds':round(value,3)} for key,value in sorted(h['cells'].items())]})
        return out
    def public_routes(self):
        values=list(self.routes.values());totals=collections.Counter()
        for r in values:totals[(r['graphVersion'],r['kind'],r['fromZoneId'])]+=r['observedCount']
        return [{**r,'observedTransitionShare':round(r['observedCount']/totals[(r['graphVersion'],r['kind'],r['fromZoneId'])],4),
                 'confidence':'empirical observed transitions; sample count shown, not a predicted destination'} for r in values]
    def update(self,scene,graph,now=None):
        now=now if now is not None else time.time()
        counter=scene.get('nextTrackId')
        if isinstance(counter,int) and isinstance(self.last_counter,int) and counter<self.last_counter:
            # No evidence establishes continuity across a tracker reset.
            self.epoch+=1;self.aliases.clear()
            for s in self.people.values():
                if s.get('state')!='unknown':s['state']='unknown';s['currentPosition']=None;s['currentZoneId']=None;self.emit('tracker-reset',s,now,reason='upstream anonymous counter reset');s.pop('absenceSince',None);s.pop('lossEmitted',None);s.pop('lossReportedAt',None)
        if isinstance(counter,int):self.last_counter=counter
        seen=set()
        for row in scene.get('trackedPositions') or []:
            if not isinstance(row,dict) or row.get('confirmed') is not True or not valid3(row.get('position')) or not row.get('trackId'):continue
            observed=utc(row.get('observedAt'));missed=row.get('missedSeconds')
            if observed is None or now-observed>1.0 or observed>now+0.5 or not isinstance(missed,(int,float)) or missed>0:continue
            upstream=str(row['trackId']);identity=self.aliases.get(upstream,f'e{self.epoch}:{upstream}');age=row.get('trackAgeSeconds')
            s=self.people.get(identity)
            if s and isinstance(age,(int,float)) and isinstance(s.get('trackAgeSeconds'),(int,float)) and age+0.5<s['trackAgeSeconds']:
                # A recycled source-local ID is not evidence of same person.
                identity=f'e{self.epoch}:{upstream}:reused:{int(observed*1000)}';s=None
            self.aliases[upstream]=identity
            seen.add(identity)
            p=row['position'];zone=graph.zone_at(xz(p))
            evidence={'sources':row.get('sources') or [row.get('source')],'sourceObservationIds':(row.get('rigPose') or {}).get('sourceObservationIds') or ([row['observationId']] if row.get('observationId') is not None else []),
               'quality':row.get('quality'),'registrationGenerations':(row.get('rigPose') or {}).get('registrationGenerations'),'matchedJoints':row.get('matchedJoints'),'alternateSpace':(row.get('rigPose') or {}).get('space')}
            if s is None:
                s={'id':identity,'trackerRunId':self.run_id,'upstreamTrackId':upstream,'state':'observed_inside_zone' if zone else 'observed_outside_mapped_envelope','history':collections.deque(maxlen=20)}
                s['stableZone']=zone;s['candidateZone']=None;s['candidateZoneAt']=None
                self.people[identity]=s;self.emit('track-observed',s,observed,zoneId=zone,graphVersion=graph.version,position=p,evidence=evidence)
            old=s.get('lastConfirmedEpoch')
            if old is not None and observed<=old:continue
            # Immediate current position is withdrawn on the first miss; durable loss
            # is a separate episode, recorded only after sustained missing evidence.
            if s.pop('lossEmitted',False):
                self.emit('track-reacquired',s,observed,zoneId=zone,graphVersion=graph.version,position=p,evidence=evidence,previousLossAt=s.pop('lossReportedAt',None),lastConfirmedAt=s.get('lastConfirmedAt'))
            s.pop('absenceSince',None)
            prev=s.get('lastKnownPosition');prevzone=s.get('lastKnownZoneId');prevgraph=s.get('lastKnownGraphVersion')
            same_graph=prevgraph==graph.version;dtobs=observed-old if old is not None else None
            state='observed_inside_zone' if zone else 'observed_outside_mapped_envelope'
            hist=s['history']
            if not same_graph or dtobs is not None and dtobs>1.0:hist.clear();s['stableZone']=zone;s['candidateZone']=None;s['candidateZoneAt']=None
            if prev and same_graph and 0<dtobs<=1.0:
                self.accumulate(graph,prev,p,dtobs,prevzone,zone)
                if zone==s.get('stableZone'):
                    s['candidateZone']=None;s['candidateZoneAt']=None
                elif s.get('candidateZone')!=zone:
                    s['candidateZone']=zone;s['candidateZoneAt']=observed
                elif s.get('candidateZoneAt') is not None and observed-s['candidateZoneAt']>=.20:
                    from_zone=s.get('stableZone');s['stableZone']=zone;s['candidateZone']=None;s['candidateZoneAt']=None
                    self.emit('coverage-region-changed',s,observed,fromZoneId=from_zone,toZoneId=zone,graphVersion=graph.version,evidence=evidence)
                    self.route(graph,'coverage-region-change',from_zone,zone,observed)
                # Both observations must cross the *finite* supported doorway plane.
                for portal in graph.portals:
                    if not portal['crossingEligible']:continue
                    a,b=map(tuple,portal['floorSegmentXZ']);pa,pb=xz(prev),xz(p)
                    v=sub(b,a);side1=cross(v,sub(pa,a));side2=cross(v,sub(pb,a))
                    if side1*side2>=0 or intersect(pa,pb,a,b) is None:continue
                    hit=intersect(pa,pb,a,b);fraction=hit[0];point=[prev[i]+fraction*(p[i]-prev[i]) for i in range(3)]
                    event={'portalId':portal['id'],'portalLabel':portal.get('label'),'fromZoneId':prevzone,'toZoneId':zone,'graphVersion':graph.version,
                           'crossingPosition':point,'portalStatus':portal['status'],'evidence':evidence,'previousObservationId':s.get('lastEvidence',{}).get('sourceObservationIds')}
                    self.emit('portal-crossed',s,observed,**event);self.route(graph,'portal-crossed',prevzone,zone,observed,portal['id']);s['lastPortalCrossing']={'observedAt':iso(observed),**event}
                    state='crossed_portal'
                    if prevzone is not None and not inside(xz(p),graph.poly):
                        s['lastExitIntoUnobservedZone']={'observedAt':iso(observed),**event,'destination':'unmapped beyond measured envelope; not a claim of named room or subsequent position'}
                        self.emit('exit-into-unmapped-area',s,observed,**event);state='last_exit_into_unobserved_zone'
            if state!='last_exit_into_unobserved_zone' and inside(xz(p),graph.poly):s['exitEvidenceCurrent']=False
            elif state=='last_exit_into_unobserved_zone':s['exitEvidenceCurrent']=True
            hist.append((observed,xz(p))); 
            while hist and observed-hist[0][0]>1.5:hist.popleft()
            moving=len(hist)>=3 and observed-hist[0][0]>=.35 and distance(hist[0][1],hist[-1][1])>=graph.step*2
            if moving and state in ('observed_inside_zone','observed_outside_mapped_envelope'):state='moving'
            s.update({'state':state,'motion':'moving' if moving else 'not-established','currentPosition':p,'currentZoneId':zone,'lastKnownPosition':p,'lastKnownZoneId':zone,'lastKnownGraphVersion':graph.version,'lastConfirmedEpoch':observed,'lastConfirmedAt':iso(observed),'lastEvidence':evidence,'trackAgeSeconds':age})
        for ident,s in list(self.people.items()):
            if ident in seen:continue
            if s.get('currentPosition') is not None:
                s['currentPosition']=None;s['currentZoneId']=None;s['motion']='unknown'
                s['state']='last_exit_into_unobserved_zone' if s.get('exitEvidenceCurrent') is True else 'unknown'
                s['history'].clear();s['absenceSince']=now
            if s.get('absenceSince') is not None and not s.get('lossEmitted') and now-s['absenceSince']>=2.0:
                self.emit('track-observation-lost',s,now,lastConfirmedAt=s.get('lastConfirmedAt'),lastKnownZoneId=s.get('lastKnownZoneId'),evidence=s.get('lastEvidence'),absenceStartedAt=iso(s['absenceSince']),reason='no fresh confirmed observation for at least 2 seconds; current location unknown')
                s['lossEmitted']=True;s['lossReportedAt']=iso(now)
            if now-(s.get('lastConfirmedEpoch') or now)>1800:del self.people[ident]
        return [{k:v for k,v in s.items() if k not in ('history','lastConfirmedEpoch','stableZone','candidateZone','candidateZoneAt','exitEvidenceCurrent','absenceSince','lossEmitted','lossReportedAt')}|{'isCurrentlyObserved':s.get('currentPosition') is not None} for s in self.people.values()]

def belief_projection(row,graph,anchor=None):
    """Conditional Gaussian zone mass from actual upstream covariance, not calibrated likelihood."""
    if not isinstance(row,dict) or row.get('state') not in ('observed','predicted') or not valid3(row.get('position')):return None
    cov=row.get('covarianceXZ')
    if not isinstance(cov,list) or len(cov)!=2 or any(not isinstance(x,list) or len(x)!=2 for x in cov):return None
    try:
        a,b,c,d=map(float,[cov[0][0],cov[0][1],cov[1][0],cov[1][1]]);det=a*d-b*c
        if not all(math.isfinite(v) for v in (a,b,c,d)) or a<=0 or d<=0 or det<=1e-12 or abs(b-c)>1e-6:return None
    except (ValueError,TypeError):return None
    mean=xz(row['position']);anchor=xz(anchor) if valid3(anchor) else mean
    walls=[]
    for w in graph.geometry.get('walls',[]):
        if w.get('status')!='supported' or not valid3(w.get('floorA')) or not valid3(w.get('floorB')):continue
        walls.append((w.get('id'),xz(w['floorA']),xz(w['floorB'])))
    def reachable(p):
        for wid,w0,w1 in walls:
            hit=intersect(anchor,p,w0,w1)
            if hit is None or hit[0]<=1e-6 or hit[0]>=1-1e-6:continue
            # An observed supported portal can allow crossing its supporting wall, not a guessed gap.
            allowed=False
            for door in graph.portals:
                if door['crossingEligible'] and door.get('wallId')==wid and intersect(anchor,p,*map(tuple,door['floorSegmentXZ'])) is not None:
                    allowed=True;break
            if not allowed:return False
        return True
    mass=collections.Counter();total=0.;cells=[]
    for cell,z in graph.zone_by_cell.items():
        q=graph.center(*cell);dx,dz=sub(q,mean);m=(d*dx*dx-(b+c)*dx*dz+a*dz*dz)/det
        if m>18 or not reachable(q):continue
        weight=math.exp(-.5*m);mass[z]+=weight;total+=weight;cells.append((cell,weight))
    return {'state':row['state'],'position':row['position'],'covarianceXZ':cov,'velocityXZ':row.get('velocityXZ'),'observedAt':row.get('observedAt'),'predictedAt':row.get('predictedAt'),
           'evidenceAgeMs':row.get('evidenceAgeMs'),'predictionHorizonMs':row.get('predictionHorizonMs'),'existenceScore':row.get('existenceScore'),
           'existenceNote':'Upstream heuristic survival prior, not calibrated probability','sourceObservationIds':row.get('sourceObservationIds'),'method':row.get('method'),'wallConstrained':row.get('wallConstrained'),
           'zoneMassConditionalOnMappedReachableFloor':[{'zoneId':z,'mass':round(w/total,5)} for z,w in sorted(mass.items(),key=lambda q:-q[1])] if total>0 else [],
           'cellMassConditionalOnMappedReachableFloor':[{'cell':list(cell),'mass':round(w/total,7)} for cell,w in cells] if total>0 else [],
           'distributionNote':'Gaussian cell weighting from upstream covariance restricted to mapped cells and no straight supported-wall crossing without verified portal. Conditional on mapped reachable floor; unknown/unmapped mass not estimated, not calibrated probability.'}

def camera_objects(root,cameras,now,frames=None):
    rows=[]
    for cam in cameras:
        cid=cam.get('id')
        if not isinstance(cid,str) or not cid or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in cid):continue
        d=frames.get(cid) if frames is not None else load_json(root/'segmentation'/f'{cid}.json')
        if not isinstance(d,dict) or d.get('source')!=cid:continue
        stamp=utc(d.get('frameTimestamp'));fresh=stamp is not None and -.5<=now-stamp<=2.0
        items=[]
        for obj in d.get('instances') or []:
            if not isinstance(obj,dict) or not isinstance(obj.get('label'),str):continue
            items.append({'sourceInstanceId':obj.get('instanceTrackId') or obj.get('id'),'identityScope':'source-local-temporal-track' if obj.get('instanceTrackId') else 'single frame only',
               'label':obj['label'],'confidence':obj.get('confidence'),'bboxNormalized':obj.get('bboxNormalized'),'maskPixels':obj.get('maskPixels'),
               'contoursAvailable':bool(obj.get('contoursNormalized')),'state':('observed-2d' if obj.get('provenance','model-observed')=='model-observed' else 'propagated-2d' if obj.get('provenance')=='video-propagated' else 'unknown-2d') if fresh else 'stale-2d','observedDetectionAt':obj.get('observedDetectionAt'),'provenance':obj.get('provenance'),'propagation':obj.get('propagation'),
               'spatialPosition':None,'spatialNote':'No calibrated multi-view or depth correspondence established for this live detection.'})
        rows.append({'source':cid,'frameTimestamp':d.get('frameTimestamp'),'frameVersion':d.get('frameVersion'),'fresh':fresh,'model':d.get('model'),
           'modelSha256':d.get('modelSha256'),'trackingSession':d.get('trackingSession'),'registrationGeneration':d.get('registrationGeneration'),'cameraStable':d.get('cameraStable'),'objects':items})
    return rows

def map_objects(geometry,graph):
    result=[]
    for i,o in enumerate(geometry.get('objects') or []):
        if not isinstance(o,dict):continue
        outline=[p for p in o.get('outline',[]) if valid3(p)]
        center=[sum(p[j] for p in outline)/len(outline) for j in range(3)] if outline else None
        surface=verified_surface_anchor(o,geometry);position=center if center is not None else surface['position'] if surface else None
        result.append({'id':o.get('id') or f'map-object-{i}','label':o.get('label'),'status':o.get('status'),'method':o.get('method'),
           'positionFromMeasuredOutlineCentroid':center,'positionFromMeasuredSurfaceAnchor':surface['position'] if surface else None,'surfaceAnchorEvidence':surface,'coverageZoneId':graph.zone_at(xz(position)) if position else None,
           'outline':outline,'planeEvidence':o.get('planeEvidence'),'reprojection':o.get('reprojection'),
           'note':'Mapped structural object candidate; not automatically linked to camera labels or assumed to move.'})
    return result
def durable_checkpoint(value):
    # The old schema may carry derived ages. Keep every timestamp/evidence field,
    # but omit the read-time age from the durable comparison and future writes.
    payload=copy.deepcopy({k:v for k,v in value.items() if k!='asOf'})
    for q in ((payload.get('objectRegistry') or {}).get('tracks') or {}).values():
        if isinstance(q,dict):q.pop('lastModelAgeSeconds',None)
    return payload
class WorldModel:
    def __init__(self,root,geometry_path=None,history_path=None):
        self.root=Path(root);self.geometry_path=Path(geometry_path) if geometry_path else self.root/'calibration/architectural-wireframe.json';self.history_path=Path(history_path) if history_path else None;self.graph=None;self.tracker=PersonTracker()
        previous=load_json(self.history_path) if self.history_path else None
        self._checkpoint_committed=durable_checkpoint(previous) if isinstance(previous,dict) and previous.get('schema')==1 else None
        self.object_registry=ObjectRegistry((previous or {}).get('objectRegistry'))
        self.inventory_receipt_signature=None
        self._static_json={};self._graphs=collections.OrderedDict()
        self._registry_cache=None;self._registry_sig=None;self._registry_inputs=None
        if isinstance(previous,dict) and previous.get('schema')==1:
            self.tracker.heatmaps=previous.get('heatmaps') or {};self.tracker.routes=previous.get('routes') or {};self.tracker.events.extend(previous.get('recentEvents') or [])
    def static_json(self,path):
        try:
            st=Path(path).stat();sig=(st.st_mtime_ns,st.st_size)
        except OSError:return None,None
        cached=self._static_json.get(path)
        if cached and cached[0]==sig:return cached[1],sig
        value=load_json(path)
        if value is not None:self._static_json[path]=(sig,value)
        return value,sig
    def checkpoint(self):
        if self.history_path and self._registry_inputs and getattr(self.object_registry,'_cold_projection',None) is not None:
            # Expiry and other durable state transitions still refresh at the
            # existing checkpoint interval; time-derived ages are read projections.
            geometry,graph,frames=self._registry_inputs
            self._registry_cache=self.object_registry.update(geometry,graph,frames,time.time(),publish_tracks=False)
        if self.history_path:
            payload={'schema':1,'heatmaps':self.tracker.heatmaps,'routes':self.tracker.routes,'recentEvents':list(self.tracker.events),'objectRegistry':self.object_registry.checkpoint()}
            if self._checkpoint_committed==payload:return False
            # Update the comparison only after the old atomic checkpoint has
            # succeeded. A denied replacement retries on the next normal tick.
            if atomic(self.history_path,{'asOf':iso(time.time()),**payload}):
                self._checkpoint_committed=copy.deepcopy(payload);return True
        return False
    def snapshot(self,scene=None,now=None,*,_defer_tracks=False):
        now=time.time() if now is None else now
        scene=scene if scene is not None else load_json(self.root/'station-room.json')
        geometry,geometry_file_sig=self.static_json(self.geometry_path)
        if not geometry:raise ValueError('calibrated structural geometry unavailable')
        scene=scene or {};cameras=scene.get('cameras') or []
        intrinsics={c['id']:self.static_json(self.root/'calibration'/f"{c['id']}-registration.json")[0] or {} for c in cameras if c.get('id')}
        plane=((scene.get('room') or {}).get('floor') or {}).get('plane') or {}
        # Replay fixtures may have stripped floor plane. Read static measured plane separately.
        if not plane:
            raw=load_json(self.root/'station-room.json') or {};plane=((raw.get('room') or {}).get('floor') or {}).get('plane') or {}
        version=geometry_signature(geometry,cameras,intrinsics,plane)
        graphkey=(geometry_file_sig,version)
        if graphkey not in self._graphs:
            self._graphs[graphkey]=CoverageGraph(geometry,cameras,intrinsics,plane)
            if len(self._graphs)>6:self._graphs.popitem(last=False)
        self._graphs.move_to_end(graphkey);self.graph=self._graphs[graphkey]
        latest=utc(scene.get('updatedAt'));fresh=latest is not None and -.5<=now-latest<=1.5
        people=self.tracker.update(scene if fresh else {'trackedPositions':[]},self.graph,now)
        by_upstream={p['upstreamTrackId']:p for p in people if p.get('upstreamTrackId')}
        if fresh:
            for row in scene.get('motionBeliefs') or []:
                if not isinstance(row,dict):continue
                p=by_upstream.get(str(row.get('trackId')))
                if p is None:continue
                pred=utc(row.get('predictedAt'))
                if row.get('state')=='predicted' and (pred is None or now-pred>1.5 or pred>now+.5 or p.get('isCurrentlyObserved')):continue
                b=belief_projection(row,self.graph,p.get('lastKnownPosition'))
                if b:p['localizationBelief']=b
        for p in people:p['localizationState']='observed' if p.get('isCurrentlyObserved') else 'predicted' if p.get('localizationBelief',{}).get('state')=='predicted' else 'unknown'
        frames={c['id']:self.static_json(self.root/'segmentation'/f"{c['id']}.json")[0] or {} for c in cameras if isinstance(c.get('id'),str) and c['id'].replace('-','').replace('_','').isalnum()}
        stale=all((utc(f.get('frameTimestamp')) is None or not -.5<=now-utc(f['frameTimestamp'])<=2.) for f in frames.values())
        registry_sig=(graphkey,tuple((k,f.get('frameVersion'),f.get('frameTimestamp'),self.static_json(self.root/'segmentation'/f'{k}.json')[1]) for k,f in sorted(frames.items())))
        can_reuse=bool(_defer_tracks and self.history_path and stale and self._registry_sig==registry_sig and self._registry_cache is not None and getattr(self.object_registry,'_cold_projection',None) is not None)
        if can_reuse:object_registry=dict(self._registry_cache)
        else:
            object_registry=self.object_registry.update(geometry,self.graph,frames,now,publish_tracks=False)
            self._registry_cache=dict(object_registry);self._registry_sig=registry_sig
            self.object_registry._cold_projection=None
        self.object_registry._snapshot_stale=bool(_defer_tracks and self.history_path and stale)
        self._registry_inputs=(geometry,self.graph,frames)
        # One writer: enrichment receipts produced atomically by independent local scanner.
        # Malformed or temporarily unavailable receipt must not invalidate world perception.
        inventory_path=self.root/'inventory-enrichment-receipt.json'
        try:
            st=inventory_path.stat();signature=(st.st_mtime_ns,st.st_size)
            if signature!=self.inventory_receipt_signature:
                receipt=load_json(inventory_path)
                if receipt is not None:
                    self.object_registry.enrich_inventory(receipt);self.inventory_receipt_signature=signature
        except (OSError,ValueError,TypeError,KeyError):pass
        object_registry['inventoryRetention']=self.object_registry.prune_unverified_inventory(now)
        object_registry['semanticCandidates']=list(self.object_registry.semanticCandidates.values())
        object_registry['structuralCandidates']=list(self.object_registry.structuralCandidates.values())
        object_registry['inventoryEnrichment']=self.object_registry.inventoryStatus
        if not (_defer_tracks and self.history_path):
            object_registry['tracks']=self.object_registry.public_tracks(now)
        return {'schema':1,'trackerRunId':self.tracker.run_id,'asOf':iso(now),'sourceObservedAt':scene.get('updatedAt'),'worldEvidenceFresh':fresh,'graph':self.graph.public(),'people':people,'recentEvents':list(self.tracker.events),'heatmaps':self.tracker.public_heatmaps(),'routes':self.tracker.public_routes(),'objectRegistry':object_registry,'objects':{'cameraObservations':camera_objects(self.root,cameras,now,frames),'mappedCandidates':map_objects(geometry,self.graph)},
           'heatmapNote':'Time-weighted intervals between adjacent fresh confirmed actual observations, split across endpoint cells only; no predicted or interpolated occupancy.','routeNote':'Counts and shares of repeated observed transitions; not intention or an estimate of unseen routes.','note':'Anonymous observed state only. Unobserved location is unknown; no personal identity or assumed destination. Camera-coverage zones are hypotheses, not semantic room boundaries.'}
def recent_projection(tracks,history_path,now):
    # Keep the exact historical counts but copy only publicly visible rows.
    selected=[];by_source=collections.Counter()
    for q in tracks:
        by_source[q.get('source')]+=1
        last=q.get('lastSeenAt')
        if q.get('state') in ('observed-2d','propagated-2d') or ((registry_stamp(last) if type(last)is str else utc(last)) or 0)>=now-120:
            selected.append(public_track(q,now))
    return dict(tracks=selected,knownTrackCount=len(tracks),knownTrackCountBySource=dict(by_source),
                trackStorage={'mode':'current-and-recent-with-cold-checkpoint','recentSeconds':120,
                              'coldHistoryFilename':Path(history_path).name,'countsIncludeHistorical':True})

def hot_projection(value,history_path,now=None,*,registry=None):
    # Keep live data and recent object receipts hot. The same writer's full
    # checkpoint retains every historical track and inventory record.
    if not history_path or not isinstance(value.get('objectRegistry'),dict):return value
    now=time.time() if now is None else now
    reg=value['objectRegistry']
    tracks=registry.tracks.values() if registry is not None and reg.get('tracks')is None else reg.get('tracks') or []
    projection=getattr(registry,'_cold_projection',None) if registry is not None and getattr(registry,'_snapshot_stale',False) else None
    if projection is None:
        projection=recent_projection(tracks,history_path,now)
        if registry is not None and getattr(registry,'_snapshot_stale',False) and not projection['tracks']:registry._cold_projection=projection
    result=dict(value);result['objectRegistry']=dict(reg,**projection)
    return result
def atomic(path,value):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,separators=(',',':')),encoding='utf-8')
    for i in range(4):
        try:os.replace(tmp,path);return True
        except OSError:time.sleep(.02*(i+1))
    return False
def main():
    p=argparse.ArgumentParser();p.add_argument('--state-root',default='state');p.add_argument('--geometry');p.add_argument('--output');p.add_argument('--history');p.add_argument('--watch',action='store_true');p.add_argument('--interval',type=float,default=.25);args=p.parse_args()
    root=Path(args.state_root);model=WorldModel(root,args.geometry,args.history);out=Path(args.output) if args.output else root/'zone-world-state.json';last_checkpoint=0.
    while True:
        try:v=model.snapshot(_defer_tracks=args.watch)
        except (OSError,ValueError) as e:
            if not args.watch:raise
            v={'schema':1,'trackerRunId':model.tracker.run_id,'asOf':iso(time.time()),'worldEvidenceFresh':False,'graph':model.graph.public() if model.graph else None,'people':[],'note':'Current zone evidence unavailable; no current positions asserted.'}
        if args.watch:
            if time.monotonic()-last_checkpoint>=5.:model.checkpoint();last_checkpoint=time.monotonic()
            atomic(out,hot_projection(v,model.history_path,registry=model.object_registry))
            time.sleep(max(.1,args.interval))
        else:print(json.dumps(v));break
if __name__=='__main__':main()

