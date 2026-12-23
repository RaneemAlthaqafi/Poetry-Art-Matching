import type { Ambience } from '../ambience'
import type { Verse } from '../api'

/**
 * A letter is a link that carries itself: everything the recipient sees is compressed into the part
 * after "#", which browsers never send to a server. No account, no mail service, no storage, no
 * limit: the link can go by WhatsApp, email, a message or a QR code, and it never expires.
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
  // or inside the letter: encrypted on our server for a while; the key is only here, in the fragment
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

export async function letterLink(letter: Letter): Promise<string> {
  const raw = new TextEncoder().encode(JSON.stringify(letter))
  // "z" = deflated, "u" = plain (older browsers without CompressionStream)
  const body = canCompress ? 'z' + toBase64Url(await pipe(raw, new CompressionStream('deflate-raw'))) : 'u' + toBase64Url(raw)
  // a letter written from the dedications page still opens at the site's root
  return `${location.origin}${location.pathname.startsWith('/ihdaat') ? '/' : location.pathname}${PREFIX}${body}`
}

export function isLetterHash(hash = location.hash) {
  return hash.startsWith(PREFIX)
}

export async function readLetter(hash = location.hash): Promise<Letter | null> {
  if (!isLetterHash(hash)) return null
  try {
    const body = hash.slice(PREFIX.length)
    let bytes = fromBase64Url(body.slice(1))
    if (body[0] === 'z') bytes = await pipe(bytes, new DecompressionStream('deflate-raw'))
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
