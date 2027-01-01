// Display links are public locators. Legacy Station grant links go to owner bootstrap only.
export function locator(raw, origin) {
  let u
  try { u = new URL(raw) } catch { return null }
  if (u.origin !== origin || u.username || u.password || u.search || u.pathname !== '/housebot/') return null
  return /^#(?:device|sensor)=([A-Za-z0-9_-]{43})$/.exec(u.hash)?.[1] ?? null
}

export function scanner({request, origin}) {
  const pause = ms => new Promise(done => setTimeout(done, ms))
  async function inspect(raw, signal) {
    const id = locator(raw, origin)
    if (!id) return {status:'wrong-code'}
    for (let i=0; i<3; i++) {
      signal?.throwIfAborted()
      const result = await request('device.enroll.inspect', {id})
      if (result.status === 'waiting') return {...result, id}
      if (i < 2) await pause(550)
    }
    return {status:'unavailable'}
  }
  async function approve({id, expiresAt}, signal) {
    for (let i=0; i<5 && Date.now()<expiresAt; i++) {
      signal?.throwIfAborted()
      const result = await request('device.enroll.approve', {id})
      if (result.status !== 'connecting') return result
      await pause(450)
    }
    return {status:'unavailable'}
  }
  return {inspect, approve}
}

export function decodeFrame(canvas, decode = globalThis.jsQR) {
  const {width:w, height:h} = canvas
  const pixels = canvas.getContext('2d', {willReadFrequently:true}).getImageData(0,0,w,h)
  return decode(pixels.data,w,h,{inversionAttempts:'attemptBoth'})?.data
}

export async function cameraCode(video, signal, origin) {
  const s = await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}}, audio:false})
  const stop = () => {s.getTracks().forEach(t=>t.stop()); video.srcObject=null}
  try {
    signal.throwIfAborted()
    signal.addEventListener('abort',stop,{once:true})
    video.srcObject=s
    await video.play()
    const c=document.createElement('canvas'), ctx=c.getContext('2d',{willReadFrequently:true})
    while (!signal.aborted) {
      await new Promise(r=>setTimeout(r,120))
      if(signal.aborted || video.readyState<2 || !video.videoWidth)continue
      const scale=Math.min(1,960/Math.max(video.videoWidth,video.videoHeight))
      const w=c.width=Math.round(video.videoWidth*scale), h=c.height=Math.round(video.videoHeight*scale)
      ctx.drawImage(video,0,0,w,h)
      const raw=decodeFrame(c)
      if (locator(raw,origin))return raw
    }
  } finally {stop();signal.removeEventListener('abort',stop)}
}
