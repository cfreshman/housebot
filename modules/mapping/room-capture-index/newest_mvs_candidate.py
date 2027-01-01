"""Create a native latest-capture-only COLMAP job in existing candidate lifecycle.

No new estimator, store, or map promotion. Shared calibration preserves the
joint map frame, but native stereo references and source views are exclusively
from the latest saved capture. Non-current views are excluded, not negative
evidence. The legacy dense runner's holdoutImageIds field is its image-deleter
exclusion list; the real evaluation holdouts remain separately explicit.
"""
import argparse,hashlib,json,subprocess,sys,time
from pathlib import Path
from dense_candidate import P,H,canonical,run
from joint_incremental import sha,read,put
def plan(target,source_job,session):
 target=target.resolve();source=read(source_job/'job.json')
 longs=set((target/'new-frames.txt').read_text().splitlines())
 shorts=set((target/'short-frames.txt').read_text().splitlines())
 latest=longs-shorts
 partition=read(source_job/'calibrated-depth/plane-sweep-newest-long-only-receipt.json')
 latest_ids={int(x['image_id']) for x in partition['viewrows']}
 assert partition['partitionEvidence']['captureSession']==session.name
 assert sha(target/'new-frames.txt')==partition['partitionEvidence']['newFrameListSha256']
 assert sha(target/'short-frames.txt')==partition['partitionEvidence']['shortFrameListSha256']
 fixed=set(source['identity']['holdoutImageIds'])
 evidence=[]
 for q in source['imageEvidence']:
  q=dict(q)
  assigned='train' if q['name'] in latest and q['id'] not in fixed else 'heldout' if q['id'] in fixed else 'excluded-other-epoch'
  q['role']=assigned;evidence.append(q)
 assert {q['id'] for q in evidence if q['role']=='train'}==latest_ids
 assert len(latest_ids)==90 and not (latest_ids&fixed)
 exclusion=sorted(q['id'] for q in evidence if q['role']!='train')
 session_meta=read(session/'session.json');assert session_meta['phase']=='saved'
 identity=dict(source['identity']);identity.update({
   'holdoutImageIds':exclusion, # actual existing image-deleter interface
   'fixedEvaluationHoldoutImageIds':sorted(fixed),
   'excludedOtherEpochImageIds':sorted(q['id'] for q in evidence if q['role']=='excluded-other-epoch'),
   'captureScope':'latest-saved-scan-only; partial coverage; unknown not free',
   'captureSession':session.name,'captureSessionReceiptSha256':sha(session/'session.json'),
   'captureCreatedUnixMs':session_meta['created'],'captureFinishedUnixMs':session_meta['finished'],
   'sourceJointJobId':source['jobId'],'partitionReceiptSha256':sha(source_job/'calibrated-depth/plane-sweep-newest-long-only-receipt.json')})
 key=hashlib.sha256(canonical({'identity':identity,'imageEvidence':[{k:v for k,v in q.items() if k!='mtimeNs'} for q in evidence]})).hexdigest()
 job=target/'native-dense-candidates'/key;job.mkdir(exist_ok=True)
 spec={'jobId':key,'identity':identity,'candidateModel':source['candidateModel'],'alignment':source['alignment'],'imageEvidence':evidence,'mapModified':False,'authority':'candidate-only','captureTime':None,'units':source['units']}
 if (job/'job.json').exists():assert read(job/'job.json')==spec
 else:put(job/'job.json',spec)
 if not (job/'status.json').exists():put(job/'status.json',{'phase':'queued-awaiting-native-resource-profile','updated':time.time(),'mapModified':False})
 return job
def main():
 a=argparse.ArgumentParser();a.add_argument('--candidate',type=Path,required=True);a.add_argument('--source-job',type=Path,required=True);a.add_argument('--session',type=Path,required=True);a.add_argument('--colmap',type=Path,required=True);a.add_argument('--transform',type=Path,required=True);a.add_argument('--run',action='store_true');v=a.parse_args()
 job=plan(v.candidate,v.source_job,v.session);spec=read(job/'job.json');identity=spec['identity'];status=read(job/'status.json');phase=status['phase']
 if v.run and phase!='calibrated-depth-ready':
  phase=run(job,v.colmap,v.transform)
  if phase=='complete':
   status=read(job/'status.json');native=job/'native-depth-receipt.json';out=job/'calibrated-depth'
   if not native.exists():put(native,status)
   if not (out/'plane-sweep-receipt.json').is_file():
    with (job/'native-depth-export.log').open('w') as log:
     r=subprocess.run([sys.executable,'-B',str(P/'export_native_dense_depth.py'),'--workspace',str(H/status['workspacePath']),'--source-model',str(v.candidate/spec['candidateModel']),'--job',str(job/'job.json'),'--depth-records',str(native),'--out',str(out)],stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
    phase='calibrated-depth-ready' if r.returncode==0 else 'native-depth-ready-export-incomplete'
   else:phase='calibrated-depth-ready'
   status['phase']=phase;status['updated']=time.time()
   if phase=='calibrated-depth-ready':
    receipt=read(out/'plane-sweep-receipt.json');assert receipt['reference_views']==90
    status['calibratedDepthReceipt']={'path':str((out/'plane-sweep-receipt.json').relative_to(job)),'sha256':sha(out/'plane-sweep-receipt.json')}
   put(job/'status.json',status)
 print(json.dumps({'job':str(job),'phase':phase,'trainingViews':sum(q['role']=='train' for q in spec['imageEvidence']),'fixedHoldouts':len(identity['fixedEvaluationHoldoutImageIds']),'excludedOtherEpochViews':len(identity['excludedOtherEpochImageIds']),'captureSession':identity['captureSession'],'mapModified':False}))
if __name__=='__main__':main()

