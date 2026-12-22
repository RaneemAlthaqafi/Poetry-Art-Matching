export type Verse = string[] // [صدر, عجز] or [line]

export interface Poem {
  id: number | string
  source: 'library' | 'sample' | 'custom'
  title: string
  poet: string
  era: string
  meter?: string | null
  rhyme?: string | null
  theme?: string | null
  layout: 'hemistichs' | 'lines' | 'stanzas'
  verses: Verse[]
  attribution?: { text: string; url: string } | null
  recordings?: Recording[]
}

/** A real recording: the poet reading the poem, or a singer performing it (YouTube embed). */
export interface Recording {
  kind: 'poet' | 'sung' | 'recited'
  performer: string
  video: string
  start?: number
}

export interface PoemSummary {
  id: number
  title: string
  poet: string
  era: string
  meter?: string | null
  excerpt: string
  url: string
}

export interface Poet {
  id: number
  name: string
  era: string
  exact?: boolean
}

export interface Reading {
  scene_ar?: string
  scene_en?: string
  mood?: string[]
  emotions?: string[]
  themes?: string[]
  symbols?: string[]
  colors?: string[]
  time?: string
  season?: string
}

export interface Painting {
  id: string
  title: string
  title_ar?: string
  artist: string
  artist_ar?: string
  fame?: number
  date: string
  style: string
  medium: string
  image: string
  thumb?: string
  image_large: string
  lqip?: string
  width?: number
  height?: number
  link: string
  source: string
  reading: Reading | null
  score: number
}

export interface MatchResult {
  painting: Painting
  alternatives: Painting[]
  reason: string | null
  poem_reading: Reading | null
  mode: 'vlm' | 'local'
}

export interface Withheld { withheld: true; message: string }

export interface Segment { verse: number; part: number; start: number; end: number }
export interface Recitation { audio_url: string; segments: Segment[] }

export interface Status {
  library: { poems: number; poets: number } | null
  llm: boolean
  vlm_model: string
  embed_model: string
  index: { paintings: number; vlm_readings: number } | null
  voices?: VoiceSettings
}

export interface VoiceSettings { enabled: boolean; ttl_days: number; max_mb: number }

export class ApiError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  })
  if (!r.ok) {
    let code = 'http_' + r.status
    let message = r.status === 429 ? 'طلبات كثيرة في وقت قصير، انتظر دقيقة ثم أعد المحاولة'
      : r.status >= 502 ? 'الخادم مشغول الآن، أعد المحاولة بعد لحظات'
      : 'حدث خطأ غير متوقع'
    try {
      const body = await r.json()
      const d = body.detail
      if (d && typeof d === 'object') {
        code = d.code ?? code
        message = d.message ?? message
      }
    } catch { /* not JSON */ }
    throw new ApiError(code, message)
  }
  return r.json() as Promise<T>
}

export const api = {
  status: () => req<Status>('/api/status'),
  samples: () => req<Poem[]>('/api/samples'),
  eras: () => req<{ id: number; name: string }[]>('/api/eras'),
  search: (q: string, where = 'all') =>
    req<{ poems: PoemSummary[]; poets: Poet[] }>(`/api/poems/search?q=${encodeURIComponent(q)}&where=${where}`),
  poetPoems: (id: number, page = 1) =>
    req<{ poems: PoemSummary[]; meta: { total?: number; last_page?: number } }>(`/api/poets/${id}/poems?page=${page}`),
  poem: (id: number) => req<Poem>(`/api/poems/${id}`),
  random: (eraId?: number) => req<Poem>(`/api/poems/random${eraId ? `?era_id=${eraId}` : ''}`),
  match: (verses: Verse[], exclude: string[] = [], title?: string, recent: string[] = []) =>
    req<MatchResult | Withheld>('/api/match', { method: 'POST', body: JSON.stringify({ verses, exclude, title, recent }) }),
  painting: (id: string) => req<Painting>(`/api/paintings/${encodeURIComponent(id)}`),
  recite: (verses: Verse[], speed?: number) =>
    req<Recitation>('/api/recite', { method: 'POST', body: JSON.stringify({ verses, speed }) }),
}

/** Free text -> verses: a line with "..." / tab / "  " / "*" splits into two hemistichs. */
export function parseVerses(text: string): Verse[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => l.split(/\s*(?:\.{3,}|…|\t|\s{3,}|\*{1,3})\s*/).filter(Boolean).slice(0, 2))
}
