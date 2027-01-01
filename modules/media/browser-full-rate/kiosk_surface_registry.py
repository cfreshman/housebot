"""Resolve only the existing registered dedicated kiosk display surface.
Authorization is injected by the already authenticated paired sensor boundary.
No request-supplied path, origin or unregistered source is accepted.
"""
import json,re,time,uuid
from pathlib import Path
from browser_whip import PATH,http

def resolver(state,*,authorize_viewer,api_port,clock=time.time):
    state=Path(state);api=f'http://127.0.0.1:{api_port}'
    def resolve(viewer,source,display):
        if source!='kiosk-surface' or not authorize_viewer(viewer,display):return None
        try:
            p=state/'kiosk-surface.json'
            if p.stat().st_size>16384:return None
            m=json.loads(p.read_text(encoding='utf8'));age=clock()*1000-m['receivedAt']
            if (m.get('sourceId')!=source or m.get('kind')!='display-surface' or m.get('captureKind')!='dedicated-tab-video' or m.get('audio') is not False or m.get('ready') is not True or not 0<=age<=10000 or not PATH.fullmatch(m.get('path','')) or str(uuid.UUID(m.get('session',''))) != m['session']):return None
            if type(m.get('framesEncoded')) is not int or m['framesEncoded']<1 or any(type(m.get(k)) is not int or not 1<=m[k]<=8192 for k in ('width','height')):return None
            actual,_=http('GET',api,'/v3/paths/get/'+m['path']);a=json.loads(actual);tracks=a.get('tracks',[])
            if a.get('name')!=m['path'] or a.get('ready') is not True or len(tracks)!=1 or tracks[0] not in ('H264','VP8','VP9','AV1'):return None
            return {'sourceId':source,'kind':'display-surface','ready':True,'path':m['path'],'session':m['session'],'codec':tracks[0],'surfaceAgeMs':round(age),'width':m['width'],'height':m['height']}
        except (OSError,ValueError,KeyError,TypeError,AttributeError):return None
    return resolve
