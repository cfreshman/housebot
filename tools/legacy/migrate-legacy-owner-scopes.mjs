import assert from 'node:assert/strict';
/** Pure, evidence-gated transformation of the original owner-app enrollment schema.
 * Do not apply to unknown issuer formats, a different owner or an explicit scope.
 * The caller must authenticate current owner and verify historical issuer provenance.
 */
export function migrateLegacyOwnerScopes(text,currentOwner,{originalOwnerOnlyIssuerProven=false}={}){
 assert(originalOwnerOnlyIssuerProven===true,'Original owner-only issuance provenance required');
 assert(typeof currentOwner==='string'&&currentOwner.length>0,'Current paired owner required');
 const db=JSON.parse(text);assert(Array.isArray(db.grants),'Invalid pairing registry');
 const eligible=g=>g?.owner===currentOwner&&!Object.hasOwn(g,'scope')&&Object.keys(g).sort().join(',')==='hash,owner,pk,viewerId'&&/^[a-f0-9]{64}$/.test(g.hash)&&/^B[\w-]{86}$/.test(g.pk)&&/^[a-f0-9-]{36}$/.test(g.viewerId);
 assert.equal(new Set(db.grants.map(g=>g.viewerId)).size,db.grants.length,'Ambiguous viewer identity');
 const candidates=db.grants.filter(eligible);let out=text;
 for(const row of candidates){const old=JSON.stringify(row);assert.equal(out.split(old).length,2,'Original exact owner enrollment is not uniquely represented');out=out.replace(old,JSON.stringify({...row,scope:'housebot-app'}))}
 const next=JSON.parse(out);
 assert.deepEqual(Object.keys(next),Object.keys(db));
 for(const k of Object.keys(db))if(k!=='grants')assert.deepEqual(next[k],db[k]);
 for(let i=0;i<db.grants.length;i++){const row=db.grants[i];assert.deepEqual(next.grants[i],eligible(row)?{...row,scope:'housebot-app'}:row);if(!eligible(row))assert(out.includes(JSON.stringify(row)),'Other enrollment bytes changed')}
 return {text:out,changed:candidates.length};
}