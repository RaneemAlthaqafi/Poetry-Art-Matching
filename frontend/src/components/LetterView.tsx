import { CloudRain, Flame, Loader2, Pause, Play } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { AmbienceSound, type Ambience } from '../ambience'
import { api, paintingImg, preloadPainting, SIZES, type Painting } from '../api'
import { oldStyleDate, readLetter, type Letter } from '../gift/letter'
import { arabicDay, fetchVoice } from '../gift/voice'
import { useRecitation } from '../useRecitation'

export const INK = '#3a2716'
export const PARCHMENT: React.CSSProperties = {
  color: INK,
  backgroundColor: '#efe1bf',
  backgroundImage: [
    'radial-gradient(120% 90% at 50% 40%, transparent 55%, rgb(120 80 30 / 0.28) 100%)',
    'radial-gradient(40% 30% at 15% 10%, rgb(160 110 50 / 0.12), transparent 70%)',
    'radial-gradient(35% 25% at 85% 90%, rgb(140 90 40 / 0.14), transparent 70%)',
    // paper fibre: a tiny turbulence texture, drawn by the browser, no image file
    `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3'/%3E%3CfeColorMatrix values='0 0 0 0 .35 0 0 0 0 .24 0 0 0 0 .1 0 0 0 .09 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")`,
  ].join(','),
}

