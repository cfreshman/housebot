"""One private pipe for registered browser samples. No camera or microphone is opened here."""
import base64
from collections import OrderedDict
import json
from pathlib import Path
import sqlite3
import sys
import time

import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from housebot.adapters.sample import validate
from scan_index import detail,difference
cv2.setNumThreads(1)
db=sqlite3.connect(Path(sys.argv[1])/'endpoints.sqlite')
last={}
recent=OrderedDict()

def accept(item):
    body=base64.b64decode(item['data'],validate=True)
    m=item['meta']
    src,kind,doc,pid,digest,meta=validate(db,item['viewerId'],m,body)
    if pid in recent:
        if recent[pid][0]!=digest:
            raise ValueError('Packet identity conflict')
        return {**recent[pid][1],'duplicate':True}
    measurement={}
    if kind=='camera':
        gray=cv2.imdecode(np.frombuffer(body,np.uint8),cv2.IMREAD_GRAYSCALE)
        if gray is None: raise ValueError('JPEG decode failed')
        scaled=cv2.resize(gray,(480,round(480*gray.shape[0]/gray.shape[1])),interpolation=cv2.INTER_AREA)
        old=last.get(src)
        before=old[1] if old and old[0]==m['epoch'] and old[1].shape==scaled.shape else None
        measurement={'width':gray.shape[1],'height':gray.shape[0],'detail':detail(scaled),
                     'medianShiftFraction':difference(before,scaled)}
        last[src]=(m['epoch'],scaled)
    else:
        samples=np.frombuffer(body,dtype='<f4').astype(np.float64)
        measurement={'rms':float(np.sqrt(np.mean(np.square(samples)))),'peak':float(np.max(np.abs(samples))),
                     'sampleRate':m['sampleRate'],'sampleCount':m['sampleCount'],'channels':m['channels']}
    with db:
        db.execute('UPDATE source SET last=?,doc=? WHERE id=?',(time.time(),json.dumps(doc),src))
    receipt={'ok':True,'type':'sample-receipt','sourceId':src,'kind':kind,'epoch':m['epoch'],'sequence':m['sequence'],
      'sha256':meta['sha256'],'packetId':pid,'receivedAt':meta['observedAt'],'duplicate':False,
      'observation':meta['observation'],'measurement':measurement,'durability':'latest-only'}
    recent[pid]=(digest,receipt)
    # In-memory retry receipts only. Live media is never an archive.
    while len(recent)>512:recent.popitem(last=False)
    return receipt

for line in sys.stdin:
    try:
        r=accept(json.loads(line))
        print(json.dumps(r,allow_nan=False,separators=(',',':')),flush=True)
    except Exception as e:
        print(json.dumps({'ok':False,'error':type(e).__name__}),flush=True)
db.close()
