#!/usr/bin/env python3
"""Synchronized six-light volume meter. No audio stored or played."""
import array,math,os,select,subprocess,sys,time,signal,fcntl,threading,re,json,pathlib
from lights import request
from adaptive import AdaptiveVolumeMeter
from spectrum_snapshot import LatestSpectrum
N=1024; RATE=48000; CHANNELS=2; FRAME_BYTES=N*CHANNELS*2
# Fixed amplitude scale: 75% of a nominal half-scale RMS reaches full PWM.
# This is a single direct RMS meter, not a beat detector or normalizer.
FULL_BRIGHTNESS_RMS=.375
ATTACK=.010
RELEASE=.035
# Normalize the source's actual post-volume PCM against its commanded
# ceiling. The JBL monitor excludes sink/master gain, so never divide by it.
# At less than one 16-bit PCM step a meaningful signal cannot be recovered.
MIN_PCM_GAIN=1/32768
POLL_SEC=.5
CONFIG=pathlib.Path.home()/".config"/"turtle-hares"/"media-source.json"

def channel_gain(volume):
    """PipeWire/PulseAudio reports an actual stream dB or cubic UI scalar."""
    if not isinstance(volume,dict):return None
    gains=[]
    for value in volume.values():
        if not isinstance(value,dict):continue
        db=value.get("db")
        if isinstance(db,str):
            if db.strip().lower() in ("-inf db","-infinity db"):gains.append(0.);continue
            m=re.fullmatch(r"(-?[0-9]+(?:\.[0-9]+)?) dB",db.strip())
            if m:
                gain=10**(float(m.group(1))/20)
                if math.isfinite(gain):gains.append(gain);continue
        raw=value.get("value")
        if type(raw) is int and 0<=raw<=2**24:gains.append((raw/65536)**3)
    return max(gains) if gains else None

def compensation(effective=1.,hardware=1.,muted=False):
    if not all(type(v) in (float,int) and math.isfinite(v) and v>=0 for v in (effective,hardware)):
        return 1.
    if muted or hardware==0 or effective<MIN_PCM_GAIN:return 0.
    return 1/effective

def selected_gain(config,inputs,sink_index):
    if not isinstance(config,dict) or not isinstance(inputs,list):return None
    source=config.get("source","spotify")
    groups={"spotify":[],"webcast":[],"radio":[]}
    for row in inputs:
        if not isinstance(row,dict) or str(row.get("sink"))!=str(sink_index) or row.get("corked") is True:continue
        props=row.get("properties") or {}
        app=str(props.get("application.name","")).lower()
        binary=str(props.get("application.process.binary","")).lower()
        if app=="spotify":kind="spotify"
        elif app in ("chromium","chromium browser","chromium-browser") or binary in ("chromium","chromium-browser"):kind="webcast"
        elif app=="mpv" or binary=="mpv":kind="radio"
        else:continue
        gain=0. if row.get("mute") is True else channel_gain(row.get("volume"))
        if gain is not None:groups[kind].append(gain)
    # An explicit Spotify Connect action can win before the controller's
    # source config refresh. Use the actual known stream rather than apply
    # a stale other-source attenuation to it.
    actual=source if groups.get(source) else next((k for k,v in groups.items() if v),None)
    if actual is None:return 0.
    stream=max(groups[actual])
    if actual in ("spotify","radio"):return stream
    # Webcast controls HTMLMediaElement.volume, a separate linear gain
    # upstream of the PipeWire stream. Both affect monitor samples.
    element=config.get("webcastGain")
    if type(element) not in (float,int) or not math.isfinite(element) or not 0<=element<=1:return None
    return stream*element

def read_config():
    try:return json.loads(CONFIG.read_text())
    except (OSError,ValueError,TypeError):return None

def metadata(sink,run=subprocess.check_output,config=read_config):
    def read(args):
        return json.loads(run(args,text=True,stderr=subprocess.DEVNULL,timeout=.6))
    try:
        sinks=read(["pactl","-f","json","list","sinks"])
        selected=next(row for row in sinks if row.get("name")==sink)
        hardware=channel_gain(selected.get("volume"))
        muted=selected.get("mute") if type(selected.get("mute")) is bool else None
    except (StopIteration,OSError,subprocess.SubprocessError,ValueError,TypeError,AttributeError):
        return None,None,None
    try:
        inputs=read(["pactl","-f","json","list","sink-inputs"])
        effective=selected_gain(config(),inputs,selected.get("index"))
    except (OSError,subprocess.SubprocessError,ValueError,TypeError,AttributeError):effective=None
    return effective,hardware,muted

