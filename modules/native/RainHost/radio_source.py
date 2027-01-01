"""User-selected internet-radio adapter for Rain. No access until Play."""
import hashlib,json,pathlib,re,shutil,socket,subprocess,urllib.parse
from radio_artwork import artwork

def radio_url(value):
    if not isinstance(value,str): raise ValueError("invalid Radio URL")
    value=value.strip()
    # The local control socket transports a 2048-byte JSON frame.
    if not value or len(value.encode("utf-8"))>1500 or any(ord(c)<=32 or ord(c)==127 for c in value) or "\\" in value:
        raise ValueError("invalid Radio URL")
    try:
        u=urllib.parse.urlsplit(value)
        if u.scheme.lower() not in ("http","https") or not u.hostname or u.username is not None or u.password is not None:raise ValueError()
        u.port
        return value
    except ValueError:raise ValueError("Use an HTTP or HTTPS radio stream URL") from None

def recent_urls(values):
    result=[]
    for value in values if isinstance(values,list) else []:
        try:url=radio_url(value)
        except ValueError:continue
        if url not in result:result.append(url)
        if len(result)==5:break
    return result

def display_host(url):
    return urllib.parse.urlsplit(url).hostname or "Radio"

class RadioListener:
    def __init__(self,run_dir,*,audio_output="pipewire"):
        self.audio_output=audio_output
        self.run_dir=pathlib.Path(run_dir)
        self.ipc=self.run_dir/"radio-mpv.sock"
        self.process=None
        self.url=None
        self.logical_volume=100
        self._id=0
    def available(self):return bool(shutil.which("mpv"))
    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:self.process.wait(3)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait(3)
        self.process=None
        self.url=None
        self.ipc.unlink(missing_ok=True)
    def pause(self):self.stop()
    def command(self,args):
        self._id+=1; request_id=self._id
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(.4);s.connect(str(self.ipc))
            s.sendall(json.dumps({"command":args,"request_id":request_id},separators=(",",":")).encode()+b"\n")
            with s.makefile("rb") as f:
                for _ in range(32):
                    line=f.readline(65537)
                    if not line or len(line)>65536:break
                    m=json.loads(line)
                    if m.get("request_id")==request_id:
                        if m.get("error")!="success":raise ValueError("Radio player command failed")
                        return m.get("data")
        raise ValueError("Radio player did not acknowledge")
    def set_volume(self,value):
        if type(value) is not int or not 0<=value<=100:raise ValueError("invalid Radio volume")
        if self.process and self.process.poll() is None:self.command(["set_property","volume",value*.75])
        self.logical_volume=value
    def play(self,url):
        url=radio_url(url)
        if not self.available():raise ValueError("Radio player unavailable")
        if self.url==url and self.process and self.process.poll() is None:return
        self.stop();self.run_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.process=subprocess.Popen(["mpv","--no-config","--no-video","--no-terminal","--ytdl=no","--load-scripts=no","--demuxer-lavf-o=protocol_whitelist=[http,https,tcp,tls,crypto]","--ao="+self.audio_output,"--volume-max=100","--volume="+str(self.logical_volume*.75),"--input-ipc-server="+str(self.ipc),"--",url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.url=url
    def status(self):
        if not self.process or self.process.poll() is not None:return {"state":"stopped"}
        try:
            idle=self.command(["get_property","core-idle"])
        except (OSError,ValueError,TypeError):return {"state":"loading"}
        try:meta=self.command(["get_property","metadata"]) or {}
        except (OSError,ValueError,TypeError):meta={}
        if not isinstance(meta,dict):meta={}
        meta={str(k).lower():v[:300] for k,v in meta.items() if isinstance(v,str)}
        return {"state":"loading" if idle is True else "playing","title":meta.get("icy-title") or meta.get("title") or "","stationTitle":meta.get("icy-name") or meta.get("service_name") or "","artist":meta.get("artist") or ""}

def radio_state(controller,now):
    url=controller.station
    state=now.get("state","stopped")
    if state=="stopped" and controller.playIntent=="pause":state="paused"
    station=now.get("stationTitle") or display_host(url)
    metadata={"source":"radio","artworkAuthority":"rain","live":True,"generation":controller.generation,"stationTitle":station,"id":hashlib.sha256(url.encode()).hexdigest(),"title":now.get("title") or station,"artist":now.get("artist") or "Radio","album":"","art":None,"state":state,"position":None,"duration":None,"volume":controller.radioVolume,"spectrum":controller.spectrum(),"repeat":None,"shuffle":None,"controls":{"play":state not in ("playing","loading"),"pause":state in ("playing","loading"),"seek":False,"next":False,"previous":False,"repeat":False,"shuffle":False}}
    return artwork.observe(metadata)
