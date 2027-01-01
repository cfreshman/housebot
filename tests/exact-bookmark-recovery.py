"""Isolated actual receipt replay with temporary SQLite snapshots; no live capture/graph mutation."""
import sqlite3,pathlib,json,tempfile,subprocess,os,contextlib,re
import argparse
parser=argparse.ArgumentParser(description='Optional operator-only retained evidence replay (not part of clean install)')
for arg in ('--active-conversation','--evidence-db','--graph-db','--trace','--config'):parser.add_argument(arg,type=pathlib.Path,required=True)
a=parser.parse_args();ACTIVE=a.active_conversation.resolve();CANON=pathlib.Path(__file__).resolve().parents[1]
p=a.evidence_db.resolve();graph=a.graph_db.resolve();trace=a.trace.resolve();found=None
with tempfile.TemporaryDirectory(prefix='hb-bookmark-proof-') as td:
 root=pathlib.Path(td);(root/'graph').mkdir();(root/'cognition').mkdir();g=root/'graph'/'canonical.sqlite';d=root/'decision.sqlite'
 with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
  for line in trace.open():
   r=json.loads(line)
   if r.get('phase')!='finish' or r.get('tool')!='ask_decision':continue
   for i in r.get('evidence') or []:
    row=db.execute('select receipt from decision_evidence where id=?',(i,)).fetchone()
    if not row:continue
    f=json.loads(row[0])['frame'];names=[v.get('source') for v in (f.get('views') or [f])]+(f.get('sources') or [])+[f.get('audioCoverage',{}).get('source')];names=list(dict.fromkeys(x for x in names if isinstance(x,str) and x))
    if names:found=(i,names);break
   if found:break
  assert found
  with contextlib.closing(sqlite3.connect(d)) as dest:db.backup(dest)
 with contextlib.closing(sqlite3.connect(graph.as_uri()+'?mode=ro',uri=True)) as src,contextlib.closing(sqlite3.connect(g)) as dest:src.backup(dest)
 cfg=json.loads(a.config.read_text()); b=cfg['backends']['jev-reviewed'];safe={k:cfg[k] for k in ['state','python','provider','knowledgeScript','knowledgeV2Script']};safe['knowledgeDb']=str(g);safe['evidenceDb']=str(d);safe['trigraphFirst']=True;safe['backends']={'jev-reviewed':{k:b[k] for k in ['provider','python','knowledgeScript']}};safe['backends']['jev-reviewed'].update(evidenceDb=str(d),knowledgeDb=str(g))
 f=root/'fixture.json';f.write_text(json.dumps({'config':safe,'evidenceId':found[0],'sources':found[1]}))
 before=(ACTIVE/'decision-knowledge-registration.cjs').read_text(); after=(CANON/'modules/intelligence/decision-knowledge-registration.cjs').read_text();
 block=lambda s:s[s.index('  const readGraph='):s.index('  // The installed native Durable binding')]
 assert block(before)==block(after)
 schema=lambda s:s[s.index('  const pageDefinition='):s.index('  const readPageOrGraph=')]
 assert schema(before)==schema(after)
 r=subprocess.run(['node',str(CANON/'tests/exact-bookmark-recovery.cjs'),str(f),str(ACTIVE)],cwd=CANON,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),capture_output=True,text=True);print(r.stdout.strip());print(r.stderr.strip());assert r.returncode==0
 print(json.dumps({'existingCanonicalGraphReadHandlerUnchanged':True,'modelVisibleSchemaUnchanged':True,'temporaryCopiesOnly':True}))
