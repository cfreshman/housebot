"""Restore bounded exact native source frames from already retained public? no: private local transport."""
import pathlib,json,subprocess,hashlib,re,cv2,numpy as np,shutil
root=pathlib.Path(__file__).resolve().parent
manifest=json.loads((root/'actual-pair'/'manifest.json').read_text())
paths={'living':pathlib.Path('E:/HousebotHistory/sensor-v1/transport/living/camera-0029976310-bfecd378b5c54365b617f4f003ed28ee.ts'),'kitchen':pathlib.Path('E:/HousebotHistory/sensor-v1/transport/kitchen/camera-0029976310-3bc589cb9cef4f52b3a1b24e1bf8b5e7.ts')}
cv2.setNumThreads(1)
out=root/'native-exact-pair';out.mkdir(exist_ok=False)
rec=[]
for f in manifest['frames']:
 s=f['source'];p=paths[s]; ts=f['captureClock']['sourcePts'];meta=json.loads(p.with_suffix('.json').read_text())
 assert meta['complete'] and not meta['collectorQueueDrops'] and (meta['transportEpoch']==f['captureClock']['transportEpoch'] or meta['archiveCaptureMode']=='subscriber')
 ff=shutil.which('ffmpeg'); assert ff
 # Native unscaled decode; exact MPEG-TS PTS filter; single thread / no console.
 arg=[ff,'-hide_banner','-nostdin','-threads','1','-copyts','-i',str(p),'-map','0:v:0','-an','-sn','-dn','-filter_threads','1','-vf',f'select=eq(pts\\,{ts}),showinfo','-frames:v','1','-threads','1','-c:v','png','-f','image2pipe','pipe:1']
 proc=subprocess.run(arg,capture_output=True,timeout=140,creationflags=subprocess.CREATE_NO_WINDOW)
 log=proc.stderr.decode(errors='ignore');seen=[int(x)for x in re.findall(r'pts:\s*(-?\d+)',log)]
 if proc.returncode or ts not in seen or not proc.stdout:
  print(json.dumps({'source':s,'exit':proc.returncode,'selectedPts':seen,'expectedPts':ts,'outputBytes':len(proc.stdout)}),flush=True); raise RuntimeError('Exact PTS extraction unavailable')
 native=cv2.imdecode(np.frombuffer(proc.stdout,np.uint8),cv2.IMREAD_COLOR);small=cv2.imread(str(root/'actual-pair'/f'{s}.jpg'));assert native.shape[:2]==(f['sourceFrameHeight'],f['sourceFrameWidth'])
 ds=cv2.resize(native,(small.shape[1],small.shape[0]),interpolation=cv2.INTER_AREA);diff=ds.astype(float)-small.astype(float);mae=float(np.abs(diff).mean());psnr=float(10*np.log10(255**2/max((diff**2).mean(),1e-9)))
 # Corroborates matching frame geometry after archived resize/JPEG; exact PTS also required.
 print(json.dumps({'source':s,'nativeWidth':native.shape[1],'nativeHeight':native.shape[0],'sourcePts':ts,'matchedPts':seen,'downsampleMAE':mae,'downsamplePSNR':psnr}),flush=True)
 assert psnr>26 and mae<8, 'Frame content not consistent with sampled receipt'
 blob=proc.stdout;(out/f'{s}.png').write_bytes(blob)
 rec.append({'source':s,'pts':ts,'nativeSha256':hashlib.sha256(blob).hexdigest(),'archivedJpegSha256':f['sha256'],'transportEpoch':meta['transportEpoch'],'captureMode':meta['archiveCaptureMode'],'downsampleMAE':mae,'downsamplePSNR':psnr,'width':int(native.shape[1]),'height':int(native.shape[0])})
(out/'receipt.json').write_text(json.dumps({'samples':rec,'physicalExposureSyncVerified':False},indent=2))

