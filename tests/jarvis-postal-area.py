"""Generated polygon-only regression; requires optional isolated pyshp/Shapely packages."""
import argparse,hashlib,json,subprocess,sys,tempfile,zipfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--dependencies',type=Path,required=True);a=p.parse_args();sys.path.insert(0,str(a.dependencies))
import shapefile
root=Path(__file__).resolve().parents[1]
sha=lambda b:hashlib.sha256(b).hexdigest()
def artificial_dataset(directory,name,field,rows):
 base=directory/name
 with shapefile.Writer(str(base),shapeType=shapefile.POLYGON) as w:
  w.field(field,'C',size=8)
  for label,(left,bottom,right,top) in rows:
   w.poly([[(left,bottom),(left,top),(right,top),(right,bottom),(left,bottom)]]);w.record(label)
 dst=directory/(name+'.zip')
 with zipfile.ZipFile(dst,'w') as z:
  for suffix in ['.shp','.shx','.dbf']:z.write(base.with_suffix(suffix),name+suffix)
 return dst
with tempfile.TemporaryDirectory(prefix='jarvis-postal-neutral-') as temp:
 d=Path(temp);zcta=artificial_dataset(d,'zcta','ZCTA5CE20',[('01234',(0,0,10,10)),('04321',(8,8,15,15))]);state=artificial_dataset(d,'state','STUSPS',[('XY',(0,0,20,20))]);config=d/'weather.json';out=d/'postal.json'
 def run(lon,lat):
  data=json.dumps({'provider':'NWS','label':'Generated locality','latitude':lat,'longitude':lon}).encode();config.write_bytes(data)
  p=subprocess.run([sys.executable,'-B',str(root/'tools/jarvis-postal-area.py'),'--weather-config',str(config),'--dataset',str(zcta),'--state-dataset',str(state),'--dependencies',str(a.dependencies),'--output',str(out)],capture_output=True,text=True)
  assert p.returncode==0,p.stderr[-2000:]
  x=json.loads(out.read_bytes());assert x['weatherConfigSha256']==sha(data) and x['approximation'] is True
  assert 'latitude' not in x and 'longitude' not in x;assert 'postalCode' not in json.loads(p.stdout);return x
 x=run(2,2);assert x['status']=='available' and x['postalCode']=='01234' and x['region']=='XY'
 x=run(9,9);assert x['status']=='ambiguous-or-outside-dataset' and x['postalCode'] is None and x['region']=='XY'
 x=run(30,30);assert x['postalCode'] is None and x['region'] is None
print('PASS generated offline polygons: one match, ambiguous overlap and outside; exact current config digest, no raw coordinates or network')
