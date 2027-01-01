"""Explicit group renderer -> physical reference coverage receipt mapping.
Status read only, never affects routing or enables microphone listening.
"""
import json,time
from pathlib import Path
class GroupCoverage:
 def __init__(self,path,source_map):self.path=Path(path);self.source_map=source_map;self.next=0.;self.active=None
 def update(self,info):
  now=time.monotonic()
  if now>=self.next:
   self.next=now+1
   try:
    s=json.loads(self.path.read_text(encoding='utf-8-sig'));age=time.time()*1000-s.get('at',0)
    self.active=sorted({x for g in s.get('groups',[])for x in g.get('active_render_members',[])}) if 0<=age<=5000 else None
   except (OSError,ValueError,TypeError):self.active=None
  info['activePhysicalGroupRenderers']=self.active
  if self.active is None:
   info['groupReferenceCoverage']='unknown';info['referenceCoverage']='partial';return info
  missing=[];sources=info.get('sources',{})
  for device in self.active:
   ids=self.source_map.get(device,[])
   if not ids or any((sources.get(a,{}).get('mode')not in ('aligned','silent-reference') and not (sources.get(a,{}).get('mode')=='idle-render' and sources.get(a,{}).get('renderIdleVerified') is True))for a in ids):missing.append(device)
  info['missingPhysicalGroupRenderers']=missing;info['groupReferenceCoverage']='partial' if missing else 'complete'
  if missing:
   info['referenceCoverage']='partial';info['unavailableSources']=sorted(set(info.get('unavailableSources',[]))|{'render:'+d for d in missing})
  return info
if __name__=='__main__':
 x=GroupCoverage('unused',{'a':['ref-a']});x.next=time.monotonic()+60;x.active=['a','b'];d=x.update({'sources':{'ref-a':{'mode':'aligned'}},'referenceCoverage':'complete'});assert d['referenceCoverage']=='partial' and d['missingPhysicalGroupRenderers']==['b'];x.active=[];d=x.update({'sources':{},'referenceCoverage':'complete'});assert d['referenceCoverage']=='complete';print('coverage fixture passed')
