import { useCallback, useEffect, useRef, useState } from 'react'

export type RecorderState = 'idle' | 'recording' | 'recorded' | 'playing' | 'error'

/**
 * Record yourself reciting the chosen verses, at your own rhythm: while recording, the current verse
 * is highlighted and you move to the next with the "next verse" button (or Space / Enter). Each
 * verse's start time is kept, so playback highlights the verses in step with your voice.
 * Everything stays in the browser: nothing is uploaded.
 */
export function useVoiceRecorder(verseIds: number[]) {
  const [state, setState] = useState<RecorderState>('idle')
  const [current, setCurrent] = useState<number | null>(null) // index into verseIds
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [elapsed, setElapsed] = useState(0)
  // the finished take, for the gift clip: the audio and when each verse starts in it
  const [take, setTake] = useState<{ blob: Blob; marks: number[]; verses: number[] } | null>(null)
  const recorder = useRef<MediaRecorder | null>(null)
  const stream = useRef<MediaStream | null>(null)
  const startedAt = useRef(0)
  const marks = useRef<number[]>([]) // start second of each verse in the recording
  const audio = useRef<HTMLAudioElement | null>(null)
  const timer = useRef(0)

  const cleanupStream = () => {
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
    window.clearInterval(timer.current)
  }

  useEffect(
    () => () => {
      cleanupStream()
      audio.current?.pause()
    },
    [],
  )

  const start = useCallback(async () => {
    if (!verseIds.length) return
    setError(null)
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    } catch {
      setError('لم يُسمح باستخدام الميكروفون')
      setState('error')
      return
    }
    const chunks: Blob[] = []
    const mimeType = ['audio/mp4;codecs=mp4a.40.2', 'audio/mp4', 'audio/webm;codecs=opus'].find((m) => MediaRecorder.isTypeSupported(m))
    const rec = new MediaRecorder(stream.current, mimeType ? { mimeType } : undefined)
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    rec.onstop = () => {
      const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' })
      setUrl((old) => {
        if (old) URL.revokeObjectURL(old)
        return URL.createObjectURL(blob)
      })
      setTake({ blob, marks: [...marks.current], verses: verseIds.slice(0, marks.current.length) })
      setState('recorded')
      setCurrent(null)
      cleanupStream()
    }
    recorder.current = rec
    rec.start()
    startedAt.current = performance.now()
    marks.current = [0]
    setCurrent(0)
    setElapsed(0)
    timer.current = window.setInterval(() => setElapsed((performance.now() - startedAt.current) / 1000), 250)
    setState('recording')
  }, [verseIds])

  const stop = useCallback(() => {
    if (recorder.current?.state === 'recording') recorder.current.stop()
  }, [])

  const next = useCallback(() => {
    if (state !== 'recording' || current === null) return
    if (current + 1 >= verseIds.length) {
      stop()
      return
    }
    marks.current.push((performance.now() - startedAt.current) / 1000)
    setCurrent(current + 1)
  }, [state, current, verseIds.length, stop])

  const play = useCallback(() => {
    if (!url) return
    if (audio.current && !audio.current.paused) {
      audio.current.pause()
      setState('recorded')
      return
    }
    const el = new Audio(url)
    el.ontimeupdate = () => {
      const t = el.currentTime
      let i = 0
      while (i + 1 < marks.current.length && t >= marks.current[i + 1]) i++
      setCurrent(i)
    }
    el.onended = () => {
      setCurrent(null)
      setState('recorded')
    }
    audio.current = el
    void el.play()
    setState('playing')
  }, [url])

  // keyboard: Space / Enter moves to the next verse while recording
  useEffect(() => {
    if (state !== 'recording') return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === ' ' || e.key === 'Enter') {
        e.preventDefault()
        next()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [state, next])

  const reset = useCallback(() => {
    audio.current?.pause()
    if (url) URL.revokeObjectURL(url)
    setUrl(null)
    setTake(null)
    setCurrent(null)
    setState('idle')
  }, [url])

  return {
    state,
    error,
    url,
    take,
    elapsed,
    activeVerse: current === null ? null : verseIds[current] ?? null,
    position: current,
    start,
    stop,
    next,
    play,
    reset,
  }
}
