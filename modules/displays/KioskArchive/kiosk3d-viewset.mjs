import {sheetPanels,viewQuestions,selectViews} from './view-selection.mjs'

const model='jev-1.16.0'
const expectedKeys=['guide','image','layout','name','stage']
const asset=bytes=>({type:'image',format:'jpg',data_base64:bytes.toString('base64')})

export function viewsetPayload(value){
 if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).sort().join()!==expectedKeys.join()||
    value.stage!=='viewset'||typeof value.guide!=='string'||typeof value.image!=='string'||
    typeof value.name!=='string'||!value.name||value.name!==value.name.trim()||/[\x00-\x1f]/.test(value.name))throw Error('Invalid viewset payload')
 // Validate the names independently of the dimensions learned from decoding.
 sheetPanels(2,2,value.layout)
 return value
}

export async function reviewViewset({payload,decodePng,sharp,judge,signal}){
 const {guide,image,layout}=viewsetPayload(payload)
 const guidePng=decodePng(guide),paintedPng=decodePng(image)
 const read=png=>sharp(png,{limitInputPixels:24e6})
 const [reference,drawing]=await Promise.all([read(guidePng).metadata(),read(paintedPng).metadata()])
 if(reference.format!=='png'||drawing.format!=='png')throw Error('Expected PNG sheets')
 const referencePanels=sheetPanels(reference.width,reference.height,layout)
 const paintedPanels=sheetPanels(drawing.width,drawing.height,layout)
 const jpeg=pipeline=>pipeline.resize(448,448,{fit:'inside'}).jpeg({quality:90}).toBuffer()
 const ask=async payload=>{
  const answer=await judge({model,...payload},signal)
  if(!answer?.ok||answer.model!==model)throw Error('View judgment unavailable')
  return answer.answers
 }
 const entries=[]
 for(const [index,panel] of paintedPanels.entries()){
  const {view,...rect}=panel
  const {view:_,...referenceRect}=referencePanels[index]
  const [target,known]=await Promise.all([jpeg(read(paintedPng).extract(rect)),jpeg(read(guidePng).extract(referenceRect))])
  const answers=await ask({
   state:{view:'painted',reference:'guide'},
   assets:{painted:asset(target),guide:asset(known)},
   questions:viewQuestions(view),
  })
  if(['right','left'].includes(view)){const m=answers?.mirrorExpected;if(m?.type!=='noul'||!Number.isFinite(m.noul)||m.noul<0||m.noul>1)delete answers.mirrorExpected}
  entries.push({view,image:view,answers})
 }
 const result=selectViews(entries)
 return {ok:true,model,threshold:0.7,ready:result.ready,accepted:Object.keys(result.accepted),rejected:Object.keys(result.rejected),
  scores:Object.fromEntries(entries.map(({view,answers})=>[view,Object.fromEntries(Object.entries(answers).map(([key,answer])=>[key,answer.noul]))]))}
}
