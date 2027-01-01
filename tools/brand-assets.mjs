// Render the authored SVG through the browser's native renderer. No image service.
import {fileURLToPath,pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {mark,harnessNegativeMark} from '../packages/ui/brand.mjs'
import assert from 'node:assert/strict'
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const dir=fileURLToPath(new URL('../packages/ui/icons/',import.meta.url))
const theme=await readFile(new URL('../packages/ui/theme.css',import.meta.url),'utf8')
const tokens=Object.fromEntries([...theme.matchAll(/(--[a-z-]+):\s*(#[a-f0-9]{3,6});/gi)].map(m=>[m[1],m[2]]))
const vector=mark(tokens)
assert(!/undefined|var\(/.test(vector))
await mkdir(dir,{recursive:true})
await writeFile(join(dir,'housebot.svg'),vector+'\n')
const harnessVector=mark({...tokens,'--background':'#fff'}),negativeVector=harnessNegativeMark(tokens)
const priorDir=join(dir,'harness-256'),negativeDir=join(dir,'harness-260');await mkdir(priorDir,{recursive:true});await mkdir(negativeDir,{recursive:true})
await writeFile(join(priorDir,'harness-icon.svg'),harnessVector+'\n');await writeFile(join(negativeDir,'harness-icon.svg'),negativeVector+'\n')
await writeFile(join(dir,'harness-icon.svg'),harnessVector+'\n')
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined})
try{
 const page=await browser.newPage()
 const sizes=[16,32,40,48,180,192,512,1024]
 async function render(vector,prefix,outputDir=dir){
 const pngs=await page.evaluate(async({sizes,vector})=>{
  const input=new Image()
  input.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(vector)
  await input.decode()
  const result={}
  for(const size of sizes){
   const c=document.createElement('canvas');c.width=c.height=size
   const g=c.getContext('2d',{alpha:false})
   g.imageSmoothingEnabled=true;g.imageSmoothingQuality='high'
   g.drawImage(input,0,0,size,size)
   result[size]=c.toDataURL('image/png').split(',')[1]
  }
  return result
 },{sizes,vector})
 const bytes=s=>Buffer.from(pngs[s],'base64')
 for(const size of sizes)await writeFile(join(outputDir,prefix+'icon-'+size+'.png'),bytes(size))
 const entries=[16,32,48],header=Buffer.alloc(6+16*entries.length)
 header.writeUInt16LE(1,2);header.writeUInt16LE(entries.length,4)
 let offset=header.length
 entries.forEach((size,n)=>{
   const p=6+16*n,len=bytes(size).length
   header[p]=header[p+1]=size;header.writeUInt16LE(1,p+4);header.writeUInt16LE(32,p+6)
   header.writeUInt32LE(len,p+8);header.writeUInt32LE(offset,p+12);offset+=len
 })
 await writeFile(join(outputDir,prefix+'favicon.ico'),Buffer.concat([header,...entries.map(bytes)]))
 }
 await render(vector,'');await render(harnessVector,'harness-',priorDir);await render(negativeVector,'harness-',negativeDir);await render(harnessVector,'harness-');
 console.log('Rendered both app SVGs, PNGs',sizes.join(', '),'and ICO')
}finally{await browser.close()}
