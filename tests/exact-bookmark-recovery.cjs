'use strict';
// Isolated exact saved receipt replay. No live MCP, model, capture, or graph mutation.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
if(!process.argv[3])throw Error('Pass the private active conversation module path explicitly');
const active=path.resolve(process.argv[3]);
const {createPages}=require('../modules/intelligence/scheduled-pages.cjs');
const {reopenExactBookmark}=require('../modules/intelligence/decision-knowledge-registration.cjs');
const adapter=require(active+'/decision-tool.cjs'),workspace=require(active+'/sensory-tools.cjs');
const z=require(active+'/node_modules/zod');
(async()=>{
 const fixture=JSON.parse(fs.readFileSync(process.argv[2],'utf8')); const cfg=fixture.config; const original=fixture.sources;
 const agent='isolated-bookmark-verification',actorContext={agent,run:'test',kind:'scheduled'};
 const pages=createPages();pages.attachReadingLinks(cfg,agent);pages.enableRecovery();
 const origin={tool:'get_knowledge',args:{kind:'decision',evidenceId:fixture.evidenceId}};
 const old=pages.keep('ask_decision',JSON.stringify({evidenceIds:{stored:fixture.evidenceId}}),original,origin);
 assert.equal(pages.inspect(old.pageToken,original),'available');assert.equal(pages.inspect(old.pageToken,[]),'scope-unavailable');assert.equal(pages.read(old.pageToken,[]),null);assert.equal(pages.inspect('unissued',original),'missing');
 const fresh=createPages();fresh.attachReadingLinks(cfg,agent);fresh.enableRecovery();
 assert.equal(fresh.inspect(old.pageToken,original),'missing');assert.equal(fresh.read(old.pageToken,original),null);assert.equal(fresh.readingScope(old.pageToken,[]),undefined);assert.equal(fresh.readingScope('unissued',original),undefined);
 const b=fresh.readingScope(old.pageToken,original);assert.deepEqual(b.action,origin);assert.deepEqual(b.required,original);
 let calls=0;const inspectAdapter={queryKnowledge:(...args)=>{calls++;return adapter.queryKnowledge(...args)}};
 const common={route:b.action,z,adapter:inspectAdapter,cfg,decisionBackend:'jev-reviewed',actorContext,sources:original,authorize:async()=>original,signal:undefined,stillAuthorized:checked=>!!fresh.readingScope(old.pageToken,checked),workspace};
 const outcome=await reopenExactBookmark(common);assert.equal(outcome?.result.status,'ok');assert.equal(outcome.result.observations.length,1);assert.equal(outcome.result.observations[0].id,fixture.evidenceId);assert.equal(calls,1);
 assert.equal(await reopenExactBookmark({...common,authorize:async()=>[]}),undefined);assert.equal(calls,2);
 assert.equal(await reopenExactBookmark({...common,route:{tool:'get_knowledge',args:{kind:'search',query:'not permitted by existing bookmarks'}}}),undefined);assert.equal(calls,2);
 assert.equal(await reopenExactBookmark({...common,decisionBackend:'not-available'}),undefined);assert.equal(calls,2);
 // Ordinary page and graph query shapes are not changed; exact existing cache remains retryable.
 const exact=pages.read(old.pageToken,original);assert.equal(exact.text,pages.read(old.pageToken,original).text);
 const large=pages.deliver('ask_decision',JSON.stringify({evidenceIds:{stored:fixture.evidenceId},fixture:'a'.repeat(4000)}),original,undefined,origin); const hdr=JSON.parse(large.text).pageRecovery;assert.equal(hdr.reopen.tool,'get_knowledge');assert.equal(hdr.reopen.args.kind,'page');assert.deepEqual(fresh.readingScope(hdr.reopen.args.pageToken,original).action,origin);
 console.log(JSON.stringify({scope:'isolated SQLite backup of actual stored native decision; no live MCP or model call',backend:'jev-reviewed',actualExactEvidenceRead:true,observationCount:outcome.result.observations.length,authorizedSourceCount:original.length,originalPageRetryable:true,unknownTokenRejected:true,scopeMismatchRejected:true,scopeChangedDuringReadRejected:true,broadSelectorNotAdded:true,missingBackendRejected:true,publishedReopenUsesRegisteredPageRoute:true}));
})().catch(error=>{console.error(error.name);process.exitCode=1});
