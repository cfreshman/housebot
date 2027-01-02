import readline from 'node:readline';
const rows=[{id:'fixture:bulb',deviceId:'fixture:bulb',provider:'fixture-kasa',kind:'light',label:'Kitchen bulb',capability:{power:true,brightness:true,hueSaturation:true,colorTemperature:{minK:2500,maxK:6500}},location:null},{id:'fixture:plug',deviceId:'fixture:plug',provider:'fixture-kasa',kind:'switch',label:'Lamp plug',capability:{power:true},location:null}];
const values={'fixture:bulb':{power:false,brightness:55,temperatureK:3000,color:null},'fixture:plug':{power:false}};
for await(const line of readline.createInterface({input:process.stdin})){
 const r=JSON.parse(line);let data;
 if(r.op==='discover')data={devices:rows};
 else if(r.op==='read')data={available:true,state:values[r.endpoint],reportedAtMs:Date.now()};
 else if(r.op==='write'){Object.assign(values[r.endpoint],r.state);data={accepted:true}}
 else throw Error('Bad request');
 console.log(JSON.stringify({id:r.id,ok:true,data}));
}
