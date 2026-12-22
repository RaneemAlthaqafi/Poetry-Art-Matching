import { Check, Download, ExternalLink, Gauge, Gift, Loader2, Mic, Music, Pause, Play, RotateCcw, SkipForward, Square, Volume2 } from 'lucide-react'
import { useState } from 'react'
import type { Poem, Recording } from '../api'
import type { useRecitation } from '../useRecitation'
import type { useVoiceRecorder } from '../useVoiceRecorder'

type Rec = ReturnType<typeof useRecitation>
type Mode = 'listen' | 'record' | 'original'

export function PoemView({
  poem,
  rec,
  voice,
  mode,
  onMode: setMode,
  selected,
  onSelect: setSelected,
  onGift,
  mobile = false,
}: {
  poem: Poem
  rec: Rec
  voice: ReturnType<typeof useVoiceRecorder>
  mode: Mode
  onMode: (m: Mode) => void
  selected: Set<number>
  onSelect: (s: Set<number>) => void
  onGift?: () => void
  /** phone: no panel (the view is the screen), the play button lives in the bottom bar */
  mobile?: boolean
}) {
  const px = mobile ? 'px-1' : 'px-6'
  const twoCol = poem.layout === 'hemistichs'
  const count = selected.size

  const recordings = poem.recordings ?? []
  const tabs = [
    ['listen', mobile ? 'الإلقاء' : 'استمع للإلقاء', Volume2],
    ['record', mobile ? 'بصوتك' : 'ألقِها بصوتك', Mic],
    ...(recordings.length ? [['original', mobile ? 'الأرشيف' : 'من الأرشيف', Music] as const] : []),
  ] as const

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
    <article className={mobile ? '' : 'panel overflow-hidden'}>
      <header className={`border-b border-line/60 ${px} ${mobile ? 'pt-3 pb-4' : 'pt-5 pb-4'}`}>
        <h2 className={`font-poem leading-snug text-paper ${mobile ? 'text-[1.75rem]' : 'text-3xl'}`}>{poem.title}</h2>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-paper-dim">
          {poem.poet && <span className="text-gold">{poem.poet}</span>}
          {poem.era && <span className="chip">{poem.era}</span>}
          {poem.meter && <span className="chip">بحر {poem.meter.replace(/^بحر\s*/, '')}</span>}
          {poem.rhyme && <span className="chip">قافية {poem.rhyme}</span>}
        </div>
      </header>

      <div
        role="tablist"
        aria-label="الإلقاء"
        className={mobile ? 'mt-4 flex gap-1 rounded-full bg-ink p-1' : 'flex gap-1 border-b border-line/60 bg-ink/40 px-6 pt-3'}
      >
        {tabs.map(([m, label, Icon]) => (
          <button
            key={m}
            role="tab"
            aria-selected={mode === m}
            onClick={() => setMode(m)}
            className={`flex items-center gap-1.5 whitespace-nowrap text-sm transition ${
              mobile ? 'h-10 flex-1 justify-center rounded-full' : 'rounded-t-lg px-3 py-2'
            } ${mode === m ? (mobile ? 'bg-ink-3 text-paper' : 'bg-ink-2 text-paper') : 'text-muted hover:text-paper-dim'}`}
          >
            <Icon size={14} className={mode === m ? 'text-gold' : ''} /> {label}
          </button>
        ))}
      </div>

      {mode === 'original' && recordings.length ? (
        <OriginalBar key={poem.id} recordings={recordings} px={px} />
      ) : mode === 'record' ? (
        <RecordBar voice={voice} count={count} total={poem.verses.length} onGift={onGift} px={px} />
      ) : (
        <RecitationBar rec={rec} px={px} hidePlay={mobile} />
      )}

      <div className={mobile ? 'py-4' : 'scrollbar-thin max-h-[52vh] overflow-y-auto px-6 py-5'}>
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
        <footer className={`flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line/60 ${px} py-3 text-xs text-muted`}>
          <span className="min-w-0">المصدر: {poem.attribution.text}</span>
          <a href={poem.attribution.url} target="_blank" rel="noreferrer" className="flex min-h-11 items-center gap-1 whitespace-nowrap text-gold/80 hover:text-gold lg:min-h-0">
            صفحة القصيدة الأصلية <ExternalLink size={12} />
          </a>
        </footer>
      )}
    </article>
  )
}

