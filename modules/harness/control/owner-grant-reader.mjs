import {readFile,} from 'node:fs/promises'
import {readFileSync} from 'node:fs'
export function ownerGrantReader({file,owner}){
 const resolve=(raw,id,current)=>{const db=JSON.parse(raw),g=db.grants.find(x=>x.viewerId===id&&x.owner===current);if(!g||owner()!==current)return null;return {viewerId:g.viewerId,owner:g.owner,scope:g.scope,pk:g.pk}}
 const initial=id=>typeof id==='string'&&owner()||null
 return {async lookup(id){const current=initial(id);if(!current)return null;try{return resolve(await readFile(file,'utf8'),id,current)}catch(e){if(e.code==='ENOENT')return null;throw e}},lookupSync(id){const current=initial(id);if(!current)return null;try{return resolve(readFileSync(file,'utf8'),id,current)}catch(e){if(e.code==='ENOENT')return null;throw e}}}
}
