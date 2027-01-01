#!/usr/bin/env python3
"""Rain-local durable timers. Fixed stdin protocol; no network listener."""
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import socket
import struct
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from pathlib import Path
from intercom_playback_duck import PlaybackReadyLease
from voice_playback_lock import playback_lock

ROOT=Path.home()/".local/state/turtle-hares-timers"
DING=Path.home()/"rain-timers/default-ding.wav"
TTS="/usr/bin/espeak-ng"
PLAY="/usr/bin/pw-play"
PACTL="/usr/bin/pactl"
JBL=re.compile(r"^bluez_output\.F8_5C_7E_80_99_25\.[0-9]+$")
MAX_AUDIO=6_000_000
MAX_DURATION=30
MAX_ACTIVE=60
MAX_TOTAL_AUDIO=32_000_000
MAX_INPUT=8_100_000
TIMER_LIMIT=7*86400
ALARM_LIMIT=366*86400
STALE_MS=24*3600*1000
SPEAK_STALE_MS=60*1000
STOCK_VOICE=re.compile(r"^[FM][1-5]$")
STOCK_SOCKET=Path(os.environ.get("XDG_RUNTIME_DIR","/run/user/"+str(getattr(os,"getuid",lambda:1000)())))/"th-rain-tts/voice.sock"
UUID=re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
def now():return int(time.time()*1000)
def valid_id(v):
    if not isinstance(v,str) or not UUID.fullmatch(v):raise ValueError("Use the returned timer UUID.")
    return v
def plain(v,limit):
    if (not isinstance(v,str) or not v.strip() or len(v)>limit
            or any(ord(c)<32 or ord(c)==127 for c in v)):
        raise ValueError("Use bounded plain text.")
    return v.strip()
def wav_bytes(b):
    if not isinstance(b,bytes) or len(b)<44 or len(b)>MAX_AUDIO or b[:4]!=b"RIFF" or b[8:12]!=b"WAVE":
        raise ValueError("Attach a PCM WAV up to 30 seconds.")
    try:
        with wave.open(io.BytesIO(b),"rb") as w:
            n,c,r,width=w.getnframes(),w.getnchannels(),w.getframerate(),w.getsampwidth()
            if (c not in (1,2) or width!=2 or not 8000<=r<=48000
                    or not 0<n<=r*MAX_DURATION or len(w.readframes(n))!=n*c*width):
                raise ValueError("Use mono/stereo PCM16 WAV up to 30 seconds.")
    except (wave.Error,EOFError,ValueError) as e:raise ValueError("Invalid or oversized WAV.") from e
    return b
