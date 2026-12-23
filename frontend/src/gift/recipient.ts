import { WALL } from '../router'

/**
 * To whom a public dedication is hung, and what a search of the dedications looks for: a first name
 * alone (never a full name: the page is public and the person did not ask to be on it), or a handle
 * on one of a few social networks. The handle is only a key kept and searched inside this site; no
 * network is ever asked about it. The server (app/wall.py) applies the same rules and has the last word.
 */
export type Platform = 'snapchat' | 'x' | 'tiktok' | 'instagram' | 'telegram'

export interface Recipient {
  kind: 'name' | 'handle'
  platform: Platform | ''
  /** kept apart, so moving between name and handle loses neither */
  name: string
  handle: string
}

export const NOBODY: Recipient = { kind: 'name', platform: '', name: '', handle: '' }

interface PlatformRule {
  id: Platform
  label: string
  /** the letters a handle there may hold, its shortest and longest, and its whole shape */
  chars: RegExp
  min: number
  max: number
  shape: RegExp
  hosts: string[]
  rule: string
}

export const PLATFORMS: PlatformRule[] = [
  { id: 'snapchat', label: 'سناب شات', chars: /^[a-z0-9._-]*$/, min: 3, max: 15, shape: /^[a-z][a-z0-9._-]+[a-z0-9]$/, hosts: ['snapchat.com'], rule: 'معرِّف سناب شات من 3 إلى 15، يبدأ بحرف لاتيني.' },
  { id: 'x', label: 'X', chars: /^[a-z0-9_]*$/, min: 1, max: 15, shape: /^[a-z0-9_]+$/, hosts: ['x.com', 'twitter.com'], rule: 'معرِّف X حتى 15: حروف لاتينية وأرقام وشرطة سفلية.' },
  { id: 'tiktok', label: 'تيك توك', chars: /^[a-z0-9._]*$/, min: 2, max: 24, shape: /^[a-z0-9._]+[a-z0-9_]$/, hosts: ['tiktok.com'], rule: 'معرِّف تيك توك من 2 إلى 24: حروف لاتينية وأرقام، ولا ينتهي بنقطة.' },
  { id: 'instagram', label: 'إنستغرام', chars: /^[a-z0-9._]*$/, min: 1, max: 30, shape: /^(?!.*\.\.)[a-z0-9_](?:[a-z0-9._]*[a-z0-9_])?$/, hosts: ['instagram.com'], rule: 'معرِّف إنستغرام حتى 30: حروف لاتينية وأرقام، بلا نقطة في أوله أو آخره.' },
  { id: 'telegram', label: 'تيليقرام', chars: /^[a-z0-9_]*$/, min: 5, max: 32, shape: /^[a-z][a-z0-9_]+$/, hosts: ['t.me', 'telegram.me'], rule: 'معرِّف تيليقرام من 5 إلى 32، يبدأ بحرف لاتيني، بلا نقاط.' },
]

export const platformOf = (id: string | null | undefined) => PLATFORMS.find((p) => p.id === id) ?? null

const NAME_MAX = 24
const NAME_LETTERS = /^[A-Za-z\u0621-\u064A\u064B-\u0652\u0670\u0640\s]+$/
// the first names written as two words; anything else in two words is a full name
const ABD = new Set(['عبد', 'abd', 'abdul', 'abdel'])
const KUNYA = new Set(['ابو', 'ابا', 'ابي', 'ام', 'abu', 'abou', 'um', 'umm', 'om'])
const SECOND = new Set(['الله', 'الدين', 'الهدي', 'الاسلام', 'الرحمن'])

