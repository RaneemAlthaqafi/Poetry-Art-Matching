import { ApiError } from '../api'

/**
 * The sender's voice inside a letter, without the site ever hearing it: the recording is encrypted
 * here (AES-GCM, 256-bit key) and only the ciphertext is uploaded. The key goes in the letter link
 * after "#", which browsers never send to a server, so only someone holding the link can listen.
 * The server deletes the ciphertext when its time is up, or at once with the sender's delete link.
 */
const b64 = (bytes: Uint8Array) => {
  let s = ''
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}
const unb64 = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0))

export interface StoredVoice {
  id: string
  key: string
  type: string
  expires: number // unix seconds
  deleteToken: string
}

export async function uploadVoice(blob: Blob): Promise<StoredVoice> {
  const raw = crypto.getRandomValues(new Uint8Array(32))
  const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt'])
  const iv = crypto.getRandomValues(new Uint8Array(12))
  const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, await blob.arrayBuffer()))
  const body = new Uint8Array(iv.length + sealed.length)
  body.set(iv)
  body.set(sealed, iv.length)
  const r = await fetch('/api/voices', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body })
  if (!r.ok) {
    let message = 'تعذَّر حفظ التسجيل'
    try {
      message = (await r.json()).detail?.message ?? message
    } catch {
      /* not JSON */
    }
    throw new ApiError('voice_' + r.status, message)
  }
  const out = await r.json()
  return { id: out.id, key: b64(raw), type: blob.type || 'audio/webm', expires: out.expires, deleteToken: out.delete_token }
}

/** The recording, decrypted; null when it has expired or its sender deleted it. */
export async function fetchVoice(id: string, keyText: string, type: string): Promise<Blob | null> {
  const r = await fetch(`/api/voices/${encodeURIComponent(id)}`)
  if (r.status === 404) return null
  if (!r.ok) throw new Error('تعذَّر تحميل التسجيل')
  const data = new Uint8Array(await r.arrayBuffer())
  const key = await crypto.subtle.importKey('raw', unb64(keyText), 'AES-GCM', false, ['decrypt'])
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: data.subarray(0, 12) }, key, data.subarray(12))
  return new Blob([plain], { type })
}

export async function deleteVoice(id: string, token: string) {
  const r = await fetch(`/api/voices/${encodeURIComponent(id)}`, { method: 'DELETE', headers: { 'X-Delete-Token': token } })
  return r.ok || r.status === 404
}

/** The sender keeps this link to delete the recording any time before it expires on its own. */
export function forgetLink(v: StoredVoice) {
  return `${location.origin}${location.pathname}#forget=${v.id}.${v.deleteToken}`
}

export function arabicDay(unixSeconds: number) {
  return new Intl.DateTimeFormat('ar-EG', { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(unixSeconds * 1000))
}
