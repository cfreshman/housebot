"""Read existing volatile frame slots by exact time and parent digest only."""
import json
import time
from sample_lineage import us

def matching_slots(ring, source, wanted):
    from media_reference import _check,VIDEO_US
    count,size=ring.ring_spec(source)
    # Opening only the existing Windows section cannot create or renew a stream.
    sh=ring.shared_memory.SharedMemory(name=ring.ring_name(source),create=False)
    try:
        for slot in range(count):
            if not wanted:break
            pos=slot*size
            seq,n,m=ring.HEADER.unpack_from(sh.buf,pos)
            if not seq or seq&1 or not n or not m or ring.HEADER.size+n+m>size:continue
            start=pos+ring.HEADER.size
            try:
                meta=json.loads(bytes(sh.buf[start:start+n]))
                key=(us(meta['observedAt']),meta['sha256'])
            except (TypeError,ValueError,KeyError,AttributeError):continue
            if key not in wanted:continue
            if not 0<=time.time_ns()//1000-key[0]<VIDEO_US:continue
            item=ring.read_slot(sh,source,slot)
            if not item:continue
            new,raw=item
            if new!=meta or ring.HEADER.unpack_from(sh.buf,pos)[0]!=seq:continue
            i,view=wanted[key]
            _check(new['source']==view['source']==source and new['mediaType']=='video-frame')
            _check(new.get('captureClock')==view.get('captureClock') and
                   new.get('lensEpoch')==view.get('lensEpoch'))
            region=view.get('region')
            if region is not None:
                # Rebuild only the recorded deterministic crop, with the original
                # normalized request. Never use the current lens or a world ray.
                made,raw=ring.image_region(new,raw,region['requested'])
                _check(made['region']['pixelBounds']==region['pixelBounds'] and
                       made['region']['parentSize']==region['parentSize'])
            else:
                _check((new['width'],new['height'])==(view['width'],view['height']))
            _check(ring.digest(raw)==view['sha256'])
            del wanted[key]
            yield i,(view,raw)
    finally:
        sh.close()
    _check(not wanted)
