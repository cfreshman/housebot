export async function seed(space){
 const run=space.run
 const people=[['Scout','Observation review','Ready'],['Relay','Home coordinator','Working'],['Atlas','Mapping','Offline']]
 for(const [title,i,state] of [['Check microphone timing',0,'todo'],['Review the room map',2,'review'],['Verify camera coverage',1,'doing']]){
  await run('board.save',{title,owner:people[i][0],kind:'card',state,id:crypto.randomUUID(),version:0})
 }
 await run('project_create',{title:'Room coverage',origin:'Generated example',requestKey:crypto.randomUUID(),files:[{path:'README.md',content:'Two overlapping views. Check the room boundaries before using metric distances.'}]})
 await run('table.save',{base:0,key:crypto.randomUUID(),item:{id:crypto.randomUUID(),title:'Microphone timing',body:'Check the clock basis before comparing two audio tracks.',kind:'note',x:0,y:0,z:0,width:240,height:160,revision:1}})
 await run('message',{id:crypto.randomUUID(),thread:'local',body:'Compare the two views after verifying their clocks.'})
}
