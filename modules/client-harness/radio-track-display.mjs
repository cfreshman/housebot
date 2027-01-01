// ICY is often a combined "Artist - Title"; keep explicit metadata authoritative.
const clean=v=>typeof v==='string'?v.replace(/[\u0000-\u001f\u007f]/g,' ').trim().replace(/\s+/g,' ').slice(0,300):''
export const normalizeRadioTrack=v=>clean(v).normalize('NFKC').replace(/[’‘]/g,"'").toLocaleLowerCase('en-US')
export const lookupRadioTitle=v=>clean(v).replace(/\s*[\[(](?:explicit|clean)[\])]\s*$/i,'').trim()
export function radioTrack(state){
 const raw=clean(state?.title),station=clean(state?.stationTitle),supplied=clean(state?.artist)
 let artist=supplied&&normalizeRadioTrack(supplied)!=='radio'?supplied:'',title=raw||station||'Radio'
 const split=raw.match(/^(.+?)\s+[-–—]\s+(.+)$/)
 if(split&&(!artist||normalizeRadioTrack(split[1])===normalizeRadioTrack(artist))&&normalizeRadioTrack(raw)!==normalizeRadioTrack(station)){
   artist=artist||clean(split[1]);title=clean(split[2])
 }
 const valid=!!artist&&!!title&&normalizeRadioTrack(title)!==normalizeRadioTrack(station)
 const key=valid?JSON.stringify([normalizeRadioTrack(artist),normalizeRadioTrack(lookupRadioTitle(title)),normalizeRadioTrack(state?.album)]):null
 return {title,artist:artist||'Radio',key,album:clean(state?.album)}
}
