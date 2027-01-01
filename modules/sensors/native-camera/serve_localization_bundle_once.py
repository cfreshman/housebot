"""Single exact file, single exact client pin, private bind, short lifetime. No arbitrary paths."""
import argparse,ssl,http.server,hashlib,time,os,json
from pathlib import Path
def main():
 p=argparse.ArgumentParser();p.add_argument("--bundle",required=True);p.add_argument("--job",required=True);p.add_argument("--bind",required=True);p.add_argument("--port",type=int,required=True);p.add_argument("--tls",required=True);a=p.parse_args()
 root=Path(__file__).resolve().parent/"offload-bundles";b=Path(a.bundle).resolve()
 if b.parent!=root.resolve() or b.name!=a.job+".zip" or len(a.job)!=32 or any(c not in "0123456789abcdef" for c in a.job):raise ValueError("exact job bundle required")
 size=b.stat().st_size
 if not 0<size<=16*1024*1024:raise ValueError("bundle size")
 tls=Path(a.tls);client=tls/"client.crt"
 pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(client.read_text())).hexdigest()
 ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.verify_mode=ssl.CERT_REQUIRED;ctx.load_verify_locations(str(client));ctx.load_cert_chain(str(tls/"server.crt"),str(tls/"server.key"))
 done=False
 class Handler(http.server.BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def do_GET(self):
   nonlocal done
   peer=self.connection.getpeercert(binary_form=True)
   if hashlib.sha256(peer).hexdigest()!=pin or self.path!=f"/v1/calibration/{a.job}/bundle":self.send_error(404);return
   if done:self.send_error(410);return
   self.send_response(200);self.send_header("Content-Type","application/zip");self.send_header("Content-Length",str(size));self.send_header("Cache-Control","no-store");self.end_headers()
   with b.open("rb") as f:
    while True:
     data=f.read(65536)
     if not data:break
     self.wfile.write(data)
   self.wfile.flush();done=True;print(json.dumps({"state":"bundle-delivered","jobId":a.job,"bytes":size}),flush=True)
 srv=http.server.HTTPServer((a.bind,a.port),Handler);srv.socket=ctx.wrap_socket(srv.socket,server_side=True);srv.timeout=3
 print(json.dumps({"state":"listening","port":a.port,"jobId":a.job}),flush=True)
 deadline=time.monotonic()+300
 try:
  while not done and time.monotonic()<deadline:srv.handle_request()
 finally:srv.server_close()
 if not done:print(json.dumps({"state":"expired-undelivered","jobId":a.job}),flush=True)
if __name__=="__main__":main()
