"""Generated-loopback baseline mirrors current LocalUdpFanout sendto behavior only.
No existing ports, no real camera, no persistent capture. Uses exact TsClockProbe.
"""
from pathlib import Path
import sys,time,socket,threading,json,hashlib
root=Path(__file__).parent
sys.path.insert(0,str(root.parent.parent/"src/housebot/perception"))
from ts_clock_probe import TsClockProbe
raw=(root/'udp-fixture-original.ts').read_bytes()
dgrams=[raw[i:i+1316]for i in range(0,len(raw),1316)]
def sock():
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
 s.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,2*1024**2)
 s.bind(('127.0.0.1',0));return s
receivers=[sock(),sock()];ports=[s.getsockname()[1]for s in receivers]
assert not any(p in (8554,8555,18554,18555,19554,19555,19654,19655,19755)for p in ports)
stop=threading.Event();parts=[[],[]];source_probe=TsClockProbe('generated_direct_source')
out=[TsClockProbe('generated_direct_'+str(i))for i in range(2)]
def collect(i):
 s=receivers[i];s.settimeout(.15)
 while not stop.is_set():
  try:d,peer=s.recvfrom(65535)
  except socket.timeout:continue
  except OSError:break
  parts[i].append(d);out[i].ingest(d,time.monotonic_ns(),time.time_ns())
threads=[threading.Thread(target=collect,args=(i,),daemon=True)for i in range(2)]
for t in threads:t.start()
sender=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
start=time.monotonic()
try:
 for i,d in enumerate(dgrams):
  goal=start+2.0*i/len(dgrams)
  if goal>time.monotonic():time.sleep(goal-time.monotonic())
  mono=time.monotonic_ns();utc=time.time_ns()
  for port in ports:sender.sendto(d,('127.0.0.1',port))
  source_probe.ingest(d,mono,utc)
 time.sleep(.3)
finally:
 stop.set();sender.close()
 for s in receivers:s.close()
 for t in threads:t.join(timeout=1)
w={x['pts90k']:x['arrivalMonoNs']for x in source_probe.snapshot()['videoPTS']}
rows=[]
for i,p in enumerate(parts):
 d=sorted((x['arrivalMonoNs']-w[x['pts90k']])/1e6 for x in out[i].snapshot()['videoPTS']if x['pts90k']in w)
 s=lambda q:d[min(len(d)-1,int((len(d)-1)*q))]if d else None
 rows.append(dict(index=i,datagrams=len(p),exact_original_bytes=b''.join(p)==raw,exact_datagram_sequence=p==dgrams,pts_matches=len(d),
  delay_ms=dict(min=s(0),median=s(.5),p95=s(.95),max=s(1))))
result=dict(scope=__doc__,source_datagrams=len(dgrams),source_pts=len(w),branches=rows,elapsed_s=time.monotonic()-start)
(root/'direct-udp-tap-baseline-receipt.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
print(json.dumps(result,indent=2))
