"""Preparation/measurement only. No camera commands or server launch."""
import argparse,ipaddress,json,socket,subprocess,statistics as st,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];STATE=ROOT/'state'
def prepare(s,out):
 p=json.loads((STATE/f'camera-recovery-{s}-profile.json').read_text())
 cfg=json.loads((STATE/p['config']).read_text());camera=str(ipaddress.ip_address(cfg['ip']))
 assert ipaddress.ip_address(camera).is_private
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
  sock.connect((camera,9));local=sock.getsockname()[0]
 assert ipaddress.ip_address(local).is_private
 # Existing production receiver has different ports and remains untouched.
 path='housebot-rtmp-test-'+s
 y=f"""logLevel: info
logDestinations: [stdout]
rtsp: true
rtspAddress: 127.0.0.1:18556
rtspTransports: [tcp]
rtmp: true
rtmpAddress: {local}:1935
rtmpEncryption: 'no'
hls: false
srt: false
moq: false
api: false
metrics: false
playback: false
webrtc: false
authInternalUsers:
  - user: any
    pass:
    ips: [{camera}]
    permissions:
      - action: publish
        path: {path}
  - user: any
    pass:
    ips: [127.0.0.1]
    permissions:
      - action: read
        path: {path}
paths:
  {path}:
    source: publisher
    record: false
"""
 out.write_text(y)
 return {"source":s,"config":str(out),"publishURL":f"rtmp://{local}:1935/{path}","readURL":f"rtsp://127.0.0.1:18556/{path}","cameraRestrictedPublisher":True,"record":False}
def measure(s,ffprobe):
 path='housebot-rtmp-test-'+s
 args=[str(ffprobe),'-v','error','-rtsp_transport','tcp','-read_intervals','%+8','-select_streams','v:0','-show_packets','-show_streams','-show_entries','stream=codec_name,width,height,avg_frame_rate,r_frame_rate,time_base:packet=pts_time,dts_time,size,flags','-of','json',f'rtsp://127.0.0.1:18556/{path}']
 start=time.monotonic();p=subprocess.run(args,capture_output=True,text=True,timeout=15,check=True);d=json.loads(p.stdout)
 packets=[q for q in d['packets'] if q.get('pts_time') not in (None,'N/A')]
 pts=sorted(set(float(q['pts_time']) for q in packets));dur=pts[-1]-pts[0];gaps=[b-a for a,b in zip(pts,pts[1:])]
 return {"videoOnly":True,"stream":d["streams"][0],"uniquePresentationTimestamps":len(pts),"packets":len(packets),"durationSeconds":dur,"effectiveFps":(len(pts)-1)/dur,"medianPtsGapMs":1000*st.median(gaps),"videoPayloadMbps":sum(int(q["size"]) for q in packets)*8/1e6/dur,"measurementWallSeconds":time.monotonic()-start,"physicalLatencyMs":None,"note":"Encoded PTS cadence, not physical exposure or end-to-end latency. No media bytes retained."}
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('action',choices=['prepare','measure']);a.add_argument('--source',choices=['living','kitchen'],required=True);a.add_argument('--config',type=Path);a.add_argument('--ffprobe',type=Path);arg=a.parse_args()
 print(json.dumps(prepare(arg.source,arg.config) if arg.action=='prepare' else measure(arg.source,arg.ffprobe),indent=2))
