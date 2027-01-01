// Generated mobile presentation from the *single canonical Station source*.
// The Station script remains the source of truth; do not hand edit the generated module.
export function stationSummaryPresentation(source){
 const start=source.indexOf('const weekMs='),end=source.indexOf('const q=id=>');if(start<0||end<=start)throw Error('Review Station pure presenter anchors');
 let pure=source.slice(start,end).trim();if(!pure.includes('export function weeklyPace(')||!pure.includes('function resetCountdown('))throw Error('Review Station pace and reset calculation');
 pure=pure.replace('function resetCountdown(','export function resetCountdown(');
 const f=source.match(/const fmt=(x=>[^;]+);/),v=source.match(/const vols=([^;]+);/);
 if(!f||!v||!v[1].startsWith('(data?.volumes||[]).filter('))throw Error('Review Station volume format and valid-row predicates');
 return '// GENERATED from station-generic-summary.mjs; retain its single source.\n'+pure+'\nexport const formatBytes='+f[1]+';\nexport function validStorageVolumes(data){return '+v[1]+'}\n';
}
