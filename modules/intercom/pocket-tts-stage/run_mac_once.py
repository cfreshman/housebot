"""Finite actual owner-enrolled transport fixture. Only synthetic owner verify job."""
import pathlib,subprocess,socket,time,os,hashlib,ssl,argparse,signal
from pocket_transport import *
p=argparse.ArgumentParser();p.add_argument('--host',required=True);p.add_argument('--port',required=True,type=int);p.add_argument('--tls',required=True);a=p.parse_args()
root=pathlib.Path(__file__).resolve().parent;cert=pathlib.Path(a.tls);local_port=17986
with socket.socket() as test:test.bind(('127.0.0.1',local_port))
server=None;sock=None
signal.alarm(40)
try:
 with (root/'owner-verify-process.log').open('wb') as l:
  env=dict(os.environ);env.update({'HF_HUB_OFFLINE':'1','OMP_NUM_THREADS':'2','RAYON_NUM_THREADS':'2'})
  server=subprocess.Popen([str(root/'pocket-tts'),'serve','--host','127.0.0.1','--port',str(local_port),'--config',str(root/'config-local.yaml'),'--default-voice',str(root/'charles.safetensors')],cwd=root,env=env,stdout=l,stderr=l)
  for _ in range(100):
   if server.poll() is not None:raise RuntimeError("fixture TTS failed")
   try:
    with socket.create_connection(('127.0.0.1',local_port),timeout=.1):break
   except OSError:time.sleep(.1)
  else:raise RuntimeError("fixture TTS not ready")
  certpath=cert/'server.crt';pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(certpath.read_text())).hexdigest()
  ctx=tls_client(str(cert/'client.crt'),str(cert/'client.key'),str(certpath))
  raw=socket.create_connection((private_ip(a.host),a.port),timeout=5)
  sock=ctx.wrap_socket(raw,server_hostname=a.host);check_pin(sock,pin);sock.settimeout(15)
  print('BOX_PEER_VERIFIED',flush=True)
  mac_worker(sock,lambda text:pocket_pcm(text,local_port));print('ONE_SHOT_WORKER_CLOSED',flush=True)
finally:
 if sock:terminate(sock)
 if server and server.poll() is None:
  server.terminate()
  try:server.wait(timeout=3)
  except subprocess.TimeoutExpired:server.kill();server.wait()
 signal.alarm(0)

