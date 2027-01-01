"""Joint occupancy-aware optical framing. Pure policy; no hardware writes.
Expected count is authoritative upstream persistent entry/exit ledger; absence never changes it.
"""
from dataclasses import dataclass,field
from itertools import product
from math import isfinite
@dataclass(frozen=True)
class Mode:
    id:str; rank:int; calibrated:bool=True
@dataclass(frozen=True)
class Body:
    id:str
    # Each camera's broad field eligibility: True observed/projected inside broad view,
    # False measured outside, None uncertain. Exact per-mode predicted envelope supplied
    # from calibrated full-body geometry plus >= control-latency motion horizon.
    broad_eligibility:dict[str,bool|None]
    envelopes:dict[str,dict[str,tuple[float,float,float,float]]]
    fresh:bool=True
    fitDecisions:dict=field(default_factory=dict)
@dataclass
class Source:
    id:str; broad:str; current:str; modes:dict[str,Mode]; healthy:bool=True
    can_tighten:bool=True; portalCoverage:dict[str,set[str]]=field(default_factory=dict)
@dataclass(frozen=True)
class Occupancy:
    expected:int|None; observed:int; fresh:bool; certain:bool

def fits(box,margin=.08):
 return box is not None and len(box)==4 and all(isfinite(x) for x in box) and margin<=box[0]<box[2]<=1-margin and margin<=box[1]<box[3]<=1-margin

def select(sources:list[Source],people:list[Body],count:Occupancy,*,world_fresh:bool,unresolved_entry=False):
 broad={s.id:s.broad for s in sources if s.healthy}
 # Missing/uncertain count or an expected person not presently observed means search mode.
 # Zero expected and actual people => widest for event/sensor discovery. No absence decrement.
 unique={p.id for p in people if p.fresh}
 if (not count.fresh or not count.certain or count.expected is None or not world_fresh or unresolved_entry
     or count.expected==0 or count.observed!=count.expected or len(unique)!=count.expected
     or any(not p.fresh for p in people)):
  return broad,'wide-search-occupancy-mismatch-or-uncertainty'
 sources=[s for s in sources if s.healthy]
 options=[]
 for s in sources:
  relevant=[p for p in people if p.broad_eligibility.get(s.id) is not False]
  # Unknown source visibility never allows a narrow crop. If nobody ought to be visible
  # from this source, keep its broad view as useful discovery, not a fixed role.
  if not relevant or any(p.broad_eligibility.get(s.id) is None for p in relevant):options.append([(s.broad,set(p.id for p in relevant if p.broad_eligibility.get(s.id) is True))]);continue
  choices=[]
  for m in s.modes.values():
   if not m.calibrated:continue
   if not s.can_tighten and m.rank>s.modes[s.current].rank:continue
   if m.id==s.broad:choices.append((m.id,set(p.id for p in relevant)));continue
   if all(p.fitDecisions.get(s.id,{}).get(m.id, fits(p.envelopes.get(s.id,{}).get(m.id))) for p in relevant):choices.append((m.id,set(p.id for p in relevant)))
  options.append(choices or [(s.broad,set(p.id for p in relevant))])
 best=None
 for combination in product(*options):
  covered=set().union(*(x[1] for x in combination))
  if not unique<=covered:continue
  # Tightest joint solution. Portal coverage is only a tie-breaker, never a permanent-wide
  # requirement; observed external entry/exit updates count and triggers broad reacquisition.
  rank=sum(s.modes[m].rank for s,(m,_) in zip(sources,combination));ports=set().union(*(s.portalCoverage.get(m,set()) for s,(m,_) in zip(sources,combination)));changes=sum(s.current!=m for s,(m,_) in zip(sources,combination));score=(rank,len(ports),-changes)
  if best is None or score>best[0]:best=(score,{s.id:m for s,(m,_) in zip(sources,combination)})
 return (best[1],'tightest-all-expected-bodies-fit') if best else (broad,'wide-search-insufficient-joint-coverage')

if __name__=='__main__':
 good=(.2,.2,.8,.8);edge=(.01,.2,.8,.8); modes={m:Mode(m,r) for r,m in enumerate(('broad','mid','tight'))};S=[Source('A','broad','broad',modes),Source('B','broad','broad',modes)];p=Body('resident',{'A':True,'B':True},{s.id:{'mid':good,'tight':good} for s in S});both=Occupancy(1,1,True,True)
 assert select(S,[p],both,world_fresh=True)[0]=={'A':'tight','B':'tight'}
 # Owner hidden overnight: expected remains 1, observed0; no decrease, broad search.
 assert select(S,[],Occupancy(1,0,True,True),world_fresh=True)[0]=={'A':'broad','B':'broad'}
 # Partner observed entering: expected increases to2 even if both now hidden.
 assert select(S,[],Occupancy(2,0,True,True),world_fresh=True)[0]=={'A':'broad','B':'broad'}
 # Second person visible and outside one tight mode, both source full-body fit required.
 q=Body('guest',{'A':True,'B':True},{'A':{'mid':good,'tight':edge},'B':{'mid':good,'tight':good}})
 assert select(S,[p,q],Occupancy(2,2,True,True),world_fresh=True)[0]=={'A':'mid','B':'tight'}
 # If actual count is uncertain, fresh empty cannot imply empty room; stay broad.
 assert select(S,[],Occupancy(None,0,True,False),world_fresh=True)[0]=={'A':'broad','B':'broad'}
 # No mandatory permanent wide role even if both tight omit the mapped entrance.
 S[0].portalCoverage={'broad':{'door'}};assert select(S,[p],both,world_fresh=True)[0]=={'A':'tight','B':'tight'}
 # An observed outside entrant while already tight immediately broadens to reacquire.
 assert select(S,[p],Occupancy(2,1,True,True),world_fresh=True)[0]=={'A':'broad','B':'broad'}
 # Zero observed expected only after actual exit upstream; broad discovery.
 assert select(S,[],Occupancy(0,0,True,True),world_fresh=True)[0]=={'A':'broad','B':'broad'}
 print('7 joint occupancy/second-entrant/hidden-person/absence-independent/edge-fit tests PASS')


