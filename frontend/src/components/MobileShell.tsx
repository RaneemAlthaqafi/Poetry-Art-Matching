import { BookOpen, ChevronLeft, Gift, Image, Loader2, MailOpen, Pause, Play, RefreshCw, ScrollText } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { MatchResult, Painting, Poem } from '../api'
import type { Player } from '../player'
import { Link, WALL } from '../router'
import { TAGLINE, Wordmark } from './Logo'
import { MatchView } from './MatchView'
import { Sheet } from './Sheet'

type Tab = 'painting' | 'poem'

/** The phone: one screen per poem. The painting is the hero, the verse being heard sits under it,
 *  the whole poem is one tap away (not a scroll away), and the next steps stay under the thumb. */
export function MobileShell({
  poem,
  result,
  painting,
  withheld,
  matching,
  error,
  player,
  progress,
  canPlay = true,
  picker,
  poemView,
  loading,
  footer,
  wall = true,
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
  /** 0..1 of the recitation heard so far, drawn as a ring around the play button */
  progress: number
  /** false while the archive recording is chosen: it plays in its own embed, not from the bar */
  canPlay?: boolean
  /** the poem picker: on the first screen, and later inside the sheet (bare, without its own panel) */
  picker: (inSheet: boolean) => ReactNode
  poemView: ReactNode
  loading: ReactNode
  footer: ReactNode
  /** the public dedications are open: one quiet way to them in the header */
  wall?: boolean
  onSelect: (p: Painting) => void
  onAnother: () => void
  onImmersive: () => void
  onGift: () => void
}) {
  const [tab, setTab] = useState<Tab>('painting')
  const [sheet, setSheet] = useState(false)
  const closeSheet = () => setSheet(false)

  // a new poem opens on its painting, at the top
  const [shownPoem, setShownPoem] = useState(poem)
  if (poem !== shownPoem) {
    setShownPoem(poem)
    setTab('painting')
    setSheet(false)
  }

  // each view keeps its own place, as tabs do in an app
  const scrolls = useRef<Record<Tab, number>>({ painting: 0, poem: 0 })
  const switchTo = (t: Tab) => {
    if (t === tab) return window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
    scrolls.current[tab] = window.scrollY
    setTab(t)
  }
  useLayoutEffect(() => {
    window.scrollTo(0, scrolls.current[tab])
  }, [tab])
  useLayoutEffect(() => {
    scrolls.current = { painting: 0, poem: 0 }
    window.scrollTo(0, 0)
  }, [poem])

  if (!poem)
    return (
      <div className="px-safe pt-safe min-h-dvh pb-safe">
        <header className="pt-6 pb-4">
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
        <p className="mb-4 font-poem text-xl leading-9 text-paper">اختر قصيدة، ونجد لها لوحتها.</p>
        {picker(false)}
        <div className="mt-10">{footer}</div>
      </div>
    )

  const busy = matching
  const ready = !!(painting || withheld)

  return (
    <div className="min-h-dvh">
      <header className="pt-safe sticky top-0 z-30 border-b border-line/50 bg-ink/85 backdrop-blur-xl">
        <div className="px-safe flex h-14 items-center justify-between gap-3">
          <button onClick={() => switchTo('painting')} className="flex h-11 min-w-0 items-center gap-2" aria-label="مُعلَّقة">
            <Wordmark height={34} className="text-gold" />
          </button>
          <div className="flex shrink-0 items-center gap-1">
            {wall && (
              <Link to={WALL} className="grid size-11 place-items-center rounded-full text-paper-dim active:bg-ink-3" aria-label="الإهداءات العامة" title="الإهداءات">
                <MailOpen size={19} />
              </Link>
            )}
            <button
              onClick={() => setSheet(true)}
              className="flex h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-full border border-line bg-ink-2/80 px-4 text-sm text-paper active:border-gold/60"
            >
              <BookOpen size={16} className="text-gold" /> اختر قصيدة
            </button>
          </div>
        </div>
        <div className="px-safe pb-2.5">
          <div role="tablist" aria-label="العرض" className="grid grid-cols-2 gap-1 rounded-full bg-ink p-1">
            {(
              [
                ['painting', 'اللوحة', Image],
                ['poem', 'القصيدة', ScrollText],
              ] as const
            ).map(([t, label, Icon]) => (
              <button
                key={t}
                role="tab"
                aria-selected={tab === t}
                aria-controls={`view-${t}`}
                onClick={() => switchTo(t)}
                className={`relative flex h-10 items-center justify-center gap-1.5 whitespace-nowrap rounded-full text-sm transition-colors ${
                  tab === t ? 'text-paper' : 'text-muted'
                }`}
              >
                {tab === t && (
                  <motion.span layoutId="seg" className="absolute inset-0 rounded-full bg-ink-3" transition={{ duration: 0.2, ease: 'easeOut' }} />
                )}
                <Icon size={15} className={`relative ${tab === t ? 'text-gold' : ''}`} />
                <span className="relative">{label}</span>
              </button>
            ))}
          </div>
        </div>
      </header>

      {/* both views stay mounted, so a recording playing in one keeps playing while you look at the other */}
      <main className="px-safe" style={{ paddingBottom: 'calc(6.5rem + env(safe-area-inset-bottom))' }}>
        <section id="view-painting" role="tabpanel" hidden={tab !== 'painting'}>
          {withheld ? (
            <div className="grid min-h-[50svh] place-items-center py-10 text-center">
              <div>
                <p className="font-poem text-3xl leading-relaxed text-gold">صلى الله عليه وسلم</p>
                <p className="mt-5 font-poem text-xl leading-9 text-paper">{withheld}</p>
              </div>
            </div>
          ) : matching && !result ? (
            <div className="-mx-4 grid h-[58svh] place-items-center bg-ink-2/60">{loading}</div>
          ) : result && painting ? (
            <MatchView
              mobile
              result={result}
              painting={painting}
              onSelect={onSelect}
              onAnother={onAnother}
              onImmersive={onImmersive}
              onGift={onGift}
              busy={busy}
              afterHero={<VerseCard poem={poem} player={player} onOpen={() => switchTo('poem')} />}
            />
          ) : null}
          {error && <p className="mt-4 text-sm text-rose">{error}</p>}
          <div className="mt-10">{footer}</div>
        </section>
        <section id="view-poem" role="tabpanel" hidden={tab !== 'poem'} className="pt-2">
          {poemView}
        </section>
      </main>

      {/* the next steps, under the thumb: the gift first, then another painting, then the voice */}
      <nav aria-label="الإجراءات" className="px-safe pb-safe fixed inset-x-0 bottom-0 z-40 border-t border-line/60 bg-ink/85 pt-3 backdrop-blur-xl">
        <div className="flex items-center gap-2">
          <button onClick={onGift} disabled={!ready} className="btn-gold h-12 min-w-0 flex-1 whitespace-nowrap !px-4 !py-0 text-base">
            <Gift size={18} className="shrink-0" /> أهدِها
          </button>
          {!withheld && (
            <button
              onClick={onAnother}
              disabled={busy || !result}
              className="btn-ghost h-12 shrink-0 whitespace-nowrap !px-3.5 !py-0 text-sm"
              aria-label="لوحة أخرى"
            >
              <RefreshCw size={16} className={busy && result ? 'animate-spin' : ''} />
              <span className="max-[359px]:sr-only">لوحة أخرى</span>
            </button>
          )}
          {canPlay && <PlayButton player={player} progress={progress} />}
        </div>
      </nav>

      <Sheet open={sheet} onClose={closeSheet} title="اختر قصيدة">
        {sheet && picker(true)}
      </Sheet>
    </div>
  )
}

