import ast,time,math
from pathlib import Path
p=Path(__file__).resolve().parents[2]/'modules/media/browser-full-rate/browser_whip.py';n=next(x for x in ast.parse(p.read_text()).body if isinstance(x,ast.FunctionDef) and x.name=='sender_stats');e={'time':time,'math':math};exec(compile(ast.Module(body=[n],type_ignores=[]),'generated','exec'),e)
v=e['sender_stats']({'basis':'browser-sender-getStats','track':{'width':720,'deviceId':'PRIVATE'},'source':{'frames':2},'outbound':{'frameWidth':540,'framesDropped':1,'qualityLimitationReason':'cpu','ssrc':123,'bytesSent':float('inf')},'network':{'packetsLost':2,'jitter':.02,'address':'PRIVATE'}})
assert v['outbound']=={'frameWidth':540,'framesDropped':1,'qualityLimitationReason':'cpu'} and v['source']=={'frames':2} and v['network']=={'packetsLost':2,'jitter':.02} and v['track']=={'width':720} and e['sender_stats']({'basis':'other'}) is None
print('PASS exact backend numeric allowlist, non-finite and private keys denied')