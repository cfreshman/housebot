import {createHash,randomUUID} from 'node:crypto'
const digest=(viewer,key)=>createHash('sha256').update(viewer+'\0'+key).digest('hex').slice(0,24)
export const sourceId=(viewer,key)=>'browser-'+digest(viewer,key)
export const hostId=viewer=>'sensor-'+digest(viewer,'device')
