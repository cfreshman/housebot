"""Later checks for earlier local changes, computed only from buffered RGB evidence."""
from collections import deque,defaultdict
import hashlib,json
import numpy as np
from visual_stream import Stream,delta,VERSION
def key(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def iou(a,b):
    l,t,r,u=a;x,y,r1,b1=b
    intersect=max(0,min(r,r1)-max(l,x))*max(0,min(u,b1)-max(t,y))
    return intersect/max(1,(r-l)*(u-t)+(r1-x)*(b1-y)-intersect)

class VisualEvents:
    def __init__(self):
        self.stream=Stream()
        self.pending=deque()
        self.recent=[]
        self.counts=defaultdict(int)
        self.lastStamp=None
    def push(self,m,raw):
        x=self.stream.accept(m,raw,audit=True)
        if not x:return []
        now=x['at'];self.counts['samples']+=1
        if x['reset']:
            self.pending.clear();self.recent.clear();self.counts['reset']+=1
        self.lastStamp=now
        out=[]
        self.recent=[t for t in self.recent if now-t[0]<=5]
        while self.pending and now-self.pending[0]['at']>=3:
            prev=self.pending.popleft()
            if now-prev['at']>4.5:continue
            for group in prev['candidates']:
                if group['kind']not in ('continued','returned','recent'):continue
                self.counts['compared']+=1
                support=group['support']
                before=delta(group['first'],x['grid'])[0][support]
                latest=delta(group['latest'],x['grid'])[0][support]
                frac=float(np.mean(latest<before))
                if frac<=.5:
                    self.counts['unconfirmed']+=1;continue
                box=group['bounds']
                if any(group['kind']==typ and iou(box,other)>=.3 for _,typ,other in self.recent):
                    self.counts['sameRegion']+=1;continue
                # Preserve the observations that produced the three windows and the later check.
                proof=[*prev['sourceFrames'],dict(observedAt=m['observedAt'],parentSha256=m['sha256'],registrationGeneration=m.get('registrationGeneration'))]
                stats=dict(status=group['kind'],meanDifference=group['meanDifference'],supportCells=group['cells'],
                    fractionOfView=group['fraction'],verifiedAreaFraction=round(frac,4),
                    colorDistanceToEarlier=round(float(np.mean(before)),3),colorDistanceToRecent=round(float(np.mean(latest)),3))
                event=dict(version=VERSION,source=m['source'],startAt=proof[0]['observedAt'],changeCandidateAt=prev['observedAt'],
                    laterCheckedAt=m['observedAt'],parentSize=prev['parentSize'],gridSize=prev['gridSize'],bounds=box,
                    measured=stats,samples=proof,samplesByPeriod=prev['samplesByPeriod'],
                    opticalEpoch=dict(lens=prev['epoch'][3],transport=prev['epoch'][4],decoder=prev['epoch'][5]),
                    registrationGeneration=x.get('registrationGeneration'),score=round(group['score']*frac,2))
                self.recent.append((now,group['kind'],box))
                self.counts['reported']+=1
                event['id']=key(event)
                out.append(event)
        if x['measured']:
            x['candidates']=[z for z in x['candidates'] if z['kind'] in ('returned','recent','continued')]
            if x['candidates']:self.pending.append(x)
        return out
