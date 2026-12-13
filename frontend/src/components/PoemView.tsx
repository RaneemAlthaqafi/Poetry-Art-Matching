import { ExternalLink, Gauge, Loader2, Pause, Play, Volume2 } from 'lucide-react'
import type { Poem } from '../api'
import type { useRecitation } from '../useRecitation'

type Rec = ReturnType<typeof useRecitation>

export function PoemView({ poem, rec, compact = false }: { poem: Poem; rec: Rec; compact?: boolean }) {
  const twoCol = poem.layout === 'hemistichs'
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

      <RecitationBar rec={rec} />

      <div className={`scrollbar-thin overflow-y-auto px-6 py-5 ${compact ? 'max-h-[42vh]' : 'max-h-[58vh]'}`}>
        {poem.verses.map((v, vi) =>
          twoCol && v.length === 2 ? (
            <div key={vi} className="grid grid-cols-2 gap-x-8 text-center max-sm:grid-cols-1 max-sm:gap-y-0">
              {v.map((h, pi) => (
                <p key={pi} className={`verse ${isActive(rec, vi, pi) ? 'verse-active' : ''}`}>
                  {h}
                </p>
              ))}
            </div>
          ) : (
            <p key={vi} className={`verse text-center ${isActive(rec, vi, 0) ? 'verse-active' : ''}`}>
              {v.join(' ')}
            </p>
          ),
        )}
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

function isActive(rec: Rec, verse: number, part: number) {
  return rec.active?.verse === verse && rec.active.part === part
}

export function RecitationBar({ rec }: { rec: Rec }) {
  const playing = rec.state === 'playing'
  return (
    <div className="flex items-center gap-3 border-b border-line/60 bg-ink/40 px-6 py-3">
      <button
        onClick={rec.toggle}
        disabled={rec.state === 'loading'}
        className="grid size-10 shrink-0 place-items-center rounded-full bg-gold text-ink transition hover:bg-[#e2c385] disabled:opacity-60"
        aria-label={playing ? 'إيقاف مؤقت' : 'استمع للإلقاء'}
      >
        {rec.state === 'loading' ? (
          <Loader2 size={18} className="animate-spin" />
        ) : playing ? (
          <Pause size={18} />
        ) : (
          <Play size={18} className="-scale-x-100" />
        )}
      </button>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5 text-sm text-paper-dim">
          <Volume2 size={14} className="text-gold" />
          {rec.state === 'loading' ? 'يُولَّد الإلقاء…' : rec.state === 'error' ? rec.error : 'إلقاء صوتي'}
        </div>
        <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-line/60">
          <div className="h-full origin-right bg-gold transition-[width] duration-300" style={{ width: `${rec.progress * 100}%` }} />
        </div>
      </div>
      <label className="flex items-center gap-1 text-xs text-muted" title="سرعة الإلقاء">
        <Gauge size={14} />
        <select
          value={rec.speed}
          onChange={(e) => rec.setSpeed(Number(e.target.value))}
          className="bg-transparent text-paper-dim outline-none"
        >
          <option value={0.8}>متأنٍّ</option>
          <option value={0.92}>معتدل</option>
          <option value={1.05}>سريع</option>
        </select>
      </label>
    </div>
  )
}
