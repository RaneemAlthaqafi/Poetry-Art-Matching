import type { Ambience } from '../ambience'
import type { Verse } from '../api'

/**
 * A letter is a short link: twelve characters after "#", which browsers never send to a server. They
 * make both the letter's id and its key, so the server keeps the letter without being able to read it.
 * When it cannot be kept (no connection, storage full), the link carries the whole letter itself, as
 * every link did before; those still open. Neither kind expires.
 */
export interface Letter {
  v: 1
  to: string
  from: string
  message: string
  title: string
  poet: string
  verses: Verse[]
  poem?: number | string // library id, to open the whole poem
  painting?: string
  fx: Ambience[]
  date: string // ISO day the letter was written
  seal?: string // the letter pressed into the wax
  recite?: boolean // false: the recipient reads, without the recitation
  voice?: boolean // the sender's own voice comes as a file beside the link
  // or inside the letter: encrypted on our server for a while; the key is only here, in the letter
  vo?: { id: string; key: string; type: string; exp: number; marks: number[] }
}

const PREFIX = '#letter='

function toBase64Url(bytes: Uint8Array) {
  let s = ''
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function fromBase64Url(s: string) {
  const b = atob(s.replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(b, (c) => c.charCodeAt(0))
}

async function pipe(bytes: Uint8Array, stream: CompressionStream | DecompressionStream) {
  const out = new Blob([bytes as BlobPart]).stream().pipeThrough(stream)
  return new Uint8Array(await new Response(out).arrayBuffer())
}

const canCompress = typeof CompressionStream !== 'undefined'

// "z" = deflated, "u" = plain (older browsers without CompressionStream)
async function pack(letter: Letter): Promise<[kind: 'z' | 'u', bytes: Uint8Array]> {
  const raw = new TextEncoder().encode(JSON.stringify(letter))
  return canCompress ? ['z', await pipe(raw, new CompressionStream('deflate-raw'))] : ['u', raw]
}

async function longLink(letter: Letter): Promise<string> {
  const [kind, bytes] = await pack(letter)
  return `${location.origin}/${PREFIX}${kind}${toBase64Url(bytes)}`
}

// -- short links ----------------------------------------------------------------------------------
const ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789' // 57: no 0 O 1 I l
const SHORT = /^#([A-HJ-NP-Za-km-z2-9]{12})$/

function newSecret() {
  let s = ''
  while (s.length < 12)
    for (const b of crypto.getRandomValues(new Uint8Array(24))) if (b < 228 && s.length < 12) s += ALPHABET[b % 57]
  return s
}

/** The secret in the link -> where the letter is kept, and the key that opens it. Slow on purpose
 *  (about a tenth of a second), so the short secret cannot be guessed from what the server holds. */
async function unlock(secret: string) {
  const enc = new TextEncoder()
  const base = await crypto.subtle.importKey('raw', enc.encode(secret), 'PBKDF2', false, ['deriveBits'])
  const params = { name: 'PBKDF2', hash: 'SHA-256', salt: enc.encode('muallaqa letter 1'), iterations: 150_000 }
  const bits = new Uint8Array(await crypto.subtle.deriveBits(params, base, 512))
  const key = await crypto.subtle.importKey('raw', bits.subarray(32), 'AES-GCM', false, ['encrypt', 'decrypt'])
  return { url: `/api/letters/${toBase64Url(bits.subarray(0, 16))}`, key }
}

/** One gift being written. Its link stays the same while the words change; once it may have been sent,
 *  that letter is left as it is and the next change makes a new one. */
export class LetterDraft {
  private slot: { secret: string; token: string; at: ReturnType<typeof unlock>; stored: boolean } | null = null
  private queue: Promise<unknown> = Promise.resolve()

  link(letter: Letter): Promise<string> {
    const next = this.queue.then(() => this.save(letter)).catch(() => longLink(letter))
    this.queue = next.catch(() => {})
    return next
  }

  private async save(letter: Letter) {
    if (!this.slot) {
      const secret = newSecret()
      this.slot = { secret, token: toBase64Url(crypto.getRandomValues(new Uint8Array(18))), at: unlock(secret), stored: false }
    }
    const slot = this.slot
    const { url, key } = await slot.at
    const [kind, bytes] = await pack(letter)
    const plain = new Uint8Array(bytes.length + 1)
    plain[0] = kind.charCodeAt(0)
    plain.set(bytes, 1)
    const iv = crypto.getRandomValues(new Uint8Array(12))
    const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, plain))
    const r = await fetch(url, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/octet-stream', 'X-Write-Token': slot.token },
      body: new Blob([iv, sealed]),
      signal: AbortSignal.timeout(8000),
    })
    if (!r.ok) throw new Error(`letter not kept: ${r.status}`)
    slot.stored = true
    return `${location.origin}/#${slot.secret}`
  }

  /** The link may be on its way to someone: what it opens never changes again. */
  sent() {
    this.slot = null
  }

  /** The gift was closed without being sent: nothing of it stays on the server. */
  drop() {
    void this.queue.then(async () => {
      const slot = this.slot
      this.slot = null
      if (slot?.stored) await fetch((await slot.at).url, { method: 'DELETE', headers: { 'X-Write-Token': slot.token }, keepalive: true })
    }).catch(() => {})
  }
}

