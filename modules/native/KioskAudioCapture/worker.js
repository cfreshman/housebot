let busy=false
async function offscreen(){
 const url=chrome.runtime.getURL('offscreen.html')
 if(!(await chrome.runtime.getContexts({contextTypes:['OFFSCREEN_DOCUMENT'],documentUrls:[url]})).length){
   await chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'Send only the chosen kiosk browser tab audio to its local linked speaker group.'})
 }
}
chrome.action.onClicked.addListener(async tab=>{
 if(busy||!Number.isInteger(tab?.id))return
 busy=true
 try{
   const states=await chrome.tabCapture.getCapturedTabs()
   if(states.some(x=>x.status==='active'||x.status==='pending')){
     await chrome.runtime.sendMessage({target:'offscreen',type:'stop'});return
   }
   await offscreen()
   const streamId=await chrome.tabCapture.getMediaStreamId({targetTabId:tab.id})
   await chrome.runtime.sendMessage({target:'offscreen',type:'start',streamId})
 }catch(e){await chrome.action.setBadgeText({text:'ERR'})}
 finally{busy=false}
})
chrome.runtime.onMessage.addListener((m,sender)=>{
 if(sender.id!==chrome.runtime.id||sender.url!==chrome.runtime.getURL('offscreen.html')||m?.target!=='worker')return
 if(['live','idle','error'].includes(m.state))void chrome.action.setBadgeText({text:m.state==='live'?'ON':m.state==='error'?'ERR':''})
})
