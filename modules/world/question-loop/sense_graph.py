"""Render requested time-series data, without semantic inference or new captures."""
import io, json, math, sqlite3, time
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
from question_evidence import canonical, digest, stamp, now
from local_clip_broker import samples, RATE
from sensor_archive import retention, WEEK
from microphone_registry import source_ids

CATALOG={
 'audio_rms':('Microphone RMS level','dBFS','audio'),
 'audio_peak':('Microphone peak level','dBFS','audio'),
 'audio_waveform':('Microphone amplitude envelope','normalized amplitude','audio'),
 'audio_spectrogram':('Microphone spectrogram','dBFS','audio'),
 'audio_spectrum':('Mean microphone spectrum','dBFS','audio'),
 'audio_band_energy':('Microphone band level','dBFS','audio'),
 'camera_brightness':('Camera mean luminance','0–255','frame'),
 'camera_scene_change':('Mean absolute frame difference','0–255','frame'),
 'camera_pose_count':('Camera pose detections (not identity or occupancy)','detections','pose'),
 'camera_alignment_shift':('Camera registration shift','pixels at 640px','pose'),
 'camera_alignment_inliers':('Camera registration inlier ratio','fraction','pose'),
 'camera_inference_latency':('Camera pose inference latency','ms','pose'),
 'camera_receiver_queue_age':('Camera receiver queue age','ms','pose'),
 'visible_people':('Recorded visible-count estimate (not census)','people','occupancy'),
 'occupancy_estimate':('Recorded occupancy estimate (known unreliable)','people','occupancy'),
 'coverage':('Recorded source coverage','fraction','coverage'),
}
def iso(t):return datetime.fromtimestamp(t,timezone.utc).isoformat()
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def catalog(state,allowed):
 from world_region import optional
 camera_sources=[x for x in (optional(Path(state)/'camera-registration-validity.json').get('sources') or {}) if x in allowed]
 from browser_sensor_registry import ids as browser_ids
 frame_sources=list(dict.fromkeys(camera_sources+[x for x in browser_ids(state,'camera') if x in allowed]))
 try:
  with sqlite3.connect((Path(state)/'living-events.sqlite').resolve().as_uri()+'?mode=ro',uri=True) as db:
   coverage_sources=[x for x in (r[1] for r in db.execute('pragma table_info(coverage)')) if x in allowed]
 except sqlite3.Error:coverage_sources=[]
 rows=[]
 for k,v in CATALOG.items():
  category=v[2]
  sources=[x for x in source_ids(state) if x in allowed and ((Path(state)/'local-clip-ring'/f'{x}-hour.bin').exists() or retention(state,0)>0)] if category=='audio' else frame_sources if category=='frame' else camera_sources if category=='pose' else coverage_sources if category=='coverage' else []
  row={'metric':k,'label':v[0],'units':v[1],'sourceKind':category,'retention':('up to seven days of captured audio' if retention(state,0) else 'last hour') if category=='audio' else ('up to seven days of sampled frames' if retention(state,0) else 'up to last 30 seconds') if category=='frame' else 'recorded history','sources':sources}
  if category=='occupancy':
   complete=list((optional(Path(state)/'camera-registration-validity.json').get('sources') or {}))
   row.update(sourceRequired=False,contributingSources=camera_sources,available=bool(complete) and set(complete)<=set(allowed))
  else:row['available']=bool(sources)
  rows.append(row)
 return rows
def bounds(tr):
 tr=tr or {'durationSeconds':300}
 if 'durationSeconds' in tr:
  if len(tr)!=1:raise ValueError('choose exact interval or trailing duration')
  end=time.time();start=end-float(tr['durationSeconds'])
 else:
  if set(tr)!= {'startAt','endAt'}:raise ValueError('choose exact interval or trailing duration')
  start,end=stamp(tr['startAt']),stamp(tr['endAt'])
 if not 1<=end-start<=WEEK or end>time.time()+1:raise ValueError('interval outside supported range')
 return start,end
def bin_index(t,start,end,n):
 return min(n-1,max(0,int((t-start)/(end-start)*n)))
