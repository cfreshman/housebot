import argparse,hashlib,json,socket,ssl,struct,subprocess,time,urllib.request
from pathlib import Path
from datetime import datetime,timezone
def exact(sock,n):
 b=bytearray()
 while len(b)<n:
  a=sock.recv(n-len(b))
  if not a:raise EOFError()
  b.extend(a)
 return bytes(b)
def status(path,p,frames,dt):
 x={"id":p["source"],"protocol":"h264","rtspPort":19877,"whepPort":19878,"path":p["source"],"ready":False,"observedAt":datetime.now(timezone.utc).isoformat(),"framesReceived":frames,"receiveFps":frames/max(dt,.001),"width":1280,"height":720,"epoch":p["epoch"],"lastSequence":p["sequence"],"ptsValue":p["ptsValue"],"ptsTimescale":p["ptsTimescale"]}
 try:
  with urllib.request.urlopen("http://127.0.0.1:19880/v3/paths/get/"+p["source"],timeout=.2) as r:
   x["ready"]=json.load(r).get("ready") is True and frames>30
 except (OSError,ValueError):pass
 tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(x));tmp.replace(path)
def serve(a):
 cfg=json.loads(Path(a.config).read_text(encoding="utf-8-sig"))
 pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(cfg["clientCertificate"]).read_text())).hexdigest()
 ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.verify_mode=ssl.CERT_REQUIRED;ctx.load_verify_locations(cfg["clientCertificate"]);ctx.load_cert_chain(cfg["serverCertificate"],cfg["serverKey"])
 srv=socket.socket();srv.bind((cfg["bind"],19876));srv.listen(2)
 while True:
  raw,_=srv.accept();proc=None
  try:
   raw.settimeout(4)
   with ctx.wrap_socket(raw,server_side=True) as sock:
    if hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest()!=pin:raise ValueError("peer pin")
    epoch=None;last=-1;count=0;start=time.monotonic();prev=0
    while True:
     n,m=struct.unpack("!II",exact(sock,8))
     if not 0<n<4096 or not 0<m<350000:raise ValueError("packet size")
     p=json.loads(exact(sock,n));b=exact(sock,m)
     if p["source"]!=cfg["source"] or p["kind"]!="h264" or not b.startswith(b"\x00\x00\x00\x01"):raise ValueError("source or codec")
     if epoch!=p["epoch"] or p["sequence"]!=last+1:
      if proc:proc.terminate();proc.wait(timeout=3);proc=None
      if not p["key"]:continue
      epoch=p["epoch"];count=0;start=time.monotonic()
      proc=subprocess.Popen([a.ffmpeg,"-hide_banner","-loglevel","error","-fflags","+genpts","-probesize","32768","-analyzeduration","0","-r","30","-f","h264","-i","pipe:0","-an","-c:v","copy","-f","rtsp","-rtsp_transport","tcp","rtsp://127.0.0.1:19877/"+p["source"]],stdin=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=0x08000000)
     if not proc:continue
     proc.stdin.write(b);proc.stdin.flush();last=p["sequence"];count+=1
     if time.monotonic()-prev>1:
      status(Path(a.status),p,count,time.monotonic()-start);prev=time.monotonic()
  except (EOFError,OSError,ssl.SSLError,ValueError,KeyError,subprocess.SubprocessError) as exc:print(type(exc).__name__,flush=True)
  finally:
   raw.close()
   if proc:
    proc.terminate()
    try:proc.wait(timeout=3)
    except subprocess.TimeoutExpired:proc.kill()
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("--config",required=True);p.add_argument("--status",required=True);p.add_argument("--ffmpeg",required=True);serve(p.parse_args())

