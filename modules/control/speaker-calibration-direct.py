"""One bounded non-musical synthetic chirp through an explicitly selected renderer.
Requires owner approval for the audible test; no capture, gain, routing or playback controls.
"""
import argparse,array,hashlib,json,math,select,struct,subprocess,time,sys,re
RATE=48000
def fixture():
    n=RATE*2//5
    out=array.array('f')
    for i in range(n):
        t=i/RATE;env=min(1.,i/480,(n-i-1)/480)
        # Two-second-equivalent sweep compressed to 400ms; non-musical test signal.
        phase=2*math.pi*(550*t+1800*t*t/.8)
        value=.16*env*math.sin(phase)
        out.extend((value,value))
    if sys.byteorder!='little':out.byteswap()
    return out.tobytes()
def main():
    p=argparse.ArgumentParser();p.add_argument("--device-id",required=True);p.add_argument("--fixture-only",action="store_true");p.add_argument("renderer",nargs=argparse.REMAINDER);a=p.parse_args()
    data=fixture();sha=hashlib.sha256(data).hexdigest()
    if a.fixture_only:sys.stdout.buffer.write(data);return
    cmd=a.renderer[1:] if a.renderer and a.renderer[0]=="--" else a.renderer
    if not cmd:p.error("explicit renderer required")
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,bufsize=0)
    try:
        if not select.select([proc.stderr],[],[],4)[0]:raise TimeoutError("renderer readiness")
        ready=proc.stderr.readline().decode()
        if "Housebot group renderer ready" not in ready:raise RuntimeError(ready)
        # Local wall/host monotonic correspondence measured as adjacent reads.
        m0=time.monotonic_ns();wall=time.time_ns();m1=time.monotonic_ns();host=(m0+m1)//2
        schedule=host+1_200_000_000
        for i in range(0,len(data),480*8):
            pcm=data[i:i+480*8];stamp=schedule+round(i/8/RATE*1e9)
            proc.stdin.write(struct.pack("<QII",stamp,len(pcm)//8,0)+pcm);proc.stdin.flush()
        until=schedule+800_000_000
        remaining=(until-time.monotonic_ns())/1e9
        if remaining>0:time.sleep(remaining)
        proc.stdin.close()
        receipt=proc.stderr.read().decode();rc=proc.wait(timeout=4)
        match=re.search(r"first-rendered hostNs=(\d+) scheduledNs=(\d+)",receipt)
        if rc or not match:raise RuntimeError(f"renderer receipt unavailable: {rc}, {receipt}")
        actual=int(match[1]);scheduled=int(match[2])
        print(json.dumps({"deviceId":a.device_id,"referenceSha256":sha,"durationMs":400,"peak":.16,"requestedHostNs":schedule,"rendererScheduledHostNs":scheduled,"rendererAtHostNs":actual,"rendererAtWallNs":wall+actual-host,"hostWallReadUncertaintyNs":m1-m0,"rendererReceipt":receipt.strip()}))
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=3)
if __name__=="__main__":main()
