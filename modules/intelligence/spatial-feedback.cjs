// Public failure vocabulary for spatial queries. Never copy arbitrary exception
// text, coordinates, IDs from tool arguments or subprocess output to diagnostics.
const {appendFileSync}=require('node:fs')
const path=require('node:path')
const planning=new Map([
 ['Provide two Box receipts.','provide two native Box evidence IDs'],
 ['Unauthorized camera source.','choose an authorized camera'],
 ['Unexpected query argument.','use only fields for this operation'],
 ['Ordered camera crop required.','supply one camera and an ordered crop'],
 ['Relation requires two anchors and at most one viewpoint.','supply two anchors and only one viewpoint'],
 ['Distinct authorized source observations required.','use a different authorized camera for each observation'],
 ['Decision receipt supplies the center point.','omit uv and region when using a decision'],
 ['Provide an authorized source and one image point or crop.','choose one camera and either uv or region'],
 ['Decision receipt supplies exact crop.','omit region and ray receipt when using a decision'],
 ['Choose a prior ray receipt or a current crop.','omit the camera and crop when using a prior ray'],
 ['Ordered depth interval required.','choose positive increasing depth bounds'],
 ['Spatial query not configured.','spatial service not configured'],
 ['Qualitative spatial queries unavailable.','qualitative spatial service unavailable'],
 ['No current scanned mesh configured.','current scan unavailable'],
 ['Unexpected spatial evidence.','unexpected output schema']
])
const geometry=new Map([
 ['choose two box decisions','choose the two native Box evidence IDs'],
 ['unusable box geometry','no verified image bounds on this Box'],
 ['two decision IDs required','provide two Box evidence IDs'],
 ['unknown decision receipt','use the original decision evidence ID'],
 ['select an authorized source from this decision','select the authorized camera used for this decision'],
 ['decision source unavailable or ambiguous','select one exact view of the requested camera'],
 ['decision receipt does not contain an exact crop or box','use a decision with an exact crop or box'],
 ['exact decision frame optical witness unavailable','frame has no exact alignment witness'],
 ['corroboration must be another camera','corroboration requires a different camera'],
 ['crop center outside verified calibrated support','crop center outside calibrated area'],
 ['crop outside verified lens support','crop outside calibrated lens area'],
 ['pixel outside calibrated support','image point outside calibrated area'],
 ['exact current frame did not match verified registration','camera alignment changed or unverified'],
 ['current camera registration not verified','current camera registration unavailable'],
 ['exact decision registration no longer available','exact historical camera profile unavailable'],
 ['registration history digest mismatch','stored camera profile does not match the record'],
 ['incomplete verified optical binding','incomplete camera registration evidence'],
 ['source not available to this tool scope','select an authorized source'],
 ['unknown camera','camera absent from the current map'],
 ['invalid map basis','invalid map alignment'],
 ['map basis changed','map basis changed during calculation'],
 ['map changed during planning','map revision changed during planning'],
 ['map changed during projection','map revision changed during projection'],
 ['map changed during candidate projection','map revision changed during candidate projection'],
 ['optical state changed during planning','camera registration changed during planning'],
 ['no validated lens registration','no validated lens registration'],
 ['unvalidated alternate lens','alternate lens has no matching calibration'],
 ['invalid calibration error','invalid calibration residual'],
 ['degenerate crop','projected crop has no area'],
 ['spatial receipt integrity mismatch','stored spatial result failed validation'],
 ['decision receipt integrity mismatch','stored decision failed validation'],
 ['ray evidence required','use a stored ray or crop decision'],
 ['horizontal viewpoint direction undefined','viewpoint has no horizontal direction'],
 ['positive increasing depth interval required','choose positive increasing depth bounds'],
 ['finite vector required','expected finite coordinates'],
 ['ordered normalized region required','ordered image rectangle required'],
 ['camera viewpoint ID required','choose a camera viewpoint ID'],
 ['unknown measured anchor ID','choose an existing measured anchor'],
 ['use pin name/ID, measured surface/camera ID, or explicit point/radius','choose a pin or measured anchor or explicit point with radius'],
 ['explicit viewpoint and facing target required','supply viewpoint and facing target'],
 ['map changed','map changed during calculation'],
 ['ray evidence altered or map changed','ray evidence and map revision do not match'],
 ['decision lens authority conflicts','lens revisions disagree'],
 ['closer_to needs A, B and reference','supply a and b and reference'],
 ['between needs B and reference','supply b and reference'],
 ['toward/away requires reference target','supply a reference target']
])
function classify(error,stage){
 if(error?.name==='AbortError'||error?.code==='ABORT_ERR')return 'cancelled'
 if(error?.code==='ERR_CHILD_PROCESS_STDIO_MAXBUFFER')return 'response size exceeded'
 if(error?.killed||error?.code==='ETIMEDOUT')return 'spatial process timed out or was stopped'
 if(error?.name==='ZodError')return 'check operation fields and value types'
 const fixed=planning.get(error?.message)
 if(fixed)return fixed
 if(stage==='compute'&&typeof error?.stderr==='string'){
  const last=error.stderr.trimEnd().split(/\r?\n/).at(-1)
  if(last.startsWith('ValueError: ')){
    const label=geometry.get(last.slice('ValueError: '.length))
    if(label)return label
  }
  if(last.startsWith('FileNotFoundError: '))return 'required local geometry or receipt unavailable'
  if(last.startsWith('KeyError: '))return 'missing geometry or operation field'
 }
 return stage==='validate'?'invalid spatial request':'spatial result unavailable'
}
function record(cfg,operation,stage,reason,start,basis){
 try{
  const run=cfg.actorContext?.run
  const line={at:Date.now(),operation,stage,reason,elapsedMs:Date.now()-start}
  if(['current','decision','retained-ray'].includes(basis))line.inputBasis=basis
  if(typeof run==='string'&&/^[0-9a-f]{8}-[0-9a-f-]{27}$/.test(run))line.run=run
  appendFileSync(path.join(path.dirname(cfg.spatialQueryScript),'spatial-query-status.jsonl'),JSON.stringify(line)+'\n')
 }catch{}
}
module.exports={record,classify}
