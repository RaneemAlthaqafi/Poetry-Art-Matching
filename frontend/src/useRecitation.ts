import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Segment, type Verse } from './api'

export type RecitationState = 'idle' | 'loading' | 'playing' | 'paused' | 'error'

/** Generates (server-side, cached) and plays the recitation, and reports which hemistich is being said. */
export function useRecitation(verses: Verse[] | null) {
  const audio = useRef<HTMLAudioElement | null>(null)
  const segments = useRef<Segment[]>([])
  const loadedFor = useRef<string>('')
  const [state, setState] = useState<RecitationState>('idle')
  const [active, setActive] = useState<{ verse: number; part: number } | null>(null)
  const [progress, setProgress] = useState(0)
  const [speed, setSpeed] = useState(0.92)
  const [error, setError] = useState<string | null>(null)
  // a verse asked for before the audio exists: playback starts from it once it arrives
  const pending = useRef<number | null>(null)

  const key = verses ? JSON.stringify([verses, speed]) : ''

  const stop = useCallback(() => {
    audio.current?.pause()
    audio.current = null
    setActive(null)
    setProgress(0)
    setState('idle')
  }, [])

  // a new poem or speed invalidates the current audio
  useEffect(() => {
    if (loadedFor.current && loadedFor.current !== key) {
      stop()
      loadedFor.current = ''
    }
  }, [key, stop])

  useEffect(() => () => audio.current?.pause(), [])

  const toggle = useCallback(async () => {
    if (!verses?.length) return
    const a = audio.current
    if (a && loadedFor.current === key) {
      if (a.paused) {
        await a.play()
        setState('playing')
      } else {
        a.pause()
        setState('paused')
      }
      return
    }
    setState('loading')
    setError(null)
    try {
      const rec = await api.recite(verses, speed)
      segments.current = rec.segments
      const el = new Audio(rec.audio_url)
      el.ontimeupdate = () => {
        const t = el.currentTime
        const seg = segments.current.find((s) => t >= s.start - 0.05 && t <= s.end + 0.15)
        setActive(seg ? { verse: seg.verse, part: seg.part } : null)
        setProgress(el.duration ? t / el.duration : 0)
      }
      el.onended = () => {
        setActive(null)
        setProgress(1)
        setState('idle')
      }
      audio.current = el
      loadedFor.current = key
      const from = pending.current === null ? undefined : rec.segments.find((s) => s.verse === pending.current)
      pending.current = null
      if (from) el.currentTime = from.start
      await el.play()
      setState('playing')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'تعذَّر توليد الإلقاء')
      setState('error')
    }
  }, [verses, speed, key])

  /** Jump to a verse: at once when the recitation is loaded, otherwise it starts from that verse. */
  const seek = useCallback(
    (verse: number) => {
      if (!verses?.length) return
      const v = Math.max(0, Math.min(verses.length - 1, verse))
      const a = audio.current
      if (a && loadedFor.current === key) {
        const seg = segments.current.find((s) => s.verse === v)
        if (!seg) return
        a.currentTime = seg.start
        setActive({ verse: seg.verse, part: seg.part })
        if (a.paused) void a.play().then(() => setState('playing')).catch(() => {})
        return
      }
      if (state === 'loading') return
      pending.current = v
      void toggle()
    },
    [verses, key, state, toggle],
  )

  /** The next verse (1) or the one before (-1), from wherever the voice is now. */
  const step = useCallback(
    (delta: number) => {
      const a = audio.current
      if (!a || loadedFor.current !== key) {
        if (delta > 0) seek(0)
        return
      }
      const t = a.currentTime
      let verse = 0
      for (const s of segments.current) if (s.start <= t + 0.05) verse = Math.max(verse, s.verse)
      seek(verse + delta)
    },
    [key, seek],
  )

  return { state, active, progress, speed, setSpeed, toggle, stop, seek, step, error }
}
