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
      await el.play()
      setState('playing')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'تعذّر توليد الإلقاء')
      setState('error')
    }
  }, [verses, speed, key])

  return { state, active, progress, speed, setSpeed, toggle, stop, error }
}
