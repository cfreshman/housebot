"""Private failure receipts for the existing Kiosk-3D archive transport."""
import base64, hashlib, json, os, pathlib, re, subprocess, tempfile
ID=re.compile(r'run-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}')
LINE=re.compile(r'('+ID.pattern+r') ([a-z0-9-]+)')
ASSETS={
 'viewset/guide.png':'Shape guide','viewset/sheet.png':'Painted views',
 'ming.png':'Front image','opposite.png':'Back image',
 'reconstruction/preview.png':'Reconstructed preview','reconstruction/contact_sheet.png':'Reconstructed views',
 'full-turntable.png':'Turntable render',
}
def read_json(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def failures(base):
    history={}
    for line in (base/'generator.log').read_text(errors='replace').splitlines():
        m=LINE.fullmatch(line)
        if m:history.setdefault(m[1],[]).append(m[2])
    for ident,phases in history.items():
        terminal=next((p for p in reversed(phases) if p=='failed' or p.endswith('-rejected') or p=='displayed'),None)
        if terminal is None or terminal=='displayed':continue
        idx=len(phases)-1-phases[::-1].index(terminal)
        # Never infer failure from an unfinished run or a missing manifest.
        if any(p not in ('neutrino-restore-failed',) for p in phases[idx+1:]):continue
        run=base/ident
        if run.is_dir() and not (run/'archive-manifest.json').exists():
            yield run,terminal,phases[idx-1] if idx else 'unknown'
def item(name,label,data):
    return {'name':name,'label':label,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'data':base64.b64encode(data).decode('ascii')}
def pack(run,terminal,stage):
    namefile=run/'name.txt'
    try:name=namefile.read_text().strip()
    except OSError:name='Unnamed run'
    review=read_json(run/'viewset/review.json')
    # Only typed review outcomes/scores, never model hidden reasoning.
    def score(x):return x if type(x) in (int,float) and 0<=x<=1 else None
    sides=('front','right','back','left')
    layout=[]
    for side in sides:
        accepted=side in (review.get('accepted') or [])
        rejected=side in (review.get('rejected') or [])
        s=(review.get('scores') or {}).get(side)
        layout.append({'view':side,'state':'pass' if accepted and not rejected else 'fail' if rejected and not accepted else 'unknown',
         'expected':score(s.get('expected')) if isinstance(s,dict) else None,'sameOrientation':score(s.get('sameOrientation')) if isinstance(s,dict) else None,**({'mirrorExpected':score(s.get('mirrorExpected'))} if isinstance(s,dict) and score(s.get('mirrorExpected')) is not None else {}),'historicalScore':score(s) if review.get('kind')=='historical-jev-decision-summary' else None})
    legacy=[]
    for source in ('primary-review','opposite-review'):
        r=read_json(run/(source+'.json'))
        if r:legacy.append({'stage':source,'errorProbability':score(r.get('probability')),'sameImageProbability':score(r.get('sameImageProbability'))})
    images=[]
    for source,label in ASSETS.items():
        p=run/source
        if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(run.resolve()):
            b=p.read_bytes()
            if b.startswith(b'\x89PNG\r\n\x1a\n'):images.append(item(source,label,b))
    preferred=next((x for path in ('reconstruction/preview.png','full-turntable.png','viewset/sheet.png','ming.png','viewset/guide.png','opposite.png') for x in images if x['name']==path),None)
    if preferred:
        with tempfile.TemporaryDirectory(prefix='kiosk-failure-thumb-') as t:
            dest=pathlib.Path(t)/'thumb.jpg'
            subprocess.run(['/usr/bin/sips','-s','format','jpeg','-s','formatOptions','70','-Z','320',str(run/preferred['name']),'--out',str(dest)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
            images.append(item('thumbnail.jpg','Preview',dest.read_bytes()))
    # Exact historical reconstruction error category, when retained. No raw log or model thoughts are transmitted.
    reason=None
    if terminal.endswith('-rejected'):reason='Image review rejected the required views'
    elif (run/'hunyuan.log').is_file():
        log=(run/'hunyuan.log').read_text(errors='replace')
        if 'Backend rejected output' in log:reason='Backend rejected output'
        elif 'out of memory' in log.lower():reason='Backend ran out of memory'
    quality=read_json(run/'reconstruction/metadata.json').get('quality_verdict')
    if isinstance(quality,dict) and quality.get('verdict')=='degraded' and isinstance(quality.get('reasons'),list):
        reason='; '.join(x for x in quality['reasons'] if isinstance(x,str)) or reason
    return {'version':1,'id':run.name,'status':'failed','terminal':terminal,'stage':stage,'title':name or 'Unnamed run',
       'at':round(run.stat().st_birthtime*1000),'images':images,'reason':reason,
       'review':{'layout':layout,'threshold':score(review.get('threshold')),'model':review.get('model')} if review else None,
       'legacyReview':legacy}
def sync_failures(base,pc,tls,transmit=True):
    spool=base/'failure-spool';spool.mkdir(exist_ok=True,mode=0o700)
    for run,terminal,stage in failures(base):
        receipt=spool/(run.name+'.receipt.json');bundle=spool/(run.name+'.json')
        if receipt.exists() and read_json(receipt).get('ok') is True:continue
        try:
            if not bundle.exists():
                tmp=bundle.with_suffix('.tmp')
                tmp.write_text(json.dumps(pack(run,terminal,stage),separators=(',',':'))+'\n')
                os.replace(tmp,bundle)
            if not transmit:continue
            digest=hashlib.sha256(bundle.read_bytes()).hexdigest()
            args=['/usr/bin/curl','--noproxy','*','--connect-timeout','4','--max-time','90','--fail','--silent','--show-error','--cacert',str(tls/'server.crt'),'--cert',str(tls/'client.crt'),'--key',str(tls/'client.key'),'-H','Content-Type: application/json','-H','X-Archive-Sha256: '+digest,'--data-binary','@'+str(bundle),pc+'/kiosk3d_failure/'+run.name]
            result=json.loads(subprocess.run(args,check=True,capture_output=True).stdout)
            if result.get('ok') is not True or result.get('id')!=run.name or result.get('sha256')!=digest:raise ValueError('Receipt mismatch')
            tmp=receipt.with_suffix('.tmp');tmp.write_text(json.dumps(result)+'\n');os.replace(tmp,receipt)
            print('Archived failure',run.name,flush=True)
        except Exception as exc:print('Failure archive pending',run.name,type(exc).__name__,flush=True)

