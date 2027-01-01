const weekdays=['Sun','Mon','Tue','Wed','Thu','Fri','Sat']
export function describeSchedule(s){
 if(s.kind==='interval')return 'Every '+(s.everyMs/60000)+' min · '+(s.count?s.count+' run'+(s.count===1?'':'s'):'No end date')
 if(s.kind==='once')return Number.isFinite(s.at)?'Once · '+when(s.at):'Choose a date and time'
 if(s.kind==='event')return s.topic?'On '+s.topic:'Choose an event'
 const days=[...new Set(s.days)].sort().map(d=>weekdays[d])
 const time=Number.isFinite(s.hour)?(s.hour%12||12)+':'+String(s.minute).padStart(2,'0')+(s.hour<12?' AM':' PM'):'Choose a time'
 const zone=s.zone.split('/').at(-1).replaceAll('_',' ')
 return (days.length===7?'Daily':days.join(', ')||'Choose days')+' · '+time+' '+zone
}
const when=t=>t==null?'—':new Date(t).toLocaleString()
