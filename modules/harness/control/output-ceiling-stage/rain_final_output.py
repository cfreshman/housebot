"""Source-only staged route contract; marker installed only by verified owner migration."""
import json,math,pathlib,re,subprocess
MARKER=pathlib.Path.home()/'.housebot-final-output.json'
FINAL='housebot_final_output'
PROGRAM='housebot_program_duck'
ORIGIN='housebot_origin'
VOICE='housebot_voice'
def active(path=MARKER):
    if not path.exists():return None
    r=json.loads(path.read_text())
    if r.get('schema')!=1 or r.get('adapter')!='pipewire-linear' or r.get('finalSink')!=FINAL or r.get('programSink')!=PROGRAM or r.get('verified') is not True or not isinstance(r.get('epoch'),str) or not r['epoch'] or not re.fullmatch(r'[0-9a-f]{64}',r.get('configSha256','')) or not re.fullmatch(r'[A-Za-z0-9_.:-]+',r.get('physicalUID','')):raise RuntimeError('invalid final output receipt')
    if r['physicalUID'] in (FINAL,PROGRAM,ORIGIN,VOICE) or r.get('referenceUID')!=r['physicalUID']+'.monitor':raise RuntimeError('invalid physical final output')
    if not re.fullmatch(r'[0-9]+',str(r.get('programRenderSerial',''))) or not re.fullmatch(r'[0-9]+',str(r.get('finalRenderSerial',''))):raise RuntimeError('unverified native filter identity')
    p=r.get('appliedPercent')
    if type(p) is not int or not 0<=p<=100:raise RuntimeError('invalid applied percent')
    raw=p*65536//75
    if r.get('nativeRenderRaw',raw)!=raw or not math.isclose(r.get('appliedGain',-1),.421875*(raw/65536)**3,rel_tol=0,abs_tol=1e-9):raise RuntimeError('invalid applied gain')
    return r
def call(*args):return subprocess.check_output(['pactl',*args],text=True,timeout=3).strip()
def physical_target(physical,run=call,receipt=None):
    r=active() if receipt is None else receipt
    if not r:return physical
    if physical!=r['physicalUID']:raise RuntimeError('physical endpoint mismatch')
    rows=json.loads(run('-f','json','list','sinks'))
    by={x['name']:x for x in rows}
    if not all(x in by for x in (physical,FINAL,PROGRAM)) or by[physical].get('monitor_source')!=r['referenceUID']:raise RuntimeError('final audio graph absent')
    return FINAL
def program_target(receipt=None,run=call):
    r=active() if receipt is None else receipt
    if not r:return None
    physical_target(r['physicalUID'],run,r)
    # Explicit shared playback uses typed group origin upstream of final device caps.
    try:g=json.loads((pathlib.Path.home()/'.housebot-group-routing.json').read_text())
    except FileNotFoundError:g={}
    if g.get('program_route')=='shared':
        if g.get('physical')!=r['physicalUID'] or run('get-default-sink')!=ORIGIN:raise RuntimeError('shared program route unverified')
        return ORIGIN
    return PROGRAM
def mpv_args(audio_output='pipewire'):
    target=program_target()
    if target is None:return []
    if audio_output not in ('pipewire','pulse'):raise RuntimeError('unsupported native program backend')
    return ['--audio-device='+audio_output+'/'+target]
def program_env(env):
    target=program_target()
    if target is None:return env
    return {**env,'PULSE_SINK':target}
def source_percent(value):
    if type(value) is not int or not 0<=value<=100:raise ValueError('invalid source volume')
    return value if active() else (value*75+50)//100
def source_read(value):
    if type(value) is not int:return None
    return min(100,max(0,value)) if active() else min(100,max(0,(value*100+37)//75))
def radio_percent(value):
    if type(value) is not int or not 0<=value<=100:raise ValueError('invalid radio volume')
    return value if active() else value*.75
def webcast_source_gain(value,reference):
    if type(value) is not int or not 0<=value<=100:raise ValueError('invalid source volume')
    return (value/100)**3 if active() else (((value*75+50)//100)/reference)**3

def program_render_identity(properties,receipt=None):
    r=active() if receipt is None else receipt
    return bool(r and properties.get('node.name')==PROGRAM+'.render' and str(properties.get('object.serial',''))==str(r.get('programRenderSerial')))

def verify_link_graph(graph,sinks,inputs,receipt):
    """Validate observed native link metadata before writing active marker, not actual PCM."""
    nodes={x['id']:x.get('info',{}).get('props',{}) for x in graph if x.get('type')=='PipeWire:Interface:Node'}
    ports={x['id']:x.get('info',{}).get('props',{}) for x in graph if x.get('type')=='PipeWire:Interface:Port'}
    names={}
    for key,p in nodes.items():
        if p.get('node.name') in (receipt['physicalUID'],FINAL,PROGRAM,FINAL+'.render',PROGRAM+'.render'):
            if p['node.name'] in names:raise RuntimeError('duplicate graph node')
            names[p['node.name']]=key
    if set(names)!={receipt['physicalUID'],FINAL,PROGRAM,FINAL+'.render',PROGRAM+'.render'}:raise RuntimeError('missing final graph node')
    for node,field in [(FINAL+'.render','finalRenderSerial'),(PROGRAM+'.render','programRenderSerial')]:
        if str(nodes[names[node]].get('object.serial'))!=str(receipt[field]):raise RuntimeError('native filter identity changed')
    actual_sinks={x['name']:x for x in sinks}
    if not all(n in actual_sinks for n in (receipt['physicalUID'],FINAL,PROGRAM)):raise RuntimeError('missing Pulse sink')
    if actual_sinks[receipt['physicalUID']].get('monitor_source')!=receipt['referenceUID']:raise RuntimeError('wrong actual physical reference')
    links=[]
    for x in graph:
        if x.get('type')!='PipeWire:Interface:Link':continue
        info=x.get('info',{})
        if info.get('state') not in ('active','paused'):continue
        op=info.get('output-port-id');ip=info.get('input-port-id')
        out=info.get('output-node-id');dest=info.get('input-node-id')
        links.append((out,dest,ports.get(op,{}).get('audio.channel'),ports.get(ip,{}).get('audio.channel')))
    for render,target in [(FINAL+'.render',receipt['physicalUID']),(PROGRAM+'.render',FINAL)]:
        found=[(dest,oc,ic) for out,dest,oc,ic in links if out==names[render]]
        want=[(names[target],'FL','FL'),(names[target],'FR','FR')]
        if sorted(found)!=sorted(want):raise RuntimeError('unexpected native final link target/channel')
    # Hardware master remains owner setting; no setter. Reject bypass by identified managed streams.
    for x in inputs:
        prop=x.get('properties',{})
        if prop.get('node.name')==PROGRAM+'.render':
            if not program_render_identity(prop,receipt) or str(x.get('sink'))!=str(actual_sinks[FINAL]['index']):raise RuntimeError('program duck render target not verified')
    return True

