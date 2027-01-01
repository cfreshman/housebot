// Candidate only. The producer supplies its camera manifest and the painted
// sheet. Keep view identity from the cameras through to native model slots.
export const viewNames=Object.freeze(['front','right','back','left'])
export const defaultViewThreshold=0.7

export function sheetPanels(width,height,layout){
 if(!Number.isSafeInteger(width)||!Number.isSafeInteger(height)||width<2||height<2||
    !Array.isArray(layout)||layout.length!==4||new Set(layout).size!==4||layout.some(name=>!viewNames.includes(name)))throw Error('Invalid orthographic sheet layout')
 return layout.map((view,index)=>{
  const column=index%2,row=Math.floor(index/2)
  const left=Math.floor(width*column/2),top=Math.floor(height*row/2)
  return {view,left,top,width:Math.floor(width*(column+1)/2)-left,height:Math.floor(height*(row+1)/2)-top}
 })
}

export function viewQuestions(view){
 if(!viewNames.includes(view))throw Error('Unknown camera direction')
 // The rough mesh supplies only overall pose and camera direction; Ming may repair geometry.
 return {
  "expected": {
    "type": "noul",
    "instructions": "Does the colored object preserve the rough guide’s basic overall pose and orientation?",
    "criteria": {
      "true": "The main mass and overall pose of the object are oriented the same way. The colored object may correct rough geometry and add realistic details, even when the exact silhouette or individual parts change.",
      "false": "The colored object is turned, flipped, or posed in a substantially different way from the rough guide."
    }
  },
  ...(['right','left'].includes(view)?{mirrorExpected:{type:'noul',instructions:'Would horizontally flipping the painted object produce the correct camera view shown in the gray guide?',criteria:{true:'The flipped painted view would have the same facing direction, camera angle and visible physical side as the guide; rough geometry may be repaired.',false:'A flip would not recover the guide camera view, because the object is viewed from a different angle, side, or end, or would have incorrect asymmetric visible details.'}}}:{}),
  "sameOrientation": {
    "type": "noul",
    "instructions": "Do the rough gray guide and the painted object show the same general camera angle and facing direction?",
    "criteria": {
      "true": "The two images look at the same side or end of the object. The rough guide can be incomplete or inaccurate and the painted object can improve its physical details, proportions and shape.",
      "false": "The painted object faces the opposite direction, or shows a different side or end than the rough guide."
    }
  }
}
}

export function sheetQuestion({view},index){
 if(!viewNames.includes(view))throw Error('Unknown camera direction')
 const positions=['top-left','top-right','bottom-left','bottom-right']
 const direction=view==='front'||view==='back'?view:`${view} side`
 return {type:'noul',instructions:`Does the ${positions[index]} quadrant of \`sheet\` show the object viewed directly from its ${direction}?`}
}

function probability(answer){
 const value=answer?.noul
 if(answer?.type!=='noul'||!Number.isFinite(value)||value<0||value>1)throw Error('Invalid Jev view score')
 return value
}

export function selectViews(entries,threshold=defaultViewThreshold){
 if(!Array.isArray(entries)||entries.length>4||!Number.isFinite(threshold)||threshold<0||threshold>1)throw Error('Invalid view selection')
 const accepted={},rejected={},seen=new Set()
 for(const {view,image,answers} of entries){
  if(seen.has(view)||!viewNames.includes(view)||typeof image!=='string'||!image)throw Error('Invalid reconstructed input view')
  seen.add(view)
  const expected=probability(answers?.expected)
  const scores={expected}
  scores.sameOrientation=probability(answers?.sameOrientation)
  if(Object.values(scores).every(score=>score>=threshold))accepted[view]=image
  else rejected[view]=scores
 }
 return {accepted,rejected,ready:Object.keys(accepted).length>=2}
}
