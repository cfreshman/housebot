"""Whole-room incremental registered SfM candidate; never edits existing map authority.
Discovery is driven by saved capture + exact ready/session/selection evidence.
A new capture is added to the incumbent database through one shared bundle
adjustment, not by moving isolated bits of geometry. Candidate publication still
requires independent equal-view comparison and an authority compare-and-swap.
"""
import argparse,hashlib,json,os,pathlib,sqlite3,subprocess,time,uuid
from pathlib import Path

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def read(p):return json.loads(p.read_bytes())
def put(p,x):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2,allow_nan=False));os.replace(tmp,p)
def ro(p):return sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)
def names(p):
 with ro(p) as db:return dict(db.execute('select image_id,name from images'))
def model_files(p):
 return {k:sha(p/k) for k in ('cameras.bin','images.bin','points3D.bin','frames.bin','rigs.bin')}
def ready(root):
 for session in sorted(root.glob('*/session.json')):
  try:
   folder=session.parent;assert str(uuid.UUID(folder.name))==folder.name
   if folder.is_symlink() or (folder/'diagnostic-only.json').exists():continue
   m=read(session);r=folder/'reconstruction';receipt=read(r/'ready.json');selection=read(r/'selection.json')
   if m.get('id')!=folder.name or m.get('format')!='housebot.room-capture.v1' or m.get('phase')!='saved' or receipt.get('sessionHash')!=sha(session):continue
   if not selection['summary']['complete'] or selection['summary']['sourceBytes']!=m['bytes']:continue
   frames={Path(v['path']).name:v for v in selection['keyframes']}
   if len(frames)!=len(selection['keyframes']) or len(frames)<2:continue
   # Prefer the already built per-session vocabulary DB, else the ordinary SfM
   # database with actual geometrically verified pairs. New names are scoped by
   # immutable capture ID by changing ONLY a private clone of that database.
   db=next((p for p in (r/'sfm-vocab/database.db',r/'sfm/database.db') if p.is_file()),None)
   if db is None:continue
   nm=names(db)
   if not nm or not set(nm.values()).issubset(frames):continue
   with ro(db) as c:
    count=c.execute('select count(*) from descriptors where rows>0').fetchone()[0]
   if count!=len(nm):continue
   yield dict(folder=folder,sessionId=folder.name,sessionHash=receipt['sessionHash'],selectionHash=sha(r/'selection.json'),db=db,names=nm,frames=frames)
  except (OSError,ValueError,KeyError,AssertionError,sqlite3.Error):continue

def existing_manual(sessions):
 # The old manual candidate is recognized only if it contains the complete
 # eligible saved session's indexed views, an actual sparse model and cross-session
 # evidence. It is not treated as accepted map authority.
 if len(sessions)!=1:return None
 q=sessions[0];p=q['folder']/'reconstruction/joint-old-new'
 if not (p/'joint.db').exists() or not (p/'sparse/images.bin').exists() or not (p/'cross-evidence.json').exists():return None
 n=set(names(p/'joint.db').values())
 if not set(q['names'].values()).issubset(n) or read(p/'cross-evidence.json').get('verifiedCrossSessionPairs',0)<=0:return None
 # For old implementation, scan-specific names were unprefixed. Verify exact
 # linked file identity or source bytes, not just matching filenames.
 for name in q['names'].values():
  x=q['folder']/'reconstruction'/q['frames'][name]['path'];y=p/'images'/name
  if not x.is_file() or not y.is_file() or not (os.path.samefile(x,y) or sha(y)==q['frames'][name]['imageSha']):return None
 return p

def make_plan(root,base_model,transform):
 sparse=base_model/'sparse/0';base_db=base_model/'database.db'
 if not base_db.is_file() or not transform.is_file():raise ValueError('Existing map authority unavailable')
 fingerprints=model_files(sparse);base_names=names(base_db);sessions=list(ready(root))
 included=set(n.split('/',1)[0] for n in base_names.values() if '/' in n)
 sessions=[q for q in sessions if q['sessionId'] not in included]
 session_inputs=[dict(sessionId=q['sessionId'],sessionHash=q['sessionHash'],selectionHash=q['selectionHash'],indexedViews=len(q['names'])) for q in sessions]
 identity=dict(baseModelSha256=fingerprints,mapFrameSha256=sha(transform),sessions=session_inputs)
 key=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 manual=existing_manual(sessions)
 target=sessions[-1]['folder']/'reconstruction'/('joint-auto-'+key[:20]) if sessions else None
 if not sessions:phase='no-new-ready-captures'
 elif manual is not None:phase='existing-joint-candidate-awaiting-comparison'
 elif target.exists():phase='candidate-already-staged'
 else:phase='ready-to-build'
 report={'phase':phase,'candidateId':key,'inputs':identity,'baseRegisteredImageDatabaseRows':len(base_names),'candidatePath':str(manual or target) if (manual or target) is not None else None,'mapModified':False,'automaticPromotion':'requires independent same-view comparison and current authority CAS'}
 return report,sessions,base_names,sparse,base_db,target

def stage(exe,target,label,args):
 put(target/'progress.json',{'phase':label,'time':time.time(),'mapModified':False})
 with (target/(label+'.log')).open('w',encoding='utf8') as log:
  rc=subprocess.Popen([str(exe),*map(str,args)],cwd=exe.parent,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0)).wait()
 if rc:raise RuntimeError(f'{label}: exit {rc}')

