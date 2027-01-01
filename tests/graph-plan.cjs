'use strict';
// Neutral fixture. Run with the existing Python NetworkX and optional dedicated
// released Fast Downward/Unified Planning providers; no live data or credentials.
const assert=require('node:assert/strict');
const planner=require('../modules/intelligence/graph-path.cjs');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const python=process.argv[2],planningPython=process.argv[3]||python;
if(!python)throw Error('Usage: node tests/graph-plan.cjs <python-with-networkx> [python-with-fast-downward]');
const cfg={python,planningPython};
const snapshot={status:'ok',mapFrame:'neutral',inventoryRevision:'neutral',nodes:[{id:'a',name:'sample object',type:'physical'},{id:'b',name:'sample surface',type:'physical'},{id:'c',name:'sample room',type:'physical'},{id:'d',name:'unrelated',type:'physical'},{id:'e',name:'ambiguous',type:'physical'},{id:'f',name:'ambiguous',type:'physical'}],edges:[{from:'a',to:'c',predicate:'present-in',status:'proposed',ref:'direct'},{from:'a',to:'b',predicate:'rests on',status:'proposed',ref:'one'},{from:'b',to:'c',predicate:'present-in',status:'proposed',ref:'two'},{from:'a',to:'b',predicate:'forbidden',status:'withdrawn',ref:'withdrawn'}]};
(async()=>{
 const direct=await planner.query(snapshot,{from:'a',to:'c'},cfg);assert.equal(direct.algorithm,'networkx.shortest_path');assert.deepEqual(direct.hops.map(h=>h.records.map(e=>e.ref)),[['direct']]);
 const query={from:'sample object',to:'sample room',via:['sample surface'],legPredicates:['rests on','present-in']};
 const plan=await planner.query(snapshot,query,cfg);assert.equal(plan.status,'ok');assert.equal(plan.algorithm,'Fast Downward');assert.equal(plan.fullValidation,'ValidationResultStatus.VALID');assert.deepEqual(plan.nodes.map(n=>n.id),['a','b','c']);assert.deepEqual(plan.hops.map(h=>h.records.map(e=>e.ref)),[['one'],['two']]);assert.deepEqual(plan.legBoundaries,[1,2]);assert.ok(plan.hops.flatMap(h=>h.records).every(e=>e.status==='proposed'));
 const denied=await planner.query(snapshot,{...query,legPredicates:['forbidden','present-in']},cfg);assert.equal(denied.status,'no-recorded-constrained-path');assert.equal(denied.plannerStatus,'PlanGenerationResultStatus.UNSOLVABLE_PROVEN');
 assert.equal((await planner.query(snapshot,{...query,via:['ambiguous']},cfg)).status,'unresolved-path-waypoints');assert.equal((await planner.query(snapshot,{...query,legPredicates:['rests on']},cfg)).status,'invalid-leg-predicates');
 const stage=fs.mkdtempSync(path.join(os.tmpdir(),'housebot-graph-plan-layout-'));try{
  const installed=path.join(stage,'turtle-hares','HousebotConversation'),helper=path.join(stage,'housebot','research','standard-task-planner');fs.mkdirSync(installed,{recursive:true});fs.mkdirSync(helper,{recursive:true});
  fs.copyFileSync(require.resolve('../modules/intelligence/graph-path.cjs'),path.join(installed,'graph-path.cjs'));fs.copyFileSync(path.join(__dirname,'../modules/intelligence/graph_path.py'),path.join(installed,'graph_path.py'));fs.copyFileSync(path.join(__dirname,'../modules/intelligence/graph_plan.py'),path.join(helper,'graph_plan.py'));
  const actualLayout=require(path.join(installed,'graph-path.cjs')),verified=await actualLayout.query(snapshot,query,cfg);assert.equal(verified.status,'ok');assert.equal(verified.fullValidation,'ValidationResultStatus.VALID');assert.deepEqual(verified.hops.map(h=>h.records.map(e=>e.ref)),[['one'],['two']]);
 }finally{fs.rmSync(stage,{recursive:true,force:true})}
 console.log('PASS installed H/T layout, native constrained advisory query, full independent symbolic validation, exact provenance, impossible predicate, ambiguous waypoint, simple NetworkX unchanged');
})().catch(e=>{console.error(e);process.exitCode=1});
