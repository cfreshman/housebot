// Extracted from the browser sensor display-v1 client. Keep the opening on this device.
import {identity, random, hash} from '../wire/identity.mjs'
import {qrcode} from './vendor/pair-code.mjs'

export async function prepareDisplay(origin, scope = 'housebot-sensor', now = Date.now()) {
  const self = await identity()
  const nonce = random(32), expiresAt = now + 120000
  const id = await hash([self.pk, nonce, expiresAt].join('\n'))
  const payload = {type:'pair', flow:'display-v1', scope, nonce, pk:self.pk, expiresAt}
  const url = new URL('/housebot/', origin)
  url.hash = 'device=' + id
  return {
    url: url.href, expiresAt,
    async connect(admit, store, provision) {
      const answer = await admit(payload)
      if (!answer?.viewerId || !answer.credential || !answer.desk) return null
      const record = {privateKey:self.privateKey, pk:self.pk, viewerId:answer.viewerId,
        credential:answer.credential, desk:answer.desk}
      await store(record)
      return provision(record)
    }
  }
}

export function drawCode(canvas, url, foreground, background) {
  const qr = qrcode(0, 'M')
  qr.addData(url, 'Byte')
  qr.make()
  const n = qr.getModuleCount(), z = 9
  canvas.width = canvas.height = (n + 8) * z
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = background
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = foreground
  for (let y=0; y<n; y++) for (let x=0; x<n; x++) {
    if (qr.isDark(y,x)) ctx.fillRect((x+4)*z, (y+4)*z, z, z)
  }
}