class CachedVolume:
    def __init__(self,sink):
        self.sink=sink;self.gain=1.;self.stop=threading.Event()
        self.timestamps=[0.]*3;self.values=[1.,1.,False]
        self.worker=threading.Thread(target=self.loop,daemon=True)
    def loop(self):
        while not self.stop.is_set():
            now=time.monotonic()
            for i,v in enumerate(metadata(self.sink)):
                if v is not None:self.timestamps[i]=now;self.values[i]=v
                elif now-self.timestamps[i]>3:self.values[i]=(1.,1.,False)[i]
            self.gain=compensation(*self.values)
            if self.stop.wait(POLL_SEC):return


def pcm_rms(samples):
    if not samples:return 0.
    # Both stereo channels contribute to RMS independently, without
    # cancelling opposite-polarity signals in a mono downmix.
    return math.sqrt(sum(x*x for x in samples)/len(samples))/32768

class VolumeMeter:
    def __init__(self):
        self.level=0.
    def update(self, rms, dt=N/RATE, gain=1.):
        if not math.isfinite(rms) or rms<0 or not .001<=dt<=.5:
            raise ValueError("invalid RMS frame")
        if gain==0:
            self.level=0.;return [0]*6
        target=min(1.,(rms if rms>MIN_PCM_GAIN else 0.)*gain/FULL_BRIGHTNESS_RMS)
        tau=ATTACK if target>self.level else RELEASE
        self.level+=(target-self.level)*(1-math.exp(-dt/tau))
        return [max(0,min(100,round(100*self.level)))]*6

# Spectral centroid mode: continuous 0-5 location; direct volume remains opt-out.
# The geometric power-weighted centroid gives equal travel for equal
# musical intervals. It describes perceived spectral brightness, not pitch.
LOW_HZ=80.
HIGH_HZ=6000.
POSITION_TAU=.065
ACCENT_WIDTH=1.15

def log_centroid(spectrum):
    low,span=math.log(LOW_HZ),math.log(HIGH_HZ/LOW_HZ)
    total=energy=0.
    for hz,power in spectrum:
        if not 40<=hz<=14000 or not math.isfinite(power) or power<=0:continue
        total+=power*math.log(hz);energy+=power
    if energy<=1e-12:return None
    return max(0.,min(5.,5*(total/energy-low)/span))

