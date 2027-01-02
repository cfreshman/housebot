import json,sys,tempfile,threading,time
from pathlib import Path
sys.path.insert(0,sys.argv[4])
import server as m
# Real Kiosk server + real web entrypoint; neutral playback receipt and inert
# numeric feature values. No real provider, camera, audio, queue scanner.
m.THREE=Path(sys.argv[1]);m.MUSIC=Path(sys.argv[2]);m.MEDIA_PRESENTER=Path(sys.argv[3]);m.features=lambda:{'playing':False,'bands':[0]*6}
with tempfile.TemporaryDirectory() as tmp:
 app=m.App(Path(tmp)/'queue.json',0);http=m.ThreadingHTTPServer(('127.0.0.1',0),m.handler(app));app.port=http.server_port
 thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();print(json.dumps({'port':app.port}),flush=True)
 for line in sys.stdin:
  cmd=line.strip();at=m.NOW();value={'state':'playing','title':'Neutral Song','artist':'Neutral Artist','art':'https://fixture-art.invalid/cover.svg','source':'spotify'}
  if cmd=='paused':value['state']='paused'
  if cmd=='none':value['title']=''
  if cmd=='blank':value['title']='Other neutral track';value['art']=''
  if cmd=='invalid':value['title']='Neutral webcast';value['source']='webcast';value['metadataState']='stale'
  if cmd=='broken':value['title']='Neutral unavailable cover';value['art']='https://fixture-art.invalid/broken.svg'
  if cmd=='long':value['title']='A long neutral title '*25
  if cmd=='stale':app.now_playing.clock=lambda:at+35000
  else:app.now_playing.clock=m.NOW
  if cmd=='quit':break
  if cmd!='stale':app.now_playing.accept({'at':at,'value':value,'error':False})
  print(json.dumps({'ack':cmd}),flush=True)
 http.shutdown();http.server_close();thread.join()