def audio_series(state,source,metric,start,end,bins,options):
 from graph_audio import series
 return series(state,source,metric,start,end,bins,options)
def recorded_series(state,source,metric,start,end,bins):
 vals=np.zeros(bins);counts=np.zeros(bins,dtype=int)
 def add(t,v):
  if finite(v) and start<=t<=end:
   i=bin_index(t,start,end,bins);vals[i]+=v;counts[i]+=1
 if metric in ('camera_brightness','camera_scene_change'):
  from PIL import Image
  previous=None;previous_at=None
  for cursor in np.arange(max(start,time.time()-retention(state,30)),end,30):
   for at,_,raw in samples(state,source,float(cursor),min(end,float(cursor+30)),'video-frame'):
    if previous_at is not None and at<=previous_at:continue
    with Image.open(io.BytesIO(raw)) as image:
     raster=np.asarray(image.convert('L').resize((160,90)),dtype=np.float32)
    if metric=='camera_brightness':add(at,float(np.mean(raster)))
    elif previous is not None and at-previous_at<=2:add(at,float(np.mean(np.abs(raster-previous))))
    previous=raster;previous_at=at
 elif CATALOG[metric][2]=='pose':
  with sqlite3.connect((Path(state)/'observations.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=3) as db:
   for at,raw in db.execute('select observed_at,payload from observations where source=? and observed_at>=? and observed_at<=? and kind=? order by observed_at',(source,iso(start),iso(end),'pose')):
    p=json.loads(raw);motion=p.get('camera_motion') or {}
    key={'camera_alignment_shift':motion.get('globalShiftPx640'),'camera_alignment_inliers':motion.get('inlierRatio'),'camera_inference_latency':p.get('inference_ms'),'camera_receiver_queue_age':p.get('receiver_queue_age_ms')}
    v=len(p.get('poses') or []) if metric=='camera_pose_count' else key.get(metric)
    add(stamp(at),v)
 elif metric in ('visible_people','occupancy_estimate','coverage'):
  with sqlite3.connect((Path(state)/'living-events.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=3) as db:
   if metric=='coverage':
    cols={r[1] for r in db.execute('pragma table_info(coverage)')}
    if source not in cols-{'slot','at'}:raise ValueError('no coverage stream for source')
    for at,v in db.execute('select at,"'+source+'" from coverage where at>=? and at<=? order by at',(start,end)):add(at,v)
   else:
    for at,raw in db.execute('select at,body from occupancy where at>=? and at<=? order by at',(start,end)):
     p=json.loads(raw)
     if p.get('coverageUnknown') or not p.get('worldEvidenceFresh'):continue
     if metric=='visible_people':add(at,p.get('visibleConfirmedCount'))
     else:add(at,p.get('expectedCount'))
 valid=counts>0;out=np.full(bins,np.nan);out[valid]=vals[valid]/counts[valid]
 return dict(values=out,count=counts,valid=valid,records=int(counts.sum()))
def plot_series(state,spec,start,end,bins,allowed,*,audio_group=None):
 metric=spec['metric'];label,units,kind=CATALOG[metric];source=spec.get('source')
 if kind=='occupancy':
  # The legacy fused ledger uses the registered camera sources. Do not present
  # combined counts when some contributing source is outside caller scope.
  from world_region import optional
  sources=list((optional(Path(state)/'camera-registration-validity.json').get('sources') or {}).keys())
  if not sources or any(x not in allowed for x in sources):raise ValueError('occupancy source scope unavailable')
  source='world-fusion'
 else:
  if source is None and kind=='audio' and 'pc-mic' in allowed:source='pc-mic'
  if source not in allowed:raise ValueError('source outside authorized scope')
  sources=[source]
 if kind=='audio':
  measure=audio_group.series if audio_group is not None else audio_series
  data=measure(state,source,metric,start,end,bins,spec)
 else:data=recorded_series(state,source,metric,start,end,bins)
 if not data['records']:return None,dict(metric=metric,source=source,status='unavailable',reason='no retained samples in requested interval')
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 from matplotlib.ticker import MaxNLocator
 fig,ax=plt.subplots(figsize=(10,4.8),dpi=115,layout='constrained')
 x=(np.arange(bins)+.5)*(end-start)/bins
 valid=data['valid'];plot=spec.get('plot','line')
 if metric=='audio_spectrogram':
  limits=spec.get('colorLimitsDb')
  if limits is None:
   valid_power=data['values'][np.isfinite(data['values'])]
   low,high=np.percentile(valid_power,[3,99]);limits=[float(low),float(max(high,low+1))]
  df=data['measurement']['frequencySpacingHz']
  im=ax.imshow(data['values'],aspect='auto',origin='lower',extent=[0,end-start,-df/2,RATE/2+df/2],vmin=limits[0],vmax=limits[1],cmap='magma',interpolation='nearest')
  ax.set_ylim(0,RATE/2)
  fig.colorbar(im,ax=ax,label='dBFS (mean square per frequency bin)');ax.set_ylabel('Frequency (Hz)')
 elif metric=='audio_spectrum':
  ax.plot(data['frequencies'],data['values'],color='#135f87');ax.set_xlabel('Frequency (Hz)');ax.set_ylabel(units);ax.set_xlim(0,RATE/2)
 elif metric=='audio_waveform':
  boundaries=np.linspace(0,end-start,bins+1)
  ax.stairs(data['high'],boundaries,baseline=data['low'],fill=True,color='#135f87')
  ax.set_ylabel(units)
 else:
  y=data['values'];ax.set_ylabel(units)
  if plot=='points':ax.scatter(x,y,s=10,color='#135f87')
  elif plot=='step':ax.step(x,y,where='mid',color='#135f87')
  elif plot=='bar':ax.bar(x,y,width=(end-start)/bins*.85,color='#135f87')
  else:
   ax.plot(x,y,color='#135f87',linewidth=1.5)
   isolated=valid & ~np.r_[False,valid[:-1]] & ~np.r_[valid[1:],False]
   if np.any(isolated):ax.scatter(x[isolated],y[isolated],s=10,color='#135f87')
 if metric!='audio_spectrum':
  ax.set_xlim(0,end-start);ax.xaxis.set_major_locator(MaxNLocator(7))
  ax.set_xlabel('Seconds from '+iso(start).split('+')[0]+' UTC')
 for name,setter in [('xLimits',ax.set_xlim),('yLimits',ax.set_ylim)]:
  if spec.get(name) is not None:
   lim=spec[name]
   if len(lim)!=2 or not all(finite(v) for v in lim) or lim[0]>=lim[1]:raise ValueError('axis limits must be finite and ordered')
   setter(*lim)
 if metric not in ('audio_spectrum','audio_spectrogram'):ax.grid(alpha=.2)
 axes={'xLimits':list(map(float,ax.get_xlim())),'yLimits':list(map(float,ax.get_ylim())),
       'xUnits':'Hz' if metric=='audio_spectrum' else 'seconds from interval start',
       'yUnits':'Hz' if metric=='audio_spectrogram' else units}
 if metric=='audio_spectrogram':axes['colorLimitsDb']=list(map(float,im.get_clim()))
 coverage=int(valid.sum());ax.set_title(label+' | '+source)
 fig.suptitle(f'{iso(start).split("+")[0]} – {iso(end).split("+")[0]} UTC | {coverage}/{bins} bins contain samples',fontsize=10)
 buf=io.BytesIO();fig.savefig(buf,format='jpeg',facecolor='white');plt.close(fig)
 return buf.getvalue(),dict(metric=metric,label=label,source=source,sources=sources,units=units,plot='spectrogram' if metric=='audio_spectrogram' else 'spectrum' if metric=='audio_spectrum' else 'envelope' if metric=='audio_waveform' else plot,
    startAt=iso(start),endAt=iso(end),axes=axes,bins=bins,binSeconds=(end-start)/bins,coveredBins=coverage,records=data['records'],status='ok',
    **({'audioSupport':data['measurement'],'_clips':data['clips']} if kind=='audio' else {}),
    basis=('Only measured PCM samples. Time bins can be partially covered. Empty bins have no samples. No silence inserted. The recorder does not identify a sound source.' if kind=='audio' else
           'Recorded samples only. Empty bins are gaps, not zero. Occupancy estimates are not confirmed census.' if kind=='occupancy' else 'Recorded samples only. Empty bins are gaps, not zero.'))
def run(state,db,args,allowed,*,workspace_state=None,register_evidence=True):
 from sensory_workspace import add,connection,envelope,finish,_new_evidence
 from PIL import Image
 if not args.get('series'):return {'status':'ok','metrics':catalog(state,allowed)}
 start,end=bounds(args.get('timeRange'));bins=int(args.get('bins',240))
 if not 16<=bins<=1200:raise ValueError('bins outside supported range')
 generated=[];missing=[];audio_group=None
 if any(CATALOG.get(spec.get('metric'),(None,None,None))[2]=='audio' for spec in args['series']):
  from graph_audio import Group
  audio_group=Group(args['series'])
 for spec in args['series']:
  try:
   raw,meta=plot_series(state,spec,start,end,bins,allowed,audio_group=audio_group)
   if raw is None:missing.append(meta)
   else:generated.append((raw,meta))
  except (ValueError,FileNotFoundError,sqlite3.Error) as err:missing.append({'metric':spec['metric'],'source':spec.get('source'),'status':'unavailable','reason':str(err)})
 if not generated:return {'status':'unavailable','series':missing}
 ws=workspace_state or state;sources=list(dict.fromkeys(s for _,m in generated for s in m['sources']))
 identity={'tool':'sense_graph','parameters':args,'start':start,'end':end,'graphs':[digest(raw) for raw,_ in generated]}
 if any(m.get('audioSupport') for _,m in generated):
  from history_sensor import sound_clip
  by_selection={}
  for _,meta in generated:
   if 'audioSupport'not in meta:continue
   measure=meta['audioSupport'];clips=meta.pop('_clips')
   key=measure['selectionSha256']
   if clips and key not in by_selection:
    by_selection[key]=[sound_clip(ws,db if register_evidence else None,meta['source'],clip,allowed)['original']for clip in clips]
   if key in by_selection:measure['originalClips']=by_selection[key]
  identity['audioSelections']=[m.get('audioSupport')for _,m in generated]
 rid=digest(canonical(identity).encode())
 req=envelope('sense_graph',rid,sources,iso(end),interval={'startAt':iso(start),'endAt':iso(end)})
 items=[];summary=[]
 with connection(ws,True) as c:
  for idx,(raw,meta) in enumerate(generated):
   parents=[x['artifactId']for x in meta.get('audioSupport',{}).get('originalClips',[])]
   h=digest(raw)
   with Image.open(io.BytesIO(raw)) as img:w,height=img.size
   view=dict(source=meta['source'],observedAt=iso(end),sha256=h,width=w,height=height,frameVersion='graph:'+h,
        derivation={'format':'graph','metric':meta['metric']},annotated=True,derived=True,worldGeometryEligible=False,
        timeBasis='Graph interval end; not a camera exposure.')
   c.execute('insert into transient values(?,?,?) on conflict(digest) do update set expires=max(expires,excluded.expires)',(h,time.time()+3600,raw))
   item=add(c,req,'graph',str(idx),{'view':view,'graph':meta},parents=parents,sources=meta['sources'],interval=req['interval'],label=meta['label'],units=meta['units'],basis=meta['basis'])
   items.append(item);req['evidenceIds'].extend(item['evidenceIds']);summary.append({**meta,'artifactId':item['artifactId'],'evidenceIds':item['evidenceIds']})
  req=finish(c,req,summary)
 if register_evidence:_new_evidence(db,ws,items,allowed)
 return {'status':'ok','senseRequestId':rid,'artifactIds':req['artifactIds'],'evidenceIds':req['evidenceIds'],'sources':sources,'series':summary+missing,
         'note':'Pass artifactId or senseRequestId as references to describe_scene or ask_decision. These are rendered measurements, not camera exposures or conclusions.'}
