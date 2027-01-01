from webcast_gain import volume_gain,valid_gain
"""Rain local media source controller. No playback in fixtures. Explicit user
actions only; the existing Spotify driver is unchanged. Webcast metadata
comes from its public station API; only user-selected station ids are accepted.
"""
import base64, datetime, json, os, pathlib, re, shutil, socket, subprocess, tempfile, threading, time, urllib.request, urllib.parse
ROOM = re.compile(r"^[a-z0-9_]{1,40}$")
ORIGIN = "https://webcast.social"
CLASS = "com.webcast.social.booth-state"
def room_id(s):
    if not isinstance(s,str) or not ROOM.fullmatch(s): raise ValueError("invalid station")
    return s
def short(v,n=300): return v[:n] if isinstance(v,str) else ""
def cover_reference(value):
    # The aligned marker supplies a display-only reference. Never retrieve the image here.
    if not isinstance(value,str) or len(value)>1200 or any(ord(c)<=32 or ord(c)==127 for c in value) or "\\" in value:return None
    try:
        u=urllib.parse.urlsplit(value)
        if u.scheme not in ("http","https") or not u.hostname or u.username is not None or u.password is not None:return None
        port=u.port
        return value
    except ValueError:return None
def date_ms(s):
    try: return int(datetime.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()*1000)
    except (ValueError,TypeError,AttributeError): return None
def parse_markers(manifest):
    if not isinstance(manifest,str) or len(manifest)>512000: return []
    markers=[]
    for line in manifest.splitlines():
        if not line.startswith("#EXT-X-DATERANGE:"): continue
        fields=dict((k,v.strip('"')) for k,v in re.findall(r'([A-Z0-9-]+)=("[^"]*"|[^,]+)',line.split(":",1)[1]))
        if fields.get("CLASS")!=CLASS: continue
        when=date_ms(fields.get("START-DATE"))
        raw=fields.get("X-WEBCAST-STATE","")
        if when is None or not raw or len(raw)>16000: continue
        try:
            obj=json.loads(base64.urlsafe_b64decode(raw+"="*(-len(raw)%4)))
            if isinstance(obj,dict):
                markers.append((when, {k:short(obj.get(k),1200 if k=="art" else 300) for k in ("trackId","title","artist","stationTitle","art")}))
        except (ValueError,TypeError): continue
    return sorted(markers)
def aligned_track(markers,program_time):
    if type(program_time) is not int: return None
    found=[m for at,m in markers if at<=program_time]
    return found[-1] if found else None
def broadcast_track(metadata,station,age):
    # Current broadcaster metadata, never the listener program clock.
    if not isinstance(metadata,dict) or metadata.get("roomId")!=station or metadata.get("relayReady") is not True or not 0<=age<=10:return None
    current=metadata.get("state")
    if not isinstance(current,dict) or not short(current.get("trackId")) or not short(current.get("title")):return None
    return current
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise ValueError("metadata redirects are not accepted")
def metadata_fetch(path):
    if path!="/api/streams" and not re.fullmatch(r"/api/streams/[a-z0-9_]{1,40}",path): raise ValueError("unsupported API")
    req=urllib.request.Request(ORIGIN+path,headers={"Accept":"application/json"})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=4) as resp:
        if resp.geturl()!=ORIGIN+path: raise ValueError("unexpected metadata redirect")
        data=resp.read(256001)
    if len(data)>256000: raise ValueError("metadata too large")
    return json.loads(data)
def stations(fetch=metadata_fetch):
    rows=fetch("/api/streams").get("streams",[])
    return [{"id":room_id(r["roomId"]),"title":short((r.get("state") or {}).get("stationTitle")) or "@"+r["roomId"],"available":r.get("relayReady") is True} for r in rows[:50] if isinstance(r,dict) and isinstance(r.get("roomId"),str) and ROOM.fullmatch(r["roomId"])]
