"""Owner-resident Pocket TTS broker. Private mTLS worker + authenticated loopback API.
No arbitrary source, voice, endpoint, command, guest access, microphone or raw archive.
Production operator supplies the existing approved fixed Rain sender path.
"""
import argparse,hashlib,hmac,http.server,json,pathlib,queue,re,secrets,signal,socket,ssl,sqlite3,struct,subprocess,threading,time
from pocket_transport import *
UUID=re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
SYNTHETIC="This is a synthetic streaming service readiness check. No speaker playback."
class State:
 def __init__(self,args):
  self.args=args;self.lock=threading.Lock();self.owner=None;self.busy=False;self.cancelled=None;self.rid=None;self.verified_at=None
  self.db=sqlite3.connect(args.journal,check_same_thread=False);self.db.execute("CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY,state TEXT NOT NULL,started INTEGER NOT NULL,updated INTEGER NOT NULL)")
  self.db.execute("UPDATE requests SET state='unconfirmed',updated=? WHERE state='running'",(int(time.time()*1000),));self.db.commit()
 def journal(self,rid,state,started):
  with self.lock:
   self.db.execute("INSERT INTO requests VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,started=excluded.started,updated=excluded.updated",(rid,state,int(started),int(time.time()*1000)));self.db.commit()
 def set_owner(self,o):
  with self.lock:
   if self.busy:o.close();return
   if self.owner:self.owner.close()
   self.owner=o;self.verified_at=int(time.time()*1000)
 def state(self):
  with self.lock:return {"workerConnected":bool(self.owner and not self.owner.closed),"busy":self.busy,"verifiedAt":self.verified_at,"provider":"Pocket TTS Charles"}
 def cancel(self,rid):
  with self.lock:
   if not self.busy or rid!=self.rid:return False
   self.cancelled.set()
   if self.owner:self.owner.close()
   return True
 def speak(self,rid,text,route,verify=False):
  if not UUID.fullmatch(rid) or not isinstance(text,str) or not text.strip() or len(text)>220 or any(ord(c)<32 or ord(c)==127 for c in text) or route not in ("housebot-voice","housebot-intercom"):raise ValueError("invalid speech request")
  with self.lock:
   prior=self.db.execute("SELECT state,started FROM requests WHERE id=?",(rid,)).fetchone()
   if prior:return {"state":prior[0],"started":bool(prior[1]),"prior":True}
   if self.busy or not self.owner or self.owner.closed:return {"state":"unavailable","started":False}
   self.busy=True;self.rid=rid;self.cancelled=threading.Event();cancel=self.cancelled
   owner=self.owner
  rain=None;started=False;stop_watch=threading.Event();began=time.monotonic();first_box=None;result={"state":"unconfirmed","started":False}
  try:
   self.journal(rid,"running",False)
   # The path and approved command are fixed by deployment, never request input.
   command=self.args.rain_verify_command if verify else self.args.rain_intercom_command if route=="housebot-intercom" else self.args.rain_voice_command
   if verify and "--verify-only" not in command:raise RuntimeError("verify command misconfigured")
   if not verify and "--verify-only" in command:raise RuntimeError("speaker command misconfigured")
   rain=subprocess.Popen([self.args.ssh,"-o","BatchMode=yes","-o","ConnectTimeout=5","-o","StrictHostKeyChecking=yes",self.args.rain_target,command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
   q=queue.Queue()
   def receive():
    for line in rain.stdout:
     try:q.put((time.monotonic(),json.loads(line)))
     except Exception:q.put((time.monotonic(),{"state":"unexpected"}))
   threading.Thread(target=receive,daemon=True).start()
   def watch():
    while not stop_watch.wait(.02):
     if cancel.is_set():
      owner.close()
      if rain.poll() is None:rain.terminate()
      return
   threading.Thread(target=watch,daemon=True).start()
   ready_at,ready=q.get(timeout=8)
   if ready.get("state")!="ready" or ready.get("rate")!=24000 or ready.get("channels")!=1 or ready.get("format")!="s16le" or cancel.is_set():raise RuntimeError("Rain speaker not ready")
   digest=hashlib.sha256();samples=0
   def sink(pcm):
    nonlocal samples,started,first_box
    if cancel.is_set():raise Cancelled()
    if first_box is None:first_box=time.monotonic()
    if not started:
     # Durable uncertain-send barrier before sending first PCM. A crash can never
     # incorrectly yield safe fallback after bytes may have been submitted.
     self.journal(rid,"running",True);started=True
    rain.stdin.write(struct.pack("!I",len(pcm))+pcm);rain.stdin.flush();samples+=len(pcm)//2;digest.update(pcm)
   model_start=time.monotonic();count=owner.speak(text,sink,cancel.is_set)
   if cancel.is_set() or count!=samples or not samples:raise RuntimeError("PCM transfer not complete")
   rain.stdin.write(b"\0\0\0\0");rain.stdin.flush();rain.stdin.close()
   first_at,first=q.get(timeout=8)
   if verify:
    if first.get("state")!="first-pcm-verified":raise RuntimeError("verify first PCM absent")
    end_at,end=q.get(timeout=10)
    if end.get("state")!="verified-no-playback" or end.get("pcmSha256")!=digest.hexdigest() or end.get("samples")!=count:raise RuntimeError("verification missing")
   else:
    if first.get("state")!="first-pcm-submitted":raise RuntimeError("playback receipt missing")
    end_at,end=q.get(timeout=45)
    if end.get("state")!="delivered" or end.get("samples")!=count:raise RuntimeError("playback not confirmed")
   if rain.wait(timeout=5)!=0:raise RuntimeError("sink exit uncertain")
   result={"state":"verified" if verify else "delivered","started":True,"samples":count,"provider":"Pocket TTS Charles","timingMs":{"rainReady":round((ready_at-began)*1000,1),"boxFirstPcmAfterReady":round((first_box-model_start)*1000,1),"rainFirstAckAfterReady":round((first_at-model_start)*1000,1),"rainFirstAckTotal":round((first_at-began)*1000,1),"rainEndAckTotal":round((end_at-began)*1000,1)}}
   self.journal(rid,result["state"],True);return result
  except Exception:
   state="cancelled" if cancel.is_set() else "unconfirmed" if started else "unavailable"
   self.journal(rid,state,started);return {"state":state,"started":started,"provider":"Pocket TTS Charles"}
  finally:
   stop_watch.set()
   if rain and rain.poll() is None:
    rain.terminate()
    try:rain.wait(timeout=2)
    except subprocess.TimeoutExpired:rain.kill();rain.wait()
   with self.lock:self.busy=False;self.rid=None;self.cancelled=None
 def close(self):
  with self.lock:
   if self.cancelled:self.cancelled.set()
   if self.owner:self.owner.close()
def main():
 p=argparse.ArgumentParser()
 for k in ("bind","tls","token-file","journal","ssh","rain-target","rain-verify-command","rain-voice-command","rain-intercom-command"):p.add_argument("--"+k,required=True)
 p.add_argument("--port",type=int,required=True);p.add_argument("--local-port",type=int,required=True);a=p.parse_args()
 # Token must be provided through a pre-created owner-local ACL-verified file.
 token=pathlib.Path(a.token_file).read_text(encoding="utf-8-sig").strip()
 if len(token)<40:raise RuntimeError("owner-local token missing")
 cert=pathlib.Path(a.tls);pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert((cert/"client.crt").read_text())).hexdigest()
 ctx=tls_server(str(cert/"server.crt"),str(cert/"server.key"),str(cert/"client.crt"));state=State(a);listener=socket.socket();listener.bind((private_ip(a.bind),a.port));listener.listen(1);listener.settimeout(1)
 stopping=threading.Event()
 def accept():
  while not stopping.is_set():
   try:state.set_owner(accept_worker(listener,ctx,pin))
   except (OSError,ValueError,EOFError):pass
 threading.Thread(target=accept,daemon=True).start()
 class Handler(http.server.BaseHTTPRequestHandler):
  def log_message(self,*args):pass # never log private speech/token
  def respond(self,code,data):
   raw=json.dumps(data,separators=(",",":")).encode();self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.send_header("Connection","close");self.end_headers();self.wfile.write(raw)
  def authorized(self):return self.client_address[0]=="127.0.0.1" and hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+token)
  def do_GET(self):
   if not self.authorized():return self.respond(403,{"error":"owner required"})
   if self.path!="/v1/status":return self.respond(404,{"error":"unknown"})
   self.respond(200,state.state())
  def do_POST(self):
   if not self.authorized():return self.respond(403,{"error":"owner required"})
   try:
    n=int(self.headers.get("Content-Length","0"))
    if not 0<n<=4096:raise ValueError()
    data=json.loads(self.rfile.read(n))
    if not isinstance(data,dict):raise ValueError()
    if self.path=="/v1/cancel" and set(data)=={"id"}:return self.respond(200,{"cancelled":state.cancel(data["id"])})
    if self.path=="/v1/verify" and set(data)=={"id"}:return self.respond(200,state.speak(data["id"],SYNTHETIC,"housebot-voice",True))
    if self.path!="/v1/speak" or set(data)!={"id","text","route"}:raise ValueError()
    self.respond(200,state.speak(data["id"],data["text"],data["route"]))
   except Exception:self.respond(400,{"error":"invalid request"})
 server=http.server.ThreadingHTTPServer(("127.0.0.1",a.local_port),Handler)
 try:server.serve_forever()
 finally:
  stopping.set();listener.close();state.close();server.server_close()
if __name__=="__main__":main()

