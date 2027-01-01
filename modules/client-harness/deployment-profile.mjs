// Browser-visible presentation settings only. No credentials belong here.
const local=globalThis.TH_DEPLOYMENT_PROFILE||{}
export const deploymentProfile=Object.freeze({
 ownerName:typeof local.ownerName==='string'&&local.ownerName.trim()?local.ownerName:'Owner',
 webcastHandle:typeof local.webcastHandle==='string'&&/^[a-z0-9_]{1,15}$/.test(local.webcastHandle)?local.webcastHandle:'',
 dotAvatar:typeof local.dotAvatar==='string'&&/^\/[a-zA-Z0-9_.-]+$/.test(local.dotAvatar)?local.dotAvatar:'/icon-192.png'
})
