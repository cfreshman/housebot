from health import *
from collections import Counter,defaultdict
cfg=read(O/'owner-paired-sensor-video-config.json')
start=read(R/'live-early.json')['publisher']['at']/1000
end=time.time()
out={}
def s(v):
 v=sorted(x for x in v if x is not None)
 return [v[len(v)//2],v[int(len(v)*.95)],max(v)]if v else []
with sqlite3.connect(Path(cfg['sourceDatabase']).as_uri()+'?mode=ro',uri=True,timeout=2)as d:
 for sid in [r[0]for r in d.execute('SELECT id FROM source WHERE kind="microphone" AND last>?',(start,))]:
  diag=d.execute("select received,json_extract(doc,'$.event'),json_extract(doc,'$.ackLatencyMs'),json_extract(doc,'$.pendingBatches'),json_extract(doc,'$.droppedFrames'),json_extract(doc,'$.capturedFrames'),json_extract(doc,'$.acceptedFrames'),json_extract(doc,'$.gapFrames'),json_extract(doc,'$.reason'),json_extract(doc,'$.pendingFrames'),json_extract(doc,'$.sampleRate') from diagnostic where kind='microphone' and source=? and received>=? order by received",(sid,start)).fetchall()
  out[sid[:13]]=diag
  for m in range(0,int(end-start)+1,180):
   w=[x for x in diag if m<=x[0]-start<m+180]
   if w:print(sid[:13],datetime.fromtimestamp(start+m).strftime('%H:%M'),s(x[2]for x in w),s(x[3] for x in w),sum(x[1]=='transport-error'for x in w),max(x[4]or 0 for x in w))
  print([(datetime.fromtimestamp(r[0]).strftime('%H:%M:%S'),r[1:5],r[8])for r in diag if r[1] not in ('media-ack','capture-reconnect')][-6:])
(R/'ack-window.json').write_text(json.dumps(out))

