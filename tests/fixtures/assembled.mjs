// Only non-launching components. No startup scripts, production identities or operator state.
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
export async function load(root) {
 const from=(...names)=>import(pathToFileURL(join(root,...names)))
 const owner=name=>from('housebot','research','housebot-app-stage',name+'.mjs')
 const modules={
   ...await from('turtle-hares','hub','housebot-lane.mjs'),
   ...await owner('housebot-publisher.intercom-integrated.candidate'),
   ...await owner('housebot-pairing'),
   ...await owner('owner-shared-reader'),
   ...await from('housebot','research','guest-progressive-map-stage','real-reader.progressive-candidate.mjs'),
   ...await owner('station-intercom-owner-bridge'),
   ...await owner('camera-stream-provider')
 }
 for(const k of ['housebotLane','startHousebotPublisher','createPairAuthority','createOwnerSharedReadProvider',
  'mapProjection','createStationIntercomBridge','createCameraStreamProvider']){
    if(typeof modules[k]!=='function')throw Error('Missing installed component '+k)
 }
 return modules
}
