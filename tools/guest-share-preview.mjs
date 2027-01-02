// Optional operator-owned social metadata overlay. Keep portable signed guest defaults neutral.
// The image belongs on the configured public static hub; this does not alter the guest runtime.
import {createHash} from 'node:crypto';
import {readFileSync,mkdirSync,writeFileSync,existsSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
export const previewAsset=readFileSync(new URL('../packages/ui/housebot-share-wordmark.png',import.meta.url));
const digest=b=>createHash('sha256').update(b).digest('hex');
export const previewDigest=digest(previewAsset),previewName='guest-share-wordmark-'+previewDigest.slice(0,8)+'.png';
const w=previewAsset.readUInt32BE(16),h=previewAsset.readUInt32BE(20);
if(w!==1200||h!==630||previewAsset.subarray(0,8).toString('hex')!=='89504e470d0a1a0a')throw Error('Review the share PNG dimensions and format');
export function shareImage(origin){
 const u=new URL(origin);if(u.protocol!=='https:'||u.origin!==origin||u.username||u.password)throw Error('Use the configured public HTTPS origin, without a path or query');
 return `${origin}/housebot/${previewName}?v=${previewDigest.slice(0,8)}`;
}
function meta(html,kind,key,value,preserve=false){
 const tags=[...html.matchAll(/<meta\b[^>]*>/gi)].filter(x=>new RegExp(`\\b${kind}\\s*=\\s*(["'])${key}\\1`,'i').test(x[0]));
 if(tags.length>1)throw Error('Duplicate metadata: '+key);
 if(!tags.length){if(html.split('</head>').length!==2)throw Error('One guest head required');return html.replace('</head>',`<meta ${kind}="${key}" content="${value}"></head>`)}
 if(preserve)return html;
 const tag=tags[0][0],content=/\bcontent\s*=\s*(["'])(.*?)\1/i;
 if(!content.test(tag))throw Error('Missing metadata content: '+key);
 const changed=tag.replace(content,(_,q)=>`content=${q}${value}${q}`);
 return html.slice(0,tags[0].index)+changed+html.slice(tags[0].index+tag.length);
}
export function guestSharePreview(html,origin){
 const url=shareImage(origin);let out=html;
 for(const [kind,key,value,preserve] of [
  ['property','og:title','housebot guest',true],['property','og:image',url],
  ['property','og:image:width',String(w)],['property','og:image:height',String(h)],
  ['property','og:image:alt','Housebot logo and wordmark'],['name','twitter:card','summary_large_image',true],['name','twitter:image',url]
 ])out=meta(out,kind,key,value,preserve);
 return out;
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const [input,out,origin]=process.argv.slice(2);
 if(!input||!out||!origin||process.argv.length!==5||existsSync(out))throw Error('Usage: node tools/guest-share-preview.mjs INPUT_HTML FRESH_REVIEW_DIR PUBLIC_HTTPS_ORIGIN');
 const before=readFileSync(input),html=guestSharePreview(before.toString('utf8'),origin),imagePath='housebot/'+previewName;
 mkdirSync(out);const image=join(out,imagePath);mkdirSync(dirname(image),{recursive:true});
 writeFileSync(image,previewAsset,{flag:'wx'});writeFileSync(join(out,'index.html'),html,{flag:'wx'});
 const receipt={origin,image:shareImage(origin),imagePath,sha256:previewDigest,width:w,height:h,html:{before:digest(before),after:digest(html)}};
 writeFileSync(join(out,'share-preview.json'),JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});console.log(JSON.stringify(receipt));
}
