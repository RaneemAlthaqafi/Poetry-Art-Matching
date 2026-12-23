import { ChevronDown, ExternalLink, Gift, Maximize2, RefreshCw, Sparkles } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useState, type ReactNode } from 'react'
import { paintingImg, SIZES, type MatchResult, type Painting, type Reading } from '../api'

export function MatchView({
  result,
  painting,
  onSelect,
  onAnother,
  onImmersive,
  onGift,
  busy,
  mobile = false,
  afterHero,
}: {
  result: MatchResult
  painting: Painting
  onSelect: (p: Painting) => void
  onAnother: () => void
  onImmersive: () => void
  onGift: () => void
  busy: boolean
  /** phone layout: the painting edge to edge, actions live in the app's bottom bar */
  mobile?: boolean
  /** shown right under the painting (on the phone: the verse being heard) */
  afterHero?: ReactNode
}) {
  const all = [result.painting, ...result.alternatives]
  const isBest = painting.id === result.painting.id

  const details = (
    <div className={`space-y-3 ${mobile ? 'pt-4' : 'px-6 py-5'}`}>
      <div className="min-w-0">
        {painting.title_ar && <h3 className="font-poem text-2xl leading-snug text-paper">{painting.title_ar}</h3>}
        <p dir="ltr" className={`line-clamp-2 text-right ${painting.title_ar ? 'text-sm text-paper-dim' : 'text-xl font-medium text-paper'}`}>
          {painting.title}
        </p>
        <p className="text-sm text-paper-dim">
          {painting.artist_ar || painting.artist}
          {painting.date ? ` · ${painting.date}` : ''}
          {painting.style ? ` · ${painting.style}` : ''}
        </p>
        {mobile && (
          <a
            href={painting.link}
            target="_blank"
            rel="noreferrer"
            className="mt-1 flex min-h-11 max-w-full items-center gap-1.5 text-xs text-muted active:text-gold"
          >
            <ExternalLink size={12} className="shrink-0" />
            <span className="truncate">{painting.source}</span>
          </a>
        )}
      </div>

      {isBest && result.reason && (
        <blockquote className="relative rounded-xl border-s-2 border-gold bg-gold/5 py-3 ps-4 pe-8 font-poem text-lg leading-9 text-paper">
          <Sparkles size={14} className="absolute top-3 left-3 text-gold/70" />
          {result.reason}
        </blockquote>
      )}

      <ReadingChips reading={painting.reading} />
    </div>
  )

  const strip = all.length > 1 && (
    <div className={mobile ? 'pt-2' : ''}>
      <p className="mb-2 text-xs text-muted">لوحات قريبة من روح القصيدة</p>
      <div
        className={
          mobile
            ? 'scrollbar-none -mx-4 flex snap-x snap-mandatory scroll-px-4 gap-2.5 overflow-x-auto overscroll-x-contain px-4 pb-1'
            : 'grid grid-cols-5 gap-2'
        }
      >
        {all.map((p) => (
          <button
            key={p.id}
            onClick={() => onSelect(p)}
            className={`group relative aspect-square overflow-hidden rounded-xl border bg-ink-3 transition ${
              mobile ? 'w-[5.5rem] shrink-0 snap-start' : ''
            } ${p.id === painting.id ? 'border-gold ring-1 ring-gold/40' : 'border-line/60 opacity-70 hover:opacity-100'}`}
            title={`${p.title_ar || p.title} — ${p.artist_ar || p.artist}`}
            aria-label={`${p.title_ar || p.title} — ${p.artist_ar || p.artist}`}
            aria-pressed={p.id === painting.id}
          >
            <img
              {...paintingImg(p, SIZES.strip)}
              alt=""
              loading="lazy"
              className="size-full object-cover transition duration-500 group-hover:scale-105"
            />
          </button>
        ))}
      </div>
    </div>
  )

  if (mobile)
    return (
      <div>
        <div className="-mx-4">
          <Hero painting={painting} onImmersive={onImmersive} maxHeight="58svh" />
        </div>
        {afterHero}
        {details}
        <div className="mt-4">{strip}</div>
      </div>
    )

  return (
    <div className="space-y-4">
      {/* each newly matched painting is hung afresh; choosing among the close ones only cross-fades */}
      <div key={result.painting.id} className="panel hang-in overflow-hidden">
        <Hero painting={painting} onImmersive={onImmersive} maxHeight="62vh" steady />

        {/* one action row under the painting, as under a post: the next step first */}
        <div className="flex items-center gap-2 border-b border-line/60 px-6 py-3">
          <button onClick={onGift} className="btn-gold shrink-0 whitespace-nowrap !px-6 !py-2.5 text-sm">
            <Gift size={16} /> أهدِها
          </button>
          <button onClick={onAnother} disabled={busy} className="btn-ghost shrink-0 whitespace-nowrap !px-3.5 !py-2 text-sm">
            <RefreshCw size={14} className={busy ? 'animate-spin' : ''} /> لوحة أخرى
          </button>
          <a
            href={painting.link}
            target="_blank"
            rel="noreferrer"
            className="ms-auto flex min-w-0 items-center gap-1 text-xs text-muted hover:text-gold"
            title={painting.source}
          >
            <span className="truncate">{painting.source}</span> <ExternalLink size={12} className="shrink-0" />
          </a>
        </div>

        {details}
      </div>

      {strip}
    </div>
  )
}

