import type { useRecitation } from './useRecitation'
import type { useVoiceRecorder } from './useVoiceRecorder'

/** What the full-screen view plays: whichever recitation the reader chose on the page. */
export type Player = {
  kind: 'site' | 'voice'
  loading: boolean
  playing: boolean
  toggle: () => void
  /** verse being heard; part -1 means the whole verse (your own recording is timed per verse) */
  active: { verse: number; part: number } | null
  /** verse shown before playback starts */
  firstVerse: number
  /** to the next verse (1) or the one before (-1); only the site's recitation can */
  step?: (delta: number) => void
}

export function choosePlayer(
  mode: 'listen' | 'record' | 'original',
  rec: ReturnType<typeof useRecitation>,
  voice: ReturnType<typeof useVoiceRecorder>,
  firstSelected: number,
): Player {
  const hasRecording = voice.state === 'recorded' || voice.state === 'playing'
  if (mode === 'record' && hasRecording) {
    return {
      kind: 'voice',
      loading: false,
      playing: voice.state === 'playing',
      toggle: voice.play,
      active: voice.activeVerse !== null ? { verse: voice.activeVerse, part: -1 } : null,
      firstVerse: firstSelected,
    }
  }
  return {
    kind: 'site',
    loading: rec.state === 'loading',
    playing: rec.state === 'playing',
    toggle: rec.toggle,
    active: rec.active,
    firstVerse: 0,
    step: rec.step,
  }
}