def build(root,base_model,transform,exe,vocab,threads=2):
 report,sessions,base_names,sparse,base_db,target=make_plan(root,base_model,transform)
 if report['phase']!='ready-to-build':return report
 target.mkdir(exist_ok=False);put(target/'plan.json',report);images=target/'images';images.mkdir()
 try:
  # Base registration IDs remain unchanged; all capture evidence is namespaced.
  for n in base_names.values():
   src=(base_model.parent/'frames'/n).resolve();dst=images/n
   assert src.is_file() and src.is_relative_to((base_model.parent/'frames').resolve())
   dst.parent.mkdir(exist_ok=True,parents=True);os.link(src,dst)
  # Snapshot the incumbent database through SQLite including committed WAL rows.
  prior=target/'base.db'
  with ro(base_db) as a,sqlite3.connect(prior) as b:a.backup(b)
  for index,q in enumerate(sessions):
   candidate=target/f'capture-{index}.db'
   with ro(q['db']) as a,sqlite3.connect(candidate) as b:a.backup(b)
   srcroot=(q['folder']/'reconstruction').resolve()
   with sqlite3.connect(candidate) as db:
    for i,name in q['names'].items():
     record=q['frames'][name];src=(srcroot/record['path']).resolve();assert src.is_relative_to(srcroot/'frames') and sha(src)==record['imageSha']
     n=f"{q['sessionId']}/{name}";dst=images/n;dst.parent.mkdir(exist_ok=True,parents=True);os.link(src,dst)
     db.execute('UPDATE images SET name=? WHERE image_id=?',(n,i))
   merged=target/f'merged-{index}.db'
   stage(exe,target,f'merge-{index}',['database_merger','--database_path1',prior,'--database_path2',candidate,'--merged_database_path',merged])
   prior=merged
  merged_names=names(prior)
  assert all(merged_names.get(i)==n for i,n in base_names.items())
  assert len(merged_names)==len(base_names)+sum(len(q['names']) for q in sessions)
  new_names=[n for i,n in merged_names.items() if i not in base_names]
  (target/'new-frames.txt').write_text('\n'.join(new_names)+'\n')
  stage(exe,target,'cross-session-retrieval',['vocab_tree_matcher','--database_path',prior,'--VocabTreeMatching.vocab_tree_path',vocab,'--VocabTreeMatching.match_list_path',target/'new-frames.txt','--VocabTreeMatching.num_images','45','--VocabTreeMatching.num_threads',threads,'--FeatureMatching.use_gpu','1','--FeatureMatching.max_num_matches','4096','--FeatureMatching.guided_matching','1','--FeatureMatching.num_threads',threads])
  with ro(prior) as c:rows=c.execute('select pair_id,rows from two_view_geometries where rows>0').fetchall()
  cross=sum((pair//2147483647 in base_names)!=(pair%2147483647 in base_names) for pair,_ in rows)
  put(target/'cross-evidence.json',{'verifiedCrossSessionPairs':cross,'allVerifiedPairs':len(rows)})
  if not cross:raise ValueError('No geometrically verified prior/new image pairs')
  out=target/'sparse';out.mkdir()
  stage(exe,target,'joint-mapping',['mapper','--database_path',prior,'--image_path',images,'--input_path',sparse,'--output_path',out,'--Mapper.num_threads',threads,'--Mapper.multiple_models','0','--Mapper.ba_refine_focal_length','1','--Mapper.ba_refine_extra_params','1','--Mapper.ba_use_gpu','0','--Mapper.fix_existing_frames','0'])
  models=[p for p in [out,*out.iterdir()] if p.is_dir() and (p/'images.bin').is_file()]
  if not models:raise ValueError('No shared registered model')
  if model_files(sparse)!=report['inputs']['baseModelSha256'] or sha(transform)!=report['inputs']['mapFrameSha256']:raise ValueError('Incumbent authority changed during candidate build')
  from joint_alignment import evaluate
  results=[]
  for candidate_model in models:
   alignment=evaluate(sparse,candidate_model)
   put(candidate_model/'joint-to-original-sim3.json',alignment)
   results.append({'model':str(candidate_model.relative_to(target)),'alignmentStatus':alignment['status'],'common':alignment.get('all',{}).get('n',alignment.get('common',0))})
  put(target/'progress.json',{'phase':'candidate-complete-awaiting-independent-comparison','modelPaths':[str(p.relative_to(target)) for p in models],'alignments':results,'mapModified':False})
 except Exception as e:
  put(target/'progress.json',{'phase':'incomplete','error':str(e),'mapModified':False})
  raise
 return {**report,'phase':'candidate-complete-awaiting-independent-comparison'}

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--model',type=Path,required=True);p.add_argument('--transform',type=Path,required=True);p.add_argument('--colmap',type=Path);p.add_argument('--vocab',type=Path);p.add_argument('--threads',type=int,default=2);p.add_argument('--build',action='store_true');a=p.parse_args()
 if a.build:
  if not a.colmap or not a.vocab:raise SystemExit('Build requires existing COLMAP executable and vocabulary')
  result=build(a.root.resolve(),a.model.resolve(),a.transform.resolve(),a.colmap.resolve(),a.vocab.resolve(),a.threads)
 else:result=make_plan(a.root.resolve(),a.model.resolve(),a.transform.resolve())[0]
 print(json.dumps(result,indent=2))
if __name__=='__main__':main()
