// Housebot's existing authenticated owner provider calls this dispatcher after
// admission. The app and the agent use the exact same operations and state.
// No additional API server, account or device authorization system.
export function createLightOperations(controller){
 return async function lightOperation({op,input={}}){
  if(op==='lights.list'){
   const endpoints=controller.list();
   return {devices:await Promise.all(endpoints.map(x=>controller.read(x.id)))}
  }
  if(op==='lights.get')return controller.read(input.id);
  if(op==='lights.set')return controller.set(input.id,input.state,{...(input.actionId?{actionId:input.actionId}:{})});
  throw Error('Unknown light operation')
 }
}
