"""Owner-authorized durable local Pocket worker, outbound enrolled private mTLS only."""
import pathlib,subprocess,socket,time,os,hashlib,ssl,argparse,signal,threading,json
from pocket_transport import *
p=argparse.ArgumentParser();p.add_argument('--host',required=True);p.add_argument('--port',required=True,type=int);p.add_argument('--tls',required=True);p.add_argument('--local-port',type=int,default=17986);a=p.parse_args()
root=pathlib.Path(__file__).resolve().parent;cert=pathlib.Path(a.tls);local_port=a.local_port
stop=threading.Event();sock=None;server=None
def dying(*_):
 stop.set()
 if sock:terminate(sock)
signal.signal(signal.SIGTERM,dying);signal.signal(signal.SIGINT,dying)
def status(state):
 tmp=root/'status.tmp';tmp.write_text(json.dumps({'state':state,'at':int(time.time()*1000),'provider':'Pocket TTS Charles'}));tmp.replace(root/'status.json')
try:
 with socket.socket() as test:test.bind(('127.0.0.1',local_port))
 env=dict(os.environ);env.update({'HF_HUB_OFFLINE':'1','OMP_NUM_THREADS':'2','RAYON_NUM_THREADS':'2'})
 server=subprocess.Popen([str(root/'pocket-tts'),'serve','--host','127.0.0.1','--port',str(local_port),'--config',str(root/'config-local.yaml'),'--default-voice',str(root/'charles.safetensors')],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 for _ in range(100):
  if server.poll() is not None:raise RuntimeError("local TTS failed")
  try:
   with socket.create_connection(('127.0.0.1',local_port),timeout=.1):break
  except OSError:time.sleep(.1)
 else:raise RuntimeError("local TTS not ready")
 def watch():
  while not stop.wait(.2):
   if server.poll() is not None:
    dying();return
 threading.Thread(target=watch,daemon=True).start()
 cp=cert/'server.crt';pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cp.read_text())).hexdigest()
 ctx=tls_client(str(cert/'client.crt'),str(cert/'client.key'),str(cp))
 while not stop.is_set():
  try:
   raw=socket.create_connection((private_ip(a.host),a.port),timeout=5)
   sock=ctx.wrap_socket(raw,server_hostname=a.host);check_pin(sock,pin);sock.settimeout(None)
   status('connected');mac_worker(sock,lambda text:pocket_pcm(text,local_port,stop.is_set),stop.is_set)
  except (ValueError,OSError,RuntimeError):status('reconnecting')
  finally:
   if sock:terminate(sock);sock=None
  stop.wait(.5)
finally:
 status('stopped')
 if sock:terminate(sock)
 if server and server.poll() is None:
  server.terminate()
  try:server.wait(timeout=3)
  except subprocess.TimeoutExpired:server.kill();server.wait()