/** أحمد = احمد, سارة = ساره, هدى = هدي: how the server compares names. */
const fold = (s: string) =>
  s
    .replace(/[\u064B-\u0652\u0670\u0640]/g, '')
    .replace(/[أإآٱ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .toLowerCase()

const compound = (first: string, second: string) =>
  ABD.has(first)
    ? second.length >= 3 && (second.startsWith('ال') || /^[a-z]+$/.test(second))
    : KUNYA.has(first)
      ? second.length >= 2
      : SECOND.has(second) && first.length >= 2

/** What was typed or pasted as a handle: without spaces or its @, lowercased; a pasted profile link
 *  gives its handle and says which network it is from. */
export function readHandle(text: string, platform: Platform | ''): { handle: string; platform: Platform | '' } {
  let h = text.replace(/\s+/g, '').toLowerCase()
  const link = /^(?:https?:\/\/)?(?:www\.|m\.|mobile\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)\//.exec(h)
  if (link) {
    const from = PLATFORMS.find((p) => p.hosts.some((d) => link[1] === d || link[1].endsWith('.' + d)))
    if (from) {
      platform = from.id
      h = h.slice(link[0].length).split(/[?#]/)[0].split('/').filter((x) => x && x !== 'add')[0] ?? ''
    }
  }
  return { handle: h.replace(/^@+/, '').slice(0, 40), platform }
}

export type Verdict =
  | { ok: true; kind: 'name' | 'handle'; platform: Platform | ''; to: string }
  /** `error`: something to correct. `todo`: nothing wrong yet, only unfinished. */
  | { ok: false; error?: string; todo?: string }

export const FULL_NAME = 'اكتب الاسم الأول وحده؛ لا يُنشر اسمٌ كامل حفظاً لخصوصية صاحبه.'

/** Is this a recipient a dedication can be hung under? `partial`: a search as it is typed, where a
 *  beginning is enough. */
export function judge(r: Recipient, partial = false): Verdict {
  if (r.kind === 'name') {
    const name = r.name.trim().replace(/\s+/g, ' ')
    const todo = partial ? undefined : 'اكتب اسم من تهديه، فالإهداء يُعلَّق باسمه.'
    if (!name) return { ok: false, todo }
    if (!NAME_LETTERS.test(name)) return { ok: false, error: 'الاسم حروفٌ فقط، بلا أرقام ولا رموز.' }
    const words = fold(name).split(' ').filter(Boolean)
    if (words.length > 2 || (words.length === 2 && !compound(words[0], words[1]))) return { ok: false, error: FULL_NAME }
    const letters = words.join('').length
    if (letters > NAME_MAX) return { ok: false, error: `الاسم أطول من ${NAME_MAX.toLocaleString('ar-EG')} حرفاً.` }
    if (letters < 2 && !partial) return { ok: false, todo }
    return { ok: true, kind: 'name', platform: '', to: name }
  }
  const p = platformOf(r.platform)
  const h = r.handle
  if (!p) return h ? { ok: false, error: 'اختر المنصَّة أولاً.' } : { ok: false, todo: partial ? undefined : 'اختر المنصَّة واكتب معرِّف من تهديه.' }
  if (!h) return { ok: false, todo: partial ? undefined : 'اكتب معرِّف من تهديه، فالإهداء يُعلَّق به.' }
  if (!p.chars.test(h) || h.length > p.max) return { ok: false, error: p.rule }
  if (!partial) {
    if (h.length < p.min) return { ok: false, todo: p.rule }
    if (!p.shape.test(h)) return { ok: false, error: p.rule }
    if (/^\d{7,}$/.test(h)) return { ok: false, error: 'هذا رقم لا معرِّف.' }
  }
  return { ok: true, kind: 'handle', platform: p.id, to: h }
}

// -- the search of the dedications page: one link per searched name or handle ------------------------
export interface Search {
  kind: 'name' | 'handle'
  platform: Platform | ''
  q: string
}

export function searchOf(r: Recipient): Search | null {
  const v = judge(r, true)
  return v.ok ? { kind: v.kind, platform: v.platform, q: v.to } : null
}

/** /ihdaat?q=سارة, /ihdaat?k=handle&p=x&q=name: a link someone can be sent to find what was hung for them. */
export const searchPath = (s: Search | null) =>
  !s ? WALL : s.kind === 'handle' ? `${WALL}?k=handle&p=${s.platform}&q=${encodeURIComponent(s.q)}` : `${WALL}?q=${encodeURIComponent(s.q)}`

export function recipientFromLink(query: string): Recipient {
  const p = new URLSearchParams(query)
  const q = (p.get('q') ?? '').trim().slice(0, 60)
  if (p.get('k') !== 'handle') return { ...NOBODY, name: q }
  return { kind: 'handle', name: '', ...readHandle(q, platformOf(p.get('p'))?.id ?? '') }
}
