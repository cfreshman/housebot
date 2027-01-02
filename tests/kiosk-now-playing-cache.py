import io,json,sys,time
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import server as m
clock=[1800000000000];p=m.NowPlaying(lambda:clock[0]);assert p.current() is None
value={'source':'spotify','state':'playing','title':'Neutral track','artist':'Neutral artist','art':'must not retain','position':999,'spectrum':[1]}
class Stream(io.BytesIO):
 headers={'Content-Type':'text/event-stream; charset=utf-8'}
def emit(sample):return ('event: media\ndata: '+json.dumps(sample)+'\n\n').encode()
raw=b'event: features\ndata: {"playing":true}\n\n'+emit({'at':clock[0],'value':value,'error':False});old_open=m.urllib.request.urlopen;old_sleep=m.time.sleep
m.urllib.request.urlopen=lambda req,timeout:Stream(raw)
def stop(_):raise SystemExit
m.time.sleep=stop
try:
 try:p.listen()
 except SystemExit:pass
finally:m.urllib.request.urlopen=old_open;m.time.sleep=old_sleep
assert p.current()['title']=='Neutral track' and p.current()['artist']=='Neutral artist';assert set(p.current()['cover'])=={'source','metadataState','stationId','art'};assert set(p.receipt['value'])=={'state','title','artist','stationTitle','source','metadataState','stationId','art'};assert 'position' not in p.receipt['value'] and 'spectrum' not in p.receipt['value']
p.accept({'at':clock[0]-1,'value':{**value,'title':'Older'}});assert p.current()['title']=='Neutral track';clock[0]+=34999;assert p.current();clock[0]+=1;assert p.current() is None
p.accept({'at':clock[0],'value':{**value,'state':'paused'}});assert p.current() is None
clock[0]+=1;p.accept({'at':clock[0],'value':{**value,'artist':'','stationTitle':'Neutral station'}});assert p.current()['artist']=='Neutral station'
clock[0]+=1;p.accept({'at':clock[0],'value':value,'error':True});assert p.current() is None
print('PASS actual SSE parser accepts media only, projects title/artist, monotonic receipts, Station freshness35s, pause/error hide; generated only.')
