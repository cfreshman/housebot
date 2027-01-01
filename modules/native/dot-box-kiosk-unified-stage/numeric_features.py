import json,math,time
def silence(): return {'playing':False,'bands':[0]*6}
def finite(v,lo,hi): return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi
def clean_packet(x):
    if type(x)!=dict or not set(x)<=set(('playing','bands','source','seq','sampleAt','visual')) or type(x.get('playing'))!=bool or type(x.get('bands'))!=list or len(x['bands'])!=6 or not all(finite(v,0,1) for v in x['bands']):return None
    v={'playing':x['playing'],'bands':x['bands'] if x['playing'] else [0]*6}
    if x.get('source') in ('spotify','webcast','radio'):v['source']=x['source']
    if type(x.get('seq'))==int and 0<=x['seq']<9007199254740991 and type(x.get('sampleAt'))==int and x['sampleAt']>0:v.update(seq=x['seq'],sampleAt=x['sampleAt'])
    raw=x.get('visual')
    if x['playing'] and type(raw)==dict and finite(raw.get('rms'),0,1):
        v['visual']={'rms':raw['rms']}
        if finite(raw.get('centroid'),0,5):v['visual']['centroid']=raw['centroid']
    return v
def read_features(path,now=None):
    try:
        x=json.loads(path.read_text());at=x.pop('at')
        if not finite(at,0,1e12) or not 0<=(time.time() if now is None else now)-at<2:return silence()
        return clean_packet(x) or silence()
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return silence()
