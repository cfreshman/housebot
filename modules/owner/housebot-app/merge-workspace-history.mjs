// Two authoritative existing histories, no copied legacy records. Merge only
// contiguous prefixes, retaining independent original source cursors.
export function mergeWorkspaceHistory({legacy,owner,cursor={},limit=40,thread='incumbent',query=''}){
 const ownerEntries=owner.messages.filter(m=>typeof m.body==='string'&&(thread==='incumbent'||m.target===thread)&&m.body.toLowerCase().includes(query.toLowerCase())).map(m=>({...m,stage:'stored',thread:m.target??null,agentKey:m.author?.kind==='agent'?m.author.id:m.target,author:m.author?.kind==='paired-owner-device'?'you':m.author?.id??'system'}))
 const streams=[{key:'legacy',entries:legacy.entries,before:legacy.before,start:cursor.legacy},{key:'owner',entries:ownerEntries,before:owner.before,start:cursor.owner}]
 const reverse=streams.map(s=>s.entries.slice().reverse()),counts=[0,0],entries=[]
 while(entries.length<limit){
  const a=reverse[0][counts[0]],b=reverse[1][counts[1]]
  if(!a&&!b)break
  const which=!b?0:!a?1:(Number(a.at)>=Number(b.at)?0:1)
  entries.push(reverse[which][counts[which]++])
 }
 const before={}
 for(let i=0;i<streams.length;i++){
  const s=streams[i],taken=counts[i]
  if(taken===s.entries.length)before[s.key]=s.before??null
  else if(taken)before[s.key]=reverse[i][taken-1].id
  else if(s.start!==undefined)before[s.key]=s.start
 }
 return {entries:entries.reverse(),before:before.legacy===null&&before.owner===null?null:before,draft:null,source:'incumbent-and-owner-device',capabilities:{draft:false,send:true}}
}