/** The poem in a real voice. Only a thumbnail until the reader presses play, so YouTube's player
 *  (and its cookies) never load for anyone who does not ask for it. */
function OriginalBar({ recordings, px = 'px-6' }: { recordings: Recording[]; px?: string }) {
  const [i, setI] = useState(0)
  const [playing, setPlaying] = useState(false)
  const r = recordings[Math.min(i, recordings.length - 1)]
  const who = (x: Recording) => ({ poet: `بصوت ${x.performer}`, sung: `غناء ${x.performer}`, recited: `إلقاء ${x.performer}` })[x.kind]
  const src = `https://www.youtube-nocookie.com/embed/${r.video}?autoplay=1&rel=0&start=${r.start ?? 0}`
  return (
    <div className={`border-b border-line/60 ${px} py-3`}>
      {recordings.length > 1 && (
        <div className="mb-3 flex flex-wrap gap-2">
          {recordings.map((x, k) => (
            <button
              key={x.video}
              onClick={() => {
                setI(k)
                setPlaying(false)
              }}
              className={`chip transition ${k === i ? '!border-gold text-gold' : 'hover:text-paper'}`}
            >
              {who(x)}
            </button>
          ))}
        </div>
      )}
      {playing ? (
        <div className="aspect-video overflow-hidden rounded-lg bg-ink">
          <iframe
            src={src}
            title={who(r)}
            className="size-full"
            allow="autoplay; encrypted-media; picture-in-picture"
            allowFullScreen
            referrerPolicy="strict-origin-when-cross-origin"
          />
        </div>
      ) : (
        <div className="flex items-center gap-3">
          <button
            onClick={() => setPlaying(true)}
            className="group relative h-14 w-24 shrink-0 overflow-hidden rounded-lg bg-ink"
            aria-label={`شغّل ${who(r)}`}
          >
            <img src={`https://i.ytimg.com/vi/${r.video}/mqdefault.jpg`} alt="" loading="lazy" className="size-full object-cover opacity-70 transition group-hover:opacity-90" />
            <span className="absolute inset-0 grid place-items-center">
              <span className="grid size-8 place-items-center rounded-full bg-gold text-ink">
                <Play size={14} className="translate-x-px" />
              </span>
            </span>
          </button>
          <div className="min-w-0 flex-1">
            <div className="text-sm text-paper">{who(r)}</div>
            <div className="mt-0.5 text-xs text-muted">{{ poet: 'تسجيل حقيقي للشاعر يلقي قصيدته', sung: 'القصيدة كما غُنّيت', recited: 'إلقاء بصوت بشري' }[r.kind]}</div>
          </div>
          <a
            href={`https://www.youtube.com/watch?v=${r.video}`}
            target="_blank"
            rel="noreferrer"
            className="flex min-h-11 shrink-0 items-center gap-1 whitespace-nowrap text-xs text-gold/80 hover:text-gold lg:min-h-0"
          >
            يوتيوب <ExternalLink size={12} />
          </a>
        </div>
      )}
    </div>
  )
}

const roundBtn = 'grid size-11 lg:size-10 shrink-0 place-items-center rounded-full transition disabled:opacity-50'

