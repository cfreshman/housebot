import {spawnSync} from 'node:child_process'
import {python} from './runtime.mjs'

function run(command,args){
 const result=spawnSync(command,args,{stdio:'inherit',windowsHide:true})
 if(result.error)throw result.error
 if(result.status!==0)process.exit(result.status||1)
}
run(process.execPath,['--test','tests/enrollment.test.mjs','tests/contracts.test.mjs',
  'tests/workspace.test.mjs','tests/brand.test.mjs','tests/legacy-authority.mjs','tests/wake-source-progress.test.mjs','tools/legacy/test.mjs',
  'packages/devices/browser/test-capture-pause.mjs'])
run(process.execPath,['--experimental-vm-modules','tests/map-recovery.mjs'])
run(process.execPath,['--experimental-vm-modules','tests/room-progress.mjs'])
run(process.execPath,['tests/home-music-provider.mjs'])
run(process.execPath,['tests/home-summary-provider.mjs'])
run(process.execPath,['tests/home-storage-provider.mjs'])
run(process.execPath,['tests/owner-artwork-policy.mjs'])
run(process.execPath,['tests/station-camera-packing.mjs'])
run(process.execPath,['tests/station-direct-pose-only.mjs'])
run(process.execPath,['tests/station-visible-frame.mjs'])
run(process.execPath,['tests/station-cursor-weather.mjs'])
run(process.execPath,['tests/separate-project-boundary.mjs'])
run(process.execPath,['tests/sensor-app-settings-provider.mjs'])
run(process.execPath,['tests/sensor-app-settings-controller.mjs'])
run(process.execPath,['tests/owner-sensor-devices.mjs'])
run(process.execPath,['tests/sensor-settings-followup.mjs'])
run(process.execPath,['tests/owner-qr290-source.mjs'])
run(process.execPath,['tests/harness-nav291-source.mjs'])
run(process.execPath,['tests/harness-layout295-source.mjs'])
run(process.execPath,['tests/station-shared-theme.mjs'])
run(process.execPath,['tests/station-public-call-rows.mjs'])
run(process.execPath,['tests/camera-backdrop.mjs'])
run(process.execPath,['tests/public-tool-preview.mjs'])
run(process.execPath,['tests/harness-score-retirement.mjs'])
run(python,['-B','tests/harness-score-component.py'])
run(python,['-B','tests/workspace-release-transaction.py'])
run(process.execPath,['tests/jarvis-owner-context.mjs'])
run(python,['-B','tests/jarvis-owner-context-component.py'])
run(process.execPath,['tests/registered-camera-catalog.mjs'])
run(python,['-B','tests/native-camera-coordinator.py'])
run(python,['-B','tests/native-camera-worker-guard.py'])
run(python,['-B','tests/native-camera-worker-query.py'])
run(python,['-B','tests/native-reference-rate.py','--source-only'])
run(python,['-B','-m','unittest','discover','-s','tests'])
