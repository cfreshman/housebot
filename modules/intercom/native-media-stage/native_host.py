"""Isolated accepted resident RTC worker. No OS device access or media files."""
import asyncio, base64, json, logging, sys, time
from urllib.parse import urlparse
from livekit import rtc
logging.disable(logging.CRITICAL)
MAX_LINE=32768
def emit(kind, **fields):
    print(json.dumps(dict(kind=kind, at=round(time.time()*1000), **fields), separators=(",",":")), flush=True)
def valid_grant(g,a,trusted_origin):
    try:
        u=urlparse(g["audio"]["url"]); origin=urlparse(trusted_origin)
        return (g["ok"] is True and g["accepted"] is True and g["type"]=="intercom-grant"
            and g["role"]=="resident" and g["sessionId"]==a["sessionId"]
            and type(g["epoch"]) is int and g["epoch"]==a["epoch"]
            and a["policy"] in ("call-only","all-known") and isinstance(a["micId"],str)
            and type(a["micGeneration"]) is int and u.scheme=="wss" and origin.scheme=="wss" and u.netloc==origin.netloc and origin.path in ("","/")
            and bool(g["audio"]["room"]) and bool(g["audio"]["identity"]) and bool(g["audio"]["token"]))
    except (KeyError,TypeError,ValueError):return False
async def read():
    raw=await asyncio.to_thread(sys.stdin.readline,MAX_LINE+1)
    if not raw:return None
    if len(raw)>MAX_LINE:raise ValueError("bounded input")
    return json.loads(raw)
async def main():
    room=None;source=None;local=None;tasks=set();streams={};running=True;received=0;published=0
    try:
        cmd=await read()
        if not cmd or cmd.get("op")!="start":raise ValueError("start")
        g=cmd["grant"];a=cmd["admission"]
        if not valid_grant(g,a,cmd["trustedOrigin"]):raise ValueError("admission")
        synthetic=cmd.get("synthetic") is True
        # Synthetic test never forwards decoded samples, only numeric receipts.
        roster={p["identity"]:p for p in g.get("participants",[]) if p.get("role")=="guest" and p.get("identity")}
        emit("prepared",synthetic=synthetic)
        room=rtc.Room()
        def eligible(pub,participant):
            return running and participant.identity in roster and pub.source==rtc.TrackSource.SOURCE_MICROPHONE and pub.kind==rtc.TrackKind.KIND_AUDIO
        def offer(pub,participant):
            if eligible(pub,participant):pub.set_subscribed(True)
        def add_task(coro):
            t=asyncio.create_task(coro);tasks.add(t);t.add_done_callback(tasks.discard)
        async def receive(track,pub,participant):
            nonlocal received
            if not eligible(pub,participant):return
            stream=rtc.AudioStream(track,capacity=4,sample_rate=48000,num_channels=1,frame_size_ms=20)
            streams[pub.sid]=stream
            try:
                async for e in stream:
                    if not running or not eligible(pub,participant):break
                    f=e.frame
                    if f.sample_rate!=48000 or f.num_channels!=1 or f.samples_per_channel!=960:continue
                    received+=1
                    # Actual decoded PCM only within the private parent process,
                    # never to file or diagnostics. Owner supplies renderer/AEC.
                    if not synthetic:
                        emit("guest-pcm",sequence=received,participantId=roster[participant.identity]["participantId"],sampleRate=48000,channels=1,frames=960,pcm=base64.b64encode(bytes(f.data)).decode())
                    elif received==1 or received%25==0:emit("guest-pcm-count",frames=received,samples=received*960)
            finally:
                streams.pop(pub.sid,None);await stream.aclose()
        @room.on("track_published")
        def on_publish(pub,participant):offer(pub,participant)
        @room.on("track_subscribed")
        def on_subscribed(track,pub,participant):add_task(receive(track,pub,participant))
        @room.on("disconnected")
        def disconnected(*_):
            nonlocal running
            running=False;emit("transport-disconnected")
        await room.connect(g["audio"]["url"],g["audio"]["token"],options=rtc.RoomOptions(auto_subscribe=False,connect_timeout=12))
        emit("room-connected")
        for participant in room.remote_participants.values():
            for pub in participant.track_publications.values():offer(pub,participant)
        source=rtc.AudioSource(16000,1,queue_size_ms=160)
        local=rtc.LocalAudioTrack.create_audio_track("intercom-audio",source)
        await room.local_participant.publish_track(local,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        emit("local-audio-published")
        sequence=None
        while running:
            c=await read()
            if not c or c.get("op")=="end":break
            if c.get("op")=="roster":
                if c.get("sessionId")!=a["sessionId"] or c.get("epoch")!=a["epoch"]:break
                roster={p["identity"]:p for p in c.get("participants",[]) if p.get("role")=="guest" and p.get("identity")}
                for participant in room.remote_participants.values():
                    for pub in participant.track_publications.values():offer(pub,participant)
                continue
            if c.get("op")!="pcm":continue
            m=c.get("meta",{})
            if (m.get("sessionId")!=a["sessionId"] or m.get("epoch")!=a["epoch"]
                or m.get("micId")!=a["micId"] or m.get("micGeneration")!=a["micGeneration"]
                or m.get("policy")!=a["policy"] or m.get("microphonePublished") is not True
                or m.get("sampleRate")!=16000 or m.get("channels")!=1 or type(m.get("frameStart")) is not int):continue
            raw=base64.b64decode(c.get("pcm",""),validate=True)
            if len(raw)!=2560:continue
            if sequence is not None and m["frameStart"]!=sequence+1280:source.clear_queue();emit("mic-gap")
            sequence=m["frameStart"];await source.capture_frame(rtc.AudioFrame(raw,16000,1,1280));published+=1
            if published==1 or published%10==0:emit("local-pcm-count",frames=published,samples=published*1280)
        running=False
    except Exception as e:
        emit("unavailable",reason=type(e).__name__)
    finally:
        running=False
        for stream in list(streams.values()):
            try:await stream.aclose()
            except Exception:pass
        for task in list(tasks):task.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)
        if room:
            try:await room.disconnect()
            except Exception:pass
        if source:
            try:await source.aclose()
            except Exception:pass
        emit("closed",published=published,received=received)
if __name__=="__main__":asyncio.run(main())
