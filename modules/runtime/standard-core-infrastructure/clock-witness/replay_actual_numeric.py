import json,hashlib
from pathlib import Path
import observation_original as old,observation_candidate as new
p=Path(__file__).parent;root=p.parents[2]; rows=[]
for name in ('living','kitchen'):
 path=root/'state/segmentation-input'/f'{name}.json'
 record=json.loads(path.read_text(encoding='utf-8-sig')); cc=record['captureClock']; orig=record.get('observation')
 assert orig and cc.get('localClockWitness') is None
 kwargs=dict(source_domain_id=orig['sourceTime']['domainId'],arrival_domain_id=orig['arrivalTime']['domainId'])
 a=old.video_observation(orig['sensorId'],orig['streamId'],record['sha256'],cc,**kwargs)
 b=new.video_observation(orig['sensorId'],orig['streamId'],record['sha256'],cc,**kwargs)
 assert a==b==orig
 rows.append({'source':name,'originalObservationExact':True,'captureTimeNull':b['captureTime'] is None,'nativeSourceTimebase':[cc['sourceTimebaseNumerator'],cc['sourceTimebaseDenominator']],'existingArrivalDomainSuffix':orig['arrivalTime']['domainId'].split(':')[-3:],'originalObservationSha256':hashlib.sha256(json.dumps(orig,sort_keys=True,separators=(',',':')).encode()).hexdigest()})
(p/'actual-numeric-replay-receipt.json').write_text(json.dumps({'scope':'current metadata only, no frames, historical witness not backfilled','rows':rows},indent=2));print(json.dumps(rows))