/** The letter as its recipient opens it: a sealed envelope, the seal breaks, the parchment unfolds. */
export function LetterView() {
  const [letter, setLetter] = useState<Letter | null | undefined>(undefined)
  const [painting, setPainting] = useState<Painting | null>(null)
  const [stage, setStage] = useState<'sealed' | 'opening' | 'open'>('sealed')
  const [fx, setFx] = useState<Set<Ambience>>(new Set())
  const sound = useRef<AmbienceSound | null>(null)
  const voice = useSenderVoice(letter?.vo)
  // the site's recitation: when the sender chose it, or as a fallback once their recording is gone
  const ttsAllowed = !!letter?.verses.length && (letter.recite !== false || voice.state === 'gone')
  const rec = useRecitation(ttsAllowed ? letter!.verses : null)
  const lit = (vi: number, pi: number) => voice.verse === vi || (rec.active?.verse === vi && (rec.active.part === pi || pi < 0))

  useEffect(() => {
    void readLetter().then((l) => {
      setLetter(l)
      // the painting loads while the envelope is still sealed, so it is there when the letter unfolds
      if (l?.painting)
        api
          .painting(l.painting)
          .then((p) => {
            preloadPainting(p, SIZES.letter)
            setPainting(p)
          })
          .catch(() => setPainting(null))
      document.title = l ? `رسالة${l.to ? ` إلى ${l.to}` : ''}` : 'مُعلَّقة'
    })
  }, [])

  useEffect(() => {
    const quiet = () => sound.current?.dispose()
    window.addEventListener('pagehide', quiet)
    return () => {
      window.removeEventListener('pagehide', quiet)
      quiet()
    }
  }, [])

  const setAmbience = (next: Set<Ambience>) => {
    sound.current ??= new AmbienceSound()
    for (const k of ['rain', 'fire'] as const) {
      if (next.has(k) && !fx.has(k)) sound.current.start(k, k === 'rain' ? 0.22 : 0.28)
      if (!next.has(k) && fx.has(k)) sound.current.stop(k)
    }
    setFx(next)
  }

  const open = () => {
    if (stage !== 'sealed' || !letter) return
    setStage('opening')
    // breaking the seal is the gesture browsers ask for before any sound
    if (letter.fx.length) setAmbience(new Set(letter.fx))
    window.setTimeout(() => setStage('open'), 1700)
  }

  if (letter === undefined) return <div className="min-h-screen" />
  if (letter === null)
    return (
      <div className="grid min-h-screen place-items-center p-8 text-center">
        <div>
          <p className="font-poem text-3xl text-paper">تعذَّرت قراءة هذه الرسالة</p>
          <p className="mt-3 text-sm text-muted">لعل الرابط لم يُنسخ كاملاً. اطلب من مرسلها أن يرسله مرة أخرى.</p>
          <a href="/" className="btn-gold mt-6">
            اذهب إلى مُعلَّقة
          </a>
        </div>
      </div>
    )

  return (
    <div className="min-h-screen overflow-x-hidden" style={{ background: 'radial-gradient(900px 600px at 50% 30%, #2a2119, #0e0b08)' }}>
      <AnimatePresence mode="wait">
        {stage !== 'open' ? (
          <motion.div key="envelope" exit={{ opacity: 0, scale: 0.96 }} transition={{ duration: 0.5 }} className="grid min-h-screen place-items-center p-6">
            <Envelope letter={letter} opening={stage === 'opening'} onOpen={open} />
          </motion.div>
        ) : (
          <motion.main
            key="letter"
            initial={{ opacity: 0, y: 60, rotateX: 18, scaleY: 0.9 }}
            animate={{ opacity: 1, y: 0, rotateX: 0, scaleY: 1 }}
            transition={{ duration: 1.1, ease: [0.2, 0.7, 0.2, 1] }}
            style={{ transformPerspective: 1200, transformOrigin: '50% 0%' }}
            className="mx-auto max-w-2xl px-4 py-10 sm:py-16"
          >
            <LetterPaper letter={letter} painting={painting} lit={lit}>
              {letter.voice && letter.verses.length > 0 && (
                <p className="mt-8 text-center font-poem text-lg opacity-75">
                  {letter.from ? `أُلقيت هذه الأبيات بصوت ${letter.from}` : 'أُلقيت هذه الأبيات بصوت مرسلها'}، وتجد التسجيل مرفقاً مع هذه الرسالة.
                </p>
              )}
              {letter.vo && letter.verses.length > 0 && voice.state !== 'gone' && (
                <p className="mt-8 text-center font-poem text-lg opacity-75">
                  {letter.from ? `أُلقيت هذه الأبيات بصوت ${letter.from}` : 'أُلقيت هذه الأبيات بصوت مرسلها'}، فاستمع إليها أسفل الرسالة.
                </p>
              )}
            </LetterPaper>

            <div className="mt-14 flex flex-wrap items-center justify-center gap-2">
              {letter.vo && voice.state !== 'gone' && (
                <button onClick={voice.toggle} disabled={voice.state === 'loading' || voice.state === 'error'} className="btn-gold !py-2.5">
                  {voice.state === 'loading' ? <Loader2 size={16} className="animate-spin" /> : voice.state === 'playing' ? <Pause size={16} /> : <Play size={16} />}
                  {voice.state === 'playing' ? 'إيقاف' : letter.from ? `استمع بصوت ${letter.from}` : 'استمع بصوت مرسلها'}
                </button>
              )}
              {ttsAllowed && (
                <button onClick={rec.toggle} disabled={rec.state === 'loading'} className="btn-gold !py-2.5">
                  {rec.state === 'loading' ? <Loader2 size={16} className="animate-spin" /> : rec.state === 'playing' ? <Pause size={16} /> : <Play size={16} />}
                  {rec.state === 'playing' ? 'إيقاف' : 'استمع للأبيات'}
                </button>
              )}
              {(
                [
                  ['rain', 'مطر', CloudRain],
                  ['fire', 'نار', Flame],
                ] as const
              ).map(([k, label, Icon]) => (
                <button
                  key={k}
                  onClick={() => {
                    const next = new Set(fx)
                    if (next.has(k)) next.delete(k)
                    else next.add(k)
                    setAmbience(next)
                  }}
                  aria-pressed={fx.has(k)}
                  className={`chip !px-3 !py-1.5 transition ${fx.has(k) ? '!border-gold text-gold' : 'hover:text-paper'}`}
                >
                  <Icon size={13} /> {label}
                </button>
              ))}
            </div>
            {letter.vo && (
              <p className="mt-6 text-center text-xs leading-6 text-muted">
                {voice.state === 'gone'
                  ? 'انتهت مدة حفظ التسجيل الصوتي أو حذفه صاحبه، وبقيت الكلمات، ويمكنك سماعها بالإلقاء الآلي.'
                  : voice.state === 'error'
                    ? 'تعذَّر تحميل التسجيل الصوتي الآن.'
                    : `التسجيل مشفَّر لا يسمعه إلا من معه هذا الرابط، ويُحذف تلقائياً في ${arabicDay(letter.vo.exp)}.`}
              </p>
            )}
            <p className="mt-8 text-center text-xs text-muted">
              كُتبت هذه الرسالة في{' '}
              <a href="/" className="text-gold/80 hover:text-gold">
                مُعلَّقة
              </a>
              ، حيث لكل قصيدة لوحة تُعلَّق. اكتب رسالتك أنت.
            </p>
          </motion.main>
        )}
      </AnimatePresence>
    </div>
  )
}

