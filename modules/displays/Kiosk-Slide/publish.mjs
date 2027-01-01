import {readFile} from 'node:fs/promises'
import {openSlideArchive} from './core.mjs'
const [source,preview,title]=process.argv.slice(2)
if(!source||!preview||!title?.trim())throw Error('Usage: node Kiosk-Slide/publish.mjs ART.html PREVIEW.png "Artwork title"')
console.log(JSON.stringify(await openSlideArchive().publish(await readFile(source),await readFile(preview),title)))

