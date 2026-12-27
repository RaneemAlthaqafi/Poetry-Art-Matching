import {
  BookOpen,
  Check,
  ChevronLeft,
  Download,
  Ellipsis,
  ExternalLink,
  Gauge,
  Gift,
  Landmark,
  Loader2,
  MailOpen,
  Maximize2,
  Mic,
  Music,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  SkipForward,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { paintingImg, SIZES, type MatchResult, type Painting, type Poem, type Recording } from '../api'
import type { Player } from '../player'
import { Link, WALL } from '../router'
import type { useRecitation } from '../useRecitation'
import type { useVoiceRecorder } from '../useVoiceRecorder'
import { Occasion, useExplanation, useWordNotes } from './Explain'
import { TAGLINE, Wordmark } from './Logo'
import { ReadingChips } from './MatchView'
import { OriginalBar } from './PoemView'
import { Sheet } from './Sheet'

type Voice = ReturnType<typeof useVoiceRecorder>
type Rec = ReturnType<typeof useRecitation>
type Mode = 'listen' | 'record' | 'original'
type Panel = 'picker' | 'more' | 'record' | 'archive' | null

/** A short tick under the finger where the phone has one (Android); silent elsewhere. */
const buzz = (ms = 10) => {
  try {
    navigator.vibrate?.(ms)
  } catch {
    /* not allowed here: no matter */
  }
}

const ar = (n: number) => n.toLocaleString('ar-EG')

/** The phone: the painting hangs at the top and stays there, the poem scrolls under it and lights
 *  verse by verse with the voice, and the three next steps sit under the thumb, each named in words. */
export function MobileShell({
  onHome,
  poem,
  result,
  painting,
  withheld,
  matching,
  error,
  player,
  rec,
  voice,
  mode,
  onMode,
  selected,
  onSelectVerses,
  picker,
  loading,
  footer,
  wall = true,
  recordSignal = 0,
  onSelect,
  onAnother,
  onImmersive,
  onGift,
}: {
  poem: Poem | null
  result: MatchResult | null
  painting: Painting | null
  withheld: string | null
  matching: boolean
  error: string | null
  player: Player
  rec: Rec
  voice: Voice
  mode: Mode
  onHome: () => void
  onMode: (m: Mode) => void
  selected: Set<number>
  onSelectVerses: (s: Set<number>) => void
  /** the poem picker: on the first screen, and later inside the sheet (bare, without its own heading) */
  picker: (inSheet: boolean) => ReactNode
  loading: ReactNode
  footer: ReactNode
  /** the public dedications are open */
  wall?: boolean
  /** raised by the gift when the sender asks to record first: opens the recorder */
  recordSignal?: number
  onSelect: (p: Painting) => void
  onAnother: () => void
  onImmersive: () => void
  onGift: () => void
}) {
  const [panel, setPanel] = useState<Panel>(null)
  const [allVerses, setAllVerses] = useState(false)

  // a new poem opens at the top, with nothing over it
  const [shownPoem, setShownPoem] = useState(poem)
  if (poem !== shownPoem) {
    setShownPoem(poem)
    setPanel(null)
    setAllVerses(false)
  }
  useLayoutEffect(() => {
    window.scrollTo(0, 0)
  }, [poem])

  const openRecorder = () => {
    if (player.kind === 'site' && player.playing) player.toggle()
    if (mode !== 'record') onMode('record')
    setPanel('record')
  }
  useEffect(() => {
    if (recordSignal) openRecorder()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recordSignal])

  // the painting arrives: a small tick, as a frame settles on its nail
  const paintingId = painting?.id
  useEffect(() => {
    if (paintingId) buzz(12)
  }, [paintingId])

  const stage = useRef<HTMLDivElement>(null)
  const dock = useRef<HTMLElement>(null)
  const activeVerse = player.active?.verse ?? null
  const follow = useFollow(activeVerse, stage, dock)

  const explanation = useExplanation(poem)
  const notes = useWordNotes(explanation)

  const [hint, dismissHint] = useOnce('hint-listen')
  useEffect(() => {
    if (player.playing) dismissHint()
  }, [player.playing, dismissHint])

  if (!poem)
    return (
      <div className="px-safe pt-safe min-h-dvh pb-safe">
        <header className="pt-6 pb-5 short:pt-3 short:pb-3">
          <div className="flex items-start justify-between gap-3">
            <h1 className="text-gold">
              <Wordmark height={56} animated />
            </h1>
            {wall && (
              <Link to={WALL} className="-me-1 flex h-11 shrink-0 items-center gap-1.5 whitespace-nowrap px-1 text-sm text-paper-dim active:text-gold">
                <MailOpen size={16} className="text-gold/80" /> الإهداءات
              </Link>
            )}
          </div>
          <p className="mt-2 truncate text-xs text-muted">{TAGLINE}</p>
        </header>
        <p className="mb-4 font-poem text-2xl leading-10 text-paper short:mb-2">اختر قصيدة، ونعلّق لها لوحتها.</p>
        {picker(false)}
        <div className="mt-12">{footer}</div>
      </div>
    )

  const ready = !!(painting || withheld)
  const recordings = poem.recordings ?? []
  const hasTake = voice.state === 'recorded' || voice.state === 'playing'
  const total = poem.verses.length
  const FOLD = 10
  const folded = !allVerses && total > FOLD + 2
  if (folded && activeVerse !== null && activeVerse >= FOLD) setAllVerses(true)
  const verses = folded ? poem.verses.slice(0, FOLD) : poem.verses

  const closeRecorder = () => {
    if (voice.state === 'recording') voice.stop()
    else if (voice.state === 'idle' || voice.state === 'error') onMode('listen')
    setPanel(null)
  }
  const openArchive = () => {
    if (player.playing) player.toggle()
    setPanel('archive')
  }
  const isBest = !!result && !!painting && painting.id === result.painting.id
  const others = result ? [result.painting, ...result.alternatives] : []

  return (
    <div className="min-h-dvh bg-ink">
      {/* the notch stays ink while the page scrolls under the hanging painting */}
      <div aria-hidden className="fixed inset-x-0 top-0 z-30 bg-ink" style={{ height: 'env(safe-area-inset-top)' }} />

      <header className="pt-safe px-safe">
        <div className="flex h-14 items-center justify-between gap-3">
          <button onClick={onHome} aria-label="مُعلَّقة: الصفحة الرئيسة" className="-ms-1 flex h-11 items-center px-1 text-gold">
            <Wordmark height={32} />
          </button>
          <button
            onClick={() => setPanel('picker')}
            className="-me-1 flex h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-full px-3 text-sm text-paper-dim active:bg-ink-3 active:text-paper"
          >
            <BookOpen size={16} className="text-gold" /> قصيدة أخرى
          </button>
        </div>
      </header>

      {withheld ? (
        <div className="px-safe py-8 text-center">
          <p className="font-poem text-3xl leading-relaxed text-gold">صلى الله عليه وسلم</p>
          <p className="mt-4 font-poem text-xl leading-9 text-paper">{withheld}</p>
        </div>
      ) : (
        <div ref={stage} className="sticky z-20 bg-ink" style={{ top: 'env(safe-area-inset-top)' }}>
          {result && painting ? (
            <Hanging painting={painting} busy={matching} onImmersive={onImmersive} onAnother={onAnother} />
          ) : matching ? (
            <div className="grid h-[34svh] place-items-center">{loading}</div>
          ) : null}
          {/* the verses slip under the painting, not cut by it */}
          <div aria-hidden className="pointer-events-none absolute inset-x-0 top-full h-5 bg-gradient-to-b from-ink to-transparent" />
        </div>
      )}
      {error && <p className="px-safe pt-3 text-sm text-rose">{error}</p>}

      <main className="px-safe" style={{ paddingBottom: 'calc(6.5rem + env(safe-area-inset-bottom))' }}>
        <section aria-label="القصيدة" className="pt-4">
          <h2 className="font-poem text-[1.6rem] leading-snug text-paper">{poem.title}</h2>
          {(poem.poet || poem.era) && (
            <p className="mt-1 text-sm text-muted">
              {poem.poet && <span className="text-gold">{poem.poet}</span>}
              {poem.poet && poem.era && ' · '}
              {poem.era}
            </p>
          )}

          {/* the other voices, each said in words: your own, and the real recordings when there are any */}
          <div className="-mx-1 mt-3 flex flex-wrap gap-x-1">
            <button onClick={openRecorder} className="flex h-11 max-w-full items-center gap-2 whitespace-nowrap rounded-full px-2 text-sm text-paper-dim active:bg-ink-3">
              <span className={`grid size-7 shrink-0 place-items-center rounded-full ${hasTake ? 'bg-gold text-ink' : 'bg-rose/15 text-rose'}`}>
                {hasTake ? <Check size={14} /> : <Mic size={14} />}
              </span>
              {hasTake ? 'تسجيلك جاهز' : 'سجّلها بصوتك'}
            </button>
            {recordings.length > 0 && (
              <button onClick={openArchive} className="flex h-11 min-w-0 max-w-full items-center gap-2 rounded-full px-2 text-sm text-paper-dim active:bg-ink-3">
                <span className="grid size-7 shrink-0 place-items-center rounded-full bg-gold/15 text-gold">
                  <Music size={14} />
                </span>
                <span className="truncate">{recordings.length > 1 ? `اسمعها بأصوات حقيقية (${ar(recordings.length)})` : `اسمعها ${byWhom(recordings[0])}`}</span>
              </button>
            )}
          </div>

          <div className="mt-2 pb-2">
            {verses.map((v, vi) => {
              const lit = player.active?.verse === vi
              const dim = activeVerse !== null && !lit
              return (
                <div key={vi} ref={lit ? follow : undefined} className={`py-1.5 text-center transition-opacity duration-500 ${dim ? 'opacity-45' : ''}`}>
                  {v.map((h, pi) => (
                    <p
                      key={pi}
                      className={`font-poem text-[1.4rem] leading-[2] transition-colors duration-300 ${
                        lit && (player.active!.part === pi || player.active!.part === -1) ? 'verse-active' : 'text-paper/90'
                      }`}
                    >
                      {notes.words(h, vi, pi, v)}
                    </p>
                  ))}
                </div>
              )
            })}
          </div>
          {notes.card}
          {folded && (
            <button onClick={() => setAllVerses(true)} className="mx-auto flex h-11 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-sm text-gold active:bg-ink-3">
              أكمل القصيدة · {ar(total)} بيتاً
            </button>
          )}
          {(poem.meter || poem.rhyme) && (
            <p className="mt-3 text-center text-xs text-muted">
              {poem.meter && `بحر ${poem.meter.replace(/^بحر\s*/, '')}`}
              {poem.meter && poem.rhyme && ' · '}
              {poem.rhyme && `قافية ${poem.rhyme}`}
            </p>
          )}
          <Occasion explanation={explanation} className="mt-1" />
        </section>

        {result && painting && !withheld && (
          <section aria-label="اللوحة" className="mt-8 border-t border-line/50 pt-6">
            {isBest && result.reason && (
              <>
                <h3 className="flex items-center gap-1.5 text-xs text-gold">
                  <Sparkles size={13} /> لماذا هذه اللوحة؟
                </h3>
                <p className="mt-2 font-poem text-lg leading-9 text-paper">{result.reason}</p>
              </>
            )}
            <div className={isBest && result.reason ? 'mt-4' : ''}>
              <ReadingChips reading={painting.reading} />
            </div>
            {others.length > 1 && (
              <div className="mt-5">
                <p className="mb-2 text-xs text-muted">لوحات أخرى قريبة من القصيدة، اختر منها</p>
                <div className="scrollbar-none -mx-4 flex snap-x snap-mandatory scroll-px-4 gap-2.5 overflow-x-auto overscroll-x-contain px-4 pb-1">
                  {others.map((p) => (
                    <button
                      key={p.id}
                      onClick={() => onSelect(p)}
                      className={`relative aspect-square w-[5.5rem] shrink-0 snap-start overflow-hidden rounded-xl border bg-ink-3 ${
                        p.id === painting.id ? 'border-gold ring-1 ring-gold/40' : 'border-line/60 opacity-70'
                      }`}
                      aria-label={`${p.title_ar || p.title} — ${p.artist_ar || p.artist}`}
                      aria-pressed={p.id === painting.id}
                    >
                      <img {...paintingImg(p, SIZES.strip)} alt="" loading="lazy" className="size-full object-cover" />
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}
        <div className="mt-10">{footer}</div>
      </main>

      <p className="sr-only" role="status" aria-live="polite">
        {player.loading ? 'يُجهَّز الإلقاء' : player.playing ? (player.kind === 'voice' ? 'يُسمع تسجيلك الآن' : 'تُلقى القصيدة الآن') : ''}
      </p>

      {/* under the thumb: hear it, gift it, and one named place for the rest */}
      <nav ref={dock} aria-label="الإجراءات" className="px-safe pb-safe fixed inset-x-0 bottom-0 z-40 border-t border-line/60 bg-ink/90 pt-2.5 backdrop-blur-xl">
        <div className="absolute inset-x-0 -top-px h-0.5" aria-hidden>
          <div className="h-full bg-gold transition-[width] duration-300" style={{ width: `${(player.kind === 'site' && (rec.state === 'playing' || rec.state === 'paused') ? Math.min(1, Math.max(0, rec.progress)) : 0) * 100}%` }} />
        </div>
        <AnimatePresence>
          {hint && ready && !player.playing && !panel && (
            <motion.div
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ delay: 1.2, duration: 0.3 }}
              className="absolute bottom-full right-[max(1rem,env(safe-area-inset-right))] mb-2 flex max-w-[calc(100vw-2rem)] items-center gap-1 rounded-full bg-gold ps-4 text-sm text-ink shadow-[0_10px_30px_-10px_rgb(0_0_0/0.8)]"
            >
              <span className="whitespace-nowrap">اسمعها، والأبيات تضيء مع الصوت</span>
              <button onClick={dismissHint} className="grid size-11 shrink-0 place-items-center rounded-full" aria-label="إخفاء التلميح">
                <X size={15} />
              </button>
              <span aria-hidden className="absolute -bottom-1 right-9 size-2.5 rotate-45 bg-gold" />
            </motion.div>
          )}
        </AnimatePresence>
        <div className="flex items-center gap-2">
          <button
            onClick={() => {
              dismissHint()
              player.toggle()
            }}
            disabled={player.loading}
            className={`flex h-12 shrink-0 items-center gap-2 whitespace-nowrap rounded-full border ps-3.5 pe-4 text-[0.95rem] transition active:scale-[.97] ${
              player.playing ? 'border-gold bg-gold/15 text-gold' : 'border-gold/60 text-gold'
            }`}
          >
            {player.loading ? <Loader2 size={18} className="animate-spin" /> : player.playing ? <Pause size={18} /> : <Play size={18} />}
            {player.loading ? 'لحظة…' : player.playing ? 'أوقف' : player.kind === 'voice' ? 'صوتك' : 'استمع'}
          </button>
          <button onClick={onGift} disabled={!ready} className="btn-gold h-12 min-w-0 flex-1 whitespace-nowrap !px-3 !py-0 text-base">
            <Gift size={18} className="shrink-0" /> أهدِها
          </button>
          <button
            onClick={() => setPanel('more')}
            className="flex h-12 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-sm text-paper-dim active:bg-ink-3"
            aria-haspopup="dialog"
          >
            <Ellipsis size={18} /> المزيد
          </button>
        </div>
      </nav>

      <Sheet open={panel === 'picker'} onClose={() => setPanel(null)} title="اختر قصيدة">
        {panel === 'picker' && picker(true)}
      </Sheet>

      <Sheet open={panel === 'record'} onClose={closeRecorder} title="سجّلها بصوتك">
        {panel === 'record' && (
          <Recorder
            poem={poem}
            voice={voice}
            selected={selected}
            onSelect={onSelectVerses}
            onGift={
              ready
                ? () => {
                    setPanel(null)
                    onGift()
                  }
                : undefined
            }
            onDiscard={() => {
              onMode('listen')
              setPanel(null)
            }}
          />
        )}
      </Sheet>

      <Sheet open={panel === 'archive'} onClose={() => setPanel(null)} title="بأصوات حقيقية">
        {panel === 'archive' && recordings.length > 0 && (
          <div className="pb-4">
            <OriginalBar key={poem.id} recordings={recordings} px="" bare />
          </div>
        )}
      </Sheet>

      <Sheet open={panel === 'more'} onClose={() => setPanel(null)} title="المزيد">
        {panel === 'more' && (
          <div className="divide-y divide-line/40 pb-3">
            <div className="py-3">
              <p className="flex items-center gap-2 text-sm text-paper">
                <Gauge size={17} className="text-gold" /> سرعة الإلقاء
              </p>
              <div role="radiogroup" aria-label="سرعة الإلقاء" className="mt-2 grid grid-cols-3 gap-1 rounded-full bg-ink p-1">
                {(
                  [
                    [0.8, 'متأنٍّ'],
                    [0.92, 'معتدل'],
                    [1.05, 'سريع'],
                  ] as const
                ).map(([s, label]) => (
                  <button
                    key={s}
                    role="radio"
                    aria-checked={rec.speed === s}
                    onClick={() => rec.setSpeed(s)}
                    className={`h-10 whitespace-nowrap rounded-full text-sm transition ${rec.speed === s ? 'bg-ink-3 text-paper' : 'text-muted'}`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <MoreRow icon={<Mic size={18} />} title={hasTake ? 'تسجيلك بصوتك' : 'سجّلها بصوتك'} hint="اقرأ الأبيات بصوتك، ثم أهدِها به" onClick={openRecorder} />
            {recordings.length > 0 && (
              <MoreRow icon={<Music size={18} />} title={`اسمعها ${byWhom(recordings[0])}`} hint="تسجيل حقيقي من يوتيوب" onClick={openArchive} />
            )}
            {painting && !withheld && (
              <MoreRow
                icon={<Maximize2 size={18} />}
                title="كبّر اللوحة"
                hint="تملأ الشاشة والأبيات فوقها، مع صوت مطر إن شئت"
                onClick={() => {
                  setPanel(null)
                  onImmersive()
                }}
              />
            )}
            {painting && !withheld && <MoreRow icon={<Landmark size={18} />} title="اللوحة في متحفها" hint={painting.source} href={painting.link} />}
            {poem.attribution && <MoreRow icon={<ExternalLink size={18} />} title="صفحة القصيدة الأصلية" hint={poem.attribution.text} href={poem.attribution.url} />}
            {wall && (
              <Link to={WALL} onClick={() => setPanel(null)} className="flex min-h-16 w-full items-center gap-3 py-2 text-start active:bg-ink-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-ink-3 text-gold">
                  <MailOpen size={18} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[0.95rem] text-paper">الإهداءات العامة</span>
                  <span className="block truncate text-xs text-muted">اقرأ ما أهداه الناس، وابحث عن اسمك</span>
                </span>
                <ChevronLeft size={16} className="shrink-0 text-muted" />
              </Link>
            )}
          </div>
        )}
      </Sheet>
    </div>
  )
}

const byWhom = (r: Recording) => ({ poet: `بصوت ${r.performer}`, sung: `بغناء ${r.performer}`, recited: `بإلقاء ${r.performer}` })[r.kind]

/** The painting on its nail: it drops in and settles with a small swing, and stays at the top of the
 *  screen while the poem moves under it. Touch it to enlarge it; the next painting is one tap beside its name. */
function Hanging({ painting, busy, onImmersive, onAnother }: { painting: Painting; busy: boolean; onImmersive: () => void; onAnother: () => void }) {
  const ratio = painting.width && painting.height ? painting.height / painting.width : 0.75
  return (
    <div>
      <div className="relative flex justify-center px-3 pt-4">
        <span aria-hidden className="absolute top-1 left-1/2 size-1.5 -translate-x-1/2 rounded-full bg-gold" />
        <AnimatePresence mode="popLayout">
          <motion.button
            key={painting.id}
            onClick={onImmersive}
            initial={{ opacity: 0, y: -18, rotate: -2.2 }}
            animate={{ opacity: 1, y: 0, rotate: 0 }}
            exit={{ opacity: 0, transition: { duration: 0.15 } }}
            transition={{ rotate: { type: 'spring', stiffness: 90, damping: 5, mass: 0.9 }, y: { duration: 0.45, ease: [0.3, 0.6, 0.35, 1] }, opacity: { duration: 0.3 } }}
            style={{
              height: `min(34svh, calc((100vw - 1.5rem) * ${ratio.toFixed(4)}))`,
              aspectRatio: `${(1 / ratio).toFixed(4)}`,
              transformOrigin: '50% -12px',
              ...(painting.lqip ? { backgroundImage: `url(${painting.lqip})`, backgroundSize: 'cover' } : {}),
            }}
            className="relative block max-w-full bg-ink-3 shadow-[0_18px_40px_-18px_rgb(0_0_0/0.9)] ring-1 ring-gold/35 will-change-transform"
            aria-label="كبّر اللوحة واستمع للإلقاء فوقها"
          >
            {/* the thread from the nail to the frame */}
            <svg aria-hidden viewBox="0 0 100 12" preserveAspectRatio="none" className="absolute inset-x-0 -top-3 h-3 w-full text-gold/60">
              <path d="M28 12 L50 0 L72 12" fill="none" stroke="currentColor" strokeWidth="1" vectorEffect="non-scaling-stroke" />
            </svg>
            <img
              {...paintingImg(painting, SIZES.stage)}
              fetchPriority="high"
              alt={painting.title_ar || painting.title}
              width={painting.width}
              height={painting.height}
              className="absolute inset-0 size-full object-cover"
            />
            <span className="absolute bottom-2 left-2 flex items-center gap-1.5 whitespace-nowrap rounded-full bg-ink/70 px-2.5 py-1 text-xs text-paper backdrop-blur">
              <Maximize2 size={12} /> كبّر
            </span>
          </motion.button>
        </AnimatePresence>
      </div>
      <div className="px-safe flex h-14 items-center gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate font-poem text-[1.05rem] leading-6 text-paper">{painting.title_ar || <bdi dir="ltr">{painting.title}</bdi>}</p>
          <p className="truncate text-xs leading-5 text-muted">
            {painting.artist_ar || painting.artist}
            {painting.date ? ` · ${painting.date}` : ''}
          </p>
        </div>
        <button
          onClick={onAnother}
          disabled={busy}
          className="-me-1 flex h-11 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3 text-sm text-paper-dim active:bg-ink-3 disabled:opacity-60"
        >
          <RefreshCw size={15} className={busy ? 'animate-spin text-gold' : 'text-gold'} /> لوحة أخرى
        </button>
      </div>
    </div>
  )
}

/** Record your own voice, said plainly before the browser asks for the microphone: what will happen,
 *  one button to start, then one verse at a time. */
function Recorder({
  poem,
  voice,
  selected,
  onSelect,
  onGift,
  onDiscard,
}: {
  poem: Poem
  voice: Voice
  selected: Set<number>
  onSelect: (s: Set<number>) => void
  onGift?: () => void
  onDiscard: () => void
}) {
  const [choosing, setChoosing] = useState(false)
  const count = selected.size
  const total = poem.verses.length
  const ids = [...selected].sort((a, b) => a - b)
  const t = `${Math.floor(voice.elapsed / 60)}:${String(Math.floor(voice.elapsed % 60)).padStart(2, '0')}`

  if (voice.state === 'recording') {
    const at = voice.position ?? 0
    const verse = poem.verses[ids[at]] ?? []
    const after = poem.verses[ids[at + 1]]
    const last = at + 1 >= ids.length
    return (
      <div className="pb-3 text-center">
        <p className="flex items-center justify-center gap-2 text-sm text-paper-dim" role="status">
          <span className="inline-block size-2.5 animate-pulse rounded-full bg-rose" />
          <span className="tabular-nums text-paper">يسجّل الآن {t}</span>
          <span className="text-muted">
            · البيت {ar(at + 1)} من {ar(ids.length)}
          </span>
        </p>
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={at} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.2 }} className="grid min-h-36 place-items-center py-4">
            <div>
              {verse.map((h, i) => (
                <p key={i} className="verse-active font-poem text-2xl leading-[2]">
                  {h}
                </p>
              ))}
            </div>
          </motion.div>
        </AnimatePresence>
        <p className="mb-4 min-h-6 truncate font-poem text-base text-muted">{after ? `بعده: ${after[0]}` : 'هذا آخر بيت'}</p>
        <button
          onClick={() => {
            buzz(8)
            voice.next()
          }}
          className="btn-gold h-14 w-full !py-0 text-lg"
        >
          {last ? <Check size={20} /> : <SkipForward size={20} className="-scale-x-100" />} {last ? 'انتهيت' : 'البيت التالي'}
        </button>
        {!last && (
          <button onClick={voice.stop} className="mx-auto mt-2 flex h-11 items-center gap-2 whitespace-nowrap px-4 text-sm text-rose">
            <Square size={13} fill="currentColor" /> أنهِ التسجيل هنا
          </button>
        )}
      </div>
    )
  }

  if (voice.state === 'recorded' || voice.state === 'playing')
    return (
      <div className="pb-3">
        <p className="flex items-center gap-2 text-paper">
          <span className="grid size-7 place-items-center rounded-full bg-gold text-ink">
            <Check size={15} />
          </span>
          تسجيلك جاهز. زر «صوتك» في الأسفل يعيده.
        </p>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <button onClick={voice.play} className="flex h-12 items-center justify-center gap-2 whitespace-nowrap rounded-full border border-gold/60 text-gold">
            {voice.state === 'playing' ? <Pause size={17} /> : <Play size={17} />} {voice.state === 'playing' ? 'أوقف' : 'استمع له'}
          </button>
          {onGift && (
            <button onClick={onGift} className="btn-gold h-12 !px-3 !py-0">
              <Gift size={17} /> أهدِها بصوتك
            </button>
          )}
        </div>
        <div className="mt-2 flex items-center justify-between text-sm text-paper-dim">
          <button onClick={voice.reset} className="flex h-11 items-center gap-1.5 whitespace-nowrap px-1">
            <RotateCcw size={14} /> أعد التسجيل
          </button>
          {voice.url && (
            <a href={voice.url} download={`القصيدة-بصوتي.${voice.take?.blob.type.includes('mp4') ? 'm4a' : 'webm'}`} className="flex h-11 items-center gap-1.5 whitespace-nowrap px-1">
              <Download size={14} /> احفظه في جهازك
            </a>
          )}
          <button onClick={onDiscard} className="flex h-11 items-center gap-1.5 whitespace-nowrap px-1 text-rose">
            <Trash2 size={14} /> احذفه
          </button>
        </div>
      </div>
    )

  return (
    <div className="pb-3">
      <ol className="space-y-2 text-[0.95rem] leading-7 text-paper-dim">
        <li className="flex gap-3">
          <Step n={1} /> يطلب المتصفح إذن الميكروفون، فاسمح له.
        </li>
        <li className="flex gap-3">
          <Step n={2} /> اقرأ البيت المضيء، ثم اضغط «البيت التالي».
        </li>
        <li className="flex gap-3">
          <Step n={3} /> استمع لتسجيلك، وأهدِ القصيدة به إن أعجبك.
        </li>
      </ol>
      <p className="mt-3 text-xs leading-6 text-muted">تسجيلك يبقى في جهازك، ولا يُرسل إلى أي مكان إلا إذا أهديته.</p>

      {voice.error && (
        <p role="alert" className="mt-3 rounded-xl bg-rose/10 px-3 py-2.5 text-sm leading-6 text-rose">
          لم نصل إلى الميكروفون. اسمح به لهذا الموقع من إعدادات المتصفح، ثم اضغط «ابدأ التسجيل» مرة أخرى.
        </p>
      )}

      <button
        onClick={() => {
          buzz(8)
          void voice.start()
        }}
        disabled={!count}
        className="mt-4 inline-flex h-14 w-full items-center justify-center gap-2 whitespace-nowrap rounded-full bg-rose text-lg font-medium text-ink transition active:scale-[.98] disabled:opacity-50"
      >
        <Mic size={20} /> ابدأ التسجيل
      </button>

      <button onClick={() => setChoosing(!choosing)} aria-expanded={choosing} className="mx-auto mt-1 flex h-11 items-center gap-1.5 whitespace-nowrap px-3 text-sm text-paper-dim">
        {count === total ? `كل الأبيات (${ar(total)})` : `${ar(count)} من ${ar(total)} بيتاً`} · <span className="text-gold">{choosing ? 'تم' : 'اختر أبياتاً بعينها'}</span>
      </button>
      {choosing && (
        <ul className="scrollbar-thin max-h-[38svh] overflow-y-auto overscroll-contain">
          {poem.verses.map((v, i) => {
            const on = selected.has(i)
            return (
              <li key={i}>
                <button
                  role="checkbox"
                  aria-checked={on}
                  onClick={() => {
                    const next = new Set(selected)
                    if (on) next.delete(i)
                    else next.add(i)
                    onSelect(next)
                  }}
                  className="flex min-h-11 w-full items-center gap-3 py-1 text-start"
                >
                  <span className={`grid size-5 shrink-0 place-items-center rounded border ${on ? 'border-gold bg-gold text-ink' : 'border-line'}`}>{on && <Check size={13} />}</span>
                  <span className={`min-w-0 truncate font-poem text-lg ${on ? 'text-paper' : 'text-muted'}`}>{v.join(' … ')}</span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

const Step = ({ n }: { n: number }) => (
  <span aria-hidden className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-ink-3 text-xs text-gold">
    {ar(n)}
  </span>
)

function MoreRow({ icon, title, hint, onClick, href }: { icon: ReactNode; title: string; hint?: string; onClick?: () => void; href?: string }) {
  const inner = (
    <>
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-ink-3 text-gold">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-[0.95rem] text-paper">{title}</span>
        {hint && <span className="block truncate text-xs text-muted">{hint}</span>}
      </span>
      {href ? <ExternalLink size={14} className="shrink-0 text-muted" /> : <ChevronLeft size={16} className="shrink-0 text-muted" />}
    </>
  )
  const cls = 'flex min-h-16 w-full items-center gap-3 py-2 text-start active:bg-ink-3'
  return href ? (
    <a href={href} target="_blank" rel="noreferrer" className={cls}>
      {inner}
    </a>
  ) : (
    <button onClick={onClick} className={cls}>
      {inner}
    </button>
  )
}

/** Keeps the verse being heard in the clear space between the painting and the bottom bar, unless
 *  the reader has just moved the page themselves. Returns the ref for the lit verse. */
function useFollow(active: number | null, stage: React.RefObject<HTMLDivElement | null>, dock: React.RefObject<HTMLElement | null>) {
  const el = useRef<HTMLDivElement | null>(null)
  const touched = useRef(0)
  useEffect(() => {
    const mark = () => (touched.current = performance.now())
    window.addEventListener('touchmove', mark, { passive: true })
    window.addEventListener('wheel', mark, { passive: true })
    return () => {
      window.removeEventListener('touchmove', mark)
      window.removeEventListener('wheel', mark)
    }
  }, [])
  useEffect(() => {
    if (active === null || !el.current || performance.now() - touched.current < 3500) return
    const top = stage.current?.getBoundingClientRect().bottom ?? 0
    const bottom = dock.current?.getBoundingClientRect().top ?? window.innerHeight
    const r = el.current.getBoundingClientRect()
    const delta = r.top + r.height / 2 - (top + bottom) / 2
    if (Math.abs(delta) > 28) window.scrollBy({ top: delta, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }, [active, stage, dock])
  return (node: HTMLDivElement | null) => {
    el.current = node
  }
}

/** A hint shown until it is dismissed once, remembered in this browser. */
function useOnce(key: string): [boolean, () => void] {
  const [show, setShow] = useState(() => {
    try {
      return !localStorage.getItem(key)
    } catch {
      return false
    }
  })
  const dismiss = useCallback(() => {
    setShow(false)
    try {
      localStorage.setItem(key, '1')
    } catch {
      /* private mode: the hint shows again next time */
    }
  }, [key])
  return [show, dismiss]
}