/** The opened letter: parchment, the painting framed, the verses, the signature and the seal.
 *  Shared by the private letter and by a public dedication's page. */
export function LetterPaper({
  letter,
  to,
  painting,
  lit,
  children,
}: {
  letter: Pick<Letter, 'to' | 'from' | 'message' | 'title' | 'poet' | 'verses' | 'date' | 'seal'>
  /** the recipient as it should be read, when it is more than the plain name of `letter.to` */
  to?: React.ReactNode
  painting: Painting | null
  /** is this verse (and hemistich, -1 for a whole line) being heard now */
  lit: (verse: number, part: number) => boolean
  children?: React.ReactNode
}) {
  return (
    <article
      className="relative rounded-[3px] px-7 py-10 shadow-[0_30px_80px_-20px_rgb(0_0_0/0.8),0_0_0_1px_rgb(120_80_30/0.25)] sm:px-14 sm:py-14"
      style={PARCHMENT}
    >
      {/* the old folds of a letter that travelled in an envelope */}
      <div className="pointer-events-none absolute inset-x-0 top-1/3 h-px bg-[rgb(90_60_20/0.13)] shadow-[0_1px_0_rgb(255_250_235/0.5)]" />
      <div className="pointer-events-none absolute inset-x-0 top-2/3 h-px bg-[rgb(90_60_20/0.13)] shadow-[0_1px_0_rgb(255_250_235/0.5)]" />

      {letter.date && <p className="text-left font-poem text-sm opacity-70">{oldStyleDate(letter.date)}</p>}
      <h1 className="mt-6 font-poem text-4xl">{to ? <>إلى {to}،</> : letter.to ? `إلى ${letter.to}،` : 'إليك،'}</h1>
      {letter.message && <p className="mt-5 font-poem text-xl leading-10 whitespace-pre-line">{letter.message}</p>}

      {painting && (
        <figure className="relative z-10 mx-auto mt-9 w-fit max-w-full">
          <div className="border-[6px] border-[#4a3520] bg-[#2a1d10] p-1 shadow-[0_12px_30px_-10px_rgb(40_20_0/0.6)]">
            <img {...paintingImg(painting, SIZES.letter)} alt={painting.title} className="max-h-[62vh] w-auto max-w-full" />
          </div>
          <figcaption className="mt-2 text-center font-poem text-sm opacity-75">
            {painting.title_ar || painting.title} · {painting.artist_ar || painting.artist}
            {painting.date ? ` · ${painting.date}` : ''}
          </figcaption>
        </figure>
      )}

      {letter.verses.length > 0 && (
      <>
      <div className="mt-10 text-center">
        <h2 className="font-poem text-2xl">{letter.title}</h2>
        {letter.poet && <p className="mt-1 font-poem opacity-70">{letter.poet}</p>}
        <div className="mx-auto mt-3 h-px w-24 bg-[rgb(90_60_20/0.4)]" />
      </div>

      <div className="mt-6 space-y-1">
        {letter.verses.map((v, vi) =>
          v.length === 2 ? (
            <div key={vi} className="grid grid-cols-2 gap-x-8 text-center max-sm:grid-cols-1">
              {v.map((h, pi) => (
                <p key={pi} className="font-poem text-xl leading-[2.4] transition-colors duration-300" style={{ color: lit(vi, pi) ? '#8a2a12' : INK }}>
                  {h}
                </p>
              ))}
            </div>
          ) : (
            <p key={vi} className="text-center font-poem text-xl leading-[2.4] transition-colors duration-300" style={{ color: lit(vi, -1) ? '#8a2a12' : INK }}>
              {v.join(' ')}
            </p>
          ),
        )}
      </div>
      </>
      )}

      {children}
      <p className="mt-12 text-left font-poem text-2xl">{letter.from ? `المخلص، ${letter.from}` : 'مع خالص المودة'}</p>
      <WaxSeal letter={letter.seal} className="absolute -bottom-7 left-1/2 size-16 -translate-x-1/2" />
    </article>
  )
}

