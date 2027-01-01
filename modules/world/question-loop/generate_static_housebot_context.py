"""Generate a versioned, static Housebot starting context from canonical map and declared device metadata.

No model/tool calls, live camera poses, occupancy, observations, lens settings or freshness.
The caller chooses the canonical geometry and device manifest for whichever deployment is installed.
"""
import argparse,hashlib,json,math,re
from pathlib import Path

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def xyz(v):
    if not isinstance(v,list) or len(v)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) for x in v):raise ValueError('invalid map vertex')
    return [round(float(x),3) for x in v]
def short(v):return '('+', '.join(f'{x:.3f}' for x in xyz(v))+')'
def safe_source(s):return isinstance(s,str) and re.fullmatch('[A-Za-z0-9_-]{1,80}',s)
def generate(state,geometry,metadata):
    state=Path(state);geometry=Path(geometry);metadata=Path(metadata)
    g=read(geometry);tr=read(state/'calibration/reference-display-transform.json');manifest=read(metadata)
    if g.get('coordinateFrame')!='station-display' or not g.get('floorPolygon'):raise ValueError('canonical station-display floor unavailable')
    # Canonical room registry supplies only static IDs. Other room fields are deliberately ignored.
    room=read(state/'station-room.json');camera_ids=sorted({v['id'] for v in room.get('cameras',[]) if safe_source(v.get('id'))})
    catalog={}
    for item in manifest.get('devices',[]):
        s=item.get('id')
        if not safe_source(s) or s in catalog:raise ValueError('invalid declared device ID')
        catalog[s]=item
    floor=[xyz(v) for v in g['floorPolygon']];ceiling=[xyz(v) for v in g.get('ceilingPolygon',[])]
    lines=['INITIAL STATIC WORLD CONTEXT - generated from this installation’s canonical map and sensor metadata.',
           'Map coordinates: station-display XYZ; X/Z are floor-plane axes, +Y is up. Coordinates use unscaled reconstruction units (not metres); no geographic compass orientation or surveyed scale is established. Use these coordinates for worldRegion and measured relative geometry, not an imagined north/left. Map reference: '+str(tr.get('reference','unknown'))+'. This is a provisional architectural envelope, not a guarantee of current object locations.',
           'The map coordinate system is a temporary reference frame for locating sensors, issuing spatial queries, and expressing observations against the present map. The map may be reprocessed and its origin, orientation, scale or coordinates may change. Do not treat raw XYZ coordinates as durable facts or as object identity. Prefer enduring spatial relationships and named entities: an object is beside, on, under, across from, or between other things or places. Spatial pins and measured evidence may carry coordinates tied to a specific map revision; the mapping infrastructure is responsible for maintaining their alignment when the map changes. Use the current map and named entities for spatial queries; retain meaningful relationships as memory rather than old raw coordinates.',
           'Floor-plan vertices in boundary order, XYZ (close last to first): '+ '; '.join(f'V{i}={short(v)}' for i,v in enumerate(floor))+'.',
           'Floor evidence status: '+str(g.get('floor',{}).get('status','unknown'))+'; floor Y ranges '+f'{min(p[1] for p in floor):.3f} to {max(p[1] for p in floor):.3f}'+'.']
    if ceiling:
        lines.append('Ceiling envelope: '+str(g.get('ceiling',{}).get('status','unknown'))+'; Y spans '+f'{min(p[1] for p in ceiling):.3f} to {max(p[1] for p in ceiling):.3f}'+'.')
    walls=[]
    for w in g.get('walls',[]):
        a=xyz(w['floorA']);b=xyz(w['floorB'])
        def vertex(v):
            return f'V{floor.index(v)}' if v in floor else short(v)
        walls.append(f"{w['id']} {vertex(a)} to {vertex(b)} ({w.get('status','unknown')})")
    if walls:lines.append('Mapped boundary edges: '+ '; '.join(walls)+'. Supported edges have measured structural backing; provisional edges are inferred visibility boundaries.')
    for p in g.get('portals',[]):
        corners=[xyz(v) for v in p.get('corners',[])]
        if corners:lines.append(f"Mapped portal {p.get('id','unnamed')} ({p.get('kind','portal')}, {p.get('status','unknown')}, on {p.get('wallId','unknown wall')}): "+'; '.join(short(v) for v in corners)+'. This records the portal geometry, not its present open/closed state.')
    lines.append('Configured sensor inventory (stable source IDs; these are capabilities, not live availability):')
    for s in camera_ids:
        item=catalog.get(s,{})
        profile=state/f'camera-recovery-{s}-profile.json'
        adapter=read(profile).get('adapter') if profile.is_file() else None
        model=item.get('model') or 'model not verified'
        caps=item.get('capabilities') or ['camera imagery']
        lines.append(f"- {s}: camera, {model}; "+', '.join(caps)+(f'; configured adapter {adapter}' if adapter else '')+'.')
    for s,item in sorted(catalog.items()):
        if s in camera_ids or item.get('type')=='camera':continue
        lines.append(f"- {s}: {item.get('type','sensor')}, {item.get('model') or 'model not verified'}; "+', '.join(item.get('capabilities') or ['capabilities not declared'])+'.')
    lines.append('Use sense_capabilities and the usual sensing tools to discover which sensors and calibration are actually available, and to obtain new evidence. This starting context deliberately contains no camera poses, optics, occupancy or current observations.')
    sources={'geometrySha256':sha(geometry),'mapTransformSha256':sha(state/'calibration/reference-display-transform.json'),'declaredSensorMetadataSha256':sha(metadata),'cameraRegistryIds':camera_ids}
    version=hashlib.sha256(json.dumps(sources,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return '\n'.join(lines)+f'\nStatic context version: {version[:16]}.',{'schema':1,'version':version,'sourceFingerprints':sources,'coordinateFrame':g['coordinateFrame'],'units':tr.get('units'),'floorVertexCount':len(floor),'wallCount':len(walls),'supportedWallCount':sum(w.get('status')=='supported' for w in g.get('walls',[])),'staticSensorIds':camera_ids+[s for s,v in sorted(catalog.items()) if s not in camera_ids and v.get('type')!='camera']}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--geometry',required=True);p.add_argument('--sensor-metadata',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    text,receipt=generate(a.state,a.geometry,a.sensor_metadata);out=Path(a.out);out.write_text(text,encoding='utf8',newline='\n');out.with_suffix('.receipt.json').write_text(json.dumps(receipt,indent=2,allow_nan=False),encoding='utf8')