# Lazy tables: ordinary RMS mode does not incur FFT setup or cost.
class StereoSpectrum:
    def __init__(self):
        bits=N.bit_length()-1
        self.order=[int(format(i,"0%db"%bits)[::-1],2) for i in range(N)]
        self.window=[.5-.5*math.cos(2*math.pi*i/(N-1)) for i in range(N)]
        self.stages=[]
        m=2
        while m<=N:
            self.stages.append((m,[complex(math.cos(-2*math.pi*j/m),math.sin(-2*math.pi*j/m)) for j in range(m//2)]))
            m*=2
    def power(self,samples,channel):
        a=[complex(samples[2*i+channel]*self.window[i]/32768) for i in self.order]
        for m,tw in self.stages:
            half=m//2
            for start in range(0,N,m):
                for j,w in enumerate(tw):
                    k=start+j;u=a[k];v=a[k+half]*w
                    a[k]=u+v;a[k+half]=u-v
        return [v.real*v.real+v.imag*v.imag for v in a[:N//2+1]]
    def centroid(self,samples):
        # No stereo cancellation; both channels' spectral powers are added.
        left,right=self.power(samples,0),self.power(samples,1)
        return log_centroid((k*RATE/N,a+b) for k,(a,b) in enumerate(zip(left,right)))

def brightness_field(mean,position):
    if not 0<=mean<=100 or not 0<=position<=5:raise ValueError("invalid field")
    # A broad Gaussian blends neighboring lamps. Subtract the spatial mean
    # so centroid position cannot change the total light budget.
    weights=[math.exp(-.5*((i-position)/ACCENT_WIDTH)**2) for i in range(6)]
    average=sum(weights)/6
    delta=[weight-average for weight in weights]
    depth=min(mean*.75/max(1e-9,-min(delta)),(100-mean)/max(1e-9,max(delta)))
    raw=[max(0.,min(100.,mean+depth*d)) for d in delta]
    # Largest remainders preserve the exact sum after integer PWM rounding.
    result=[math.floor(x) for x in raw]
    remainder=6*mean-sum(result)
    for i in sorted(range(6),key=lambda i:raw[i]-result[i],reverse=True)[:remainder]:
        result[i]+=1
    return result

class CentroidField:
    def __init__(self):
        self.position=None
    def update(self,mean,position,dt=N/RATE):
        if mean<=0:return [0]*6
        if position is not None:
            if self.position is None:self.position=position
            else:self.position+=(position-self.position)*(1-math.exp(-dt/POSITION_TAU))
        if self.position is None:return [mean]*6
        return brightness_field(mean,self.position)

def test_centroid():
    assert log_centroid([]) is None
    assert log_centroid([(80,1)])==0
    assert log_centroid([(6000,1)])==5
    assert abs(log_centroid([(80,1),(6000,1)])-2.5)<1e-9
    assert abs(log_centroid([(80,100),(6000,100)])-2.5)<1e-9
    for mean in (0,1,25,50,75,99,100):
        for i in range(51):
            values=brightness_field(mean,i/10)
            assert sum(values)==6*mean and all(0<=v<=100 for v in values),values
    assert brightness_field(50,0).index(max(brightness_field(50,0)))==0
    assert brightness_field(50,5).index(max(brightness_field(50,5)))==5
    overlap=brightness_field(50,2.5)
    assert overlap[2]==overlap[3] and overlap[2]>overlap[0],overlap
    f=CentroidField();f.update(50,0);f.update(50,5)
    assert 0<f.position<5
    for _ in range(30):f.update(50,5)
    assert f.position>4.99
    assert f.update(0,0)==[0]*6
    print("Centroid fixtures passed: geometric power center, volume independence, continuous overlap, exact total brightness, position smoothing")

def test():
    # Scalar and constant-number fixtures only; no audio playback or storage.
    assert pcm_rms([0]*8)==0
    assert pcm_rms([8192,-8192]*4)==.25
    meter=VolumeMeter()
    assert meter.update(0)==[0]*6
    first=meter.update(.1875)
    assert 40<=first[0]<=50 and len(set(first))==1,first
    for _ in range(12):half=meter.update(.1875)
    assert half==[50]*6
    for _ in range(80):stable=meter.update(.1875)
    assert stable==half
    for _ in range(10):full=meter.update(.375)
    assert full==[100]*6
    assert meter.update(0)[0]<60
    for _ in range(15):silent=meter.update(0)
    assert silent==[0]*6
    assert compensation(1.,1.)==1.
    assert compensation(1.,.4)==1.
    assert compensation(.0852,1.)==compensation(.0852,.4)
    assert 11.7<compensation(.0852,1.)<11.8
    assert compensation(0,1.)==compensation(1,0)==compensation(1,1,True)==0
    assert compensation(1e-7,1.)==0
    def stream(app,raw=65536,db=None,muted=False,binary=None,corked=False):
        volume={"value":raw}
        if db is not None:volume["db"]=db
        return {"sink":9,"properties":{"application.name":app,"application.process.binary":binary},
                "volume":{"left":volume,"right":volume},"mute":muted,"corked":corked}
    spot=stream("Spotify",28835,"-21.39 dB")
    spotify_gain=selected_gain({"source":"spotify"},[spot],9)
    assert abs(spotify_gain-10**(-21.39/20))<1e-10
    assert abs(selected_gain({"source":"spotify"},[stream("Spotify",28835)],9)-(28835/65536)**3)<1e-10
    cfg={"source":"webcast","webcastGain":.041583852992577164}
    web=stream("Chromium")
    assert selected_gain(cfg,[web],9)==cfg["webcastGain"]
    assert abs(selected_gain(cfg,[stream("Chromium",49152)],9)-cfg["webcastGain"]*.75**3)<1e-10
    assert selected_gain(cfg,[spot],9)==spotify_gain
    assert selected_gain(cfg,[stream("Chromium",muted=True)],9)==0
    assert selected_gain(cfg,[stream("Chromium",corked=True)],9)==0
    assert selected_gain(cfg,[],9)==0
    radio_cfg={"source":"radio"}
    radio=stream("mpv",36700,"-15.11 dB")
    radio_gain=10**(-15.11/20)
    assert abs(selected_gain(radio_cfg,[radio],9)-radio_gain)<1e-10
    assert abs(selected_gain(radio_cfg,[stream("other",36700,"-15.11 dB",binary="mpv")],9)-radio_gain)<1e-10
    assert selected_gain(radio_cfg,[spot,radio],9)==radio_gain
    assert selected_gain(radio_cfg,[stream("mpv",muted=True)],9)==0
    assert selected_gain(radio_cfg,[stream("mpv",corked=True)],9)==0
    assert selected_gain({"source":"spotify"},[radio],9)==radio_gain
    assert selected_gain(cfg,[web,radio],9)==cfg["webcastGain"]
    for effective in (.0852,.041583852992577164,.421875,.000512):
        adjusted=VolumeMeter()
        level=.1875*effective
        for _ in range(18):lit=adjusted.update(level,gain=compensation(effective,.75))
        assert lit==[50]*6,(effective,lit)
        assert adjusted.update(level,gain=0)==[0]*6
    def mock(args,**kwargs):
        if args[-1]=="sinks":
            return json.dumps([{"name":"fixture","index":9,"volume":{"left":{"value":65536}},"mute":False}])
        return json.dumps([spot])
    got=metadata("fixture",mock,lambda:{"source":"spotify"})
    assert got==(spotify_gain,1.,False),got
    print("Fixed linear RMS fixtures passed: zero, stereo energy, immediate response, half/full brightness, stable level, release")

def run(seconds,centroid=False):
    if seconds is not None and not 1<=seconds<=600:raise ValueError("timed mode limited to 1-600 seconds")
    sink=subprocess.check_output(["pactl","get-default-sink"],text=True).strip()
    source=sink+".monitor"
    rows=subprocess.check_output(["pactl","list","short","sources"],text=True).splitlines()
    if not any(len(row.split())>1 and row.split()[1]==source for row in rows):raise RuntimeError("speaker monitor unavailable")
    initial_state=request("status")
    initial=initial_state.get("manual",initial_state["brightness"])
    meter=subprocess.Popen(["parec","--device="+source,"--rate=48000","--channels=2","--format=s16le","--raw","--latency-msec=25"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    cached=CachedVolume(sink);cached.worker.start()
    volume=AdaptiveVolumeMeter() if centroid else VolumeMeter();field=CentroidField() if centroid else None
    spectrum=StereoSpectrum() if centroid else None
    frame=bytearray();sent=0;high=[0]*6
    snapshot=LatestSpectrum("centroid" if centroid else "volume")
    deadline=time.monotonic()+seconds if seconds is not None else None
    try:
        while deadline is None or time.monotonic()<deadline:
            wait=.5 if deadline is None else min(.5,max(0,deadline-time.monotonic()))
            if not select.select([meter.stdout],[],[],wait)[0]:continue
            data=os.read(meter.stdout.fileno(),FRAME_BYTES*8)
            if not data:raise RuntimeError("speaker meter stopped")
            frame+=data
            if len(frame)<FRAME_BYTES:continue
            # If serial writes briefly lag, use the newest complete frame
            # instead of accumulating increasingly stale LED updates.
            consumed=len(frame)//FRAME_BYTES*FRAME_BYTES
            samples=array.array("h");samples.frombytes(frame[consumed-FRAME_BYTES:consumed])
            del frame[:consumed]
            rms=pcm_rms(samples);position=None
            values=volume.update(rms,gain=cached.gain)
            if field is not None and values[0]>0:
                position=spectrum.centroid(samples)
                values=field.update(values[0],position)
            del samples
            high=[max(a,b) for a,b in zip(high,values)]
            request("live",values);sent+=1
            snapshot.publish(values,visual_rms=rms,visual_centroid=position)
        print({"frames":sent,"peak_percent":high},flush=True)
    finally:
        snapshot.close()
        cached.stop.set()
        meter.terminate()
        try:meter.wait(timeout=2)
        except subprocess.TimeoutExpired:meter.kill();meter.wait()
        print("restored",request("live",initial),flush=True)
if __name__=="__main__":
    if sys.argv[1:]==["test"]:test();test_centroid()
    elif len(sys.argv)==2 or (len(sys.argv)==3 and sys.argv[2] in ("--centroid","--volume")):
        def stopped(signum,frame): raise KeyboardInterrupt()
        signal.signal(signal.SIGTERM,stopped)
        with open(os.path.expanduser("~/.pico-lights-spectrum.lock"),"a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:run(None if sys.argv[1]=="--persistent" else int(sys.argv[1]),centroid=not (len(sys.argv)==3 and sys.argv[2]=="--volume"))
            except KeyboardInterrupt:pass
    else:raise SystemExit("Usage: spectrum.py test | SECONDS [--centroid|--volume] | --persistent [--centroid|--volume]")

