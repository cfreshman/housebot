"""Durable local ready-scan consumer: automatically adds telemetry and starts one
independent candidate at a time. Existing capture and visual indexer remain independent."""
import json,os,subprocess,sys,time,uuid
from pathlib import Path
import psutil
from inertial_scan import align,compare
from phone_chirps import run as phone
P=Path(__file__).resolve().parent;H=P.parents[1]
sys.path.insert(0,str(H/'src/housebot/runtime'))
from perception_scheduler import exclusive_resource
def read(path):return json.loads(path.read_bytes())
def put(path,val):
    t=path.with_suffix('.tmp');t.write_text(json.dumps(val,indent=2,allow_nan=False));t.replace(path)
def ready(root):
    for session in sorted(root.glob('*/session.json')):
        try:
            folder=session.parent; assert str(uuid.UUID(folder.name))==folder.name
            if folder.is_symlink() or (folder/'diagnostic-only.json').exists():continue
            if read(session)['phase']=='saved' and (folder/'reconstruction'/'ready.json').exists():yield folder
        except (OSError,ValueError,AssertionError):continue
def running_candidates():
    # Inspect process names and exact candidate module path; do not query or print
    # any unrelated command line details.
    scripts={str(P/name).lower().replace(chr(92),'/') for name in ('sfm_candidate.py','joint_incremental.py','joint_reconstruct.py','dense_candidate.py','newest_mvs_candidate.py','current_mapping_pipeline.py','scan_semantic_evidence.py','retry-newest-mvs-native.ps1')}
    scripts.update(str(H/name).lower().replace(chr(92),'/') for name in ('research/vx-native/fuse-strict-newest-after-calibrated.ps1','research/vx-native/native_voxblox_candidate.py','research/octo-native/octomap-box-stage/occupancy_candidate.py','research/octo-native/query_historical_sparse.py','research/octo-native/resume-strict-current-occupancy.ps1'))
    for p in psutil.process_iter(['name','cmdline']):
        try:
            if any(str(arg).lower().replace('\\','/')in scripts for arg in (p.info['cmdline'] or [])):return True
        except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    return False
def annotate(folder):
    r=folder/'reconstruction'
    inp=r/'inertial-index.json'
    if not inp.exists() or read(inp).get('validation',{}).get('status')=='awaiting-visual-poses':
        imu=align(folder);imu['validation']=compare(folder,imu);put(inp,imu)
    if not (r/'phone-chirp-check.json').exists():
        result=phone(folder)
        if not (r/'phone-chirp-check.json').exists():put(r/'phone-chirp-check.json',result)
