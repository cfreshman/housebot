import {pathToFileURL} from 'node:url'
import {isAbsolute} from 'node:path'

// The installed controller owns authorization and the deployment. Never accept a tool
// name from a browser. Each read shares only an already-running identical request.
export function controllerReads(path){
 function reader(operation){
  let inFlight
  return async()=>{
   if(!inFlight)inFlight=(async()=>{
     if(!isAbsolute(path))throw Error('Provide the absolute path of the existing controller module')
     const {withController}=await import(pathToFileURL(path))
     if(typeof withController!=='function')throw Error('Controller module unavailable')
     let result
     await withController(async call=>{result=await call(operation,{})})
     return result
   })().finally(()=>{inFlight=null})
   return inFlight
  }
 }
 return {roster:reader('agent_roster'),health:reader('system_health')}
}
