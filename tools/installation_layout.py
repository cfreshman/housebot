"""Integration edits for the compatibility build. The source snapshot stays auditable."""
from pathlib import Path
import posixpath
import re

def change(text, old, new):
    if text.count(old)!=1:
        raise ValueError('Expected exactly one existing integration point: '+old[:68])
    return text.replace(old,new,1)

# Keep one endpoint in the installed config loader for ESM and CJS callers.
CONTROLLER_CLIENTS={
    'T/Kiosk-2/generate.mjs','T/Station/experimental/agent-roster-read.mjs',
    'T/agent-guides.mjs','T/bridge.mjs','T/control/agent-stop.mjs',
    'T/control/desktop-link.mjs','T/control/health.mjs','T/control/restart-wrapup.mjs',
    'T/project-store.mjs','T/server.mjs',
}

def apply(key,raw):
    if key in CONTROLLER_CLIENTS:
        text=raw.decode('utf8')
        spec=posixpath.relpath('T/config/machines.mjs',posixpath.dirname(key))
        if not spec.startswith('.'):spec='./'+spec
        # Reviewed owner-workspace templates already use the configured controller.
        normalized_import="import {machine as hbController} from '"+spec+"'"
        if key=='T/server.mjs' and text.count(normalized_import)==1 and text.count("const host='127.0.0.1', port=hbController.controllerPort;")==1 and "const host='127.0.0.1', port=3210;" not in text:
            return raw
        if key=='T/bridge.mjs' and text.count(normalized_import)==1 and text.count('hbController.controllerOrigin')==1 and not re.search(r"'http://127\.0\.0\.1:3210[^']*'",text):
            return raw
        if key in {'T/server.mjs','T/bridge.mjs'} and 'hbController' in text:
            raise ValueError('Incomplete controller normalization: '+key)
        if key=='T/server.mjs':
            text=change(text,"const host='127.0.0.1', port=3210;","const host='127.0.0.1', port=hbController.controllerPort;")
            text=text.replace('Check that port 3210 is free.',"Check that port '+port+' is free.")
        else:
            text,n=re.subn(r"'http://127\.0\.0\.1:3210([^']*)'",lambda m:
                'hbController.controllerOrigin'+("+'"+m[1]+"'" if m[1] else ''),text)
            if not n:raise ValueError('Controller client changed: '+key)
            text=text.replace('Expected turtle-hares on port 3210.',"Expected housebot harness on port '+hbController.controllerPort+'.")
        return ("import {machine as hbController} from '"+spec+"'\n"+text).encode('utf8')

    if key not in {'T/control/bridge-deps.cjs','T/config/machines.cjs','T/hub/server-entry.mjs','T/mcp.cjs',
                   'H/research/housebot-app-stage/housebot-provider.mjs','H/research/housebot-app-stage/publisher-entry.mjs'}:
        return raw
    text=raw.decode('utf8')
    if key=='T/control/bridge-deps.cjs':
        text=change(text,"const installed=join(homedir()", """// A staged SDK can live independently of the application and the user's state.
if(process.env.HOUSEBOT_BRIDGE_PACKAGE){
 const sdk=process.env.HOUSEBOT_BRIDGE_PACKAGE
 if(!require('node:path').isAbsolute(sdk)||!existsSync(sdk))throw Error('Configured bridge package is unavailable.')
 module.exports=createRequire(sdk)
 return
}
const installed=join(homedir()""")
    if key=='T/config/machines.cjs':
        text=change(text,"const localPath=path.join(__dirname,'local.json');","""const localPath=process.env.HOUSEBOT_MACHINE_CONFIG||path.join(__dirname,'local.json');
if(process.env.HOUSEBOT_MACHINE_CONFIG&&!path.isAbsolute(localPath))throw Error('Use an absolute machine configuration path.');""")
        text=change(text,'module.exports=Object.freeze({...defaults,...local});',"""const controllerPort=Number(process.env.HOUSEBOT_CONTROLLER_PORT||local.controllerPort||3210)
const controllerOrigin='http://127.0.0.1:'+controllerPort
module.exports=Object.freeze({...defaults,...local,controllerPort,controllerOrigin});""")
    if key=='T/hub/server-entry.mjs':
        text=change(text,"const stateDir=process.env.TH_STATE","const stateDir=process.env.HOUSEBOT_RELAY_STATE||process.env.TH_STATE")
        text=change(text,"if(!stateDir||!stateDir.startsWith('/var/lib/turtle-hares/'))", """const base=resolve(process.env.HOUSEBOT_RELAY_BASE||'/var/lib/turtle-hares')
if(!stateDir||!resolve(stateDir).startsWith(base+sep))""")
        text=change(text,"import {resolve} from 'node:path'","import {resolve,sep} from 'node:path'")
        text=change(text,'process.env.TH_PORT||3877','process.env.HOUSEBOT_RELAY_PORT||process.env.TH_PORT||3877')
        text=change(text,'Turtle Hares local service listening','housebot local relay listening')
    if key=='T/mcp.cjs':
        text=change(text,"const address='http://127.0.0.1:3210/api/';","""const address=require('./config/machines.cjs').controllerOrigin+'/api/';""")
        text=text.replace('Unexpected service on port 3210.',"Unexpected service at '+address+'.")
        text=change(text,'try{return await ping()}catch{',"""try{return await ping()}catch(error){
    if(process.env.HOUSEBOT_EXISTING_ONLY==='1')throw error;""")
    if key=='H/research/housebot-app-stage/housebot-provider.mjs':
        text=change(text,"origin='http://127.0.0.1:18773'","origin=process.env.HOUSEBOT_STATION_ORIGIN||'http://127.0.0.1:18773'")
    if key=='H/research/housebot-app-stage/publisher-entry.mjs':
        declaration="""const station=new URL(process.env.HOUSEBOT_STATION_ORIGIN||'http://127.0.0.1:18773')
if(station.protocol!=='http:'||station.hostname!=='127.0.0.1')throw Error('Local Station required')"""
        prior_fetch="fetch('http://127.0.0.1:18773/api/housebot',"
        normalized_fetch="fetch(new URL('/api/housebot',station),"
        if text.count(declaration)==1 and text.count(normalized_fetch)==1 and text.count(prior_fetch)==0:
            # Canonical publisher source now contains the exact existing compatibility normalization.
            return raw
        text=change(text,"const baseProvide=createLocalHousebotProvider(",declaration+"\nconst baseProvide=createLocalHousebotProvider(")
        text=change(text,prior_fetch,normalized_fetch)
    return text.encode('utf8')