class MpvListener:
    """Local ordinary player dependency; no account, server proxy, or media archive.
    The only playback URL is a selected station on the fixed owner service.
    """
    def __init__(self,run_dir):
        self.run_dir=pathlib.Path(run_dir); self.process=None; self.station=None
        self.ipc=self.run_dir/"webcast-mpv.sock"
    def available(self): return bool(shutil.which("mpv"))
    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(3)
            except subprocess.TimeoutExpired: self.process.kill(); self.process.wait(3)
        self.process=None; self.station=None
        self.ipc.unlink(missing_ok=True)
    def play(self,station):
        station=room_id(station)
        if not self.available(): raise ValueError("Webcast listener not installed")
        self.stop()
        self.run_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.station=station
        # Start only on explicit user Play, never as an installation or test action.
        self.process=subprocess.Popen(["mpv","--no-config","--no-video","--no-terminal","--ao=pipewire","--volume=100","--input-ipc-server="+str(self.ipc),"--",ORIGIN+"/@"+station+".m3u8"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def status(self):
        if not self.process or self.process.poll() is not None: return {"state":"stopped"}
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
                s.settimeout(.25);s.connect(str(self.ipc))
                s.sendall(b'{"command":["get_property","core-idle"],"request_id":1}\n')
                with s.makefile("rb") as f:
                    for _ in range(8):
                        line=f.readline(4096)
                        if not line: break
                        msg=json.loads(line)
                        if msg.get("request_id")==1 and msg.get("error")=="success":
                            return {"state":"loading" if msg.get("data") is True else "playing"}
        except (OSError,ValueError,TypeError): pass
        return {"state":"loading"}
def webcast_physical_volume(logical):
    if type(logical) is not int or not 0<=logical<=100:raise ValueError("invalid volume")
    return (logical*75+50)//100

def webcast_logical_volume(physical):
    if type(physical) is not int:return None
    return min(100,max(0,(physical*100+37)//75))

class Controller:
    def __init__(self,path,spotify,listener,volume,spectrum,fetch=metadata_fetch):
        self.path=pathlib.Path(path);self.spotify=spotify;self.listener=listener;self.volume=volume;self.spectrum=spectrum;self.fetch=fetch
        self.lock=threading.RLock();self.selected="spotify";self.station=None;self.generation=0
        self.webcastVolume=None;self.webcastReference=None;self.webcastGain=1.0
        self.playIntent=None;self._restoredIntent=False;self.lastWebcastStation=None
        try:
            data=json.loads(self.path.read_text())
            if isinstance(data,dict):
                last=data.get("lastWebcastStation") or (data.get("station") if data.get("source")=="webcast" else None)
                if isinstance(last,str) and re.fullmatch(r"[a-z0-9_]{1,15}",last):self.lastWebcastStation=last
                self.generation=max(0,int(data.get("generation",0)))
                if data.get("playIntent") in ("play","pause"):self.playIntent=data["playIntent"]
                ref=data.get("webcastReference");logical=data.get("webcastVolume");gain=data.get("webcastGain")
                if type(ref) is int and 75<=ref<=100 and type(logical) is int and 0<=logical<=100 and valid_gain(gain):
                    self.webcastReference=ref;self.webcastVolume=logical;self.webcastGain=float(gain)
            if isinstance(data,dict) and data.get("source")=="webcast" and listener.available():self.selected="webcast";self.station=room_id(data["station"])

        except (OSError,ValueError,TypeError,KeyError): pass
        self.cached=None;self.cache_at=0;self.cached_ok_at=0;self.fetch_lock=threading.Lock();self.fetching=False
        if self.webcastReference is not None:self.listener.set_gain(self.webcastGain)
    def save_config(self,source,station,generation,logical=None,gain=None):
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        data={"source":source,"station":station,"generation":generation}
        last=station if source=="webcast" else self.lastWebcastStation
        if last is not None:data["lastWebcastStation"]=last
        if self.playIntent is not None:data["playIntent"]=self.playIntent
        if self.webcastReference is not None:
            data.update(webcastReference=self.webcastReference,webcastVolume=self.webcastVolume if logical is None else logical,webcastGain=self.webcastGain if gain is None else gain)
        fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix=".source-")
        try:
            with os.fdopen(fd,"w") as f:json.dump(data,f);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    def record_intent(self,intent):
        if intent not in ("play","pause"):raise ValueError("invalid playback intent")
        if self.playIntent==intent:return
        old=self.playIntent;self.playIntent=intent
        try:self.save_config(self.selected,self.station,self.generation)
        except OSError:self.playIntent=old;raise
    def persist(self,source,station,intent=None):
        old=self.playIntent
        if intent is not None:self.playIntent=intent
        try:self.save_config(source,station,self.generation+1)
        except OSError:self.playIntent=old;raise
        with self.fetch_lock:
            self.generation+=1;self.selected=source;self.station=station;self.cached=None;self.cache_at=0;self.cached_ok_at=0
            if source=="webcast":self.lastWebcastStation=station
    def set_webcast_volume(self,value):
        if self.webcastReference is None:raise ValueError("Webcast mixer needs approved fixed master calibration")
        gain=volume_gain(value,self.webcastReference)
        old=self.webcastGain
        self.listener.set_gain(gain)
        try:self.save_config(self.selected,self.station,self.generation,logical=value,gain=gain)
        except OSError:
            self.listener.set_gain(old);raise
        self.webcastVolume=value;self.webcastGain=gain
    def current_station(self,required=False):
        # Metadata refresh cannot stall media control or warm status under the controller lock.
        with self.fetch_lock:
            station=self.station;generation=self.generation
            fresh=self.cached is not None and time.monotonic()-self.cache_at<=5
            cached=self.cached or {}
            if fresh:return cached
            if not required:
                if not self.fetching:
                    self.fetching=True
                    def refresh():
                        try:
                            obj=self.fetch("/api/streams/"+room_id(station)).get("stream",{})
                            with self.fetch_lock:
                                if self.generation==generation and self.station==station:
                                    self.cached=obj if isinstance(obj,dict) and obj.get("roomId")==station else {}
                                    self.cache_at=time.monotonic();self.cached_ok_at=self.cache_at
                        except (OSError,ValueError,TypeError,KeyError):
                            with self.fetch_lock:
                                if self.generation==generation and self.station==station:self.cache_at=time.monotonic()
                        finally:
                            with self.fetch_lock:self.fetching=False
                    threading.Thread(target=refresh,daemon=True).start()
                return cached
        # Only explicit cold Play needs a fresh synchronous room validity check.
        try:obj=self.fetch("/api/streams/"+room_id(station)).get("stream",{})
        except (OSError,ValueError,TypeError,KeyError):return {}
        with self.fetch_lock:
            if self.generation==generation and self.station==station:
                self.cached=obj if isinstance(obj,dict) and obj.get("roomId")==station else {}
                self.cache_at=time.monotonic();self.cached_ok_at=self.cache_at
                return self.cached
        return {}
    def spotify_state(self,action="status",value=None):
        # Logical 100 is a 75% maximum on Spotify's own soft mixer, not
        # the common JBL hardware master. Preserve the existing stream value
        # when merely reading status or activating this code.
        if action=="volume":
            if type(value) is not int or not 0<=value<=100:raise ValueError("invalid volume")
            value=webcast_physical_volume(value)
        # A deliberate pause is durable even if the process fails during
        # the physical pause. A successful Play commits the opposite intent.
        if action=="pause" and value is None:self.record_intent("pause")
        result=self.spotify(action,value)
        if action=="play" and value is None:self.record_intent("play")
        return {**result,"volume":webcast_logical_volume(result.get("volume")),"source":"spotify","live":False,"generation":self.generation,"lastWebcastStation":self.lastWebcastStation,"webcastAvailable":self.listener.available()}
    def state(self):
        if self.selected=="spotify":
            result=self.spotify_state()
            # The separate Spotify sender can change transport itself. Observed
            # playing/paused is meaningful only after startup restoration, not
            # a transient stopped state during receiver/service restart.
            if self._restoredIntent and result.get("state") in ("playing","paused"):
                self.record_intent("play" if result["state"]=="playing" else "pause")
            return result
        # A separate Spotify Connect action wins; stop this listener rather than
        # initiating a competing stream or silently pausing somebody else's action.
        if self.spotify("status",None).get("state")=="playing":
            self.listener.stop();self.persist("spotify",None,"play");return self.state()
        m=self.current_station();meta=m.get("state") or {};now=self.listener.status()
        state=now.get("state","stopped")
        track=None;metadata_state='station-only'
        # Only the real listener's own program-date clock and matching active
        # marker qualify. A missing anchor must not show broadcaster live metadata.
        if state not in ("paused","stopped") and now.get("metadataState")=="aligned" and type(now.get("programDateMs")) is int:
            candidate=now.get("track")
            checked=aligned_track(now.get("markers",[]),now["programDateMs"])
            if isinstance(candidate,dict) and isinstance(checked,dict) and candidate.get("trackId")==checked.get("trackId") and candidate.get("title")==checked.get("title") and short(candidate.get("title")):
                track=candidate;metadata_state="aligned"
        elif state in ("paused","stopped"):
            with self.fetch_lock:
                if m is self.cached:
                    track=broadcast_track(m,self.station,time.monotonic()-self.cached_ok_at)
            if track:metadata_state="broadcast-current"
        return {"source":"webcast","live":True,"generation":self.generation,"lastWebcastStation":self.lastWebcastStation,"webcastAvailable":self.listener.available(),
            "stationId":self.station,"stationTitle":short(meta.get("stationTitle")) or "@"+self.station,
            "id":short(track.get("trackId")) if track else self.station,"title":short(track.get("title")) if track and track.get("title") else "@"+self.station,
            "artist":short(track.get("artist")) if track else "webcast.social","art":cover_reference(track.get("art")) if track else None,"album":"","metadataState":metadata_state,
            "state":state,"position":None,"duration":None,"volume":self.webcastVolume if self.webcastVolume is not None else webcast_logical_volume(self.volume(None)),"spectrum":self.spectrum(),
            "repeat":None,"shuffle":None,"controls":{"play":(m.get("relayReady") is True or state=="paused") and state not in ("playing","loading"),"pause":state in ("playing","loading"),"seek":False,"next":False,"previous":False,"repeat":False,"shuffle":False}}
    def restore_intent(self):
        """Run once at a genuine controller startup, using its normal source
        adapter. Unknown/paused intent never starts a source."""
        with self.lock:
            if self._restoredIntent:return False
            self._restoredIntent=True
            if self.playIntent!="play":return False
            if self.selected=="spotify":
                current=self.spotify("status",None).get("state")
                if current=="playing":return False
                # Spotify is an independently controlled Connect device. An
                # explicit pause may have occurred while this controller was down.
                if current=="paused":self.record_intent("pause");return False
                self.spotify_state("play",None);return True
            if self.spotify("status",None).get("state")=="playing":
                self.listener.stop();self.persist("spotify",None,"play");return False
            if self.listener.status().get("state") in ("playing","loading"):return False
            self.request("play");return True
    def request(self,action,value=None):
        with self.lock:
            if action=="status" and value is None:return self.state()
            if action=="stations" and value is None:return {**self.state(),"stations":stations(self.fetch)}
            if action=="sourceSelect" and isinstance(value,dict) and set(value)<= {"source","station"}:
                source=value.get("source")
                if source=="spotify":
                    if self.selected!="spotify":
                        was_playing=self.listener.status().get("state") in ("playing","loading")
                        self.listener.stop();self.persist("spotify",None,"play" if was_playing else "pause")
                        if was_playing:self.spotify("play",None)
                    return self.state()
                if source!="webcast" or not self.listener.available():raise ValueError("Webcast listener unavailable")
                station=room_id(value.get("station"))
                if self.selected=="webcast" and self.station==station:return self.state()
                # The discoverable list is bounded; direct registered handles
                # are independently validated against Webcast's exact room API.
                if not re.fullmatch(r"[a-z0-9_]{1,15}",station):raise ValueError("invalid registered handle")
                info=self.fetch("/api/streams/"+station).get("stream",{})
                if not isinstance(info,dict) or info.get("roomId")!=station or info.get("relayReady") is not True:raise ValueError("station unavailable")
                spotify_playing=self.spotify("status",None).get("state")=="playing"
                was_playing=spotify_playing if self.selected=="spotify" else self.listener.status().get("state") in ("playing","loading")
                if spotify_playing:
                    # Spotify Connect can still report playing just after accepting
                    # Pause. Preserve the original intent and wait for that one
                    # command to settle before handing the speaker to Webcast.
                    self.spotify("pause",None)
                    deadline=time.monotonic()+2.0
                    while self.spotify("status",None).get("state")=="playing":
                        remaining=deadline-time.monotonic()
                        if remaining<=0:raise ValueError("Spotify still playing")
                        time.sleep(min(.08,remaining))
                self.listener.stop();self.persist("webcast",station,"play" if was_playing else "pause")
                with self.fetch_lock:self.cached=info;self.cache_at=time.monotonic();self.cached_ok_at=self.cache_at
                # This is the continuation of the owner's explicit source or
                # station switch, not an autonomous or startup playback action.
                if was_playing:self.listener.play(station)
                return self.state()
            if self.selected=="spotify":return self.spotify_state(action,value)
            if action=="play" and value is None:
                if self.listener.status().get("state")!="paused" and not self.current_station(required=True).get("relayReady"):raise ValueError("station offline")
                if self.spotify("status",None).get("state")=="playing":raise ValueError("Spotify already playing")
                self.listener.play(self.station);self.record_intent("play")
            elif action=="pause" and value is None:
                self.record_intent("pause");self.listener.pause()
            elif action=="volume" and type(value) is int and 0<=value<=100:self.set_webcast_volume(value)
            else:raise ValueError("unsupported live control")
            return self.state()
