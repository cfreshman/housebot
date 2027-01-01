"""Offline Census 2020 ZCTA lookup. No network, no raw coordinate in receipt."""
import argparse,hashlib,json,sys,time,os
from pathlib import Path

def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def find_area(dataset,longitude,latitude,field):
 import shapefile
 from shapely.geometry import Point,shape
 p=Point(longitude,latitude);hits=set()
 with shapefile.Reader(str(dataset)) as reader:
  fields=[f[0] for f in reader.fields[1:]];assert field in fields,'Unexpected official Census schema'
  for sr in reader.iterShapeRecords():
   g=sr.shape
   if not hasattr(g,'bbox') or not (g.bbox[0]<=longitude<=g.bbox[2] and g.bbox[1]<=latitude<=g.bbox[3]):continue
   candidate=shape(g.__geo_interface__)
   if candidate.is_valid and candidate.covers(p):hits.add(str(sr.record[field]))
 return sorted(hits)
def main():
 p=argparse.ArgumentParser();p.add_argument('--weather-config',type=Path,required=True);p.add_argument('--dataset',type=Path,required=True);p.add_argument('--state-dataset',type=Path,required=True);p.add_argument('--dependencies',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();sys.path.insert(0,str(a.dependencies));start=time.monotonic();config_sha=sha(a.weather_config);cfg=json.loads(a.weather_config.read_bytes());lat=cfg.get('latitude');lon=cfg.get('longitude');assert cfg.get('provider')=='NWS' and type(lat) in (int,float) and type(lon) in (int,float) and -90<=lat<=90 and -180<=lon<=180
 matches=find_area(a.dataset,lon,lat,'ZCTA5CE20');regions=find_area(a.state_dataset,lon,lat,'STUSPS');assert sha(a.weather_config)==config_sha,'location changed during lookup';valid=len(matches)==1 and len(matches[0])==5 and matches[0].isdigit();r={'schema':1,'kind':'local-postal-area','source':'US Census 2020 cartographic ZCTA 1:500000','weatherConfigSha256':config_sha,'datasetSha256':sha(a.dataset),'stateDatasetSha256':sha(a.state_dataset),'region':regions[0] if len(regions)==1 and len(regions[0])==2 else None,'postalCode':matches[0] if valid else None,'approximation':True,'status':'available' if valid else 'ambiguous-or-outside-dataset','createdAtUnixMs':round(time.time()*1000)};tmp=a.output.with_suffix('.pending.json');tmp.write_text(json.dumps(r,separators=(',',':')));os.replace(tmp,a.output);print(json.dumps({'status':r['status'],'matchCount':len(matches),'postalCodePresent':valid,'regionPresent':r['region'] is not None,'datasetSha256':r['datasetSha256'],'receiptSha256':sha(a.output),'elapsedSeconds':round(time.monotonic()-start,2)}))
if __name__=='__main__':main()
