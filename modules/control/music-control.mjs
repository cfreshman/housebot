import {radioUrl} from '../messages/site/public/radio-url.mjs'
import {machine} from '../config/machines.mjs'
const handle=v=>typeof v==='string'&&/^[a-z0-9_]{1,15}$/.test(v)
const int=(v,max)=>Number.isInteger(v)&&v>=0&&v<=max
const src=v=>['spotify','webcast','radio'].includes(v)
export async function selectMusicSource(control,source,station,{active=()=>true,defaultStation=machine.defaultWebcastStation,url}={}){
 if(!src(source)||station!==undefined&&(source!=='webcast'||!handle(station))||url!==undefined&&(source!=='radio'||!radioUrl(url)))throw Error('Use Spotify, a registered Webcast handle, or a Radio HTTP(S) URL.')
 if(!active())throw Error('The original music request has closed.')
 const current=await control('status')
 if(!active())throw Error('The original music request has closed.')
 if(source==='spotify'&&current.source==='spotify')return current
 if(source==='radio'){
   const requested=radioUrl(url||(current.source==='radio'&&current.radioUrl)||current.radioRecent?.[0]);if(!requested)throw Error('Which Radio stream? Give its URL.')
   if(current.source==='radio'&&current.radioUrl===requested)return current
   const result=await control('sourceSelect',{source,url:requested});if(result?.source!==source||result.radioUrl!==requested)throw Error('Radio source not confirmed.');return result
 }
 if(source==='webcast'){
   const requested=station||(current.source==='webcast'&&current.stationId)||current.lastWebcastStation||defaultStation
   if(!handle(requested))throw Error('Which Webcast station? Give its @handle.')
   if(current.source==='webcast'&&current.stationId===requested)return current
   const result=await control('sourceSelect',{source,station:requested})
   if(result?.source!==source||result.stationId!==requested)throw Error('Source switch not confirmed.')
   return result
 }
 const result=await control('sourceSelect',{source})
 if(result?.source!==source)throw Error('Source switch not confirmed.')
 return result
}
export async function playMusicSource(control,source,station,options={}){
 const s=await selectMusicSource(control,source,station,options)
 if(['playing','loading'].includes(s.state))return s
 if(options.active&&!options.active())throw Error('The original music request has closed.')
 const result=await control('play')
 if(result?.source!==source||!['playing','loading'].includes(result.state))throw Error('Playback not confirmed.')
 return result
}
export const isMusicTool=v=>['music_status','music_control'].includes(v)
const actionFields={play:['source','station','url'],pause:['source'],next:[],previous:[],seek:['positionMs'],volume:['volume'],repeat:['repeat'],shuffle:['shuffle'],sourceSelect:['source','station','url']}
export async function musicAction(op,args,control,options={}){
 const active=options.active||(()=>true)
 if(!active())throw Error('The original music request has closed.')
 if(!args||typeof args!=='object'||Array.isArray(args))throw Error('Invalid music arguments.')
 if(op==='music_status'){
   if(Object.keys(args).some(k=>k!=='stations')||args.stations!==undefined&&typeof args.stations!=='boolean')throw Error('Invalid status arguments.')
   return control(args.stations?'stations':'status')
 }
 const action=args.action
 if(op!=='music_control'||!Object.hasOwn(actionFields,action)||Object.keys(args).some(k=>k!=='action'&&!actionFields[action].includes(k)))throw Error('Invalid music operation.')
 if(action==='sourceSelect'||action==='play'&&args.source!==undefined){
   return action==='play'?playMusicSource(control,args.source,args.station,{...options,url:args.url}):selectMusicSource(control,args.source,args.station,{...options,url:args.url})
 }
 // A named-source pause is a request to pause that source, not to switch to it.
 // Accept the publicly advertised optional source when it is the active one;
 // otherwise leave current playback untouched and explain the mismatch.
 if(action==='pause'&&args.source!==undefined){
   if(!src(args.source))throw Error('Use a registered music source.')
   const current=await control('status')
   if(!active())throw Error('The original music request has closed.')
   if(current?.source!==args.source)throw Error('Requested source is not playing on Rain; current source is '+(src(current?.source)?current.source:'unknown')+'.')
   if(['paused','stopped'].includes(current.state))return current
 }
 if(args.station!==undefined||args.url!==undefined)throw Error('Provide a Webcast source for a station or Radio source for a URL.')
 const value=action==='seek'?args.positionMs:action==='volume'?args.volume:action==='repeat'?args.repeat:action==='shuffle'?args.shuffle:undefined
 if(action==='seek'&&!int(value,86400000)||action==='volume'&&!int(value,100)||action==='repeat'&&!['None','Playlist','Track'].includes(value)||action==='shuffle'&&typeof value!=='boolean')throw Error('Invalid control value.')
 const result=await control(action,value)
 if(!result||typeof result!=='object')throw Error('No confirmed result.')
 return result
}
const prop={source:{type:'string',enum:['spotify','webcast','radio']},url:{type:'string',description:'HTTP(S) internet-radio stream URL'},station:{type:'string',description:'Registered Webcast handle without @',pattern:'^[a-z0-9_]{1,15}$'},volume:{type:'integer',minimum:0,maximum:100},positionMs:{type:'integer',minimum:0,maximum:86400000},repeat:{type:'string',enum:['None','Playlist','Track']},shuffle:{type:'boolean'}}
export const musicStatusDescription='Read current Rain music source, track/station metadata, logical volume and supported controls. stations:true lists available Webcast stations. No playback change.'
export const musicControlDescription='On an explicit current owner request only, control Rain music. Play/pause/volume on all sources. For a general pause set only action: pause. To pause a specifically named source, optionally supply source; a mismatching source will not switch or pause another source. Spotify may also support next, previous, seek, repeat, shuffle. SourceSelect switches Spotify/Webcast/Radio, using a Webcast handle or a Radio stream URL. Play with source selects that source and starts/resumes it. Radio accepts HTTP(S) stream URLs; no named song search. Do not repeat an unconfirmed action.'
export const musicTools=[{type:'function',function:{name:'music_status',description:musicStatusDescription,parameters:{type:'object',properties:{stations:{type:'boolean'}},additionalProperties:false}}},{type:'function',function:{name:'music_control',description:musicControlDescription,parameters:{type:'object',properties:{action:{type:'string',enum:Object.keys(actionFields)},...prop},required:['action'],additionalProperties:false}}}]
