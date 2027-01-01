const directory = 'reconstruction/viewset/'
const nativeSlots = {front: 0, left: 1, back: 2, right: 3}
const panelNames = Object.keys(nativeSlots)
const modes = {2: 'two-view', 3: 'three-view', 4: 'four-view'}
const sourceFor = view => view==='front' ? 'ming.png' : view==='back' ? 'opposite.png' : directory+view+'.png'
const sameList = (a,b) => Array.isArray(a) && a.length===b.length && a.every((value,index)=>value===b[index])

export async function readKiosk3DConditioning(value,declared,readJson,archiveSha){
 if(value?.mode==='image-first-mlx-pbr'){
  const method='image-first-mlx-pbr-v1',pfile='reconstruction/mlx-provenance.json',angles=[0,90,180,270],digest=n=>declared.get(n)?.sha256;
  if(value.provenance!==pfile||!sameList(value.sourceImages,['ming.png'])||!sameList(value.paintViews,angles))throw Error('Invalid image-first MLX conditioning manifest.');
  const [p,m]=await Promise.all([readJson(pfile),readJson('generation-method.json')]);
  if(p.method!==method||m.generationVersion!==method||p.sourceImage!=='ming.png'||p.sourceImageSHA256!==digest('ming.png')||p.promptSHA256!==digest('prompt.txt')||m.promptSha256!==digest('prompt.txt')||p.shapeSHA256!==digest('reconstruction/shape.glb')||p.outputSHA256!==digest('sculpture.glb')||p.outputSHA256!==digest('reconstruction/scene.glb')||p.outputSHA256!==digest('reconstruction/textured.glb')||!sameList(p.cameras?.azimuths,angles)||!Array.isArray(p.paintViews)||p.paintViews.length!==4)throw Error('Invalid image-first MLX provenance.');
  const paintImages=p.paintViews.map((r,i)=>{const albedo='reconstruction/paint-albedo-'+i+'.png',mr='reconstruction/paint-mr-'+i+'.png';if(r.azimuth!==angles[i]||r.albedo!==albedo||r.metalRoughness!==mr||r.albedoSHA256!==digest(albedo)||r.metalRoughnessSHA256!==digest(mr)||!digest(albedo)||!digest(mr))throw Error('Invalid MLX paint view provenance.');return {name:albedo,azimuth:r.azimuth,sha256:r.albedoSHA256}})
  return {mode:value.mode,sourceImages:['ming.png'],paintViews:angles,paintImages,provenance:pfile,generationVersion:method}
 }
 if(!value || (!Object.hasOwn(value,'viewset') && !Object.hasOwn(value,'nativeViews')))return undefined
 const {mode,nativeViews,sourceImages,sameImageProbability,viewset}=value
 if(!Array.isArray(nativeViews) || nativeViews.length<2 || nativeViews.length>4
     || new Set(nativeViews).size!==nativeViews.length
     || nativeViews.some((view,index)=>!Object.hasOwn(nativeSlots,view)
       || (index>0 && nativeSlots[view]<=nativeSlots[nativeViews[index-1]]))
     || mode!==modes[nativeViews.length] || sameImageProbability!==null
     || viewset!==directory+'provenance.json' || !sameList(sourceImages,nativeViews.map(sourceFor))){
  throw Error('Invalid multi-view conditioning manifest.')
 }
 const [provenance,review,slots]=await Promise.all([readJson(viewset),readJson(directory+'review.json'),readJson(directory+'slots.json')])
 // The owner approved this exact pre-v2 experiment. Preserve its truthful historical
 // review summary; other archive bytes must satisfy the normal live-v2 contract.
 const historical=archiveSha==='8e43c99948335bae66837eb4787c4a7e8b1c854c48f6372fe331b989fb547954'
   && provenance?.origin==='historical-three-painted-experiment'
   && review?.kind==='historical-jev-decision-summary' && review.rawResponseAvailable===false
   && review.model==='Jev' && review.exactModelVersion===null && review.threshold===0.7;
 if(provenance?.version!==2 || !sameList(provenance.accepted,nativeViews)
    || !sameList(provenance.layout,['front','right','back','left'])
    || provenance.reviewSHA256!==declared.get(directory+'review.json')?.sha256
    || !Array.isArray(review?.accepted) || !Array.isArray(review?.rejected)
    || review.ready!==true || (!historical && (review.ok!==true || review.model!=='jev-1.16.0'))
    || !sameList([...review.accepted].sort(),[...nativeViews].sort())
    || !sameList([...review.rejected].sort(),panelNames.filter(view=>!nativeViews.includes(view)).sort())
    || !Array.isArray(slots) || slots.length!==nativeViews.length){
  throw Error('Invalid multi-view conditioning provenance.')
 }
 if(provenance.mirrorCorrections!==undefined){
  const c=provenance.mirrorCorrections,original=await readJson(directory+'original-review.json'),after=await readJson(directory+'mirror-recheck.json')
  const rawSha=declared.get(directory+'original-sheet.png')?.sha256,finalSha=declared.get(directory+'sheet.png')?.sha256
  if(!c||typeof c!=='object'||!Object.keys(c).length||provenance.originalSheetSHA256!==rawSha||provenance.originalReviewSHA256!==declared.get(directory+'original-review.json')?.sha256||provenance.mirrorRecheckSHA256!==declared.get(directory+'mirror-recheck.json')?.sha256||provenance.mirrorAttemptSHA256!==declared.get(directory+'mirror-attempt.json')?.sha256||JSON.stringify(c)!==JSON.stringify(review.mirrorCorrections))throw Error('Invalid mirror correction provenance.')
  for(const [view,r] of Object.entries(c)){
   const pre=original.scores?.[view],post=after.scores?.[view]
   if(!['right','left'].includes(view)||!nativeViews.includes(view)||r.transform!=='horizontal-flip'||!original.rejected?.includes(view)||!after.accepted?.includes(view)||!(pre?.mirrorExpected>=original.threshold)||!(post?.expected>=review.threshold&&post?.sameOrientation>=review.threshold)||JSON.stringify(pre)!==JSON.stringify(r.original)||JSON.stringify(post)!==JSON.stringify(r.rechecked)||JSON.stringify(review.scores?.[view])!==JSON.stringify(post)||r.sourceSheetSHA256!==rawSha||r.resultSheetSHA256!==finalSha||r.conditionedPanelSHA256!==declared.get(directory+view+'.png')?.sha256)throw Error('Mirror correction did not prove expected native view.')
  }
 }
 for(const [index,view] of nativeViews.entries()){
  const source=declared.get(sourceFor(view))
  const effective=declared.get(directory+'effective-'+view+'.png')
  // This immutable experimental run recorded the masked RGBA and cleaned tensor
  // input separately. Verify both recorded hashes rather than relabeling them.
  const conditioned=historical?declared.get(directory+view+'-rgba.png'):effective
  if(!source || !effective || source.sha256!==provenance.paintedSHA256?.[view]
     || !conditioned || conditioned.sha256!==provenance.conditioningSHA256?.[view] || (historical && (slots[index]?.rgbaSHA!==conditioned.sha256 || slots[index]?.cleanedSHA!==effective.sha256))
     || provenance.nativeSlots?.[view]!==nativeSlots[view]
     || slots[index]?.view!==view || slots[index]?.index!==nativeSlots[view]){
   throw Error('Mismatched multi-view conditioning image or slot.')
  }
 }
 return {mode,nativeViews,sourceImages,sameImageProbability,viewset,...(historical?{reviewKind:'historical-jev-decision-summary'}:{})}
}
