import { ApiError, req, type Dedication, type Verse } from '../api'
import { WALL } from '../router'
import type { Platform, Search } from './recipient'

/**
 * A public dedication: unlike a letter (which lives inside its own link), this one is sent to the
 * site and shown to everyone, with its voice if the sender adds one. The sender's browser keeps the
 * delete token, and the delete link carries it after "#", so it can be removed from anywhere.
 */
export interface NewDedication {
  /** a first name alone, or a handle on `to_platform` */
  to: string
  to_kind: 'name' | 'handle'
  to_platform?: Platform | ''
  from: string
  message: string
  kind: 'poem' | 'own'
  poem_id?: number
  verse_ids?: number[]
  verses?: Verse[]
  title?: string
  poet?: string
  painting?: string
  seal?: string
  recite: boolean
  voice_marks?: number[]
}

export interface Published {
  dedication: Dedication
  token: string
  /** the words were published, but the voice could not be kept */
  voiceError?: string
}

export async function publishDedication(d: NewDedication, voice?: Blob | null): Promise<Published> {
  const out = await req<{ dedication: Dedication; delete_token: string }>('/api/wall', { method: 'POST', body: JSON.stringify(d) })
  const published: Published = { dedication: out.dedication, token: out.delete_token }
  remember(published)
  if (voice) {
    try {
      published.dedication = await req<Dedication>(`/api/wall/${out.dedication.id}/voice`, {
        method: 'PUT',
        headers: { 'Content-Type': voice.type || 'audio/webm', 'X-Delete-Token': out.delete_token },
        body: voice,
      })
    } catch (e) {
      published.voiceError = e instanceof ApiError ? e.message : 'تعذَّر حفظ الصوت'
    }
  }
  return published
}

export const wall = {
  list: (s: Search | null, before?: number) =>
    req<{ items: Dedication[]; next: number | null; total: number }>(
      `/api/wall?${s ? `kind=${s.kind}&platform=${s.platform}&q=${encodeURIComponent(s.q)}` : ''}${before ? `&before=${before}` : ''}`,
    ),
  get: (id: string) => req<Dedication>(`/api/wall/${id}`),
  report: (id: string) => req<{ reported: boolean }>(`/api/wall/${id}/report`, { method: 'POST' }),
  remove: async (id: string, token: string) => {
    await req<void>(`/api/wall/${id}`, { method: 'DELETE', headers: { 'X-Delete-Token': token } })
    forget(id)
  },
}

export const dedicationPath = (id: string) => `${WALL}/${id}`
export const dedicationLink = (id: string) => `${location.origin}${dedicationPath(id)}`
export const voiceUrl = (id: string) => `/api/wall/${id}/voice`
/** The sender keeps this link: it opens their dedication with the button that removes it. */
export const deleteLink = (p: Pick<Published, 'dedication' | 'token'>) => `${dedicationLink(p.dedication.id)}#delete=${p.token}`

// what this browser published (id -> delete token), so its sender finds the delete button without the link
const MINE = 'my-dedications'
function mine(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(MINE) || '{}') || {}
  } catch {
    return {}
  }
}
function save(m: Record<string, string>) {
  try {
    localStorage.setItem(MINE, JSON.stringify(m))
  } catch {
    /* private mode: the delete link still works */
  }
}
function remember(p: Published) {
  save({ ...mine(), [p.dedication.id]: p.token })
}
function forget(id: string) {
  const m = mine()
  delete m[id]
  save(m)
}
/** The delete token for a dedication: from its delete link, or kept by this browser. */
export function tokenFor(id: string): string | null {
  const fromLink = /^#delete=([\w-]{20,})$/.exec(location.hash)?.[1]
  return fromLink ?? mine()[id] ?? null
}

// the reader's own reports, so the button says "reported" instead of asking twice
const REPORTED = 'reported-dedications'
export function hasReported(id: string) {
  try {
    return (JSON.parse(localStorage.getItem(REPORTED) || '[]') as string[]).includes(id)
  } catch {
    return false
  }
}
export function markReported(id: string) {
  try {
    const all = JSON.parse(localStorage.getItem(REPORTED) || '[]') as string[]
    localStorage.setItem(REPORTED, JSON.stringify([id, ...all.filter((x) => x !== id)].slice(0, 200)))
  } catch {
    /* nothing to remember */
  }
}

/** "قبل ساعتين"، "أمس": how long ago, as Arabic says it. */
export function ago(unixSeconds: number) {
  const s = Math.max(0, Date.now() / 1000 - unixSeconds)
  const rtf = new Intl.RelativeTimeFormat('ar', { numeric: 'auto' })
  if (s < 90) return 'الآن'
  if (s < 3600) return rtf.format(-Math.round(s / 60), 'minute')
  if (s < 86400) return rtf.format(-Math.round(s / 3600), 'hour')
  if (s < 30 * 86400) return rtf.format(-Math.round(s / 86400), 'day')
  return new Intl.DateTimeFormat('ar-EG', { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(unixSeconds * 1000))
}
