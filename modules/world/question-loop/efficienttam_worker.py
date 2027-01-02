"""One-shot local official model worker; typed input/output only, no service."""
import base64,contextlib,json,sys
from fractions import Fraction
from pathlib import Path
from mask_geometry import decode_mask,encode_mask
from efficienttam_native_clip import propagate

def main():
    job=json.load(sys.stdin)
    if job.get('schema')!=1: raise ValueError('invalid request schema')
    runtime=Path(job['runtimeRoot'])
    if not runtime.is_absolute(): raise ValueError('local runtime root required')
    sys.path.insert(0,str(runtime))
    frames=[dict(jpeg=base64.b64decode(x['jpeg'],validate=True),sha256=x['sha256'],sourceClock=(x['sourceClock'][0],x['sourceClock'][1],Fraction(x['sourceClock'][2],x['sourceClock'][3]))) for x in job['frames']]
    with contextlib.redirect_stdout(sys.stderr):
        result=propagate(frames,decode_mask(job['seed']),weights=runtime/'efficienttam_ti_512x512.pt',expected_sha256=job['checkpointSha256'],device=job['device'])
    result['frames']=[dict(index=r['index'],sourceSha256=r['sourceSha256'],elapsedMs=r['elapsedMs'],mask=encode_mask(r['mask'])) for r in result['frames']]
    print(json.dumps(dict(schema=1,**result),separators=(',',':')),flush=True)

if __name__=='__main__':main()
