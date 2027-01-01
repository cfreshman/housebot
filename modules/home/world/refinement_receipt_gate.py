"""Pure scheduler adapter for existing registration_quality receipts; no I/O or publication.
Caller owns durable per-source checkpoint and current authority CAS. One exact pair consumed once.
"""
from datetime import datetime
from camera_pose_refinement import refine,from_quality,sha
import json

def epoch_time(t):return datetime.fromisoformat(t.replace('Z','+00:00')).timestamp()
def evaluate_pair(*,source,registration_bytes,transform_bytes,landmark_index_sha256,xyz_by_id,fit_receipt,heldout_receipt,current_status,consumed_pairs,now_s,max_age_s=60):
 reg=json.loads(registration_bytes);rh=sha(registration_bytes);mh=sha(transform_bytes);lens=reg['lensCalibration']['epoch']
 if (current_status.get('validCameraGeometry') is not True or current_status.get('registrationSha256')!=rh or current_status.get('registrationGeneration')!=reg['registeredAt'] or current_status.get('lensEpoch')!=lens):return {'decision':'defer-current-authority-unavailable'}
 times=[]
 for receipt in (fit_receipt,heldout_receipt):
  if (receipt.get('source')!=source or receipt.get('priorRegistrationSha256')!=rh or receipt.get('lensEpoch')!=lens or not isinstance(receipt.get('quality'),dict) or receipt['quality'].get('landmarkIndexSha256')!=landmark_index_sha256 or receipt['quality'].get('mapTransformSha256')!=mh):return {'decision':'defer-stale-or-mismatched-receipt'}
  try:times.append(epoch_time(receipt['frameObservedAt']))
  except (ValueError,KeyError,AttributeError):return {'decision':'defer-invalid-observation-clock'}
 if not 0<=now_s-times[1]<=max_age_s or not 0<=now_s-times[0]<=max_age_s or times[0]>=times[1]:return {'decision':'defer-not-distinct-fresh-order'}
 key=sha(json.dumps([source,rh,mh,lens,fit_receipt['frameSha256'],heldout_receipt['frameSha256']],separators=(',',':')).encode())
 if key in consumed_pairs:return {'decision':'defer-pair-already-consumed','pairKey':key}
 a=from_quality(fit_receipt,xyz_by_id,landmark_index_sha256=landmark_index_sha256,registration_sha256=rh)
 b=from_quality(heldout_receipt,xyz_by_id,landmark_index_sha256=landmark_index_sha256,registration_sha256=rh)
 out=refine(source=source,registration_bytes=registration_bytes,transform_bytes=transform_bytes,fit_evidence=a,heldout_evidence=b)
 return {**out,'pairKey':key,'consumePair':True,'authorityCAS':{'source':source,'registrationSha256':rh,'registrationGeneration':reg['registeredAt'],'lensEpoch':lens,'mapTransformSha256':mh},'publication':'candidate-only; require current independent same-view witness and existing registration runtime atomic authority publication'}