export function RecitationBar({ rec, px = 'px-6', hidePlay = false }: { rec: Rec; px?: string; hidePlay?: boolean }) {
  const playing = rec.state === 'playing'
  return (
    <div className={`flex items-center gap-3 border-b border-line/60 ${px} py-3`}>
      {!hidePlay && (
      <button
        onClick={rec.toggle}
        disabled={rec.state === 'loading'}
        className={`${roundBtn} bg-gold text-ink hover:bg-[#e2c385]`}
        aria-label={playing ? 'إيقاف مؤقت' : 'استمع للإلقاء'}
      >
        {rec.state === 'loading' ? <Loader2 size={18} className="animate-spin" /> : playing ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
      </button>
      )}
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm text-paper-dim">
          {rec.state === 'loading' ? 'يُولَّد الإلقاء…' : rec.state === 'error' ? rec.error : hidePlay ? (playing ? 'يُلقى الآن' : 'استمع من زر التشغيل في الأسفل') : 'إلقاء صوتي'}
        </div>
        <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-line/60">
          <div className="h-full bg-gold transition-[width] duration-300" style={{ width: `${rec.progress * 100}%` }} />
        </div>
      </div>
      <label className="flex shrink-0 items-center gap-1 text-xs text-muted" title="سرعة الإلقاء">
        <Gauge size={14} />
        <select value={rec.speed} onChange={(e) => rec.setSpeed(Number(e.target.value))} aria-label="سرعة الإلقاء" className="bg-transparent text-paper-dim outline-none max-lg:min-h-11">
          <option value={0.8}>متأنٍّ</option>
          <option value={0.92}>معتدل</option>
          <option value={1.05}>سريع</option>
        </select>
      </label>
    </div>
  )
}

function RecordBar({ voice, count, total, onGift, px = 'px-6' }: { voice: ReturnType<typeof useVoiceRecorder>; count: number; total: number; onGift?: () => void; px?: string }) {
  const t = `${Math.floor(voice.elapsed / 60)}:${String(Math.floor(voice.elapsed % 60)).padStart(2, '0')}`
  return (
    <div className={`flex flex-wrap items-center gap-3 border-b border-line/60 ${px} py-3`}>
      {voice.state === 'recording' ? (
        <>
          <button onClick={voice.stop} className={`${roundBtn} bg-rose text-ink hover:opacity-90`} aria-label="إنهاء التسجيل">
            <Square size={16} fill="currentColor" />
          </button>
          <div className="min-w-0 flex-1 text-sm">
            <span className="me-2 inline-block size-2 animate-pulse rounded-full bg-rose" />
            <span className="text-paper">يسجّل {t}</span>
            <span className="ms-2 text-muted">
              البيت {(voice.position ?? 0) + 1} من {count}<span className="max-lg:hidden">: انتقل للتالي بالزر أو المسافة</span>
            </span>
          </div>
          <button onClick={voice.next} className="btn-ghost whitespace-nowrap !py-1.5 max-lg:min-h-11">
            <SkipForward size={14} className="-scale-x-100" /> البيت التالي
          </button>
        </>
      ) : voice.state === 'recorded' || voice.state === 'playing' ? (
        <>
          <button onClick={voice.play} className={`${roundBtn} bg-gold text-ink hover:bg-[#e2c385]`} aria-label="استمع لتسجيلك">
            {voice.state === 'playing' ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
          </button>
          <div className="min-w-0 flex-1 text-sm text-paper-dim">إلقاؤك جاهز</div>
          {onGift && (
            <button onClick={onGift} className="btn-gold whitespace-nowrap !px-4 !py-1.5 text-sm max-lg:min-h-11">
              <Gift size={14} /> أهدِها
            </button>
          )}
          {voice.url && (
            <a href={voice.url} download={`القصيدة-بصوتي.${voice.take?.blob.type.includes('mp4') ? 'm4a' : 'webm'}`} className="btn-ghost whitespace-nowrap !py-1.5 max-lg:min-h-11">
              <Download size={14} /> تنزيل
            </a>
          )}
          <button onClick={voice.reset} className="btn-ghost whitespace-nowrap !py-1.5 max-lg:min-h-11">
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
