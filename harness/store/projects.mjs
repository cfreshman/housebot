// Private project copies are kept in the queue DB. Workers receive only the selected text.
import {createHash,randomUUID} from 'node:crypto';
import {safePath,safeText,checkTree} from './project-files.mjs';
const MAX_PROJECT=32*1024*1024;
const bytes=text=>Buffer.byteLength(text,'utf8');
const digest=text=>createHash('sha256').update(text,'utf8').digest('hex');
const json=JSON.stringify,parse=JSON.parse;
const sortTree=t=>Object.fromEntries(Object.keys(t).sort().map(k=>[k,t[k]]));
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const uuid=()=>randomUUID();
const own=(o,k)=>Object.hasOwn(o,k);
const must=(ok,msg)=>{if(!ok)throw Error(msg)};
const now=()=>Date.now();
function slicePage(items,{offset=0,limit=50}){
  return {total:items.length,items:items.slice(offset,offset+limit),nextOffset:offset+limit<items.length?offset+limit:null};
}
export function createProjects({db}){
  db.exec('CREATE TABLE IF NOT EXISTS project_store(id TEXT PRIMARY KEY, name TEXT NOT NULL, origin TEXT, ref TEXT, created INTEGER, updated INTEGER, version INTEGER, sealed INTEGER, size INTEGER, tree TEXT NOT NULL);'+
  'CREATE TABLE IF NOT EXISTS sources(sha TEXT PRIMARY KEY, content TEXT NOT NULL, bytes INTEGER);'+
  'CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY, project TEXT, created INTEGER, fork TEXT, head INTEGER, paths TEXT, edits TEXT, checks TEXT);'+
  'CREATE TABLE IF NOT EXISTS snapshots(id TEXT, revision INTEGER, tree TEXT NOT NULL, author TEXT, at INTEGER, reason TEXT, PRIMARY KEY(id,revision));'+
  'CREATE TABLE IF NOT EXISTS proofs(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT,revision INTEGER,at INTEGER,checkData TEXT);'+
  'CREATE TABLE IF NOT EXISTS project_notes(seq INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,id TEXT,at INTEGER,kind TEXT,body TEXT);'+
  'CREATE TABLE IF NOT EXISTS command_receipts(k TEXT PRIMARY KEY, kind TEXT, fingerprint TEXT, outcome TEXT, at INTEGER);'+
  'CREATE INDEX IF NOT EXISTS by_project ON candidates(project,created);CREATE INDEX IF NOT EXISTS checks_by_task ON proofs(id,revision,seq);');
  const sql=(query,...args)=>db.prepare(query).run(...args);
  const get=(query,...args)=>db.prepare(query).get(...args);
  const all=(query,...args)=>db.prepare(query).all(...args);
  const insert=db.prepare('INSERT OR IGNORE INTO sources VALUES(?,?,?)');
  const fetch=db.prepare('SELECT content FROM sources WHERE sha=?');
  const measure=db.prepare('SELECT bytes FROM sources WHERE sha=?');
  const size=t=>Object.values(t).reduce((sum,sha)=>sum+measure.get(sha).bytes,0);
  const content=sha=>sha?fetch.get(sha)?.content:undefined;
  const store=s=>{safeText(s);const sha=digest(s);insert.run(sha,s,bytes(s));return sha};
  const project=id=>{
    const p=get('SELECT * FROM project_store WHERE id=?',id);must(p,'Unknown project.');p.tree=parse(p.tree);return p;
  };
  const profile=p=>({project:p.id,title:p.name,origin:p.origin,ref:p.ref,version:p.version,sealed:!!p.sealed,
    count:Object.keys(p.tree).length,bytes:p.size,digest:digest(json(sortTree(p.tree))),created:p.created,updated:p.updated});

  function current(a){const p=project(a.project);return {p,t:p.tree,revision:null}}
  function atomic(fn){
    if(db.isTransaction)return fn();
    db.exec('BEGIN IMMEDIATE');
    try{const value=fn();db.exec('COMMIT');return value}catch(error){db.exec('ROLLBACK');throw error}
  }
  function once(op,args,fn){
    const key=args.requestKey
    must(typeof key==='string'&&/^[A-Za-z0-9._:-]{8,128}$/.test(key),'Use an action key.')
    const fingerprint=digest(json(stable([op,args])));
    return atomic(()=>{
      const prior=get('SELECT * FROM command_receipts WHERE k=?',key);
      if(prior){must(prior.fingerprint===fingerprint,'This key belongs to a different action. Inspect its receipt.');return parse(prior.outcome)}
      const result=fn();
      must(result&&typeof result.then!=='function','Expected a synchronous operation.');
      const outcome=json(result);
      sql('INSERT INTO command_receipts VALUES(?,?,?,?,?)',key,op,fingerprint,outcome,now());
      return parse(outcome);
    });
  }
  function persist(p,files=[],seal=false){
    for(const f of files){
      safePath(f.path);must(!own(p.tree,f.path),'An imported file already exists at '+f.path+'.');
      const sha=store(f.content);must(!f.sha256||f.sha256===sha,'File checksum mismatch for '+f.path+'.');
      p.tree[f.path]=sha;p.size+=bytes(f.content);
    }
    checkTree(p.tree);
    must(p.size<=MAX_PROJECT,'Select up to 32 MiB of text per project.');
    must(!seal||Object.keys(p.tree).length>0,'Cannot seal an empty baseline.');
    p.updated=now();p.version++;p.sealed=Number(seal);
    sql('INSERT OR REPLACE INTO project_store VALUES(?,?,?,?,?,?,?,?,?,?)',p.id,p.name,p.origin,p.ref,p.created,p.updated,p.version,p.sealed,p.size,json(sortTree(p.tree)));
    return profile(p);
  }
  function noteRows(a){
    project(a.project);
    const n=get('SELECT COUNT(*) AS n FROM project_notes WHERE project=?',a.project).n;
    const skip=a.offset||0,len=a.limit||20;
    const items=all('SELECT seq,id AS task,at,kind,body AS text FROM project_notes WHERE project=? ORDER BY seq DESC LIMIT ? OFFSET ?',a.project,len,skip);
    return {total:n,items,nextOffset:skip+len<n?skip+len:null};
  }
  function lookup(a,op){
    const {t,revision}=current(a),rows=[];
    const prefix=a.prefix||'';
    const paths=Object.keys(t).filter(path=>path.startsWith(prefix)).sort();
    if(op==='project_read'){
      must(own(t,a.path),'File missing from this snapshot.');
      const s=content(t[a.path]);
      let start=a.offset??0;
      if(a.start){
        must(a.offset===undefined,'Use start or offset.');
        let i=1;while(i++<a.start){const n=s.indexOf('\n',start);must(n>=0,'Line unavailable.');start=n+1}
      }
      must(start<=s.length,'Offset beyond the end of this file.');
      const startLine=s.slice(0,start).split('\n').length;
      let end=Math.min(s.length,start+(a.chars||24000));
      let cursor=start;
      for(let i=0;i<(a.lines||200);i++){
        const n=s.indexOf('\n',cursor);if(n<0||n>=end)break;
        cursor=n+1;if(i===(a.lines||200)-1)end=cursor;
      }
      if(end<s.length&&/[\uD800-\uDBFF]/.test(s[end-1]))end+=1;
      return {path:a.path,revision,sha256:t[a.path],startLine,offset:start,content:s.slice(start,end),nextOffset:end<s.length?end:null};
    }
    if(op==='project_files')return {revision,...slicePage(paths.map(path=>({path,sha256:t[path],bytes:measure.get(t[path]).bytes})),a)};
    const q=a.caseSensitive?a.query:a.query.toLowerCase();
    let found=0;
    for(const path of paths){
      const lines=content(t[path]).split('\n');
      for(let n=0;n<lines.length;n++){
        const line=lines[n],at=(a.caseSensitive?line:line.toLowerCase()).indexOf(q);
        if(at<0)continue;
        if(found++<(a.offset||0))continue;
        if(rows.length>=(a.limit||40))return {revision,items:rows,nextOffset:(a.offset||0)+rows.length};
        rows.push({path,line:n+1,column:at+1,excerpt:line.slice(Math.max(0,at-100),at+q.length+160)});
      }
    }
    return {revision,items:rows,nextOffset:null};
  }


  function handle(op,a){
    must(!a.task&&a.revision===undefined,'Choose a local project baseline.')
    if(a.title!==undefined)must(typeof a.title==='string'&&a.title.trim()&&a.title.length<=120,'Enter a project title.')
    if(op==='project_create')must(a.title,'Enter a project title.')
    if(op==='project_add')must(a.files?.length,'Choose project files.')
    if(a.files!==undefined)must(Array.isArray(a.files)&&a.files.length<=160,'Use the original project batch size.')
    if(op==='project_note')must(['goal','decision','constraint','finding','verification'].includes(a.kind)&&typeof a.text==='string'&&a.text.trim()&&a.text.length<=6000,'Check the note and type.')
    if(op==='project_search')must(typeof a.query==='string'&&a.query.trim()&&a.query.length<=500,'Enter search text.')
    for(const k of ['offset','start','limit','lines','chars'])if(a[k]!==undefined)must(Number.isSafeInteger(a[k])&&a[k]>=(k==='offset'?0:1),'Invalid project page.')
    if(a.origin)must(typeof a.origin==='string'&&a.origin.length<=260,'Check project origin.')
    if(a.ref)must(typeof a.ref==='string'&&a.ref.length<=120,'Check project reference.')
    switch(op){
      case 'project_create':return once(op,a,()=>{
        must(!a.origin||!/[?#@]/.test(a.origin),'Use a plain project label or repository URL without credentials or a query.');
        return persist({id:uuid(),name:a.title,origin:a.origin||'',ref:a.ref||'',created:now(),version:0,size:0,tree:{}},a.files,!!a.seal);
      });
      case 'project_add':
      case 'project_seal':return once(op,a,()=>{
        const p=project(a.project);
        must(!p.sealed&&p.version===a.version,'The project changed or was already sealed.');
        if(op==='project_seal'){
          const state=profile(p);
          must(state.count===a.count&&(!a.digest||state.digest===a.digest),'The baseline does not match the manifest.');
        }
        return persist(p,a.files,op==='project_seal');
      });
      case 'project_list':{
        return slicePage(all('SELECT id AS project,name AS title,origin,ref,updated,version,sealed,size AS bytes,(SELECT count(*) FROM json_each(tree)) AS count FROM project_store ORDER BY updated DESC').map(r=>({...r,sealed:!!r.sealed})),a);
      }
      case 'project_info':{
        const p=project(a.project);

        return {...profile(p),notes:noteRows({...a,limit:4}).items}
      }
      case 'project_files':case 'project_read':case 'project_search':return lookup(a,op);
      case 'project_notes':return noteRows(a);
      case 'project_note':return once(op,a,()=>{
        project(a.project);
        const r=sql('INSERT INTO project_notes(project,id,at,kind,body) VALUES(?,?,?,?,?)',a.project,a.task||null,now(),a.kind,safeText(a.text));
        return {seq:r.lastInsertRowid,project:a.project};
      });
      default: throw Error('Unknown local project operation.')
    }
  }
  return {handle}
}