function Envelope({ letter, opening, onOpen }: { letter: Letter; opening: boolean; onOpen: () => void }) {
  return (
    <div className="w-[min(92vw,560px)] text-center">
      <motion.div
        initial={{ y: 30, opacity: 0, rotate: -2 }}
        animate={{ y: 0, opacity: 1, rotate: opening ? 0 : -1.5 }}
        transition={{ duration: 0.9, ease: 'easeOut' }}
        className="relative aspect-[3/2] w-full"
        style={{ perspective: 1000 }}
      >
        {/* the letter inside, rising out once the flap is open */}
        <motion.div
          className="absolute inset-x-[6%] top-[8%] h-[80%] rounded-[2px]"
          style={PARCHMENT}
          animate={opening ? { y: '-55%' } : { y: 0 }}
          transition={{ delay: 0.75, duration: 0.8, ease: 'easeOut' }}
        />
        {/* the envelope's body */}
        <div
          className="absolute inset-0 rounded-[4px] shadow-[0_30px_60px_-20px_rgb(0_0_0/0.85)]"
          style={{ ...PARCHMENT, backgroundColor: '#e3d0a5', clipPath: 'polygon(0 0, 50% 52%, 100% 0, 100% 100%, 0 100%)' }}
        />
        <div className="absolute inset-x-0 bottom-[7%] font-poem" style={{ color: INK }}>
          <p className="text-3xl sm:text-4xl">{letter.to ? `إلى ${letter.to}` : 'رسالة إليك'}</p>
          {letter.from && <p className="mt-2 text-base opacity-70">من {letter.from}</p>}
        </div>
        {/* the flap: folds back when the seal breaks */}
        <motion.div
          className="absolute inset-x-0 top-0 h-[56%] origin-top"
          style={{ ...PARCHMENT, backgroundColor: '#d9c393', clipPath: 'polygon(0 0, 100% 0, 50% 100%)', backfaceVisibility: 'hidden' }}
          animate={opening ? { rotateX: 180, zIndex: 0 } : { rotateX: 0 }}
          transition={{ delay: 0.35, duration: 0.6, ease: 'easeInOut' }}
        />
        {/* the wax seal on the flap's tip: two halves that part when pressed */}
        <button
          onClick={onOpen}
          disabled={opening}
          aria-label="افتح الرسالة"
          className="absolute top-[56%] left-1/2 size-20 -translate-x-1/2 -translate-y-1/2 sm:size-24"
        >
          <motion.span
            className="absolute inset-0"
            style={{ clipPath: 'polygon(0 0, 55% 0, 45% 100%, 0 100%)' }}
            animate={opening ? { x: -26, y: 40, rotate: -35, opacity: 0 } : { x: 0, y: 0, rotate: 0, opacity: 1 }}
            transition={{ duration: 0.6, ease: 'easeIn' }}
          >
            <WaxSeal letter={letter.seal} className="size-full" />
          </motion.span>
          <motion.span
            className="absolute inset-0"
            style={{ clipPath: 'polygon(55% 0, 100% 0, 100% 100%, 45% 100%)' }}
            animate={opening ? { x: 26, y: 46, rotate: 30, opacity: 0 } : { x: 0, y: 0, rotate: 0, opacity: 1 }}
            transition={{ duration: 0.6, ease: 'easeIn' }}
          >
            <WaxSeal letter={letter.seal} className="size-full" />
          </motion.span>
          {!opening && <span className="absolute inset-0 animate-ping rounded-full bg-[#a01e1e]/20 [animation-duration:2.4s]" />}
        </button>
      </motion.div>
      <motion.p animate={{ opacity: opening ? 0 : 1 }} className="mt-10 text-sm text-paper-dim">
        اكسر الختم لتفتح الرسالة
      </motion.p>
    </div>
  )
}

