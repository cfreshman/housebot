"""Bounded isolated WebCodecs native H264 browser measurement. No recording."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import av,struct,time,json
ROOT=Path(__file__).parent
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path.startswith("/sample?"):
   self.send_response(200);self.send_header("Content-Type","application/octet-stream");self.send_header("Cache-Control","no-store");self.send_header("Connection","close");self.end_headers()
   x=None
   try:
    x=av.open("rtsp://127.0.0.1:18556/housebot-webcam-direct-living",options={"rtsp_transport":"tcp","timeout":"6000000"})
    v=x.streams.video[0];start=time.monotonic();anchor=None;n=0;self.wfile.flush()
    for p in x.demux(v):
     if p.pts is None or not p.size:continue
     if anchor is None:
      if not p.is_keyframe:continue
      anchor=p.pts
     b=bytes(p);us=round((p.pts-anchor)*float(v.time_base)*1e6)
     self.wfile.write(struct.pack(">IqB",len(b),us,int(p.is_keyframe))+b);self.wfile.flush();n+=1
     if time.monotonic()-start>=10:break
    print(json.dumps({"packets":n,"seconds":time.monotonic()-start}),flush=True)
   except (BrokenPipeError,ConnectionResetError):pass
   finally:
    if x:x.close()
   self.close_connection=True
  elif self.path.startswith("/"):
   b=(ROOT/"native-webcodecs.html").read_bytes();self.send_response(200);self.send_header("Content-Type","text/html");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
 def log_message(self,*args):pass
ThreadingHTTPServer(("127.0.0.1",18991),Handler).serve_forever()
