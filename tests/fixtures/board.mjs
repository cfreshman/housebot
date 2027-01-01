// Existing board-invite and board-claim routes, backed by an isolated SQLite fixture.
import {DatabaseSync} from 'node:sqlite'
import {readFileSync} from 'node:fs'
import {boardEndpoint} from '../../harness/enrollment/routes.mjs'
import {issueInvite, claimInvite, boardKey} from '../../harness/enrollment/invite.mjs'
import {random, hash} from '../../packages/wire/identity.mjs'

export async function boardFixture() {
  const store = new DatabaseSync(':memory:')
  store.exec(readFileSync(new URL('board-grants.sql',import.meta.url),'utf8'))
  const secret = await boardKey(random(32))
  const sql = (s,...args) => () => ({meta:store.prepare(s).run(...args)})
  const run = (s,...args) => sql(s,...args)()
  const get = (s,...args) => store.prepare(s).get(...args)
  const db = {batch:items=>items.map(f=>f())}
  function route(pc,h) {
    return (name,data)=>boardEndpoint({path:'/v1/'+name,data,pc,phone:false,h,db,sql,get,run,
      reply:x=>x,check:(ok,n,why)=>{if (!ok)throw Error(why||'Board refused '+n)},
      token:/^[\w-]{43}$/,validId:id=>/^[0-9a-f-]{36}$/.test(id),now:Date.now})
  }
  return {
    async invite(label) {
      const invite=await issueInvite(secret,label)
      const link=await route(true,await hash(random(32)))('board-invite',invite.request)
      return {id:link.id,code:invite.code}
    },
    async claim(code) {
      const token=random(32)
      const link=await claimInvite(code,route(false,await hash(token)))
      if(link.key!==secret)throw Error('Unexpected board key')
      return {id:link.id,label:link.label}
    },
    count:()=>get('SELECT count(*) AS n FROM board_agents WHERE linked IS NOT NULL').n,
    close:()=>store.close()
  }
}
