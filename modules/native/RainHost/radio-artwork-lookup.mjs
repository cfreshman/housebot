import {createRadioArtwork} from '../control/radio-artwork.mjs'
const cachePath=process.argv[2]
if(!cachePath)throw Error('Rain artwork cache path required')
let raw='';for await(const chunk of process.stdin)raw+=chunk
const d=JSON.parse(raw)
const state={source:'radio',state:'playing',title:d.title,artist:d.artist,album:d.album,stationTitle:d.stationTitle}
const resolver=createRadioArtwork({cachePath,preferHighResolution:true})
resolver.observe(state);await resolver.settle()
process.stdout.write(JSON.stringify({art:resolver.observe(state).art})+'\n')