/** The verse being recited, right under the painting: the two meet on one screen. */
function VerseCard({ poem, player, onOpen }: { poem: Poem; player: Player; onOpen: () => void }) {
  const vi = player.active?.verse ?? player.firstVerse
  const verse = poem.verses[vi] ?? poem.verses[0]
  if (!verse) return null
  return (
    <button onClick={onOpen} className="mt-4 block w-full rounded-2xl border border-line/60 bg-ink-2/70 px-4 pt-3 pb-2 text-center active:bg-ink-3">
      <span className="flex items-center justify-between gap-2 text-xs text-muted">
        <span className="min-w-0 truncate">
          <span className="text-gold">{poem.title}</span>
          {poem.poet && <span> · {poem.poet}</span>}
        </span>
        <span className="flex shrink-0 items-center gap-0.5 whitespace-nowrap text-paper-dim">
          القصيدة كاملة <ChevronLeft size={14} />
        </span>
      </span>
      <span className="relative block min-h-[5.5rem] py-1">
        <AnimatePresence mode="wait" initial={false}>
          <motion.span
            key={vi}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.2 }}
            className="block font-poem text-xl leading-[2.1] text-paper"
          >
            {verse.map((h, pi) => (
              <span
                key={pi}
                className={`block transition-colors duration-300 ${
                  player.active && player.active.verse === vi && (player.active.part === pi || player.active.part === -1) ? 'text-gold' : ''
                }`}
              >
                {h}
              </span>
            ))}
          </motion.span>
        </AnimatePresence>
      </span>
    </button>
  )
}

function PlayButton({ player, progress }: { player: Player; progress: number }) {
  const r = 22
  const c = 2 * Math.PI * r
  return (
    <button
      onClick={player.toggle}
      disabled={player.loading}
      className="relative grid size-12 shrink-0 place-items-center rounded-full bg-ink-3 text-gold transition active:scale-95"
      aria-label={player.playing ? 'إيقاف مؤقت' : player.kind === 'voice' ? 'استمع لتسجيلك' : 'استمع للإلقاء'}
    >
      <svg viewBox="0 0 48 48" className="absolute inset-0 size-full -rotate-90" aria-hidden="true">
        <circle cx="24" cy="24" r={r} fill="none" stroke="var(--color-line)" strokeWidth="2" />
        <circle
          cx="24"
          cy="24"
          r={r}
          fill="none"
          stroke="var(--color-gold)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - Math.min(1, Math.max(0, progress)))}
          className="transition-[stroke-dashoffset] duration-300"
        />
      </svg>
      {player.loading ? <Loader2 size={20} className="animate-spin" /> : player.playing ? <Pause size={20} /> : <Play size={20} className="translate-x-px" />}
    </button>
  )
}
