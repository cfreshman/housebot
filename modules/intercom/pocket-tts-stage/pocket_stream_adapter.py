"""Owner-local Pocket TTS streaming adapter, source-only. No mic or playback API."""
import http.client,struct,uuid,threading
PCM_RATE=24000
PCM_CHANNELS=1
FRAME_SAMPLES=480
FRAME_BYTES=FRAME_SAMPLES*2
MAX_TEXT=1000
MAX_SAMPLES=PCM_RATE*120
# Type + exact sequence + byte count. This carries audio only over an already
# authenticated owner-to-source request. Job identity is authenticated separately.
HEADER=struct.Struct("!BII")
PCM=1
END=2
ERROR=3
class Cancelled(RuntimeError):pass

def _exact(reader,n):
    out=bytearray()
    while len(out)<n:
        part=reader.read(n-len(out))
        if not part:raise ValueError("truncated WAV header")
        out.extend(part)
    return bytes(out)

def wav_pcm_chunks(reader,cancel=lambda:False):
    # Incremental RIFF parsing, bounded header. Streaming WAV sizes may be
    # placeholders; validate PCM fmt and actual even samples, never trust size.
    first=_exact(reader,12)
    if first[:4]!=b"RIFF" or first[8:]!=b"WAVE":raise ValueError("not WAV")
    budget=4096;fmt=False
    while budget>=8:
        tag,size=struct.unpack("<4sI",_exact(reader,8));budget-=8
        if tag==b"data":
            if not fmt:raise ValueError("data before validated fmt")
            break
        if size>budget or size+(size&1)>budget:raise ValueError("WAV header too large")
        payload=_exact(reader,size+(size&1));budget-=size+(size&1)
        if tag==b"fmt ":
            if fmt or size<16:raise ValueError("invalid fmt")
            p=struct.unpack_from("<HHIIHH",payload)
            if p!=(1,PCM_CHANNELS,PCM_RATE,PCM_RATE*2,2,16):raise ValueError("unexpected PCM format")
            fmt=True
    else:raise ValueError("missing WAV data")
    total=0;pending=bytearray()
    while True:
        if cancel():raise Cancelled()
        # read1 returns available response payload now, not a whole utterance.
        block=reader.read1(8192)
        if not block:break
        pending.extend(block);total+=len(block)
        if total>MAX_SAMPLES*2:raise ValueError("PCM limit")
        while len(pending)>=FRAME_BYTES:
            if cancel():raise Cancelled()
            yield bytes(pending[:FRAME_BYTES]);del pending[:FRAME_BYTES]
    if not total or len(pending)%2:raise ValueError("empty or truncated PCM")
    # A non-placeholder real data size must match the exact received samples.
    if size not in (0,0xffffffff,0x7fffffff,0xffffffdb,2000000000) and size!=total:raise ValueError("WAV data length mismatch")
    if pending:yield bytes(pending)

def pocket_pcm(text,port,cancel=lambda:False):
    if not isinstance(text,str) or not text.strip() or len(text)>MAX_TEXT or any(ord(c)<32 and c not in "\n\t" for c in text):raise ValueError("invalid text")
    if not isinstance(port,int) or not 1024<=port<=65535:raise ValueError("invalid local service")
    boundary="housebot-"+uuid.uuid4().hex
    body=(f'--{boundary}\r\nContent-Disposition: form-data; name="text"\r\n\r\n{text}\r\n--{boundary}--\r\n').encode()
    # Explicit fixed local provider; no caller-selected URL, voice or source.
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
    try:
        if cancel():raise Cancelled()
        conn.request("POST","/tts",body,{"Content-Type":"multipart/form-data; boundary="+boundary})
        r=conn.getresponse()
        if r.status!=200:raise ValueError("local TTS unavailable")
        yield from wav_pcm_chunks(r,cancel)
    finally:conn.close()

def encoded_frames(chunks,cancel=lambda:False):
    seq=0;total=0
    try:
        for pcm in chunks:
            if cancel():raise Cancelled()
            if not isinstance(pcm,bytes) or not 0<len(pcm)<=FRAME_BYTES or len(pcm)%2:raise ValueError("invalid PCM frame")
            total+=len(pcm)//2
            if total>MAX_SAMPLES:raise ValueError("sample limit")
            yield HEADER.pack(PCM,seq,len(pcm))+pcm;seq+=1
        if not total:raise ValueError("empty PCM")
        payload=struct.pack("!Q",total);yield HEADER.pack(END,seq,len(payload))+payload
    except Cancelled:
        return # disconnect/abort is not a successful END
    except Exception:
        yield HEADER.pack(ERROR,seq,0)
    finally:
        close=getattr(chunks,"close",None)
        if close:close()

def receive_frames(reader,sink,cancel=lambda:False):
    """Single authenticated job receiver: incrementally hand PCM to sink.
    Sink controls playback/backpressure and owns existing reference routing.
    An error/truncation is never converted to a successful utterance.
    """
    seq=0;samples=0
    while True:
        if cancel():raise Cancelled()
        kind,current,n=HEADER.unpack(_exact(reader,HEADER.size))
        if current!=seq:raise ValueError("out of order PCM")
        if kind==PCM:
            if not 0<n<=FRAME_BYTES or n%2:raise ValueError("bad PCM size")
            if samples+n//2>MAX_SAMPLES:raise ValueError("sample limit")
            pcm=_exact(reader,n);sink(pcm);samples+=n//2;seq+=1
        elif kind==END:
            if n!=8 or not samples or struct.unpack("!Q",_exact(reader,n))[0]!=samples:raise ValueError("wrong sample count")
            return samples
        elif kind==ERROR and n==0:raise RuntimeError("TTS producer failed")
        else:raise ValueError("unexpected frame type")


