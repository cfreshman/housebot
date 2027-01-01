"""Owner-local exact final render-stream control; never adjusts source or physical master."""
import argparse,hashlib,json,math,os,pathlib,re,subprocess,tempfile,time
import rain_final_output as f
BASE=.421875
def run(*a):return subprocess.check_output(a,text=True,timeout=5)
def rows(t):return json.loads(run('pactl','-f','json','list',t))
def atomic(path,value):
    fd,name=tempfile.mkstemp(dir=path.parent,prefix=path.name+'.')
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w') as x:json.dump(value,x);x.flush();os.fsync(x.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)
def raw_for(percent):
    if type(percent) is not int or not 0<=percent<=100:raise ValueError('invalid ceiling')
    return percent*65536//75
def effective(raw):return BASE*(raw/65536)**3
def raw(x):return [i['value'] for i in x['volume'].values()]
def graph(receipt,refresh=False):
    g=json.loads(run('pw-dump'));s=rows('sinks');i=rows('sink-inputs')
    def unique(name):
        a=[x for x in i if x.get('properties',{}).get('node.name')==name]
        if len(a)!=1:raise RuntimeError('exact native filter stream missing')
        return a[0]
    final=unique(f.FINAL+'.render');program=unique(f.PROGRAM+'.render')
    r=dict(receipt)
    if refresh:
        r.update(finalRenderSerial=str(final['properties']['object.serial']),programRenderSerial=str(program['properties']['object.serial']))
    f.verify_link_graph(g,s,i,r)
    n=[x for x in g if x.get('type')=='PipeWire:Interface:Node' and x.get('info',{}).get('props',{}).get('node.name')==f.FINAL]
    if len(n)!=1:raise RuntimeError('exact final filter native node missing')
    props=run('pw-cli','enum-params',str(n[0]['id']),'Props')
    mult=[float(v) for v in re.findall(r'String "(?:left|right):Mult"\s+Float ([0-9.]+)',props)]
    if mult!=[BASE,BASE]:raise RuntimeError('unexpected native filter base')
    physical=next(x for x in s if x['name']==r['physicalUID'])
    if raw(physical)!=[65536,65536]:raise RuntimeError('physical hardware reference changed')
    return r,final
def set_raw(final,value):
    run('pactl','set-sink-input-volume',str(final['index']),str(value),str(value))
    actual=next(x for x in rows('sink-inputs') if x['index']==final['index'])
    if actual.get('properties',{}).get('object.serial')!=final['properties']['object.serial'] or raw(actual)!=[value,value]:raise RuntimeError('final stream gain readback mismatch')
def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['status','boot','apply']);p.add_argument('--percent',type=int);p.add_argument('--expected-sha');p.add_argument('--config-sha');a=p.parse_args()
    receipt=f.active()
    if not receipt:raise RuntimeError('owner final receipt absent')
    if a.action=='boot':
        for _ in range(40):
            try:r,final=graph(receipt,True);break
            except Exception:time.sleep(.25)
        else:raise RuntimeError('exact final graph not ready')
        target=raw_for(r['appliedPercent'])
        if raw(final)!=[target,target]:set_raw(final,target)
        default=run('pactl','get-default-sink').strip()
        if default==r['physicalUID']:run('pactl','set-default-sink',f.FINAL)
        r.update(nativeRenderRaw=target,appliedGain=effective(target))
        atomic(f.MARKER,r);print(json.dumps(r));return
    r,final=graph(receipt)
    before=raw_for(r['appliedPercent'])
    if raw(final)!=[before,before]:raise RuntimeError('actual final gain differs from receipt')
    if a.action=='apply':
        if a.expected_sha!=r['configSha256'] or not re.fullmatch(r'[0-9a-f]{64}',a.config_sha or ''):raise RuntimeError('configuration preimage mismatch')
        target=raw_for(a.percent)
        try:
            if target!=before:set_raw(final,target)
            r.update(nativeRenderRaw=target,appliedPercent=a.percent,appliedGain=effective(target),configSha256=a.config_sha)
            atomic(f.MARKER,r)
        except Exception:
            if target!=before:set_raw(final,before)
            raise
    print(json.dumps(r))
if __name__=='__main__':main()
