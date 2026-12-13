import { Check, Download, ExternalLink, Gauge, Loader2, Mic, Pause, Play, RotateCcw, SkipForward, Square, Volume2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { Poem } from '../api'
import type { useRecitation } from '../useRecitation'
import { useVoiceRecorder } from '../useVoiceRecorder'

type Rec = ReturnType<typeof useRecitation>
type Mode = 'listen' | 'record'

export function PoemView({ poem, rec }: { poem: Poem; rec: Rec }) {
  const twoCol = poem.layout === 'hemistichs'
  const [mode, setMode] = useState<Mode>('listen')
  const [selected, setSelected] = useState<Set<number>>(() => new Set(poem.verses.map((_, i) => i)))
  useEffect(() => setSelected(new Set(poem.verses.map((_, i) => i))), [poem])
  const verseIds = useMemo(() => [...selected].sort((a, b) => a - b), [selected])
  const voice = useVoiceRecorder(verseIds)

  useEffect(() => {
    if (mode === 'record') rec.stop()
    else voice.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode])

  const canSelect = mode === 'record' && (voice.state === 'idle' || voice.state === 'error')
  const toggleVerse = (i: number) => {
    if (!canSelect) return
    const next = new Set(selected)
    if (next.has(i)) next.delete(i)
    else next.add(i)
    setSelected(next)
  }

  const verseClass = (vi: number, pi: number) => {
    if (mode === 'listen') return rec.active?.verse === vi && rec.active.part === pi ? 'verse-active' : ''
    if (voice.activeVerse === vi) return 'verse-active'
    return selected.has(vi) ? '' : 'opacity-30'
  }

  return (
    <article className="panel overflow-hidden">
      <header className="border-b border-line/60 px-6 pt-5 pb-4">
        <h2 className="font-poem text-3xl leading-snug text-paper">{poem.title}</h2>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-paper-dim">
          {poem.poet && <span className="text-gold">{poem.poet}</span>}
          {poem.era && <span className="chip">{poem.era}</span>}
          {poem.meter && <span className="chip">بحر {poem.meter.replace(/^بحر\s*/, '')}</span>}
          {poem.rhyme && <span className="chip">قافية {poem.rhyme}</span>}
        </div>
      </header>

      <div className="flex gap-1 border-b border-line/60 bg-ink/40 px-6 pt-3">
        {(
          [
            ['listen', 'استمع للإلقاء', Volume2],
            ['record', 'ألقِها بصوتك', Mic],
          ] as const
        ).map(([m, label, Icon]) => (
          <button
            key={m}
            onClick={() => setMode(m)}
            className={`flex items-center gap-1.5 rounded-t-lg px-3 py-2 text-sm transition ${
              mode === m ? 'bg-ink-2 text-paper' : 'text-muted hover:text-paper-dim'
            }`}
          >
            <Icon size={14} className={mode === m ? 'text-gold' : ''} /> {label}
          </button>
        ))}
      </div>

      {mode === 'listen' ? <RecitationBar rec={rec} /> : <RecordBar voice={voice} count={verseIds.length} total={poem.verses.length} />}

      <div className="scrollbar-thin max-h-[52vh] overflow-y-auto px-6 py-5">
        {poem.verses.map((v, vi) => (
          <div
            key={vi}
            onClick={() => toggleVerse(vi)}
            className={`relative rounded-lg transition ${canSelect ? 'cursor-pointer pr-7 hover:bg-ink-3/60' : ''}`}
          >
            {canSelect && (
              <span
                className={`absolute top-1/2 right-1 grid size-4 -translate-y-1/2 place-items-center rounded border ${
                  selected.has(vi) ? 'border-gold bg-gold text-ink' : 'border-line'
                }`}
              >
                {selected.has(vi) && <Check size={11} />}
              </span>
            )}
            {twoCol && v.length === 2 ? (
              <div className="grid grid-cols-2 gap-x-8 text-center max-sm:grid-cols-1 max-sm:gap-y-0">
                {v.map((h, pi) => (
                  <p key={pi} className={`verse ${verseClass(vi, pi)}`}>
                    {h}
                  </p>
                ))}
              </div>
            ) : (
              <p className={`verse text-center ${verseClass(vi, 0)}`}>{v.join(' ')}</p>
            )}
          </div>
        ))}
      </div>

      {poem.attribution && (
        <footer className="flex items-center justify-between gap-3 border-t border-line/60 px-6 py-3 text-xs text-muted">
          <span>{poem.attribution.text}</span>
          <a href={poem.attribution.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-gold/80 hover:text-gold">
            القصيدة في الديوان <ExternalLink size={12} />
          </a>
        </footer>
      )}
    </article>
  )
}

const roundBtn = 'grid size-10 shrink-0 place-items-center rounded-full transition disabled:opacity-50'

export function RecitationBar({ rec }: { rec: Rec }) {
  const playing = rec.state === 'playing'
  return (
    <div className="flex items-center gap-3 border-b border-line/60 px-6 py-3">
      <button
        onClick={rec.toggle}
        disabled={rec.state === 'loading'}
        className={`${roundBtn} bg-gold text-ink hover:bg-[#e2c385]`}
        aria-label={playing ? 'إيقاف مؤقت' : 'استمع للإلقاء'}
      >
        {rec.state === 'loading' ? <Loader2 size={18} className="animate-spin" /> : playing ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
      </button>
      <div className="min-w-0 flex-1">
        <div className="text-sm text-paper-dim">
          {rec.state === 'loading' ? 'يُولَّد الإلقاء…' : rec.state === 'error' ? rec.error : 'إلقاء صوتي'}
        </div>
        <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-line/60">
          <div className="h-full bg-gold transition-[width] duration-300" style={{ width: `${rec.progress * 100}%` }} />
        </div>
      </div>
      <label className="flex items-center gap-1 text-xs text-muted" title="سرعة الإلقاء">
        <Gauge size={14} />
        <select value={rec.speed} onChange={(e) => rec.setSpeed(Number(e.target.value))} className="bg-transparent text-paper-dim outline-none">
          <option value={0.8}>متأنٍّ</option>
          <option value={0.92}>معتدل</option>
          <option value={1.05}>سريع</option>
        </select>
      </label>
    </div>
  )
}

function RecordBar({ voice, count, total }: { voice: ReturnType<typeof useVoiceRecorder>; count: number; total: number }) {
  const t = `${Math.floor(voice.elapsed / 60)}:${String(Math.floor(voice.elapsed % 60)).padStart(2, '0')}`
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-line/60 px-6 py-3">
      {voice.state === 'recording' ? (
        <>
          <button onClick={voice.stop} className={`${roundBtn} bg-rose text-ink hover:opacity-90`} aria-label="إنهاء التسجيل">
            <Square size={16} fill="currentColor" />
          </button>
          <div className="min-w-0 flex-1 text-sm">
            <span className="me-2 inline-block size-2 animate-pulse rounded-full bg-rose" />
            <span className="text-paper">يسجّل {t}</span>
            <span className="ms-2 text-muted">
              البيت {(voice.position ?? 0) + 1} من {count}: انتقل للتالي بالزر أو المسافة
            </span>
          </div>
          <button onClick={voice.next} className="btn-ghost !py-1.5">
            <SkipForward size={14} className="-scale-x-100" /> البيت التالي
          </button>
        </>
      ) : voice.state === 'recorded' || voice.state === 'playing' ? (
        <>
          <button onClick={voice.play} className={`${roundBtn} bg-gold text-ink hover:bg-[#e2c385]`} aria-label="استمع لتسجيلك">
            {voice.state === 'playing' ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
          </button>
          <div className="min-w-0 flex-1 text-sm text-paper-dim">إلقاؤك جاهز</div>
          {voice.url && (
            <a href={voice.url} download="القصيدة-بصوتي.webm" className="btn-ghost !py-1.5">
              <Download size={14} /> تنزيل
            </a>
          )}
          <button onClick={voice.reset} className="btn-ghost !py-1.5">
            <RotateCcw size={14} /> من جديد
          </button>
        </>
      ) : (
        <>
          <button onClick={voice.start} disabled={!count} className={`${roundBtn} bg-rose text-ink hover:opacity-90`} aria-label="ابدأ التسجيل">
            <Mic size={18} />
          </button>
          <div className="min-w-0 flex-1 text-sm text-paper-dim">
            {voice.error ? (
              <span className="text-rose">{voice.error}</span>
            ) : (
              <>
                اختر الأبيات بالنقر عليها ({count} من {total})، ثم ابدأ وألقِ على رتمك
              </>
            )}
          </div>
        </>
      )}
    </div>
  )
}
