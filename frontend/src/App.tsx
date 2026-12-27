import { BookOpen, ChevronDown, Gift, MailOpen, Wand2 } from 'lucide-react'
import { AnimatePresence, MotionConfig, motion } from 'motion/react'
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { api, preloadPainting, SIZES, type MatchResult, type Painting, type Poem, type Status } from './api'

import { LogoLoader, TAGLINE, Wordmark } from './components/Logo'
import { MatchView } from './components/MatchView'
import { MobileShell } from './components/MobileShell'
import { PoemPicker } from './components/PoemPicker'
import { PoemView } from './components/PoemView'
import { choosePlayer } from './player'
import { HOME_EVENT, Link, WALL } from './router'
import { useRecitation } from './useRecitation'
import { useVoiceRecorder } from './useVoiceRecorder'

// the gift and the full screen are code of their own, fetched once a painting is shown (below)
const loadGift = () => import('./components/GiftDialog')
const loadImmersive = () => import('./components/Immersive')
const GiftDialog = lazy(() => loadGift().then((m) => ({ default: m.GiftDialog })))
const Immersive = lazy(() => loadImmersive().then((m) => ({ default: m.Immersive })))

/** `active`: false while the visitor is on the dedications page; the site waits behind it, silent. */
export default function App({ active = true }: { active?: boolean }) {
  const [status, setStatus] = useState<Status | null>(null)
  // the library is taken to be there until the server says otherwise, so the first screen is drawn once
  const library = !status || !!status.library
  const [poem, setPoem] = useState<Poem | null>(null)
  const [result, setResult] = useState<MatchResult | null>(null)
  const [painting, setPainting] = useState<Painting | null>(null)
  const [withheld, setWithheld] = useState<string | null>(null)
  const [seen, setSeen] = useState<string[]>([])
  const [matching, setMatching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [immersive, setImmersive] = useState(false)
  const [gift, setGift] = useState(false)
  // a dedication of the visitor's own words, with no poem chosen and no painting (from «قصيدتك»)
  const [ownGift, setOwnGift] = useState<string | null>(null)
  const [pickerOpen, setPickerOpen] = useState(true)
  // phone: the gift asks for the reader's own voice first, and the recorder opens
  const [recordSignal, setRecordSignal] = useState(0)
  const rec = useRecitation(poem?.verses ?? null)
  // recite mode: the site's recitation, or the reader's own voice (chosen verses, own rhythm)
  const [mode, setMode] = useState<'listen' | 'record' | 'original'>('listen')
  const [selected, setSelected] = useState<Set<number>>(new Set())
  useEffect(() => setSelected(new Set(poem?.verses.map((_, i) => i) ?? [])), [poem])
  const verseIds = useMemo(() => [...selected].sort((a, b) => a - b), [selected])
  const voice = useVoiceRecorder(verseIds)
  const player = choosePlayer(mode, rec, voice, verseIds[0] ?? 0)
  const changeMode = (m: 'listen' | 'record' | 'original') => {
    if (m !== 'listen') rec.stop()
    if (m !== 'record') voice.reset()
    setMode(m)
  }

  useEffect(() => {
    api.status().then(setStatus).catch(() => setStatus(null))
  }, [])

  useEffect(() => {
    if (active) return
    rec.stop()
    if (voice.state === 'playing') voice.play() // pauses
    if (mode === 'original') setMode('listen') // the archive recording plays in an embed: unmount it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active])

  // phones get their own single-screen layout; from lg up, the two panels side by side
  const desktop = useMedia('(min-width: 1024px)')
  useEffect(() => {
    if (immersive) document.documentElement.style.overflow = 'hidden'
    return () => {
      document.documentElement.style.overflow = ''
    }
  }, [immersive])

  // desktop: the keyboard does what the eye expects. Space listens and pauses, the arrows move between
  // verses (left is forward, as the page reads), F enlarges the painting, and / goes to the search.
  // Each key is written on the control it presses (the listen button, the verse steppers, the painting).
  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  keys.current = (e) => {
    if (!desktop || !active || immersive || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
    if (document.querySelector('[role=dialog]')) return
    const at = e.target as HTMLElement
    if (at.closest?.('input, textarea, select, [contenteditable], [role=radiogroup], iframe')) return
    if (e.code === 'Slash') {
      e.preventDefault()
      setPickerOpen(true)
      // at once when the search is already on the page, so nothing typed straight after is lost
      const box = () => document.querySelector<HTMLInputElement>('form[role=search] input')
      const open = box()
      if (open) open.focus()
      else requestAnimationFrame(() => box()?.focus())
      return
    }
    if (!poem || voice.state === 'recording') return
    if (e.code === 'Space') {
      if (mode === 'original' || (mode === 'record' && player.kind !== 'voice')) return
      // a button reached with Tab keeps its own Space; one merely left focused by a click does not
      const control = at.closest?.<HTMLElement>('button, a, summary')
      if (control?.matches(':focus-visible')) return
      e.preventDefault()
      control?.blur()
      player.toggle()
    } else if (e.code === 'KeyF' && painting && !withheld) {
      setImmersive(true)
    } else if ((e.code === 'ArrowLeft' || e.code === 'ArrowRight') && mode === 'listen') {
      e.preventDefault()
      rec.step(e.code === 'ArrowLeft' ? 1 : -1)
    }
  }
  useEffect(() => {
    const on = (e: KeyboardEvent) => keys.current(e)
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [])

  const pick = (p: Poem) => {
    // a poem is a step forward, so the phone's Back leads to the first screen and not out of the site
    if (!history.state?.poem) history.pushState({ poem: true, step: true }, '')
    setPoem(p)
    if (mode === 'original' && !p.recordings?.length) setMode('listen')
    // phone: a recording belongs to the poem it was read from
    if (!desktop && mode === 'record') changeMode('listen')
    setPickerOpen(false)
    setResult(null)
    setPainting(null)
    setWithheld(null)
    setSeen([])
    setError(null)
    void match(p, [])
  }

  // the wordmark is the way back to the first screen, from anywhere
  const goHome = () => {
    ticket.current++ // a painting still being chosen belongs to the poem just left
    setMatching(false)
    rec.stop()
    changeMode('listen')
    setImmersive(false)
    setGift(false)
    setPoem(null)
    setResult(null)
    setPainting(null)
    setWithheld(null)
    setSeen([])
    setError(null)
    setPickerOpen(true)
    window.scrollTo({ top: 0 })
  }
  const home = useRef(goHome)
  home.current = goHome
  useEffect(() => {
    const on = () => home.current()
    window.addEventListener(HOME_EVENT, on)
    return () => window.removeEventListener(HOME_EVENT, on)
  }, [])
  // on this page the wordmark takes the same step back, so no spare step is left behind it
  const stepHome = () => {
    if (history.state?.step) return history.back()
    history.replaceState(null, '')
    goHome()
  }
  // coming back from the dedications by a link makes a new entry: the poem is still open on it too
  useEffect(() => {
    if (active && poem && location.pathname === '/' && !history.state?.poem) history.replaceState({ poem: true }, '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active])

  // Back closes what is open over the poem first, then leaves the poem for the first screen
  const back = useRef(() => {})
  back.current = () => {
    if (!active || !poem || history.state?.poem || location.pathname !== '/') return
    if (immersive || document.querySelector('[role=dialog]')) {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      history.pushState({ poem: true, step: true }, '')
    } else goHome()
  }
  useEffect(() => {
    const on = () => back.current()
    window.addEventListener('popstate', on)
    return () => window.removeEventListener('popstate', on)
  }, [])

  const dedicateOwn = (text: string) => {
    void loadGift().catch(() => {})
    setOwnGift(text)
  }

  const ticket = useRef(0)
  const match = async (p: Poem, exclude: string[]) => {
    const mine = ++ticket.current
    setMatching(true)
    setError(null)
    try {
      const r = await api.match(p.verses, exclude, p.title, recentPaintings())
      if (mine !== ticket.current) return // another poem was chosen meanwhile
      if ('withheld' in r) {
        setWithheld(r.message)
        return
      }
      preloadPainting(r.painting, SIZES.stage) // starts now, not after the loading view fades out
      void loadGift().catch(() => {})
      void loadImmersive().catch(() => {})
      setResult(r)
      setPainting(r.painting)
      setSeen([...exclude, r.painting.id])
      rememberPainting(r.painting.id)
    } catch (e) {
      if (mine === ticket.current) setError(e instanceof Error ? e.message : 'تعذّرت المطابقة')
    } finally {
      if (mine === ticket.current) setMatching(false)
    }
  }

  const poemView = poem && desktop && (
    <PoemView
      poem={poem}
      rec={rec}
      voice={voice}
      mode={mode}
      onMode={changeMode}
      selected={selected}
      onSelect={setSelected}
      onGift={painting || withheld ? () => setGift(true) : undefined}
    />
  )

  const overlays = (
    <Suspense fallback={null}>
    <AnimatePresence>
      {immersive && poem && painting && !withheld && (
        <Immersive poem={poem} painting={painting} player={player} onClose={() => setImmersive(false)} onGift={() => setGift(true)} />
      )}
      {gift && poem && (painting || withheld) && (
        <GiftDialog
          poem={poem}
          painting={withheld ? null : painting}
          verseIds={verseIds}
          take={mode === 'record' ? voice.take : null}
          speed={rec.speed}
          voices={status?.voices ?? null}
          wall={status?.wall !== false}
          onRecord={
            desktop
              ? undefined
              : () => {
                  setGift(false)
                  setImmersive(false)
                  setRecordSignal((n) => n + 1)
                }
          }
          onClose={() => setGift(false)}
        />
      )}
      {ownGift !== null && !gift && (
        <GiftDialog
          poem={null}
          painting={null}
          verseIds={[]}
          take={null}
          speed={rec.speed}
          voices={status?.voices ?? null}
          wall={status?.wall !== false}
          initialText={ownGift}
          onClose={() => setOwnGift(null)}
        />
      )}
    </AnimatePresence>
    </Suspense>
  )

  if (!desktop)
    return (
      <MotionConfig reducedMotion="user">
        <MobileShell
          onHome={stepHome}
          poem={poem}
          result={result}
          painting={painting}
          withheld={withheld}
          matching={matching}
          error={error}
          player={player}
          rec={rec}
          voice={voice}
          mode={mode}
          onMode={changeMode}
          selected={selected}
          onSelectVerses={setSelected}
          recordSignal={recordSignal}
          picker={(inSheet) => <PoemPicker library={library} onPick={pick} onDedicate={dedicateOwn} bare={inSheet} mobile />}
          loading={<MatchingStages paintings={status?.index?.paintings} />}
          footer={<Footer />}
          wall={status?.wall !== false}
          onSelect={setPainting}
          onAnother={() => poem && match(poem, seen)}
          onImmersive={() => setImmersive(true)}
          onGift={() => setGift(true)}
        />
        {overlays}
      </MotionConfig>
    )

  return (
    <MotionConfig reducedMotion="user">
    <div className="mx-auto min-h-screen max-w-7xl px-5 pb-16 2xl:max-w-[96rem]">
      <header className="flex flex-wrap items-center justify-between gap-4 py-7 [@media(max-height:800px)]:py-4">
        <div>
          <h1 className="text-gold">
            <button onClick={stepHome} aria-label="مُعلَّقة: الصفحة الرئيسة" className="block rounded-lg">
              <Wordmark height={68} animated className="[@media(max-height:800px)]:h-[52px]" />
            </button>
          </h1>
          <p className="mt-2.5 text-xs text-muted">{TAGLINE} · الشعر العربي يلتقي بروائع الفن العالمي</p>
        </div>
        {status?.wall !== false && (
          <Link to={WALL} className="flex items-center gap-2 rounded-full px-3 py-2 text-sm text-paper-dim transition hover:text-gold">
            <MailOpen size={16} className="text-gold/80" /> الإهداءات
          </Link>
        )}
      </header>

      <main className="grid gap-6 lg:grid-cols-2">
        <section className="space-y-4 lg:sticky lg:top-6 lg:self-start">
          {poem && !pickerOpen ? (
            <button
              onClick={() => setPickerOpen(true)}
              className="panel flex w-full items-center justify-between px-5 py-3 text-sm text-paper-dim transition hover:border-gold/50"
            >
              <span className="flex items-center gap-2">
                <BookOpen size={15} className="text-gold" /> اختر قصيدة أخرى
              </span>
              <ChevronDown size={16} />
            </button>
          ) : (
            <PoemPicker library={library} onPick={pick} onDedicate={dedicateOwn} />
          )}
          {poemView}
        </section>

        <section className="lg:sticky lg:top-6 lg:self-start">
          <AnimatePresence mode="wait">
            {withheld ? (
              <motion.div key="withheld" {...fade} className="panel grid min-h-[60vh] place-items-center p-10 text-center">
                <div className="max-w-md">
                  <p className="font-poem text-3xl leading-relaxed text-gold">صلى الله عليه وسلم</p>
                  <p className="mt-5 font-poem text-xl leading-9 text-paper">{withheld}</p>
                  <button onClick={() => setGift(true)} className="btn-ghost mt-6 !py-1.5 text-xs">
                    <Gift size={13} /> أهدِ القصيدة
                  </button>
                </div>
              </motion.div>
            ) : matching && !result ? (
              <motion.div key="loading" {...fade} className="panel grid min-h-[60vh] place-items-center">
                <MatchingStages paintings={status?.index?.paintings} />
              </motion.div>
            ) : result && painting && poem ? (
              <motion.div key="result" {...fade}>
                <MatchView
                  result={result}
                  painting={painting}
                  onSelect={setPainting}
                  onAnother={() => match(poem, seen)}
                  onImmersive={() => setImmersive(true)}
                  onGift={() => setGift(true)}
                  busy={matching}
                />
              </motion.div>
            ) : (
              <motion.div key="empty" {...fade} className="panel grid min-h-[60vh] place-items-center p-10 text-center">
                <div className="max-w-sm">
                  <Wand2 className="mx-auto text-gold/70" size={30} />
                  <p className="mt-4 font-poem text-2xl leading-relaxed text-paper">اختر قصيدة، ونعلّق لها لوحتها</p>
                  <p className="mt-3 text-sm leading-7 text-muted">
                    نقرأ صور القصيدة ومشاعرها، ثم نتأمل أشهر لوحات العالم لنختار أقربها إلى روحها، ونخبرك بما
                    يجمع بينهما.
                  </p>
                  <ol className="mt-7 flex items-start justify-center gap-6 whitespace-nowrap text-xs leading-5 text-paper-dim">
                    {['اختر قصيدة', 'استمع إليها أو سجّلها بصوتك', 'أهدِها لمن تحب'].map((step, k) => (
                      <li key={step} className="flex flex-col items-center gap-1.5">
                        <span className="grid size-6 place-items-center rounded-full border border-gold/50 font-poem text-sm text-gold">{(k + 1).toLocaleString('ar-EG')}</span>
                        {step}
                      </li>
                    ))}
                  </ol>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
          {error && <p className="mt-3 text-sm text-rose">{error}</p>}
        </section>
      </main>

      {overlays}

      <div className="mt-14">
        <Footer />
      </div>
    </div>
    </MotionConfig>
  )
}

function Footer() {
  const a = 'text-paper-dim hover:text-gold'
  return (
    <footer className="text-center text-xs leading-6 text-muted">
      القصائد من مجموعة{' '}
      <a href="https://huggingface.co/datasets/arbml/ashaar" className={a} target="_blank" rel="noreferrer">
        أشعار
      </a>
      <br />
      معاني الكلمات ومناسبات القصائد من كتب الأدب القديمة، ونصوصها من{' '}
      <a href="https://openiti.org" className={a} target="_blank" rel="noreferrer" dir="ltr">
        OpenITI
      </a>
      <br />
      اللوحات (ملكية عامة) من{' '}
      <a href="https://www.nga.gov" className={a} target="_blank" rel="noreferrer">
        المعرض الوطني للفنون بواشنطن
      </a>
      {' '}و
      <a href="https://www.metmuseum.org" className={a} target="_blank" rel="noreferrer">
        متحف المتروبوليتان
      </a>
      {' '}و
      <a href="https://www.clevelandart.org" className={a} target="_blank" rel="noreferrer">
        متحف كليفلاند للفنون
      </a>
      {' '}و
      <a href="https://commons.wikimedia.org" className={a} target="_blank" rel="noreferrer">
        ويكيميديا كومنز
      </a>
      <br />
      الإلقاء آليّ بنموذج{' '}
      <a href="https://huggingface.co/oddadmix/tiny-voca-arabic" className={a} target="_blank" rel="noreferrer" dir="ltr">
        tiny-voca-arabic
      </a>
    </footer>
  )
}

function useMedia(query: string) {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setMatches(mq.matches)
    on()
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [query])
  return matches
}

// the paintings this visitor was shown lately (this browser only), so new poems favour new paintings
const RECENT_KEY = 'recent-paintings'
function recentPaintings(): string[] {
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]')
  } catch {
    return []
  }
}
function rememberPainting(id: string) {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify([id, ...recentPaintings().filter((x) => x !== id)].slice(0, 40)))
  } catch {
    /* private mode: no memory, no harm */
  }
}

const fade = { initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0 }, exit: { opacity: 0 }, transition: { duration: 0.35 } }

/** What the matcher is doing, step by step, so the short wait reads as care rather than delay. */
function MatchingStages({ paintings }: { paintings?: number }) {
  const steps = [
    'نقرأ القصيدة ونتأمّل صورها…',
    paintings ? `نطوف بين ${paintings.toLocaleString('ar-EG')} لوحة…` : 'نطوف بين اللوحات…',
    'نختار أقربها إلى روح القصيدة…',
  ]
  const [i, setI] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setI((k) => Math.min(k + 1, steps.length - 1)), 1600)
    return () => clearInterval(t)
  }, [steps.length])
  return (
    <div className="text-center">
      <LogoLoader height={64} className="mx-auto text-gold" />
      <AnimatePresence mode="wait">
        <motion.p key={i} {...fade} className="mt-4 font-poem text-xl text-paper-dim">
          {steps[i]}
        </motion.p>
      </AnimatePresence>
      <div className="mt-4 flex justify-center gap-1.5">
        {steps.map((_, k) => (
          <span key={k} className={`h-1 w-6 rounded-full transition-colors duration-500 ${k <= i ? 'bg-gold' : 'bg-line'}`} />
        ))}
      </div>
    </div>
  )
}
