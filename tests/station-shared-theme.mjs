import assert from 'node:assert/strict';
import {mkdtemp,stat,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {readStationTheme,writeStationTheme} from '../modules/station/experimental/generic/station-summary-read.mjs';
import {readHomeStationSummary} from '../modules/owner/housebot-app/home-music-provider.mjs';
const state=await mkdtemp(join(tmpdir(),'station-shared-color-neutral-'));
const defaultValue=await readStationTheme(state);assert.deepEqual(defaultValue,{mode:'fluctuating',hue:null});await assert.rejects(stat(join(state,'station-theme.json')),e=>e.code==='ENOENT');
for(const value of [{mode:'custom',hue:220},{mode:'sun',hue:null},{mode:'fluctuating',hue:null}]){assert.deepEqual(await writeStationTheme(state,value),value);assert.deepEqual(await readStationTheme(state),value);const owner=await readHomeStationSummary({origin:'http://127.0.0.1:18773',fetchImpl:async()=>new Response(JSON.stringify({providers:{},volumes:[],theme:await readStationTheme(state)}))});assert.deepEqual(owner.theme,value)}
await assert.rejects(()=>writeStationTheme(state,{mode:'custom',hue:999}));assert.deepEqual(await readStationTheme(state),defaultValue);
const station=await readFile(new URL('../modules/station/experimental/generic/station-generic-solar.mjs',import.meta.url),'utf8');
const wrapper=await readFile(new URL('../packages/ui/housebot-sun-299.js.in',import.meta.url),'utf8');
const {solarSource}=await import('../tools/housebot-sun-capture-followup.mjs');
const core=[station,solarSource(station,wrapper)];
function activeCore(s){const a=s.indexOf('const solarBasePalette='),b=s.indexOf('function createSolarRenderer(');return s.slice(a,b)}
const [a,b]=core.map(activeCore);assert.equal(a,b);const theme=Function(a+';return {normalizeSolarTheme,solarThemeAngle,createSolarPalette,solarBasePalette}')();assert.equal(theme.solarThemeAngle({mode:'fluctuating'},.45),.45);assert.equal(theme.solarThemeAngle({mode:'sun'},.45),0);const palette=theme.createSolarPalette();assert.deepEqual(Array.from(palette(0)),theme.solarBasePalette.flat().map(Math.fround));const cold=theme.solarThemeAngle({mode:'custom',hue:220},.45);assert.equal(cold,theme.solarThemeAngle({mode:'custom',hue:220},2));assert.notDeepEqual(Array.from(palette(cold)),Array.from(palette(0)));
console.log('PASS default no write, exact custom/sun/fluctuating persistence, actual owner summary propagation, invalid value rejected, identical shared palette renderer logic, fixed natural colors and independent dynamic phase');