def sound_data(v):
    if not isinstance(v,str) or len(v)>4*((MAX_AUDIO+2)//3):raise ValueError("Audio exceeds 6 MB.")
    try:b=base64.b64decode(v,validate=True)
    except ValueError as e:raise ValueError("Invalid attached audio.") from e
    return wav_bytes(b)

class Timers:
    def __init__(self,db,clock=now,tts_ready=lambda:os.path.isfile(TTS)):
        self.db=db;self.clock=clock;self.tts_ready=tts_ready
        db.row_factory=sqlite3.Row
        db.executescript("""
        PRAGMA busy_timeout=5000;
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS timers(
          id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
          due INTEGER NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL,
          status TEXT NOT NULL, sound TEXT NOT NULL, text TEXT, audio BLOB, result TEXT,
          started INTEGER, finished INTEGER);
        CREATE INDEX IF NOT EXISTS timers_due ON timers(status,due);
        CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, digest TEXT NOT NULL, result TEXT NOT NULL, at INTEGER NOT NULL);
        """)
    def shape(self,row):
        return dict(id=row["id"],name=row["name"],kind=row["kind"],dueAt=row["due"],
                    status=row["status"],sound=row["sound"],startedAt=row["started"],finishedAt=row["finished"],result=row["result"])
    def row(self,id):
        r=self.db.execute("SELECT * FROM timers WHERE id=?",(valid_id(id),)).fetchone()
        if not r:raise ValueError("Unknown timer. List timers for its exact id.")
        return r
    def pending(self,id):
        r=self.row(id)
        if r["status"]!="pending" or r["due"]<=self.clock():raise ValueError("This timer has already started or ended.")
        return r
    def list(self):
        r=self.db.execute("""SELECT * FROM timers ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'firing' THEN 1 ELSE 2 END,
           CASE WHEN status='pending' THEN due ELSE -updated END LIMIT 100""").fetchall()
        return dict(timers=[self.shape(i) for i in r],ttsAvailable=self.tts_ready(),supertonicAvailable=stock_ready())
    def request(self,msg):
        if type(msg) is not dict or "op" not in msg:raise ValueError("Invalid timer request.")
        if msg["op"]=="list":
            if set(msg)!={"op"}:raise ValueError("Invalid list request.")
            return self.list()
        rid=valid_id(msg.get("id"))
        # Exact replay of a request is safe even if its previous ACK was lost.
        digest=hashlib.sha256(json.dumps(msg,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            old=self.db.execute("SELECT digest,result FROM requests WHERE id=?",(rid,)).fetchone()
            if old:
                if old["digest"]!=digest:raise ValueError("Request ID already used with different arguments.")
                result=json.loads(old["result"])
            else:
                result=self.change(msg)
                self.db.execute("INSERT INTO requests VALUES(?,?,?,?)",(rid,digest,json.dumps(result),self.clock()))
            self.db.execute("COMMIT")
            return result
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
    def change(self,m):
        op=m["op"];rid=m["id"];at=self.clock()
        if op in ("timer","alarm","speak"):
            if self.db.execute("SELECT COUNT(*) FROM timers WHERE status IN ('pending','firing')").fetchone()[0]>=MAX_ACTIVE:
                raise ValueError("Too many active timers. Cancel an old one first.")
            sound="default";text=None;audio=None
            if op=="timer":
                if set(m)!={"op","id","name","seconds"}:raise ValueError("Invalid timer fields.")
                n=m.get("seconds")
                if type(n) is not int or not 1<=n<=TIMER_LIMIT:raise ValueError("Timer must be 1 second to 7 days.")
                name=plain(m["name"],100);due=at+n*1000
            elif op=="alarm":
                if set(m)!={"op","id","name","dueAt"}:raise ValueError("Invalid alarm fields.")
                due=m.get("dueAt")
                if type(due) is not int or not at<due<=at+ALARM_LIMIT*1000:raise ValueError("Choose a future time within one year.")
                name=plain(m["name"],100)
            else:
                intercom=m.get("route")=="housebot-intercom"
                managed=m.get("route")=="housebot-voice" or intercom
                if "route" in m:
                    if not managed or set(m)!={"op","id","text","voice","route"}:raise ValueError("Invalid managed voice fields.")
                    m={k:v for k,v in m.items() if k!="route"}
                if set(m)=={"op","id","text"}:
                    if not self.tts_ready():raise ValueError("Rain local TTS is unavailable (espeak-ng required).")
                    text=plain(m["text"],220);sound="tts"
                elif set(m)=={"op","id","text","voice"}:
                    voice=m.get("voice")
                    if not isinstance(voice,str) or not STOCK_VOICE.fullmatch(voice):raise ValueError("Use a standard stock voice F1ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“F5 or M1ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“M5.")
                    if not stock_ready():raise ValueError("Rain Supertonic speech is unavailable; builtin eSpeak remains available explicitly.")
                    text=plain(m["text"],220);sound="supertonic:"+voice
                elif set(m)=={"op","id","audio"}:
                    audio=sound_data(m["audio"]);sound="audio"
                    other=self.db.execute("SELECT COALESCE(SUM(LENGTH(audio)),0) FROM timers").fetchone()[0]
                    if other+len(audio)>MAX_TOTAL_AUDIO:raise ValueError("Rain speech storage is full.")
                else:raise ValueError("Invalid speech fields.")
                if intercom:sound="managed-intercom:"+sound
                elif managed:sound="managed:"+sound
                name="Speak";due=at
            self.db.execute("INSERT INTO timers(id,name,kind,due,created,updated,status,sound,text,audio) VALUES(?,?,?,?,?,?,'pending',?,?,?)",
                            (rid,name,op,due,at,at,sound,text,audio))
            return dict(timer=self.shape(self.row(rid)),queued=True)
        if op=="cancel_speech":
            if set(m)!={"op","id","timerId"}:raise ValueError("Invalid speech cancellation fields.")
            row=self.row(m.get("timerId"))
            if row["kind"]!="speak":raise ValueError("Only the exact conversation speech can be interrupted.")
            if row["status"]=="pending":
                self.db.execute("UPDATE timers SET status='cancelled',audio=NULL,text=NULL,updated=?,finished=?,result='Interrupted before delivery' WHERE id=? AND status='pending'",(at,at,row["id"]))
            elif row["status"]=="firing":
                self.db.execute("UPDATE timers SET status='cancel_requested',updated=? WHERE id=? AND status='firing'",(at,row["id"]))
            return dict(timer=self.shape(self.row(row["id"])))
        if op not in ("cancel","rename","sound"):raise ValueError("Unknown timer operation.")
        row=self.pending(m.get("timerId"));target=row["id"]
        if op=="cancel":
            if set(m)!={"op","id","timerId"}:raise ValueError("Invalid cancel fields.")
            self.db.execute("UPDATE timers SET status='cancelled',audio=NULL,text=NULL,updated=?,finished=? WHERE id=?",(at,at,target))
        elif op=="rename":
            if set(m)!={"op","id","timerId","name"}:raise ValueError("Invalid rename fields.")
            self.db.execute("UPDATE timers SET name=?,updated=? WHERE id=?",(plain(m["name"],100),at,target))
        else:
            mode=m.get("mode")
            if row["kind"]=="speak":raise ValueError("Use timers or alarms for sound updates.")
            text=None;audio=None
            if mode=="default" and set(m)=={"op","id","timerId","mode"}:pass
            elif mode=="tts" and set(m)=={"op","id","timerId","mode","text"}:text=plain(m["text"],220)
            elif mode=="audio" and set(m)=={"op","id","timerId","mode","audio"}:
                audio=sound_data(m["audio"])
                # Total retained sound space is bounded on the small Pi.
                other=self.db.execute("SELECT COALESCE(SUM(LENGTH(audio)),0) FROM timers WHERE id!=?",(target,)).fetchone()[0]
                if other+len(audio)>MAX_TOTAL_AUDIO:raise ValueError("Rain timer sound storage is full.")
            else:raise ValueError("Choose default, tts text or attached audio.")
            # Deadline may have elapsed while validating the payload.
            self.pending(target)
            self.db.execute("UPDATE timers SET sound=?,text=?,audio=?,updated=? WHERE id=?",(mode,text,audio,at,target))
        return dict(timer=self.shape(self.row(target)),ttsAvailable=self.tts_ready())
    def recover(self):
        # Physical audio cannot be atomically committed with SQLite. Never
        # replay an interrupted claim: it may already have sounded.
        at=self.clock()
        self.db.execute("UPDATE timers SET status='uncertain',result='Delivery interrupted; not replayed',finished=?,updated=?,audio=NULL,text=NULL WHERE status IN ('firing','cancel_requested')",(at,at))
    def claim(self):
        at=self.clock()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("UPDATE timers SET status='missed',result='Rain was unavailable for more than 24 hours',finished=?,updated=?,audio=NULL,text=NULL WHERE status='pending' AND due<?",(at,at,at-STALE_MS))
            self.db.execute("UPDATE timers SET status='missed',result='Speech request expired; not replayed',finished=?,updated=?,audio=NULL,text=NULL WHERE kind='speak' AND status='pending' AND due<?",(at,at,at-SPEAK_STALE_MS))
            row=self.db.execute("SELECT * FROM timers WHERE status='pending' AND due<=? ORDER BY due,created,id LIMIT 1",(at,)).fetchone()
            if row:self.db.execute("UPDATE timers SET status='firing',started=?,updated=? WHERE id=?",(at,at,row["id"]))
            self.db.execute("COMMIT")
            return dict(row) if row else None
        except BaseException:
            self.db.execute("ROLLBACK");raise
    def tick(self,announce):
        row=self.claim()
        if not row:return False
        mode="failed";message=""
        try:
            message=announce(row)
            mode="fired"
        except SpeechInterrupted:
            mode="cancelled";message="Speech interrupted"
        except RuntimeError as e:
            message=str(e)[:100] if str(e) in ("JBL speaker unavailable","JBL speaker is muted","JBL speaker volume is zero","Local TTS unavailable") else "Speaker unavailable; announcement failed"
        except Exception:
            message="Speaker unavailable; announcement failed"
        at=self.clock()
        self.db.execute("UPDATE timers SET status=?,result=?,finished=?,updated=?,audio=NULL,text=NULL WHERE id=? AND status IN ('firing','cancel_requested')",(mode,message,at,at,row["id"]))
        return True

class SpeechInterrupted(Exception):pass

def voice_target(rows,physical,run,route_state=Path.home()/".housebot-group-routing.json"):
    """Select only a verified typed voice origin while a group is live.
    Existing physical fallback remains when group inactive; never silently use
    the combined program bus (it will be ducked).
    """
    names={r.split()[1] for r in rows if len(r.split())>1}
    default=run([PACTL,"get-default-sink"],check=True,timeout=3,capture_output=True,text=True).stdout.strip()
    if "housebot_origin" not in names and default!="housebot_origin":return physical
    if default not in ("housebot_origin",physical):raise RuntimeError("Managed voice group route unavailable")
    try:state=json.loads(route_state.read_text())
    except (OSError,ValueError):raise RuntimeError("Managed voice group route unavailable")
    # Program may be intentionally direct on the exact physical sink while
    # the independent managed voice bus and renderer remain group-enrolled.
    if default==physical and state.get("program_route")!="direct":raise RuntimeError("Managed voice group route unavailable")
    if default=="housebot_origin" and state.get("program_route")=="direct":raise RuntimeError("Managed voice group route unavailable")
    if state.get("physical")!=physical or state.get("voice_sink")!="housebot_voice" or state.get("voiceOriginVerified") is not True or "housebot_voice" not in names:
        raise RuntimeError("Managed voice group route unavailable")
    actual=json.loads(run([PACTL,"-f","json","list","sink-inputs"],check=True,timeout=3,capture_output=True,text=True).stdout)
    expected={str(x)for x in state.get("renderer_inputs",[])}
    sink_index=next((r.split()[0]for r in rows if len(r.split())>1 and r.split()[1]==physical),None)
    proof=[x for x in actual if str(x.get("index")) in expected and str(x.get("properties",{}).get("application.process.id"))==str(state.get("renderer_pid")) and x.get("properties",{}).get("application.name")=="Housebot Group Renderer" and str(x.get("sink"))==sink_index]
    if not expected or {str(x["index"]) for x in proof}!=expected:raise RuntimeError("Managed voice group route unavailable")
    return "housebot_voice"
def play(b,run=subprocess.run,gain=.15,cancelled=None,popen=subprocess.Popen,managed_voice=False,route_state=Path.home()/".housebot-group-routing.json",before_start=None):
    if gain != .15:raise ValueError("Invalid output gain")
    data=wav_bytes(b)
    # Fixed Bluetooth identity verified on Rain: JBL Flip 6. Never silently
    # redirect a timer to another room if this speaker disconnects.
    rows=run([PACTL,"list","short","sinks"],check=True,timeout=3,capture_output=True,text=True).stdout.splitlines()
    targets=[r.split()[1] for r in rows if len(r.split())>1 and JBL.fullmatch(r.split()[1])]
    if len(targets)!=1:raise RuntimeError("JBL speaker unavailable")
    target=voice_target(rows,targets[0],run,route_state) if managed_voice else targets[0]
    muted=run([PACTL,"get-sink-mute",target],check=True,timeout=3,capture_output=True,text=True).stdout.strip()
    if muted!="Mute: no":raise RuntimeError("JBL speaker is muted")
    volume=run([PACTL,"get-sink-volume",target],check=True,timeout=3,capture_output=True,text=True).stdout
    values=[int(v) for v in re.findall(r"(\d+)%",volume)]
    if not values or not any(values):raise RuntimeError("JBL speaker volume is zero")
    # Mix a modest Notification-role stream without changing system volume,
    # Spotify, mute, or visualizer; do not reconnect to another node.
    with tempfile.TemporaryDirectory(prefix="th-timer-") as d:
        p=Path(d)/"clip.wav";p.write_bytes(data)
        properties='{ node.dont-fallback = true node.dont-reconnect = true application.name = "Housebot Managed Voice" }' if managed_voice else "{ node.dont-fallback = true node.dont-reconnect = true }"
        command=[PLAY,"--target="+target,"--media-role=Notification","--volume="+str(gain),"-P",properties,str(p)]
        if cancelled is None:
            run(command,check=True,timeout=40,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        else:
            if cancelled():raise SpeechInterrupted()
            if before_start is not None:before_start()
            child=popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            deadline=time.monotonic()+40
            try:
                while child.poll() is None:
                    if cancelled():raise SpeechInterrupted()
                    if time.monotonic()>=deadline:raise subprocess.TimeoutExpired(command,40)
                    time.sleep(.04)
                if child.returncode:raise RuntimeError("Speaker unavailable")
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=1)
                    except subprocess.TimeoutExpired:child.kill();child.wait(timeout=1)
def speech(text,run=subprocess.run):
    text=plain(text,220)
    if not os.path.isfile(TTS):raise RuntimeError("Local TTS unavailable")
    with tempfile.TemporaryDirectory(prefix="th-tts-") as d:
        p=Path(d)/"voice.wav"
        run([TTS,"-v","en-us","-s","165","-w",str(p),"--stdin"],input=text.encode("utf8"),check=True,timeout=12,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if p.stat().st_size>MAX_AUDIO:raise ValueError("Speech too long")
        return wav_bytes(p.read_bytes())
def stock_ready(path=STOCK_SOCKET):
    try:return stat.S_ISSOCK(path.stat().st_mode)
    except OSError:return False

def stock_speech(text,voice,path=STOCK_SOCKET):
    if not isinstance(voice,str) or not STOCK_VOICE.fullmatch(voice):raise ValueError("Invalid stock voice.")
    body=json.dumps({"text":plain(text,220),"voice":voice},ensure_ascii=False).encode()+b"\n"
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(40)
        client.connect(str(path));client.sendall(body)
        with client.makefile("rb") as stream:
            head=stream.read(4)
            if len(head)!=4:raise RuntimeError("Rain Supertonic unavailable")
            length=struct.unpack("!I",head)[0]
            if not 44<=length<=MAX_AUDIO:raise RuntimeError("Rain Supertonic render failed")
            data=stream.read(length)
            if len(data)!=length:raise RuntimeError("Rain Supertonic interrupted")
            return wav_bytes(data)

def notifier(*,ding=lambda:wav_bytes(DING.read_bytes()),tts=speech,stock=stock_speech,output=None,sleep=time.sleep):
    def announce(row):
        deliver=output if output is not None else lambda b:play(b,gain=.15)
        mode=row["sound"]
        if mode!="default":
            try:
                data=wav_bytes(row["audio"]) if mode=="audio" else stock(row["text"],mode.split(":",1)[1]) if mode.startswith("supertonic:") else tts(row["text"])
                deliver(data)
                return mode+" announcement delivered"
            except Exception:
                if row["kind"]=="speak":raise
                # Does not retry a possibly played custom clip. Use the default
                # only on generation/validation failure, not playback failure.
                if "data" in locals():raise
                mode="default fallback"
        # Plain stock nonmusical sound. Four bounded rings per current owner preference.
        data=ding()
        count=4
        for i in range(count):
            if i:sleep(.4)
            deliver(data)
        return mode+" ringer delivered"
    return announce

def open_timers():
    os.umask(0o077);ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    return Timers(sqlite3.connect(ROOT/"timers.sqlite",isolation_level=None,timeout=5))

def main():
    if sys.argv[1:]==["request"]:
        raw=sys.stdin.buffer.read(MAX_INPUT+1)
        if len(raw)>MAX_INPUT:raise SystemExit("Request too large")
        store=open_timers()
        try:
            request=json.loads(raw)
            if type(request) is not dict:raise ValueError("Invalid timer request.")
            active=subprocess.run(["/usr/bin/systemctl","--user","is-active","--quiet","turtle-hares-timers.service"],timeout=3).returncode==0
            if request.get("op") in ("timer","alarm","speak") and not active:
                raise ValueError("Rain timer scheduler is not running.")
            answer=store.request(request)
            answer["schedulerRunning"]=active
            print(json.dumps(answer,ensure_ascii=False))
        except (ValueError,TypeError,KeyError,sqlite3.Error,subprocess.SubprocessError) as e:
            print(json.dumps({"error":str(e)[:200]}))
        return
    if sys.argv[1:]!=["serve"]:raise SystemExit("Usage: timers.py request | serve")
    import fcntl
    store=open_timers()
    with (ROOT/"scheduler.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        store.recover()
        normal=notifier()
        def announce(row):
            if row["kind"]!="speak":return normal(row)
            cancelled=lambda:store.row(row["id"])["status"]=="cancel_requested"
            if cancelled():raise SpeechInterrupted()
            mode=row["sound"]
            intercom=mode.startswith("managed-intercom:")
            managed=intercom or mode.startswith("managed:")
            if intercom:mode=mode[len("managed-intercom:"):]
            elif managed:mode=mode[len("managed:"):]
            data=wav_bytes(row["audio"]) if mode=="audio" else stock_speech(row["text"],mode.split(":",1)[1]) if mode.startswith("supertonic:") else speech(row["text"])
            lease=PlaybackReadyLease() if intercom else None
            delivered=False
            try:
                with playback_lock(wait_s=30,cancelled=cancelled):
                    play(data,gain=.15,cancelled=cancelled,managed_voice=managed,before_start=lease.start if lease else None)
                delivered=True
            finally:
                if lease:lease.finish(delivered)
            return ("managed voice: " if managed else "")+mode+" announcement delivered"
        while True:
            try:
                if not store.tick(announce):time.sleep(.20)
            except sqlite3.Error:time.sleep(1)

if __name__=="__main__": main()



