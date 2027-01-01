const stamp=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})
const stampWithYear=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'})
function callDate(ms){
 if(!Number.isFinite(ms))return ''
 return (new Date(ms).getFullYear()===new Date().getFullYear()?stamp:stampWithYear).format(ms)
}
function callerLabel(row){
 const name=typeof row.caller==='string'?row.caller.trim():''
 if(name&&!/^(?:(?:fixture|test|synthetic|guest|caller|participant|browser|device|call|peer)[-_:. /][\w:.-]{4,}|[a-f\d-]{22,}|[a-z\d_-]{32,})$/i.test(name))return name
 return row.group?'Group call':'Guest'
}
function callGlyph(kind){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
 const path=document.createElementNS(svg.namespaceURI,'path')
 const shapes={
  video:'M3 6h12v12H3z M15 10l6-3v10l-6-3z',
  audio:'M7 3H4a1 1 0 0 0-1 1c0 9 8 17 17 17a1 1 0 0 0 1-1v-3.4l-5-2.2-2 2a14 14 0 0 1-6.4-6.4l2-2L7 3z',
  recording:'M8 5l10 7-10 7z',details:'M9 6l6 6-6 6'
 }
 svg.setAttribute('viewBox','0 0 24 24')
 svg.setAttribute('aria-hidden','true')
 svg.setAttribute('class','call-symbol '+kind)
 path.setAttribute('d',shapes[kind])
 svg.append(path)
 return svg
}
function callRow(row,duration,open){
 const button=document.createElement('button'),text=document.createElement('span')
 const name=document.createElement('strong'),line=document.createElement('small')
 button.type='button'
 button.className='calls-row hb-card'
 name.textContent=callerLabel(row)
 line.textContent=[callDate(row.connected),duration(row.connectionMs??row.durationMs),
  row.recording&&row.recordingScope==='partial-participants'?'Partial recording':''].filter(Boolean).join(' · ')
 const video=row.kind==='video',recorded=!!(row.recording&&row.sides?.length)
 button.setAttribute('aria-label',[name.textContent,video?'Video call':'Audio call',line.textContent,recorded?'Recording available':''].filter(Boolean).join(', '))
 text.append(name,line)
 button.append(callGlyph(video?'video':'audio'),text,callGlyph(recorded?'recording':'details'))
 button.onclick=()=>open(row)
 return button
}
export {callRow,callerLabel,callDate}