def watch(root,joint=None):
    state=root/'sfm-watch.json'
    with exclusive_resource(root/'sfm-watch.lock') as held:
        if not held:return
        tick=0;joint_tick=0;archive_tick=0;joint_phase=None;dense_phase=None;archive_phase=None
        while True:
            try:
                active=running_candidates()
                if not active and time.monotonic()-archive_tick>60:
                    archive_tick=time.monotonic()
                    # Same existing mapping lease and worker; one weekly changed
                    # accepted-map snapshot, not one archive per scan.
                    from weekly_map_archive import archive_current
                    archive_root=H/'state/calibration/current-room-map'
                    try:
                        with exclusive_resource(H/'state/runtime-leases/current-scan-mapping.lock') as archive_held:
                            if archive_held:
                                archive_phase=archive_current(archive_root/'current.json',archive_root/'weekly')['phase']
                    except (OSError,ValueError,KeyError) as archive_error:
                        archive_phase='archive-error:'+type(archive_error).__name__
                if time.monotonic()-tick>15:
                    put(state,{'pid':os.getpid(),'phase':'candidate-running' if active else 'listening','jointPhase':joint_phase,'densePhase':dense_phase,'archivePhase':archive_phase,'updated':time.time()});tick=time.monotonic()
                for folder in ready(root):
                    annotate(folder)
                    target=folder/'reconstruction'/'sfm'
                    if active or (target/'database.db').exists() or (target/'status.json').exists():continue
                    target.mkdir(exist_ok=True)
                    with (target/'worker.out').open('a') as out,(target/'worker.err').open('a') as err:
                        proc=subprocess.Popen([sys.executable,'-B','-u',str(P/'sfm_candidate.py'),str(folder),'--threads','2'],cwd=P,stdout=out,stderr=err,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
                    put(state,{'pid':os.getpid(),'phase':'candidate-running','session':folder.name,'workerPid':proc.pid,'updated':time.time()})
                    active=True
                # Reuse this existing single-worker loop: no competing joint BA
                # while any independent/manual candidate is running, and never
                # regenerate an already staged identical whole-room candidate.
                if not active and joint and time.monotonic()-joint_tick>60:
                    joint_tick=time.monotonic()
                    from joint_incremental import make_plan
                    model,transform,exe,vocab=joint
                    plan=make_plan(root,model,transform)[0];joint_phase=plan['phase']
                    if joint_phase=='ready-to-build':
                        with (P/'joint-auto.out').open('a') as out,(P/'joint-auto.err').open('a') as err:
                            proc=subprocess.Popen([sys.executable,'-B','-u',str(P/'joint_incremental.py'),'--build','--root',str(root),'--model',str(model),'--transform',str(transform),'--colmap',str(exe),'--vocab',str(vocab)],cwd=P,stdout=out,stderr=err,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
                        joint_phase='candidate-running'
                        put(state,{'pid':os.getpid(),'phase':'candidate-running','jointPhase':joint_phase,'candidateId':plan['candidateId'],'workerPid':proc.pid,'updated':time.time()})
                    elif plan.get('candidatePath') and plan['phase'] in ('existing-joint-candidate-awaiting-comparison','candidate-already-staged'):
                        from dense_candidate import plan as dense_plan
                        candidate=Path(plan['candidatePath'])
                        jobs=list(dense_plan(candidate,exe,transform))
                        if jobs:
                            from current_mapping_pipeline import plan_current,valid_products
                            current_job=plan_current(candidate,jobs[0],root)
                            if current_job:
                                dense_phase=read(current_job/'status.json')['phase']
                                # Independent candidate plan on already calibrated input;
                                # actual provider dispatch requires existing measured admission.
                                if dense_phase=='calibrated-depth-ready':
                                    from scan_semantic_evidence import prepare_semantic_job
                                    try:prepare_semantic_job(current_job,H/'state')
                                    except (OSError,ValueError,KeyError,AssertionError):pass
                                products=valid_products(current_job)
                                if products:
                                    dense_phase=products['phase']
                                    if (H/'state/room-captures/native-semantic-resource-profile.json').is_file() and dense_phase=='candidate-products-ready':
                                        from scan_semantic_evidence import prepare_semantic_job,next_qualified_view
                                        sys.path.insert(0,str(H/'research/question-loop-stage')) if str(H/'research/question-loop-stage') not in sys.path else None
                                        import segment_inference_libre as semantic_provider
                                        report=prepare_semantic_job(current_job,H/'state')
                                        if report.get('configuredPrivatePinnedRoute') and next_qualified_view(current_job,semantic_provider) is not None:
                                            with (P/'semantic-auto.out').open('a') as out,(P/'semantic-auto.err').open('a') as err:
                                                proc=subprocess.Popen([sys.executable,'-B','-u',str(P/'scan_semantic_evidence.py'),'--job',str(current_job),'--state',str(H/'state')],cwd=P,stdout=out,stderr=err,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
                                elif dense_phase=='calibrated-depth-ready' or (dense_phase.startswith('queued') and (H/'state/room-captures/native-dense-resource-profile.json').is_file()):
                                    with (P/'current-map-auto.out').open('a') as out,(P/'current-map-auto.err').open('a') as err:
                                        proc=subprocess.Popen([sys.executable,'-B','-u',str(P/'current_mapping_pipeline.py'),'--candidate',str(candidate),'--source-job',str(jobs[0]),'--root',str(root),'--colmap',str(exe),'--transform',str(transform),'--run'],cwd=P,stdout=out,stderr=err,creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)|getattr(subprocess,'CREATE_NO_WINDOW',0))
                                    dense_phase='native-current-worker-started'
                                put(state,{'pid':os.getpid(),'phase':'listening','jointPhase':joint_phase,'densePhase':dense_phase,'denseJobId':current_job.name,'updated':time.time()})
                            else:
                                dense_phase='no-registered-current-scan-candidate'
                                put(state,{'pid':os.getpid(),'phase':'listening','jointPhase':joint_phase,'densePhase':dense_phase,'updated':time.time()})
            except Exception as e:
                put(state,{'pid':os.getpid(),'phase':'waiting','error':type(e).__name__,'updated':time.time()})
            time.sleep(10)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('root',type=Path)
    p.add_argument('--model',type=Path);p.add_argument('--transform',type=Path);p.add_argument('--colmap',type=Path);p.add_argument('--vocab',type=Path);a=p.parse_args()
    joint=(a.model,a.transform,a.colmap,a.vocab)
    if any(joint) and not all(joint):p.error('Joint candidate worker requires model, transform, COLMAP and vocabulary together')
    watch(a.root.resolve(),tuple(q.resolve() for q in joint) if all(joint) else None)
