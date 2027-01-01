from health import *
from urllib.request import urlopen
start=time.monotonic()
with open(R/sys.argv[1],'x')as stream:
 while time.monotonic()-start<float(sys.argv[2]):
  try:
   s=sample()
   reg=read(state/'kiosk-surface.json')
   if reg.get('ready')and reg.get('path'):
    with urlopen('http://127.0.0.1:19924/v3/paths/get/'+reg['path'],timeout=2) as wire:
     w=json.load(wire);s.update(readers=len(w.get('readers',[])),streamReady=w.get('ready'),sent=w.get('bytesSent'))
   stream.write(json.dumps(s)+'\n');stream.flush()
  except Exception as e:
   stream.write(json.dumps(dict(error=type(e).__name__,at=time.time()))+'\n');stream.flush()
  time.sleep(1.5)

