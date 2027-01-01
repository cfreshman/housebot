/* Canonical owner-approved Housebot definition. Read-only, ordinary paired sensing scope. */
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {createHash}=require('node:crypto');
function definition(z){return {name:'get_housebot_prompt',description:'Read the current canonical Housebot world-model definition and its content version. No arguments returns the complete definition. Supply knownVersion to check a previously retained definition; an unchanged version omits the definition. Set full:true to retrieve the complete definition even when unchanged.',schema:{knownVersion:z.string().regex(/^[a-f0-9]{64}$/i).optional(),full:z.boolean().optional()}}}
async function query(z,args,cfg){
 const v=z.object(definition(z).schema).strict().parse(args);
 if(typeof cfg.state!=='string'||!cfg.state)throw Error('Housebot definition unavailable.');
 const bytes=readFileSync(resolve(cfg.state,'..','docs',cfg.trigraphFirst===true?'HOUSEBOT-TRIGRAPH-PROMPT.md':'HOUSEBOT-PROMPT.md'));
 const version=createHash('sha256').update(bytes).digest('hex');
 if(v.knownVersion?.toLowerCase()===version&&v.full!==true)return {status:'unchanged',version,contentHash:version};
 return {status:'ok',version,contentHash:version,definition:bytes.toString('utf8')};
}
module.exports={definition,query};
