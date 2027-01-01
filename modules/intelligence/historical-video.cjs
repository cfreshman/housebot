/* Read only the source and exact interval the authenticated caller requested.
 * Return references, never model text, paths, arguments or raw media. */
function micros(s) {
 if(typeof s!=='string')return null
 const m=s.match(/^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)$/)
 if(!m)return null
 const seconds=Date.parse(m[1]+m[3]),fraction=m[2]||''
 if(!Number.isFinite(seconds)||/[1-9]/.test(fraction.slice(6)))return null
 return BigInt(seconds)*1000n+BigInt(fraction.slice(0,6).padEnd(6,'0'))
}
async function historyForInterval(source,startAt,endAt,read,signal){
 const search={kind:'scenes',source,since:startAt,until:endAt}
 const result={status:'unavailable',code:'clip-camera-interval-expired',newVideoObservation:false,
    note:'The requested video interval expired. No new judgment was made. Historical descriptions may cover different crops or include other views. Use the stored times and evidence IDs.',
    historicalSearch:{tool:'get_knowledge',arguments:search}}
 const a=micros(startAt),b=micros(endAt)
 if(a===null||b===null||a>=b)return result
 let params=search
 const seen=new Set(), matches=[]
 try{
   while(params){
     if(signal?.aborted)throw signal.reason
     const page=await read(params)
     if(page.status!=='ok'||!Array.isArray(page.result))return result
     for(const row of page.result){
       if(!/^[a-f0-9]{64}$/.test(row.evidenceId))continue
       const samples=(row.samples||[]).filter(v=>v.source===source&&v.firstAt===v.lastAt)
       if(samples.length<2||micros(samples[0].firstAt)!==a||micros(samples.at(-1).firstAt)!==b)continue
       if(!samples.every(s=>micros(s.firstAt)!==null&&micros(s.firstAt)>=a&&micros(s.firstAt)<=b))continue
       const segments=row.matchedSegmentIndices
       const unfinished=(row.unfinishedSegmentIndices??[]).filter(i=>segments?.includes(i))
       matches.push({evidenceId:row.evidenceId,source,firstReceivedAt:samples[0].firstAt,
                     sourceGrouping:row.sourceGrouping,matchedSegmentIndices:segments,
                     descriptionComplete:row.descriptionComplete,
                     ...(unfinished.length?{unfinishedMatchedSegments:unfinished}:{}),
                     lastReceivedAt:samples.at(-1).firstAt,frameCount:samples.length,
                     fullRead:{...search,evidenceId:row.evidenceId}})
     }
     if(!page.hasMore)break
     if(!page.nextPage||page.nextPage.kind!=='scenes'||page.nextPage.source!==source||
        page.nextPage.since!==startAt||page.nextPage.until!==endAt||
        !page.nextPage.afterEvidenceId||seen.has(page.nextPage.afterEvidenceId))return result
     seen.add(page.nextPage.afterEvidenceId)
     params=page.nextPage
   }
   if(matches.length)result.historicalDescriptionsWithMatchingEndpoints=matches
 } catch(error){if(signal?.aborted)throw error}
 return result
}
module.exports={historyForInterval}