/** A wax seal pressed with a letter the sender chose («ق» for قصيدة by default), drawn in SVG. */
export function WaxSeal({ className = '', letter = 'ق' }: { className?: string; letter?: string }) {
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden>
      <defs>
        <radialGradient id="wax" cx="38%" cy="32%" r="75%">
          <stop offset="0" stopColor="#c23a2b" />
          <stop offset="0.55" stopColor="#8e1d17" />
          <stop offset="1" stopColor="#4f0b08" />
        </radialGradient>
      </defs>
      {/* a blob, not a perfect circle: wax spreads unevenly */}
      <path
        d="M50 3c9 0 13 5 21 7s14 9 17 17 6 13 5 23-5 14-8 21-10 13-18 16-14 6-22 5-14-4-21-8S10 74 7 66 2 56 3 47s5-15 9-22 9-12 17-16S41 3 50 3z"
        fill="url(#wax)"
      />
      <circle cx="50" cy="50" r="30" fill="none" stroke="#5a0f0b" strokeWidth="2.5" opacity="0.7" />
      <circle cx="50" cy="50" r="33" fill="none" stroke="#e06a55" strokeWidth="1" opacity="0.35" />
      <text x="50" y="63" textAnchor="middle" fontFamily="Amiri, serif" fontSize="38" fill="#5a0f0b" opacity="0.85">
        {letter}
      </text>
      <text x="49" y="62" textAnchor="middle" fontFamily="Amiri, serif" fontSize="38" fill="#e8806a" opacity="0.45">
        {letter}
      </text>
    </svg>
  )
}

/** The sender's own recording, fetched and decrypted in this browser; each verse lights as it is heard. */
function useSenderVoice(vo: Letter['vo']) {
  const [state, setState] = useState<'none' | 'loading' | 'ready' | 'playing' | 'gone' | 'error'>(vo ? 'loading' : 'none')
  const [verse, setVerse] = useState<number | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    if (!vo) return
    let url = ''
    let live = true
    fetchVoice(vo.id, vo.key, vo.type)
      .then((blob) => {
        if (!live) return
        if (!blob) return setState('gone')
        url = URL.createObjectURL(blob)
        const el = new Audio(url)
        el.ontimeupdate = () => {
          let i = 0
          while (i + 1 < vo.marks.length && el.currentTime >= vo.marks[i + 1]) i++
          setVerse(i)
        }
        el.onended = () => {
          setVerse(null)
          setState('ready')
        }
        audio.current = el
        setState('ready')
      })
      .catch(() => live && setState('error'))
    return () => {
      live = false
      audio.current?.pause()
      if (url) URL.revokeObjectURL(url)
    }
  }, [vo])

  const toggle = () => {
    const el = audio.current
    if (!el) return
    if (el.paused) {
      void el.play()
      setState('playing')
    } else {
      el.pause()
      setState('ready')
    }
  }
  return { state, verse: state === 'playing' || verse !== null ? verse : null, toggle }
}
