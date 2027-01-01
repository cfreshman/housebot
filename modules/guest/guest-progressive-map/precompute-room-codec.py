"""Offline exact range compression. No source modification or runtime compression."""
import argparse,gzip,hashlib,json,pathlib,os
import numpy as np
CHUNK=1400000
def sha(x):return hashlib.sha256(x).hexdigest()
def encode(raw):
 n=len(raw)//4*4;shuffle=np.frombuffer(raw[:n],np.uint8).reshape(-1,4).T.copy().tobytes()+raw[n:]
 c=[('identity',raw),('gzip',gzip.compress(raw,compresslevel=6,mtime=0)),('shuffle4-gzip',gzip.compress(shuffle,compresslevel=6,mtime=0))]
 codec,data=min(c,key=lambda p:len(p[1])); return codec,data
def make(source,out,key,version,limit=None):
 size=source.stat().st_size;out.mkdir(parents=True,exist_ok=True);rows=[];start=source.stat()
 with source.open('rb')as f:
  for offset in range(0,size,CHUNK):
   if limit is not None and offset>=limit:break
   raw=f.read(CHUNK);codec,data=encode(raw);d=sha(data);rawsha=sha(raw)
   if codec!='identity':
    path=out/(d+'.bin')
    if not path.exists():
     with path.open('xb')as g:g.write(data)
    elif sha(path.read_bytes())!=d:raise ValueError('immutable collision')
   rows.append(dict(offset=offset,rawLength=len(raw),encoding=codec,encodedLength=len(data),encodedSha256=d,sha256=rawsha))
 end=source.stat()
 if (start.st_size,start.st_mtime_ns)!=(end.st_size,end.st_mtime_ns):raise ValueError('source changed')
 manifest=dict(schema=1,key=key,version=version,size=size,chunkBytes=CHUNK,rows=rows)
 p=out/(key+'.json');tmp=out/(key+'.new');tmp.write_text(json.dumps(manifest,separators=(',',':')));tmp.replace(p)
 return dict(key=key,rows=len(rows),rawBytes=sum(x['rawLength']for x in rows),encodedBytes=sum(x['encodedLength']for x in rows))
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--source',type=pathlib.Path,required=True);a.add_argument('--out',type=pathlib.Path,required=True);a.add_argument('--key',required=True);a.add_argument('--version',required=True);a.add_argument('--limit',type=int);x=a.parse_args()
 if not __import__('re').fullmatch(r'(coarse|medium|full)\.(splat|mesh|orientation)',x.key):raise ValueError('key')
 print(json.dumps(make(x.source,x.out,x.key,x.version,x.limit)))
