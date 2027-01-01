"""Single shared graph selected-source numeric telemetry, source-only.
Use after the existing wake/Intercom provider actually consumes a frame.
Never publish candidate quality as selected.
"""
import numpy as np
def selected_levels(*,selection,timing,raw,clean,quality,label_resolver,frame_end_ms,recording,selection_generation):
    if selection.source is None or selection.source!=timing.source or raw.dtype!=np.int16 or clean is not None and clean.dtype!=np.int16 or len(raw)!=1280 or clean is not None and len(clean)!=len(raw):raise ValueError('exact selected frame required')
    if type(selection_generation)!=int or selection_generation<0:raise ValueError('selection generation')
    label=label_resolver(timing.source)
    if not isinstance(label,str) or not label.strip():raise ValueError('canonical source display name required')
    active={'id':timing.source,'name':label,'sourceEpoch':timing.epoch,'captureGeneration':timing.generation,'selectionGeneration':selection_generation,'first16':timing.first,'sampleCount':timing.count}
    good=quality.get('mode') in ('cancelled','silent-reference') and quality.get('referenceCoverage') in ('complete','rain-only') and not quality.get('unavailableSources') and not quality.get('missingPhysicalGroupRenderers') and not quality.get('managedDigitalReferenceSources')
    points=[]
    for i in range(2):
        def rms(x):
            y=x[i*640:(i+1)*640].astype(np.float64);return round(float(np.sqrt(np.mean((y-y.mean())**2))),1)
        p={'at':int(frame_end_ms)-60+i*40,'rms':rms(raw)}
        if good and clean is not None:p.update(cleanRms=rms(clean),aecMode='active')
        points.append(p)
    return {'points':points,'recording':bool(recording),'activeInput':active,'sourceBreak':selection.transition!='none','voiceInputEligible':bool(good and clean is not None)}