/** The painting, in a box sized from its own proportions before the image arrives, so nothing jumps
 *  when it loads; a new painting cross-fades over the old one. */
function Hero({ painting, onImmersive, maxHeight, steady = false }: { painting: Painting; onImmersive: () => void; maxHeight: string; /** desktop: the stage never gets shorter than a landscape, and glides to a new painting's height */ steady?: boolean }) {
  const ratio = painting.width && painting.height ? painting.height / painting.width : null
  return (
    <div className="@container">
      {/* the painting opens full screen, like any photo: one gesture, no extra button */}
      <button
        onClick={onImmersive}
        className={`group relative block w-full cursor-zoom-in overflow-hidden bg-black/40${steady ? ' transition-[height] duration-500 ease-out' : ''}`}
        style={ratio ? { height: steady ? `clamp(38vh, calc(100cqw * ${ratio.toFixed(4)}), ${maxHeight})` : `min(${maxHeight}, calc(100cqw * ${ratio.toFixed(4)}))` } : undefined}
        aria-label="اعرض اللوحة بملء الشاشة مع الإلقاء"
      >
        <AnimatePresence initial={false}>
          <motion.img
            key={painting.id}
            {...paintingImg(painting, SIZES.stage)}
            fetchPriority="high"
            alt={painting.title}
            width={painting.width}
            height={painting.height}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.25, ease: 'easeOut' }}
            className={ratio ? 'absolute inset-0 size-full object-contain' : 'mx-auto w-auto object-contain'}
            style={{
              ...(ratio ? {} : { maxHeight }),
              ...(painting.lqip
                ? { backgroundImage: `url(${painting.lqip})`, backgroundSize: 'contain', backgroundPosition: 'center', backgroundRepeat: 'no-repeat' }
                : {}),
            }}
          />
        </AnimatePresence>
        <span className="absolute bottom-3 left-3 flex items-center gap-1.5 whitespace-nowrap rounded-full bg-ink/70 px-3 py-1.5 text-xs text-paper backdrop-blur transition group-hover:bg-ink">
          <Maximize2 size={13} /> ملء الشاشة
        </span>
      </button>
    </div>
  )
}

function ReadingChips({ reading }: { reading: Reading | null | undefined }) {
  const [open, setOpen] = useState(false)
  if (!reading) return null
  const groups: [string, string[] | undefined][] = [
    ['الجو', reading.mood],
    ['المشاعر', reading.emotions],
    ['الأغراض', reading.themes],
    ['الرموز', reading.symbols],
    ['الألوان', reading.colors],
  ]
  const shown = groups.filter(([, v]) => v?.length)
  if (!shown.length && !reading.scene_ar) return null
  return (
    <div className="space-y-1.5">
      {reading.scene_ar && <p className="text-sm leading-7 text-paper-dim">{reading.scene_ar}</p>}
      {shown.length > 0 && (
        <button
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className="flex min-h-11 items-center gap-1 text-xs text-muted transition hover:text-gold lg:min-h-0"
        >
          <ChevronDown size={13} className={`transition ${open ? 'rotate-180' : ''}`} /> {open ? 'إخفاء التفاصيل' : 'تفاصيل اللوحة: الجو والمشاعر والرموز'}
        </button>
      )}
      {open && (
        <div className="flex flex-wrap gap-x-4 gap-y-1.5">
          {shown.map(([label, vals]) => (
            <div key={label} className="flex flex-wrap items-center gap-1">
              <span className="text-xs text-muted">{label}:</span>
              {vals!.slice(0, 4).map((v) => (
                <span key={v} className="chip !text-[11px]">
                  {v}
                </span>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
