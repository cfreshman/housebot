"""Owner-only paired microphone LiveKit SDK receiver; source-only candidate.
No OS capture/output, no raw file. Inject owner lease and existing AEC sink.
"""
import asyncio,time
from livekit import rtc
from rtc_decoded_provider import DecodeAdapter
from livekit.rtc._proto import e2ee_pb2

async def receive_owner_sensor(grant,*,trusted_url,lease_valid,sink,stop_event,on_ready=lambda:None):
    if grant.get('op')!='microphone.live.owner' or grant.get('url')!=trusted_url or grant.get('receiverOnly') is not True or grant.get('e2eeRequired') is not True or grant.get('video') is not False or not grant.get('room','').startswith('hb-sensor-a-') or not lease_valid():raise ValueError('exact owner sensor grant required')
    # Browser ExternalE2EEKeyProvider.setKey(string) uses passphrase, not base64
    # bytes; match SDK PBKDF2 configuration with same UTF8 string.
    opts=rtc.RoomOptions(auto_subscribe=False,encryption=rtc.E2EEOptions(key_provider_options=rtc.KeyProviderOptions(shared_key=grant['key'].encode('utf8'))),connect_timeout=5)
    room=rtc.Room();adapter=DecodeAdapter(grant,sink);tasks=set();streams={};crypto_state={};active=True
    def eligible(pub,p):
        return active and lease_valid() and p.identity==grant['publisherIdentity'] and pub is not None and pub.kind==rtc.TrackKind.KIND_AUDIO and pub.source==rtc.TrackSource.SOURCE_MICROPHONE and pub.encryption_type==e2ee_pb2.EncryptionType.GCM
    async def consume(track,pub,p):
        if not eligible(pub,p):return
        stream=rtc.AudioStream(track,capacity=4,sample_rate=48000,num_channels=1,frame_size_ms=20);streams[pub.sid]=stream
        try:
            async for event in stream:
                if not eligible(pub,p):break
                # Actual decoded audio frames are evidence, not original mic ADC
                # timestamps. RTC loss/PLC counters are separate stats; unknown per frame.
                adapter.offer(identity=p.identity,track_sid=pub.sid,kind='audio',source='microphone',e2ee=True,lease_valid=lease_valid(),frame=event.frame,at_ms=time.monotonic()*1000)
        finally:
            streams.pop(pub.sid,None);await stream.aclose()
    @room.on('track_published')
    def published(pub,p):
        if eligible(pub,p) and not pub.subscribed:pub.set_subscribed(True)
    @room.on('track_subscribed')
    def subscribed(track,pub,p):
        if eligible(pub,p):
            t=asyncio.create_task(consume(track,pub,p));tasks.add(t);t.add_done_callback(tasks.discard)
    @room.on('e2ee_state_changed')
    def encryption(p,state):
        if p is not None:crypto_state[p.identity]=state
    try:
        await room.connect(trusted_url,grant['receiverToken'],options=opts)
        if room.e2ee_manager.enabled is not True or not lease_valid():raise RuntimeError('E2EE/lease unavailable')
        for p in room.remote_participants.values():
            for pub in p.track_publications.values():
                if eligible(pub,p) and not pub.subscribed:pub.set_subscribed(True)
        on_ready()
        while lease_valid() and not stop_event.is_set():
            for p in room.remote_participants.values():
                for pub in p.track_publications.values():
                    if eligible(pub,p) and not pub.subscribed:pub.set_subscribed(True)
            try:await asyncio.wait_for(stop_event.wait(),timeout=.1)
            except asyncio.TimeoutError:pass
    finally:
        active=False
        for stream in list(streams.values()):
            try:await stream.aclose()
            except Exception:pass
        for t in list(tasks):t.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)
        await room.disconnect()


