import { Loader2, Pause, Play, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect } from 'react'
import type { Painting, Poem } from '../api'
import type { useRecitation } from '../useRecitation'

/** Full-screen: the painting fills the room, the verse being recited fades in over it. */
export function Immersive({
  poem,
  painting,
  rec,
  onClose,
}: {
  poem: Poem
  painting: Painting
  rec: ReturnType<typeof useRecitation>
  onClose: () => void
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
      if (e.key === ' ') {
        e.preventDefault()
        rec.toggle()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose, rec])

  const vi = rec.active?.verse ?? (rec.state === 'idle' ? 0 : null)
  const verse = vi !== null ? poem.verses[vi] : null

  return (
    <motion.div
      className="fixed inset-0 z-50 bg-black"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
    >
      <motion.img
        src={painting.image_large}
        alt={painting.title}
        className="absolute inset-0 size-full object-contain"
        initial={{ scale: 1.06 }}
        animate={{ scale: 1 }}
        transition={{ duration: 12, ease: 'linear' }}
      />
      <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/10 to-black/40" />

      <div className="absolute inset-x-0 bottom-0 px-6 pb-14 text-center">
        <AnimatePresence mode="wait">
          {verse && (
            <motion.div
              key={vi}
              initial={{ opacity: 0, y: 12, filter: 'blur(6px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={{ opacity: 0, y: -8, filter: 'blur(4px)' }}
              transition={{ duration: 0.7 }}
              className="mx-auto max-w-4xl font-poem text-3xl leading-[1.9] text-paper drop-shadow-[0_2px_12px_rgba(0,0,0,.9)] md:text-4xl"
            >
              {verse.map((h, pi) => (
                <span
                  key={pi}
                  className={`mx-4 inline-block transition-colors duration-500 ${
                    rec.active?.part === pi ? 'text-gold' : ''
                  }`}
                >
                  {h}
                </span>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
        <p className="mt-6 text-sm text-paper-dim">
          <span className="font-poem text-base text-gold">{poem.title}</span>
          {poem.poet && ` — ${poem.poet}`}
          <span className="mx-3 text-muted">
            {painting.title_ar || painting.title} · {painting.artist_ar || painting.artist}
          </span>
        </p>
      </div>

      <div className="absolute top-5 left-5 flex gap-2">
        <button
          onClick={onClose}
          className="grid size-10 place-items-center rounded-full bg-white/10 text-paper backdrop-blur hover:bg-white/20"
          aria-label="إغلاق"
        >
          <X size={18} />
        </button>
        <button
          onClick={rec.toggle}
          className="grid size-10 place-items-center rounded-full bg-gold text-ink hover:bg-[#e2c385]"
          aria-label="تشغيل الإلقاء"
        >
          {rec.state === 'loading' ? (
            <Loader2 size={18} className="animate-spin" />
          ) : rec.state === 'playing' ? (
            <Pause size={18} />
          ) : (
            <Play size={18} className="-scale-x-100" />
          )}
        </button>
      </div>
    </motion.div>
  )
}
