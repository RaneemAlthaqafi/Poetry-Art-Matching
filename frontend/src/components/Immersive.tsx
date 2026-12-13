import { CloudRain, Flame, Loader2, Pause, Play, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import type { Painting, Poem } from '../api'
import { AmbienceSound, runParticles, type Ambience } from '../ambience'
import type { useRecitation } from '../useRecitation'

/** Full-screen: the painting fills the room, the verse being recited fades in over it, with optional
 * rain or fire ambience (sound + particles). */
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
  const [ambience, setAmbience] = useState<Set<Ambience>>(new Set())
  const ambienceRef = useRef(ambience)
  const sound = useRef(new AmbienceSound())
  const canvas = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    ambienceRef.current = ambience
  }, [ambience])

  useEffect(() => {
    const snd = sound.current
    const stop = canvas.current ? runParticles(canvas.current, () => ambienceRef.current) : () => {}
    // leaving or hiding the page silences the ambience too
    const silence = () => {
      snd.dispose()
      setAmbience(new Set())
    }
    const onVisibility = () => document.hidden && silence()
    window.addEventListener('pagehide', silence)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      stop()
      window.removeEventListener('pagehide', silence)
      document.removeEventListener('visibilitychange', onVisibility)
      snd.dispose()
    }
  }, [])

  const toggle = (k: Ambience) => {
    const next = new Set(ambience)
    if (next.has(k)) {
      next.delete(k)
      sound.current.stop(k)
    } else {
      next.add(k)
      sound.current.start(k, k === 'rain' ? 0.45 : 0.6)
    }
    setAmbience(next)
  }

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
    <motion.div className="fixed inset-0 z-50 bg-black" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      <motion.img
        src={painting.image_large}
        alt={painting.title}
        className="absolute inset-0 size-full object-contain"
        initial={{ scale: 1.06 }}
        animate={{ scale: 1 }}
        transition={{ duration: 12, ease: 'linear' }}
      />
      <canvas ref={canvas} className="pointer-events-none absolute inset-0 size-full" />
      <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/10 to-black/40" />

      <div className="absolute inset-x-0 bottom-0 px-6 pb-10 text-center">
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
                <span key={pi} className={`mx-4 inline-block transition-colors duration-500 ${rec.active?.part === pi ? 'text-gold' : ''}`}>
                  {h}
                </span>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
        {/* two separate lines with a clear gap, so poet and painting never run into each other */}
        <div className="mt-8 flex flex-col items-center gap-2">
          <p className="font-poem text-lg text-gold">
            {poem.title}
            {poem.poet && <span className="text-paper-dim"> — {poem.poet}</span>}
          </p>
          <p className="text-sm text-muted">
            {painting.title_ar || painting.title} · {painting.artist_ar || painting.artist}
          </p>
        </div>
      </div>

      <div className="absolute top-5 left-5 flex gap-2">
        <button onClick={onClose} className="grid size-10 place-items-center rounded-full bg-white/10 text-paper backdrop-blur hover:bg-white/20" aria-label="إغلاق">
          <X size={18} />
        </button>
        <button onClick={rec.toggle} className="grid size-10 place-items-center rounded-full bg-gold text-ink hover:bg-[#e2c385]" aria-label="تشغيل الإلقاء">
          {rec.state === 'loading' ? <Loader2 size={18} className="animate-spin" /> : rec.state === 'playing' ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
        </button>
      </div>

      <div className="absolute top-5 right-5 flex gap-2">
        {(
          [
            ['rain', CloudRain, 'مطر'],
            ['fire', Flame, 'نار'],
          ] as const
        ).map(([k, Icon, label]) => (
          <button
            key={k}
            onClick={() => toggle(k)}
            className={`flex h-10 items-center gap-1.5 rounded-full px-4 text-sm backdrop-blur transition ${
              ambience.has(k) ? 'bg-gold text-ink' : 'bg-white/10 text-paper hover:bg-white/20'
            }`}
            aria-pressed={ambience.has(k)}
          >
            <Icon size={16} /> {label}
          </button>
        ))}
      </div>
    </motion.div>
  )
}
