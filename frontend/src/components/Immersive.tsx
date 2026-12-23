import { CloudRain, Flame, Gift, Loader2, Mic, Pause, Play, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { paintingImg, SIZES, type Painting, type Poem } from '../api'
import { AmbienceSound, runParticles, type Ambience } from '../ambience'
import type { Player } from '../player'

/** Full-screen: the painting fills the room, the verse being recited fades in over it, with optional
 * rain or fire ambience (sound + particles). */
export function Immersive({
  poem,
  painting,
  player,
  onClose,
  onGift,
}: {
  poem: Poem
  painting: Painting
  player: Player
  onClose: () => void
  onGift?: () => void
}) {
  const [ambience, setAmbience] = useState<Set<Ambience>>(new Set())
  // kept low by default so the recitation stays on top; each has its own slider
  const [volume, setVolume] = useState<Record<Ambience, number>>({ rain: 0.25, fire: 0.3 })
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
      sound.current.start(k, volume[k])
    }
    setAmbience(next)
  }

  const changeVolume = (k: Ambience, v: number) => {
    setVolume((old) => ({ ...old, [k]: v }))
    sound.current.setVolume(k, v)
  }

  const [wide] = useState(() => matchMedia('(min-width: 1024px) and (pointer: fine)').matches)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // a dialog opened over the full screen (the gift) owns the keyboard while it is open
      if (document.querySelector('[role=dialog]')) return
      if (e.key === 'Escape' || (wide && e.code === 'KeyF')) onClose()
      if (e.key === ' ') {
        e.preventDefault()
        player.toggle()
      }
      if (!wide) return
      // left is forward, as the verses read
      if (e.key === 'ArrowLeft') player.step?.(1)
      if (e.key === 'ArrowRight') player.step?.(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose, player, wide])

  // desktop: «full screen» is the whole screen, the browser's bars included; leaving it (Esc) closes the view
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const root = document.documentElement
    if (!wide || !root.requestFullscreen || document.fullscreenElement) return
    let entered = false
    const onChange = () => {
      if (document.fullscreenElement) entered = true
      else if (entered && !document.querySelector('[role=dialog]')) close.current()
    }
    document.addEventListener('fullscreenchange', onChange)
    root.requestFullscreen().catch(() => {})
    return () => {
      document.removeEventListener('fullscreenchange', onChange)
      if (entered && document.fullscreenElement) void document.exitFullscreen().catch(() => {})
    }
  }, [wide])

  const vi = player.active?.verse ?? (!player.playing && !player.loading ? player.firstVerse : null)
  const verse = vi !== null ? poem.verses[vi] : null

  return (
    <motion.div className="fixed inset-0 z-50 bg-black" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      <motion.img
        {...paintingImg(painting, SIZES.full)}
        alt={painting.title}
        className="absolute inset-0 size-full object-contain"
        initial={{ scale: 1.06 }}
        animate={{ scale: 1 }}
        transition={{ duration: 12, ease: 'linear' }}
      />
      <canvas ref={canvas} className="pointer-events-none absolute inset-0 size-full" />
      {/* tap anywhere on the painting to play or pause, as in stories */}
      <button
        onClick={player.toggle}
        className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/10 to-black/40"
        aria-label={player.playing ? 'إيقاف مؤقت' : 'تشغيل الإلقاء'}
      />
      <AnimatePresence>
        {!player.playing && !player.loading && (
          <motion.div
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 1.1 }}
            className="pointer-events-none absolute inset-0 grid place-items-center max-lg:hidden"
          >
            <span className="grid size-20 place-items-center rounded-full bg-black/40 text-paper backdrop-blur-sm">
              <Play size={34} className="translate-x-0.5" />
            </span>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="pointer-events-none absolute inset-x-0 bottom-0 px-6 pb-[max(2.5rem,calc(env(safe-area-inset-bottom)+1.25rem))] text-center">
        <AnimatePresence mode="wait">
          {verse && (
            <motion.div
              key={vi}
              initial={{ opacity: 0, y: 12, filter: 'blur(6px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={{ opacity: 0, y: -8, filter: 'blur(4px)' }}
              transition={{ duration: 0.7 }}
              className="mx-auto max-w-4xl font-poem text-[1.65rem] leading-[1.9] sm:text-3xl text-paper drop-shadow-[0_2px_12px_rgba(0,0,0,.9)] md:text-4xl"
            >
              {verse.map((h, pi) => (
                <span key={pi} className={`mx-4 inline-block transition-colors duration-500 ${player.active && (player.active.part === pi || player.active.part === -1) ? 'text-gold' : ''}`}>
                  {h}
                </span>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
        {/* two separate lines with a clear gap, so poet and painting never run into each other */}
        <div className="mt-6 flex flex-col items-center gap-2 sm:mt-8">
          <p className="font-poem text-lg text-gold">
            {poem.title}
            {poem.poet && <span className="text-paper-dim"> — {poem.poet}</span>}
          </p>
          <p className="text-sm text-muted">
            {painting.title_ar || painting.title} · {painting.artist_ar || painting.artist}
          </p>
          {player.kind === 'voice' && (
            <p className="flex items-center gap-1.5 text-xs text-paper-dim">
              <Mic size={12} className="text-gold" /> بصوتك
            </p>
          )}
          {wide && (
            <p className="mt-1 flex items-center gap-1.5 text-[11px] text-paper-dim/70">
              <span className="key">مسافة</span> {player.playing ? 'أوقف' : 'استمع'}
              {player.step && (
                <>
                  <span className="key ms-2">←</span>
                  <span className="key">→</span> بين الأبيات
                </>
              )}
              <span className="key ms-2">Esc</span> خروج
            </p>
          )}
        </div>
        {/* phone: the two things to do, named, under the thumb */}
        <div className="pointer-events-auto mt-5 flex justify-center gap-2 lg:hidden">
          <button onClick={player.toggle} disabled={player.loading} className="flex h-12 items-center gap-2 whitespace-nowrap rounded-full bg-gold px-5 text-ink active:scale-[.97]">
            {player.loading ? <Loader2 size={18} className="animate-spin" /> : player.playing ? <Pause size={18} /> : <Play size={18} />}
            {player.loading ? 'لحظة…' : player.playing ? 'أوقف' : player.kind === 'voice' ? 'صوتك' : 'استمع'}
          </button>
          {onGift && (
            <button onClick={onGift} className="flex h-12 items-center gap-2 whitespace-nowrap rounded-full bg-white/10 px-5 text-paper backdrop-blur active:bg-white/20">
              <Gift size={17} /> أهدِها
            </button>
          )}
        </div>
      </div>

      <div className="absolute top-[max(1.25rem,env(safe-area-inset-top))] left-[max(1rem,env(safe-area-inset-left))] flex gap-2 sm:left-5">
        <button onClick={onClose} className="grid size-11 place-items-center rounded-full bg-white/10 text-paper backdrop-blur hover:bg-white/20" aria-label="إغلاق">
          <X size={18} />
        </button>
        <button onClick={player.toggle} className="grid size-11 place-items-center rounded-full bg-gold text-ink hover:bg-[#e2c385] max-lg:hidden" aria-label={player.kind === 'voice' ? 'تشغيل تسجيلك' : 'تشغيل الإلقاء'}>
          {player.loading ? <Loader2 size={18} className="animate-spin" /> : player.playing ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
        </button>
        {onGift && (
          <button onClick={onGift} className="flex h-11 items-center gap-1.5 whitespace-nowrap rounded-full bg-white/10 px-4 text-sm text-paper backdrop-blur hover:bg-white/20 max-lg:hidden" aria-label="أهدِها">
            <Gift size={16} /> أهدِها
          </button>
        )}
      </div>

      <div className="absolute top-[max(1.25rem,env(safe-area-inset-top))] right-[max(1rem,env(safe-area-inset-right))] flex items-start gap-2 sm:right-5">
        {(
          [
            ['rain', CloudRain, 'مطر'],
            ['fire', Flame, 'نار'],
          ] as const
        ).map(([k, Icon, label]) => (
          <div key={k} className="flex flex-col items-center gap-2">
            <button
              onClick={() => toggle(k)}
              aria-label={label}
              className={`flex h-11 min-w-11 items-center justify-center gap-1 whitespace-nowrap rounded-full px-3 text-sm backdrop-blur transition sm:px-4 lg:gap-1.5 ${
                ambience.has(k) ? 'bg-gold text-ink' : 'bg-white/10 text-paper hover:bg-white/20'
              }`}
              aria-pressed={ambience.has(k)}
            >
              <Icon size={16} /> <span className={wide ? undefined : 'lg:hidden'}>صوت </span>
              {label}
            </button>
            {ambience.has(k) && (
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={volume[k]}
                onChange={(e) => changeVolume(k, Number(e.target.value))}
                className="w-24 accent-[var(--color-gold)]"
                aria-label={`مستوى صوت ${label}`}
                title={`مستوى صوت ${label}`}
              />
            )}
          </div>
        ))}
      </div>
    </motion.div>
  )
}
