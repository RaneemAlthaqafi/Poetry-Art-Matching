import { ChevronDown, ExternalLink, Gift, Maximize2, RefreshCw, Sparkles } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import type { MatchResult, Painting, Reading } from '../api'

export function MatchView({
  result,
  painting,
  onSelect,
  onAnother,
  onImmersive,
  onGift,
  busy,
}: {
  result: MatchResult
  painting: Painting
  onSelect: (p: Painting) => void
  onAnother: () => void
  onImmersive: () => void
  onGift: () => void
  busy: boolean
}) {
  const all = [result.painting, ...result.alternatives]
  const isBest = painting.id === result.painting.id
  return (
    <div className="space-y-4">
      <div className="panel overflow-hidden">
        <div className="relative bg-black/40">
          <AnimatePresence mode="wait">
            <motion.img
              key={painting.id}
              src={painting.image}
              alt={painting.title}
              initial={{ opacity: 0, scale: 1.02 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.6, ease: 'easeOut' }}
              className="mx-auto max-h-[62vh] w-auto object-contain"
              style={painting.lqip ? { backgroundImage: `url(${painting.lqip})`, backgroundSize: 'cover' } : undefined}
            />
          </AnimatePresence>
          <button
            onClick={onImmersive}
            className="absolute top-3 left-3 grid size-9 place-items-center rounded-full bg-ink/70 text-paper backdrop-blur transition hover:bg-ink"
            aria-label="عرض غامر"
            title="عرض غامر مع الإلقاء"
          >
            <Maximize2 size={16} />
          </button>
        </div>
        <div className="space-y-3 px-6 py-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              {painting.title_ar && <h3 className="font-poem text-2xl text-paper">{painting.title_ar}</h3>}
              <p dir="ltr" className={`text-right ${painting.title_ar ? 'text-sm text-paper-dim' : 'text-xl font-medium text-paper'}`}>
                {painting.title}
              </p>
              <p className="text-sm text-paper-dim">
                {painting.artist_ar || painting.artist}
                {painting.date ? ` · ${painting.date}` : ''}
                {painting.style ? ` · ${painting.style}` : ''}
              </p>
            </div>
            <a href={painting.link} target="_blank" rel="noreferrer" className="btn-ghost !py-1 text-xs">
              {painting.source} <ExternalLink size={12} />
            </a>
          </div>

          {isBest && result.reason && (
            <blockquote className="relative rounded-xl border-s-2 border-gold bg-gold/5 py-3 ps-4 pe-3 font-poem text-lg leading-9 text-paper">
              <Sparkles size={14} className="absolute top-3 left-3 text-gold/70" />
              {result.reason}
            </blockquote>
          )}

          <ReadingChips reading={painting.reading} />

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap gap-2">
              <button onClick={onImmersive} className="btn-ghost !py-1.5 text-xs">
                <Maximize2 size={13} /> عرض غامر مع الإلقاء
              </button>
              <button onClick={onGift} className="btn-ghost !py-1.5 text-xs">
                <Gift size={13} /> أهدِها
              </button>
            </div>
            <button onClick={onAnother} disabled={busy} className="btn-ghost !py-1.5 text-xs">
              <RefreshCw size={13} className={busy ? 'animate-spin' : ''} /> ابحث عن لوحة أخرى
            </button>
          </div>
        </div>
      </div>

      {all.length > 1 && (
        <div>
        <p className="mb-2 text-xs text-muted">لوحات قريبة من روح القصيدة</p>
        <div className="grid grid-cols-5 gap-2">
          {all.map((p) => (
            <button
              key={p.id}
              onClick={() => onSelect(p)}
              className={`group relative aspect-square overflow-hidden rounded-xl border transition ${
                p.id === painting.id ? 'border-gold' : 'border-line/60 opacity-70 hover:opacity-100'
              }`}
              title={`${p.title_ar || p.title} — ${p.artist_ar || p.artist}`}
              aria-label={`${p.title_ar || p.title} — ${p.artist_ar || p.artist}`}
              aria-pressed={p.id === painting.id}
            >
              <img
                src={p.thumb || p.image}
                alt={p.title}
                loading="lazy"
                className="size-full object-cover transition duration-500 group-hover:scale-105"
              />
            </button>
          ))}
        </div>
        </div>
      )}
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
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex items-center gap-1 text-xs text-muted transition hover:text-gold">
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
