import {enroll,updateTopology,status,loadTopology,saveTopology,speakerGroupSchema,speakerGroupDescription} from './speaker-groups.mjs';
export {speakerGroupSchema,speakerGroupDescription};
export class SpeakerGroupController {
 constructor({path,registry=[]}){this.path=path;this.registry=registry.map(d=>({...d,online:false,ready:false}));this.serial=Promise.resolve();this.actual=new Map()}
 async start(){this.topology=enroll(await loadTopology(this.path),this.registry);await saveTopology(this.path,this.topology)}
 lookup(id){return this.registry.find(d=>d.id===id)}
 // Registry comes from existing authenticated enrollment, not self-described incoming device identity.
 async updateRegistry(registry){return this.enqueue(async()=>{this.registry=registry.map(d=>({...d,...this.actual.get(d.id)}));this.topology=enroll(this.topology,this.registry);await saveTopology(this.path,this.topology);return this.snapshot()});}
 setActual(id,entry){const d=this.lookup(id);if(!d)throw Error('unregistered playback endpoint');const actual={...entry};this.actual.set(id,actual);Object.assign(d,{online:!!actual.online,ready:!!actual.ready});}
 enqueue(fn){const task=this.serial.then(fn);this.serial=task.catch(()=>{});return task}
 async command(args){return this.enqueue(async()=>{
   const next=updateTopology(this.topology,this.registry,args);
   if(next.revision!==this.topology.revision){await saveTopology(this.path,next);this.topology=next;
      // Transport reconciles actual membership by established group identity; do not prematurely reset active routes.
      for(const d of this.registry){const old=this.actual.get(d.id)??{};if(!old.ready)this.setActual(d.id,{...old,reason:'topology changed; waiting for live route verification'});}
   }
   return this.snapshot();
 });}
 snapshot(){
   const desired=status(this.topology,this.registry);
   return {...desired,devices:desired.devices.map(d=>({...d,actual:this.actual.get(d.id)??{online:false,ready:false,reason:'not connected'}})),groups:desired.groups.map(g=>({...g,active_origin_members:g.device_ids.filter(id=>this.actual.get(id)?.originActive===true),active_render_members:g.device_ids.filter(id=>this.actual.get(id)?.renderActive===true),estimated_alignment_members:g.device_ids.filter(id=>this.actual.get(id)?.renderActive===true&&this.actual.get(id)?.alignment?.estimated===true),degraded_members:g.device_ids.filter(id=>Math.abs((this.actual.get(id)?.deadlineTelemetry?.timelineShiftMs??0)+(this.actual.get(id)?.deadlineTelemetry?.nativeTimelineShiftMs??0)+(this.actual.get(id)?.deadlineTelemetry?.nativePhysicalShiftMs??0))>10),aligned_members:g.device_ids.filter(id=>{
     const actual=this.actual.get(id);
     return actual?.online&&actual?.ready&&actual.revision===desired.revision&&actual.alignment?.acousticVerified===true
   })}))}
 }
}