async function fetchLetter(secret: string): Promise<[kind: string, bytes: Uint8Array]> {
  const { url, key } = await unlock(secret)
  let r: Response | undefined
  for (let i = 0; i < 3 && !r; i++) {
    if (i) await new Promise((ok) => setTimeout(ok, 1500))
    const got = await fetch(url).catch(() => undefined)
    if (got && (got.ok || got.status === 404)) r = got // anything else may pass: ask again
  }
  if (!r?.ok) throw new Error('no letter')
  const data = new Uint8Array(await r.arrayBuffer())
  const plain = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: data.subarray(0, 12) }, key, data.subarray(12)))
  return [String.fromCharCode(plain[0]), plain.subarray(1)]
}

export function isLetterHash(hash = location.hash) {
  return hash.startsWith(PREFIX) || SHORT.test(hash)
}

export async function readLetter(hash = location.hash): Promise<Letter | null> {
  if (!isLetterHash(hash)) return null
  try {
    const secret = SHORT.exec(hash)?.[1]
    const body = hash.slice(PREFIX.length)
    let [kind, bytes] = secret ? await fetchLetter(secret) : [body[0], fromBase64Url(body.slice(1))]
    if (kind === 'z') bytes = await pipe(bytes, new DecompressionStream('deflate-raw'))
    const l = JSON.parse(new TextDecoder().decode(bytes)) as Letter
    if (l.v !== 1 || !Array.isArray(l.verses)) return null
    // the link is written by whoever sent it: keep only what the page knows how to show
    const str = (x: unknown, n: number) => (typeof x === 'string' ? x.slice(0, n) : '')
    return {
      v: 1,
      to: str(l.to, 60),
      from: str(l.from, 60),
      message: str(l.message, 400),
      title: str(l.title, 200),
      poet: str(l.poet, 100),
      verses: l.verses.slice(0, 40).map((v) => (Array.isArray(v) ? v.slice(0, 2).map((h) => str(h, 300)) : [])),
      poem: typeof l.poem === 'number' ? l.poem : undefined,
      painting: typeof l.painting === 'string' && /^[\w-]{1,40}$/.test(l.painting) ? l.painting : undefined,
      fx: (Array.isArray(l.fx) ? l.fx : []).filter((k): k is Ambience => k === 'rain' || k === 'fire'),
      date: str(l.date, 10),
      seal: sealLetter(l.seal),
      recite: l.recite !== false && l.voice !== true && !l.vo,
      voice: l.voice === true,
      vo: readVoice(l.vo),
    }
  } catch {
    return null
  }
}

/** "الخامس عشر من ديسمبر ١٤٤٨هـ" style: the date as an old letter would write it. */
export function oldStyleDate(iso: string) {
  const d = new Date(iso + 'T12:00:00')
  if (isNaN(+d)) return ''
  const hijri = new Intl.DateTimeFormat('ar-SA-u-ca-islamic-umalqura', { day: 'numeric', month: 'long', year: 'numeric' }).format(d)
  const greg = new Intl.DateTimeFormat('ar-EG', { day: 'numeric', month: 'long', year: 'numeric' }).format(d)
  return `${hijri} · ${greg}`
}

/** One Arabic or Latin letter for the wax seal; anything else falls back to «ق». */
export function sealLetter(x: unknown, fallback = 'ق') {
  const c = typeof x === 'string' ? [...x.trim()][0] ?? '' : ''
  return /^[\u0621-\u064A\p{Lu}\p{Ll}]$/u.test(c) ? c : fallback
}

function readVoice(v: unknown): Letter['vo'] {
  if (!v || typeof v !== 'object') return undefined
  const o = v as Record<string, unknown>
  const ok =
    typeof o.id === 'string' && /^[\w-]{22}$/.test(o.id) &&
    typeof o.key === 'string' && /^[\w-]{43}$/.test(o.key) &&
    typeof o.type === 'string' && /^audio\/[\w.+-]+(;[\w=.,\s-]+)?$/.test(o.type) &&
    typeof o.exp === 'number' && Array.isArray(o.marks)
  if (!ok) return undefined
  const marks = (o.marks as unknown[]).filter((x): x is number => typeof x === 'number' && x >= 0).slice(0, 60)
  return { id: o.id as string, key: o.key as string, type: o.type as string, exp: o.exp as number, marks }
}
