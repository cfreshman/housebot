"""Audio-only rolling disk slot writer, exact existing v1 raw/quality schema; no vision dependencies."""
import datetime as dt,hashlib,json,struct,time
from pathlib import Path
RATE=16000;WINDOW=15600
AUDIO_SLOT_MS=400;AUDIO_SLOTS=9000;AUDIO_SLOT_BYTES=40000
HEADER=struct.Struct("<QII")
def digest(b):return hashlib.sha256(b).hexdigest()

def iso(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()

def root_for(state):return Path(state)/'local-clip-ring'

def put_audio(state,pcm,end_ms,source="pc-mic",processing=None):
    if source not in ("pc-mic","pc-mic-echo-cancelled","pc-mic-postgain"):raise ValueError("unknown microphone source")
    if len(pcm)!=WINDOW*2:return
    end=end_ms/1000.
    if not -.5<=time.time()-end<=2:return
    start=end-WINDOW/RATE
    meta={'source':source,'mediaType':'audio-window','observedAt':iso(end),'startAt':iso(start),'endAt':iso(end),'sampleRate':RATE,'channels':1,'sampleFormat':'s16le','sampleCount':WINDOW,'sha256':digest(pcm),'timeBasis':'PC microphone callback end time; nominal 16kHz sample interval, not synchronized exposure'}
    if processing is not None:
        if source not in ("pc-mic-echo-cancelled","pc-mic-postgain") or not isinstance(processing,dict) or processing.get("schema")!=1 or processing.get("sampleCount")!=WINDOW:raise ValueError("invalid AEC processing quality")
        counts=[processing.get(k) for k in ("cancelledSamples","verifiedSilentSamples","passthroughSamples","partialCoverageSamples")]
        if any(type(v)is not int or not 0<=v<=WINDOW for v in counts) or sum(counts[:3])!=WINDOW:raise ValueError("invalid processing sample accounting")
        if processing.get("fullyVerified")!=(counts[2]==0 and counts[3]==0):raise ValueError("incorrect processing verification")
        meta["processing"]=processing
    if source=="pc-mic-postgain":
        if not isinstance(processing,dict) or processing.get("fullyVerified") is not True or processing.get("voiceInputEligibleSamples")!=WINDOW or processing.get("processingStage")!="shared-mic-postgain":raise ValueError("postgain requires exact eligible microphone PCM")
        epoch=processing.get("captureEpoch");sample_end=processing.get("captureSampleEnd");sequence=processing.get("captureWindowSequence")
        if not isinstance(epoch,str) or not epoch or type(sample_end) is not int or sample_end<WINDOW or type(sequence) is not int or sequence<0:raise ValueError("postgain capture identity missing")
        meta.update(derivedFrom="pc-mic",processingStage="shared-mic-postgain",streamEpoch=epoch,captureClock={"streamEpoch":epoch,"sampleEnd":sample_end,"sequence":sequence,"basis":"same PC microphone capture sequence"},provenance="actual shared mic gain-adjusted PCM prior to consumer admission/queue; not forwarded call recording")
    # A fixed disk-backed rolling hour avoids reserving hundreds of MiB of host RAM.
    path=root_for(state)/(source+'-hour.bin');path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        try:
            with path.open('xb') as f:f.truncate(AUDIO_SLOTS*AUDIO_SLOT_BYTES)
        except FileExistsError:pass
    if path.stat().st_size!=AUDIO_SLOTS*AUDIO_SLOT_BYTES:raise ValueError('invalid rolling audio ring size')
    encoded=json.dumps(meta,separators=(',',':'),allow_nan=False).encode();pos=(int(end_ms//AUDIO_SLOT_MS)%AUDIO_SLOTS)*AUDIO_SLOT_BYTES;seq=time.time_ns()&~1
    if HEADER.size+len(encoded)+len(pcm)>AUDIO_SLOT_BYTES:raise ValueError('audio slot too small')
    with path.open('r+b',buffering=0) as f:
        f.seek(pos);f.write(HEADER.pack(seq|1,len(encoded),len(pcm)));f.write(encoded);f.write(pcm);f.seek(pos);f.write(struct.pack('<Q',seq))
