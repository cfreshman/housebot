import {readFile} from 'node:fs/promises';
const defaultPath=new URL('../../work/housebot-station-cloud-selection.json',import.meta.url);
export async function readSelectedCloudAgent(file=process.env.TH_HOUSEBOT_CLOUD_SELECTION||defaultPath){try{const v=JSON.parse(await readFile(file,'utf8'));return typeof v.agent==='string'&&/^pi\/[a-f0-9-]{36}$/.test(v.agent)?v.agent:null}catch{return null}}
