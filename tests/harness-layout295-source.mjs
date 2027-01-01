import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {composeWorkspace} from '../packages/ui/composition.mjs'
const read=f=>readFileSync(new URL('../'+f,import.meta.url),'utf8')
const c=read('packages/ui/composition.mjs'),style=read('packages/ui/harness-layout-295.css'),board=read('modules/client-harness/board.css'),finish=read('modules/client-harness/finish.css')
assert.equal(typeof composeWorkspace,'function')
assert(!/readerTab|reader101|hb-utilities/.test(c))
assert(c.includes('hbWorkspaceComposed'))
assert(style.includes('--harness-content-gap:8px')&&style.includes('grid-template-columns:minmax(0,1fr) 40px 62px'))
assert(style.includes('dialog#preferences.workspacePage[open] {display:block;overflow-y:auto'))
assert(style.includes('font-family:var(--mono)'))
assert(style.includes('.outputFill{display:none!important}')&&!style.includes('[aria-pressed=true] .outputFill')&&!style.includes('[aria-pressed=true] .outputOutline'))
assert(board.includes(':not(#workspace,#tabs,#update,#nowPlayingFooter,.hb-bottom-bento)'))
assert(finish.includes(':not(#tabs):not(#nowPlayingFooter):not(.hb-bottom-bento)'))
for(const f of ['modules/client-platform/shell.html','modules/client-browser/shell.html.in']){
 const s=read(f);assert(!/id="(?:scores|ratings|rateReply|rateChat|readerTab)"/.test(s));assert(s.includes('outputOutline')&&s.includes('outputFill'))
}
console.log('PASS narrow current source constraints; not an authenticated browser test.')
