"""Numeric per-source incident classification; no media or unobserved outage claims."""
from datetime import datetime,timezone
import math

def iso(t):return datetime.fromtimestamp(t,timezone.utc).isoformat()
class Incidents:
 def __init__(self):self.active=None;self.last=None;self.maintenance=None
 def update(self,now,age_ms,planned_reason=None,epoch=None):
  events=[]
  if planned_reason!=self.maintenance:
   if planned_reason:events.append(('maintenance-start',{'classification':'planned','reason':planned_reason,'epoch':epoch,'at':iso(now)}))
   elif self.maintenance:events.append(('maintenance-end',{'classification':'planned','reason':self.maintenance,'at':iso(now)}))
   self.maintenance=planned_reason
  if not isinstance(age_ms,(int,float)) or not math.isfinite(age_ms) or age_ms<0:return events
  if age_ms>=2500 and self.active is None:
   start=now-age_ms/1000;self.active={'classification':'planned' if planned_reason else 'unexpected','reason':planned_reason or 'source-frame-stale','startedAt':iso(start),'detectedAt':iso(now),'startTs':start,'epoch':epoch};events.append(('incident-start',{k:v for k,v in self.active.items() if k!='startTs'}))
  elif age_ms<2500 and self.active:
   end=max(self.active['startTs'],now-age_ms/1000);self.last={**{k:v for k,v in self.active.items() if k!='startTs'},'restoredAt':iso(end),'durationMs':round((end-self.active['startTs'])*1000,1),'verifiedAt':iso(now)};events.append(('incident-end',self.last));self.active=None
  return events
 def summary(self,now):
  a=None if self.active is None else {**{k:v for k,v in self.active.items() if k!='startTs'},'durationMs':round((now-self.active['startTs'])*1000,1)}
  return {'active':a,'last':self.last,'maintenance':self.maintenance}
if __name__=='__main__':
 x=Incidents();assert x.update(100,100)==[];e=x.update(105,4000);assert e[0][1]['classification']=='unexpected';x.update(106,5000,'user-power-cycle');e=dict(x.update(112,100))['incident-end'];assert e['classification']=='unexpected' and e['durationMs']==10900.;x.update(115,100,None);x.update(116,100,'lens-transition','epochA');e=x.update(120,3500,'lens-transition','epochA');assert e[0][1]['classification']=='planned';e=x.update(124,120,'lens-transition','epochA');assert e[0][1]['classification']=='planned';print('incident classification, natural failure before planned intervention, exact last-frame duration PASS')

